# Runbook: เตรียมเครื่องหน้างานใหม่

| | |
|---|---|
| รหัสเอกสาร | RH-OPS-001 |
| เจ้าของเอกสาร | Platform maintainer |
| ผู้อนุมัติ | เจ้าของโครงการ และ IT |
| สถานะ | ร่าง ยังไม่เคยทำตามขั้นตอนนี้กับเครื่องจริง (จะยืนยันใน WP-5 และ WP-8) |
| รุ่นเอกสาร | 0.1 (2026-11-24) |
| ผู้ใช้เอกสาร | Platform maintainer ร่วมกับฝ่าย IT ของจุดติดตั้ง |

ขั้นตอนนี้ทำครั้งเดียวต่อเครื่อง หลังจากนั้นการเปลี่ยนรุ่นทั้งหมดทำผ่าน Updater

## 1. สิ่งที่ต้องมีก่อนเริ่ม

| # | รายการ | ใครจัดหา | ตรวจอย่างไร |
|---|---|---|---|
| 1 | เครื่อง Windows 10 หรือ 11 แบบ 64-bit พร้อม GPU ตามที่ application ต้องการ | จุดติดตั้ง | `winver` และ Device Manager |
| 2 | บัญชีผู้ใช้ Windows สำหรับรันระบบตรวจจับ ไม่ใช่บัญชีผู้ดูแล | IT | sign in ได้ |
| 3 | CiRA CORE build ที่ application ระบุใน `cira_core_builds` ติดตั้งและ activate แล้ว | Platform maintainer (ใช้ตัวติดตั้งของผู้ผลิต) | เปิดโปรแกรมแล้วดูเลข build มุมขวาบน |
| 4 | Python 3.10 แยกสำหรับ CiRA พร้อม pip แนะนำให้เป็น venv เช่น `C:\release-hub-py` | Platform maintainer | `C:\release-hub-py\Scripts\python.exe --version` |
| 5 | สิทธิ์ของบัญชีในข้อ 2 ต่อ Release Store: อ่าน `apps\` และสร้างไฟล์ใน `reports\<site>\` | IT | ข้อ 3.2 ด้านล่าง |
| 6 | ไฟล์ `config/sites/<site>.json` ของเครื่องนี้อยู่ใน release ที่จะติดตั้ง | Developer | ดูใน repo ของ application |
| 7 | ชื่อ Site owner และ Site operator ของจุดนี้ | หัวหน้าจุดติดตั้ง | บันทึกใน `sites.json` ฟิลด์ `owner` |

ถ้าเครื่องเข้าโฟลเดอร์แชร์ไม่ได้ (สมมติฐาน A1 ไม่จริงสำหรับจุดนี้) ให้เตรียมไฟล์ bundle และ `.sha256` ในสื่อบันทึก และใช้ `--from-file` ในข้อ 4

## 2. ตั้งชื่อจุดติดตั้ง

| กติกา | ตัวอย่าง |
|---|---|
| ตัวพิมพ์เล็ก ตัวเลข และ `-` เท่านั้น ไม่เกิน 40 ตัวอักษร | `plant-a-line-1` |
| ไม่ซ้ำกันทั้งองค์กร | — |
| ไม่เปลี่ยนหลังเริ่มใช้ เพราะรายงานย้อนหลังผูกกับชื่อนี้ | — |

## 3. ตรวจก่อนติดตั้ง

### 3.1 CiRA CORE

1. เปิด CiRA CORE ด้วยมือหนึ่งครั้ง ยืนยันว่า license ใช้ได้ และจดเลข build
2. ถ้า application มีกล่อง DeepDetect ยืนยันว่า GPU ถูกใช้ได้ในโปรแกรม
3. ปิดโปรแกรม

### 3.2 Release Store

ใน PowerShell ของบัญชีที่จะรันระบบ:

```powershell
$store = "\\fileserver\release-hub"                 # ใช้ path จริง
Get-ChildItem "$store\apps\<app>\channels"          # ต้องเห็นไฟล์ channel
"test" | Out-File "$store\reports\<site>\_probe.txt" # ต้องสร้างได้
"x" | Out-File "$store\apps\_probe.txt"              # ต้องถูกปฏิเสธ
```

ผลที่ต้องได้: บรรทัดที่ 2 และ 3 สำเร็จ บรรทัดที่ 4 ถูกปฏิเสธ ถ้าบรรทัดที่ 4 สำเร็จ ให้หยุดและแจ้ง IT เพราะเครื่องหน้างานเขียน store ได้ (ขัดกับ NFR-2)
ไฟล์ `_probe.txt` ใน `reports\` ลบโดยบัญชีนี้ไม่ได้ตามการออกแบบ แจ้ง Platform maintainer ให้ลบ

### 3.3 Port ที่เปิดอยู่

```powershell
netstat -ano | findstr LISTENING
```

บันทึกผลไว้เทียบหลังติดตั้ง ระบบนี้ต้องไม่เพิ่ม port ขาเข้า (NFR-1)
ถ้าใช้ API Server ของผู้ผลิต (พอร์ต 8082) ต้องมีกฎ firewall จำกัดผู้เรียก เพราะไม่มีการยืนยันตัวตน

## 4. ติดตั้ง

1. คัดลอกชุดไฟล์ `site\` ของ platform จาก release ล่าสุดมาไว้ชั่วคราว เช่น `C:\temp\site\`
   (หลังติดตั้งเสร็จ ชุดไฟล์นี้จะอยู่ใน `C:\release-hub\current\site\` และอัปเดตไปกับ release)
2. sign in ด้วยบัญชีที่จะรันระบบ แล้วรัน:

```powershell
C:\release-hub-py\Scripts\python.exe C:\temp\site\site_setup.py `
  --site plant-a-line-1 `
  --store \\fileserver\release-hub `
  --python C:\release-hub-py\Scripts\python.exe `
  --cira-dir C:\CiRA-CORE
```

   สำหรับเครื่องที่เข้า store ไม่ได้ เพิ่ม `--from-file E:\<app>-<version>.tar.gz`

3. สคริปต์ทำตามลำดับ และหยุดที่ขั้นแรกที่ไม่ผ่าน:

| ขั้น | ถ้าไม่ผ่าน |
|---|---|
| ตรวจ Windows, Python 3.10, CiRA CORE และ build | แก้ตามข้อความ แล้วรันใหม่ |
| ตรวจการเข้า store | กลับไปข้อ 3.2 |
| สร้าง `C:\release-hub` และ `site-config.json` | ตรวจสิทธิ์เขียนของบัญชี |
| ติดตั้งรุ่นที่ channel ของจุดนี้ประกาศ | ดูรหัสข้อผิดพลาดใน `support-and-incident.md` หัวข้อ 3 |
| สร้างงาน `ReleaseHub-Start` ใน Task Scheduler | ตรวจนโยบายของเครื่องที่ห้ามสร้างงาน |
| สร้าง shortcut "อัปเดต CiRA" บน desktop | — |

สคริปต์รันซ้ำได้โดยไม่สร้างของซ้ำ

## 5. ตั้งค่าที่สคริปต์ไม่ทำ

สคริปต์ไม่ตั้งค่าเหล่านี้ เพราะเป็นนโยบายของ IT และเกี่ยวกับรหัสผ่าน:

| ตั้งค่า | เหตุผล | ผู้ทำ |
|---|---|---|
| sign in อัตโนมัติของบัญชีที่รันระบบ หลังเครื่องเปิด | บน Windows กล่อง DeepDetect ต้องมี desktop (C7) | IT ตามนโยบาย |
| ล็อกหน้าจออัตโนมัติ | ระบบทำงานต่อได้ขณะหน้าจอล็อก (POC ทดสอบแล้ว) | IT |
| ปิดการ sleep และ hibernate | เครื่องต้องรันตลอด | IT |
| ช่วงเวลาที่ Windows Update รีสตาร์ทเครื่องได้ | ไม่ให้รีสตาร์ทกลางกะผลิต | IT ร่วมกับหัวหน้าจุดติดตั้ง |
| กฎ firewall สำหรับ port ที่ application เปิด | ดูข้อ 3.3 | IT |

## 6. ตรวจรับ

ทำทุกข้อ และบันทึกผลในตารางท้ายเอกสาร:

| # | ทดสอบ | ผลที่ต้องได้ |
|---|---|---|
| 1 | รีสตาร์ทเครื่อง รอ sign in อัตโนมัติ | CiRA CORE เปิดเองพร้อม flow ในโหมดรัน ไม่มีแถบเครื่องมือแก้ flow |
| 2 | เปิด `C:\release-hub\heartbeat.json` หลังเปิดเครื่อง 3 นาที | `release` และ `package` เท่ากับรุ่นของ channel และ `restart_required` เป็น `false` |
| 3 | ดับเบิลคลิก "อัปเดต CiRA" | หน้าจอแสดง "เครื่องนี้ใช้รุ่นล่าสุดแล้ว" ชื่อจุดติดตั้งและกลุ่มถูกต้อง |
| 4 | ปิดหน้าต่าง Updater แล้วดู Task Manager หลัง 1 นาที | ไม่มี process ของ Updater ค้าง |
| 5 | ดู `\\...\reports\<site>\` | มีรายงาน `install` และ `check` |
| 6 | รัน `netstat` อีกครั้ง | ไม่มี port ขาเข้าเพิ่มจากข้อ 3.3 (ยกเว้น port ของ loopback ระหว่าง Updater เปิด) |
| 7 | ให้ Site operator ลองเปิด Updater เอง | เปิดและอ่านหน้าจอเข้าใจโดยไม่มีคำอธิบาย |
| 8 | ล็อกหน้าจอ 10 นาที แล้วดู heartbeat | เวลาใน heartbeat ยังเดินต่อ |

## 7. ลงทะเบียนจุดติดตั้ง

1. Developer เพิ่มหรือยืนยัน `config/sites/<site>.json` ใน repo ของ application พร้อม `channel`, `owner` และ `description`
2. release ถัดไปจะอัปเดต `sites.json` ใน store และจุดนี้จะปรากฏใน Hub

จุดใหม่เริ่มที่ channel `production` เว้นแต่เป็นจุดนำร่อง

## 8. การถอนเครื่องออกจากระบบ

1. ลบ `config/sites/<site>.json` ใน release ถัดไป
2. ลบงาน `ReleaseHub-Start` และ shortcut
3. เก็บ `C:\release-hub\logs\` ไว้ตามนโยบายการเก็บรักษา แล้วลบ `C:\release-hub`
4. รายงานใน store ของจุดนี้ไม่ลบ (NFR-11)

## บันทึกการตรวจรับ

| จุดติดตั้ง | วันที่ | CiRA CORE build | รุ่นที่ติดตั้ง | ผู้ทำ | ข้อ 1-8 ผ่าน | หมายเหตุ |
|---|---|---|---|---|---|---|
| | | | | | | |

## ประวัติการแก้ไข

| รุ่น | วันที่ | ผู้แก้ | การเปลี่ยนแปลง |
|---|---|---|---|
| 0.1 | 2026-11-24 | Claude ตามข้อมูลและการตัดสินใจของเจ้าของโครงการ | รุ่นแรก |
