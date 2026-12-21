# Document Control

| | |
|---|---|
| รหัสเอกสาร | RH-PRJ-000 |
| เจ้าของเอกสาร | เจ้าของโครงการ |
| ผู้อนุมัติ | ผู้สนับสนุนโครงการ |
| สถานะ | ร่าง |
| รุ่นเอกสาร | 0.1 (2026-11-24) |

เอกสารนี้กำหนดวิธีควบคุมเอกสารของโครงการ และเป็นทะเบียนของเอกสารทั้งหมด

## 1. หลักการ

1. เอกสารอยู่ใน git คู่กับโค้ด ประวัติของ git คือบันทึกการเปลี่ยนแปลงที่เป็นทางการ
2. เอกสารเปลี่ยนผ่าน PR ที่มีผู้ review เหมือนโค้ด
3. ทุกเอกสารมีรหัส เจ้าของ ผู้อนุมัติ สถานะ และรุ่น ที่หัวเอกสาร และมีประวัติการแก้ไขท้ายเอกสาร
4. เอกสารที่สร้างจากสคริปต์ห้ามแก้ด้วยมือ
5. `tools/check_docs.py` ตรวจความสอดคล้องของทะเบียน ลิงก์ และรหัสอ้างอิงในทุก PR

## 2. สถานะของเอกสาร

| สถานะ | ความหมาย | ใช้เป็นฐานพัฒนาได้ |
|---|---|---|
| ร่าง | เขียนแล้ว รอผู้อนุมัติทบทวน | ได้ โดยถือว่าอาจเปลี่ยน |
| อนุมัติ | ผู้อนุมัติลงนามแล้ว เป็น baseline | ได้ |
| แทนที่แล้ว | มีเอกสารอื่นมาแทน ระบุไว้ที่หัวเอกสาร | ไม่ได้ |
| บันทึกผล | บันทึกสิ่งที่เกิดขึ้นจริง เช่น ผลทดสอบ ไม่ต้องอนุมัติ | ได้ |

เอกสารทุกฉบับในรุ่น 0.1 ร่างโดย Claude จากผล POC และการตัดสินใจของเจ้าของโครงการในวันที่ 2026-11-24
ยังไม่มีฉบับใดผ่านการทบทวนโดยบุคคล ยกเว้นการตัดสินใจที่ระบุว่าเจ้าของโครงการยืนยันแล้ว

## 3. เลขรุ่นของเอกสาร

| เปลี่ยน | ขึ้นเลข |
|---|---|
| แก้คำ แก้ลิงก์ เพิ่มรายละเอียดที่ไม่เปลี่ยนความหมาย | ไม่ขึ้น บันทึกใน git เท่านั้น |
| เพิ่มหรือเปลี่ยนเนื้อหาขณะยังเป็นร่าง | 0.x |
| อนุมัติครั้งแรก | 1.0 |
| เปลี่ยนเนื้อหาหลังอนุมัติ | 1.x พร้อมบรรทัดในประวัติการแก้ไข และผู้อนุมัติเดิมทบทวน |
| เปลี่ยนที่กระทบ baseline ตาม `08-project/quality-gates.md` หัวข้อ 3 | เลขหลักถัดไป |

## 4. รหัสเอกสาร

`RH-<หมวด>-<เลข>` หมวด: `INI` initiation, `REQ` requirements, `DES` design, `DEV` development, `TST` testing,
`REL` release, `OPS` operations, `PRJ` project, `REF` reference รหัสไม่เปลี่ยนแม้ย้ายไฟล์

ADR ใช้เลขของตัวเอง (`ADR-0001`) และไม่อยู่ในทะเบียนนี้ รายการอยู่ที่ `03-design/adr/README.md`

## 5. ทะเบียนเอกสาร

| รหัส | ไฟล์ | ชื่อ | เจ้าของ | ผู้อนุมัติ | สถานะ | รุ่น |
|---|---|---|---|---|---|---|
| RH-PRJ-000 | `00-document-control.md` | Document Control | เจ้าของโครงการ | ผู้สนับสนุนโครงการ | ร่าง | 0.1 |
| RH-INI-001 | `01-initiation/project-brief.md` | Project Brief | เจ้าของโครงการ | ผู้สนับสนุนโครงการ | ร่าง | 0.1 |
| RH-INI-002 | `01-initiation/stakeholders-raci.md` | ผู้มีส่วนได้ส่วนเสียและ RACI | เจ้าของโครงการ | ผู้สนับสนุนโครงการ | ร่าง | 0.1 |
| RH-REQ-001 | `02-requirements/brd.md` | Business Requirements Document | เจ้าของโครงการ | ผู้สนับสนุนโครงการ | ร่าง | 0.1 |
| RH-REQ-002 | `02-requirements/srs.md` | Software Requirements Specification | เจ้าของโครงการ | เจ้าของโครงการ | ร่าง | 0.1 |
| RH-REQ-003 | `02-requirements/use-cases.md` | Use Cases | เจ้าของโครงการ | เจ้าของโครงการ | ร่าง | 0.1 |
| RH-REQ-004 | `02-requirements/user-stories.md` | User Stories | Developer ของ platform | เจ้าของโครงการ | ร่าง | 0.1 |
| RH-DES-001 | `03-design/architecture.md` | Software Architecture | Developer ของ platform | เจ้าของโครงการ | ร่าง | 0.1 |
| RH-DES-002 | `03-design/detailed-design-pipeline.md` | Detailed Design: CLI และ Pipeline | Developer ของ platform | เจ้าของโครงการ | ร่าง | 0.1 |
| RH-DES-003 | `03-design/detailed-design-updater.md` | Detailed Design: Updater, Installer และ Site Runtime | Developer ของ platform | เจ้าของโครงการ | ร่าง | 0.1 |
| RH-DES-004 | `03-design/detailed-design-hub.md` | Detailed Design: Hub | Developer ของ platform | เจ้าของโครงการ | ร่าง | 0.1 |
| RH-DES-005 | `03-design/data-design.md` | Data Design | Developer ของ platform | เจ้าของโครงการ | ร่าง | 0.1 |
| RH-DES-006 | `03-design/api-spec.md` | API Specification | Developer ของ platform | เจ้าของโครงการ | ร่าง | 0.1 |
| RH-DES-007 | `03-design/security.md` | Security Design | Developer ของ platform | เจ้าของโครงการ และ IT | ร่าง | 0.1 |
| RH-DES-008 | `03-design/ai-governance.md` | AI Governance: Model และ Dataset | เจ้าของโครงการ | เจ้าของโครงการ และฝ่ายคุณภาพ | ร่าง | 0.1 |
| RH-DES-009 | `03-design/ui/design-system.md` | Design System: Release Hub | Developer ของ platform | เจ้าของโครงการ | ร่าง | 0.1 |
| RH-DES-010 | `03-design/ui/frontend-spec.md` | Frontend Specification | Developer ของ platform | เจ้าของโครงการ | ร่าง | 0.1 |
| RH-DES-011 | `03-design/compliance-mapping.md` | Compliance และ Standards Mapping | เจ้าของโครงการ | ผู้รับผิดชอบด้านมาตรฐานขององค์กร | ร่าง | 0.1 |
| RH-DES-012 | `enterprise-architecture.html` | Enterprise Architecture (ภาพรวมสำหรับนำเสนอ) | Developer ของ platform | เจ้าของโครงการ | ร่าง | 0.1 |
| RH-DES-013 | `architecture-diagram.html` | Baseline Architecture หน้าเดียว (สร้างจาก `tools/gen_architecture_diagram.py` มีสำเนา `architecture-diagram.png`) | Developer ของ platform | เจ้าของโครงการ | ร่าง | 0.1 |
| RH-DEV-001 | `04-development/dev-guide.md` | Development Guide | Developer ของ platform | เจ้าของโครงการ | ร่าง | 0.1 |
| RH-DEV-002 | `04-development/migration-from-poc.md` | การย้ายจาก POC | Developer ของ platform | เจ้าของโครงการ | ร่าง | 0.1 |
| RH-TST-001 | `05-testing/test-plan.md` | Test Plan | ผู้ทดสอบ | เจ้าของโครงการ | ร่าง | 0.1 |
| RH-TST-002 | `05-testing/test-cases.md` | Test Cases | ผู้ทดสอบ | เจ้าของโครงการ | ร่าง | 0.1 |
| RH-TST-003 | `05-testing/uat-plan.md` | User Acceptance Test Plan | เจ้าของโครงการ | ผู้สนับสนุนโครงการ | ร่าง | 0.1 |
| RH-REL-001 | `06-release/cicd.md` | CI/CD | Platform maintainer | เจ้าของโครงการ | ร่าง | 0.1 |
| RH-REL-002 | `06-release/release-process.md` | Release Process | Platform maintainer | เจ้าของโครงการ | ร่าง | 0.1 |
| RH-OPS-001 | `07-operations/site-setup-runbook.md` | Runbook: เตรียมเครื่องหน้างานใหม่ | Platform maintainer | เจ้าของโครงการ และ IT | ร่าง | 0.1 |
| RH-OPS-002 | `07-operations/operations-runbook.md` | Runbook: งานปฏิบัติการ | Platform maintainer | เจ้าของโครงการ | ร่าง | 0.1 |
| RH-OPS-003 | `07-operations/support-and-incident.md` | Support และการจัดการเหตุการณ์ | Platform maintainer | เจ้าของโครงการ | ร่าง | 0.1 |
| RH-OPS-004 | `07-operations/training-and-rollout.md` | Training และแผนนำไปใช้ | เจ้าของโครงการ | ผู้สนับสนุนโครงการ | ร่าง | 0.1 |
| RH-PRJ-001 | `08-project/project-plan.md` | Project Plan | เจ้าของโครงการ | ผู้สนับสนุนโครงการ | ร่าง | 0.1 |
| RH-PRJ-002 | `08-project/risk-register.md` | Risk Register | เจ้าของโครงการ | ผู้สนับสนุนโครงการ | ร่าง | 0.1 |
| RH-PRJ-003 | `08-project/traceability-matrix.md` | Traceability Matrix | Developer ของ platform | เจ้าของโครงการ | ร่าง | 0.1 |
| RH-PRJ-004 | `08-project/glossary.md` | Glossary | Developer ของ platform | เจ้าของโครงการ | ร่าง | 0.1 |
| RH-PRJ-005 | `08-project/quality-gates.md` | Quality Gates และการควบคุมการเปลี่ยนแปลง | เจ้าของโครงการ | ผู้สนับสนุนโครงการ | ร่าง | 0.1 |
| RH-REF-001 | `reference/poc-findings.md` | ข้อเท็จจริงจาก POC | Developer ของ platform | เจ้าของโครงการ | ร่าง | 0.1 |

"เจ้าของ" และ "ผู้อนุมัติ" เป็นบทบาท ชื่อบุคคลอยู่ที่ `01-initiation/stakeholders-raci.md`

## 6. สิ่งที่ควบคุมนอกเหนือจากเอกสาร

| ของ | อยู่ที่ | ตรวจด้วย |
|---|---|---|
| JSON Schema ของทุกรูปแบบไฟล์ | `schemas/` | ตัวอย่างใน `schemas/examples/` ต้องผ่าน schema |
| token ของ design system | `design/tokens.json` | `design/tokens.css` สร้างจากไฟล์นี้ |
| หน้าจออ้างอิง | `design/reference/` | — |
| รายการกรณีทดสอบและตาราง work package | `tools/gen_traceability.py` | สร้าง `test-cases.md` และ `traceability-matrix.md` |

## 7. การทบทวนและอนุมัติ

1. ผู้เขียนเปิด PR
2. ผู้ review อย่างน้อยหนึ่งคนที่ไม่ใช่ผู้เขียนตรวจ
3. สำหรับการเปลี่ยนสถานะเป็น "อนุมัติ": ผู้อนุมัติตามทะเบียน approve PR นั้น การ approve ใน PR คือการลงนาม
4. แก้สถานะและรุ่นที่หัวเอกสารและในทะเบียนใน PR เดียวกัน

รอบทบทวนตามกำหนด: ทุกเอกสารที่อนุมัติแล้วถูกทบทวนอย่างน้อยปีละครั้ง และทุกครั้งที่ผ่านประตูของช่วง

## 8. บันทึกการอนุมัติ

| วันที่ | เอกสาร | รุ่น | ผู้อนุมัติ | PR |
|---|---|---|---|---|
| | | | | |

## ประวัติการแก้ไข

| รุ่น | วันที่ | ผู้แก้ | การเปลี่ยนแปลง |
|---|---|---|---|
| 0.1 | 2026-11-24 | Claude ตามข้อมูลและการตัดสินใจของเจ้าของโครงการ | รุ่นแรก |
