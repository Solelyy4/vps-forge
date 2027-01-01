"""Probe OCI tenancy: sahkan kredensial + senarai compartment/instance/shape."""
from __future__ import annotations

import json
import sys
import oci


def main() -> int:
    try:
        cfg = oci.config.from_file()
    except Exception as e:  # noqa: BLE001
        print(f"RALAT config: {e}")
        return 2
    cfg.setdefault("region", "ap-singapore-1")
    try:
        ident = oci.identity.IdentityClient(cfg)
        tenancy = ident.get_tenancy(cfg["tenancy"]).data
        me = ident.get_user(cfg["user"]).data
        print(json.dumps({
            "ok": True,
            "region": cfg["region"],
            "tenancy_name": tenancy.name,
            "tenancy_id_prefix": tenancy.id[:24] + "…",
            "user_name": me.name,
            "user_id_prefix": me.id[:24] + "…",
        }, indent=2))
    except Exception as e:  # noqa: BLE001
        print("RALAT API:", type(e).__name__, str(e)[:800])
        return 1

    try:
        comps = oci.pagination.list_call_get_all_results(
            ident.list_compartments, cfg["tenancy"], compartment_id_in_subtree=True
        ).data
        print("compartments:", len(comps))
        for c in comps[:20]:
            print(" -", c.name, c.lifecycle_state)
        print(" - (root):", tenancy.name)
    except Exception as e:  # noqa: BLE001
        print("RALAT list compartments:", type(e).__name__, str(e)[:500])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
