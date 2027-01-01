"""Senarai image Ubuntu/Canonical + limit compute (SDK 2.x)."""
from __future__ import annotations

import json
import oci


def main() -> int:
    cfg = oci.config.from_file()
    cfg.setdefault("region", "ap-singapore-1")
    tenancy = cfg["tenancy"]
    cin = oci.core.ComputeClient(cfg)
    lim = oci.limits.LimitsClient(cfg)
    out = {"region": cfg["region"]}

    imgs = oci.pagination.list_call_get_all_results(
        cin.list_images, compartment_id=tenancy, sort_by="TIMECREATED", sort_order="DESC"
    ).data
    out["total_images"] = len(imgs)
    out["ubuntu_images"] = [
        {"name": i.display_name, "os": i.operating_system,
         "ver": i.operating_system_version, "id": i.id, "size_gbs": i.size_in_mbs // 1024}
        for i in imgs if "ubuntu" in (i.display_name or "").lower() or "ubuntu" in (i.operating_system or "").lower()
    ][:15]
    out["other_examples"] = [i.display_name for i in imgs[:10]]

    try:
        lvs = oci.pagination.list_call_get_all_results(
            lim.list_limit_values, tenancy, service_name="compute"
        ).data
        out["limit_fields"] = sorted([k for k in lvs[0].__dict__ if not k.startswith("_")]) if lvs else []
        out["compute_limits"] = [
            {"name": l.name, "value": l.value,
             "avail": getattr(l, "available", None)}
            for l in lvs
            if any(k in l.name.lower() for k in ("a1", "micro", "e2"))
        ][:40]
    except Exception as e:  # noqa: BLE001
        out["limits_error"] = f"{type(e).__name__}: {str(e)[:400]}"

    print(json.dumps(out, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
