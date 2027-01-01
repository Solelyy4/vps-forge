"""Inventori OCI (SDK 2.x): instance + public IP, limit A1/E2, availability, images Ubuntu."""
from __future__ import annotations

import json
import oci


def main() -> int:
    cfg = oci.config.from_file()
    cfg.setdefault("region", "ap-singapore-1")
    tenancy = cfg["tenancy"]
    cin = oci.core.ComputeClient(cfg)
    vnet = oci.core.VirtualNetworkClient(cfg)
    lim = oci.limits.LimitsClient(cfg)
    ident = oci.identity.IdentityClient(cfg)
    out = {"region": cfg["region"]}
    ads = ident.list_availability_domains(tenancy).data
    out["ads"] = [a.name for a in ads]

    insts = oci.pagination.list_call_get_all_results(cin.list_instances, tenancy).data
    details = []
    for i in insts:
        d = {"name": i.display_name, "shape": i.shape, "state": i.lifecycle_state,
             "time_created": str(i.time_created), "id": i.id}
        try:
            atts = oci.pagination.list_call_get_all_results(
                cin.list_vnic_attachments, tenancy, instance_id=i.id
            ).data
            ips = []
            for a in atts:
                v = vnet.get_vnic(a.vnic_id).data
                ips.append({"private_ip": v.private_ip, "public_ip": v.public_ip,
                             "hostname": v.hostname_label})
            d["ips"] = ips
        except Exception as e:  # noqa: BLE001
            d["ips_error"] = f"{type(e).__name__}: {str(e)[:200]}"
        details.append(d)
    out["instances"] = details

    try:
        lvs = oci.pagination.list_call_get_all_results(
            lim.list_limit_values, tenancy, compartment_id=tenancy, service_name="compute"
        ).data
        out["compute_limits"] = [
            {"name": l.name, "value": l.value, "available": l.available}
            for l in lvs
            if any(k in l.name.lower() for k in ("a1", "micro", "e2", "standard"))
        ][:40]
    except Exception as e:  # noqa: BLE001
        out["compute_limits_error"] = f"{type(e).__name__}: {str(e)[:300]}"

    # availability via list_instances-like API
    try:
        r = cin.get_resource_availability(
            compartment_id=tenancy, availability_domain=ads[0].name,
            shape="VM.Standard.E2.1.Micro"
        ).data
        out["avail_e2_micro"] = {"available": r.available,
                                    "instance_count": getattr(r, "instance_count", None)}
    except Exception as e:  # noqa: BLE001
        out["avail_e2_micro"] = f"{type(e).__name__}: {str(e)[:300]}"
    try:
        r = cin.get_resource_availability(
            compartment_id=tenancy, availability_domain=ads[0].name,
            shape="VM.Standard.A1.Flex", ocpus=2, memory_in_gbs=12
        ).data
        out["avail_a1_2ocpu_12gb"] = {"available": r.available,
                                         "instance_count": getattr(r, "instance_count", None)}
    except Exception as e:  # noqa: BLE001
        out["avail_a1_2ocpu_12gb"] = f"{type(e).__name__}: {str(e)[:300]}"

    # Ubuntu 24.04 images untuk E2.1.Micro dan A1.Flex
    for shape, key in (("VM.Standard.E2.1.Micro", "img_e2_micro"),
                         ("VM.Standard.A1.Flex", "img_a1")):
        try:
            imgs = oci.pagination.list_call_get_all_results(
                cin.list_images, compartment_id=tenancy,
                operating_system="Ubuntu", operating_system_version="24.04",
                shape=shape, sort_by="TIMECREATED", sort_order="DESC",
            ).data
            out[key] = [{"name": i.display_name, "id": i.id,
                          "size_gbs": i.size_in_gbs} for i in imgs[:4]]
        except Exception as e:  # noqa: BLE001
            out[key] = f"{type(e).__name__}: {str(e)[:300]}"

    print(json.dumps(out, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
