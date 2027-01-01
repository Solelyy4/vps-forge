"""Semak penggunaan storage, public IP, dan capability launch A1 di tenancy."""
from __future__ import annotations

import json
import oci


def main() -> int:
    cfg = oci.config.from_file()
    cfg.setdefault("region", "ap-singapore-1")
    tenancy = cfg["tenancy"]
    bv = oci.core.BlockstorageClient(cfg)
    vnet = oci.core.VirtualNetworkClient(cfg)
    cin = oci.core.ComputeClient(cfg)
    ident = oci.identity.IdentityClient(cfg)
    ads = ident.list_availability_domains(tenancy).data

    out = {}
    vols = oci.pagination.list_call_get_all_results(
        bv.list_volumes, compartment_id=tenancy).data
    out["block_volumes"] = [{"name": v.display_name, "size_gbs": v.size_in_gbs,
                               "state": v.lifecycle_state} for v in vols]
    out["block_total_gbs"] = sum(v.size_in_gbs for v in vols)

    bvs = oci.pagination.list_call_get_all_results(
        bv.list_boot_volumes, compartment_id=tenancy).data
    out["boot_volumes"] = [{"name": b.display_name, "size_gbs": b.size_in_gbs}
                             for b in bvs]
    out["boot_total_gbs"] = sum(b.size_in_gbs for b in bvs)

    pubips = oci.pagination.list_call_get_all_results(
        vnet.list_public_ips, scope="REGION", compartment_id=tenancy,
        lifetime="RESERVED").data
    out["reserved_public_ips"] = [{"ip": p.ip_address, "lifetime": p.lifetime,
                                     "state": p.lifecycle_state} for p in pubips[:20]]

    # semak capacity A1 dengan get_shape_availability? tidak ada; cuba list_shapes untuk AD
    try:
        shapes = oci.pagination.list_call_get_all_results(
            cin.list_shapes, compartment_id=tenancy,
            availability_domain=ads[0].name
        ).data
        a1 = [s for s in shapes if "A1" in s.shape]
        out["a1_shapes"] = [{"shape": s.shape, "ocpus": s.ocpu_options.min, "max": s.ocpu_options.max,
                               "mem_min": s.memory_options.min_in_gbs,
                               "mem_max": s.memory_options.max_in_gbs} for s in a1]
    except Exception as e:  # noqa: BLE001
        out["shapes_error"] = f"{type(e).__name__}: {str(e)[:400]}"

    # VCN default security list
    vcns = oci.pagination.list_call_get_all_results(vnet.list_vcns, tenancy).data
    out["vcns"] = [{"name": v.display_name, "id": v.id, "cidr": v.cidr_block} for v in vcns]

    print(json.dumps(out, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
