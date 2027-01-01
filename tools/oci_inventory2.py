"""Inventori lanjutan OCI: instance + VNIC + IP awam, limit compute, subscription, region."""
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
    out = {"region": cfg["region"], "tenancy": tenancy[:30] + "…"}

    # subscription (Always Free vs PAYG)
    try:
        subs = oci.pagination.list_call_get_all_results(
            ident.list_subscriptions, tenancy, compartment_id=tenancy
        ).data
        out["subscriptions"] = [
            {"service": s.service_name, "plan": s.service_plan,
             "subscribed": s.service_plan_subscription_status}
            for s in subs if "COMPUTE" in (s.service_name or "").upper()
            or "LICENSE" in (s.service_name or "").upper()
        ][:10]
    except Exception as e:  # noqa: BLE001
        out["subscriptions_error"] = f"{type(e).__name__}: {str(e)[:300]}"

    # region subscriptions
    try:
        rs = oci.pagination.list_call_get_all_results(
            ident.list_region_subscriptions, tenancy
        ).data
        out["region_subscriptions"] = [
            {"region": r.region_name, "home": r.is_home_region} for r in rs
        ]
    except Exception as e:  # noqa: BLE001
        out["region_error"] = f"{type(e).__name__}: {str(e)[:300]}"

    insts = oci.pagination.list_call_get_all_results(cin.list_instances, tenancy).data
    details = []
    for i in insts:
        d = {
            "name": i.display_name,
            "shape": i.shape,
            "state": i.lifecycle_state,
            "ad": i.availability_domain,
            "time_created": str(i.time_created),
            "shape_config": None,
        }
        try:
            sc = cin.get_instance(i.id).data.shape_config
            if sc:
                d["shape_config"] = {"ocpus": sc.ocpus, "memory_in_gbs": sc.memory_in_gbs}
        except Exception:  # noqa: BLE001
            pass
        try:
            atts = oci.pagination.list_call_get_all_results(
                cin.list_vnics, i.id
            ).data
            ips = []
            for a in atts:
                ips.append({
                    "vnic": a.display_name,
                    "private_ip": a.private_ip,
                    "public_ip": a.public_ip,
                    "subnet": a.subnet_id,
                })
            d["vnics"] = ips
        except Exception as e:  # noqa: BLE001
            d["vnics_error"] = str(e)[:200]
        try:
            bvs = oci.pagination.list_call_get_all_results(
                cin.list_boot_volumes, i.availability_domain, compartment_id=tenancy
            ).data
            d["boot_volumes"] = [
                {"name": b.display_name, "size_gbs": b.size_in_gbs}
                for b in bvs if b.display_name == i.display_name
            ][:2]
        except Exception:  # noqa: BLE001
            pass
        details.append(d)
    out["instances"] = details

    # compute limits
    try:
        limits = oci.pagination.list_call_get_all_results(
            lim.list_limits, tenancy, service_name="compute"
        ).data
        out["compute_limits"] = [
            {"name": l.name, "value": l.value, "available": l.available}
            for l in limits
            if any(k in l.name.lower() for k in ("a1", "micro", "e2", "vm"))
        ][:60]
    except Exception as e:  # noqa: BLE001
        out["compute_limits_error"] = f"{type(e).__name__}: {str(e)[:300]}"

    # availability for E2.1.Micro and A1.Flex
    for shape, ocpu, mem in (("VM.Standard.E2.1.Micro", None, None),
                               ("VM.Standard.A1.Flex", 1, 6)):
        try:
            if shape.startswith("VM.Standard.A1"):
                r = cin.get_resource_availability(
                    compartment_id=tenancy,
                    availability_domain=out.get("ad") or
                    ident.list_availability_domains(tenancy).data[0].name,
                    shape=shape, ocpus=ocpu, memory_in_gbs=mem,
                ).data
            else:
                r = cin.get_resource_availability(
                    compartment_id=tenancy,
                    availability_domain=ident.list_availability_domains(tenancy).data[0].name,
                    shape=shape,
                ).data
            out["availability_" + shape] = {
                "available": r.available, "instance_count": getattr(r, "instance_count", None)}
        except Exception as e:  # noqa: BLE001
            out["availability_" + shape] = f"{type(e).__name__}: {str(e)[:300]}"

    print(json.dumps(out, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
