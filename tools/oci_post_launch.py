"""Pengesahan pasca-launch: kemas kini endpoint WireGuard, tunggu SSH, jalankan semakan bukti.

Guna:
  python tools/oci_post_launch.py --bundle bundle-oci \
      --state tools/oci_launch_state.json --out tools/post_launch_evidence.json \
      --wait-seconds 1500
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def now_utc() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def ssh_cmd(key: str, user: str, ip: str, remote: str, timeout: int = 60) -> dict:
    cmd = [
        "ssh", "-o", "BatchMode=yes", "-o", f"ConnectTimeout={timeout}",
        "-o", "StrictHostKeyChecking=no", "-o", "UserKnownHostsFile=/dev/null",
        "-i", key, f"{user}@{ip}", remote,
    ]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout + 30)
        return {"ok": r.returncode == 0, "exit": r.returncode,
                "stdout": r.stdout, "stderr": r.stderr}
    except subprocess.TimeoutExpired as e:
        return {"ok": False, "exit": -1, "stdout": e.stdout or "", "stderr": "timeout"}


def update_wg_endpoint(bundle: Path, ip: str, port: int = 51820) -> int:
    n = 0
    for f in sorted((bundle / "wg").glob("*.conf")):
        text = f.read_text(encoding="utf-8")
        lines = []
        for line in text.splitlines():
            if line.startswith("Endpoint ="):
                lines.append(f"Endpoint = {ip}:{port}")
            else:
                lines.append(line)
        f.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
        n += 1
    return n


def resolve_public_ip(state: dict, timeout_s: int = 600) -> tuple:
    """Ambil public_ip dari state; jika belum ada, tanya OCI API berdasarkan instance id."""
    running = state.get("running") or state.get("launched") or {}
    inst_id = running.get("id") or state.get("launched", {}).get("id")
    ip = running.get("public_ip")
    if ip:
        return running, ip
    if not inst_id:
        return running, None
    try:
        from vpsforge import oci
    except Exception as e:  # noqa: BLE001
        print(f"[post-launch] tidak dapat import vpsforge.oci: {e}", file=sys.stderr)
        return running, None
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        try:
            cfg = oci.load_config()
            ip = oci.get_instance_ip(cfg, inst_id)
            if ip:
                running = dict(running)
                running["public_ip"] = ip
                return running, ip
        except Exception as e:  # noqa: BLE001
            print(f"[post-launch] ralat semasa resolve IP: {type(e).__name__}: {e}",
                  file=sys.stderr)
        time.sleep(10)
    return running, None


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bundle", default="bundle-oci")
    ap.add_argument("--state", default="tools/oci_launch_state.json")
    ap.add_argument("--out", default="tools/post_launch_evidence.json")
    ap.add_argument("--wait-seconds", type=int, default=1500)
    ap.add_argument("--resolve-ip-seconds", type=int, default=900)
    ap.add_argument("--port", type=int, default=51820)
    args = ap.parse_args()

    bundle = Path(args.bundle)
    state = json.loads(Path(args.state).read_text(encoding="utf-8"))
    running, ip = resolve_public_ip(state, timeout_s=args.resolve_ip_seconds)
    if not ip:
        print("RALAT: tiada public_ip dalam state dan gagal resolve melalui OCI API",
              file=sys.stderr)
        return 2
    manifest = json.loads((bundle / "manifest.json").read_text(encoding="utf-8"))
    user = manifest.get("username", "ubuntu")
    key = str((bundle / "keys" / "id_ed25519").resolve())

    n = update_wg_endpoint(bundle, ip, args.port)
    print(f"[post-launch] {n} fail WireGuard dikemas kini -> {ip}:{args.port}", flush=True)

    evidence: dict = {
        "time_utc": now_utc(),
        "instance": {"name": running.get("name"), "id": running.get("id"),
                      "shape": running.get("shape"), "public_ip": ip},
        "ssh": {},
        "wg_endpoint_files": n,
    }

    deadline = time.time() + args.wait_seconds
    attempt = 0
    ssh_ok = False
    while time.time() < deadline:
        attempt += 1
        res = ssh_cmd(key, user, ip, "echo SSH_READY", timeout=20)
        if res["ok"] and "SSH_READY" in res["stdout"]:
            ssh_ok = True
            evidence["ssh"]["connect_attempts"] = attempt
            break
        time.sleep(10)
    if not ssh_ok:
        evidence["ssh"]["error"] = f"SSH tidak tersedia selepas {args.wait_seconds}s ({attempt} cubaan)"
        Path(args.out).write_text(json.dumps(evidence, indent=2, ensure_ascii=False),
                                   encoding="utf-8")
        print("[post-launch] GAGAL: " + evidence["ssh"]["error"], file=sys.stderr)
        return 1

    # Tunggu cloud-init selesai (maks ~20 minit)
    ci_deadline = time.time() + 1200
    last_status = ""
    while time.time() < ci_deadline:
        res = ssh_cmd(key, user, ip, "cloud-init status --wait 2>&1; echo EXIT=$?",
                       timeout=120)
        last_status = (res["stdout"] or "") + (res["stderr"] or "")
        if "status: done" in last_status or "status: error" in last_status:
            break
        time.sleep(15)
    evidence["cloud_init"] = {"stdout": last_status.strip()[-2000:],
                               "time_utc": now_utc()}

    checks = {
        "hostname": "hostname",
        "os": "cat /etc/os-release | head -n 2",
        "kernel": "uname -r",
        "cpu_mem_disk": "nproc; free -m | head -n 2; df -h / | tail -n 1",
        "bootstrap_log": "cat /var/log/vpsforge-bootstrap.log 2>&1",
        "ufw": "sudo ufw status verbose",
        "wg": "sudo wg show",
        "wireguard_service": "systemctl is-active wg-quick@wg0",
        "docker": "docker --version; systemctl is-active docker",
        "fail2ban": "systemctl is-active fail2ban",
        "unattended": "systemctl is-active unattended-upgrades",
        "health_timer": "systemctl is-active vpsforge-healthcheck.timer",
        "keepalive": "systemctl is-active vpsforge-keepalive.service",
        "keepalive_log": "sudo tail -n 5 /var/log/vpsforge-keepalive.log 2>&1",
        "health_json": "cat /var/log/vpsforge-health.json 2>&1",
        "sysctl_bbr": "sysctl net.ipv4.tcp_congestion_control net.core.default_qdisc",
        "swap": "swapon --show",
        "listening": "sudo ss -ltnup | head -n 30",
        "fail2ban_jail": "sudo fail2ban-client status sshd 2>&1 | head -n 12",
        "ttyd": "systemctl is-active ttyd",
        "backups": "sudo ls -la /var/backups/vpsforge 2>&1",
        "uptime": "uptime",
    }
    results = {}
    for name, cmd in checks.items():
        r = ssh_cmd(key, user, ip, cmd, timeout=60)
        results[name] = {"ok": r["ok"], "exit": r["exit"],
                          "stdout": r["stdout"].strip(), "stderr": r["stderr"].strip()}
        print(f"[post-launch] {name}: exit={r['exit']}", flush=True)
    evidence["checks"] = results
    evidence["finished_utc"] = now_utc()
    Path(args.out).write_text(json.dumps(evidence, indent=2, ensure_ascii=False),
                               encoding="utf-8")
    print(f"[post-launch] bukti disimpan: {args.out}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
