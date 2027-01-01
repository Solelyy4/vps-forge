# vpsforge - bina VPS percuma tanpa guna RAM/GPU tempatan

Alat Python yang menghasilkan **bundle deployment VPS percuma** siap pakai:
katalog penyedia percuma (dengan spec dan bukti URL), kunci SSH ed25519, konfigurasi
cloud-init (Ubuntu 24.04), WireGuard VPN, firewall UFW, Docker, swap, akses web
terminal (ttyd) dan VS Code web (code-server), serta Terraform untuk Oracle Cloud
Always Free.

Semua kerja berat (bina, run servis, VPN) berlaku di VM/provider percuma - bukan di PC ini.

## Apa yang dijana

| Fail | Fungsi |
|---|---|
| `cloud-config.yaml` | cloud-init: user, SSH key, hardening, UFW, WireGuard, Docker, swap, ttyd/code-server |
| `keys/id_ed25519` | private key SSH (ed25519, format OpenSSH) |
| `keys/id_ed25519.pub` | public key SSH untuk tampal di console penyedia |
| `wg/client-*.conf` | konfigurasi WireGuard client (Endpoint boleh diganti) |
| `main.tf` | Terraform untuk OCI Always Free (A1.Flex 2 OCPU/12 GB atau E2.1.Micro) |
| `README.md` | langkah daftar provider + deployment untuk bundle ini |
| `manifest.json` | ringkasan mesin (hostname, kunci, client IP, password ttyd/code-server) |
| `docs/KATALOG-FREE-VPS.md` | katalog penuh penyedia percuma + bukti |

## Keperluan

- Python 3.10+ (diuji pada Python 3.12.10, Windows)
- `pyyaml`
- `cryptography`
- (opsional) `jsonschema` untuk validasi penuh skema cloud-init rasmi

```bash
pip install pyyaml cryptography jsonschema
```

## Penggunaan cepat

```bash
# 1. Lihat katalog penyedia
python -m vpsforge catalog --kind vps

# 2. Pelan (tiada fail ditulis)
python -m vpsforge plan --provider oracle --clients 3

# 3. Bina bundle lengkap
python -m vpsforge build --out my-vps --provider oracle --hostname myvps --clients 3 --ttyd

# 4. Semak cloud-config
python -m vpsforge validate --file my-vps/cloud-config.yaml

# 5. Selepas VM dicipta dan IP awam diketahui: ganti endpoint WireGuard
python -m vpsforge endpoint --bundle my-vps --ip 1.2.3.4
```

## Ciri production 24/7 (default: ON)

`build` menjana profil production secara lalai. Boleh dimatikan dengan `--no-production` /
`--no-keepalive`.

| Ciri | Butiran |
|---|---|
| sysctl tuning | BBR + fq, buffer TCP 16 MB, `somaxconn=65535`, `file-max=1048576`, `kernel.panic=10` |
| SSH hardening | `MaxAuthTries 3`, `LoginGraceTime 20`, `AllowUsers <username>`, tiada password |
| fail2ban | jail sshd, `maxretry=5`, `bantime=1h`, backend systemd |
| unattended-upgrades | kemas kini keselamatan automatik (tanpa reboot auto) |
| Docker | `daemon.json`: log rotation 10 MB×3, `live-restore`, ulimit nofile 65535 |
| Healthcheck + auto-recovery | `vpsforge-healthcheck.timer` setiap 5 minit -> `/var/log/vpsforge-health.json`; restart `wg-quick@wg0`, `docker`, `fail2ban`, `unattended-upgrades`, `ssh` yang mati -> `/var/log/vpsforge-recovery.log` |
| Keepalive anti-reclaim | `vpsforge-keepalive.service`: ~25% CPU + 3 GB RAM terkomited + backup setiap jam |
| Backup | `/var/backups/vpsforge/backup-<UTC>.tar.gz`, 7 salinan terakhir, chmod 600 |
| logrotate | `/var/log/vpsforge-*.log`, mingguan, 8 rotasi |

Pilihan CLI tambahan:

```bash
python -m vpsforge build --out my-vps --no-keepalive      # tanpa keepalive
python -m vpsforge build --out my-vps --keepalive-mb 4096 --keepalive-cpu-pct 30
python -m vpsforge build --out my-vps --no-production    # profil asas sahaja
```

## Pengurusan OCI (deploy terus dari CLI)

Memerlukan `~/.oci/config` (format OCI CLI) dan `pip install oci`.

```bash
# Ringkasan tenancy: limit, instance, subnet
python -m vpsforge oci-overview

# Buka port UDP 51820 (WireGuard) pada security list
python -m vpsforge oci-allow --protocol 17 --port 51820 --description wireguard

# Cipta VM (dengan retry jika kapasiti tiada)
python -m vpsforge oci-launch --name vpsforge-1 --shape VM.Standard.A1.Flex \
  --ocpus 2 --memory-gbs 12 --boot-gb 50 \
  --ssh-pub my-vps/keys/id_ed25519.pub \
  --cloud-config my-vps/cloud-config.yaml --attempts 5 --interval 30 --wait

# Penunggu kapasiti tahan-lama (20-90s backoff, 1 jam)
python tools/oci_capacity_wait.py --name vpsforge-1 --ocpus 2 --memory-gbs 12 \
  --ssh-pub my-vps/keys/id_ed25519.pub --cloud-config my-vps/cloud-config.yaml \
  --max-seconds 3600 --state tools/oci_launch_state.json \
  --log tools/oci_capacity_wait.log --consent

# Status / tindakan
python -m vpsforge oci-status
python -m vpsforge oci-status --instance-id <OCID>
python -m vpsforge oci-action --instance-id <OCID> --action softreset
```

Panduan penuh operasi 24/7: [`docs/RUNBOOK-OCI-24-7.md`](docs/RUNBOOK-OCI-24-7.md).

## Langkah bina VPS (ringkas)

1. Pilih penyedia: `python -m vpsforge catalog --kind vps`
2. Bina bundle: `python -m vpsforge build --out my-vps --provider oracle --hostname myvps --clients 2`
3. Daftar akaun percuma di penyedia (lihat `docs/KATALOG-FREE-VPS.md` untuk langkah setiap satu).
4. Buat VM Ubuntu 24.04 (Always Free shape).
5. Tampal kandungan `cloud-config.yaml` ke ruangan cloud-init / user-data (OCI: Advanced options ->
   Management -> Initialization script; GCP: Metadata -> Startup script / user-data).
6. Masukkan `keys/id_ed25519.pub` sebagai SSH key.
7. Selepas VM hidup: `python -m vpsforge endpoint --bundle my-vps --ip <IP_AWAM>` lalu import
   `wg/client-1.conf` ke WireGuard client.
8. SSH: `ssh -i my-vps/keys/id_ed25519 ubuntu@<IP_AWAM>`

## Ujian

```bash
python -m unittest discover -s tests -v
```

## Struktur

```
vps-forge/
  vpsforge/
    __init__.py
    __main__.py
    catalog.py      # katalog penyedia percuma
    cloudinit.py   # penjana cloud-config, wireguard, terraform
    deploy.py       # orkestrasi bundle + validasi
    keys.py         # SSH keygen ed25519 -> OpenSSH
    net.py          # WireGuard X25519 + perancangan IP
    oci.py          # pengurusan OCI (limit, subnet, ingress, image, launch, action)
    cli.py          # antara muka arahan
  tools/
    oci_capacity_wait.py   # penunggu kapasiti A1 + state JSON
  tests/
    test_vpsforge.py
  docs/
    KATALOG-FREE-VPS.md
    RUNBOOK-OCI-24-7.md
```

## Garis panduan keselamatan

- `keys/id_ed25519` dan `cloud-config.yaml` mengandungi private key - jangan commit ke repo awam.
- ttyd dan code-server terbuka pada port awam; tukar password (`manifest.json`) atau tutup port
  dengan `sudo ufw delete allow 7681/tcp` selepas selesai.
- Oracle Always Free boleh tarik balik instance idle (7 hari, p95 CPU<20%, network<20%, memory<20%).
  Profil production mengekalkan ~25% CPU dan 3 GB memori terkomited supaya syarat idle tidak dipenuhi.
