# สารบัญเอกสาร

เอกสารเรียงตามช่วงของ SDLC แต่ละไฟล์ระบุสถานะที่หัวเอกสาร: **ร่าง** (รอทบทวน), **อนุมัติ** (ใช้เป็นฐานพัฒนา)
เอกสารทั้งหมดในรุ่นแรกนี้มีสถานะร่าง ยกเว้นการตัดสินใจที่ระบุว่าเจ้าของโครงการยืนยันแล้ว

การควบคุมเอกสาร ทะเบียน และวิธีอนุมัติอยู่ที่ `00-document-control.md`

## 1. Initiation

| เอกสาร | เนื้อหา |
|---|---|
| `01-initiation/project-brief.md` | ปัญหา เป้าหมาย ขอบเขต ผลลัพธ์ที่ส่งมอบ ข้อจำกัด และเกณฑ์ความสำเร็จ |
| `01-initiation/stakeholders-raci.md` | ผู้มีส่วนได้ส่วนเสีย บทบาท และตาราง RACI |

## 2. Requirements

| เอกสาร | เนื้อหา |
|---|---|
| `02-requirements/brd.md` | ความต้องการทางธุรกิจ กระบวนการปัจจุบันและที่ต้องการ |
| `02-requirements/srs.md` | ความต้องการของซอฟต์แวร์: functional, non-functional, ข้อจำกัด, ส่วนต่อประสาน |
| `02-requirements/use-cases.md` | use case 11 รายการพร้อมขั้นตอนหลักและทางเลือก |
| `02-requirements/user-stories.md` | user story พร้อมเกณฑ์ยอมรับแบบ Given/When/Then |

## 3. Design

| เอกสาร | เนื้อหา |
|---|---|
| `03-design/architecture.md` | บริบท ส่วนประกอบ การ deploy การไหลของข้อมูล |
| `03-design/detailed-design-pipeline.md` | ขั้นของ pipeline และเครื่องมือ command line |
| `03-design/detailed-design-updater.md` | state machine ขั้นติดตั้ง การกู้คืน และโครงโค้ด |
| `03-design/detailed-design-hub.md` | การรวมรายงาน ฐานข้อมูล และหน้าจอ |
| `03-design/data-design.md` | รูปแบบไฟล์ทุกชนิดและฐานข้อมูลของ Hub (schema อยู่ที่ `schemas/`) |
| `03-design/api-spec.md` | API ภายในเครื่องของ Updater และ API ของ Hub |
| `03-design/security.md` | threat model และมาตรการ |
| `03-design/ai-governance.md` | การกำกับดูแล model และ dataset |
| `03-design/compliance-mapping.md` | การจับคู่การออกแบบกับมาตรฐานและกฎหมาย พร้อมช่องว่างที่รู้ |
| `enterprise-architecture.html` | Enterprise Architecture ภาพรวมสำหรับนำเสนอ: ธุรกิจ แอปพลิเคชัน ข้อมูล เทคโนโลยี ความปลอดภัย และ roadmap |
| `architecture-diagram.html` | ภาพ Baseline Architecture หน้าเดียว (มี `architecture-diagram.png` สำหรับวางในสไลด์) |
| `03-design/ui/design-system.md` | design system "Release Hub" |
| `03-design/ui/frontend-spec.md` | หน้าจอของ Updater และ Hub |
| `03-design/adr/` | บันทึกการตัดสินใจเชิงสถาปัตยกรรม |

## 4. Development

| เอกสาร | เนื้อหา |
|---|---|
| `04-development/dev-guide.md` | โครง repo มาตรฐานโค้ด branching การ review และ definition of done |
| `04-development/migration-from-poc.md` | สิ่งที่ย้ายจาก POC และสิ่งที่ต้องเปลี่ยน |

## 5. Testing

| เอกสาร | เนื้อหา |
|---|---|
| `05-testing/test-plan.md` | กลยุทธ์ ระดับการทดสอบ สภาพแวดล้อม เกณฑ์เข้าและออก |
| `05-testing/test-cases.md` | กรณีทดสอบพร้อมรหัส |
| `05-testing/uat-plan.md` | สถานการณ์ทดสอบยอมรับโดยผู้ใช้จริง และการลงนามรับ |

## 6. Release

| เอกสาร | เนื้อหา |
|---|---|
| `06-release/cicd.md` | pipeline ของ repo นี้และของ application |
| `06-release/release-process.md` | การออกรุ่น การอนุมัติ และการย้อนรุ่น |

## 7. Operations

| เอกสาร | เนื้อหา |
|---|---|
| `07-operations/site-setup-runbook.md` | เตรียมเครื่องหน้างานใหม่ |
| `07-operations/operations-runbook.md` | งานประจำ การอัปเดต การย้อนกลับ การสำรองข้อมูล |
| `07-operations/support-and-incident.md` | ระดับความรุนแรง การแก้ปัญหา และการทบทวนหลังเหตุการณ์ |
| `07-operations/training-and-rollout.md` | ลำดับการนำไปใช้ การอบรม และการส่งมอบให้ทีมปฏิบัติการ |

## 8. Project

| เอกสาร | เนื้อหา |
|---|---|
| `08-project/project-plan.md` | ระยะ work package milestone และลำดับการพึ่งพา |
| `08-project/risk-register.md` | ความเสี่ยงและแผนรับมือ |
| `08-project/traceability-matrix.md` | ความต้องการ → การออกแบบ → work package → กรณีทดสอบ |
| `08-project/glossary.md` | คำศัพท์ |
| `08-project/quality-gates.md` | ประตูของแต่ละช่วง การควบคุมการเปลี่ยนแปลง และการจัดการ configuration |

## Reference

| เอกสาร | เนื้อหา |
|---|---|
| `reference/poc-findings.md` | ข้อเท็จจริงเกี่ยวกับ CiRA CORE ที่ POC พิสูจน์แล้ว |

## รหัสที่ใช้อ้างอิง

| คำนำหน้า | ความหมาย | อยู่ใน |
|---|---|---|
| `BR-` | ความต้องการทางธุรกิจ | `brd.md` |
| `FR-P`, `FR-U`, `FR-H`, `FR-S`, `FR-G` | ความต้องการเชิงหน้าที่: pipeline, Updater, Hub, เครื่องหน้างาน, governance | `srs.md` |
| `NFR-` | ความต้องการที่ไม่ใช่หน้าที่ | `srs.md` |
| `UC-` | use case | `use-cases.md` |
| `US-` | user story | `user-stories.md` |
| `ADR-` | บันทึกการตัดสินใจ | `03-design/adr/` |
| `WP-` | work package | `project-plan.md` |
| `TC-` | กรณีทดสอบ | `test-cases.md` |
| `R-` | ความเสี่ยง | `risk-register.md` |
| `RH-` | รหัสเอกสาร | `00-document-control.md` |
| `G-` ตามด้วยเลข | ประตูของช่วง (ต่างจากเป้าหมาย G1 ถึง G6 ใน project brief) | `quality-gates.md` |
