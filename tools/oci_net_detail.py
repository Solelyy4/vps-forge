"""Semak security list subnet boz-subnet (ingress/egress)."""
from __future__ import annotations

import json
import oci


def main() -> int:
    cfg = oci.config.from_file()
    cfg.setdefault("region", "ap-singapore-1")
    tenancy = cfg["tenancy"]
    vnet = oci.core.VirtualNetworkClient(cfg)
    out = {}
    subs = oci.pagination.list_call_get_all_results(
        vnet.list_subnets, compartment_id=tenancy).data
    for s in subs:
        out["subnet"] = {"name": s.display_name, "id": s.id, "cidr": s.cidr_block,
                          "security_lists": s.security_list_ids,
                          "route_table": s.route_table_id,
                          "prohibit_public_ip": s.prohibit_public_ip_on_vnic}
        for sl_id in s.security_list_ids:
            sl = vnet.get_security_list(sl_id).data
            out["ingress"] = [
                {"protocol": r.protocol, "src": r.source, "min": r.tcp_options.destination_port_range.min if r.tcp_options else None,
                 "max": r.tcp_options.destination_port_range.max if r.tcp_options else None,
                 "udp_min": r.udp_options.destination_port_range.min if r.udp_options else None,
                 "udp_max": r.udp_options.destination_port_range.max if r.udp_options else None,
                 "desc": r.description}
                for r in sl.ingress_security_rules
            ]
            out["egress"] = [
                {"protocol": r.protocol, "dst": r.destination, "desc": r.description}
                for r in sl.egress_security_rules
            ]
    print(json.dumps(out, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
