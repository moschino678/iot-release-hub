# การย้ายจาก POC

| | |
|---|---|
| รหัสเอกสาร | RH-DEV-002 |
| เจ้าของเอกสาร | Developer ของ platform |
| ผู้อนุมัติ | เจ้าของโครงการ |
| สถานะ | ร่าง |
| รุ่นเอกสาร | 0.1 (2026-11-24) |
| ต้นทาง | repo `AmnadTaowsoam/CiRA_CORE_POC` ที่ tag `v0.1.6` ขึ้นไป |

## 1. สิ่งที่ย้ายมา

| จาก POC | ไปที่ | ต้องเปลี่ยน |
|---|---|---|
| `deploy/install.py` | `site/install.py` | เพิ่มการตรวจ build ของ CiRA CORE, พื้นที่ดิสก์, `in_progress` ใน `state.json`, ชื่อ `app` แทนค่าคงที่ `cira-poc`, root เริ่มต้น `C:\release-hub`, แก้ `set_python_path` ให้แปลง `\` เป็น `/` เอง |
| `deploy/rollback.py` | `site/rollback.py` | ตาม `install.py` |
| `src/cira_poc/release.py` | `src/release_hub/bundle.py` | อ่าน `app.json`, ใส่ชุดไฟล์ `site/` และ wheel ของ runtime, manifest ตาม schema ใหม่, build ซ้ำได้ไฟล์เดิม |
| `src/cira_poc/flowcheck.py` | `src/release_hub/flowcheck.py` | เพิ่มกติกา `auto_start` และการมีกล่อง Python+ อย่างน้อยหนึ่งกล่อง |
| `src/cira_poc/heartbeat.py` | `src/release_hub_runtime/heartbeat.py` | เพิ่มการเขียนไฟล์ `heartbeat.json` เป็นระยะ, ฟิลด์ `app`, `schema`, `started_at` |
| `src/cira_poc/golden.py`, `tools/model_eval.py` | `src/release_hub/golden.py` | exit code 3 เมื่อติดต่อ flow ไม่ได้, ผลราย class, เขียน `golden-result.json` |
| `tools/model_add.py` | `rhub model add` | ตาม schema `models` |
| `tools/flow_inspect.py`, `tools/build_bundle.py` | `rhub flow`, `rhub bundle build` | รวมเป็น CLI เดียว |
| `tests/` ที่เกี่ยวข้อง | `tests/unit/` | ปรับชื่อ import และรูปแบบไฟล์ ให้ผ่านทั้ง Windows และ Linux |
| `tests/fixtures/real_flow_*.npj` | `tests/fixtures/` | คงเดิม เป็นตัวอย่าง flow จริงของ build `1.9.4@260516` |
| `docs/poc-checklist.md` | สรุปใน `docs/reference/poc-findings.md` | ต้นฉบับคงอยู่ใน repo ของ POC |

## 2. สิ่งที่ไม่ย้าย

| ของ | เหตุผล |
|---|---|
| `flows/`, `models/`, `config/sites/`, `src/cira_poc/handlers.py` | เป็นของ application ไม่ใช่ platform คงอยู่ใน repo ของ POC ซึ่งจะกลายเป็น application repo ตัวแรก |
| `.github/workflows/ci.yml` เดิมของ POC | แทนด้วย workflow มาตรฐานใน `.github/workflows/` (`platform-ci.yml`, `app-release.yml`, `rollback-channel.yml`) |
| pipeline เดิมของ POC ที่วาง agent บนเครื่องปลายทาง | ออกแบบโดยมี agent บนเครื่องหน้างาน ซึ่งไม่ใช้แล้ว (ADR-0001) |
| `tools/docker/` | อยู่นอกขอบเขตของระยะที่ 1 และ 2 (ADR-0009) |

## 3. การเปลี่ยนชื่อ

| ใน POC | ในระบบจริง |
|---|---|
| package `cira_poc` (เครื่องมือ) | `release_hub` |
| package `cira_poc` (heartbeat ในกล่อง Python+) | `release_hub_runtime` |
| bundle `cira-poc-<ver>.tar.gz` | `<app>-<ver>.tar.gz` |
| env `CIRA_POC_ROOT` | `RELEASE_HUB_ROOT` |
| ไฟล์ `<sys.prefix>/cira_poc_root.txt` | `<sys.prefix>/release_hub_root.txt` |
| `VERSION` ของ application | `app.json` ฟิลด์ `version` |
| shim `from cira_poc.handlers import process` | `from <package ของ application>.handlers import process` และ handler เรียก `release_hub_runtime.heartbeat` |

## 4. ลำดับการย้าย

1. WP-0: ตั้ง repo นี้ ย้าย `install.py`, `rollback.py` และ test ของมันมาก่อนโดยเปลี่ยนเฉพาะชื่อ ให้ CI เขียวทั้ง Windows และ Linux
2. WP-1: `bundle.py`, `store.py` และ schema
3. ปรับ repo ของ POC เป็น application: เพิ่ม `app.json`, เปลี่ยน shim, ใช้ `rhub`
4. ยืนยันว่า bundle ที่สร้างด้วย `rhub` ติดตั้งบนเครื่องจริงได้ผลเท่ากับ POC ก่อนทำงานอื่นต่อ

## 5. การย้ายเครื่องที่ติดตั้งด้วย POC

เครื่อง dev มี `<root>` ของ POC อยู่ ระบบจริงใช้โครงเดียวกัน (`releases/`, `current`, `state.json`) แต่เพิ่มไฟล์:

- สร้าง `site-config.json` ด้วย `site_setup.py`
- `state.json` ของ POC ไม่มี `in_progress` installer ใหม่ต้องถือว่าไม่มีฟิลด์นี้เท่ากับ `null`
- pointer ของ root ใน Python ของ CiRA เปลี่ยนชื่อไฟล์ `site_setup.py` เขียนไฟล์ใหม่และลบไฟล์เก่า

## ประวัติการแก้ไข

| รุ่น | วันที่ | ผู้แก้ | การเปลี่ยนแปลง |
|---|---|---|---|
| 0.1 | 2026-11-24 | Claude ตามข้อมูลและการตัดสินใจของเจ้าของโครงการ | รุ่นแรก |
