# verify_oci_24_7.ps1
# Tujuan: tunggu penunggu kapasiti OCI (oci_capacity_wait.py) selesai, kemudian:
#   1) Jika VM berjaya dicipta -> jalankan oci_post_launch.py untuk sahkan SSH/cloud-init/services.
#   2) Simpan ringkasan ke tools\oci_final_report.json
#
# Guna:
#   powershell -ExecutionPolicy Bypass -File tools\verify_oci_24_7.ps1
param(
    [string]$ProjectDir = (Split-Path -Parent $PSScriptRoot),
    [string]$Bundle = "bundle-oci",
    [string]$State = "tools\oci_launch_state.json",
    [string]$Evidence = "tools\post_launch_evidence.json",
    [string]$FinalReport = "tools\oci_final_report.json",
    [int]$WaitSeconds = 1500,
    [double]$MaxHours = 13
)

$ErrorActionPreference = "Stop"
Set-Location $ProjectDir

$statePath = Join-Path $ProjectDir $State
$deadline = (Get-Date).AddHours($MaxHours)

Write-Host "[verify] menunggu penunggu kapasiti selesai (maks $(($deadline - (Get-Date)).TotalMinutes.ToString('0')) min) ..."

$launched = $false
while ((Get-Date) -lt $deadline) {
    if (Test-Path $statePath) {
        try {
            $s = Get-Content $statePath -Raw | ConvertFrom-Json
            # Tunggu hingga public_ip tersedia (status "running" atau "launched" + running.public_ip)
            if ($s.status -eq "running" -or ($s.status -eq "launched" -and $s.running -and $s.running.public_ip)) {
                Write-Host "[verify] state = $($s.status) ip = $($s.running.public_ip)"
                $launched = $true
                break
            }
            if (($s.status -eq "error" -or $s.status -eq "timeout") -and -not ($s.running -and $s.running.public_ip)) {
                Write-Host "[verify] state = $($s.status) sebab: $($s.last_reason)"
                break
            }
        } catch {
            # fail mungkin sedang ditulis
        }
    }
    Start-Sleep -Seconds 15
}

$report = [ordered]@{
    time = (Get-Date).ToUniversalTime().ToString("yyyy-MM-ddTHH:mm:ssZ")
    launched = $launched
    state = $null
    post_launch_exit = $null
    evidence_file = $Evidence
}

if (Test-Path $statePath) {
    $report.state = Get-Content $statePath -Raw | ConvertFrom-Json
}

if ($launched) {
    Write-Host "[verify] menjalankan oci_post_launch.py ..."
    & python tools\oci_post_launch.py --bundle $Bundle --state $State --out $Evidence --wait-seconds $WaitSeconds
    $report.post_launch_exit = $LASTEXITCODE
    Write-Host "[verify] post_launch exit = $LASTEXITCODE"
}

$report | ConvertTo-Json -Depth 12 | Set-Content -Path (Join-Path $ProjectDir $FinalReport) -Encoding UTF8
Write-Host "[verify] laporan akhir ditulis ke $FinalReport"
