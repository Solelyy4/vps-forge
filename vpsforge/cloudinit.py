"""Penjana cloud-init / cloud-config untuk VM Ubuntu 24.04."""

from __future__ import annotations

import secrets
from typing import Any, Dict, List, Optional


def _indent(text: str, n: int) -> str:
    pad = " " * n
    return "\n".join(pad + line if line else line for line in text.splitlines())


def _write_file(path: str, content: str, permissions: str = "0644") -> List[str]:
    lines = [
        f"  - path: {path}",
        f"    permissions: '{permissions}'",
        "    content: |",
    ]
    body = content.rstrip("\n")
    if body:
        lines.append(_indent(body, 6))
    else:
        lines.append("      ")
    return lines


def keepalive_script(
    mem_mb: int = 3072,
    cpu_target_pct: float = 25.0,
    interval_s: int = 60,
    backup_keep: int = 7,
) -> str:
    """Skrip keepalive untuk mengelak Oracle Always Free idle reclamation.

    Syarat rasmi Oracle (semua benar selama 7 hari -> reclaim):
      - p95 CPU < 20%
      - network < 20%
      - memory < 20% (A1 sahaja)

    Oleh itu skrip ini memastikan CPU purata ~cpu_target_pct (lalai 25%, melebihi 20%)
    DAN memori terkomited ~mem_mb (lalai 3072 MB = 25% daripada 12 GB).
    Tiada trafik rangkaian keluar dijana.
    Ia juga membuat backup ringan konfigurasi kritikal ke /var/backups/vpsforge.
    """
    return f"""#!/bin/bash
# vpsforge keepalive: elak Oracle Always Free idle reclamation
# Syarat reclaim: p95 CPU < 20% DAN network < 20% DAN memori < 20% (A1) selama 7 hari.
# Skrip ini mengekalkan CPU dan memori DI ATAS 20% supaya syarat "idle" TIDAK dipenuhi.
set -euo pipefail
MEM_MB={int(mem_mb)}
CPU_TARGET={float(cpu_target_pct)}
INTERVAL={int(interval_s)}
BACKUP_KEEP={int(backup_keep)}
LOG=/var/log/vpsforge-keepalive.log
STATE=/var/lib/vpsforge/keepalive
mkdir -p "$STATE" /var/backups/vpsforge

log() {{ echo "$(date -u +%Y-%m-%dT%H:%M:%SZ) $*" >> "$LOG"; }}

# 1) Tahan memori terkomited (halaman disentuh supaya dihitung sebagai used)
cat > "$STATE/hold.py" <<'PY'
import ctypes, os, signal, sys, time
mb = int(sys.argv[1])
size = mb * 1024 * 1024
buf = ctypes.create_string_buffer(size)
page = os.sysconf("SC_PAGE_SIZE")
for off in range(0, size, page):
    buf[off] = b"\\x01"
stop = False
def handler(*_a):
    global stop
    stop = True
signal.signal(signal.SIGTERM, handler)
signal.signal(signal.SIGINT, handler)
while not stop:
    time.sleep(1)
PY
if ! pgrep -f "$STATE/hold.py" >/dev/null 2>&1; then
  nohup python3 "$STATE/hold.py" "$MEM_MB" >> "$LOG" 2>&1 &
  log "memori hold dimulakan: ${{MEM_MB}} MB pid=$!"
fi

# 2) Backup ringan konfigurasi kritikal (setiap 60 kitaran ~1 jam)
COUNTER_FILE="$STATE/counter"
c=$(cat "$COUNTER_FILE" 2>/dev/null || echo 0)
c=$(( c + 1 ))
echo "$c" > "$COUNTER_FILE"
if [ $(( c % 60 )) -eq 0 ]; then
  TS=$(date -u +%Y%m%dT%H%M%SZ)
  OUT="/var/backups/vpsforge/backup-$TS.tar.gz"
  tar -czf "$OUT" --ignore-failed-read \\
    /etc/wireguard /etc/ssh/sshd_config.d /etc/sysctl.d/99-vpsforge.conf \\
    /etc/systemd/system/vpsforge-healthcheck.service \\
    /etc/fail2ban/jail.d /etc/docker/daemon.json 2>/dev/null || true
  chmod 600 "$OUT" 2>/dev/null || true
  ls -1t /var/backups/vpsforge/backup-*.tar.gz 2>/dev/null | tail -n +$(( BACKUP_KEEP + 1 )) | xargs -r rm -f
  log "backup selesai: $OUT ($(stat -c %s "$OUT" 2>/dev/null || echo 0) bytes)"
fi

# 3) Log kesehatan ringkas setiap kitaran
LOAD=$(awk '{{print $1}}' /proc/loadavg)
MEMAV=$(awk '/MemAvailable/{{print $2}}' /proc/meminfo)
log "tick load=$LOAD mem_avail_kb=$MEMAV"

# 4) Bakar CPU sehingga sasaran setiap INTERVAL saat (purata CPU_TARGET%)
python3 - "$CPU_TARGET" "$INTERVAL" <<'PY'
import sys, time
target = float(sys.argv[1]); interval = float(sys.argv[2])
busy = interval * target / 100.0
end = time.monotonic() + busy
x = 1
while time.monotonic() < end:
    for _ in range(2000):
        x = (x * 1103515245 + 12345) & 0x7FFFFFFF
rest = interval - busy
if rest > 0:
    time.sleep(rest)
PY
"""


def build_wireguard_conf(wg: Dict[str, Any]) -> str:
    listen = wg.get("listen_port", 51820)
    address = wg.get("address", "10.66.66.1/24")
    iface = wg.get("iface", "$(ip route show default | awk '{print $5; exit}')")
    lines = [
        "[Interface]",
        f"Address = {address}",
        f"ListenPort = {listen}",
        f"PrivateKey = {wg['private_key']}",
    ]
    if wg.get("post_up"):
        lines.append(f"PostUp = {wg['post_up']}")
    else:
        lines.append("PostUp = sysctl -w net.ipv4.ip_forward=1")
        lines.append(
            f"PostUp = iptables -A FORWARD -i %i -j ACCEPT; iptables -t nat -A POSTROUTING -o {iface} -j MASQUERADE"
        )
        lines.append(
            f"PostDown = iptables -D FORWARD -i %i -j ACCEPT; iptables -t nat -D POSTROUTING -o {iface} -j MASQUERADE"
        )
    for p in wg.get("peers", []):
        lines.append("")
        lines.append(f"# {p.get('name', 'peer')}")
        lines.append("[Peer]")
        lines.append(f"PublicKey = {p['public_key']}")
        if p.get("preshared_key"):
            lines.append(f"PresharedKey = {p['preshared_key']}")
        lines.append(f"AllowedIPs = {p.get('allowed_ips', '10.66.66.0/24')}")
    return "\n".join(lines) + "\n"


def build_client_conf(private_key: str, address: str, server_public_key: str,
                       endpoint: str, preshared_key: Optional[str] = None,
                       allowed_ips: str = "10.66.66.0/24", listen_port: Optional[int] = None,
                       dns: Optional[str] = None) -> str:
    lines = ["[Interface]"]
    lines.append(f"PrivateKey = {private_key}")
    lines.append(f"Address = {address}")
    if listen_port:
        lines.append(f"ListenPort = {listen_port}")
    if dns:
        lines.append(f"DNS = {dns}")
    lines.append("")
    lines.append("[Peer]")
    lines.append(f"PublicKey = {server_public_key}")
    if preshared_key:
        lines.append(f"PresharedKey = {preshared_key}")
    lines.append(f"Endpoint = {endpoint}")
    lines.append(f"AllowedIPs = {allowed_ips}")
    lines.append("PersistentKeepalive = 25")
    return "\n".join(lines) + "\n"


def build_cloud_config(
    ssh_authorized_keys: list[str],
    hostname: str = "vpsforge",
    username: str = "ubuntu",
    wireguard: Optional[Dict[str, Any]] = None,
    ttyd: bool = False,
    ttyd_password: Optional[str] = None,
    code_server: bool = False,
    code_server_password: Optional[str] = None,
    docker: bool = True,
    production: bool = True,
    keepalive: bool = True,
    keepalive_mb: int = 3072,
    keepalive_cpu_pct: float = 25.0,
    extra_packages: Optional[list[str]] = None,
    timezone: str = "Asia/Jakarta",
    swap_gb: int = 2,
) -> str:
    """Bina teks cloud-config yang sah.

    wireguard: {"private_key":..., "address":..., "listen_port": 51820,
                 "peers":[{"name":..., "public_key":..., "preshared_key":..., "allowed_ips":...}]}

    production=True menambah: sysctl tuning + BBR, unattended-upgrades, fail2ban,
    Docker log rotation + live-restore, healthcheck systemd timer, swap tuning.
    """
    if not ssh_authorized_keys:
        raise ValueError("sekurang-kurangnya satu SSH public key diperlukan")

    ttyd_password = ttyd_password or secrets.token_urlsafe(12)
    code_server_password = code_server_password or secrets.token_urlsafe(12)

    packages: List[str] = ["curl", "unzip", "git", "ufw", "jq", "wireguard", "qrencode", "wireguard-tools"]
    if docker:
        packages += ["docker.io"]
    if ttyd:
        packages += ["ttyd"]
    if production:
        packages += ["fail2ban", "unattended-upgrades", "chrony", "logrotate", "ca-certificates"]
    if extra_packages:
        packages += list(extra_packages)

    write_files: List[str] = []
    runcmd: List[str] = []

    # SSH hardening
    sshd_conf = (
        "PasswordAuthentication no\n"
        "PermitRootLogin no\n"
        "PubkeyAuthentication yes\n"
        "KbdInteractiveAuthentication no\n"
        "PermitEmptyPasswords no\n"
        "X11Forwarding no\n"
        "MaxAuthTries 3\n"
        "LoginGraceTime 20\n"
        "ClientAliveInterval 30\n"
        "ClientAliveCountMax 3\n"
        f"AllowUsers {username}\n"
    )
    write_files += _write_file("/etc/ssh/sshd_config.d/99-vpsforge.conf", sshd_conf, "0644")

    # WireGuard
    if wireguard:
        write_files += _write_file("/etc/wireguard/wg0.conf", build_wireguard_conf(wireguard), "0600")

    # --- Profil production -------------------------------------------------
    if production:
        # sysctl tuning: BBR + fq, memory, jaringan, keamanan
        sysctl = (
            "# vpsforge production sysctl\n"
            "net.core.default_qdisc = fq\n"
            "net.ipv4.tcp_congestion_control = bbr\n"
            "net.core.rmem_max = 16777216\n"
            "net.core.wmem_max = 16777216\n"
            "net.ipv4.tcp_rmem = 4096 87380 16777216\n"
            "net.ipv4.tcp_wmem = 4096 65536 16777216\n"
            "net.ipv4.tcp_fastopen = 3\n"
            "net.ipv4.tcp_slow_start_after_idle = 0\n"
            "net.ipv4.tcp_mtu_probing = 1\n"
            "net.core.somaxconn = 65535\n"
            "net.ipv4.ip_local_port_range = 10240 65535\n"
            "net.ipv4.ip_forward = 1\n"
            "net.ipv6.conf.all.forwarding = 1\n"
            "vm.swappiness = 10\n"
            "vm.vfs_cache_pressure = 50\n"
            "fs.inotify.max_user_watches = 524288\n"
            "fs.file-max = 1048576\n"
            "kernel.panic = 10\n"
            "kernel.panic_on_oops = 1\n"
            "net.ipv4.conf.all.rp_filter = 2\n"
            "net.ipv4.conf.default.rp_filter = 2\n"
            "net.ipv4.icmp_echo_ignore_broadcasts = 1\n"
            "net.ipv4.conf.all.accept_redirects = 0\n"
            "net.ipv4.conf.all.send_redirects = 0\n"
            "net.ipv4.conf.all.log_martians = 1\n"
            "net.ipv4.tcp_syncookies = 1\n"
            "net.ipv4.tcp_max_syn_backlog = 8192\n"
            "net.ipv4.tcp_fin_timeout = 15\n"
            "net.ipv4.tcp_keepalive_time = 600\n"
        )
        write_files += _write_file("/etc/sysctl.d/99-vpsforge.conf", sysctl, "0644")

        # Docker daemon.json: log rotation, live-restore, DNS
        if docker:
            docker_daemon = (
                "{\n"
                "  \"log-driver\": \"json-file\",\n"
                "  \"log-opts\": {\"max-size\": \"10m\", \"max-file\": \"3\"},\n"
                "  \"live-restore\": true,\n"
                "  \"userland-proxy\": false,\n"
                "  \"iptables\": true,\n"
                "  \"default-ulimits\": {\"nofile\": {\"Name\": \"nofile\", \"Hard\": 65535, \"Soft\": 65535}}\n"
                "}\n"
            )
            write_files += _write_file("/etc/docker/daemon.json", docker_daemon, "0644")

        # fail2ban
        jail = (
            "[DEFAULT]\n"
            "bantime = 1h\n"
            "findtime = 10m\n"
            "maxretry = 5\n"
            "backend = systemd\n"
            "\n"
            "[sshd]\n"
            "enabled = true\n"
            "maxretry = 5\n"
        )
        write_files += _write_file("/etc/fail2ban/jail.d/vpsforge.local", jail, "0644")

        # unattended-upgrades (keselamatan automatik)
        uu = (
            "APT::Periodic::Update-Package-Lists \"1\";\n"
            "APT::Periodic::Unattended-Upgrade \"1\";\n"
            "APT::Periodic::AutocleanInterval \"7\";\n"
            "Unattended-Upgrade::Remove-Unused-Dependencies \"true\";\n"
            "Unattended-Upgrade::Automatic-Reboot \"false\";\n"
        )
        write_files += _write_file("/etc/apt/apt.conf.d/51vpsforge-unattended", uu, "0644")

        # Healthcheck script + timer (dengan auto-recovery servis kritikal)
        health = (
            "#!/bin/bash\n"
            "# vpsforge healthcheck: tulis status mesin ke /var/log/vpsforge-health.json\n"
            "# dan pulihkan servis kritikal yang mati (auto-recovery).\n"
            "set -euo pipefail\n"
            "TS=$(date -u +%Y-%m-%dT%H:%M:%SZ)\n"
            "UPTIME=$(cut -d. -f1 /proc/uptime)\n"
            "LOAD=$(awk '{print $1\",\"$2\",\"$3}' /proc/loadavg)\n"
            "MEM=$(awk '/MemTotal/{t=$2} /MemAvailable/{a=$2} END{printf \"{\\\"total_kb\\\":%d,\\\"avail_kb\\\":%d}\", t, a}' /proc/meminfo)\n"
            "DISK=$(df -B1 / | awk 'NR==2{printf \"{\\\"total\\\":%d,\\\"used\\\":%d,\\\"avail\\\":%d}\", $2,$3,$4}')\n"
            "DOCKER=$(command -v docker >/dev/null && docker info --format '{{.ContainersRunning}}' 2>/dev/null || echo 0)\n"
            "WG=$(command -v wg >/dev/null && wg show interfaces 2>/dev/null | tr '\\n' ' ' || true)\n"
            "printf '{\"time\":\"%s\",\"uptime_s\":%s,\"load\":[%s],\"mem\":%s,\"disk\":%s,\"docker_running\":%s,\"wg\":\"%s\"}\\n' \\\n"
            "  \"$TS\" \"$UPTIME\" \"$LOAD\" \"$MEM\" \"$DISK\" \"$DOCKER\" \"$WG\" > /var/log/vpsforge-health.json\n"
            "\n"
            "# Auto-recovery: restart servis kritikal yang enabled tetapi tidak active\n"
            "RECOVERY_LOG=/var/log/vpsforge-recovery.log\n"
            "for svc in wg-quick@wg0 docker fail2ban unattended-upgrades ssh; do\n"
            "  if systemctl is-enabled \"$svc\" >/dev/null 2>&1; then\n"
            "    if ! systemctl is-active --quiet \"$svc\"; then\n"
            "      echo \"$(date -u +%Y-%m-%dT%H:%M:%SZ) service mati: $svc - cuba restart\" >> \"$RECOVERY_LOG\"\n"
            "      if systemctl restart \"$svc\" >> \"$RECOVERY_LOG\" 2>&1; then\n"
            "        echo \"$(date -u +%Y-%m-%dT%H:%M:%SZ) pulih: $svc\" >> \"$RECOVERY_LOG\"\n"
            "      else\n"
            "        echo \"$(date -u +%Y-%m-%dT%H:%M:%SZ) GAGAL pulih: $svc\" >> \"$RECOVERY_LOG\"\n"
            "      fi\n"
            "    fi\n"
            "  fi\n"
            "done\n"
        )
        if keepalive:
            health += (
                "# Pastikan memori hold keepalive hidup\n"
                "if [ ! -s /var/lib/vpsforge/keepalive/hold.py ]; then\n"
                "  # hold.py dicipta oleh vpsforge-keepalive; mulakan servis jika belum\n"
                "  systemctl start vpsforge-keepalive.service 2>/dev/null || true\n"
                "elif ! pgrep -f '/var/lib/vpsforge/keepalive/hold.py' >/dev/null 2>&1; then\n"
                "  echo \"$(date -u +%Y-%m-%dT%H:%M:%SZ) hold.py mati - cuba mula semula\" >> \"$RECOVERY_LOG\"\n"
                "  nohup python3 /var/lib/vpsforge/keepalive/hold.py 3072 >> \"$RECOVERY_LOG\" 2>&1 &\n"
                "fi\n"
            )
        write_files += _write_file("/usr/local/bin/vpsforge-healthcheck", health, "0755")
        health_unit = (
            "[Unit]\n"
            "Description=vpsforge healthcheck\n\n"
            "[Service]\n"
            "Type=oneshot\n"
            "ExecStart=/usr/local/bin/vpsforge-healthcheck\n"
        )
        health_timer = (
            "[Unit]\n"
            "Description=vpsforge healthcheck setiap 5 minit\n\n"
            "[Timer]\n"
            "OnBootSec=2min\n"
            "OnUnitActiveSec=5min\n"
            "Unit=vpsforge-healthcheck.service\n\n"
            "[Install]\n"
            "WantedBy=timers.target\n"
        )
        write_files += _write_file("/etc/systemd/system/vpsforge-healthcheck.service", health_unit, "0644")
        write_files += _write_file("/etc/systemd/system/vpsforge-healthcheck.timer", health_timer, "0644")

        # logrotate untuk log vpsforge
        lr = (
            "/var/log/vpsforge-*.log {\n"
            "    weekly\n"
            "    rotate 8\n"
            "    compress\n"
            "    missingok\n"
            "    notifempty\n"
            "}\n"
        )
        write_files += _write_file("/etc/logrotate.d/vpsforge", lr, "0644")

        # Keepalive anti-reclaim Oracle + backup harian
        if keepalive:
            write_files += _write_file("/usr/local/bin/vpsforge-keepalive",
                                        keepalive_script(mem_mb=keepalive_mb,
                                                          cpu_target_pct=keepalive_cpu_pct),
                                        "0755")
            ka_unit = (
                "[Unit]\n"
                "Description=vpsforge keepalive (anti idle-reclaim) + backup\n"
                "After=network-online.target\n\n"
                "[Service]\n"
                "ExecStart=/usr/local/bin/vpsforge-keepalive\n"
                "Restart=always\n"
                "RestartSec=10\n"
                "Nice=10\n\n"
                "[Install]\n"
                "WantedBy=multi-user.target\n"
            )
            write_files += _write_file("/etc/systemd/system/vpsforge-keepalive.service",
                                        ka_unit, "0644")

    # Swap (fail dicipta oleh fallocate dalam runcmd; write_files tak perlu)
    # Bootstrap info
    bootstrap_cfg = (
        f"hostname: {hostname}\n"
        f"username: {username}\n"
        f"ttyd: {str(bool(ttyd)).lower()}\n"
        f"code_server: {str(bool(code_server)).lower()}\n"
        f"docker: {str(bool(docker)).lower()}\n"
    )
    write_files += _write_file("/opt/vpsforge/bootstrap.conf", bootstrap_cfg, "0644")

    # ttyd web terminal (password rawak)
    if ttyd:
        write_files += _write_file("/opt/vpsforge/ttyd.pass", ttyd_password + "\n", "0600")
        ttyd_unit = (
            "[Unit]\n"
            "Description=ttyd web terminal (vpsforge)\n"
            "After=network.target\n\n"
            "[Service]\n"
            f"ExecStart=/usr/bin/ttyd -p 7681 -c admin:{ttyd_password} /bin/bash\n"
            "Restart=always\n\n"
            "[Install]\n"
            "WantedBy=multi-user.target\n"
        )
        write_files += _write_file("/etc/systemd/system/ttyd.service", ttyd_unit, "0644")
        runcmd.append(f"ufw allow 7681/tcp comment 'ttyd'")
        runcmd.append("systemctl daemon-reload")
        runcmd.append("systemctl enable --now ttyd.service")

    # code-server (VS Code di browser)
    if code_server:
        write_files += _write_file("/opt/vpsforge/code-server.pass", code_server_password + "\n", "0600")
        cs_unit = (
            "[Unit]\n"
            "Description=code-server (vpsforge)\n"
            "After=network.target\n\n"
            "[Service]\n"
            "ExecStart=/usr/bin/code-server --bind-addr 0.0.0.0:8080 --auth password --password "
            + code_server_password
            + " /home/"
            + username
            + "\n"
            "Restart=always\n\n"
            "[Install]\n"
            "WantedBy=multi-user.target\n"
        )
        write_files += _write_file("/etc/systemd/system/code-server.service", cs_unit, "0644")
        runcmd.append("ufw allow 8080/tcp comment 'code-server'")
        runcmd.append("systemctl daemon-reload")
        runcmd.append("systemctl enable --now code-server.service")

    # UFW
    runcmd += [
        "ufw default deny incoming",
        "ufw default allow outgoing",
        "ufw allow 22/tcp comment 'ssh'",
    ]
    if wireguard:
        port = wireguard.get("listen_port", 51820)
        runcmd.append(f"ufw allow {port}/udp comment 'wireguard'")
        runcmd.append("systemctl enable wg-quick@wg0")
        runcmd.append("systemctl start wg-quick@wg0")
    runcmd.append("ufw --force enable")

    # Swap
    if swap_gb and swap_gb > 0:
        runcmd += [
            "swapon --show | grep -q /swapfile || (fallocate -l "
            + str(int(swap_gb))
            + "G /swapfile || dd if=/dev/zero of=/swapfile bs=1M count="
            + str(int(swap_gb) * 1024)
            + "; chmod 600 /swapfile; mkswap /swapfile; swapon /swapfile)",
            "grep -q '/swapfile' /etc/fstab || echo '/swapfile none swap sw 0 0' >> /etc/fstab",
            "sysctl -w vm.swappiness=10 >/dev/null || true",
        ]

    # Profil production: apply sysctl, fail2ban, unattended-upgrades, healthcheck
    if production:
        runcmd += [
            "sysctl --system >/dev/null 2>&1 || true",
            "systemctl enable --now fail2ban || true",
            "systemctl enable --now unattended-upgrades || true",
            "systemctl daemon-reload",
            "systemctl enable --now vpsforge-healthcheck.timer || true",
            "timedatectl set-ntp true || true",
        ]
        if keepalive:
            runcmd += [
                "mkdir -p /var/lib/vpsforge /var/backups/vpsforge",
                "systemctl enable --now vpsforge-keepalive.service || true",
            ]
        if docker:
            runcmd += [
                "mkdir -p /etc/docker",
                "systemctl restart docker || true",
            ]

    # Docker group
    if docker:
        runcmd.append(f"groupadd -f docker && usermod -aG docker {username} || true")

    runcmd.append("systemctl restart ssh || systemctl restart sshd")
    runcmd.append("echo 'vpsforge bootstrap selesai' > /var/log/vpsforge-bootstrap.log")

    lines: List[str] = []
    lines.append("#cloud-config")
    lines.append("# Dijana oleh vpsforge - cloud-config v1")
    lines.append(f"hostname: {hostname}")
    lines.append(f"timezone: {timezone}")
    lines.append("package_update: true")
    lines.append("package_upgrade: true")
    lines.append("packages:")
    seen = set()
    for p in packages:
        if p not in seen:
            lines.append(f"  - {p}")
            seen.add(p)
    lines.append("users:")
    lines.append(f"  - name: {username}")
    lines.append("    groups: [sudo, adm]")
    lines.append("    shell: /bin/bash")
    lines.append("    sudo: ['ALL=(ALL) NOPASSWD:ALL']")
    lines.append("    ssh_authorized_keys:")
    for k in ssh_authorized_keys:
        lines.append(f"      - {k.strip()}")
    lines.append("disable_root: true")
    lines.append("ssh_pwauth: false")
    lines.append("write_files:")
    lines += write_files
    lines.append("runcmd:")
    for c in runcmd:
        lines.append(f"  - {c}")
    return "\n".join(lines) + "\n"


def build_terraform(
    region: str = "ap-singapore-1",
    compartment_ocid: str = "ocid1.compartment.oc1..REPLACE_ME",
    availability_domain: str = "REPLACE_AD",
    shape: str = "VM.Standard.A1.Flex",
    ocpus: int = 2,
    memory_gbs: int = 12,
    boot_volume_size_in_gbs: int = 50,
    instance_display_name: str = "vpsforge-1",
    image_ocid: str = "REPLACE_IMAGE_OCID",
    ssh_public_key: str = "ssh-ed25519 AAAA... REPLACE_ME",
    cloud_init_path: str = "./cloud-config.yaml",
) -> str:
    """Jana main.tf untuk OCI Always Free."""
    return f'''# vpsforge - Terraform untuk Oracle Cloud Always Free
# Simpan cloud-config.yaml di direktori yang sama.
terraform {{
  required_providers {{
    oci = {{
      source  = "oracle/oci"
      version = ">= 5.0.0"
    }}
  }}
}}

provider "oci" {{
  region = "{region}"
}}

variable "subnet_id" {{
  description = "OCID subnet awam dalam VCN yang sudah wujud"
  type        = string
}}

variable "ssh_public_key" {{
  default = "{ssh_public_key.replace('"', '\\"')}"
}}

resource "oci_core_instance" "vpsforge" {{
  compartment_id      = "{compartment_ocid}"
  availability_domain = "{availability_domain}"
  display_name        = "{instance_display_name}"
  shape                 = "{shape}"

  shape_config {{
    ocpus          = {ocpus}
    memory_in_gbs = {memory_gbs}
  }}

  create_vnic_details {{
    subnet_id         = var.subnet_id
    assign_public_ip = true
    hostname_label    = "{instance_display_name}"
  }}

  source_details {{
    source_type               = "image"
    source_id                 = "{image_ocid}"
    boot_volume_size_in_gbs = {boot_volume_size_in_gbs}
  }}

  metadata = {{
    ssh_authorized_keys = var.ssh_public_key
    user_data             = filebase64("{cloud_init_path}")
  }}

  preserve_boot_volume = false
}}

output "public_ip" {{
  value = oci_core_instance.vpsforge.public_ip
}}
'''
