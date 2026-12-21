<#
.SYNOPSIS
  ติดตั้ง Release Hub เป็นบริการอัตโนมัติบน Windows (เปิดเองตอนบูต + ล็อกอิน + Rotating Log)
  รองรับทั้ง NSSM (Windows Service) และ Windows Task Scheduler (ONSTART) โดยไม่ต้องโหลดเพิ่ม
#>
[CmdletBinding()]
param(
    [string]$PlatformDir = (Resolve-Path "$PSScriptRoot\..").Path,
    [string]$StorePath   = "D:\ReleaseStore",
    [string]$ConfigPath  = "C:\ProgramData\ReleaseHub\hub-config.json",
    [string]$BindHost    = "0.0.0.0",
    [int]$Port           = 8080,
    [string]$AdminUser   = "admin",
    [string]$AdminPass   = "",
    [string]$PythonExe   = "python",
    [string]$ServiceName = "ReleaseHubService"
)

$ErrorActionPreference = "Stop"

Write-Host "=== ติดตั้ง Release Hub Service ===" -ForegroundColor Cyan
$resolvedPy = (Get-Command $PythonExe -ErrorAction Stop).Source
Write-Host "Python       : $resolvedPy"
Write-Host "Platform Dir : $PlatformDir"
Write-Host "Release Store: $StorePath"
Write-Host "Config Path  : $ConfigPath"

# 1. สร้าง/อัปเดตไฟล์ตั้งค่า hub-config.json
$startHub = Join-Path $PlatformDir "start_hub.py"
$initArgs = @("-X", "utf8", $startHub, "--config", $ConfigPath, "--store", $StorePath, "--host", $BindHost, "--port", "$Port", "--init-config")
& $resolvedPy @initArgs
if ($LASTEXITCODE -ne 0) { throw "Failed to initialize hub-config.json" }

if ($AdminUser -and $AdminPass) {
    $userArgs = @("-X", "utf8", $startHub, "--config", $ConfigPath, "--add-user", $AdminUser, "--password", $AdminPass)
    & $resolvedPy @userArgs
    if ($LASTEXITCODE -ne 0) { throw "Failed to add Hub admin user" }
} elseif ($AdminUser) {
    Write-Host "คำแนะนำ: ตั้งรหัสผ่านล็อกอิน Hub ได้ด้วยคำสั่ง:" -ForegroundColor Yellow
    Write-Host "  python -X utf8 `"$startHub`" --config `"$ConfigPath`" --add-user $AdminUser"
}

# 2. ลงทะเบียนเปิดอัตโนมัติ (ใช้ NSSM เป็น Windows Service ถ้ามี มิฉะนั้นใช้ Scheduled Task ONSTART)
$nssm = Get-Command "nssm" -ErrorAction SilentlyContinue
if ($nssm) {
    Write-Host "พบ NSSM -> ลงทะเบียนเป็น Windows Service ชื่อ $ServiceName ..." -ForegroundColor Green
    & $nssm.Source stop $ServiceName 2>$null | Out-Null
    & $nssm.Source remove $ServiceName confirm 2>$null | Out-Null
    & $nssm.Source install $ServiceName $resolvedPy "-X utf8 `"$startHub`" --config `"$ConfigPath`" --no-browser"
    & $nssm.Source set $ServiceName AppDirectory $PlatformDir
    & $nssm.Source set $ServiceName Start SERVICE_AUTO_START
    & $nssm.Source set $ServiceName DisplayName "CiRA CORE IoT Release Hub (Read-Only)"
    & $nssm.Source start $ServiceName
} else {
    Write-Host "ลงทะเบียนผ่าน Windows Task Scheduler ($ServiceName, เริ่มทำงานอัตโนมัติตอนเปิดเครื่อง) ..." -ForegroundColor Green
    $action = New-ScheduledTaskAction -Execute $resolvedPy -Argument "-X utf8 `"$startHub`" --config `"$ConfigPath`" --no-browser" -WorkingDirectory $PlatformDir
    $trigger = New-ScheduledTaskTrigger -AtStartup
    $settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1) -ExecutionTimeLimit ([TimeSpan]::Zero)
    Register-ScheduledTask -TaskName $ServiceName -Action $action -Trigger $trigger -Settings $settings -User "SYSTEM" -RunLevel Highest -Force | Out-Null
    Start-ScheduledTask -TaskName $ServiceName
}

Write-Host ""
Write-Host "[OK] ติดตั้ง Release Hub Service เสร็จสมบูรณ์!" -ForegroundColor Green
Write-Host "  URL      : http://127.0.0.1:$Port"
Write-Host "  Config   : $ConfigPath"
Write-Host "  Logs     : C:\ProgramData\ReleaseHub\logs\hub.log"
