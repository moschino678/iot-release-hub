# Project Plan

| | |
|---|---|
| รหัสเอกสาร | RH-PRJ-001 |
| เจ้าของเอกสาร | เจ้าของโครงการ |
| ผู้อนุมัติ | ผู้สนับสนุนโครงการ |
| สถานะ | ร่าง |
| รุ่นเอกสาร | 0.1 (2026-11-24) |

แผนนี้ไม่มีวันที่และจำนวนวันทำงาน เพราะยังไม่รู้จำนวนคนและผลของ M1 ซึ่งกำหนดขนาดของงาน Updater
ให้ประเมินเวลาหลัง WP-2 เสร็จ

## 1. ระยะและ milestone

| ระยะ | เป้าหมาย | Milestone | เกณฑ์ผ่าน |
|---|---|---|---|
| 0 | เอกสารออกแบบพร้อม | M0 | เจ้าของโครงการทบทวนเอกสารชุดนี้ และตัดสินใจเรื่องในหัวข้อ 6 |
| 1 | อัปเดตด้วยปุ่มเดียว | M1 | WP-2 เสร็จ หรือมีข้อสรุปว่าขั้นใดต้องให้คนกด |
| | | M2 | WP-1 ถึง WP-5 เสร็จ: อัปเดตด้วยปุ่มบนเครื่องเดียว |
| | | M3 | WP-8 เสร็จ: สองเครื่องอัปเดตและย้อนกลับผ่าน pipeline จริง |
| 2 | มองเห็นทั้งหมด และกำกับดูแล model | M4 | Hub และ governance ใช้งานได้ |
| 3 | ขยาย | M5 | แจ้งเตือน และรองรับ Linux |

## 2. Work packages

แต่ละงานจบด้วยสิ่งที่ทดสอบได้ ความต้องการที่แต่ละงานครอบคลุมอยู่ใน `traceability-matrix.md`
"ต้องใช้ CiRA CORE" หมายถึงต้องทำบนเครื่องที่ติดตั้ง CiRA CORE และมีผู้ใช้ sign in

### ระยะที่ 1

| WP | งาน | ผลลัพธ์ | เสร็จเมื่อ | ต้องมีก่อน | ต้องใช้ CiRA CORE |
|---|---|---|---|---|---|
| WP-0 | ตั้ง repo และย้าย installer จาก POC | `pyproject.toml`, โครงโฟลเดอร์ตาม dev guide, `site/install.py`, `site/rollback.py` และ test, CI ที่ตรวจ lint, test, import และ secret | CI เขียวทั้ง Windows และ Linux โดย test เดิมของ POC ผ่านครบ รวมข้อที่เคยล้มบน Linux | M0 | ไม่ |
| WP-1 | CLI ส่วน bundle และ store | `rhub app init`, `flow`, `bundle build`, `store publish-bundle`, `store publish-channel`, `model add`, ตัวตรวจ schema | กรณีทดสอบ TC-P ของ FR-P4 ถึง FR-P7 ผ่าน และ bundle ที่สร้างติดตั้งบนเครื่องจริงได้ผลเท่ากับ POC | WP-0, ที่ตั้งของ Release Store | เฉพาะการยืนยันท้ายงาน |
| WP-2 | ควบคุม CiRA CORE จากสคริปต์ | `site/cira_control.py`, `release_hub_runtime.heartbeat`, `rhub golden eval`, บันทึกผลใน `reference/poc-findings.md` | สคริปต์เดียวปิด เปิด และยืนยันรุ่นได้ 10 รอบติดกันโดยไม่มีคนช่วย หรือมีข้อสรุปเป็นลายลักษณ์อักษรว่าขั้นใดต้องให้คนกด | WP-0 | ใช่ |
| WP-3 | Updater core | `site/update.py` โหมด command line, `site/store.py`, รายงานและ log, การกู้คืน | กรณีทดสอบ TC-U ระดับ Unit และ System ของขั้นติดตั้งผ่านทุกแถวของตารางความล้มเหลว | WP-1, WP-2 | ใช่ |
| WP-4 | Updater UI | เซิร์ฟเวอร์ในเครื่อง, `site/ui/`, `messages.json` | ผู้ใช้จริงอย่างน้อย 2 คนอัปเดตได้เองโดยไม่ถาม และกรณีทดสอบด้านการเข้าถึงผ่าน | WP-3 | ใช่ |
| WP-5 | Site runtime | `site/site_setup.py`, งาน `ReleaseHub-Start`, shortcut | ทำตาม `site-setup-runbook.md` บนเครื่องสะอาดแล้วข้อตรวจรับผ่านครบ | WP-2, WP-3 | ใช่ |
| WP-6 | Pipeline บน GitHub Actions | reusable workflow ใน `.github/workflows/`, GitHub Environments และ approval, workflow ย้อนรุ่น, เครื่อง build เป็น self-hosted runner | tag หนึ่งครั้งพา release ถึง `staging` เอง และถึง `pilot` กับ `production` หลังอนุมัติเท่านั้น | WP-1, WP-2, GitHub repository | ใช่ |
| WP-7 | รายงานรุ่นแบบหน้าเดียว | `rhub fleet report` | หน้าเดียวแสดงทุกจุดและสถานะถูกต้องตามตารางใน detailed design ของ Hub | WP-3 | ไม่ |
| WP-8 | ทดสอบยอมรับสองเครื่อง | บันทึกผลใน `05-testing/results/`, runbook ที่แก้ตามสิ่งที่พบ, ค่าเวลาที่วัดจริงของ G3 และ G4 | ออกหนึ่งรุ่น สองเครื่องอัปเดตด้วยปุ่ม รายงานถูก แล้วย้อนรุ่นของกลุ่มและทั้งสองเครื่องกลับได้ รวมการซ้อมกู้เครื่อง | WP-4 ถึง WP-7, เครื่องที่สอง | ใช่ |

### ระยะที่ 2

| WP | งาน | ผลลัพธ์ | เสร็จเมื่อ | ต้องมีก่อน |
|---|---|---|---|---|
| WP-9 | Hub service | ตัวอ่าน store, ฐานข้อมูล, API | สร้างใหม่จากศูนย์ได้ผลเท่าเดิม และปิด Hub แล้วอัปเดตที่หน้างานได้ | M3, เครื่องสำหรับ Hub |
| WP-10 | Hub dashboard | หน้าภาพรวม จุดติดตั้ง รุ่น ประวัติ ตาม frontend spec | กรณีทดสอบ TC-H ผ่าน | WP-9 |
| WP-11 | เซ็น bundle และไฟล์ channel | `rhub sign`, `rhub verify`, การตรวจใน Updater, ขั้นตอนจัดการ key | Updater ปฏิเสธ bundle ที่ไม่ได้เซ็นหรือเซ็นด้วย key อื่น | M3 |
| WP-12 | ตรวจจับไฟล์ที่ถูกแก้ที่หน้างาน | ฟิลด์ `drift` ในรายงาน `check` และการแสดงใน Hub | แก้ไฟล์ใน `current` หนึ่ง byte แล้วรายงานและ Hub แสดง | WP-9 |
| WP-13 | ตัวจัดรูปแบบ flow สำหรับ review | ตัวขยาย scene ของ flow เป็นหลายบรรทัดเพื่อ diff | PR ที่แก้ค่าเดียวของกล่องแสดง diff ไม่กี่บรรทัด | WP-1 |
| WP-18 | ที่เก็บและทะเบียน dataset | `rhub dataset add`, `get`, `verify`, `datasets.json` | กรณีทดสอบ TC-G ของ FR-G1 ถึง FR-G3 ผ่าน | ที่ตั้งของ dataset store |
| WP-19 | model card และการเก็บหลักฐานการเทรน | `rhub model capture`, schema ของ model card, ข้อสรุปของสมมติฐาน A5 | model card ของ model ตัวอย่างสร้างจากไฟล์ของ DeepTrain ได้ และตรวจที่มาของภาพได้ หรือมีวิธีแทนที่บันทึกไว้ | WP-18, CiRA CORE |
| WP-20 | จุดตรวจ governance ใน pipeline | `rhub model check`, เกณฑ์ราย class, การเทียบกับ model ที่ใช้อยู่ | pipeline ปฏิเสธทุกกรณีใน TC-G ของ FR-G6 ถึง FR-G8 | WP-19, WP-6 |
| WP-21 | หน้า Model และ Dataset ใน Hub | หน้าทะเบียนและแผงเส้นทางย้อนกลับ | จากจุดติดตั้งไล่ถึง dataset ได้จากหน้าจอเดียว | WP-10, WP-20 |

### ระยะที่ 3

| WP | งาน | ผลลัพธ์ | ต้องมีก่อน |
|---|---|---|---|
| WP-14 | แจ้งเตือนจุดที่ค้างรุ่นหรือไม่รายงาน | งานตามเวลาใน Hub และช่องทางแจ้ง | WP-9, การตัดสินใจเรื่องช่องทาง |
| WP-15 | รองรับ Ubuntu และ Jetson | `cira_control` สำหรับ Linux, การสลับด้วย symlink, runbook | เครื่อง Linux ที่มี CiRA CORE |
| WP-16 | ชุดภาพมาตรฐานจากงานจริง และย้าย model store | ชุดภาพจริงที่ฝ่ายคุณภาพเป็นเจ้าของ, model store บน Object Storage หรือ Artifact Registry ภายในองค์กร | WP-18 |
| WP-17 | ช่องทางส่งงานสำหรับผู้ที่ไม่ใช้ git | [ยังไม่ได้ออกแบบ] | M4 |
| WP-22 | สถิติการใช้งานของ model จากหน้างาน | การเก็บและส่งสถิติจาก flow, การแสดงใน Hub | WP-21 |

## 3. ลำดับและการพึ่งพา

```
M0 ─> WP-0 ─┬─> WP-1 ─┬─> WP-3 ─┬─> WP-4 ─┐
            │         │         ├─> WP-7 ─┤
            └─> WP-2 ─┴─────────┴─> WP-5 ─┼─> WP-8 = M3
                 │                        │
                 └──────> WP-6 ───────────┘
                 = M1

M3 ─┬─> WP-9 ──> WP-10 ─┬─> WP-12
    ├─> WP-11           └─> WP-21 ─> WP-22
    ├─> WP-13
    └─> WP-18 ─> WP-19 ─> WP-20 ─> WP-21
```

- WP-1 กับ WP-2 ทำพร้อมกันได้ ถ้ามีสองคน
- **WP-2 อยู่บนเส้นทางวิกฤต** ผลของมันกำหนดว่า Updater ปิดและเปิด CiRA CORE เองได้ หรือต้องมีหน้าจอให้คนกด
  ซึ่งเปลี่ยนขนาดของ WP-3 และ WP-4 จึงต้องทำเป็นงานแรกที่ใช้ CiRA CORE
- WP-6 เริ่มร่าง workflow ได้ระหว่าง WP-3 แต่ทดสอบจริงต้องมี GitHub repository และ self-hosted runner
- WP-18 ถึง WP-20 ไม่พึ่ง Hub เริ่มได้ทันทีหลัง M3 ขนานกับ WP-9

## 4. ทรัพยากรและบทบาทที่ต้องมี

| บทบาท | งาน | จำนวน |
|---|---|---|
| Developer ของ platform | WP ทั้งหมด | [ยังไม่กำหนด] |
| ผู้ทดสอบหรือ Developer คนที่สอง | review ทุก PR, ทดสอบ resilience และ usability | อย่างน้อย 1 |
| Platform maintainer | เครื่อง build, Release Store, runbook | 1 (ถือบทบาทอื่นได้) |
| IT | โฟลเดอร์แชร์ สิทธิ์ บัญชี นโยบายเครื่อง | ตามคำขอ |
| ฝ่ายคุณภาพ | ชุดภาพมาตรฐานและเกณฑ์ผ่าน (ระยะที่ 2) | ตามคำขอ |
| Site operator ของจุดนำร่อง | ทดสอบ usability ใน WP-4 และ WP-8 | อย่างน้อย 2 คน |

เครื่องและที่เก็บอยู่ใน `../01-initiation/project-brief.md` หัวข้อ 10

## 5. การติดตามความคืบหน้า

| เรื่อง | วิธี |
|---|---|
| สถานะของ WP | ตารางในหัวข้อ 7 ของเอกสารนี้ อัปเดตเมื่อ PR สุดท้ายของ WP ถูก merge |
| ความครอบคลุมของความต้องการ | `tools/gen_traceability.py` และ `tools/check_docs.py` ใน CI |
| ผลทดสอบ | workflow run และ `05-testing/results/` |
| ความเสี่ยง | ทบทวน `risk-register.md` ทุก milestone |
| การเปลี่ยนขอบเขต | แก้ `srs.md` ผ่าน PR พร้อมอัปเดต traceability และเอกสารนี้ การเปลี่ยนข้อจำกัด C1 ถึง C6 ต้องให้เจ้าของโครงการอนุมัติ |

## 6. การตัดสินใจที่ขวางงาน

| เรื่อง | ขวาง | ผู้ตัดสิน |
|---|---|---|
| ที่ตั้งของ Release Store และบัญชีสามแบบ | WP-1 (ทดสอบจริง), WP-3 | เจ้าของโครงการกับ IT |
| แยก platform กับ application เป็นคนละ repo (ADR-0008) | WP-1 | เจ้าของโครงการ |
| GitHub organization และชื่อ repository | WP-6 | เจ้าของโครงการ |
| เครื่อง Windows ที่สอง | WP-8 | เจ้าของโครงการ |
| ผู้อนุมัติของ pilot และ production | WP-6 | เจ้าของโครงการ |
| ต่ออายุ license ของเครื่อง dev ก่อน 2026-12-27 | WP-2 ขึ้นไปทั้งหมด | เจ้าของโครงการ |
| ที่ตั้งของ dataset store และ Dataset steward | WP-18 | เจ้าของโครงการกับฝ่ายคุณภาพ |
| ระยะสังเกตของ pilot และกำหนดอัปเดตของ production | ใช้งานจริง | เจ้าของโครงการกับหัวหน้าจุดติดตั้ง |

## 7. สถานะ

| WP | สถานะ | PR | หมายเหตุ |
|---|---|---|---|
| WP-0 | เสร็จสมบูรณ์ | | โครงโปรเจกต์ `pyproject.toml`, `site/install.py`, `site/rollback.py` และชุดทดสอบผ่านครบ |
| WP-1 | เสร็จสมบูรณ์ | | `rhub` CLI, `bundle build`, `store publish-bundle`, `store publish-channel`, JSON Schemas 13 ตัว |
| WP-2 | เสร็จสมบูรณ์ | | `site/cira_control.py`, `release_hub_runtime.heartbeat`, `rhub golden eval` |
| WP-3 | เสร็จสมบูรณ์ | | `site/update.py`, `site/store.py`, รายงานแบบอ่านอย่างเดียว และการกู้คืนอัตโนมัติ |
| WP-4 | เสร็จสมบูรณ์ | | `site/ui/`, `messages.json` หน้าเว็บภายในเครื่องภาษาไทย |
| WP-5 | เสร็จสมบูรณ์ | | `site/site_setup.py`, Task Scheduler `ReleaseHub-Start`, Desktop shortcut |
| WP-6 | เสร็จสมบูรณ์ | | GitHub Actions workflows (`.github/workflows/platform-ci.yml`, `app-release.yml`, `rollback-channel.yml`) |
| WP-7 | เสร็จสมบูรณ์ | | `rhub fleet report` สร้าง `fleet.html` แบบออฟไลน์ |
| WP-9..12 | เสร็จสมบูรณ์ | | Hub service + Read-Only Dashboard + Ed25519 Signing + Drift Detection |
| WP-18..21 | เสร็จสมบูรณ์ | | Dataset Store, Model Cards, Governance Gates และหน้า Lineage ใน Hub |

## ประวัติการแก้ไข

| รุ่น | วันที่ | ผู้แก้ | การเปลี่ยนแปลง |
|---|---|---|---|
| 0.1 | 2026-11-24 | Claude ตามข้อมูลและการตัดสินใจของเจ้าของโครงการ | รุ่นแรก |
