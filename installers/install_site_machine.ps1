<#
.SYNOPSIS
  ตัวติดตั้งเครื่องหน้างานแบบคลิกเดียว (Site Machine One-Click Installer)
  ตั้งค่า C:\release-hub, เชื่อม Release Store, สร้าง Task Scheduler เปิด CiRA CORE อัตโนมัติ
  และสร้างไอคอน "อัปเดต CiRA" บนหน้า Desktop (ตาม site-setup-runbook.md)
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [string]$SiteName,

    [string]$AppName     = "box-inspect",
    [ValidateSet("staging", "pilot", "production")]
    [string]$Channel     = "production",
    [string]$StorePath   = "D:\ReleaseStore",
    [string]$CiraDir     = "C:\CiRA-CORE",
    [string]$SiteRoot    = "C:\release-hub",
    [string]$PythonExe   = "python",
    [string]$FromFile    = ""
)

$ErrorActionPreference = "Stop"

Write-Host "=== ติดตั้งเครื่องหน้างาน IoT Release Hub ===" -ForegroundColor Cyan
$resolvedPy = (Get-Command $PythonExe -ErrorAction Stop).Source
$platformDir = (Resolve-Path "$PSScriptRoot\..").Path
$setupScript = Join-Path $platformDir "site\site_setup.py"

if (-not (Test-Path $CiraDir)) {
    throw "ไม่พบโฟลเดอร์ CiRA CORE ที่ $CiraDir กรุณาติดตั้ง CiRA CORE ก่อน"
}
if (-not $FromFile -and -not (Test-Path $StorePath)) {
    throw "เข้าถึง Release Store ไม่ได้: $StorePath (ตรวจการเชื่อมต่อเครือข่ายหรือใช้ -FromFile)"
}

Write-Host "จุดติดตั้ง (Site) : $SiteName"
Write-Host "แอปพลิเคชัน      : $AppName"
Write-Host "กลุ่ม (Channel)  : $Channel"
Write-Host "Release Store    : $StorePath"
Write-Host "CiRA CORE        : $CiraDir"
Write-Host "Site Root        : $SiteRoot"
Write-Host ""

$argsList = @(
    "-X", "utf8", $setupScript,
    "--app", $AppName,
    "--site", $SiteName,
    "--channel", $Channel,
    "--store", $StorePath,
    "--python", $resolvedPy,
    "--cira-dir", $CiraDir,
    "--root", $SiteRoot
)
if ($FromFile) {
    $argsList += @("--from-file", $FromFile)
}

& $resolvedPy @argsList
if ($LASTEXITCODE -ne 0) {
    throw "การตั้งค่าเครื่องหน้างานล้มเหลว (exit code $LASTEXITCODE)"
}

Write-Host ""
Write-Host "[OK] ตั้งค่าเครื่องหน้างาน '$SiteName' เสร็จสมบูรณ์!" -ForegroundColor Green
Write-Host "  1. ไอคอน 'อัปเดต CiRA' พร้อมใช้งานบนหน้า Desktop"
Write-Host "  2. งานเปิดอัตโนมัติ 'ReleaseHub-Start' ถูกสร้างใน Task Scheduler แล้ว"
Write-Host "  3. กรุณาตรวจสอบกับฝ่าย IT: ตั้งค่า Windows Auto Sign-in และปิดโหมด Sleep/Hibernation"
