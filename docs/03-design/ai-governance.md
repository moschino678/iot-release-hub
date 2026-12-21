# AI Governance: Model และ Dataset

| | |
|---|---|
| รหัสเอกสาร | RH-DES-008 |
| เจ้าของเอกสาร | เจ้าของโครงการ |
| ผู้อนุมัติ | เจ้าของโครงการ และฝ่ายคุณภาพ |
| สถานะ | แนวทางอนุมัติแล้วโดยเจ้าของโครงการ (2026-11-24) รายละเอียดเป็นร่าง |
| รุ่นเอกสาร | 0.1 (2026-11-24) |
| ครอบคลุม | BR-7, BR-8, FR-G1 ถึง FR-G10 |

กำหนดวิธีนำ model ที่เทรนใน CiRA CORE และ dataset ที่ใช้เทรนออกมาอยู่ใต้การควบคุม
ต่อจากระบบ release ใน `architecture.md` ซึ่งควบคุมตั้งแต่ไฟล์ model เป็นต้นไปอยู่แล้ว
schema ของไฟล์อยู่ที่ `schemas/dataset-manifest.schema.json`, `schemas/datasets.schema.json` และ `schemas/model-card.schema.json`

เอกสารนี้ไม่ใช่คำแนะนำทางกฎหมาย หัวข้อข้อมูลส่วนบุคคลต้องให้ฝ่ายกฎหมายขององค์กรยืนยัน

## 1. เส้นทางที่ต้องตามรอยได้

```
ภาพดิบ → label → dataset version → การเทรน → model version → ผลทดสอบ → การอนุมัติ → release → จุดติดตั้ง
└──────────── ยังไม่ควบคุม ────────────┘ └────────────── ระบบ release ควบคุมแล้ว ──────────────┘
```

เป้าหมาย: จากจุดติดตั้งใด ๆ ไล่ย้อนได้ถึง release, model version, dataset version, ผู้เทรน และผู้อนุมัติ
แต่ละช่วงผูกกับช่วงถัดไปด้วย sha256

## 2. ข้อเท็จจริงจาก POC ที่กำหนดการออกแบบ

| ข้อเท็จจริง | ผล |
|---|---|
| DeepTrain ทำงานกับโฟลเดอร์ภาพ และ label เป็นไฟล์ `.gt` (JSON) หรือ `*.coco.json` | dataset เป็นไฟล์ธรรมดา เก็บนอก CiRA CORE ได้ทั้งหมด |
| DeepTrain สร้าง `data_gen/` ที่มี `obj.data`, `obj.names`, `train.cfg`, `test.cfg`, `version`, `img/` | การตั้งค่าการเทรนอ่านจากไฟล์ได้ ไม่ต้องพึ่งการจดด้วยมือ |
| การเพิ่มภาพ (augmentation) เป็นการสุ่ม และการเทรนหยุดเมื่อคนกด Stop | เทรนซ้ำให้ได้ไฟล์เดิมไม่ได้ ต้องเก็บไฟล์ model เป็นหลักฐาน |
| Export ได้โฟลเดอร์ `test.cfg`, `train.weights`, `obj.names` และ `train.weights` ใช้นอก CiRA CORE ไม่ได้ | ประเมิน model ได้เฉพาะผ่าน CiRA CORE (flow ทดสอบที่มี RosServer → DeepDetect → RosResponse) |
| COCO JSON ที่ DeepTrain รับต้องใช้ `image_id`/`category_id` เริ่มที่ 0 | `rhub dataset add` ต้องตรวจรูปแบบ label ก่อนลงทะเบียน |
| หน้าจอแสดง `AI Model : n/8` | จำนวน model ต่อเครื่องอาจถูกจำกัดด้วย license |

## 3. Dataset

### ที่เก็บ

```
<dataset-store>/
  <name>/<version>/
    images/...
    labels/<name>.gt
    manifest.json
```

- หนึ่งเวอร์ชันเขียนครั้งเดียว ห้ามแก้ การเปลี่ยนภาพหรือ label คือการออกเวอร์ชันใหม่
- ที่เก็บเป็นโฟลเดอร์แชร์ภายในหรือ Object Storage ภายในองค์กรที่ตั้งค่าไม่ให้ลบหรือเขียนทับ
- สิทธิ์เขียนเฉพาะผู้ดูแล dataset สิทธิ์อ่านเฉพาะผู้เทรนและเครื่อง build

### manifest.json

```json
{
  "schema": 1,
  "name": "box-detect",
  "version": "3",
  "created_at": "2026-12-01T03:00:00Z",
  "created_by": "<ผู้ลงทะเบียน>",
  "purpose": "train",
  "classes": ["box", "ball"],
  "counts": {"images": 80, "objects": {"box": 96, "ball": 88}},
  "source": {"sites": ["plant-a-line-1"], "collected_from": "2026-10-01", "collected_to": "2026-10-31"},
  "labeled_by": "<ผู้ทำ label>",
  "label_format": "cira-gt",
  "contains_people": false,
  "retention_until": null,
  "parent": {"name": "box-detect", "version": "2"},
  "files": [{"path": "images/img_000.jpg", "sha256": "...", "size": 111034}]
}
```

- `purpose` เป็น `train` หรือ `golden` ชุด `golden` ใช้ทดสอบเท่านั้น
- `rhub dataset add` ต้องปฏิเสธเมื่อภาพใดใน dataset `train` มี sha256 ตรงกับภาพในชุด `golden` ใด ๆ
- ทะเบียน `datasets/datasets.json` ใน git เก็บ `name`, `version`, `purpose`, `counts` และ sha256 ของ `manifest.json`
  ไม่เก็บภาพ การเพิ่มเวอร์ชันจึงผ่าน PR

## 4. Model

### model card

ไฟล์ `models/cards/<name>-<version>.json` หนึ่งไฟล์ต่อ model version:

```json
{
  "schema": 1,
  "name": "shapes",
  "version": "1",
  "status": "approved",
  "intended_use": "<งานที่ใช้ model นี้ และงานที่ห้ามใช้>",
  "risk_level": "low",
  "owner": "<ผู้รับผิดชอบ>",
  "classes": ["box", "ball"],
  "training": {
    "dataset": {"name": "box-detect", "version": "3", "manifest_sha256": "..."},
    "family": "V4-tiny",
    "input_size": 416,
    "iterations": 1200,
    "avg_loss": 0.04,
    "cira_core_build": "1.9.4@260516",
    "gpu": "NVIDIA GeForce RTX 4050 Laptop GPU",
    "trained_by": "<ผู้เทรน>",
    "trained_at": "2026-11-24",
    "train_cfg_sha256": "..."
  },
  "files": [{"path": "shapes-1/train.weights", "sha256": "..."}],
  "evaluation": {
    "golden": {"name": "shapes-golden", "version": "1", "manifest_sha256": "..."},
    "cira_core_build": "1.9.4@260516",
    "result": {"accuracy": 1.0, "per_class": {"box": 1.0, "ball": 1.0}},
    "threshold": {"per_class_min": 0.95},
    "baseline": {"name": "shapes", "version": "0", "accuracy": null}
  },
  "known_limitations": "<สภาพที่ model ทำงานไม่ดี>",
  "approved_by": "<ผู้อนุมัติ>",
  "approved_at": "2026-11-25"
}
```

- `status`: `experimental`, `approved`, `retired`
- `risk_level`: `low` (นับจำนวน แจ้งเตือน), `medium` (ตัดสินคุณภาพสินค้า), `high` (เกี่ยวกับความปลอดภัยของคน)
  ระดับกำหนดเกณฑ์ผ่านและจำนวนผู้อนุมัติ
- `rhub model capture <โฟลเดอร์ data_gen> <โฟลเดอร์ export>` เติมส่วน `training` และ `files` ให้จากไฟล์จริง
  ผู้เทรนกรอกเฉพาะ `iterations`, `avg_loss`, `intended_use`, `known_limitations`
- `models/models.json` ที่มีอยู่ยังเป็นรายการไฟล์สำหรับ build bundle แต่ละรายการอ้าง model card

### วงจรชีวิต

```
experimental ──(ผ่านเกณฑ์ + อนุมัติ)──> approved ──(มีรุ่นแทน หรือพบปัญหา)──> retired
```

- release อ้างได้เฉพาะ model ที่ `approved`
- เมื่อ model เป็น `retired` pipeline ปฏิเสธ release ใหม่ที่อ้าง model นั้น และ Hub แสดงจุดติดตั้งที่ยังใช้อยู่

## 5. การควบคุมใน pipeline

| ขั้น | ตรวจอะไร | ล้มเหลวเมื่อ |
|---|---|---|
| CI | model card ครบทุกฟิลด์, dataset ที่อ้างมีในทะเบียน, sha256 ของไฟล์ model ตรง | ขาดฟิลด์ หรืออ้างของที่ไม่มี |
| CI | ผู้เทรนไม่ใช่ผู้อนุมัติ | ชื่อเดียวกัน |
| Build | รันชุด golden ผ่าน CiRA CORE | ต่ำกว่า `per_class_min` ของ class ใด class หนึ่ง |
| Build | เทียบกับ `baseline` | แย่กว่า model ที่ใช้อยู่ โดยไม่มีเหตุผลบันทึกใน model card |
| Build | manifest ของ release รวม model card และ sha256 ของใบกำกับ dataset | — |

## 6. บทบาท

| บทบาท | รับผิดชอบ |
|---|---|
| ผู้ดูแล dataset | ลงทะเบียน dataset, ตรวจที่มาและสิทธิ์ในการใช้ภาพ |
| ผู้เทรน | เทรนจาก dataset ที่ลงทะเบียน, เขียน model card |
| เจ้าของชุด golden (ฝ่ายคุณภาพ) | ดูแลชุดภาพมาตรฐานและเกณฑ์ผ่าน |
| ผู้อนุมัติ model | อนุมัติใน PR และใน pipeline ต้องไม่ใช่ผู้เทรน |
| เจ้าของ model | ติดตามผลหลังใช้งาน ตัดสินใจเลิกใช้ |

## 7. หลังใช้งาน

- flow เก็บสถิติต่อช่วงเวลา: จำนวนการตรวจ, การกระจายของค่าความมั่นใจต่อ class ส่งกลับทางเดียวกับรายงานของ Updater
- เก็บภาพตัวอย่างเป็นระยะ และภาพที่ค่าความมั่นใจต่ำ เพื่อเป็นวัตถุดิบของ dataset เวอร์ชันถัดไป
- ทบทวน model ที่ `approved` ทุกรอบที่กำหนด หรือเมื่อสภาพหน้างานเปลี่ยน (แสง กล้อง ผลิตภัณฑ์)
- เมื่อพบปัญหา: ย้อน channel ไป release ก่อนหน้า บันทึกเหตุการณ์ใน model card และตั้งสถานะ `retired` ถ้าจำเป็น

## 8. ข้อมูลส่วนบุคคลและการเก็บรักษา

- ทุก dataset ต้องระบุ `contains_people` ถ้าเป็น `true` ต้องมี `retention_until` และจำกัดสิทธิ์อ่าน
- ภาพจากหน้างานที่มีคนต้องจัดการตามกฎหมายคุ้มครองข้อมูลส่วนบุคคล (PDPA) ให้ฝ่ายกฎหมายกำหนดฐานการประมวลผล
  การแจ้งให้ทราบ และระยะเวลาเก็บ
- การลบ dataset ตามกำหนดเก็บรักษาต้องคงใบกำกับไว้ (ไม่มีภาพ) เพื่อให้ model card ที่อ้างถึงยังตามรอยได้

## 9. ความต้องการ

รายการอ้างอิง ต้นฉบับอยู่ใน `../02-requirements/srs.md` หัวข้อ 3.5

| รหัส | ความต้องการ |
|---|---|
| FR-G1 | dataset ทุกเวอร์ชันแก้ไม่ได้และมี manifest พร้อม sha256 ของทุกไฟล์ |
| FR-G2 | ทะเบียน dataset อยู่ใน git และเพิ่มเวอร์ชันผ่าน PR |
| FR-G3 | ภาพในชุด `train` ต้องไม่ซ้ำกับชุด `golden` |
| FR-G4 | model ทุกเวอร์ชันมี model card ที่อ้าง dataset version ด้วย sha256 |
| FR-G5 | หลักฐานการเทรนเก็บจากไฟล์ของ DeepTrain โดยสคริปต์ |
| FR-G6 | pipeline ปฏิเสธ release ที่อ้าง model ซึ่ง model card ไม่ครบหรือไม่ใช่ `approved` |
| FR-G7 | เกณฑ์ผ่านกำหนดราย class และขึ้นกับ `risk_level` |
| FR-G8 | ผู้อนุมัติ model ไม่ใช่ผู้เทรน |
| FR-G9 | จากจุดติดตั้งไล่ย้อนถึง dataset version ได้จากหน้าจอเดียว |
| FR-G10 | มีสถิติการใช้งานของ model จากหน้างานกลับมาที่ส่วนกลาง |

## 10. สิ่งที่บังคับด้วยระบบไม่ได้

- การเทรนทำผ่านหน้าจอ DeepTrain ระบบบังคับไม่ได้ว่าผู้เทรนใช้โฟลเดอร์ใด ควบคุมด้วย `rhub model capture`
  ซึ่งเทียบ sha256 ของภาพใน `data_gen` กับ manifest ของ dataset ที่อ้าง และปฏิเสธถ้าไม่ตรง
  ต้องทดสอบก่อนว่า DeepTrain คัดลอกภาพต้นฉบับเข้า `data_gen/img` โดยไม่แก้ไฟล์หรือไม่ ถ้าแก้ วิธีนี้ใช้ไม่ได้
- ไฟล์ model ถูกเข้ารหัส จึงตรวจเนื้อหาไม่ได้ ตรวจได้แค่ sha256 และพฤติกรรมผ่าน CiRA CORE
- ชุด golden ปัจจุบันเป็นภาพสังเคราะห์ ต้องแทนด้วยภาพจากงานจริงก่อนใช้เกณฑ์ตัดสินจริง

## ประวัติการแก้ไข

| รุ่น | วันที่ | ผู้แก้ | การเปลี่ยนแปลง |
|---|---|---|---|
| 0.1 | 2026-11-24 | Claude ตามข้อมูลและการตัดสินใจของเจ้าของโครงการ | รุ่นแรก |
