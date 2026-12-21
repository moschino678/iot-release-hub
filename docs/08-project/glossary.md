# Glossary

| | |
|---|---|
| รหัสเอกสาร | RH-PRJ-004 |
| เจ้าของเอกสาร | Developer ของ platform |
| ผู้อนุมัติ | เจ้าของโครงการ |
| สถานะ | ร่าง |
| รุ่นเอกสาร | 0.1 (2026-11-24) |

## ศัพท์ของระบบนี้

| คำ | ความหมาย |
|---|---|
| Application | งานหนึ่งงานที่พัฒนาบน CiRA CORE: flow, โค้ด Python, รายการ model และค่าของจุดติดตั้ง อยู่ใน repo ของตัวเอง |
| Platform | repo นี้: เครื่องมือ `rhub`, Updater, template ของ pipeline และ Hub ที่ทุก application ใช้ร่วมกัน |
| Release | application หนึ่งเวอร์ชันที่ผ่าน pipeline แล้ว มีหนึ่ง bundle |
| Bundle | ไฟล์ `<app>-<version>.tar.gz` ที่บรรจุทุกอย่างของ release พร้อม manifest |
| Manifest | ไฟล์ `manifest.json` ใน bundle: เวอร์ชัน, git commit, build ของ CiRA CORE ที่รองรับ, รายการ model และ sha256 ของทุกไฟล์ |
| Release Store | โฟลเดอร์แชร์ภายในที่เก็บ bundle, ไฟล์ channel และรายงาน เป็นตัวกลางเดียวระหว่าง pipeline กับเครื่องหน้างาน |
| Channel | กลุ่มของจุดติดตั้งที่รับรุ่นพร้อมกัน: `staging`, `pilot`, `production` |
| ไฟล์ channel | ไฟล์ JSON ที่ pipeline เขียนเพื่อประกาศว่า channel นั้นควรใช้รุ่นใด |
| ประกาศรุ่น | การเขียนไฟล์ channel หลังมีผู้อนุมัติ ไม่ใช่การติดตั้ง |
| ย้อนรุ่นของกลุ่ม | การเขียนไฟล์ channel กลับเป็นรุ่นก่อนหน้า |
| จุดติดตั้ง (site) | เครื่องหน้างานหนึ่งเครื่องที่รัน application มีชื่อไม่ซ้ำ |
| Updater | โปรแกรมบนเครื่องหน้างานที่ติดตั้งรุ่นที่ channel ประกาศเมื่อมีคนกด |
| Installer | ส่วนของ Updater ที่ตรวจ bundle แตกไฟล์ และสลับรุ่น (`install.py`) |
| `<root>` | โฟลเดอร์ของระบบบนเครื่องหน้างาน ค่าเริ่มต้น `C:\release-hub` |
| `current` | junction ใน `<root>` ที่ชี้ไป release ที่ใช้อยู่ |
| Heartbeat | ไฟล์ `heartbeat.json` ที่ flow เขียนเป็นระยะ บอกรุ่นที่กำลังรันจริง |
| รายงาน (report) | ไฟล์ JSON ที่ Updater เขียนลง store หนึ่งไฟล์ต่อการกระทำ |
| Hub | บริการและหน้าจอดูอย่างเดียวที่รวมรายงานและทะเบียน |
| `fleet.html` | รายงานรุ่นแบบหน้าเดียวของระยะที่ 1 สร้างด้วย `rhub fleet report` |
| สถานะของจุดติดตั้ง | `current` ตรงรุ่น, `update_available` มีรุ่นใหม่, `restart_required` รอเปิดใหม่, `failed` ล้มเหลว, `silent` ไม่รายงาน |
| Shim | โค้ดไม่กี่บรรทัดที่อนุญาตในกล่อง Python+ ซึ่งเรียก handler ใน package ของ application |
| ชุดภาพมาตรฐาน (golden set) | ชุดภาพพร้อมผลที่ถูกต้อง ใช้ทดสอบ model ก่อนสร้าง release ไม่ใช้เทรน |
| Model store | ที่เก็บไฟล์ model ที่ export จาก DeepTrain อ้างด้วย sha256 |
| Dataset store | ที่เก็บ dataset แบบเวอร์ชันที่แก้ไม่ได้ |
| Model card | ไฟล์ JSON ต่อ model version: ที่มาของข้อมูลเทรน การตั้งค่า ผลทดสอบ ผู้เทรน ผู้อนุมัติ และสถานะ |
| เครื่อง build | เครื่อง Windows ที่มี CiRA CORE ใช้รันชุดภาพมาตรฐานและสร้าง bundle ใน pipeline |
| Drift | ไฟล์ใน release บนเครื่องหน้างานที่ต่างจาก manifest เพราะถูกแก้ที่หน้างาน |

## ศัพท์ของ CiRA CORE

| คำ | ความหมาย |
|---|---|
| CiRA CORE | โปรแกรม low-code สำหรับงาน AI และ IoT ที่สร้างบน ROS |
| Flow | แผนภาพการทำงานที่สร้างด้วยการต่อกล่อง เก็บเป็นไฟล์ `.npj` หรือ `.flow` |
| กล่อง (node) | หน่วยการทำงานหนึ่งหน่วยใน flow |
| Python+ | กล่องที่รันโค้ด Python ของผู้ใช้ใน process แยก |
| DeepTrain | กล่องสำหรับเทรน model |
| DeepDetect | กล่องสำหรับใช้ model ตรวจจับวัตถุ |
| Build | รุ่นของ CiRA CORE ที่ระบุด้วยเลขเต็ม เช่น `1.9.4@260516` |
| roscore | บริการกลางของ ROS ที่ต้องเปิดก่อน CiRA CORE |

## ศัพท์ทั่วไป

| คำ | ความหมาย |
|---|---|
| SDLC | Software Development Life Cycle |
| BRD, SRS | Business Requirements Document, Software Requirements Specification |
| ADR | Architecture Decision Record |
| CI/CD | Continuous Integration / Continuous Delivery |
| sha256 | ค่าที่คำนวณจากเนื้อหาของไฟล์ ใช้ตรวจว่าไฟล์ไม่ถูกแก้ |
| Junction | ลิงก์ระดับโฟลเดอร์ของ Windows ที่สร้างได้โดยไม่ต้องมีสิทธิ์ผู้ดูแล |
| Atomic write | การเขียนไฟล์ชั่วคราวแล้วเปลี่ยนชื่อ เพื่อไม่ให้มีไฟล์ครึ่งทาง |
| PDPA | พระราชบัญญัติคุ้มครองข้อมูลส่วนบุคคล |
| RACI | Responsible, Accountable, Consulted, Informed |

## ประวัติการแก้ไข

| รุ่น | วันที่ | ผู้แก้ | การเปลี่ยนแปลง |
|---|---|---|---|
| 0.1 | 2026-11-24 | Claude ตามข้อมูลและการตัดสินใจของเจ้าของโครงการ | รุ่นแรก |
