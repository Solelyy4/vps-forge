"""Bina bundle deployment (cloud-config, kunci, skrip, terraform, README)."""

from __future__ import annotations

import json
import os
import secrets
import textwrap
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional

import yaml

from .cloudinit import (
    build_client_conf,
    build_cloud_config,
    build_terraform,
)
from .keys import write_keypair
from .net import IPPlan, gen_wg_key, pub_from_priv, wireguard_psk

WIB = timezone(timedelta(hours=7))
SCHEMA_URL = (
    "https://raw.githubusercontent.com/canonical/cloud-init/main/"
    "cloudinit/config/schemas/schema-cloud-config-v1.json"
)


def now_wib() -> str:
    return datetime.now(WIB).strftime("%Y-%m-%d %H:%M:%S WIB")


def fetch_cloudinit_schema(timeout: int = 30) -> Optional[dict]:
    """Ambil skema cloud-init rasmi. Pulangkan None jika tiada rangkaian."""
    try:
        import urllib.request

        req = urllib.request.Request(SCHEMA_URL, headers={"User-Agent": "vpsforge"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8"))
    except Exception:
        return None


def validate_cloud_config(text: str, schema: Optional[dict] = None) -> Dict[str, Any]:
    """Semak cloud-config: mesti mula #cloud-config, YAML sah, dan (jika ada
    skema) nama modul dikenal oleh cloud-init."""
    result: Dict[str, Any] = {"ok": False, "errors": [], "warnings": [], "modules": []}
    if not text.startswith("#cloud-config"):
        result["errors"].append("Fail mesti bermula dengan baris '#cloud-config'")
        return result
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as e:
        result["errors"].append(f"YAML tidak sah: {e}")
        return result
    if not isinstance(data, dict):
        result["errors"].append("Kandungan cloud-config bukan mapping")
        return result

    allowed_ci = None
    if schema:
        props = schema.get("properties", {})
        allowed_ci = set(props.keys())
        for k in data.keys():
            if allowed_ci and k not in allowed_ci:
                result["errors"].append(f"Kunci tidak dikenal oleh cloud-init: {k}")
            result["modules"].append(k)
        try:
            from jsonschema import Draft4Validator  # type: ignore

            v = Draft4Validator(schema)
            for e in list(v.iter_errors(data))[:20]:
                result["errors"].append(
                    f"skema cloud-init {list(e.path) or 'root'}: {e.message[:300]}"
                )

        except ImportError:
            result["warnings"].append(
                "jsonschema tidak dipasang; semakan skema penuh dilangkau"
            )
    else:
        result["warnings"].append(
            "Skema cloud-init tidak dapat diambil; hanya semakan YAML asas dilakukan"
        )
        result["modules"] = list(data.keys())

    # semakan asas modul wajib
    if "users" not in data:
        result["warnings"].append("Tiada 'users' - root SSH mungkin tidak dikonfigurasi")
    if "runcmd" in data and not isinstance(data["runcmd"], list):
        result["errors"].append("'runcmd' mesti list")

    result["ok"] = len(result["errors"]) == 0
    return result


def build_bundle(
    out_dir: str,
    provider_id: str = "oracle",
    hostname: str = "vpsforge",
    username: str = "ubuntu",
    wireguard: bool = True,
    wg_clients: int = 2,
    ttyd: bool = False,
    code_server: bool = False,
    docker: bool = True,
    production: bool = True,
    keepalive: bool = True,
    keepalive_mb: int = 3072,
    keepalive_cpu_pct: float = 25.0,
    swap_gb: int = 2,
    endpoint: Optional[str] = None,
    ssh_comment: str = "vpsforge",
    overwrite: bool = False,
    validate: bool = True,
) -> Dict[str, Any]:
    out = Path(out_dir)
    if out.exists() and not overwrite and any(out.iterdir()):
        raise FileExistsError(f"{out} tidak kosong (guna overwrite=True)")
    out.mkdir(parents=True, exist_ok=True)
    (out / "keys").mkdir(exist_ok=True)
    (out / "wg").mkdir(exist_ok=True)

    summary: Dict[str, Any] = {
        "generated_at": now_wib(),
        "provider": provider_id,
        "hostname": hostname,
        "username": username,
        "files": [],
        "production": bool(production),
        "keepalive": {"enabled": bool(keepalive and production), "mem_mb": keepalive_mb,
                       "cpu_target_pct": keepalive_cpu_pct},
        "ttyd": {"enabled": False, "port": 7681, "user": "admin", "password": None},
        "code_server": {"enabled": False, "port": 8080, "password": None},
    }

    ssh = write_keypair(str(out / "keys"), "id_ed25519", comment=ssh_comment, overwrite=True)
    summary["ssh_public_key"] = ssh["public_openssh"]
    summary["ssh_fingerprint"] = ssh["fingerprint"]

    wg_data: Optional[Dict[str, Any]] = None
    wg_client_files: List[str] = []
    if wireguard:
        ip_plan = IPPlan()
        server_keys = gen_wg_key()
        clients = ip_plan.clients(max(1, wg_clients))
        peers = []
        for i, ip in enumerate(clients, 1):
            ck = gen_wg_key()
            psk = wireguard_psk()
            peers.append(
                {
                    "name": f"client-{i}",
                    "private_key": ck.private,
                    "public_key": ck.public,
                    "preshared_key": psk,
                    "address": f"{ip}/32",
                    "allowed_ips": f"{ip}/32",
                }
            )
        wg_data = {
            "private_key": server_keys.private,
            "public_key": server_keys.public,
            "address": "10.66.66.1/24",
            "listen_port": 51820,
            "peers": peers,
        }
        summary["wg_server_public_key"] = server_keys.public
        client_files = []
        for p in peers:
            conf = build_client_conf(
                private_key=p["private_key"],
                address=p["address"],
                server_public_key=server_keys.public,
                endpoint=endpoint or "REPLACE_ENDPOINT_IP:51820",
                preshared_key=p["preshared_key"],
            )
            name = f"wg/{p['name']}.conf"
            (out / name).write_text(conf, encoding="utf-8", newline="\n")
            wg_client_files.append(name)
            client_files.append(
                {
                    "name": p["name"],
                    "address": p["address"],
                    "file": name,
                    "public_key": p["public_key"],
                }
            )
        summary["wg_clients"] = client_files

    ttyd_password = secrets.token_urlsafe(12) if ttyd else None
    code_server_password = secrets.token_urlsafe(12) if code_server else None
    summary["ttyd"] = {"enabled": bool(ttyd), "port": 7681, "user": "admin", "password": ttyd_password}
    summary["code_server"] = {
        "enabled": bool(code_server),
        "port": 8080,
        "password": code_server_password,
    }

    cloud_config = build_cloud_config(
        ssh_authorized_keys=[ssh["public_openssh"]],
        hostname=hostname,
        username=username,
        wireguard=wg_data,
        ttyd=ttyd,
        ttyd_password=ttyd_password,
        code_server=code_server,
        code_server_password=code_server_password,
        docker=docker,
        production=production,
        keepalive=keepalive,
        keepalive_mb=keepalive_mb,
        keepalive_cpu_pct=keepalive_cpu_pct,
        swap_gb=swap_gb,
    )
    cc_path = out / "cloud-config.yaml"
    cc_path.write_text(cloud_config, encoding="utf-8", newline="\n")

    schema = fetch_cloudinit_schema() if validate else None
    vres = validate_cloud_config(cloud_config, schema)
    summary["cloud_init"] = vres

    # Terraform untuk oracle/gcp
    if provider_id == "oracle":
        tf = build_terraform(ssh_public_key=ssh["public_openssh"])
        (out / "main.tf").write_text(tf, encoding="utf-8", newline="\n")
        (out / "terraform.tfvars.example").write_text(
            textwrap.dedent(
                """\
                # Ganti nilai di bawah dengan OCID sebenar dari OCI Console
                subnet_id = "ocid1.subnet.oc1..REPLACE_ME"
                """
            ),
            encoding="utf-8",
            newline="\n",
        )
    elif provider_id == "gcp":
        (out / "startup-script.sh").write_text(
            "#!/bin/bash\n# Di GCP: Metadata -> Startup script (cloud-config perlu metadata user-data)\n",
            encoding="utf-8",
            newline="\n",
        )

    # README
    readme = _bundle_readme(summary, provider_id, wireguard)
    (out / "README.md").write_text(readme, encoding="utf-8", newline="\n")
    (out / "manifest.json").write_text(
        json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8", newline="\n"
    )

    for root, _dirs, files in os.walk(out):
        for f in files:
            p = Path(root) / f
            summary["files"].append(str(p.relative_to(out)).replace("\\", "/"))

    # tulis semula manifest dengan senarai fail penuh
    (out / "manifest.json").write_text(
        json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8", newline="\n"
    )
    return summary


def _bundle_readme(summary: Dict[str, Any], provider_id: str, wireguard: bool) -> str:
    lines: List[str] = []
    lines.append(f"# vpsforge bundle - {provider_id}")
    lines.append("")
    lines.append(f"- Dijana: {summary['generated_at']}")
    lines.append(f"- Hostname: `{summary['hostname']}`")
    lines.append(f"- User SSH: `{summary['username']}`")
    lines.append("")
    lines.append("## Fail")
    lines.append("- `cloud-config.yaml` - tampal ke ruangan cloud-init / user-data VM")
    lines.append("- `keys/id_ed25519` - private key SSH (jangan kongsi)")
    lines.append("- `keys/id_ed25519.pub` - public key SSH")
    lines.append("- `main.tf` - Terraform untuk OCI (jika provider oracle)")
    lines.append("- `wg/client-*.conf` - konfigurasi WireGuard client")
    lines.append("- `README.md` - fail ini")
    lines.append("- `manifest.json` - ringkasan mesin")
    lines.append("")
    lines.append("## Public key SSH (untuk tampal)")
    lines.append("```")
    lines.append(summary["ssh_public_key"])
    lines.append("```")
    lines.append(f"Fingerprint: `{summary['ssh_fingerprint']}`")
    lines.append("")
    lines.append("## Pilihan A - Console (tanpa terminal)")
    lines.append(f"1. Daftar akaun percuma di penyedia ({provider_id}).")
    lines.append("2. Create instance: Ubuntu 24.04, Always Free shape.")
    lines.append("3. Buka \"Advanced options\" -> \"Management\" -> \"Initialization script\" (OCI)")
    lines.append("   atau \"Metadata -> User data\" dan tampal kandungan `cloud-config.yaml`.")
    lines.append("4. Masukkan public key SSH di atas.")
    lines.append("5. Create. VM akan menjalankan cloud-init secara automatik.")
    lines.append("")
    lines.append("## Pilihan B - Terraform (OCI)")
    lines.append("```bash")
    lines.append("cd <bundle>")
    lines.append("terraform init")
    lines.append("terraform apply -var-file=terraform.tfvars")
    lines.append("```")
    lines.append("")
    lines.append("## Selepas VM hidup")
    lines.append("```bash")
    lines.append(f"ssh -i keys/id_ed25519 {summary['username']}@<IP_AWAM>")
    lines.append("```")
    lines.append("Semakan bootstrap:")
    lines.append("```bash")
    lines.append("cat /var/log/vpsforge-bootstrap.log")
    lines.append("sudo cat /var/log/cloud-init-output.log | tail -n 50")
    lines.append("sudo wg show")
    lines.append("sudo ufw status verbose")
    lines.append("```")
    lines.append("")
    if wireguard:
        lines.append("## WireGuard")
        lines.append(f"- Server public key: `{summary['wg_server_public_key']}`")
        lines.append("- Fail client ada di `wg/client-*.conf`")
        lines.append("- Di peranti client, import fail `wg/client-1.conf` ke aplikasi WireGuard")
        lines.append("  (atau `wg-quick up ./wg/client-1.conf`).")
        lines.append("- `Endpoint` dalam fail client masih `REPLACE_ENDPOINT_IP:51820`;")
        lines.append("  ganti dengan IP awam VM selepas VM dicipta, atau guna:")
        lines.append("  `vpsforge endpoint --bundle . --ip <IP_AWAM>`")
        lines.append("")
    if summary.get("ttyd", {}).get("enabled"):
        t = summary["ttyd"]
        lines.append("## ttyd (terminal web)")
        lines.append(f"- URL: `http://<IP_AWAM>:{t['port']}`")
        lines.append(f"- Login: `{t['user']}` / `{t['password']}`")
        lines.append("- Port ini terbuka pada firewall; tukar atau kunci segera selepas login.")
        lines.append("")
    if summary.get("code_server", {}).get("enabled"):
        c = summary["code_server"]
        lines.append("## code-server (VS Code web)")
        lines.append(f"- URL: `http://<IP_AWAM>:{c['port']}`")
        lines.append(f"- Password: `{c['password']}`")
        lines.append("- Port ini terbuka pada firewall; tukar atau kunci segera selepas login.")
        lines.append("")
    return "\n".join(lines) + "\n"
