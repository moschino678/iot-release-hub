# Data Design

| | |
|---|---|
| รหัสเอกสาร | RH-DES-005 |
| เจ้าของเอกสาร | Developer ของ platform |
| ผู้อนุมัติ | เจ้าของโครงการ |
| สถานะ | ร่าง |
| รุ่นเอกสาร | 0.1 (2026-11-24) |

ทุกไฟล์ที่ข้ามขอบเขตของส่วนประกอบมี JSON Schema ใน `schemas/` และตัวอย่างที่ผ่าน schema ใน `schemas/examples/`
schema เป็นแหล่งความจริง เอกสารนี้อธิบายความหมายและกติกาที่ schema บอกไม่ได้

## 1. รายการไฟล์

| ไฟล์ | Schema | ใครเขียน | ใครอ่าน | อยู่ที่ |
|---|---|---|---|---|
| `app.json` | `app` | Developer | `rhub`, pipeline | repo ของ application |
| `config/sites/<site>.json` | `site` | Developer | `rhub`, installer | repo ของ application และใน bundle |
| `models/models.json` | `models` | `rhub model add` | `rhub bundle build` | repo ของ application |
| `models/cards/<name>-<ver>.json` | `model-card` | `rhub model capture` และ Model trainer | `rhub model check`, Hub | repo ของ application |
| `datasets/datasets.json` | `datasets` | `rhub dataset add` | `rhub model check` | repo ของ application |
| dataset `manifest.json` | `dataset-manifest` | `rhub dataset add` | `rhub dataset get/verify`, `rhub model capture` | dataset store |
| bundle `manifest.json` | `manifest` | `rhub bundle build` | installer, Updater, Hub | ใน bundle และคู่กับ bundle ใน store |
| ไฟล์ channel | `channel` | `rhub store publish-channel` | Updater, Hub | Release Store |
| `sites.json` | `sites` | `rhub store publish-bundle` | Hub | Release Store |
| รายงาน | `report` | Updater | Hub | Release Store |
| `site-config.json` | `site-config` | `site_setup.py` | Updater | เครื่องหน้างาน |
| `state.json` | `state` | installer | Updater | เครื่องหน้างาน |
| `heartbeat.json` | `heartbeat` | runtime ในกล่อง Python+ | Updater | เครื่องหน้างาน |

## 2. กติกาทั่วไป

| กติกา | รายละเอียด |
|---|---|
| การเข้ารหัส | UTF-8 ไม่มี BOM ขึ้นบรรทัดด้วย LF |
| เวลา | ISO 8601 ใน UTC ลงท้ายด้วย `Z` |
| เวอร์ชันของ release | `MAJOR.MINOR.PATCH` เท่านั้น ไม่มี pre-release (POC พบว่าการเทียบรุ่นแบบ string ใช้กับ pre-release ไม่ได้) |
| เวอร์ชันของ dataset และ model | เลขจำนวนเต็มที่เพิ่มขึ้น เป็น string |
| ชื่อ application, site, dataset | ตัวพิมพ์เล็ก ตัวเลข และ `-` ยาวไม่เกิน 63 |
| sha256 | hex ตัวพิมพ์เล็ก 64 ตัว |
| ฟิลด์ `schema` | เลขจำนวนเต็ม เพิ่มเมื่อเปลี่ยนแบบที่ตัวอ่านเก่าอ่านไม่ได้ |
| การเขียน | atomic: เขียนไฟล์ชั่วคราวในโฟลเดอร์เดียวกันแล้ว rename |
| path ในไฟล์ | ใช้ `/` เสมอ และเป็น path สัมพัทธ์ ยกเว้น `site-config.json` |

### ความเข้ากันได้ (NFR-14)

- ตัวอ่านต้องไม่ล้มเมื่อเจอฟิลด์ที่ไม่รู้จักในไฟล์ channel (schema ตั้ง `additionalProperties: true` เฉพาะไฟล์นี้)
- การเพิ่มฟิลด์ที่ไม่บังคับไม่ต้องเพิ่ม `schema`
- เมื่อ Updater เจอ `schema` ที่สูงกว่าที่รู้จัก ให้หยุดและแสดงข้อความว่าต้องอัปเดตด้วยไฟล์จากทีมพัฒนา ไม่เดา

## 3. Release Store

```
<store>/
  apps/
    <app>/
      bundles/
        <app>-<version>.tar.gz
        <app>-<version>.tar.gz.sha256
        <app>-<version>.manifest.json        สำเนาของ manifest ใน bundle
        <app>-<version>.tar.gz.sig           ระยะที่ 2
      channels/
        staging.json  pilot.json  production.json
        history/<channel>/<เวลา>.json          สำเนาของทุกการประกาศ
        .lock
      sites.json
  reports/
    <site>/
      <YYYYMMDDTHHMMSSZ>-<action>.json
```

สิทธิ์:

| path | บัญชีของ pipeline | บัญชีของเครื่องหน้างาน | บัญชีของ Hub |
|---|---|---|---|
| `apps/` | อ่าน เขียน | อ่าน | อ่าน |
| `reports/<site>/` | อ่าน | สร้างไฟล์ใหม่ได้ แก้และลบไม่ได้ | อ่าน |

"สร้างได้ แก้และลบไม่ได้" ตั้งด้วยสิทธิ์ของ NTFS (อนุญาต Create files ไม่อนุญาต Modify และ Delete) ต้องให้ IT ยืนยันว่าตั้งได้บน file server ที่ใช้
ถ้าตั้งไม่ได้ ให้ Hub คัดลอกรายงานไปที่เก็บที่เครื่องหน้างานเขียนไม่ได้ทันทีที่อ่าน

## 4. ความหมายของฟิลด์สำคัญ

### 4.1 bundle manifest

| ฟิลด์ | ความหมาย |
|---|---|
| `git_commit`, `git_dirty` | commit ที่ build pipeline ปฏิเสธ `git_dirty: true` |
| `platform` | รุ่นของ platform ที่ชุดไฟล์ `site/` ใน bundle มาจาก |
| `cira_core_builds` | build ที่ release นี้ทดสอบแล้ว Updater ปฏิเสธเครื่องที่ build ไม่อยู่ในรายการ |
| `golden_result` | ผลชุดภาพมาตรฐานตอน build |
| `models[].card_sha256` | sha256 ของ model card ผูก release กับ model card รุ่นที่ใช้ตอน build |
| `files[]` | ทุกไฟล์ใน bundle ยกเว้น `manifest.json` เอง |

### 4.2 ไฟล์ channel

| ฟิลด์ | ความหมาย |
|---|---|
| `version`, `bundle`, `sha256` | รุ่นที่ประกาศ path ของ bundle สัมพัทธ์กับ `apps/<app>/` และ sha256 ของไฟล์ bundle |
| `previous` | รุ่นที่ channel ประกาศก่อนหน้านี้ |
| `published_by`, `pipeline_run` | ผู้อนุมัติและ pipeline run ที่ประกาศ |
| `notes` | ข้อความที่แสดงให้คนหน้างานเห็น ไม่เกิน 500 ตัวอักษร แสดงเป็นข้อความธรรมดา |
| `rollback` | จริงเมื่อประกาศด้วย pipeline ย้อนรุ่น Updater ใช้เลือกถ้อยคำบนหน้าจอ |

### 4.3 รายงาน

| ฟิลด์ | ความหมาย |
|---|---|
| `action` | `install`, `rollback` หรือ `check` (เปิด Updater โดยไม่ติดตั้ง) |
| `result` | `success`, `failed` (ล้มเหลวและเครื่องอยู่ที่รุ่นเดิมโดยไม่ต้องย้อน), `rolled_back` (ล้มเหลวหลังสลับและย้อนกลับแล้ว), `cancelled`, `interrupted` |
| `current_version` | รุ่นที่ `current` ชี้เมื่อจบการกระทำ |
| `source`, `channel_verified` | ติดตั้งจาก store หรือจากไฟล์ และได้ตรวจกับไฟล์ channel หรือไม่ |
| `drift` | ไฟล์ใน release ที่ sha256 ไม่ตรง (ระยะที่ 2) |
| `windows_user` | ชื่อบัญชี Windows ที่เปิด Updater |

### 4.4 state.json

`in_progress` ถูกเขียนก่อนขั้นแรกที่เปลี่ยนเครื่อง และตั้งเป็น `null` เมื่อจบ ถ้าเปิด Updater แล้วพบค่าที่ไม่ใช่ `null`
แปลว่าครั้งก่อนไม่จบ ให้ทำตามตารางการกู้คืนใน `detailed-design-updater.md`

## 5. Model store และ dataset store

```
<model-store>/<name>-<version>/        โฟลเดอร์ที่ DeepTrain export (test.cfg, train.weights, obj.names)
<dataset-store>/<name>/<version>/      images/, labels/, manifest.json
```

ทั้งสองเขียนครั้งเดียว ไม่แก้ `rhub dataset verify` และการตรวจ sha256 ตอน build จับการแก้ไขได้
ตั้งสิทธิ์ให้เขียนได้เฉพาะ Dataset steward และ Model trainer ตามลำดับ และตั้งค่าห้ามลบถ้าที่เก็บรองรับ

## 6. การเก็บรักษาและการลบ

| ข้อมูล | เก็บนานเท่าไร | ลบอย่างไร |
|---|---|---|
| bundle | ตราบที่มีจุดติดตั้งใช้ และ 3 รุ่นล่าสุดของแต่ละ application | Platform maintainer ด้วยคำสั่งที่ตรวจเงื่อนไขก่อน (ระยะที่ 2) |
| ไฟล์ channel และประวัติ | ตลอดไป | ไม่ลบ |
| รายงาน | อย่างน้อย 2 ปี (NFR-11) | ตามนโยบายขององค์กร |
| dataset ที่มีภาพบุคคล | ถึง `retention_until` | ลบภาพ คง `manifest.json` และตั้ง `removed_at` ในทะเบียน |
| log บนเครื่องหน้างาน | 5 ไฟล์ ไฟล์ละ 5 MB | หมุนเอง |

## 7. ข้อมูลส่วนบุคคล

| ข้อมูล | อยู่ที่ | การจัดการ |
|---|---|---|
| ชื่อบัญชี Windows ของผู้กดอัปเดต | รายงาน, log | จำเป็นต่อการตรวจสอบ แสดงเฉพาะในหน้าประวัติของ Hub |
| ชื่อผู้อนุมัติ ผู้เทรน | ไฟล์ channel, model card | จำเป็นต่อการตรวจสอบ |
| ภาพที่มีบุคคลใน dataset | dataset store | ต้องระบุ `contains_people` และ `retention_until` จำกัดสิทธิ์อ่าน ให้ฝ่ายกฎหมายกำหนดฐานการประมวลผล |

เอกสารนี้ไม่ใช่คำแนะนำทางกฎหมาย

## ประวัติการแก้ไข

| รุ่น | วันที่ | ผู้แก้ | การเปลี่ยนแปลง |
|---|---|---|---|
| 0.1 | 2026-11-24 | Claude ตามข้อมูลและการตัดสินใจของเจ้าของโครงการ | รุ่นแรก |
