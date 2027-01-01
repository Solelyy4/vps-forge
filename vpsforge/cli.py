"""CLI untuk vpsforge."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from . import catalog
from .cloudinit import build_cloud_config
from .deploy import (
    build_bundle,
    fetch_cloudinit_schema,
    now_wib,
    validate_cloud_config,
)
from .keys import write_keypair
from .net import IPPlan, gen_wg_key

VERSION = "1.0.0"


def cmd_catalog(args: argparse.Namespace) -> int:
    if args.json:
        items = catalog.PROVIDERS
        if args.kind:
            items = [p for p in items if p.kind == args.kind]
        print(json.dumps([p.to_dict() for p in items], indent=2, ensure_ascii=False))
        return 0
    if args.kind:
        for p in catalog.providers_by_kind(args.kind):
            print(f"{p.id:22} {p.name}")
        return 0
    print(catalog.render_catalog_md())
    return 0


def cmd_keys(args: argparse.Namespace) -> int:
    res = write_keypair(args.dir, name=args.name, comment=args.comment,
                         overwrite=args.overwrite)
    print(json.dumps(res, indent=2, ensure_ascii=False))
    return 0


def cmd_plan(args: argparse.Namespace) -> int:
    plan = {
        "generated_at": now_wib(),
        "provider": args.provider,
        "hostname": args.hostname,
        "username": args.username,
        "features": {
            "wireguard": args.wireguard,
            "wg_clients": args.clients if args.wireguard else 0,
            "ttyd": args.ttyd,
            "code_server": args.code_server,
            "docker": not args.no_docker,
            "swap_gb": args.swap_gb,
        },
    }
    if args.wireguard:
        ip_plan = IPPlan()
        plan["wireguard"] = {
            "subnet": "10.66.66.0/24",
            "server_ip": "10.66.66.1",
            "listen_port": 51820,
            "client_ips": ip_plan.clients(args.clients),
        }
    if args.json:
        print(json.dumps(plan, indent=2, ensure_ascii=False))
    else:
        print(f"[vpsforge] pelan {plan['hostname']} di {plan['provider']}")
        print(f"  WireGuard : {plan['features']['wireguard']} ({plan['features']['wg_clients']} client)")
        if args.wireguard:
            print(f"  Client IP  : {', '.join(plan['wireguard']['client_ips'])}")
        print(f"  ttyd       : {args.ttyd}")
        print(f"  code-server: {args.code_server}")
        print(f"  docker     : {not args.no_docker}")
        print(f"  swap       : {args.swap_gb} GB")
        print("  Seterusnya : vpsforge build --out <folder> --provider " + args.provider)
    return 0


def cmd_build(args: argparse.Namespace) -> int:
    summary = build_bundle(
        out_dir=args.out,
        provider_id=args.provider,
        hostname=args.hostname,
        username=args.username,
        wireguard=not args.no_wireguard,
        wg_clients=args.clients,
        ttyd=args.ttyd,
        code_server=args.code_server,
        docker=not args.no_docker,
        production=not args.no_production,
        keepalive=not args.no_keepalive,
        keepalive_mb=args.keepalive_mb,
        keepalive_cpu_pct=args.keepalive_cpu_pct,
        swap_gb=args.swap_gb,
        endpoint=args.endpoint,
        ssh_comment=args.ssh_comment,
        overwrite=args.overwrite,
        validate=not args.no_validate,
    )
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    ok = summary.get("cloud_init", {}).get("ok", False)
    print(f"\n[vpsforge] bundle siap di {args.out} - cloud-init sah: {ok}")
    if summary.get("ttyd", {}).get("enabled"):
        print(f"[vpsforge] ttyd        : admin / {summary['ttyd']['password']} (port 7681)")
    if summary.get("code_server", {}).get("enabled"):
        print(f"[vpsforge] code-server : {summary['code_server']['password']} (port 8080)")
    return 0 if ok else 2


def cmd_validate(args: argparse.Namespace) -> int:
    text = Path(args.file).read_text(encoding="utf-8")
    schema = None if args.no_network else fetch_cloudinit_schema()
    res = validate_cloud_config(text, schema)
    if args.json:
        print(json.dumps(res, indent=2, ensure_ascii=False))
    else:
        print(f"Status     : {'SAH' if res['ok'] else 'TIDAK SAH'}")
        print(f"Modul      : {', '.join(res['modules'])}")
        for e in res["errors"]:
            print(f"RALAT      : {e}")
        for w in res["warnings"]:
            print(f"AMARAN     : {w}")
    return 0 if res["ok"] else 1


def cmd_endpoint(args: argparse.Namespace) -> int:
    bundle = Path(args.bundle)
    wg_dir = bundle / "wg"
    if not wg_dir.exists():
        print(f"RALAT: {wg_dir} tidak wujud", file=sys.stderr)
        return 1
    count = 0
    for f in sorted(wg_dir.glob("*.conf")):
        text = f.read_text(encoding="utf-8")
        lines = []
        for line in text.splitlines():
            if line.startswith("Endpoint ="):
                lines.append(f"Endpoint = {args.ip}:{args.port}")
            else:
                lines.append(line)
        f.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
        count += 1
    print(f"[vpsforge] {count} fail client dikemas kini -> {args.ip}:{args.port}")
    return 0


def _oci_mod():
    from . import oci as oci_mod

    return oci_mod


def cmd_oci_overview(args: argparse.Namespace) -> int:
    oci = _oci_mod()
    cfg = oci.load_config(profile=args.profile, config_file=args.config)
    out = {
        "overview": oci.tenancy_overview(cfg),
        "limits": oci.compute_limits(cfg),
        "instances": oci.list_instances(cfg),
        "public_subnet": oci.get_public_subnet(cfg),
    }
    print(json.dumps(out, indent=2, ensure_ascii=False, default=str))
    return 0


def cmd_oci_allow(args: argparse.Namespace) -> int:
    oci = _oci_mod()
    cfg = oci.load_config(profile=args.profile, config_file=args.config)
    sub = oci.get_public_subnet(cfg)
    if not sub:
        print("RALAT: tiada public subnet", file=sys.stderr)
        return 1
    results = []
    for sl_id in sub["security_list_ids"]:
        results.append(oci.ensure_ingress_rule(
            cfg, sl_id, protocol=str(args.protocol), port=args.port,
            source=args.source, description=args.description,
        ))
    print(json.dumps({"subnet": sub["name"], "results": results}, indent=2))
    return 0


def cmd_oci_launch(args: argparse.Namespace) -> int:
    oci = _oci_mod()
    cfg = oci.load_config(profile=args.profile, config_file=args.config)
    pub_ssh = Path(args.ssh_pub).read_text(encoding="utf-8").strip()
    attempts = max(1, args.attempts)
    last_err = None
    for n in range(1, attempts + 1):
        try:
            res = oci.launch_instance(
                cfg,
                display_name=args.name,
                shape=args.shape,
                ocpus=args.ocpus,
                memory_in_gbs=args.memory_gbs,
                boot_volume_size_in_gbs=args.boot_gb,
                ssh_public_key=pub_ssh,
                cloud_config_path=args.cloud_config,
            )
            print(json.dumps({"attempt": n, "launched": res}, indent=2, default=str))
            if args.wait:
                running = oci.wait_for_running(cfg, res["id"], timeout=args.timeout)
                print(json.dumps({"running": running}, indent=2, default=str))
            return 0
        except Exception as e:  # noqa: BLE001
            if oci.is_capacity_error(e):
                last_err = f"{type(e).__name__}: {e}"
                print(f"[percubaan {n}/{attempts}] kapasiti tiada, menunggu {args.interval}s ...",
                      file=sys.stderr)
                if n < attempts:
                    import time

                    time.sleep(args.interval)
                continue
            print(f"RALAT: {type(e).__name__}: {str(e)[:1500]}", file=sys.stderr)
            return 1
    print(f"GAGAL selepas {attempts} percubaan: {last_err}", file=sys.stderr)
    return 2


def cmd_oci_status(args: argparse.Namespace) -> int:
    oci = _oci_mod()
    cfg = oci.load_config(profile=args.profile, config_file=args.config)
    if args.instance_id:
        inst = oci.get_instance(cfg, args.instance_id)
        inst["public_ip"] = oci.get_instance_ip(cfg, args.instance_id)
    else:
        inst = oci.list_instances(cfg)
    print(json.dumps(inst, indent=2, ensure_ascii=False, default=str))
    return 0


def cmd_oci_action(args: argparse.Namespace) -> int:
    oci = _oci_mod()
    cfg = oci.load_config(profile=args.profile, config_file=args.config)
    res = oci.instance_action(cfg, args.instance_id, args.action.upper())
    print(json.dumps(res, indent=2))
    return 0


def cmd_doctor(args: argparse.Namespace) -> int:
    import shutil

    tools = ["python", "ssh", "git", "curl", "docker", "bash"]
    out = {}
    for t in tools:
        out[t] = shutil.which(t) or "MISSING"
    try:
        import yaml  # noqa: F401
        out["pyyaml"] = "OK"
    except Exception:
        out["pyyaml"] = "MISSING"
    try:
        import cryptography  # noqa: F401
        out["cryptography"] = "OK"
    except Exception:
        out["cryptography"] = "MISSING"
    print(json.dumps(out, indent=2))
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="vpsforge",
        description="Bina VPS percuma: katalog penyedia, kunci, cloud-init, WireGuard, Terraform.",
    )
    p.add_argument("--version", action="version", version=f"vpsforge {VERSION}")
    sub = p.add_subparsers(dest="cmd", required=True)

    c = sub.add_parser("catalog", help="Senarai penyedia VPS/compute percuma")
    c.add_argument("--json", action="store_true")
    c.add_argument("--kind", default=None, help="vps|credits|dev|ci|static|tool")
    c.set_defaults(func=cmd_catalog)

    k = sub.add_parser("keys", help="Jana pasangan kunci SSH ed25519 (OpenSSH)")
    k.add_argument("--dir", default="keys")
    k.add_argument("--name", default="id_ed25519")
    k.add_argument("--comment", default="vpsforge")
    k.add_argument("--overwrite", action="store_true")
    k.set_defaults(func=cmd_keys)

    pl = sub.add_parser("plan", help="Cetak pelan deployment (tiada fail ditulis)")
    pl.add_argument("--provider", default="oracle")
    pl.add_argument("--hostname", default="vpsforge")
    pl.add_argument("--username", default="ubuntu")
    pl.add_argument("--wireguard", action="store_true", default=True)
    pl.add_argument("--no-wireguard", dest="wireguard", action="store_false")
    pl.add_argument("--clients", type=int, default=2)
    pl.add_argument("--ttyd", action="store_true")
    pl.add_argument("--code-server", action="store_true")
    pl.add_argument("--no-docker", action="store_true")
    pl.add_argument("--swap-gb", type=int, default=2)
    pl.add_argument("--json", action="store_true")
    pl.set_defaults(func=cmd_plan)

    b = sub.add_parser("build", help="Bina bundle deployment lengkap")
    b.add_argument("--out", required=True)
    b.add_argument("--provider", default="oracle")
    b.add_argument("--hostname", default="vpsforge")
    b.add_argument("--username", default="ubuntu")
    b.add_argument("--no-wireguard", action="store_true")
    b.add_argument("--clients", type=int, default=2)
    b.add_argument("--ttyd", action="store_true")
    b.add_argument("--code-server", action="store_true")
    b.add_argument("--no-docker", action="store_true")
    b.add_argument("--no-production", action="store_true",
                    help="Langkau profil production (sysctl/fail2ban/unattended-upgrades/healthcheck)")
    b.add_argument("--no-keepalive", action="store_true",
                    help="Langkau keepalive anti idle-reclaim Oracle + backup harian")
    b.add_argument("--keepalive-mb", type=int, default=3072,
                    help="Memori (MB) yang ditahan oleh keepalive (default 3072)")
    b.add_argument("--keepalive-cpu-pct", type=float, default=25.0,
                    help="Sasaran purata CPU % untuk keepalive (default 25.0)")
    b.add_argument("--swap-gb", type=int, default=2)
    b.add_argument("--endpoint", default=None, help="cth: 1.2.3.4:51820")
    b.add_argument("--ssh-comment", default="vpsforge")
    b.add_argument("--overwrite", action="store_true")
    b.add_argument("--no-validate", action="store_true")
    b.set_defaults(func=cmd_build)

    v = sub.add_parser("validate", help="Semak fail cloud-config")
    v.add_argument("--file", required=True)
    v.add_argument("--no-network", action="store_true")
    v.add_argument("--json", action="store_true")
    v.set_defaults(func=cmd_validate)

    e = sub.add_parser("endpoint", help="Ganti Endpoint dalam semua wg client conf")
    e.add_argument("--bundle", required=True)
    e.add_argument("--ip", required=True)
    e.add_argument("--port", type=int, default=51820)
    e.set_defaults(func=cmd_endpoint)

    # --- OCI ---
    o = sub.add_parser("oci-overview", help="Ringkasan tenancy OCI (limit, instance, subnet)")
    o.add_argument("--profile", default="DEFAULT")
    o.add_argument("--config", default=None)
    o.set_defaults(func=cmd_oci_overview)

    oa = sub.add_parser("oci-allow", help="Tambah ingress rule (UDP/TCP) pada public subnet")
    oa.add_argument("--profile", default="DEFAULT")
    oa.add_argument("--config", default=None)
    oa.add_argument("--protocol", default="17", help="17=UDP, 6=TCP")
    oa.add_argument("--port", type=int, default=51820)
    oa.add_argument("--source", default="0.0.0.0/0")
    oa.add_argument("--description", default="wireguard")
    oa.set_defaults(func=cmd_oci_allow)

    ol = sub.add_parser("oci-launch", help="Cipta VM OCI (dengan retry kapasiti)")
    ol.add_argument("--profile", default="DEFAULT")
    ol.add_argument("--config", default=None)
    ol.add_argument("--name", default="vpsforge-1")
    ol.add_argument("--shape", default="VM.Standard.A1.Flex")
    ol.add_argument("--ocpus", type=int, default=2)
    ol.add_argument("--memory-gbs", type=int, default=12)
    ol.add_argument("--boot-gb", type=int, default=50)
    ol.add_argument("--ssh-pub", required=True, help="laluan fail public key SSH")
    ol.add_argument("--cloud-config", default=None, help="laluan cloud-config.yaml")
    ol.add_argument("--attempts", type=int, default=1)
    ol.add_argument("--interval", type=int, default=30)
    ol.add_argument("--wait", action="store_true")
    ol.add_argument("--timeout", type=int, default=900)
    ol.set_defaults(func=cmd_oci_launch)

    osr = sub.add_parser("oci-status", help="Status instance OCI (semua atau satu)")
    osr.add_argument("--profile", default="DEFAULT")
    osr.add_argument("--config", default=None)
    osr.add_argument("--instance-id", default=None)
    osr.set_defaults(func=cmd_oci_status)

    oac = sub.add_parser("oci-action", help="Tindakan pada instance OCI")
    oac.add_argument("--profile", default="DEFAULT")
    oac.add_argument("--config", default=None)
    oac.add_argument("--instance-id", required=True)
    oac.add_argument("--action", required=True,
                      choices=["start", "stop", "reset", "softreset", "softstop", "terminate"])
    oac.set_defaults(func=cmd_oci_action)

    d = sub.add_parser("doctor", help="Semak alat tempatan yang tersedia")
    d.set_defaults(func=cmd_doctor)
    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
