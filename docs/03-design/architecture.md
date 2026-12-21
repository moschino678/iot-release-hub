# Software Architecture

| | |
|---|---|
| รหัสเอกสาร | RH-DES-001 |
| เจ้าของเอกสาร | Developer ของ platform |
| ผู้อนุมัติ | เจ้าของโครงการ |
| สถานะ | ร่าง |
| รุ่นเอกสาร | 0.1 (2026-11-24) |
| เอกสารก่อนหน้า | `../02-requirements/srs.md` |
| เอกสารถัดไป | `detailed-design-*.md`, `data-design.md`, `api-spec.md`, `security.md` |

## 1. หลักการ

| # | หลักการ | มาจาก |
|---|---|---|
| P1 | git เป็นแหล่งความจริงเดียวของ flow โค้ด และทะเบียน model กับ dataset | BR-1 |
| P2 | pipeline ประกาศรุ่น เครื่องหน้างานดึงเอง pipeline ไม่เชื่อมเข้าเครื่องหน้างาน | BR-9, DC-7 |
| P3 | คนกด สคริปต์ทำ คนหน้างานตัดสินใจแค่ว่าเมื่อไร | BR-4, BR-6 |
| P4 | หนึ่ง release คือหนึ่ง bundle ไม่อัปเดตทีละชิ้น | BR-1 |
| P5 | ทุกสิ่งที่ข้ามขอบเขตผูกกันด้วย sha256 | BR-10 |
| P6 | การอนุมัติอยู่ใน pipeline ที่เดียว | DC-8 |
| P7 | ส่วนกลางล่มแล้วหน้างานยังทำงานและอัปเดตได้ | NFR-9 |
| P8 | ทุกเครื่องรายงานรุ่นของตัวเอง | BR-2 |

## 2. บริบทของระบบ

```
                 ┌──────────────────────────────────────────────────────┐
  Developer ───> │                                                      │ <─── Release approver
  Model trainer >│                  IoT Release Hub                     │ <─── Supervisor / Site owner
  Dataset steward│                                                      │ <─── Site operator
                 └───┬──────────────┬──────────────────┬────────────────┘
                     │              │                  │
                     ▼              ▼                  ▼
               Git / GitHub    โฟลเดอร์แชร์        CiRA CORE
               (repo, pipeline)  ภายใน (SMB)      (บนเครื่อง build และเครื่องหน้างาน)
```

ระบบภายนอกที่พึ่งพา: Git / GitHub, โฟลเดอร์แชร์ขององค์กร, CiRA CORE และ ROS ที่มากับ CiRA CORE, Windows Task Scheduler

## 3. Platform กับ Application

ระบบแยกเป็นสองชนิดของ repo (ADR-0008):

| | Platform (repo นี้) | Application (หนึ่ง repo ต่องาน) |
|---|---|---|
| เนื้อหา | เครื่องมือ `rhub`, Updater, สคริปต์ติดตั้ง, runtime ของ heartbeat, Hub, schema, reusable workflow ของ pipeline | flow, โค้ด handler, ทะเบียน model และ dataset, model card, ค่าของแต่ละจุดติดตั้ง, ชุดภาพมาตรฐาน |
| ออกรุ่นเป็น | wheel `release_hub` และชุดไฟล์ `site/` | bundle `<app>-<version>.tar.gz` |
| ใครแก้ | Platform maintainer | Developer ของงานนั้น |
| ตัวอย่าง | `iot_release_hub` | `box-inspect` (หรือ `CiRA_CORE_POC` หลังปรับตาม `../04-development/migration-from-poc.md`) |

application ระบุรุ่นของ platform ที่ใช้ใน `app.json` และ bundle ทุกไฟล์มีสำเนาของชุดไฟล์ `site/` จาก platform รุ่นนั้น
เครื่องหน้างานจึงได้ Updater ที่ตรงกับ bundle เสมอ โดยไม่ต้องติดตั้ง platform แยก

## 4. ส่วนประกอบ

```
                              Git / GitHub
 ┌──────────────┐   PR    ┌──────────────────────────────────────┐
 │ เครื่อง dev    │ ──────> │ Git Repo ──> GitHub Actions          │
 │ CiRA CORE    │         │   CI: lint, test, flow, governance   │
 │ rhub CLI     │         │   Build: golden set, bundle          │
 └──────┬───────┘         │   Promote: approval → channel        │
        │                 └───────────────┬──────────────────────┘
        │ model, dataset                  │ เขียน (บัญชีของ pipeline เท่านั้น)
        ▼                                 ▼
 ┌──────────────┐         ┌──────────────────────────────────────┐
 │ Model store  │         │ Release Store                        │
 │ Dataset store│         │  apps/<app>/bundles, channels, sites │
 └──────────────┘         │  reports/<site>/                     │
                          └──────┬──────────────────────▲────────┘
                     อ่านอย่างเดียว │                      │ เขียนเฉพาะ reports/
                                 ▼                      │
 ┌──────────────────────────────────────────────────────┴────────┐
 │ เครื่องหน้างาน (Windows, ผู้ใช้ sign in ค้างไว้)                  │
 │  Updater (เปิดเมื่อกด) ──> installer ──> <root>/releases, current │
 │  Site runtime: Task Scheduler → roscore → CiRA CORE + flow     │
 │  flow → กล่อง Python+ → runtime → heartbeat.json               │
 └────────────────────────────────────────────────────────────────┘
                                 │ อ่าน reports/, channels/, sites
                                 ▼
                          ┌──────────────────────────────────────┐
                          │ Hub (อ่านอย่างเดียว)                   │
                          │  ระยะ 1: fleet.html                  │
                          │  ระยะ 2: ingest → SQLite → API → UI  │
                          └──────────────────────────────────────┘
```

| ส่วน | หน้าที่ | เทคโนโลยี | อยู่ใน | ระยะ |
|---|---|---|---|---|
| `rhub` CLI | ตรวจ flow สร้าง bundle ประกาศรุ่น จัดการ model และ dataset สร้างรายงานรุ่น | Python 3.10, standard library เป็นหลัก | `src/release_hub/` | 1 |
| Pipeline workflow | ขั้น CI, Build, Promote, Rollback ที่ application นำไปใช้ | GitHub Actions YAML | `.github/workflows/` | 1 |
| Installer | ตรวจ bundle สลับรุ่น ย้อนกลับ | Python standard library เท่านั้น | `site/install.py`, `site/rollback.py` | 1 (ย้ายจาก POC) |
| CiRA control | ปิด เปิด และตรวจสุขภาพของ CiRA CORE | Python standard library เท่านั้น | `site/cira_control.py` | 1 |
| Updater core | ลำดับขั้นของการอัปเดต รายงาน log | Python standard library เท่านั้น | `site/update.py` | 1 |
| Updater UI | หน้าจอ | HTML, CSS, JavaScript ไม่มี framework เสิร์ฟจาก `update.py` | `site/ui/` | 1 |
| Site setup | สร้างโฟลเดอร์ Task Scheduler shortcut | Python standard library เท่านั้น | `site/site_setup.py` | 1 |
| Runtime | เขียน heartbeat จากกล่อง Python+ | Python ไม่มี dependency | `src/release_hub_runtime/` | 1 |
| Fleet report | สร้าง `fleet.html` จาก Release Store | ส่วนหนึ่งของ `rhub` | `src/release_hub/fleet.py` | 1 |
| Hub service | รวมรายงาน ให้ API | Starlette / ASGI, SQLite | `hub/` | 2 |
| Hub UI | dashboard | HTML, CSS, JavaScript ไม่มี framework | `hub/ui/` | 2 |
| Schemas | JSON Schema ของทุกไฟล์ที่ข้ามขอบเขต | JSON Schema 2020-12 | `schemas/` | 1 |

## 5. มุมมองการ deploy

| โหนด | รันอะไร | สิทธิ์ต่อ Release Store | เครือข่าย |
|---|---|---|---|
| เครื่อง dev | CiRA CORE, `rhub`, git | ไม่มี (ผ่าน pipeline) | ออก GitHub (HTTPS) |
| เครื่อง build | self-hosted runner ของ GitHub Actions, CiRA CORE, `rhub` | เขียน `apps/` ผ่านบัญชีของ pipeline | ออก GitHub (HTTPS), เข้าโฟลเดอร์แชร์ |
| File server | Release Store, model store, dataset store | — | ภายในเท่านั้น |
| เครื่องหน้างาน | CiRA CORE, Updater เมื่อเปิด | อ่าน `apps/`, เขียนเพิ่มใน `reports/<site>/` | เข้าโฟลเดอร์แชร์เท่านั้น ไม่ต้องออกอินเทอร์เน็ต |
| เครื่อง Hub (ระยะ 2) | Hub service | อ่านทั้งหมด | ภายใน อยู่หลัง reverse proxy ขององค์กร |

เครื่องเดียวที่มี self-hosted runner คือเครื่อง build ซึ่งอยู่กับทีมพัฒนา

## 6. การไหลของข้อมูลหลัก

### 6.1 ออกและประกาศรุ่น

```
Developer        Pipeline                 Release Store            Approver
   │ tag v0.2.0     │                          │                       │
   ├───────────────>│ ตรวจ tag                  │                       │
   │                │ golden set ผ่าน CiRA CORE │                       │
   │                │ rhub bundle build        │                       │
   │                │ rhub store publish-bundle├─> bundles/app-0.2.0   │
   │                │ rhub store publish-channel staging ─> channels/staging.json
   │                │ รออนุมัติ pilot ───────────────────────────────────>│
   │                │<──────────────────────────────────────── อนุมัติ ──┤
   │                │ rhub store publish-channel pilot ──> channels/pilot.json
```

### 6.2 อัปเดตที่หน้างาน

```
Operator      Updater                 Release Store        CiRA CORE
   │ เปิด        │ อ่าน channel ──────────>│                    │
   │<─ แสดงรุ่น ──┤                         │                    │
   │ กดอัปเดต ──>│ คัดลอก bundle <─────────┤                    │
   │            │ ตรวจ sha256, precheck    │                    │
   │            │ ปิด ──────────────────────────────────────────>│
   │            │ install (ตรวจ manifest, แก้ path, สลับ current)  │
   │            │ เปิดพร้อม flow ใหม่ ─────────────────────────────>│
   │            │ อ่าน heartbeat.json <── กล่อง Python+ เขียน ─────┤
   │<─ สำเร็จ ───┤ เขียนรายงาน ───────────>│ reports/<site>/     │
```

### 6.3 มองเห็นรุ่น

Hub อ่านสามอย่างจาก Release Store: รายการจุดติดตั้ง (`sites.json`), รุ่นที่ประกาศ (`channels/`), และรายงาน (`reports/`)
แล้วคำนวณสถานะของแต่ละจุดตามตารางใน `detailed-design-hub.md`

## 7. โครงบนเครื่องหน้างาน

```
C:\release-hub\                    <root>
  releases\<version>\              bundle ที่ตรวจแล้ว
    manifest.json, site.json
    flows\, models\, wheels\, config\, site\
  current\                         junction ไปรุ่นที่ใช้อยู่
  state.json                       current, previous, ประวัติ, การติดตั้งที่กำลังทำ
  site-config.json                 ค่าของเครื่องนี้
  heartbeat.json                   เขียนโดยกล่อง Python+
  downloads\                       ลบหลังติดตั้ง
  logs\updater.log
  reports-pending\
Desktop\อัปเดต CiRA.lnk             → <python> <root>\current\site\update.py --ui
```

Updater รันจาก `current\site\` จึงอัปเดตตัวเองไปพร้อมกับ release การติดตั้งรุ่นใหม่ใช้โค้ด Updater ของรุ่นที่ติดตั้งอยู่
รูปแบบไฟล์ channel จึงต้องเข้ากันได้ย้อนหลัง (NFR-14)

## 8. คุณสมบัติเชิงคุณภาพและวิธีที่สถาปัตยกรรมรองรับ

| คุณสมบัติ | วิธีรองรับ |
|---|---|
| ความปลอดภัย (NFR-1, NFR-2, BR-9) | ไม่มีการเชื่อมต่อขาเข้า เครื่องหน้างานอ่านอย่างเดียว Updater ฟังที่ loopback เท่านั้น |
| ความน่าเชื่อถือของการติดตั้ง (NFR-4) | ทุกขั้นที่ล้มเหลวได้ทำก่อนสลับ `current` การสลับเป็นการแทน junction ครั้งเดียว และ `state.json` บันทึกการติดตั้งที่กำลังทำ |
| ความพร้อมใช้ (NFR-9) | หน้างานพึ่ง Release Store เท่านั้น ไม่พึ่ง Hub และติดตั้งจากสื่อบันทึกได้เมื่อ store เข้าไม่ถึง |
| การตรวจสอบ (BR-10, NFR-11) | การอนุมัติอยู่ในประวัติของ pipeline การติดตั้งอยู่ในรายงานที่เครื่องหน้างานแก้ย้อนหลังไม่ได้ |
| การกู้คืน (NFR-15) | Hub ไม่มีข้อมูลต้นทาง สร้างใหม่ได้จาก Release Store |
| การขยาย (NFR-16) | เพิ่มจุดติดตั้งคือเพิ่มไฟล์ค่าหนึ่งไฟล์ เพิ่ม application คือเพิ่มโฟลเดอร์ใน `apps/` |
| การเปลี่ยนที่เก็บ | ทุกส่วนเข้าถึง store ผ่านโมดูลเดียวที่รับ path หรือ URL |

## 9. ข้อจำกัดทางเทคนิคจาก CiRA CORE

จาก `../reference/poc-findings.md`:

| ข้อเท็จจริง | ผลต่อสถาปัตยกรรม |
|---|---|
| flow เก็บ path ของ model และของ Python แบบ absolute | installer เขียน path ใหม่ตอนติดตั้ง และ `<root>/current` ต้องเป็น path คงที่ |
| หลังสลับรุ่นต้องปิดและเปิด CiRA CORE ใหม่ | Updater มีขั้น stop และ start |
| ชื่อ ROS service ของกล่อง Python+ สุ่มใหม่ทุกครั้ง | health check ใช้ไฟล์ heartbeat ไม่ใช้ ROS |
| บน Windows กล่อง DeepDetect รันแบบไม่มีจอไม่ได้ | เครื่องหน้างานและเครื่อง build ต้องมี session ที่มี desktop |
| CiRA CORE แสดง dialog ที่ต้องกดเมื่อหาโฟลเดอร์ model ไม่เจอ | installer ตรวจโฟลเดอร์ model ก่อนสลับ และ health check มีเวลาหมด |
| ไฟล์ model ใช้นอก CiRA CORE ไม่ได้ | ชุดภาพมาตรฐานรันผ่าน flow ทดสอบบนเครื่อง build |
| เลข 1.9.4 เดียวกันมีหลาย build | manifest ระบุ build เต็ม Updater ตรวจก่อนติดตั้ง |

## 10. การตัดสินใจ

รายละเอียดและทางเลือกที่ไม่เลือกอยู่ใน `adr/`

| ADR | การตัดสินใจ | สถานะ |
|---|---|---|
| 0001 | เครื่องหน้างานดึงเอง ไม่มี agent | ยืนยันแล้ว |
| 0002 | คนกดอัปเดต ไม่ auto deploy | ยืนยันแล้ว |
| 0003 | Release Store เป็นโฟลเดอร์แชร์ | เสนอ |
| 0004 | การอนุมัติอยู่ใน pipeline Hub อ่านอย่างเดียว | ยืนยันแล้ว |
| 0005 | Updater เป็นหน้าเว็บในเครื่อง | เสนอ |
| 0006 | health check ด้วยไฟล์ heartbeat | เสนอ |
| 0007 | Hub รับข้อมูลด้วยการอ่านไฟล์รายงาน | เสนอ |
| 0008 | แยก platform กับ application | เสนอ รอยืนยัน |
| 0009 | ทดสอบ model ผ่าน CiRA CORE บนเครื่อง build ที่เป็น Windows | เสนอ |
| 0010 | กำกับดูแล model และ dataset ด้วยทะเบียนใน git และ sha256 | ยืนยันแล้ว |

## 11. สิ่งที่ยังไม่ได้พิสูจน์

| เรื่อง | พิสูจน์ใน |
|---|---|
| ปิดและเปิด CiRA CORE จากสคริปต์ | WP-2 |
| เปิด Edge แบบ app window บนเครื่องหน้างาน | WP-4 |
| การทำงานพร้อมกันหลายจุด | WP-8 |
| DeepTrain คัดลอกภาพโดยไม่แก้ไฟล์ | WP-19 |
| pipeline บน GitHub Actions จริง | WP-6 |

## ประวัติการแก้ไข

| รุ่น | วันที่ | ผู้แก้ | การเปลี่ยนแปลง |
|---|---|---|---|
| 0.1 | 2026-11-24 | Claude ตามข้อมูลและการตัดสินใจของเจ้าของโครงการ | รุ่นแรก |
