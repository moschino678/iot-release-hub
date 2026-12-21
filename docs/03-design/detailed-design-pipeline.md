# Detailed Design: CLI และ Pipeline

| | |
|---|---|
| รหัสเอกสาร | RH-DES-002 |
| เจ้าของเอกสาร | Developer ของ platform |
| ผู้อนุมัติ | เจ้าของโครงการ |
| สถานะ | ร่าง |
| รุ่นเอกสาร | 0.1 (2026-11-24) |
| ครอบคลุม | FR-P1 ถึง FR-P8, FR-G1 ถึง FR-G8 |

## 1. โครงของ application repo

`rhub app init <name>` สร้างโครงนี้:

```
app.json                         ชื่อ เวอร์ชัน รุ่นของ platform build ของ CiRA CORE ที่รองรับ
flows/*.npj                      flow ของ CiRA CORE
flows/python_plus_shim.py        โค้ดเดียวที่อนุญาตในกล่อง Python+
src/<package>/handlers.py        logic ที่กล่อง Python+ เรียก
tests/
models/models.json               รายการไฟล์ model พร้อม sha256
models/cards/<name>-<ver>.json   model card (ระยะที่ 2)
datasets/datasets.json           ทะเบียน dataset (ระยะที่ 2)
golden/<name>/                   ชุดภาพมาตรฐานขนาดเล็ก หรือ pointer ไปที่เก็บ dataset
config/sites/<site>.json         ค่าของแต่ละจุดติดตั้ง รวม channel
requirements.lock                package ของ Python ที่ CiRA CORE ใช้
.github/workflows/release.yml    เรียก reusable workflow จาก platform
```

`app.json`:

```json
{
  "schema": 1,
  "name": "box-inspect",
  "version": "0.2.0",
  "platform": "0.1.0",
  "cira_core_builds": ["1.9.4@260516"],
  "python": "3.10",
  "main_flow": "flows/main.npj",
  "golden": [{"flow": "flows/golden_detect.npj", "set": "golden/shapes", "min_accuracy": 1.0}]
}
```

## 2. คำสั่งของ `rhub`

ทุกคำสั่งคืน exit code 0 เมื่อสำเร็จ 1 เมื่อการตรวจไม่ผ่าน และ 2 เมื่อใช้คำสั่งผิด ข้อความผิดพลาดออกทาง stderr
ทุกคำสั่งที่เขียน Release Store เขียนแบบ atomic: เขียนไฟล์ชั่วคราวในโฟลเดอร์เดียวกันแล้ว rename

| คำสั่ง | หน้าที่ | ล้มเหลวเมื่อ | FR |
|---|---|---|---|
| `rhub app init <name>` | สร้างโครง application | มีไฟล์อยู่แล้ว | — |
| `rhub flow inspect <file>` | แสดงโครงของ flow: กล่อง path โค้ด Python+ | — | — |
| `rhub flow check <dir>` | ตรวจกติกาของ flow | กล่อง Python+ ไม่ใช่ shim, path ไม่อยู่ใต้ root ที่อนุญาต, `auto_start` ปิด, ไฟล์ไม่ใช่ JSON | FR-P1 |
| `rhub bundle build` | สร้าง bundle และ `.sha256` | working tree ไม่สะอาด, model ไม่อยู่ใน model store หรือ sha256 ไม่ตรง, ไม่มี wheel | FR-P4 |
| `rhub store publish-bundle <file>` | วาง bundle ลง `apps/<app>/bundles/` และอัปเดต `sites.json` | เวอร์ชันมีอยู่แล้ว, sha256 ไม่ตรงกับไฟล์คู่ | FR-P5 |
| `rhub store publish-channel <channel> <version>` | เขียนไฟล์ channel | bundle ของรุ่นนั้นไม่มี หรือ sha256 ไม่ตรง, ชื่อ channel ไม่รู้จัก | FR-P6, FR-P7 |
| `rhub golden eval` | รันชุดภาพมาตรฐานกับ flow ที่เปิดอยู่ | ต่ำกว่าเกณฑ์, ติดต่อ flow ไม่ได้ (exit code 3 เพื่อแยกจากผลไม่ผ่าน) | FR-P3, FR-G7 |
| `rhub model add <dir>` | ลงรายการไฟล์ model ใน `models.json` | ไฟล์ไม่อยู่ใน model store | FR-P4 |
| `rhub model capture <data_gen> <export>` | สร้าง model card ร่างจากไฟล์ของ DeepTrain | ภาพไม่ตรงกับ manifest ของ dataset ที่อ้าง | FR-G4, FR-G5 |
| `rhub model check` | ตรวจ model card ทุกใบ | ขาดฟิลด์, dataset ไม่มีในทะเบียน, ผู้เทรนเป็นผู้อนุมัติ, release อ้าง model ที่ไม่ `approved` | FR-G6, FR-G8 |
| `rhub dataset add <dir>` | ลงทะเบียน dataset เวอร์ชันใหม่ | label ผิดรูปแบบ, ซ้ำกับชุดภาพมาตรฐาน, มีภาพบุคคลแต่ไม่มีกำหนดเก็บ | FR-G1, FR-G2, FR-G3 |
| `rhub dataset get <name> <version> <dir>` | ดึง dataset มาเทรน และตรวจ sha256 | sha256 ไม่ตรง | FR-G1 |
| `rhub dataset verify [<name> <version>]` | ตรวจที่เก็บกับ manifest | ไฟล์หายหรือถูกแก้ | FR-G1 |
| `rhub fleet report --out <file>` | สร้าง `fleet.html` | เข้า store ไม่ได้ | FR-H1, FR-H2 |
| `rhub sign` / `rhub verify` | เซ็นและตรวจ signature (ระยะที่ 2) | — | FR-P8 |

ค่าที่ใช้ร่วม: `--store <path>` หรือ env `RHUB_STORE`, `--model-store` หรือ `RHUB_MODEL_STORE`, `--dataset-store` หรือ `RHUB_DATASET_STORE`

## 3. การสร้าง bundle

ลำดับของ `rhub bundle build`:

1. อ่าน `app.json` ตรวจกับ schema
2. ตรวจว่า working tree สะอาด (`git status --porcelain` ว่าง) มิฉะนั้นล้มเหลว เว้นแต่ใส่ `--allow-dirty` ซึ่งบันทึก `git_dirty: true` และ pipeline ห้ามใช้
3. คัดลอก flow, wheel ของ application, `requirements.lock`, config, ชุดไฟล์ `site/` ของ platform รุ่นที่ `app.json` ระบุ และ wheel ของ `release_hub_runtime`
4. สำหรับแต่ละรายการใน `models.json`: คัดลอกจาก model store และตรวจ sha256
5. เขียน `manifest.json` (ดู `data-design.md`)
6. สร้าง `.tar.gz` โดยเรียงไฟล์ตามชื่อและตั้งเวลาเป็นเวลาของ commit เพื่อให้ build ซ้ำจาก commit เดิมได้ไฟล์เดิม
7. เขียน `.sha256` ด้วย LF

โครงใน bundle:

```
<app>-<version>/
  manifest.json
  flows/  models/  wheels/  config/sites/  requirements.lock
  site/   install.py rollback.py update.py cira_control.py site_setup.py ui/
```

## 4. Pipeline

platform ให้ reusable workflow ใน `.github/workflows/app-release.yml` application เรียกใช้ด้วยพารามิเตอร์ (`uses:`) ไม่คัดลอก YAML

### 4.1 Stage / Job

| Stage | เกิดเมื่อ | Job | รันบน |
|---|---|---|---|
| CI | PR และ push ไป `main` | lint, unit test, `rhub flow check`, `rhub model check`, ตรวจ schema, secret scan | runner ทั่วไปหรือเครื่อง build |
| Build | tag `v*` | ตรวจ tag กับ `app.json`, เปิด CiRA CORE กับ flow ทดสอบ, `rhub golden eval`, สร้าง wheel, `rhub bundle build`, `rhub store publish-bundle` | เครื่อง build (`cira-build`) |
| Promote staging | ต่อจาก Build | `rhub store publish-channel staging <ver>` | เครื่อง build (`cira-build`) |
| Promote pilot | หลังอนุมัติของ GitHub Environment `pilot` | `rhub store publish-channel pilot <ver>` | เครื่อง build (`cira-build`) |
| Promote production | หลังอนุมัติของ GitHub Environment `production` | `rhub store publish-channel production <ver>` | เครื่อง build (`cira-build`) |

workflow แยกอีกตัว `rollback-channel` (`.github/workflows/rollback-channel.yml` ผ่าน `workflow_dispatch`) รับพารามิเตอร์ `app`, `channel` และ `version` ต้องผ่านการอนุมัติของ environment นั้น แล้วเรียก `publish-channel --rollback`

### 4.2 การอนุมัติ

- ใช้ Required reviewers ของ Environment ใน GitHub Actions: `pilot` และ `production`
- Environment ไม่มี agent บนเครื่องหน้างาน ใช้ควบคุมการอนุมัติและบันทึกประวัติเท่านั้น
- ชื่อผู้อนุมัติและ URL ของ workflow run ถูกเขียนลงไฟล์ channel (`published_by`, `pipeline_run`)
- ผู้อนุมัติของ `production` ต้องไม่ใช่ผู้ที่ push tag (เปิด `Prevent self-review` ใน GitHub Environment)

### 4.3 ขั้นทดสอบ model บนเครื่อง build

```
1. cira_control.start(flow=<golden flow>, wait=<timeout>)   เปิด roscore ถ้ายังไม่เปิด
2. rhub golden eval --flow-endpoint <...> --set <...> --min-accuracy <...>
3. cira_control.stop()
```

- exit code 3 ของ `golden eval` (ติดต่อ flow ไม่ได้) ให้ pipeline รายงานเป็นปัญหาของเครื่อง build
- ผลราย class ถูกเขียนเป็นไฟล์ `golden-result.json` ซึ่ง `bundle build` นำไปใส่ใน manifest
- เครื่อง build ต้องมีผู้ใช้ sign in ค้างไว้ เหมือนเครื่องหน้างาน (C7) self-hosted runner ต้องรันใน session นั้น ไม่ใช่เป็น Windows Service

### 4.4 ความลับและสิทธิ์

| สิ่งของ | เก็บที่ | ใช้โดย |
|---|---|---|
| บัญชีที่เขียน Release Store ได้ | บัญชีของ self-hosted runner บนเครื่อง build หรือ secret ของ GitHub Actions | job Build และ Promote |
| private key สำหรับเซ็น (ระยะที่ 2) | GitHub Actions encrypted secret (`RHUB_SIGNING_KEY`) | job Build และ Promote |

ไม่มีความลับใน repo หรือใน bundle (NFR-3)

## 5. การเซ็น (ระยะที่ 2)

- อัลกอริทึม Ed25519 สิ่งที่เซ็นคือ sha256 ของไฟล์ bundle และเนื้อหาของไฟล์ channel (ไม่รวมฟิลด์ `signature`)
- signature อยู่ในไฟล์คู่ `<bundle>.sig` และในฟิลด์ `signature` ของไฟล์ channel
- public key ฝังใน `site/trusted_keys.json` ของ platform การเปลี่ยน key ทำด้วยการออก platform รุ่นใหม่ที่เชื่อทั้ง key เก่าและใหม่ช่วงหนึ่ง
- เครื่องหน้างานไม่มี dependency ภายนอก จึงต้องเลือกวิธีตรวจ Ed25519 ที่ใช้ได้ด้วย standard library หรือฝังโค้ดตรวจที่ผ่านการ review
  ต้องตัดสินใจใน WP-11

## 6. การจัดการข้อผิดพลาด

| สถานการณ์ | พฤติกรรม |
|---|---|
| เขียน Release Store ไม่สำเร็จกลางทาง | ไฟล์ชั่วคราวถูกลบ ไฟล์ปลายทางไม่เปลี่ยน |
| สอง pipeline เขียน channel เดียวกันพร้อมกัน | `publish-channel` ใช้ไฟล์ lock ในโฟลเดอร์ `channels/` ตัวที่มาทีหลังรอหรือล้มเหลวหลังเวลาที่กำหนด |
| ประกาศรุ่นที่เก่ากว่ารุ่นปัจจุบันของ channel | อนุญาตเฉพาะเมื่อใส่ `--rollback` ซึ่งมีเฉพาะใน workflow `rollback-channel` |
| bundle ใน store เสียหาย | `publish-channel` ตรวจ sha256 ทุกครั้งและปฏิเสธ |

## ประวัติการแก้ไข

| รุ่น | วันที่ | ผู้แก้ | การเปลี่ยนแปลง |
|---|---|---|---|
| 0.1 | 2026-11-24 | Claude ตามข้อมูลและการตัดสินใจของเจ้าของโครงการ | รุ่นแรก |
