# Architecture Decision Records

| ADR | เรื่อง | สถานะ |
|---|---|---|
| [ADR-0001](0001-pull-no-agent.md) | เครื่องหน้างานดึงเอง ไม่มี agent | ยืนยันแล้ว |
| [ADR-0002](0002-manual-trigger.md) | คนกดอัปเดต ไม่ auto deploy | ยืนยันแล้ว |
| [ADR-0003](0003-release-store-file-share.md) | Release Store เป็นโฟลเดอร์แชร์ภายใน | เสนอ รอยืนยันกับฝ่าย IT |
| [ADR-0004](0004-approval-in-pipeline.md) | การอนุมัติอยู่ใน pipeline Hub อ่านอย่างเดียว | ยืนยันแล้ว |
| [ADR-0005](0005-updater-local-web-ui.md) | Updater เป็นหน้าเว็บในเครื่อง | เสนอ |
| [ADR-0006](0006-heartbeat-file.md) | Health check ด้วยไฟล์ heartbeat | เสนอ |
| [ADR-0007](0007-hub-ingests-report-files.md) | Hub รับข้อมูลด้วยการอ่านไฟล์รายงาน | เสนอ |
| [ADR-0008](0008-platform-and-application-repos.md) | แยก platform กับ application เป็นคนละ repo | เสนอ รอเจ้าของโครงการยืนยัน |
| [ADR-0009](0009-model-test-on-windows-build-machine.md) | ทดสอบ model ผ่าน CiRA CORE บนเครื่อง build ที่เป็น Windows | เสนอ |
| [ADR-0010](0010-governance-in-git.md) | กำกับดูแล model และ dataset ด้วยทะเบียนใน git และ sha256 | ยืนยันแล้ว |

เพิ่ม ADR ใหม่เมื่อมีการตัดสินใจที่เปลี่ยนโครงสร้าง รูปแบบไฟล์ หรือขอบเขตความเชื่อถือ ใช้เลขถัดไป ห้ามแก้ ADR ที่ยืนยันแล้ว ให้เขียนฉบับใหม่ที่แทนที่
