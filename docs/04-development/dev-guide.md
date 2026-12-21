# Development Guide

| | |
|---|---|
| รหัสเอกสาร | RH-DEV-001 |
| เจ้าของเอกสาร | Developer ของ platform |
| ผู้อนุมัติ | เจ้าของโครงการ |
| สถานะ | ร่าง |
| รุ่นเอกสาร | 0.1 (2026-11-24) |

## 1. โครงของ repo

```
README.md  pyproject.toml  VERSION
.github/
  workflows/                  workflow ของ GitHub Actions (platform-ci, app-release, rollback-channel)
src/
  release_hub/                เครื่องมือ rhub (รันบนเครื่อง dev และเครื่อง build)
    cli.py                    จุดเข้า: rhub <คำสั่ง>
    app.py                    อ่านและตรวจ app.json
    bundle.py                 สร้าง bundle
    flowcheck.py              ตรวจ flow
    store.py                  อ่านและเขียน Release Store
    golden.py                 รันชุดภาพมาตรฐาน
    models.py  datasets.py    ทะเบียน model และ dataset
    fleet.py                  คำนวณสถานะและสร้าง fleet.html
    signing.py                เซ็นและตรวจลายเซ็น Ed25519
    schema.py                 ตรวจไฟล์กับ JSON Schema
  release_hub_runtime/        runtime ที่ติดตั้งใน Python ของ CiRA (ไม่มี dependency)
    heartbeat.py
site/                         ชุดไฟล์ที่บรรจุในทุก bundle (standard library เท่านั้น)
  install.py  rollback.py  update.py  cira_control.py  store.py  site_setup.py
  ui/  index.html  app.js  app.css  messages.json
hub/                          ระยะที่ 2
  service/  ui/
schemas/                      JSON Schema และตัวอย่าง
design/                       token และหน้าจออ้างอิง
tests/
  unit/
docs/
```

กติกาของขอบเขต:

| โฟลเดอร์ | import อะไรได้ |
|---|---|
| `site/` | Python standard library เท่านั้น ห้าม import `release_hub` |
| `src/release_hub_runtime/` | standard library เท่านั้น |
| `src/release_hub/` | standard library และ dependency ที่ระบุใน `pyproject.toml` (ให้น้อยที่สุด: `jsonschema`) |
| `hub/` | Starlette / ASGI, uvicorn และ `release_hub` |

CI ตรวจกติกานี้ด้วยการอ่าน import ของทุกไฟล์ (NFR-5)

`site/` กับ `src/release_hub/` มีโค้ดที่คล้ายกัน เช่น การคำนวณ sha256 และการอ่าน store ให้ซ้ำได้ ไม่แชร์โมดูล
เพราะ `site/` ต้องรันได้ก่อนติดตั้ง package ใด ๆ

## 2. สภาพแวดล้อมพัฒนา

```bash
python -m venv .venv && source .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
ruff check .
pytest tests/unit
```

| งาน | ต้องใช้ |
|---|---|
| unit test | Python 3.10 ขึ้นไป บน Windows หรือ Linux |
| integration และ system test | เครื่อง Windows ที่มี CiRA CORE build ที่ระบุ และผู้ใช้ sign in อยู่ |
| ทดสอบ UI ของ Updater | Microsoft Edge |

## 3. มาตรฐานโค้ด

| เรื่อง | กติกา |
|---|---|
| ภาษา | Python 3.10 ขึ้นไป มี type hint ทุกฟังก์ชันสาธารณะ |
| รูปแบบ | `ruff` ตาม `pyproject.toml` บรรทัดไม่เกิน 100 |
| ชื่อ | ตัวแปร ฟังก์ชัน และ comment เป็นภาษาอังกฤษ |
| เอกสาร | ภาษาไทย ศัพท์เทคนิคคงภาษาอังกฤษ |
| ข้อความถึงผู้ใช้หน้างาน | ภาษาไทย อยู่ใน `site/ui/messages.json` ไม่ฝังในโค้ด |
| ข้อผิดพลาด | ฟังก์ชันใน `site/` โยน exception ที่มีรหัสจากตารางใน `detailed-design-updater.md` ไม่กลืน exception เงียบ ๆ |
| การเขียนไฟล์ | atomic ทุกครั้ง |
| การเรียกโปรแกรมอื่น | รายการ argument ไม่ผ่าน shell |
| path | `pathlib` เสมอ ทดสอบทั้งรูปแบบ Windows และ POSIX |
| เวลา | UTC ภายใน แปลงเป็นเวลาท้องถิ่นเฉพาะตอนแสดง |
| JavaScript ของ UI | ไม่มี framework ไม่มี build step ไม่โหลดจากเครือข่าย |
| CSS | ใช้ token จาก `design/tokens.css` ห้ามใส่ค่าสีตรง ๆ |

บทเรียนจาก POC ที่ต้องระวัง:

- path ของ Windows ต้องแปลงด้วยการแทน `\` เป็น `/` เอง อย่าพึ่ง `Path(...).as_posix()` ซึ่งทำงานต่างกันตามระบบที่รัน
  (POC มี test ที่ผ่านบน Windows แต่ล้มบน Linux ด้วยเหตุนี้)
- ไฟล์ `.sha256` และ manifest ต้องเขียนด้วย LF
- บน Git Bash ชื่อที่ขึ้นต้นด้วย `/` ถูกแปลงเป็น path ของ Windows

## 4. Branching และ commit

| เรื่อง | กติกา |
|---|---|
| branch หลัก | `main` ออกรุ่นได้เสมอ ป้องกันการ push ตรงด้วย branch protection rule |
| branch งาน | `feature/<wp>-<คำอธิบาย>` หรือ `fix/<คำอธิบาย>` อายุสั้น |
| commit | ประโยคคำสั่งภาษาอังกฤษ บรรทัดแรกไม่เกิน 72 ตัวอักษร อ้าง WP ในเนื้อหา |
| PR | หนึ่ง PR ต่อหนึ่งเรื่อง อธิบายว่าเปลี่ยนอะไร ทดสอบอย่างไร และอะไรยังไม่ได้ทดสอบ |
| review | อย่างน้อย 1 คนที่ไม่ใช่ผู้เปิด |
| merge | squash |
| tag | `v<MAJOR>.<MINOR>.<PATCH>` จาก `main` เท่านั้น |

## 5. Versioning ของ platform

| เปลี่ยน | ขึ้นเลข |
|---|---|
| แก้ bug ไม่เปลี่ยนรูปแบบไฟล์หรือพฤติกรรมที่ผู้ใช้เห็น | PATCH |
| เพิ่มคำสั่ง เพิ่มฟิลด์ที่ไม่บังคับ เพิ่มหน้าจอ | MINOR |
| เปลี่ยนรูปแบบไฟล์แบบที่ตัวอ่านเก่าอ่านไม่ได้ (เพิ่ม `schema`) หรือเปลี่ยนโครงบนเครื่องหน้างาน | MAJOR พร้อมแผนย้ายใน release notes |

## 6. Definition of Done

งานหนึ่งชิ้นเสร็จเมื่อ:

- [ ] โค้ดผ่าน `ruff` และ unit test บน Windows และ Linux
- [ ] เกณฑ์ยอมรับของ user story ที่เกี่ยวข้องมีกรณีทดสอบและผ่าน
- [ ] เส้นทางล้มเหลวที่ระบุใน detailed design มี test
- [ ] ส่วนที่แตะ CiRA CORE ทดสอบบนเครื่องจริง และบันทึกสิ่งที่พบใน `docs/reference/poc-findings.md`
- [ ] ไฟล์ที่ข้ามขอบเขตผ่าน schema และถ้าเปลี่ยนรูปแบบ ได้แก้ schema ตัวอย่าง และ `data-design.md`
- [ ] เอกสารที่เกี่ยวข้องและ traceability matrix อัปเดต
- [ ] PR บอกชัดว่าอะไรยังไม่ได้ทดสอบ
- [ ] ไม่มีความลับ ไม่มีไฟล์ model ไม่มีภาพ dataset ใน commit

## 7. กติกาเมื่อทำงานกับ CiRA CORE

- ห้ามเดารูปแบบไฟล์หรือพฤติกรรม ให้ตรวจจากไฟล์และโปรแกรมจริง แล้วบันทึก
- ผู้ใช้เป็นคนติดตั้ง CiRA CORE และ sign in license เอง
- อย่าพยายามถอดการป้องกันของไฟล์ model
- ระบุ build เต็มทุกครั้งที่บันทึกผลทดสอบ
- เมื่อผู้ผลิตออก build ใหม่ ให้รันชุดทดสอบความเข้ากันได้ใน `../05-testing/test-plan.md` หัวข้อ 8 ก่อนเพิ่ม build นั้นใน `cira_core_builds`

## ประวัติการแก้ไข

| รุ่น | วันที่ | ผู้แก้ | การเปลี่ยนแปลง |
|---|---|---|---|
| 0.1 | 2026-11-24 | Claude ตามข้อมูลและการตัดสินใจของเจ้าของโครงการ | รุ่นแรก |
