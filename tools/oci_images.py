"""Cari image Ubuntu 24.04 dan semak limit/availability (SDK 2.x)."""
from __future__ import annotations

import inspect
import json
import oci


def main() -> int:
    cfg = oci.config.from_file()
    cfg.setdefault("region", "ap-singapore-1")
    tenancy = cfg["tenancy"]
    cin = oci.core.ComputeClient(cfg)
    lim = oci.limits.LimitsClient(cfg)
    out = {"region": cfg["region"]}
    out["list_limit_values_sig"] = str(inspect.signature(lim.list_limit_values))
    out["availability_sig"] = str(
        inspect.signature(cin.get_resource_availability) if hasattr(cin, "get_resource_availability") else "TIADA"
    )
    out["cin_avail_methods"] = [m for m in dir(cin) if "availab" in m.lower()]

    # semua image Ubuntu 24.04
    try:
        imgs = oci.pagination.list_call_get_all_results(
            cin.list_images, compartment_id=tenancy,
            operating_system="Ubuntu", operating_system_version="24.04",
            sort_by="TIMECREATED", sort_order="DESC",
        ).data
        out["ubuntu_24_04_images"] = [
            {"name": i.display_name, "id": i.id, "size_gbs": i.size_in_gbs,
             "shape_compat": list(getattr(i, "launch_options", None).__dict__.get("boot_volume_type", "") or "")}
            for i in imgs[:8]
        ]
    except Exception as e:  # noqa: BLE001
        out["images_error"] = f"{type(e).__name__}: {str(e)[:400]}"

    # limit values
    try:
        lvs = oci.pagination.list_call_get_all_results(
            lim.list_limit_values, tenancy, service_name="compute"
        ).data
        out["compute_limits"] = [
            {"name": l.name, "value": l.value, "available": l.available}
            for l in lvs
            if any(k in l.name.lower() for k in ("a1", "micro", "e2"))
        ][:40]
    except Exception as e:  # noqa: BLE001
        out["limits_error"] = f"{type(e).__name__}: {str(e)[:400]}"

    print(json.dumps(out, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
