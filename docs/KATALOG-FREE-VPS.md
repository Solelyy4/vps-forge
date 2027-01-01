# Katalog Free VPS & Compute

Disemak: 2027-01-01 (WIB/UTC+7)

| ID | Nama | Jenis | Kad | Spec utama | URL |
|---|---|---|---|---|---|
| `oracle` | Oracle Cloud Infrastructure - Always Free | vps | yes | Ampere A1 (ARM): 2 OCPU + 12 GB RAM (1500 OCPU-jam + 9000 GB-jam/bulan) | https://www.oracle.com/cloud/free/ |
| `gcp` | Google Cloud - Free Tier + $300 trial | vps | yes | 1 x e2-micro non-preemptible (US region tertentu) | https://cloud.google.com/free/docs/free-cloud-features |
| `aws` | Amazon Web Services - Free tier/credits | vps | yes | Kredit/penawaran percuma berubah mengikut akaun baru | https://aws.amazon.com/free/ |
| `azure` | Microsoft Azure - Free | vps | yes | Azure App Service: 10 app web/mobile/API (60 minit CPU/hari) | https://azure.microsoft.com/free/ |
| `ghstudent` | GitHub Student Developer Pack | credits | free | Pelbagai kredit dan perkhidmatan percuma untuk pelajar | https://education.github.com/pack |
| `github-codespaces` | GitHub Codespaces (peribadi percuma) | dev | account | Akaun GitHub peribadi mendapat kuota jam percuma bulanan (siling untuk 2-core) | https://github.com/features/codespaces |
| `google-cloud-shell` | Google Cloud Shell | dev | account | Shell Linux berasaskan web | https://shell.cloud.google.com/ |
| `colab` | Google Colab | dev | account | Notebook Jupyter percuma | https://colab.research.google.com/ |
| `gh-actions` | GitHub Actions (runner percuma) | ci | account | 2,000 minit/bulan untuk repo peribadi (Linux) | https://github.com/features/actions |
| `cloudflare-pages` | Cloudflare Pages / Workers (percuma) | static | account | Hosting statik percuma dengan SSL dan CDN | https://pages.cloudflare.com/ |
| `instabox` | InstaBox (microVM percuma, no card) | dev | free | 4 vCPU / 8 GiB RAM | https://instabox.sh/ |
| `huggingface-spaces` | Hugging Face Spaces (Docker) | dev | account | CPU Basic percuma untuk Spaces awam | https://huggingface.co/spaces |
| `nektos-act` | act (jalankan GitHub Actions secara lokal/sandbox) | tool | free | Jalankan workflow GitHub Actions dalam container Docker | https://github.com/nektos/act |

---

## Pilihan terbaik untuk VPS 24/7 sebenar: Oracle Cloud Always Free

### Kenapa
- Satu-satunya free tier besar yang memberi **VM 24/7** tanpa tarikh tamat.
- 2 OCPU + 12 GB RAM (ARM) + 200 GB storan - cukup untuk Docker, VPN, web app, bot, CI kecil.
- Jika kredit $300/30 hari tamat, **Always Free kekal** (tidak ditagih).

### Syarat & had (dari halaman rasmi OCI)
- Perlu kad kredit/debit untuk verifikasi identiti; hold pada kad biasanya dilepaskan ~3-5 hari.
- Kad pra-bayar, virtual, sekali guna, atau debit ber-PIN tidak diterima.
- Instance **idle** boleh ditamatkan: dalam tempoh 7 hari, p95 CPU < 20%, network < 20%, memory < 20%
  (memory hanya untuk bentuk A1).
- Hanya boleh cipta dalam **home region**.
- Jika muncul ralat "out of host capacity": cuba availability domain lain atau cuba semula kemudian.
- Satu akaun Always Free per orang; akaun berganda dilarang oleh FAQ OCI.

### Langkah
1. Buka https://www.oracle.com/cloud/free/ dan klik "Start for free".
2. Isi nama, email, negara, nombor telefon (pengesahan SMS).
3. Masukkan kad kredit/debit untuk pengesahan (tiada caj).
4. Pilih home region berdekatan.
5. Compute -> Instances -> Create instance.
6. Shape: `VM.Standard.A1.Flex` (2 OCPU, 12 GB) atau `VM.Standard.E2.1.Micro`.
7. Image: Ubuntu 24.04 (Always Free eligible).
8. Advanced options -> Management -> Initialization script: tampal kandungan `cloud-config.yaml`.
9. Tambah SSH public key, kemudian Create.

### Alternatif tanpa kad kredit
- **GitHub Codespaces** - dev container Linux dalam browser, kuota percuma bulanan untuk akaun peribadi.
- **Google Cloud Shell** - shell Linux web, 5 GB storage kekal, had 60 jam/minggu.
- **Google Colab** - notebook Jupyter percuma.
- **InstaBox** - microVM 4 vCPU/8 GiB tanpa kad (bukan VPS berterusan: pause selepas 30 minit idle,
  maksimum 8 jam setiap sesi).
- **Hugging Face Spaces** - Docker container percuma untuk demo web awam.
- **GitHub Student Developer Pack** - kredit tambahan jika berstatus pelajar.
- **Cloudflare Pages** - hosting statik/CDN percuma untuk dashboard atau laman.

---

## Google Cloud Free Tier + $300

- e2-micro (1 vCPU shared, 1 GB RAM) percuma kekal di region US tertentu, 30 GB disk standard,
  5 GB snapshot, 1 GB egress ke North America sebulan.
- Kredit $300 selama 90 hari untuk mesin lebih besar.
- Perlu kad pembayaran untuk pengesahan; set budget alert untuk elak bil.

## AWS Free Tier

- Tiada VM 24/7 kekal yang diumumkan dalam free-for.dev; fokus pada serverless:
  Lambda 1 juta request/bulan, DynamoDB 25 GB, SQS/SNS 1 juta/bulan, SES 3,000 mesej/bulan (6 bulan).
- Perlu kad pembayaran; aktifkan billing alarm.

## Azure Free

- App Service: 10 app (60 minit CPU/hari), Functions 1 juta request/bulan,
  Static Web Apps percuma dengan SSL.
- Perlu kad pembayaran untuk akaun.

## Rujukan/bukti
- https://www.oracle.com/cloud/free/ (HTTP 200, disemak 2027-01-01)
- https://docs.oracle.com/en-us/iaas/Content/FreeTier/freetier_topic-Always_Free_Resources.htm (HTTP 200)
- https://cloud.google.com/free/docs/free-cloud-features (HTTP 200)
- https://github.com/ripienaar/free-for-dev (README HTTP 200, disemak 2027-01-01)
- https://github.com/HotNoob/Oracle-Free-Arm-VPS-PS (repo awam - skrip PowerShell untuk cuba cipta ARM VPS)
- https://github.com/1837620622/free-vps (senarai platform percuma, dikemas kini 2026-12-25)
- https://github.com/t3-sh/cloudcredits.io (senarai kredit cloud percuma)
