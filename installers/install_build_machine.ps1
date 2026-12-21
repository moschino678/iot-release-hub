<#
.SYNOPSIS
  ตัวติดตั้งเครื่อง Build (Windows + CiRA CORE) แบบคลิกเดียว
  ติดตั้งแพ็กเกจ release-hub (`rhub` CLI), ตรวจเครื่องมือที่จำเป็น และเตรียมโฟลเดอร์ Store
#>
[CmdletBinding()]
param(
    [string]$PlatformDir  = (Resolve-Path "$PSScriptRoot\..").Path,
    [string]$ReleaseStore = "D:\ReleaseStore",
    [string]$DatasetStore = "D:\DatasetStore",
    [string]$ModelStore   = "D:\ModelStore",
    [string]$CiraDir      = "C:\CiRA-CORE",
    [string]$PythonExe    = "python"
)

$ErrorActionPreference = "Stop"

Write-Host "=== ติดตั้งเครื่อง Build (Windows + CiRA CORE) ===" -ForegroundColor Cyan
$resolvedPy = (Get-Command $PythonExe -ErrorAction Stop).Source
$null = Get-Command "git" -ErrorAction Stop

Write-Host "[1/4] ติดตั้งแพ็กเกจ release-hub (rhub CLI + dev tools) ..."
& $resolvedPy -m pip install --upgrade pip | Out-Null
& $resolvedPy -m pip install -e "$PlatformDir[dev]"
if ($LASTEXITCODE -ne 0) { throw "pip install ล้มเหลว" }

Write-Host "[2/4] ตรวจสอบเครื่องมือ rhub, ruff และ pytest ..."
& $resolvedPy -m release_hub.cli --help | Out-Null
& $resolvedPy -m ruff --version
& $resolvedPy -m pytest --version

Write-Host "[3/4] ตรวจสอบโฟลเดอร์ CiRA CORE และสร้างโฟลเดอร์ Store ..."
if (Test-Path $CiraDir) {
    Write-Host "  พบ CiRA CORE ที่ $CiraDir" -ForegroundColor Green
} else {
    Write-Host "  คำเตือน: ยังไม่พบ CiRA CORE ที่ $CiraDir (ต้องติดตั้งก่อนรัน Golden Evaluation)" -ForegroundColor Yellow
}

foreach ($dir in @($ReleaseStore, "$ReleaseStore\apps", "$ReleaseStore\reports", $DatasetStore, $ModelStore)) {
    if (-not (Test-Path $dir)) {
        New-Item -ItemType Directory -Path $dir -Force | Out-Null
    }
}

Write-Host "[4/4] สร้างคีย์เซ็น Ed25519 (ถ้ายังไม่มี) ..."
$keysDir = Join-Path $ReleaseStore ".keys"
$privKey = Join-Path $keysDir "pipeline_ed25519.key"
$pubKey  = Join-Path $keysDir "pipeline_ed25519.pub"
if (-not (Test-Path $privKey)) {
    New-Item -ItemType Directory -Path $keysDir -Force | Out-Null
    $jsonOut = & $resolvedPy -m release_hub.cli keygen --key-id "cira-pipeline-2026" | ConvertFrom-Json
    [System.IO.File]::WriteAllText($privKey, $jsonOut.private_key + "`n")
    [System.IO.File]::WriteAllText($pubKey, $jsonOut.public_key + "`n")
    Write-Host "  สร้างคีย์ใหม่ที่ $keysDir เรียบร้อย" -ForegroundColor Green
} else {
    Write-Host "  พบคีย์เดิมอยู่แล้วที่ $privKey"
}

Write-Host ""
Write-Host "[OK] เตรียมเครื่อง Build เสร็จสมบูรณ์!" -ForegroundColor Green
Write-Host "ขั้นตอนถัดไป: รัน installers\setup_github_runner.ps1 เพื่อเชื่อมกับ GitHub Actions"
