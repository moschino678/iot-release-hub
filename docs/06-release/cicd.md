# CI/CD

| | |
|---|---|
| รหัสเอกสาร | RH-REL-001 |
| เจ้าของเอกสาร | Platform maintainer |
| ผู้อนุมัติ | เจ้าของโครงการ |
| สถานะ | ร่าง พร้อมใช้งานกับ GitHub Actions |
| รุ่นเอกสาร | 0.2 (2026-12-16) |

มี pipeline สองชุดบน **GitHub Actions**: ของ platform (repo นี้ `.github/workflows/platform-ci.yml`) และของ application (เรียก reusable workflow `.github/workflows/app-release.yml` จาก platform ตามข้อกำหนด C10)

## 1. Pipeline ของ platform (`.github/workflows/platform-ci.yml`)

| Job | เกิดเมื่อ | ทำอะไร | รันบน |
|---|---|---|---|
| `lint-and-static` | ทุก PR และ push ไป `main` | `ruff`, ตรวจกติกา import ของ `site/` และ runtime, ตรวจทุก schema และตัวอย่าง, secret scan | runner ทั่วไป |
| `unit-tests` | ทุก PR และ push ไป `main` | `pytest tests/unit` บน Windows และ Linux | runner ทั้งสองระบบ |
| `integration` | ทุก PR ของสมาชิก และ `main` | ทดสอบการทำงานร่วมกับ CiRA CORE จริง | เครื่อง build (`cira-build`) |
| `package-platform` | tag `v*` | สร้าง wheel ของ `release_hub` และ `release_hub_runtime`, แพ็กชุดไฟล์ `site/`, เผยแพร่เป็น workflow artifact และ GitHub Release | runner ทั่วไป |

PR จากผู้ที่ไม่ใช่สมาชิกไม่รันงานบนเครื่อง build ที่มี self-hosted runner (T11)

## 2. Pipeline ของ application (`.github/workflows/app-release.yml`)

reusable workflow อยู่ที่ `.github/workflows/app-release.yml` ใน repo ของ platform โดย application เรียกใช้ดังนี้:

```yaml
# .github/workflows/release.yml ของ application
name: Release CiRA Application

on:
  push:
    branches: [main]
    tags: ["v*"]
  pull_request:
    branches: [main]

jobs:
  release:
    uses: <owner>/iot-release-hub/.github/workflows/app-release.yml@v0.1.0
    with:
      runner_label: cira-build
      store: "\\\\fileserver\\release-hub"
      model_store: "\\\\fileserver\\model-store"
      dataset_store: "\\\\fileserver\\dataset-store"
    secrets: inherit
```

| Job | เกิดเมื่อ | ทำอะไร | ล้มเหลวเมื่อ |
|---|---|---|---|
| `ci-validate` | PR และ `main` | lint, unit test ของ handler, `rhub flow check`, `rhub model check`, ตรวจ schema ของ `app.json` และค่าของจุดติดตั้ง | การตรวจใดไม่ผ่าน |
| `build-and-publish` | tag `v*` | ตรวจ tag กับ `app.json`, ทดสอบ model (`rhub golden eval`), สร้าง wheel, `rhub bundle build`, เซ็น Ed25519 (ถ้าตั้ง `RHUB_SIGNING_KEY`), `rhub store publish-bundle` | tag ไม่ตรง, ผลต่ำกว่าเกณฑ์, เวอร์ชันซ้ำ |
| `promote-staging` | ต่อจาก Build | `rhub store publish-channel staging` | bundle ไม่ผ่านการตรวจ |
| `promote-pilot` | อนุมัติของ GitHub Environment `pilot` | `rhub store publish-channel pilot` | เหมือนกัน |
| `promote-production` | อนุมัติของ GitHub Environment `production` | `rhub store publish-channel production` | เหมือนกัน |

workflow สำหรับย้อนรุ่น `rollback-channel` (`.github/workflows/rollback-channel.yml` แบบ `workflow_dispatch`): รับพารามิเตอร์ `app`, `channel`, `version`, `notes` ต้องผ่านการอนุมัติของ GitHub Environment นั้นก่อนเรียก `rhub store publish-channel --rollback`

## 3. GitHub Environments และการอนุมัติ

| Environment | ผู้อนุมัติ (Required reviewers) | เงื่อนไข |
|---|---|---|
| `staging` | ไม่มี | ประกาศเองหลัง build |
| `pilot` | [ชื่อผู้อนุมัติกลุ่มนำร่อง] | รุ่นติดตั้งบน staging แล้ว |
| `production` | [ชื่อผู้อนุมัติสายการผลิต] เปิด `Prevent self-review` (ห้ามผู้ push tag อนุมัติเอง) | รุ่นติดตั้งบนจุดนำร่องแล้วตามเวลาที่กำหนดใน `release-process.md` |

Environment ไม่มี agent บนเครื่องหน้างาน ใช้เพื่อการอนุมัติและบันทึกประวัติบน GitHub เท่านั้น

## 4. เครื่อง build (Self-hosted Runner)

| ข้อกำหนด | เหตุผล |
|---|---|
| Windows พร้อม CiRA CORE build ที่ application ระบุ และ license ที่ใช้ได้ | ทดสอบ model (ADR-0009) |
| ผู้ใช้เฉพาะ sign in ค้างไว้ self-hosted runner รันแบบ interactive ใน session นั้น (`run.cmd`) ไม่ใช่ Windows Service | DeepDetect ต้องมี desktop |
| roscore เปิดเองตอน sign in หรือ pipeline เปิดให้ | POC พบว่าไม่เปิดเองหลังรีสตาร์ท |
| เขียน Release Store และอ่าน model store / dataset store ได้ | publish และ build |
| Git, Python 3.10 ขึ้นไป | รัน `rhub` และชุดทดสอบ |

เครื่อง build เป็นจุดเดียวที่ล้มแล้วออกรุ่นไม่ได้ ดูความเสี่ยง R-7

## 5. Artifact

| Artifact | เก็บที่ | อายุ |
|---|---|---|
| wheel และชุดไฟล์ `site/` ของ platform | GitHub Releases ของ repo platform | ตลอดไป |
| bundle ของ application | Release Store | ตาม `data-design.md` หัวข้อ 6 |
| ผลทดสอบและ `golden-result.json` | artifact ของ GitHub Actions workflow run และใน `manifest.json` | ตามค่าของ repository |

## 6. การตั้งค่า GitHub Repository, Environments และ Self-hosted Runner

1. สร้าง Private GitHub Repositories 2 ตัว (`iot-release-hub` และ `<application>` เช่น `box-inspect`) โดยไม่ต้องสร้าง README เริ่มต้น แล้วส่งโค้ดพร้อม tags ขึ้นด้วย `tools/connect_github.ps1`:
   ```powershell
   powershell -ExecutionPolicy Bypass -File tools\connect_github.ps1 `
     -PlatformRepoUrl "https://github.com/<owner>/iot-release-hub.git" `
     -AppRepoUrl "https://github.com/<owner>/box-inspect.git"
   ```
2. ตั้ง **Branch protection rule** บนกิ่ง `main` ของทั้งสอง repo: บังคับเปิด Pull Request, ต้องมีผู้ approve อย่างน้อย 1 คน และต้องผ่าน status check ของ CI
3. ใน **Settings > Environments** สร้าง `staging`, `pilot` (เปิด Required reviewers) และ `production` (เปิด Required reviewers และ `Prevent self-review`)
4. ใน **Settings > Secrets and variables > Actions** ตั้งค่า secret `RHUB_SIGNING_KEY` สำหรับเก็บ Ed25519 private key ของ pipeline
5. ใน **Settings > Actions > Runners** ลงทะเบียนเครื่อง Windows build พร้อมติด label `cira-build` และรันใน interactive session

## ประวัติการแก้ไข

| รุ่น | วันที่ | ผู้แก้ | การเปลี่ยนแปลง |
|---|---|---|---|
| 0.1 | 2026-11-24 | Claude ตามข้อมูลและการตัดสินใจของเจ้าของโครงการ | รุ่นแรก |
| 0.2 | 2026-12-16 | ทีมพัฒนา | ปรับข้อกำหนดและตัวอย่าง workflow ทั้งหมดเป็น Git และ GitHub Actions |
