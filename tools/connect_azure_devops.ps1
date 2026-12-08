<#
.SYNOPSIS
  เชื่อมต่อ Git Remote (HTTPS) และส่งโค้ด + Tags ของทั้ง Platform Repo และ Application Repo
  ขึ้นไปยัง Azure DevOps
.EXAMPLE
  powershell -File d:\ciracore\tools\connect_azure_devops.ps1 `
    -PlatformRepoUrl "https://dev.azure.com/<org>/<project>/_git/iot-release-hub" `
    -AppRepoUrl "https://dev.azure.com/<org>/<project>/_git/box-inspect"
#>
param(
    [Parameter(Mandatory = $true)]
    [string]$PlatformRepoUrl,

    [Parameter(Mandatory = $true)]
    [string]$AppRepoUrl,

    [string]$PlatformDir = "D:\ciracore",
    [string]$AppDir      = "D:\box-inspect-app"
)

$ErrorActionPreference = "Stop"

function Connect-And-Push {
    param([string]$RepoDir, [string]$RemoteUrl, [string]$Label)
    Write-Host "=== กำลังเชื่อมต่อ $Label ($RepoDir) -> $RemoteUrl ==="
    Push-Location $RepoDir
    try {
        $existing = git remote
        if ($existing -contains "origin") {
            git remote set-url origin $RemoteUrl
        } else {
            git remote add origin $RemoteUrl
        }
        git push -u origin main
        git push origin --tags
        Write-Host "ส่งโค้ดและ Tags ของ $Label ขึ้น Azure DevOps สำเร็จ"
    } finally {
        Pop-Location
    }
}

Connect-And-Push -RepoDir $PlatformDir -RemoteUrl $PlatformRepoUrl -Label "Platform (iot-release-hub)"
Connect-And-Push -RepoDir $AppDir      -RemoteUrl $AppRepoUrl      -Label "Application (box-inspect)"
