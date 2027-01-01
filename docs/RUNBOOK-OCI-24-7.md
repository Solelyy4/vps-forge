# RUNBOOK: VPS OCI Always Free 24/7 (vpsforge)

Panduan operasi untuk VM Oracle Cloud Always Free yang berjalan 24/7 tanpa campur tangan pengguna.
Semua arahan boleh disalin terus ke terminal.

## 1. Fakta Always Free (disahkan dari dokumen rasmi Oracle)

Sumber: <https://docs.oracle.com/en-us/iaas/Content/FreeTier/freetier_topic-Always_Free_Resources.htm>

| Perkara | Nilai |
|---|---|
| A1.Flex (ARM) | 4 OCPU + 24 GB RAM secara agregat (3000 OCPU-jam + 18 000 GB-jam/bulan) |
| E2.1.Micro (x86) | 2 instance, 1/8 OCPU setiap satu |
| Block/boot volume | 200 GB agregat |
| Object storage | 20 GB (10 GB Standard + 10 GB Archive) |
| Autonomous DB | 2 × 20 GB |
| Wilayah | Hanya pada home region (tenancy ini: `ap-singapore-1`) |
| Idle reclamation | Instance dianggap idle jika selama 7 hari: p95 CPU < 20% **DAN** network < 20% **DAN** memori < 20% (A1) |

**Implikasi:** VM dianggap idle hanya jika **ketiga-tiga** syarat benar serentak selama 7 hari.
Untuk mengelak, cukup sekurang-kurangnya satu kriteria melebihi 20%. Profil production vpsforge
menambah `vpsforge-keepalive.service` yang:

- membakar purata **25% CPU** setiap minit (melebihi ambang 20%; boleh ubah dengan `--keepalive-cpu-pct`)
- menahan **3 072 MB (3 GB)** memori terkomited = 25% daripada 12 GB (boleh ubah dengan `--keepalive-mb`)
- tidak menghasilkan trafik rangkaian keluar
- membuat backup konfigurasi kritikal ke `/var/backups/vpsforge` setiap ~1 jam dan menyimpan 7 salinan terakhir

**Penting (jujur):** Sasaran CPU 25% dicapai dalam mod normal; beban aplikasi lain hanya menambah.
Network utilization tidak dinaikkan kerana CPU dan memori sudah melepasi ambang bagi syarat gabungan.
Oracle mengira syarat idle secara gabungan ("the following are true"), jadi memecahkan salah satu
sudah cukup.

## 2. Cipta VM

```powershell
python -m vpsforge build --out bundle-oci --provider oracle --hostname vpsforge-1 `
  --username ubuntu --clients 2 --ttyd --overwrite

python -m vpsforge oci-allow --protocol 17 --port 51820 --description wireguard

python tools\oci_capacity_wait.py --name vpsforge-1 --ocpus 2 --memory-gbs 12 `
  --ssh-pub bundle-oci/keys/id_ed25519.pub --cloud-config bundle-oci/cloud-config.yaml `
  --max-seconds 3600 --state tools/oci_launch_state.json `
  --log tools/oci_capacity_wait.log --consent
```

Jika kapasiti A1 tiada, skrip akan mencuba semula setiap 20–90 saat sehingga berjaya.
`429 TooManyRequests` ditangani dengan backoff lebih panjang. Skrip juga menyelang-selikan saiz
2 OCPU/12 GB dan 1 OCPU/6 GB (`--fallback-ocpus` / `--fallback-memory-gbs`) supaya mendapat
peluang lebih tinggi.

Selepas VM dicipta, jalankan pengesahan automatik (kemas kini endpoint WireGuard, tunggu SSH,
tunggu cloud-init, semak semua servis) dan simpan bukti:

```powershell
python tools\oci_post_launch.py --bundle bundle-oci `
  --state tools\oci_launch_state.json `
  --out tools\post_launch_evidence.json --wait-seconds 1500

# atau satu perintah yang menunggu penunggu selesai lalu jalankan post-launch:
powershell -ExecutionPolicy Bypass -File tools\verify_oci_24_7.ps1
```

## 3. Sambung SSH

```powershell
ssh -i bundle-oci\keys\id_ed25519 ubuntu@<PUBLIC_IP>
```

Semakan selepas boot:

```bash
cat /var/log/vpsforge-bootstrap.log
cloud-init status --long
sudo systemctl status vpsforge-healthcheck.timer vpsforge-keepalive.service
sudo systemctl status wg-quick@wg0 fail2ban unattended-upgrades docker
sudo ufw status verbose
sudo wg show
cat /var/log/vpsforge-health.json
cat /var/log/vpsforge-recovery.log   # tindakan auto-recovery healthcheck (jika ada)
```

## 4. WireGuard

1. Ganti endpoint dalam fail client dengan IP awam VM:

```powershell
python -m vpsforge endpoint --bundle bundle-oci --ip <PUBLIC_IP> --port 51820
```

2. Import `bundle-oci/wg/client-1.conf` ke aplikasi WireGuard (atau `wg-quick up ./client-1.conf`).
3. Uji ping ke `10.66.66.1`.

## 5. Backup & pemulihan

Backup dibuat oleh keepalive ke `/var/backups/vpsforge/backup-<UTC>.tar.gz` (chmod 600).
Isi: `/etc/wireguard`, `/etc/ssh/sshd_config.d`, `/etc/sysctl.d/99-vpsforge.conf`,
`vpsforge-healthcheck.service`, `/etc/fail2ban/jail.d`, `/etc/docker/daemon.json`.

Pulihkan:

```bash
sudo tar -xzf /var/backups/vpsforge/backup-<UTC>.tar.gz -C /
sudo systemctl restart wg-quick@wg0 ssh
```

## 6. Monitor

```bash
cat /var/log/vpsforge-health.json | python3 -m json.tool
tail -n 30 /var/log/vpsforge-keepalive.log
```

Contoh output health JSON:

```json
{"time":"2027-01-01T09:00:00Z","uptime_s":3600,"load":[0.12,0.10,0.08],"mem":{"total_kb":12000000,"avail_kb":9000000},"disk":{"total":50000000000,"used":8000000000,"avail":42000000000},"docker_running":0,"wg":"wg0"}
```

## 7. Tindakan OCI melalui CLI

```powershell
python -m vpsforge oci-status
python -m vpsforge oci-status --instance-id <OCID>
python -m vpsforge oci-action --instance-id <OCID> --action softreset
python -m vpsforge oci-overview
```

## 8. Had & risiko yang diketahui

- Kapasiti A1.Flex di `ap-singapore-1` kerap "Out of host capacity" — perlu cuba semula.
- Oracle memerlukan kad kredit/debit untuk mengesahkan akaun (sudah selesai dalam tenancy ini).
- Idle reclamation Oracle: 7 hari syarat gabungan seperti di atas.
- Keepalive tidak menjana trafik rangkaian; jika Oracle menilai network secara berasingan, tambah trafik kecil sendiri.
- Ujian keepalive dijalankan pada mesin ujian GitHub Actions (bukan x86/ARM tempatan pengguna).
- Skrip `tools/oci_capacity_wait.py` mencipta sumber sebenar hanya dengan flag `--consent`.
