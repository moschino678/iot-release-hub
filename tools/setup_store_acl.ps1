<#
.SYNOPSIS
  สร้างโฟลเดอร์แชร์ SMB และตั้งค่าสิทธิ์ NTFS สำหรับ Release Store, Dataset Store, Model Store
  ตามข้อกำหนดใน data-design.md หัวข้อ 3 และ security.md (NFR-2, NFR-11)

.EXAMPLE
  # โหมดจำลองบนเครื่องนี้ (สร้างบัญชีทดสอบ 3 บัญชีในเครื่องอัตโนมัติ — รันด้วยสิทธิ์ Administrator):
  .\tools\setup_store_acl.ps1 -ReleaseStore "D:\ReleaseStore" -CreateSmbShare -CreateLocalTestAccounts

.EXAMPLE
  # โหมดใช้บัญชีปัจจุบันบนเครื่องนี้:
  .\tools\setup_store_acl.ps1 -ReleaseStore "D:\ReleaseStore" -CreateSmbShare -UseCurrentUser
#>
[CmdletBinding()]
param(
    [string]$ReleaseStore    = "D:\ReleaseStore",
    [string]$DatasetStore    = "D:\DatasetStore",
    [string]$ModelStore      = "D:\ModelStore",
    [string]$ShareName       = "ReleaseStore",
    [switch]$CreateSmbShare,
    [switch]$CreateLocalTestAccounts,
    [switch]$UseCurrentUser,
    [string]$PipelineAccount = "",
    [string]$SiteAccount     = "",
    [string]$HubAccount      = ""
)

$ErrorActionPreference = "Stop"

foreach ($dir in @($ReleaseStore, "$ReleaseStore\apps", "$ReleaseStore\reports", $DatasetStore, $ModelStore)) {
    if (-not (Test-Path $dir)) {
        New-Item -ItemType Directory -Path $dir -Force | Out-Null
    }
}

# โหมดจำลอง: สร้างบัญชี Local 3 บัญชีบนเครื่องนี้เพื่อทดสอบสิทธิ์จริง
if ($CreateLocalTestAccounts) {
    $testPwd = ConvertTo-SecureString "RhubTest#2026!" -AsPlainText -Force
    $localAccounts = @(
        @{ Name = "svc-rhub-pipeline"; Desc = "IoT Release Hub - Pipeline (Test)" },
        @{ Name = "svc-rhub-site";     Desc = "IoT Release Hub - Site (Test)" },
        @{ Name = "svc-rhub-hub";      Desc = "IoT Release Hub - Hub (Test)" }
    )
    foreach ($acc in $localAccounts) {
        if (-not (Get-LocalUser -Name $acc.Name -ErrorAction SilentlyContinue)) {
            New-LocalUser -Name $acc.Name -Password $testPwd -Description $acc.Desc -PasswordNeverExpires -UserMayNotChangePassword -ErrorAction Stop | Out-Null
            Write-Host "[OK] สร้างบัญชีจำลอง $env:COMPUTERNAME\$($acc.Name)" -ForegroundColor Green
        } else {
            Write-Host "พบบัญชีจำลอง $env:COMPUTERNAME\$($acc.Name) อยู่แล้ว"
        }
    }
    $PipelineAccount = "$env:COMPUTERNAME\svc-rhub-pipeline"
    $SiteAccount     = "$env:COMPUTERNAME\svc-rhub-site"
    $HubAccount      = "$env:COMPUTERNAME\svc-rhub-hub"
} elseif ($UseCurrentUser) {
    $me = "$env:USERDOMAIN\$env:USERNAME"
    $PipelineAccount = $me
    $HubAccount      = $me
}

# 1. ตั้งค่าสิทธิ์ NTFS แยกตามบัญชี 3 บทบาท (Least Privilege)
if ($PipelineAccount) {
    Write-Host "ตั้งสิทธิ์ Pipeline ($PipelineAccount): เขียน apps/, อ่าน reports/ ..."
    icacls "$ReleaseStore" /grant "${PipelineAccount}:(OI)(CI)RX" | Out-Null
    icacls "$ReleaseStore\apps" /grant "${PipelineAccount}:(OI)(CI)M" | Out-Null
    icacls "$ReleaseStore\reports" /grant "${PipelineAccount}:(OI)(CI)RX" | Out-Null
}

if ($SiteAccount) {
    Write-Host "ตั้งสิทธิ์ Site ($SiteAccount): อ่าน apps/ อย่างเดียว, สร้างไฟล์ใหม่ใน reports/ แต่ห้ามแก้/ลบ ..."
    icacls "$ReleaseStore" /grant "${SiteAccount}:(OI)(CI)RX" | Out-Null
    icacls "$ReleaseStore\apps" /grant "${SiteAccount}:(OI)(CI)RX" | Out-Null
    # สร้างไฟล์และโฟลเดอร์ใหม่ใน reports/ ได้ (WD, AD, RX) แต่ห้ามลบหรือแก้ไฟล์เดิม (Deny DE, DC)
    icacls "$ReleaseStore\reports" /grant "${SiteAccount}:(OI)(CI)(RX,WD,AD)" | Out-Null
    icacls "$ReleaseStore\reports" /deny  "${SiteAccount}:(OI)(DE,DC)" | Out-Null
}

if ($HubAccount) {
    Write-Host "ตั้งสิทธิ์ Hub ($HubAccount): อ่านอย่างเดียวทั้ง Release Store ..."
    icacls "$ReleaseStore" /grant "${HubAccount}:(OI)(CI)RX" | Out-Null
}

# 2. สร้าง SMB File Share (เมื่อระบุ -CreateSmbShare และรันด้วยสิทธิ์ Administrator)
if ($CreateSmbShare) {
    $existing = Get-SmbShare -Name $ShareName -ErrorAction SilentlyContinue
    if ($existing) {
        Write-Host "พบ SMB Share '$ShareName' อยู่แล้ว -> อัปเดตสิทธิ์เรียบร้อย"
    } else {
        $shareParams = @{
            Name        = $ShareName
            Path        = $ReleaseStore
            Description = "CiRA CORE IoT Release Hub - Release Store"
            ErrorAction = "Stop"
        }
        $changeAccounts = @($PipelineAccount, $SiteAccount) | Where-Object { $_ } | Select-Object -Unique
        $readAccounts = @($HubAccount) | Where-Object { $_ -and ($changeAccounts -notcontains $_) } | Select-Object -Unique
        if ($changeAccounts.Count -gt 0) { $shareParams["ChangeAccess"] = $changeAccounts }
        if ($readAccounts.Count -gt 0)   { $shareParams["ReadAccess"]   = $readAccounts }
        New-SmbShare @shareParams | Out-Null
        Write-Host "[OK] สร้าง SMB Share \\$env:COMPUTERNAME\$ShareName เรียบร้อย" -ForegroundColor Green
    }
}

Write-Host ""
Write-Host "Provisioned stores:" -ForegroundColor Green
Write-Host "  Release Store : $ReleaseStore"
Write-Host "  Dataset Store : $DatasetStore"
Write-Host "  Model Store   : $ModelStore"
if ($CreateSmbShare) {
    Write-Host "  SMB Share UNC : \\$env:COMPUTERNAME\$ShareName"
}
