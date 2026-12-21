# API Specification

| | |
|---|---|
| รหัสเอกสาร | RH-DES-006 |
| เจ้าของเอกสาร | Developer ของ platform |
| ผู้อนุมัติ | เจ้าของโครงการ |
| สถานะ | ร่าง |
| รุ่นเอกสาร | 0.1 (2026-11-24) |

ระบบมี API สองชุด ทั้งสองไม่เปิดสู่ภายนอกองค์กร

## 1. Updater local API

ใช้ระหว่างหน้าเว็บของ Updater กับ `update.py` บนเครื่องเดียวกัน

| | |
|---|---|
| Base | `http://127.0.0.1:<port>` พอร์ตสุ่มต่อการเปิด |
| การยืนยัน | header `X-Updater-Token: <token>` token สุ่ม 32 byte ต่อการเปิด |
| Content type | `application/json; charset=utf-8` |
| CORS | ไม่อนุญาต origin อื่น ตรวจ header `Origin` และ `Host` ว่าเป็น `127.0.0.1:<port>` |

request ที่ไม่มี token ที่ถูกต้องได้ `403` ทุกคำตอบมี `Cache-Control: no-store`

### GET /api/status

คืนสถานะปัจจุบัน หน้าเว็บเรียกทุก 1 วินาทีระหว่างติดตั้ง และทุก 5 วินาทีนอกนั้น

```json
{
  "state": "available",
  "app": "box-inspect",
  "site": "plant-a-line-1",
  "channel": "pilot",
  "cira_core_build": "1.9.4@260516",
  "store_reachable": true,
  "current": "0.1.6",
  "target": "0.2.0",
  "previous": "0.1.5",
  "direction": "upgrade",
  "notes": "ข้อความจากผู้ออกรุ่น",
  "published_by": "release-approver",
  "published_at": "2026-12-01T02:00:00Z",
  "golden_passed": true,
  "last_updated_at": "2026-11-24T07:00:00Z",
  "steps": [
    {"id": "download", "label": "ดาวน์โหลดรุ่นใหม่", "state": "pending"}
  ],
  "error": null,
  "report_id": null
}
```

| ฟิลด์ | ค่า |
|---|---|
| `state` | `checking`, `up_to_date`, `available`, `installing`, `needs_user_close`, `success`, `rolled_back`, `failed`, `offline`, `interrupted` |
| `direction` | `upgrade` เมื่อ `target` สูงกว่า `current`, `downgrade` เมื่อต่ำกว่า, `none` |
| `steps[].state` | `pending`, `running`, `done`, `failed` |
| `error` | `null` หรือ `{"code": "E-HEALTH", "message": "<ข้อความภาษาไทย>", "machine_state": "<สภาพของเครื่อง>", "next_action": "<สิ่งที่ต้องทำ>"}` |

### POST /api/install

เริ่มติดตั้งรุ่นของ channel ไม่มี body คืน `202` และ `{"accepted": true}`
คืน `409` เมื่อ `state` ไม่ใช่ `available` หรือมีงานกำลังทำ

### POST /api/rollback

กลับไปรุ่นก่อนหน้า ไม่มี body คืน `202` คืน `409` เมื่อไม่มีรุ่นก่อนหน้าหรือมีงานกำลังทำ

### POST /api/install-file

```json
{"path": "E:\\box-inspect-0.2.0.tar.gz", "confirm_unverified": false}
```

คืน `202` เมื่อรับงาน คืน `422` พร้อม `error` เมื่อไม่มีไฟล์ `.sha256` หรือ sha256 ไม่ตรง หรือรุ่นไม่ตรงกับ channel
คืน `428` เมื่อเข้า store ไม่ได้และ `confirm_unverified` เป็น false หน้าเว็บต้องแสดงคำเตือนแล้วส่งใหม่ด้วย true

### POST /api/retry

ตรวจ store ใหม่ ใช้จากสถานะ `offline` คืน `200` พร้อม body เหมือน `/api/status`

### POST /api/quit

ขอให้ process จบ ถ้ามีงานติดตั้งกำลังทำ process จบหลังงานเสร็จ คืน `200`

### GET /

หน้าเว็บของ Updater ไฟล์อื่นใต้ `/ui/` เสิร์ฟจากโฟลเดอร์ `site/ui/` เท่านั้น ปฏิเสธ path ที่ออกนอกโฟลเดอร์

## 2. Hub API (ระยะที่ 2)

| | |
|---|---|
| Base | `https://<hub ภายใน>/api` |
| การยืนยัน | ทำที่ reverse proxy ขององค์กร Hub เชื่อ header ของผู้ใช้จาก proxy เพื่อบันทึกการเข้าใช้เท่านั้น |
| Method | `GET` เท่านั้น method อื่นได้ `405` |
| หน้า | พารามิเตอร์ `limit` (เริ่มต้น 50 สูงสุด 500) และ `cursor` |

### GET /api/apps

```json
{"apps": [{"name": "box-inspect", "sites": 7, "latest_version": "0.2.1"}]}
```

### GET /api/apps/{app}/overview

```json
{
  "generated_at": "2026-12-01T09:20:00Z",
  "counts": {"total": 7, "current": 3, "update_available": 1, "restart_required": 1, "failed": 1, "silent": 1},
  "channels": [{"channel": "production", "version": "0.2.0", "sites": 5, "published_at": "...", "published_by": "..."}],
  "sites": [
    {"site": "plant-b-line-2", "channel": "production", "current_version": "0.1.6", "target_version": "0.2.0",
     "status": "failed", "last_report_at": "...", "owner": null}
  ]
}
```

`sites` เรียงตามลำดับสถานะใน `detailed-design-hub.md`

### GET /api/apps/{app}/sites/{site}

รายละเอียดของจุดติดตั้ง: ฟิลด์เดียวกับรายการใน overview เพิ่ม `cira_core_build`, `description` และ `events` 20 รายการล่าสุด

### GET /api/apps/{app}/sites/{site}/events

รายการเหตุการณ์ของจุดนั้น เรียงใหม่ไปเก่า แต่ละรายการคือรายงานตาม schema `report`

### GET /api/apps/{app}/events

เหตุการณ์ของทุกจุด กรองด้วย `site`, `action`, `result`, `since`, `until`

### GET /api/apps/{app}/releases

```json
{"releases": [{"version": "0.2.0", "built_at": "...", "git_commit": "...", "golden_result": {"accuracy": 1.0},
               "sites_using": 4, "channels": ["pilot", "production"], "pipeline_run": "..."}]}
```

### GET /api/apps/{app}/releases/{version}

manifest ของ release (ไม่รวม `files`) เพิ่ม `sites_using` เป็นรายชื่อจุด และ `models` พร้อมสถานะของ model card

### GET /api/apps/{app}/models

```json
{"models": [{"name": "shapes", "version": "1", "status": "approved", "risk_level": "low",
             "dataset": {"name": "box-detect", "version": "3"}, "accuracy": 1.0, "sites_using": 5}]}
```

### GET /api/apps/{app}/models/{name}/{version}

model card ทั้งใบ เพิ่ม `lineage`:

```json
{"lineage": {"releases": ["0.2.0"], "sites": ["plant-a-line-1"], "dataset": {"name": "box-detect", "version": "3",
             "images": 80, "contains_people": false, "removed_at": null}}}
```

### GET /api/health

```json
{"status": "ok", "last_ingest_at": "...", "ingest_errors": 0, "store_reachable": true}
```

### ข้อผิดพลาด

```json
{"error": {"code": "not_found", "message": "site not found"}}
```

| HTTP | code |
|---|---|
| 400 | `bad_request` |
| 404 | `not_found` |
| 405 | `method_not_allowed` |
| 503 | `store_unreachable` (ข้อมูลที่คืนอาจเก่า header `X-Data-Stale: true`) |

## ประวัติการแก้ไข

| รุ่น | วันที่ | ผู้แก้ | การเปลี่ยนแปลง |
|---|---|---|---|
| 0.1 | 2026-11-24 | Claude ตามข้อมูลและการตัดสินใจของเจ้าของโครงการ | รุ่นแรก |
