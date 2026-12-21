# Detailed Design: Hub

| | |
|---|---|
| รหัสเอกสาร | RH-DES-004 |
| เจ้าของเอกสาร | Developer ของ platform |
| ผู้อนุมัติ | เจ้าของโครงการ |
| สถานะ | ร่าง |
| รุ่นเอกสาร | 0.1 (2026-11-24) |
| ครอบคลุม | FR-H1 ถึง FR-H6, FR-G9, FR-G10, NFR-9, NFR-15 |

## 1. สองระยะ

| | ระยะที่ 1: รายงานหน้าเดียว | ระยะที่ 2: Hub service |
|---|---|---|
| รูปแบบ | `rhub fleet report` สร้าง `fleet.html` | service ที่มี API และ dashboard |
| เซิร์ฟเวอร์ | ไม่มี | เครื่องภายในหนึ่งเครื่อง |
| ความสด | ตามรอบที่รันคำสั่ง | อ่านรายงานทุก 1 นาที |
| หน้าจอ | ภาพรวม | ภาพรวม, จุดติดตั้ง, รุ่น, Model และ Dataset, ประวัติ |
| ครอบคลุม | FR-H1, FR-H2 | FR-H1 ถึง FR-H4, FR-H6, FR-G9 |

ทั้งสองระยะใช้ตรรกะคำนวณสถานะชุดเดียวกัน (`release_hub.fleet`)

## 2. แหล่งข้อมูล

Hub ไม่มีข้อมูลต้นทางของตัวเอง ทุกอย่างมาจาก:

| ข้อมูล | แหล่ง |
|---|---|
| รายการจุดติดตั้งและ channel ของแต่ละจุด | `apps/<app>/sites.json` |
| รุ่นที่ประกาศ | `apps/<app>/channels/<channel>.json` |
| รายการ release และ manifest | `apps/<app>/bundles/` (อ่าน `manifest.json` ที่ pipeline วางคู่กับ bundle เป็น `<app>-<ver>.manifest.json`) |
| เหตุการณ์ของจุดติดตั้ง | `reports/<site>/*.json` |
| model card และทะเบียน dataset | อยู่ใน manifest ของ release (ระยะที่ 2) |

เพราะเหตุนี้ ลบฐานข้อมูลแล้วสร้างใหม่ได้ (NFR-15) และ Hub ล่มไม่กระทบหน้างาน (NFR-9)

## 3. การคำนวณสถานะของจุดติดตั้ง

ให้ `last` เป็นรายงานล่าสุดของจุดนั้น และ `target` เป็นรุ่นที่ channel ของจุดนั้นประกาศ ตรวจตามลำดับ ใช้ข้อแรกที่ตรง:

| ลำดับ | สถานะ | เงื่อนไข |
|---|---|---|
| 1 | `silent` | ไม่มีรายงานเลย หรือ `last` เก่ากว่า `silent_after_days` (เริ่มต้น 7 วัน) |
| 2 | `failed` | `last.result` เป็น `failed` หรือ `rolled_back` และยังไม่มีการติดตั้งสำเร็จหลังจากนั้น |
| 3 | `restart_required` | `last.restart_required` เป็นจริง |
| 4 | `update_available` | รุ่นที่ติดตั้งล่าสุดต่างจาก `target` |
| 5 | `current` | รุ่นที่ติดตั้งล่าสุดเท่ากับ `target` |

"รุ่นที่ติดตั้งล่าสุด" คือ `to_version` ของรายงาน `install` หรือ `rollback` ที่สำเร็จล่าสุด หรือ `current_version` ของรายงาน `check` ที่ใหม่กว่า

เพื่อให้สถานะ `silent` มีความหมาย Updater เขียนรายงาน `check` ทุกครั้งที่เปิด และ flow เขียน heartbeat ในเครื่องเท่านั้น
จุดที่ไม่มีใครเปิด Updater เลยจะกลายเป็น `silent` ซึ่งถูกต้องตามเจตนา: ไม่มีใครดูแลจุดนั้น
ระยะที่ 3 (FR-G10) เพิ่มการส่งสถิติจาก flow ซึ่งใช้เป็นสัญญาณชีพได้ด้วย

ลำดับในตาราง: `failed`, `silent`, `restart_required`, `update_available`, `current`

## 4. ระยะที่ 1: `rhub fleet report`

```
rhub fleet report --store <path> --app <app> --out fleet.html [--silent-after-days 7]
```

- สร้าง HTML ไฟล์เดียว: CSS ฝังในไฟล์จาก `design/tokens.css` ไม่มี JavaScript ที่จำเป็น ไม่โหลดอะไรจากเครือข่าย
- เนื้อหา: เวลาที่สร้าง, ช่องสรุป 4 ช่อง, รุ่นของแต่ละ channel, ตารางจุดติดตั้ง
- รันด้วยมือ หรือตั้งเป็นงานตามเวลาบนเครื่อง build แล้ววางผลในโฟลเดอร์แชร์ที่ผู้เกี่ยวข้องเปิดได้
- ตัวเลือก `--json` ให้ผลเป็น JSON สำหรับการทดสอบ

## 5. ระยะที่ 2: Hub service

### 5.1 ส่วนประกอบ

```
Release Store ──(อ่านทุก 1 นาที)──> Ingest ──> SQLite ──> API (FastAPI) ──> UI (static)
```

| ส่วน | หน้าที่ |
|---|---|
| Ingest | ไล่อ่านไฟล์ใหม่ใน `reports/`, `channels/`, `bundles/`, `sites.json` ตรวจกับ schema แล้วเขียนฐานข้อมูล ไฟล์ที่ไม่ผ่าน schema ถูกบันทึกในตาราง `ingest_errors` ไม่ทำให้ ingest หยุด |
| ฐานข้อมูล | SQLite ไฟล์เดียว เป็น cache ที่สร้างใหม่ได้ |
| API | อ่านอย่างเดียว ตาม `api-spec.md` |
| UI | ไฟล์ static ที่เรียก API ใช้ design system ใน `design/` |

Ingest จำตำแหน่งด้วยชื่อไฟล์และเวลาแก้ไข รายงานเป็นไฟล์ที่เขียนครั้งเดียว จึงอ่านซ้ำได้ปลอดภัย (idempotent ด้วย key = path ของไฟล์)

### 5.2 ฐานข้อมูล

```sql
CREATE TABLE apps      (name TEXT PRIMARY KEY);
CREATE TABLE sites     (app TEXT, site TEXT, channel TEXT, owner TEXT, PRIMARY KEY (app, site));
CREATE TABLE channels  (app TEXT, channel TEXT, version TEXT, previous TEXT, published_at TEXT,
                        published_by TEXT, pipeline_run TEXT, notes TEXT, PRIMARY KEY (app, channel));
CREATE TABLE channel_history (app TEXT, channel TEXT, version TEXT, published_at TEXT, published_by TEXT);
CREATE TABLE releases  (app TEXT, version TEXT, built_at TEXT, git_commit TEXT, cira_core_builds TEXT,
                        golden_result TEXT, manifest_sha256 TEXT, PRIMARY KEY (app, version));
CREATE TABLE release_models (app TEXT, version TEXT, model TEXT, model_version TEXT);
CREATE TABLE models    (app TEXT, name TEXT, version TEXT, status TEXT, risk_level TEXT, card TEXT,
                        PRIMARY KEY (app, name, version));
CREATE TABLE datasets  (app TEXT, name TEXT, version TEXT, purpose TEXT, manifest_sha256 TEXT, summary TEXT,
                        PRIMARY KEY (app, name, version));
CREATE TABLE events    (path TEXT PRIMARY KEY, app TEXT, site TEXT, action TEXT, result TEXT,
                        from_version TEXT, to_version TEXT, started_at TEXT, finished_at TEXT,
                        windows_user TEXT, failed_step TEXT, error_code TEXT, raw TEXT);
CREATE TABLE ingest_errors (path TEXT PRIMARY KEY, seen_at TEXT, error TEXT);
CREATE INDEX events_site ON events (app, site, finished_at);
```

ประวัติของ channel มาจากไฟล์ `channels/history/<channel>/<เวลา>.json` ที่ `publish-channel` เขียนคู่กับไฟล์ปัจจุบันทุกครั้ง

### 5.3 หน้าจอ

| หน้า | เส้นทาง | เนื้อหา | FR |
|---|---|---|---|
| ภาพรวม | `/` | ช่องสรุป, ตารางจุดติดตั้ง, รุ่นของแต่ละกลุ่ม | FR-H1, FR-H2 |
| จุดติดตั้ง | `/sites/<site>` | รุ่นปัจจุบัน, build ของ CiRA CORE, ผู้รับผิดชอบ, ประวัติเหตุการณ์ | FR-H3 |
| รุ่น | `/releases` และ `/releases/<version>` | รายการ release, จำนวนจุดที่ใช้, ผลชุดภาพมาตรฐาน, ลิงก์ pipeline run, model ที่ใช้ | FR-H4 |
| Model และ Dataset | `/models` และ `/models/<name>/<version>` | ทะเบียน model, แผงเส้นทางย้อนกลับ | FR-G9 |
| ประวัติ | `/events` | เหตุการณ์ทั้งหมด กรองตามจุดและผล | FR-H3 |

ข้อกำหนดหน้าจออยู่ที่ `ui/frontend-spec.md`

### 5.4 การเข้าถึง

- Hub ไม่มีระบบผู้ใช้ของตัวเอง อยู่หลัง reverse proxy ขององค์กรที่ยืนยันตัวตนด้วยบัญชีองค์กร
- ทุกคนที่ผ่าน proxy เห็นข้อมูลเท่ากัน Hub ไม่มีการกระทำที่เปลี่ยนสถานะ (FR-H6) จึงไม่ต้องมีระดับสิทธิ์
- ฟิลด์ `windows_user` ในรายงานเป็นข้อมูลส่วนบุคคลระดับชื่อบัญชี แสดงเฉพาะในหน้าประวัติ

### 5.5 การแจ้งเตือน (ระยะที่ 3)

งานตามเวลาใน Hub ตรวจจุดที่ `update_available` เกิน `stale_after_days` หรือ `silent` แล้วส่งแจ้งถึง `owner` ของจุดนั้น
ผ่านช่องทางที่องค์กรกำหนด หนึ่งครั้งต่อรอบต่อจุด ช่องทางยังไม่ได้ตัดสินใจ (อีเมล หรือ webhook ของแชต)

### 5.6 การ deploy

- รันเป็น process เดียว (`uvicorn`) บนเครื่องภายใน เปิดเองตอนเครื่องเริ่ม
- ค่าตั้ง: ที่อยู่ของ Release Store, path ของฐานข้อมูล, `silent_after_days`, `stale_after_days`
- สำรองข้อมูล: ไม่จำเป็น เพราะสร้างใหม่ได้ ให้สำรอง Release Store แทน

## 6. สิ่งที่ Hub จงใจไม่ทำ

| ไม่ทำ | เหตุผล |
|---|---|
| ปุ่มอนุมัติหรือประกาศรุ่น | การอนุมัติอยู่ใน pipeline ที่เดียว (ADR-0004) |
| สั่งอัปเดตเครื่องหน้างาน | ไม่มีช่องทางเชื่อมเข้าเครื่องหน้างาน (ADR-0001) |
| รับ request จากเครื่องหน้างาน | เครื่องหน้างานเขียนไฟล์รายงานเท่านั้น (ADR-0007) |
| แก้ทะเบียน model หรือ dataset | ทะเบียนอยู่ใน git |

## ประวัติการแก้ไข

| รุ่น | วันที่ | ผู้แก้ | การเปลี่ยนแปลง |
|---|---|---|---|
| 0.1 | 2026-11-24 | Claude ตามข้อมูลและการตัดสินใจของเจ้าของโครงการ | รุ่นแรก |
