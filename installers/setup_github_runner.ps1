<#
.SYNOPSIS
  ติดตั้งและลงทะเบียน GitHub Actions Self-hosted Runner บนเครื่อง Build (Windows + CiRA CORE)
  พร้อมตั้งค่า GitHub Environments (pilot, production) และ Secret RHUB_SIGNING_KEY ผ่าน gh CLI (ถ้ามี)
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [string]$RepoUrl,

    [string]$RunnerToken = "",
    [string]$RunnerDir   = "C:\actions-runner",
    [string]$RunnerName  = "$env:COMPUTERNAME-cira-build",
    [string]$RunnerLabel = "cira-build",
    [string]$KeyFile     = "D:\ReleaseStore\.keys\pipeline_ed25519.key",
    [switch]$ConfigureGitHubEnvironments
)

$ErrorActionPreference = "Stop"

Write-Host "=== ตั้งค่า GitHub Self-hosted Runner และ Environments ===" -ForegroundColor Cyan
Write-Host "Repository   : $RepoUrl"
Write-Host "Runner Dir   : $RunnerDir"
Write-Host "Runner Label : $RunnerLabel"

# 1. ตั้งค่า Environments (pilot, production) และ Secret RHUB_SIGNING_KEY ผ่าน gh CLI (ถ้าเลือกและล็อกอินไว้)
if ($ConfigureGitHubEnvironments) {
    $gh = Get-Command "gh" -ErrorAction SilentlyContinue
    if (-not $gh) {
        Write-Host "ไม่พบ GitHub CLI (gh) — กรุณาตั้งค่า Environments และ Secret ในหน้าเว็บ GitHub Settings เอง" -ForegroundColor Yellow
    } else {
        $repoSlug = ($RepoUrl -replace "^https?://github\.com/", "" -replace "\.git$", "").Trim("/")
        Write-Host "กำลังสร้าง Environment 'pilot' และ 'production' บน $repoSlug ..."
        & gh api --method PUT "repos/$repoSlug/environments/pilot" | Out-Null
        & gh api --method PUT "repos/$repoSlug/environments/production" | Out-Null

        if (Test-Path $KeyFile) {
            $privKey = (Get-Content $KeyFile -Raw).Trim()
            $privKey | & gh secret set RHUB_SIGNING_KEY --repo $repoSlug
            Write-Host "[OK] อัปโหลด Secret RHUB_SIGNING_KEY เรียบร้อย" -ForegroundColor Green
        }
        Write-Host "หมายเหตุ: เข้าหน้า GitHub -> Settings -> Environments เพื่อติ๊ก Required reviewers ให้ pilot และ production" -ForegroundColor Yellow
    }
}

# 2. ดาวน์โหลดและลงทะเบียน GitHub Actions Runner (ถ้ามี RunnerToken)
if (-not $RunnerToken) {
    Write-Host ""
    Write-Host "ยังไม่ได้ระบุ -RunnerToken กรุณาคัดลอก Token จากหน้าเว็บ GitHub:" -ForegroundColor Yellow
    Write-Host "  $RepoUrl/settings/actions/runners/new"
    Write-Host "แล้วรันซ้ำด้วย:"
    Write-Host "  .\installers\setup_github_runner.ps1 -RepoUrl `"$RepoUrl`" -RunnerToken `"<TOKEN>`""
    exit 0
}

if (-not (Test-Path $RunnerDir)) {
    New-Item -ItemType Directory -Path $RunnerDir -Force | Out-Null
}

$configCmd = Join-Path $RunnerDir "config.cmd"
if (-not (Test-Path $configCmd)) {
    Write-Host "กำลังดาวน์โหลด GitHub Actions Runner สำหรับ Windows x64 ..."
    $release = Invoke-RestMethod -Uri "https://api.github.com/repos/actions/runner/releases/latest"
    $asset = $release.assets | Where-Object { $_.name -like "actions-runner-win-x64-*.zip" } | Select-Object -First 1
    if (-not $asset) { throw "ไม่พบไฟล์ติดตั้ง actions-runner-win-x64 ใน GitHub Releases" }

    $zipPath = Join-Path $RunnerDir $asset.name
    Invoke-WebRequest -Uri $asset.browser_download_url -OutFile $zipPath
    Expand-Archive -Path $zipPath -DestinationPath $RunnerDir -Force
    Remove-Item $zipPath -Force
}

Push-Location $RunnerDir
try {
    & .\config.cmd --url $RepoUrl --token $RunnerToken --name $RunnerName --labels $RunnerLabel --unattended --replace
    if ($LASTEXITCODE -ne 0) { throw "config.cmd ล้มเหลว" }
    Write-Host ""
    Write-Host "[OK] ลงทะเบียน Runner '$RunnerName' (label: $RunnerLabel) สำเร็จ!" -ForegroundColor Green
    Write-Host "รันตัว Runner ได้ด้วยคำสั่ง: cd $RunnerDir ; .\run.cmd"
    Write-Host "(หมายเหตุ: เครื่อง Build ที่รัน CiRA CORE ต้องเปิดใน Desktop Session ที่มีผู้ใช้ sign in ค้างไว้ตาม ADR-0009)"
} finally {
    Pop-Location
}
