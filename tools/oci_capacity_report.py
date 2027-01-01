"""Lapor kapasiti host OCI untuk shape A1/Flex (SDK create_compute_capacity_report)."""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import oci as oci_sdk  # noqa: E402

from vpsforge import oci  # noqa: E402


def main() -> int:
    cfg = oci.load_config()
    cin = oci_sdk.core.ComputeClient(cfg)
    ads = oci_sdk.identity.IdentityClient(cfg).list_availability_domains(cfg["tenancy"]).data
    out = {"region": cfg["region"], "ads": [a.name for a in ads], "results": []}
    for ad in ads:
        for shape, ocpu, mem in (
            ("VM.Standard.A1.Flex", 2, 12),
            ("VM.Standard.A1.Flex", 1, 6),
            ("VM.Standard.E2.1.Micro", None, None),
        ):
            try:
                details = oci_sdk.core.models.CreateComputeCapacityReportDetails(
                    compartment_id=cfg["tenancy"],
                    availability_domain=ad.name,
                    shape_availabilities=[
                        oci_sdk.core.models.CreateCapacityReportShapeAvailabilityDetails(
                            instance_shape=shape,
                            fault_domain=None,
                            instance_shape_config=(
                                oci_sdk.core.models.CapacityReportInstanceShapeConfig(
                                    ocpus=float(ocpu), memory_in_gbs=float(mem)
                                ) if ocpu else None
                            ),
                        )
                    ],
                )
                rep = cin.create_compute_capacity_report(details).data
                for s in rep.shape_availabilities:
                    out["results"].append({
                        "ad": ad.name, "shape": shape, "ocpus": ocpu, "memory_gbs": mem,
                        "availability_status": getattr(s, "availability_status", None),
                        "available_count": getattr(s, "available_count", None),
                        "total_count": getattr(s, "total_count", None),
                        "fields": sorted(k for k in s.__dict__ if not k.startswith("_")),
                    })
            except Exception as e:  # noqa: BLE001
                out["results"].append({"ad": ad.name, "shape": shape, "ocpus": ocpu,
                                        "memory_gbs": mem,
                                        "error": f"{type(e).__name__}: {str(e)[:400]}"})
    print(json.dumps(out, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
