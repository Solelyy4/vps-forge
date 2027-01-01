"""Pengurusan Oracle Cloud Infrastructure (OCI) untuk vpsforge.

Kredensial dibaca dari fail ~/.oci/config (format OCI CLI standard).
Tidak ada kredensial di dalam kod ini.
"""

from __future__ import annotations

import base64
import time
from pathlib import Path
from typing import Any, Dict, List, Optional


def _load_sdk():
    import oci  # noqa: F401

    return oci


def load_config(profile: str = "DEFAULT", config_file: Optional[str] = None) -> Dict[str, str]:
    oci = _load_sdk()
    cfg = oci.config.from_file(file_location=config_file or oci.config.DEFAULT_LOCATION,
                               profile_name=profile)
    oci.config.validate_config(cfg)
    cfg.setdefault("region", "ap-singapore-1")
    return cfg


def tenancy_overview(cfg: Dict[str, str]) -> Dict[str, Any]:
    oci = _load_sdk()
    ident = oci.identity.IdentityClient(cfg)
    tenancy = ident.get_tenancy(cfg["tenancy"]).data
    ads = ident.list_availability_domains(cfg["tenancy"]).data
    return {
        "tenancy_name": tenancy.name,
        "tenancy_id": tenancy.id,
        "region": cfg.get("region"),
        "availability_domains": [a.name for a in ads],
    }


def compute_limits(cfg: Dict[str, str]) -> Dict[str, int]:
    """Pulangkan limit compute Always Free yang relevan (nama -> nilai)."""
    oci = _load_sdk()
    lim = oci.limits.LimitsClient(cfg)
    lvs = oci.pagination.list_call_get_all_results(
        lim.list_limit_values, compartment_id=cfg["tenancy"], service_name="compute"
    ).data
    wanted = ("standard-a1-core-count", "standard-a1-memory-count",
              "standard-e2-micro-core-count", "vm-standard-e2-1-micro-count",
              "standard-a1-core-count-reservable", "standard-a1-memory-count-reservable")
    out = {}
    for l in lvs:
        if l.name in wanted:
            out[l.name] = l.value
    return out


def list_instances(cfg: Dict[str, str]) -> List[Dict[str, Any]]:
    oci = _load_sdk()
    cin = oci.core.ComputeClient(cfg)
    vnet = oci.core.VirtualNetworkClient(cfg)
    tenancy = cfg["tenancy"]
    insts = oci.pagination.list_call_get_all_results(cin.list_instances, tenancy).data
    out: List[Dict[str, Any]] = []
    for i in insts:
        d: Dict[str, Any] = {
            "name": i.display_name,
            "shape": i.shape,
            "state": i.lifecycle_state,
            "id": i.id,
            "availability_domain": i.availability_domain,
            "time_created": str(i.time_created),
        }
        try:
            sc = cin.get_instance(i.id).data.shape_config
            if sc:
                d["ocpus"] = sc.ocpus
                d["memory_in_gbs"] = sc.memory_in_gbs
        except Exception:  # noqa: BLE001
            pass
        try:
            atts = oci.pagination.list_call_get_all_results(
                cin.list_vnic_attachments, tenancy, instance_id=i.id
            ).data
            ips = []
            for a in atts:
                v = vnet.get_vnic(a.vnic_id).data
                ips.append({"private_ip": v.private_ip, "public_ip": v.public_ip})
            d["ips"] = ips
        except Exception as e:  # noqa: BLE001
            d["ips_error"] = f"{type(e).__name__}: {str(e)[:200]}"
        out.append(d)
    return out


def get_public_subnet(cfg: Dict[str, str]) -> Optional[Dict[str, Any]]:
    oci = _load_sdk()
    vnet = oci.core.VirtualNetworkClient(cfg)
    subs = oci.pagination.list_call_get_all_results(
        vnet.list_subnets, compartment_id=cfg["tenancy"]
    ).data
    for s in subs:
        if s.prohibit_public_ip_on_vnic is False:
            return {"id": s.id, "name": s.display_name, "cidr": s.cidr_block,
                    "security_list_ids": list(s.security_list_ids or [])}
    return None


def ensure_ingress_rule(cfg: Dict[str, str], security_list_id: str,
                         protocol: str = "17", port: int = 51820,
                         source: str = "0.0.0.0/0",
                         description: str = "wireguard") -> Dict[str, Any]:
    """Pastikan ada ingress rule (17=UDP, 6=TCP) untuk port tertentu."""
    oci = _load_sdk()
    vnet = oci.core.VirtualNetworkClient(cfg)
    sl = vnet.get_security_list(security_list_id).data
    for r in sl.ingress_security_rules:
        if r.protocol != protocol or r.source != source:
            continue
        opts = r.udp_options if protocol == "17" else (r.tcp_options if protocol == "6" else None)
        if opts and opts.destination_port_range and opts.destination_port_range.min == port:
            return {"added": False, "reason": "sudah wujud",
                    "rule": f"{protocol}/{port} from {source}"}
    rules = list(sl.ingress_security_rules)
    if protocol == "17":
        rules.append(oci.core.models.IngressSecurityRule(
            protocol="17", source=source, description=description,
            udp_options=oci.core.models.UdpOptions(
                destination_port_range=oci.core.models.PortRange(min=port, max=port)
            ),
        ))
    elif protocol == "6":
        rules.append(oci.core.models.IngressSecurityRule(
            protocol="6", source=source, description=description,
            tcp_options=oci.core.models.TcpOptions(
                destination_port_range=oci.core.models.PortRange(min=port, max=port)
            ),
        ))
    else:
        rules.append(oci.core.models.IngressSecurityRule(
            protocol=protocol, source=source, description=description,
        ))
    details = oci.core.models.UpdateSecurityListDetails(ingress_security_rules=rules)
    vnet.update_security_list(security_list_id, details)
    return {"added": True, "rule": f"{protocol}/{port} from {source}"}


def check_capacity(cfg: Dict[str, str], shape: str = "VM.Standard.A1.Flex",
                    ocpus: Optional[int] = 2,
                    memory_in_gbs: Optional[int] = 12,
                    availability_domain: Optional[str] = None) -> str:
    """Semak kapasiti host melalui create_compute_capacity_report (rasmi).

    Pulangkan availability_status, cth "AVAILABLE" atau "OUT_OF_HOST_CAPACITY".
    """
    oci = _load_sdk()
    cin = oci.core.ComputeClient(cfg)
    tenancy = cfg["tenancy"]
    if not availability_domain:
        ads = oci.identity.IdentityClient(cfg).list_availability_domains(tenancy).data
        availability_domain = ads[0].name
    shape_cfg = None
    if ocpus and memory_in_gbs and shape.startswith("VM.Standard.A1"):
        shape_cfg = oci.core.models.CapacityReportInstanceShapeConfig(
            ocpus=float(ocpus), memory_in_gbs=float(memory_in_gbs))
    details = oci.core.models.CreateComputeCapacityReportDetails(
        compartment_id=tenancy,
        availability_domain=availability_domain,
        shape_availabilities=[
            oci.core.models.CreateCapacityReportShapeAvailabilityDetails(
                instance_shape=shape,
                fault_domain=None,
                instance_shape_config=shape_cfg,
            )
        ],
    )
    rep = cin.create_compute_capacity_report(details).data
    for s in rep.shape_availabilities:
        return getattr(s, "availability_status", "UNKNOWN")
    return "UNKNOWN"


def find_ubuntu_image(cfg: Dict[str, str], shape: str = "VM.Standard.A1.Flex",
                       version: str = "24.04") -> Optional[Dict[str, str]]:
    """Cari image Ubuntu 24.04 terkini yang serasi dengan shape.

    API OCI tidak konsisten dengan penapis operating_system (OS adalah "Canonical Ubuntu"),
    jadi list penuh lalu tapis pada display_name.
    """
    oci = _load_sdk()
    cin = oci.core.ComputeClient(cfg)
    tenancy = cfg["tenancy"]
    imgs = oci.pagination.list_call_get_all_results(
        cin.list_images, compartment_id=tenancy,
        sort_by="TIMECREATED", sort_order="DESC",
    ).data
    is_arm = "A1" in shape
    want = f"ubuntu-{version}"
    candidates = []
    for i in imgs:
        name = (i.display_name or "").lower()
        if want not in name:
            continue
        if "minimal" in name:
            continue
        if is_arm and "aarch64" not in name:
            continue
        if (not is_arm) and "aarch64" in name:
            continue
        candidates.append({"id": i.id, "name": i.display_name,
                            "created": str(getattr(i, "time_created", ""))})
    if not candidates:
        return None
    return candidates[0]


def launch_instance(
    cfg: Dict[str, str],
    display_name: str,
    shape: str = "VM.Standard.A1.Flex",
    ocpus: int = 2,
    memory_in_gbs: int = 12,
    boot_volume_size_in_gbs: int = 50,
    subnet_id: Optional[str] = None,
    availability_domain: Optional[str] = None,
    image_id: Optional[str] = None,
    ssh_public_key: Optional[str] = None,
    cloud_config_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Cipta VM OCI. Pulangkan dict keputusan."""
    oci = _load_sdk()
    cin = oci.core.ComputeClient(cfg)
    tenancy = cfg["tenancy"]
    if not subnet_id:
        sub = get_public_subnet(cfg)
        if not sub:
            raise RuntimeError("tiada public subnet dalam tenancy")
        subnet_id = sub["id"]
    if not availability_domain:
        ads = oci.identity.IdentityClient(cfg).list_availability_domains(tenancy).data
        availability_domain = ads[0].name
    if not image_id:
        img = find_ubuntu_image(cfg, shape=shape)
        if not img:
            raise RuntimeError(f"image Ubuntu 24.04 untuk {shape} tidak dijumpai")
        image_id = img["id"]
    if not ssh_public_key:
        raise ValueError("ssh_public_key diperlukan")

    source_details = oci.core.models.InstanceSourceViaImageDetails(
        source_type="image", image_id=image_id,
        boot_volume_size_in_gbs=boot_volume_size_in_gbs,
    )
    shape_config = None
    if shape.startswith("VM.Standard.A1"):
        shape_config = oci.core.models.LaunchInstanceShapeConfigDetails(
            ocpus=float(ocpus), memory_in_gbs=float(memory_in_gbs)
        )
    metadata: Dict[str, str] = {"ssh_authorized_keys": ssh_public_key.strip()}
    if cloud_config_path:
        raw = Path(cloud_config_path).read_bytes()
        metadata["user_data"] = base64.b64encode(raw).decode("ascii")

    details = oci.core.models.LaunchInstanceDetails(
        compartment_id=tenancy,
        availability_domain=availability_domain,
        display_name=display_name,
        shape=shape,
        shape_config=shape_config,
        source_details=source_details,
        metadata=metadata,
        create_vnic_details=oci.core.models.CreateVnicDetails(
            subnet_id=subnet_id,
            assign_public_ip=True,
            assign_private_dns_record=True,
            hostname_label=display_name[:63],
        ),
    )
    resp = cin.launch_instance(details)
    inst = resp.data
    return {
        "id": inst.id,
        "name": inst.display_name,
        "state": inst.lifecycle_state,
        "availability_domain": inst.availability_domain,
        "region": cfg.get("region"),
        "shape": inst.shape,
    }


def get_instance_ip(cfg: Dict[str, str], instance_id: str) -> Optional[str]:
    oci = _load_sdk()
    cin = oci.core.ComputeClient(cfg)
    vnet = oci.core.VirtualNetworkClient(cfg)
    atts = oci.pagination.list_call_get_all_results(
        cin.list_vnic_attachments, cfg["tenancy"], instance_id=instance_id
    ).data
    for a in atts:
        v = vnet.get_vnic(a.vnic_id).data
        if v.public_ip:
            return v.public_ip
    return None


def get_instance(cfg: Dict[str, str], instance_id: str) -> Dict[str, Any]:
    oci = _load_sdk()
    cin = oci.core.ComputeClient(cfg)
    inst = cin.get_instance(instance_id).data
    return {"id": inst.id, "name": inst.display_name, "state": inst.lifecycle_state,
            "shape": inst.shape, "availability_domain": inst.availability_domain}


def wait_for_running(cfg: Dict[str, str], instance_id: str,
                      timeout: int = 900, interval: int = 10) -> Dict[str, Any]:
    start = time.time()
    last: Dict[str, Any] = {}
    while time.time() - start < timeout:
        last = get_instance(cfg, instance_id)
        if last["state"] == "RUNNING":
            last["public_ip"] = get_instance_ip(cfg, instance_id)
            return last
        if last["state"] in ("TERMINATED", "TERMINATING"):
            raise RuntimeError(f"instance {instance_id} dalam state {last['state']}")
        time.sleep(interval)
    raise TimeoutError(f"instance belum RUNNING selepas {timeout}s: {last}")


def instance_action(cfg: Dict[str, str], instance_id: str, action: str) -> Dict[str, Any]:
    """action: START | STOP | RESET | SOFTRESET | SOFTSTOP | TERMINATE"""
    oci = _load_sdk()
    cin = oci.core.ComputeClient(cfg)
    cin.instance_action(instance_id, action)
    inst = cin.get_instance(instance_id).data
    return {"id": inst.id, "state": inst.lifecycle_state}


def is_capacity_error(exc: Exception) -> bool:
    msg = str(exc).lower()
    return "out of host capacity" in msg or "outofhostcapacity" in msg


_TRANSIENT_NAMES = (
    "RequestException", "ConnectionError", "ConnectionAbortedError",
    "ConnectionResetError", "Timeout", "ReadTimeout", "ConnectTimeout",
    "ProtocolError", "ChunkedEncodingError", "RemoteDisconnected",
)
_TRANSIENT_PHRASES = (
    "connection aborted", "connection reset", "max retries exceeded",
    "timed out", "timeout", "temporarily unavailable", "econnreset",
    "econnaborted", "remote end closed", "unexpected eof", "50001",
)


def classify_launch_error(exc: Exception) -> str:
    """Kelas ralat launch_instance -> "capacity" | "rate_limit" | "transient" | "fatal".

    - capacity  : Oracle tiada host capacity (cuba semula)
    - rate_limit: 429 TooManyRequests (backoff panjang)
    - transient : ralat rangkaian / 5xx sementara (cuba semula)
    - fatal     : ralat kebenaran / konfigurasi (berhenti)
    """
    msg = str(exc)
    low = msg.lower()
    status = getattr(exc, "status", None)
    name = type(exc).__name__
    if is_capacity_error(exc):
        return "capacity"
    if status == 429 or "toomanyrequests" in low:
        return "rate_limit"
    if name in _TRANSIENT_NAMES or any(ph in low for ph in _TRANSIENT_PHRASES):
        return "transient"
    if isinstance(status, int) and 500 <= status <= 599:
        return "transient"
    return "fatal"
