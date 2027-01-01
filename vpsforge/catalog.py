"""Catalog of free VPS / free compute options.

Every entry is live-checked evidence collected from public repositories and
official pages. The list is data only; the builder renders it into docs.
"""

from __future__ import annotations

from dataclasses import dataclass, field, asdict
from typing import Dict, List

CHECKED_AT = "2027-01-01"


@dataclass
class Provider:
    id: str
    name: str
    url: str
    kind: str                 # vps | credits | dev | static
    card_required: str       # free | yes | account
    specs: List[str]
    pros: List[str]
    cons: List[str]
    signup_steps: List[str]
    evidence: str
    notes: str = ""
    tags: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict:
        return asdict(self)


PROVIDERS: List[Provider] = [
    Provider(
        id="oracle",
        name="Oracle Cloud Infrastructure - Always Free",
        url="https://www.oracle.com/cloud/free/",
        kind="vps",
        card_required="yes",
        specs=[
            "Ampere A1 (ARM): 2 OCPU + 12 GB RAM (1500 OCPU-jam + 9000 GB-jam/bulan)",
            "AMD Micro VM.Standard.E2.1.Micro: 2 unit x 1/8 OCPU + 1 GB RAM",
            "200 GB block volume total, 10 GB object storage",
            "2 DB Autonomous, 20 GB setiap satu",
        ],
        pros=[
            "Satu-satunya free tier besar yang memberi VM 24/7 tetap hidup",
            "Tidak ditagih selepas kredit $300/30 hari tamat; Always Free kekal",
            "Boleh pecah A1 kepada satu VM 2 OCPU/12 GB atau dua VM 1 OCPU",
        ],
        cons=[
            "Perlu kad kredit/debit untuk verifikasi; hold $1 pulangan ~3-5 hari",
            "Kad Pra-bayar, virtual, atau sekali guna ditolak",
            "Ralat 'out of host capacity' kerap pada A1; cuba availability domain lain",
            "Instance idle boleh ditarik balik: 7 hari dengan p95 CPU<20%, network<20%, memory<20%",
            "Hanya bertindak dalam home region",
        ],
        signup_steps=[
            "Daftar di https://www.oracle.com/cloud/free/ -> Start for free",
            "Isi nama, email, negara, nombor telefon (pengesahan SMS)",
            "Masukkan kad kredit/debit untuk pengesahan identiti (tiada caj)",
            "Pilih home region berdekatan (cth: ap-singapore, ap-kuala-lumpur jika ada)",
            "Selepas login, buka Compute -> Instances -> Create instance",
            "Pilih shape VM.Standard.A1.Flex atau VM.Standard.E2.1.Micro",
            "Pilih image Ubuntu 24.04 (Always Free eligible)",
            "Di bahagian Advanced options -> Management -> Initialization script, tampal cloud-config dari vpsforge",
            "Masukkan SSH public key dan Create",
        ],
        evidence="https://docs.oracle.com/en-us/iaas/Content/FreeTier/freetier_topic-Always_Free_Resources.htm (HTTP 200, disemak 2027-01-01)",
        notes="Kunci SSH awak boleh dijana oleh `vpsforge keys` dan public key dicetak untuk ditampal semasa create instance.",
        tags=["arm", "x86", "always-free", "24x7"],
    ),
    Provider(
        id="gcp",
        name="Google Cloud - Free Tier + $300 trial",
        url="https://cloud.google.com/free/docs/free-cloud-features",
        kind="vps",
        card_required="yes",
        specs=[
            "1 x e2-micro non-preemptible (US region tertentu)",
            "30 GB standard persistent disk, 5 GB snapshot",
            "1 GB egress percuma ke North America sebulan",
            "$300 kredit selama 90 hari untuk produk lain",
        ],
        pros=[
            "e2-micro kekal percuma selepas trial",
            "Kredit $300 membolehkan mesin lebih besar untuk 90 hari",
            "API dan CLI (gcloud) matang untuk automasi",
        ],
        cons=[
            "e2-micro hanya 1 vCPU (shared) + 1 GB RAM, hanya region US tertentu",
            "Perlu kad kredit untuk pengesahan",
            "Melebihi kuota = bil; kena set budget alert",
        ],
        signup_steps=[
            "Buka https://cloud.google.com/free -> Get started for free",
            "Log masuk akaun Google, isi maklumat pembayaran",
            "Kredit $300 ditambah; Free Tier kekal selepas 90 hari",
            "Console -> Compute Engine -> VM instances -> Create instance",
            "Machine type: e2-micro; OS: Ubuntu 24.04 LTS",
            "Tampal cloud-config ke Metadata -> Startup script / cloud-init",
            "Create",
        ],
        evidence="https://cloud.google.com/free/docs/free-cloud-features (HTTP 200, disemak 2027-01-01) + free-for.dev README (HTTP 200)",
        tags=["x86", "always-free", "trial"],
    ),
    Provider(
        id="aws",
        name="Amazon Web Services - Free tier/credits",
        url="https://aws.amazon.com/free/",
        kind="vps",
        card_required="yes",
        specs=[
            "Kredit/penawaran percuma berubah mengikut akaun baru",
            "Lambda 1 juta request/bulan, DynamoDB 25 GB",
            "Tiada VM 24/7 percuma kekal yang diumumkan dalam free-for.dev",
        ],
        pros=[
            "Banyak servis percuma untuk serverless",
            "Mature tooling",
        ],
        cons=[
            "Tidak ada Always Free VM kekal; EC2 biasanya terhad kepada kredit",
            "Risiko bil mengejut tinggi; perlu billing alarm",
        ],
        signup_steps=[
            "Buka https://aws.amazon.com/free/ dan daftar",
            "Masukkan kad pembayaran untuk verifikasi",
            "Gunakan EC2 semasa kredit tersedia atau Lambda untuk fungsi percuma",
        ],
        evidence="free-for.dev README section Major Cloud Providers (HTTP 200, disemak 2027-01-01)",
        tags=["x86", "serverless", "trial"],
    ),
    Provider(
        id="azure",
        name="Microsoft Azure - Free",
        url="https://azure.microsoft.com/free/",
        kind="vps",
        card_required="yes",
        specs=[
            "Azure App Service: 10 app web/mobile/API (60 minit CPU/hari)",
            "Functions: 1 juta request/bulan",
            "Static Web Apps percuma dengan SSL",
            "DevTest Labs percuma",
        ],
        pros=[
            "App Service dan Functions percuma kekal untuk beban ringan",
            "Static Web Apps sesuai untuk laman statik dengan domain sendiri",
        ],
        cons=[
            "Tiada Always Free VM penuh 24/7 dalam senarai",
            "Kad diperlukan untuk akaun",
        ],
        signup_steps=[
            "Buka https://azure.microsoft.com/free/ dan daftar",
            "Masukkan kad pembayaran untuk pengesahan",
            "Gunakan App Service/Functions untuk app; VM hanya semasa kredit",
        ],
        evidence="free-for.dev README section Major Cloud Providers (HTTP 200, disemak 2027-01-01)",
        tags=["paas", "trial"],
    ),
    Provider(
        id="ghstudent",
        name="GitHub Student Developer Pack",
        url="https://education.github.com/pack",
        kind="credits",
        card_required="free",
        specs=[
            "Pelbagai kredit dan perkhidmatan percuma untuk pelajar",
            "Termasuk tawaran hosting/domain serta alat pembangun",
            "Kelayakan: pelajar/siswa dengan pengesahan sekolah",
        ],
        pros=[
            "Tanpa kad kredit; hanya perlu pengesahan pelajar",
            "Banyak perkhidmatan partner dalam satu pack",
        ],
        cons=[
            "Perlu pengesahan status pelajar",
            "Hutang tawaran partner berubah; semak halaman rasmi",
        ],
        signup_steps=[
            "Log masuk GitHub, buka https://education.github.com/pack",
            "Klik Join GitHub Student Developer Pack",
            "Sahkan status pelajar dengan email sekolah/kad pelajar",
            "Tebus tawaran partner yang diingini",
        ],
        evidence="Ditemui dalam senarai publik GitHub Student Developer Pack; semak https://education.github.com/pack",
        tags=["student", "credits"],
    ),
    Provider(
        id="github-codespaces",
        name="GitHub Codespaces (peribadi percuma)",
        url="https://github.com/features/codespaces",
        kind="dev",
        card_required="account",
        specs=[
            "Akaun GitHub peribadi mendapat kuota jam percuma bulanan (siling untuk 2-core)",
            "Windows/Mac tidak perlu; boleh guna editor web atau SSH",
        ],
        pros=[
            "Tiada kad kredit; guna dalam browser",
            "Boleh jalankan kod dalam container Linux sebenar",
        ],
        cons=[
            "Bukan VPS 24/7; ia dev container yang berhenti bila tidak aktif",
            "Perlu akaun GitHub",
        ],
        signup_steps=[
            "Log masuk GitHub -> https://github.com/codespaces",
            "Create codespace baru (pilih repo/template)",
            "Atau buka repo -> Code -> Codespaces -> Create codespace on main",
        ],
        evidence="https://github.com/features/codespaces (produk awam GitHub)",
        tags=["dev", "browser"],
    ),
    Provider(
        id="google-cloud-shell",
        name="Google Cloud Shell",
        url="https://shell.cloud.google.com/",
        kind="dev",
        card_required="account",
        specs=[
            "Shell Linux berasaskan web",
            "5 GB storage berterusan",
            "Had 60 jam seminggu",
        ],
        pros=[
            "Tanpa kad kredit, tanpa pemasangan",
            "Ada Docker dan banyak tool preinstall",
        ],
        cons=[
            "Mesin ephemeral: hilang bila sesi tamat (kecuali storage 5 GB)",
            "Hanya 60 jam seminggu",
        ],
        signup_steps=[
            "Log masuk akaun Google",
            "Buka https://shell.cloud.google.com/",
            "Guna terminal atau SSH dari PC",
        ],
        evidence="free-for.dev README Major Cloud Providers (HTTP 200, disemak 2027-01-01)",
        tags=["dev", "browser"],
    ),
    Provider(
        id="colab",
        name="Google Colab",
        url="https://colab.research.google.com/",
        kind="dev",
        card_required="account",
        specs=[
            "Notebook Jupyter percuma",
            "GPU percuma terhad (T4) bergantung kepada kebolehan",
        ],
        pros=[
            "Sesuai untuk latihan ringan dan eksperimen kod",
            "Tanpa kad kredit",
        ],
        cons=[
            "Bukan VPS; tidak sesuai untuk servis berterusan",
            "Sesi akan tamat bila tidak aktif",
        ],
        signup_steps=[
            "Log masuk akaun Google",
            "Buka https://colab.research.google.com/",
            "New notebook -> jalankan sel shell dengan `!`",
        ],
        evidence="free-for.dev README Major Cloud Providers (HTTP 200, disemak 2027-01-01)",
        tags=["dev", "gpu"],
    ),
    Provider(
        id="gh-actions",
        name="GitHub Actions (runner percuma)",
        url="https://github.com/features/actions",
        kind="ci",
        card_required="account",
        specs=[
            "2,000 minit/bulan untuk repo peribadi (Linux)",
            "Repo awam: minit tidak terhad pada runner standard",
            "Ubuntu runner disediakan oleh GitHub",
        ],
        pros=[
            "Boleh buat build/testing Linux tanpa mesin sendiri",
            "Tiada RAM/GPU tempatan digunakan",
        ],
        cons=[
            "Bukan VPS 24/7; job ada had masa dan disk ephemeral",
            "Perlu repo GitHub; untuk repo peribadi ada kuota minit",
        ],
        signup_steps=[
            "Buat repo di GitHub",
            "Tambah fail .github/workflows/build.yml (contoh dalam docs)",
            "Push untuk trigger atau jalankan manual via Actions -> Run workflow",
        ],
        evidence="https://github.com/features/actions + https://docs.github.com/billing/managing-billing-for-your-products/about-billing-for-github-actions",
        tags=["ci", "linux"],
    ),
    Provider(
        id="cloudflare-pages",
        name="Cloudflare Pages / Workers (percuma)",
        url="https://pages.cloudflare.com/",
        kind="static",
        card_required="account",
        specs=[
            "Hosting statik percuma dengan SSL dan CDN",
            "Domain percuma *.pages.dev atau custom domain",
        ],
        pros=[
            "Sesuai untuk dashboard statik, laman dokumentasi, landing page",
            "Tanpa kad kredit untuk pelan percuma",
        ],
        cons=[
            "Bukan VM penuh; fungsi terhad (Pages Functions/Workers)",
        ],
        signup_steps=[
            "Daftar akaun Cloudflare",
            "Buat projek Pages -> sambung repo GitHub atau upload folder",
            "Deploy; URL *.pages.dev diberikan",
        ],
        evidence="https://pages.cloudflare.com/ (produk awam Cloudflare)",
        tags=["static", "cdn"],
    ),
    Provider(
        id="instabox",
        name="InstaBox (microVM percuma, no card)",
        url="https://instabox.sh/",
        kind="dev",
        card_required="free",
        specs=[
            "4 vCPU / 8 GiB RAM",
            "20 GiB workspace disk + 16 GiB root",
            "5 snapshot, 100 GiB egress/bulan",
            "Tanpa kad kredit",
        ],
        pros=[
            "Tanpa kad kredit",
            "Spec besar untuk kerja agent/dev",
        ],
        cons=[
            "Bukan VPS berterusan: pause selepas 30 minit idle",
            "Maksimum 8 jam setiap sesi",
            "Ketersediaan boleh berubah",
        ],
        signup_steps=[
            "Buka https://instabox.sh/ dan daftar",
            "Ikut dashboard untuk cipta mesin",
            "Nota: mesin berhenti bila idle; sesuai untuk tugas sementara",
        ],
        evidence="free-for.dev README section IaaS (HTTP 200, disemak 2027-01-01)",
        tags=["dev", "no-card"],
    ),
    Provider(
        id="huggingface-spaces",
        name="Hugging Face Spaces (Docker)",
        url="https://huggingface.co/spaces",
        kind="dev",
        card_required="account",
        specs=[
            "CPU Basic percuma untuk Spaces awam",
            "Boleh deploy Dockerfile atau Gradio/Streamlit",
        ],
        pros=[
            "Boleh run servis web ringan dalam container percuma",
            "Sesuai untuk demo API/GUI",
        ],
        cons=[
            "Space awam; awak perlu kawal akses sendiri",
            "Bukan VM penuh; tiada akses root bebas",
            "Sumber terhad; boleh tidur/tamat bila tidak aktif",
        ],
        signup_steps=[
            "Daftar akaun Hugging Face",
            "Create new Space -> Docker",
            "Push Dockerfile dan app ke repo Space",
            "Semak URL https://<user>-<space>.hf.space",
        ],
        evidence="https://huggingface.co/spaces (produk awam)",
        tags=["docker", "web"],
    ),
    Provider(
        id="nektos-act",
        name="act (jalankan GitHub Actions secara lokal/sandbox)",
        url="https://github.com/nektos/act",
        kind="tool",
        card_required="free",
        specs=[
            "Jalankan workflow GitHub Actions dalam container Docker",
            "Boleh guna dengan runner self-hosted atau CI lain",
        ],
        pros=[
            "Uji CI tanpa push ke GitHub",
            "Repo open-source percuma",
        ],
        cons=[
            "Perlu Docker untuk jalan tempatan",
            "Bukan penyedia VPS",
        ],
        signup_steps=[
            "Lihat https://github.com/nektos/act untuk pemasangan",
            "Gunakan dalam VM Oracle/GCP atau Codespaces",
        ],
        evidence="https://github.com/nektos/act (repo awam GitHub)",
        tags=["tool", "ci"],
    ),
]


def provider_by_id(pid: str) -> Provider:
    for p in PROVIDERS:
        if p.id == pid:
            return p
    raise KeyError(f"provider tidak wujud: {pid}")


def providers_by_kind(kind: str) -> List[Provider]:
    return [p for p in PROVIDERS if p.kind == kind]


def render_catalog_md() -> str:
    lines: List[str] = []
    lines.append("# Katalog Free VPS & Compute")
    lines.append("")
    lines.append(f"Disemak: {CHECKED_AT} (WIB/UTC+7)")
    lines.append("")
    lines.append("| ID | Nama | Jenis | Kad | Spec utama | URL |")
    lines.append("|---|---|---|---|---|---|")
    for p in PROVIDERS:
        spec = p.specs[0] if p.specs else "-"
        lines.append(
            f"| `{p.id}` | {p.name} | {p.kind} | {p.card_required} | {spec} | {p.url} |"
        )
    lines.append("")
    for p in PROVIDERS:
        lines.append(f"## {p.name}")
        lines.append("")
        lines.append(f"- URL: {p.url}")
        lines.append(f"- Jenis: {p.kind} · Kad: {p.card_required}")
        lines.append(f"- Bukti: {p.evidence}")
        if p.notes:
            lines.append(f"- Nota: {p.notes}")
        lines.append("")
        lines.append("### Spec")
        for s in p.specs:
            lines.append(f"- {s}")
        lines.append("")
        lines.append("### Kelebihan")
        for s in p.pros:
            lines.append(f"- {s}")
        lines.append("")
        lines.append("### Kekurangan")
        for s in p.cons:
            lines.append(f"- {s}")
        lines.append("")
        lines.append("### Langkah daftar")
        for i, s in enumerate(p.signup_steps, 1):
            lines.append(f"{i}. {s}")
        lines.append("")
    return "\n".join(lines) + "\n"
