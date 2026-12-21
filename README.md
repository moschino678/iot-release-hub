# CiRA CORE IoT Release Hub

ระบบจัดการรุ่น (Release Management), ติดตามสถานะจุดติดตั้ง (Fleet Visibility) และกำกับดูแล AI Model & Dataset (AI Governance) สำหรับงาน CiRA CORE ระดับองค์กร พัฒนาขึ้นใหม่ตามหลักสถาปัตยกรรมและข้อกำหนดในเอกสาร `docs`

## หลักสถาปัตยกรรมสำคัญ

1. **Pull-Only / No Agent บนเครื่องหน้างาน**: Pipeline ประกาศรุ่นลง Release Store (โฟลเดอร์แชร์ภายใน) เครื่องหน้างานดึงไปติดตั้งเองเมื่อผู้ปฏิบัติงานกดยืนยัน ไม่เปิดพอร์ตขาเข้าเพิ่ม (`NFR-1`)
2. **One Release = One Immutable Bundle**: ทุกสิ่งที่ข้ามขอบเขตผูกกันด้วย `sha256` และตรวจ JSON Schema (`2020-12`) ทุกจุด
3. **Zero External Dependencies บนเครื่องหน้างาน (`NFR-5`)**: ชุดไฟล์ `site/` และ `src/release_hub_runtime/` ใช้เฉพาะ Python Standard Library 100%
4. **Atomic Switch & Auto-Recovery (`NFR-4`)**: ทุกขั้นตอนที่อาจล้มเหลวทำใน staging ก่อนสลับ `current` (Windows Junction / Symlink) และบันทึก `in_progress` ใน `state.json` เพื่อกู้คืนได้ทุกจุด
5. **Read-Only Hub & Rebuildable State (`FR-H6`, `NFR-15`)**: Hub อ่านข้อมูลจาก Release Store อย่างเดียว ไม่มีปุ่มสั่งเปลี่ยนสถานะระบบ และสร้างฐานข้อมูล SQLite ใหม่จากศูนย์ได้ตลอดเวลา

## โครงสร้างโปรเจกต์

```text
d:\ciracore
├── pyproject.toml              # ตั้งค่าแพ็กเกจ release-hub, ruff และ pytest
├── VERSION                     # เวอร์ชันของ platform
├── .github/workflows/          # GitHub Actions workflows (platform-ci, app-release, rollback-channel)
├── docs/                       # ชุดเอกสารวิศวกรรมครบทุกหมวด (01-initiation ถึง 08-project และ ADRs)
├── design/tokens.css           # Design tokens ของระบบ "Release Hub"
├── schemas/                    # JSON Schema (2020-12) และไฟล์ตัวอย่างที่ผ่าน schema
├── src/
│   ├── release_hub/            # เครื่องมือ CLI `rhub` สำหรับ Dev, Pipeline และ Fleet Report
│   └── release_hub_runtime/    # โมดูลเขียน heartbeat.json ในกล่อง Python+ (stdlib เท่านั้น)
├── site/                       # Updater, Installer, Rollback, CiRA Control และ Web UI (stdlib เท่านั้น)
├── hub/                        # Hub Service (Ingestor + Read-only API + Enterprise Dashboard UI)
└── tests/                      # ชุดทดสอบอัตโนมัติครอบคลุม Unit, Security, Static และ System
```

## การเริ่มต้นใช้งาน

```powershell
python -m pip install -e ".[dev]"
ruff check .
pytest
```
