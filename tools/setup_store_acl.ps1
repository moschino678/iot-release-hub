<#
.SYNOPSIS
  สร้างโครงสร้าง Release Store, Dataset Store, Model Store จริง พร้อมตั้งค่าสิทธิ์ NTFS
  ตามข้อกำหนดใน data-design.md หัวข้อ 3 และ security.md (NFR-2, NFR-11)
#>
param(
    [string]$ReleaseStore = "D:\ReleaseStore",
    [string]$DatasetStore = "D:\DatasetStore",
    [string]$ModelStore   = "D:\ModelStore",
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

# หากระบุบัญชีแยกตามบทบาทขององค์กร ให้ตั้ง NTFS ACL แบบ Create-Only (ห้าม Modify/Delete) บน reports/
if ($PipelineAccount) {
    icacls "$ReleaseStore\apps" /grant "${PipelineAccount}:(OI)(CI)M" | Out-Null
    icacls "$ReleaseStore\reports" /grant "${PipelineAccount}:(OI)(CI)RX" | Out-Null
}

if ($SiteAccount) {
    # อ่าน apps/ อย่างเดียว
    icacls "$ReleaseStore\apps" /grant "${SiteAccount}:(OI)(CI)RX" | Out-Null
    # สร้างไฟล์และโฟลเดอร์ใหม่ใน reports/ ได้ (WD, AD, RX) แต่ห้ามลบหรือแก้ไฟล์เดิม (Deny DE, DC, WD บนไฟล์ที่มีอยู่)
    icacls "$ReleaseStore\reports" /grant "${SiteAccount}:(OI)(CI)(RX,WD,AD)" | Out-Null
    icacls "$ReleaseStore\reports" /deny  "${SiteAccount}:(OI)(DE,DC)" | Out-Null
}

if ($HubAccount) {
    icacls "$ReleaseStore" /grant "${HubAccount}:(OI)(CI)RX" | Out-Null
}

Write-Host "Provisioned stores:"
Write-Host "  Release Store : $ReleaseStore"
Write-Host "  Dataset Store : $DatasetStore"
Write-Host "  Model Store   : $ModelStore"
