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
    extra_packages: Optional[list[str]] = None,
    timezone: str = "Asia/Jakarta",
    swap_gb: int = 2,
) -> str:
    """Bina teks cloud-config yang sah.

    wireguard: {"private_key":..., "address":..., "listen_port": 51820,
                 "peers":[{"name":..., "public_key":..., "preshared_key":..., "allowed_ips":...}]}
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
        f"AllowUsers {username}\n"
    )
    write_files += _write_file("/etc/ssh/sshd_config.d/99-vpsforge.conf", sshd_conf, "0644")

    # WireGuard
    if wireguard:
        write_files += _write_file("/etc/wireguard/wg0.conf", build_wireguard_conf(wireguard), "0600")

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
