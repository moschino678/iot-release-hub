<#
.SYNOPSIS
  เชื่อมต่อ Git Remote (HTTPS) และส่งโค้ด + Tags ของ Platform Repo (D:\ciracore)
  และ Application Repo (D:\box-inspect-app) ขึ้นไปยัง GitHub

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File d:\ciracore\tools\connect_github.ps1 `
    -PlatformRepoUrl "https://github.com/<username>/iot-release-hub.git" `
    -AppRepoUrl "https://github.com/<username>/box-inspect.git"
#>
param(
    [Parameter(Mandatory = $true)]
    [string]$PlatformRepoUrl,

    [Parameter(Mandatory = $false)]
    [string]$AppRepoUrl = "",

    [string]$PlatformDir = "D:\ciracore",
    [string]$AppDir      = "D:\box-inspect-app"
)

$ErrorActionPreference = "Stop"

function Connect-And-Push {
    param([string]$RepoDir, [string]$RemoteUrl, [string]$Label)
    if (-not (Test-Path $RepoDir)) {
        Write-Warning "ไม่พบโฟลเดอร์ $RepoDir ข้ามการส่ง $Label"
        return
    }
    Write-Host "=== กำลังเชื่อมต่อ $Label ($RepoDir) -> $RemoteUrl ===" -ForegroundColor Cyan
    Push-Location $RepoDir
    try {
        $existing = git remote
        if ($existing -contains "origin") {
            git remote set-url origin $RemoteUrl
        } else {
            git remote add origin $RemoteUrl
        }
        git branch -M main
        git push -u origin main
        git push origin --tags
        Write-Host "ส่งโค้ดและ Tags ของ $Label ขึ้น GitHub สำเร็จ" -ForegroundColor Green
    } finally {
        Pop-Location
    }
}

Connect-And-Push -RepoDir $PlatformDir -RemoteUrl $PlatformRepoUrl -Label "Platform (iot-release-hub)"
if ($AppRepoUrl -ne "") {
    Connect-And-Push -RepoDir $AppDir -RemoteUrl $AppRepoUrl -Label "Application (box-inspect)"
}
