# Detailed Design: Updater, Installer และ Site Runtime

| | |
|---|---|
| รหัสเอกสาร | RH-DES-003 |
| เจ้าของเอกสาร | Developer ของ platform |
| ผู้อนุมัติ | เจ้าของโครงการ |
| สถานะ | ร่าง |
| รุ่นเอกสาร | 0.1 (2026-11-24) |
| ครอบคลุม | FR-U1 ถึง FR-U12, FR-S1 ถึง FR-S4, NFR-4, NFR-5 |

ทุกไฟล์ในหัวข้อนี้อยู่ใต้ `site/` ใช้ Python standard library เท่านั้น และถูกบรรจุในทุก bundle

## 1. โมดูล

| ไฟล์ | หน้าที่ | สถานะ |
|---|---|---|
| `install.py` | ตรวจ bundle แตกไฟล์ ตรวจ manifest ปรับ flow ให้ตรงเครื่อง ติดตั้ง wheel สลับ `current` | ย้ายจาก POC (ทดสอบกับ CiRA CORE จริงแล้ว) |
| `rollback.py` | สลับกลับไปรุ่นที่ติดตั้งไว้ | ย้ายจาก POC |
| `cira_control.py` | ตรวจ ปิด เปิด CiRA CORE และ roscore, รอ heartbeat | ใหม่ |
| `store.py` | อ่านไฟล์ channel คัดลอก bundle เขียนรายงาน จาก path หรือ URL | ใหม่ |
| `update.py` | ลำดับขั้นของการอัปเดต, เซิร์ฟเวอร์ของ UI, command line | ใหม่ |
| `site_setup.py` | ตั้งค่าเครื่องครั้งแรก | ใหม่ |
| `ui/` | หน้าเว็บของ Updater | ใหม่ |

## 2. Installer (จาก POC)

พฤติกรรมที่ POC พิสูจน์แล้วและต้องรักษาไว้:

1. ตรวจ sha256 ของไฟล์ bundle กับไฟล์ `.sha256`
2. แตกไฟล์ลง `releases/.staging/` โดยปฏิเสธ path ที่ออกนอกโฟลเดอร์และ entry ที่ไม่ใช่ไฟล์หรือโฟลเดอร์
3. ตรวจทุกไฟล์กับ manifest ปฏิเสธไฟล์ที่หาย ถูกแก้ หรือเกินมา
4. คัดลอกค่าของจุดติดตั้งเป็น `site.json`
5. ตรวจว่า Python ของ CiRA มี package ตาม `requirements.lock` (ติดตั้งให้เมื่อสั่ง)
6. เขียน `python_path` ของทุกกล่อง Python+ และ `config_path` ของทุกกล่อง DeepDetect ใน flow ของ release ให้ตรงกับเครื่อง
   บันทึกไฟล์ที่แก้พร้อม sha256 ใหม่ใน `local_changes.json`
7. ติดตั้ง wheel ลง Python ของ CiRA
8. สลับ `current` (junction บน Windows)
9. บันทึก `state.json` และลบ release เก่าเกินจำนวนที่เก็บ

ขั้น 1 ถึง 7 ทำก่อนขั้น 8 ถ้าขั้นใดล้ม `current` และ `state.json` ไม่เปลี่ยน

สิ่งที่ต้องเพิ่มจาก POC:

| เพิ่ม | เหตุผล |
|---|---|
| ตรวจ build ของ CiRA CORE กับ `cira_core_builds` ใน manifest | DC-6 |
| ตรวจพื้นที่ดิสก์ก่อนแตกไฟล์ (อย่างน้อย 3 เท่าของขนาด bundle) | ป้องกันล้มกลางทาง |
| บันทึก `state.json` ฟิลด์ `in_progress` ก่อนเริ่มและล้างเมื่อจบ | ตรวจจับการติดตั้งที่ไม่จบ (NFR-4) |
| ขั้น 7 ติดตั้ง wheel ของรุ่นใหม่ก่อนสลับ ทำให้ช่วงสั้น ๆ package เป็นรุ่นใหม่แต่ `current` เป็นรุ่นเก่า | ต้องให้ rollback ติดตั้ง wheel ของรุ่นเดิมกลับเสมอ (POC ทำแล้ว) |

## 3. CiRA control

### 3.1 ส่วนต่อประสาน

```python
def cira_core_build(cira_dir: Path) -> str | None        # อ่านจาก release_notes.txt
def is_running() -> bool                                  # มี process cira_core_run
def roscore_running() -> bool
def start_roscore(cira_dir: Path, timeout: float) -> None
def start(cira_dir: Path, flow: Path, env: dict) -> None  # ciracore_launch.exe --file <flow>
def stop(timeout: float, allow_force: bool) -> StopResult # graceful | forced | needs_user
def wait_healthy(root: Path, version: str, timeout: float) -> HealthResult
```

### 3.2 การปิด CiRA CORE

POC พบว่าการปิดหน้าต่างมี dialog ถามยืนยัน ลำดับที่ออกแบบ:

1. ส่งคำขอปิดหน้าต่างหลัก (WM_CLOSE) แล้วรอ dialog
2. ถ้ามี dialog ยืนยัน ส่งการกดปุ่มยืนยัน
3. รอ process หายภายใน `timeout`
4. ถ้าไม่หายและ `allow_force` เป็นจริง สั่งปิด process แล้วตรวจว่า process ของกล่อง Python+ ไม่ค้าง
5. ถ้าทำไม่ได้ คืน `needs_user` Updater จะแสดงขั้นตอนให้ผู้ใช้ปิดเองแล้วรอ

**ยังไม่ได้พิสูจน์** ขั้น 1, 2 และ 4 ต้องทดสอบใน WP-2 และบันทึกผลใน `../reference/poc-findings.md`
ถ้าขั้น 4 ทำให้ข้อมูลของ flow เสียหาย ให้ตัดขั้นนี้และใช้ `needs_user`

### 3.3 Health check

- กล่อง Python+ เรียก `release_hub_runtime.heartbeat.write()` ตอนเริ่มและทุก 60 วินาที เขียน `<root>/heartbeat.json` แบบ atomic
- `wait_healthy` ผ่านเมื่อไฟล์ถูกเขียนหลังเวลาที่สั่งเปิด และ `release == package == <version>` และ `restart_required == false`
- เวลาหมดเริ่มต้น 120 วินาที (POC วัดได้ว่า flow โหลดใน 30 ถึง 45 วินาที)
- application ที่ไม่มีกล่อง Python+ ต้องเพิ่มกล่องหนึ่งกล่องที่มีแต่ shim เพื่อให้มี heartbeat (`rhub flow check` ตรวจ)

## 4. Updater core

### 4.1 สถานะ

```
            ┌──────────┐  ตรงรุ่น   ┌────────────┐
 เปิด ───>  │ checking │ ───────> │ up_to_date │
            └────┬─────┘          └────────────┘
     เข้า store    │ รุ่นไม่ตรง
     ไม่ได้        ▼
 ┌─────────┐  ┌───────────┐ ยืนยัน ┌────────────┐
 │ offline │  │ available │ ────> │ installing │
 └─────────┘  └───────────┘       └─────┬──────┘
                                  สำเร็จ │  ล้มเหลว
                               ┌────────┴─────────┐
                               ▼                  ▼
                          ┌─────────┐      ┌─────────────┐
                          │ success │      │ rolled_back │
                          └─────────┘      └─────────────┘
```

สถานะเพิ่ม: `needs_user_close` (รอผู้ใช้ปิด CiRA CORE), `interrupted` (พบ `in_progress` ค้างจากครั้งก่อนตอนเปิด)

"รุ่นไม่ตรง" หมายถึงรุ่นของ channel ต่างจากรุ่นที่ติดตั้ง ไม่ว่าจะใหม่หรือเก่ากว่า (กรณี channel ถูกย้อน)
หน้าจอใช้คำว่า "มีรุ่นใหม่" เมื่อเลขสูงกว่า และ "ต้องเปลี่ยนเป็นรุ่น X ตามที่อนุมัติ" เมื่อเลขต่ำกว่า

### 4.2 ขั้นของ installing

| # | ขั้น | แสดงบนหน้าจอเป็น | ทำอะไร | ถ้าล้มเหลว |
|---|---|---|---|---|
| 1 | download | ดาวน์โหลดรุ่นใหม่ | คัดลอก bundle และ `.sha256` มา `downloads/` | ยกเลิก เครื่องไม่เปลี่ยน |
| 2 | verify | ตรวจความสมบูรณ์ของไฟล์ | sha256 ตรงกับไฟล์ channel (และ signature ในระยะที่ 2) | ยกเลิก ลบไฟล์ |
| 3 | precheck | (รวมกับขั้น 2) | build ของ CiRA CORE, ค่าของจุดติดตั้ง, พื้นที่ดิสก์ | ยกเลิก |
| 4 | stop | หยุดระบบตรวจจับ | `cira_control.stop()` | ยกเลิก หรือไป `needs_user_close` |
| 5 | install | ติดตั้งรุ่นใหม่ | `install.install()` | `current` ไม่สลับ เปิดรุ่นเดิม |
| 6 | start | เปิดระบบตรวจจับ | `cira_control.start()` | ย้อนกลับ เปิดรุ่นเดิม |
| 7 | health | ตรวจว่าใช้รุ่นใหม่แล้ว | `cira_control.wait_healthy()` | ย้อนกลับ เปิดรุ่นเดิม |
| 8 | report | (ไม่แสดง) | เขียนรายงานและ log | เก็บใน `reports-pending/` ไม่ถือว่าล้มเหลว |

### 4.3 การกู้คืน

| จุดที่ถูกขัดจังหวะ | สถานะของเครื่อง | เมื่อเปิดเครื่อง | เมื่อเปิด Updater ครั้งถัดไป |
|---|---|---|---|
| ขั้น 1 ถึง 3 | รุ่นเดิม CiRA CORE ยังรัน | ปกติ | ลบ `downloads/` เขียนรายงาน `interrupted` |
| ขั้น 4 | รุ่นเดิม CiRA CORE อาจปิดอยู่ | Task Scheduler เปิดรุ่นเดิม | เหมือนกัน |
| ขั้น 5 ก่อนสลับ | รุ่นเดิม อาจมี wheel ของรุ่นใหม่ | เปิดรุ่นเดิม heartbeat รายงาน `restart_required` | ติดตั้ง wheel ของรุ่นเดิมกลับ เขียนรายงาน |
| ขั้น 5 หลังสลับ ถึงขั้น 7 | รุ่นใหม่ ยังไม่ได้ตรวจ | เปิดรุ่นใหม่ | รัน health check ถ้าผ่านถือว่าสำเร็จ ถ้าไม่ผ่านย้อนกลับ |

ทุกแถวตรวจได้จาก `state.json` ฟิลด์ `in_progress` ซึ่งบันทึกรุ่นต้นทาง รุ่นปลายทาง และขั้นล่าสุดที่เริ่ม

### 4.4 Command line

```
update.py --ui                     เปิดหน้าจอ (ที่ shortcut เรียก)
update.py --check [--json]         แสดงสถานะ ไม่เปลี่ยนอะไร
update.py --install [--yes]        ติดตั้งรุ่นของ channel
update.py --rollback [--yes]       กลับไปรุ่นก่อนหน้า
update.py --from-file <bundle>     ติดตั้งจากไฟล์
update.py --resume                 จัดการการติดตั้งที่ไม่จบ
```

โหมด command line ใช้ทดสอบอัตโนมัติและให้ Platform maintainer ใช้ โหมด UI เรียกฟังก์ชันชุดเดียวกัน

### 4.5 เซิร์ฟเวอร์ของ UI

- `http.server` ของ standard library ฟังที่ `127.0.0.1` พอร์ตที่ระบบเลือก
- สร้าง token สุ่มตอนเริ่ม ฝังในหน้าเว็บ ทุก request ต้องส่งใน header `X-Updater-Token`
- เปิด Edge ด้วย `msedge.exe --app=http://127.0.0.1:<port>/?t=<token> --window-size=960,720`
  ถ้าหา Edge ไม่เจอ เปิดด้วย browser เริ่มต้น
- งานติดตั้งรันใน thread แยก หน้าเว็บถามสถานะทุก 1 วินาที
- process จบเมื่อ: ผู้ใช้กดปิดหน้าต่าง (หน้าเว็บเรียก `/api/quit`) หรือไม่มี request เกิน 30 วินาทีและไม่มีงานติดตั้งกำลังทำ
- ถ้าหน้าต่างถูกปิดระหว่างติดตั้ง งานทำต่อจนจบหรือย้อนกลับเสร็จ แล้ว process จึงจบ

API อยู่ที่ `api-spec.md`

### 4.6 Log และรายงาน

- `logs/updater.log`: หนึ่งบรรทัดต่อเหตุการณ์ เป็น JSON มีเวลา ขั้น ผล และข้อความ หมุนไฟล์ที่ 5 MB เก็บ 5 ไฟล์
- รายงาน: หนึ่งไฟล์ต่อการกระทำ เขียนลง `reports/<site>/<เวลา>-<action>.json` ด้วยการสร้างไฟล์ใหม่เท่านั้น ไม่แก้ไฟล์เดิม
- ข้อความที่แสดงผู้ใช้กับข้อความใน log แยกกัน: หน้าจอใช้ข้อความภาษาไทยจากตารางใน `ui/messages.json` ตามรหัสข้อผิดพลาด log เก็บรายละเอียดเทคนิค

### 4.7 รหัสข้อผิดพลาด

| รหัส | ขั้น | ข้อความบนหน้าจอ (สรุป) |
|---|---|---|
| `E-STORE` | checking, download | ติดต่อที่เก็บรุ่นไม่ได้ |
| `E-HASH` | verify | ไฟล์อัปเดตไม่สมบูรณ์ |
| `E-SIGN` | verify | ไฟล์อัปเดตไม่ได้มาจากระบบที่อนุมัติ |
| `E-BUILD` | precheck | CiRA CORE ของเครื่องนี้ไม่ตรงกับที่รุ่นใหม่ต้องการ |
| `E-SITE` | precheck | รุ่นใหม่ไม่มีค่าของเครื่องนี้ |
| `E-DISK` | precheck | พื้นที่ดิสก์ไม่พอ |
| `E-STOP` | stop | หยุดระบบตรวจจับไม่ได้ |
| `E-INSTALL` | install | ติดตั้งไม่สำเร็จ |
| `E-START` | start | เปิดระบบตรวจจับด้วยรุ่นใหม่ไม่ได้ |
| `E-HEALTH` | health | ระบบตรวจจับไม่รายงานรุ่นใหม่ภายในเวลาที่กำหนด |
| `E-ROLLBACK` | rollback | กลับไปรุ่นเดิมไม่สำเร็จ (ร้ายแรง: ให้ติดต่อทีมพัฒนาทันที) |

ทุกข้อความบนหน้าจอต่อท้ายด้วยสภาพของเครื่อง ("เครื่องยังใช้รุ่น X ตามเดิม") และสิ่งที่ต้องทำต่อ

## 5. Site runtime

### 5.1 การเปิดอัตโนมัติ

งานใน Task Scheduler ชื่อ `ReleaseHub-Start` ทำงานเมื่อผู้ใช้ที่กำหนด sign in รันในสิทธิ์ของผู้ใช้นั้น (ไม่ใช่ SYSTEM เพราะต้องมี desktop):

```
<python> <root>\current\site\cira_control.py autostart
```

`autostart`: เปิด roscore ถ้ายังไม่เปิด รอจนพร้อม แล้วเปิด CiRA CORE ด้วย flow หลักของ `current` โดยตั้ง env ให้ runtime รู้ `<root>`

### 5.2 การตั้งค่าเครื่อง (`site_setup.py`)

```
site_setup.py --site <name> --store <path> --python <python> --cira-dir <dir> [--root C:\release-hub] [--from-file <bundle>]
```

1. ตรวจ: Windows, Python 3.10, CiRA CORE อยู่ที่ `--cira-dir`, เข้า store ได้
2. สร้าง `<root>` และ `site-config.json`
3. ติดตั้งรุ่นที่ channel ประกาศ (หรือจากไฟล์)
4. สร้างงานใน Task Scheduler และ shortcut บน desktop ของผู้ใช้ปัจจุบัน
5. พิมพ์สรุปและสิ่งที่ต้องตรวจด้วยมือ (auto sign-in, การตั้งค่าพลังงาน)

รันซ้ำได้โดยไม่สร้างของซ้ำ สคริปต์ไม่ตั้ง auto sign-in และไม่เก็บรหัสผ่าน ให้ผู้ดูแลตั้งตามนโยบายของ IT

### 5.3 การตรวจจับไฟล์ที่ถูกแก้ (ระยะที่ 2)

`update.py --check` เทียบ sha256 ของไฟล์ใน `current` กับ `manifest.json` โดยยกเว้นไฟล์ใน `local_changes.json`
ซึ่งเทียบกับ sha256 ที่บันทึกตอนติดตั้ง ผลถูกใส่ในรายงาน `check` ฟิลด์ `drift`

## 6. กลยุทธ์การทดสอบของส่วนนี้

| ระดับ | ทดสอบอะไร | ที่ไหน |
|---|---|---|
| Unit | install, rollback, state, store, ลำดับขั้นของ update โดยจำลอง `cira_control` | CI ทั้ง Windows และ Linux |
| Integration | `cira_control` กับ CiRA CORE จริง | เครื่อง build |
| System | อัปเดตทั้งเส้นด้วย bundle จริง รวมกรณีล้มเหลวทุกแถวในตารางขั้น | เครื่อง build และเครื่องนำร่อง |
| Resilience | ฆ่า process และตัดไฟที่แต่ละขั้น | เครื่องนำร่อง |
| Usability | ผู้ใช้จริงอัปเดตโดยไม่มีคำแนะนำ | เครื่องนำร่อง |

กรณีทดสอบอยู่ที่ `../05-testing/test-cases.md`

## ประวัติการแก้ไข

| รุ่น | วันที่ | ผู้แก้ | การเปลี่ยนแปลง |
|---|---|---|---|
| 0.1 | 2026-11-24 | Claude ตามข้อมูลและการตัดสินใจของเจ้าของโครงการ | รุ่นแรก |
