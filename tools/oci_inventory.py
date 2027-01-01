"""Inventori penuh OCI tenancy: AD, instance, VCN/subnet, image, limit compute."""
from __future__ import annotations

import json
import oci


def main() -> int:
    cfg = oci.config.from_file()
    cfg.setdefault("region", "ap-singapore-1")
    tenancy = cfg["tenancy"]
    cin = oci.core.ComputeClient(cfg)
    vnet = oci.core.VirtualNetworkClient(cfg)
    ident = oci.identity.IdentityClient(cfg)
    lim = oci.limits.LimitsClient(cfg)
    out = {"region": cfg["region"]}

    ads = ident.list_availability_domains(tenancy).data
    out["availability_domains"] = [a.name for a in ads]

    insts = oci.pagination.list_call_get_all_results(
        cin.list_instances, tenancy
    ).data
    out["instances"] = [
        {"name": i.display_name, "shape": i.shape, "state": i.lifecycle_state,
         "ad": i.availability_domain, "id": i.id}
        for i in insts
    ]

    vcns = oci.pagination.list_call_get_all_results(
        vnet.list_vcns, tenancy
    ).data
    out["vcns"] = [{"name": v.display_name, "cidr": v.cidr_block, "id": v.id} for v in vcns]

    subnets = oci.pagination.list_call_get_all_results(
        vnet.list_subnets, tenancy
    ).data
    out["subnets"] = [
        {"name": s.display_name, "cidr": s.cidr_block, "state": s.lifecycle_state,
         "public": s.prohibit_public_ip_on_vnic is False,
         "vcn": s.vcn_id, "id": s.id}
        for s in subnets
    ]

    # Images Ubuntu terkini untuk x86 dan ARM
    imgs = oci.pagination.list_call_get_all_results(
        cin.list_images,
        tenancy,
        operating_system="Ubuntu",
        operating_system_version="24.04",
        shape="VM.Standard.A1.Flex",
        sort_by="TIMECREATED",
        sort_order="DESC",
    ).data
    out["ubuntu_2404_a1_count"] = len(imgs)
    out["ubuntu_2404_a1"] = [
        {"name": i.display_name, "id": i.id, "size": i.size_in_gbs}
        for i in imgs[:5]
    ]

    imgs_x86 = oci.pagination.list_call_get_all_results(
        cin.list_images,
        tenancy,
        operating_system="Ubuntu",
        operating_system_version="24.04",
        shape="VM.Standard.E2.1.Micro",
        sort_by="TIMECREATED",
        sort_order="DESC",
    ).data
    out["ubuntu_2404_e2micro"] = [
        {"name": i.display_name, "id": i.id} for i in imgs_x86[:3]
    ]

    # Limits compute
    try:
        limits = oci.pagination.list_call_get_all_results(
            lim.list_limits,
            tenancy,
            compartment_id=tenancy,
            service_name="compute",
        ).data
        keys = ("standard-a1-core", "standard-a1-memory", "standard-e2-micro-core",
                "vm-standard-e2-1-micro-count", "standard-a1-core-count",
                "vm-standard-a1-flex-count")
        out["compute_limits"] = [
            {"name": l.name, "value": l.value, "available": l.available}
            for l in limits if any(k in l.name.lower() for k in
                                   ("a1", "micro", "e2"))
        ][:40]
    except Exception as e:  # noqa: BLE001
        out["compute_limits_error"] = f"{type(e).__name__}: {str(e)[:400]}"

    # Shape availability per AD
    try:
        shapes = oci.pagination.list_call_get_all_results(
            cin.list_shapes,
            tenancy,
            compartment_id=tenancy,
            availability_domain=ads[0].name,
        ).data
        out["shapes_a1_in_ad0"] = [
            s.name for s in shapes if "A1" in s.name or "Micro" in s.name
        ]
    except Exception as e:  # noqa: BLE001
        out["shapes_error"] = f"{type(e).__name__}: {str(e)[:400]}"

    print(json.dumps(out, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
