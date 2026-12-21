# Traceability Matrix

| | |
|---|---|
| รหัสเอกสาร | RH-PRJ-003 |
| เจ้าของเอกสาร | Developer ของ platform |
| ผู้อนุมัติ | เจ้าของโครงการ |
| สถานะ | ร่าง |
| รุ่นเอกสาร | 0.1 (2026-11-24) |

สร้างจาก `tools/gen_traceability.py` ห้ามแก้ไฟล์นี้ด้วยมือ `tools/check_docs.py` ตรวจว่าทุกความต้องการมีครบทุกคอลัมน์

เอกสารออกแบบอยู่ใต้ `docs/03-design/` ยกเว้น `dev-guide.md` ซึ่งอยู่ใต้ `docs/04-development/`

## Functional requirements

| ความต้องการ | สรุป | มาจาก | User story | การออกแบบ | Work package | กรณีทดสอบ |
|---|---|---|---|---|---|---|
| FR-P1 | ทุก PR ต้องผ่าน lint, unit test และการตรวจ flow ตามกติกา ก่อน merge... | BR-1 | US-A1 | detailed-design-pipeline.md | WP-1, WP-6 | TC-P01, TC-P02 |
| FR-P2 | tag `v<version>` ต้องตรงกับเวอร์ชันที่ประกาศใน application ไม่เช่นน... | BR-1 | US-A2 | detailed-design-pipeline.md | WP-6 | TC-P03 |
| FR-P3 | ก่อนสร้าง bundle ต้องรันชุดภาพมาตรฐานผ่าน CiRA CORE และหยุดถ้าต่ำกว... | BR-8 | US-A3 | detailed-design-pipeline.md | WP-2, WP-6 | TC-P04, TC-P05, TC-P06 |
| FR-P4 | bundle ต้องมี manifest ที่มี sha256 ของทุกไฟล์, git commit และ buil... | BR-1, BR-10 | US-A2 | detailed-design-pipeline.md | WP-1 | TC-P07, TC-P08, TC-P09, TC-P10 |
| FR-P5 | วาง bundle ลง Release Store โดยไม่เขียนทับเวอร์ชันที่มีอยู่ | BR-1 | US-A2 | detailed-design-pipeline.md | WP-1 | TC-P11 |
| FR-P6 | ประกาศรุ่นให้ channel ได้เมื่อมีผู้อนุมัติของ channel นั้นอนุมัติแล... | BR-3 | US-A4 | detailed-design-pipeline.md | WP-1, WP-6 | TC-P12, TC-P13, TC-P14 |
| FR-P7 | ย้อนรุ่นของ channel ไปเวอร์ชันที่ระบุได้ด้วยการสั่ง pipeline ครั้งเ... | BR-5 | US-A5 | detailed-design-pipeline.md | WP-1, WP-6 | TC-P15, TC-P16, TC-P17, TC-U22 |
| FR-P8 | เซ็น bundle และไฟล์ channel ด้วย digital signature | BR-9 | US-A6 | detailed-design-pipeline.md | WP-11 | TC-P18 |
| FR-U1 | เปิดจาก shortcut บน desktop โดยไม่ต้องใช้ command line | BR-4 | US-B1, US-C2 | detailed-design-updater.md | WP-4, WP-5 | TC-U01, TC-S04, TC-N15 |
| FR-U2 | แสดงรุ่นที่ติดตั้งอยู่ และรุ่นที่ channel ของจุดนี้ประกาศ | BR-2, BR-4 | US-B1 | detailed-design-updater.md | WP-3, WP-4 | TC-U02, TC-U03, TC-U04, TC-U22 |
| FR-U3 | ติดตั้งได้เฉพาะรุ่นที่ channel ประกาศ ผู้ใช้เลือกรุ่นอื่นเองไม่ได้ | BR-3 | US-B2 | detailed-design-updater.md | WP-3 | TC-U05 |
| FR-U4 | ก่อนติดตั้งต้องแสดงรุ่นต้นทางและปลายทาง ผู้อนุมัติ และเวลาที่ระบบจะ... | BR-4, BR-6 | US-B2 | detailed-design-updater.md | WP-4 | TC-U06, TC-N10 |
| FR-U5 | เมื่อกดแล้ว ดาวน์โหลด ตรวจ sha256 ติดตั้ง และเปิด CiRA CORE ใหม่ โด... | BR-4 | US-B2 | detailed-design-updater.md | WP-2, WP-3 | TC-U07 |
| FR-U6 | หลังติดตั้งต้องตรวจว่า CiRA CORE รันรุ่นใหม่จริงภายในเวลาที่กำหนด | BR-1 | US-B2 | detailed-design-updater.md | WP-2, WP-3 | TC-U07, TC-U12 |
| FR-U7 | ถ้าขั้นใดล้มเหลว กลับไปรุ่นเดิมเอง และแสดงว่าเกิดอะไร เครื่องอยู่ใน... | BR-5 | US-B3 | detailed-design-updater.md | WP-0, WP-3 | TC-U08, TC-U09, TC-U10, TC-U11, TC-U12, TC-U13, TC-N11 |
| FR-U8 | มีคำสั่งกลับไปรุ่นก่อนหน้า พร้อมหน้าจอยืนยัน | BR-5 | US-B4 | detailed-design-updater.md | WP-0, WP-3, WP-4 | TC-U14, TC-U15 |
| FR-U9 | ติดตั้งจากไฟล์ bundle ในสื่อบันทึกได้ | BR-4 | US-B5 | detailed-design-updater.md | WP-3, WP-4 | TC-U16, TC-U17, TC-U18 |
| FR-U10 | บันทึกทุกการกระทำ (ผู้ใช้ Windows, เวลา, รุ่นต้นทางและปลายทาง, ผล, ... | BR-2, BR-10 | US-B6 | detailed-design-updater.md | WP-3 | TC-U19, TC-U20 |
| FR-U11 | ไม่มี process ที่รันค้างหลังปิดหน้าต่าง | BR-6, BR-9 | US-B7 | detailed-design-updater.md | WP-4 | TC-U21, TC-N09 |
| FR-U12 | ตรวจ signature ของ bundle และไฟล์ channel ก่อนติดตั้ง | BR-9 | US-A6 | detailed-design-updater.md | WP-11 | TC-P18 |
| FR-H1 | แสดงทุกจุดติดตั้งพร้อมรุ่นปัจจุบัน รุ่นที่ channel ประกาศ และเวลาที... | BR-2 | US-D1 | detailed-design-hub.md | WP-7, WP-9, WP-10 | TC-H01, TC-H03, TC-H10 |
| FR-H2 | แยกสถานะของจุดติดตั้ง: ตรงรุ่น, มีรุ่นใหม่, รอเปิดใหม่, ล้มเหลว, ไม... | BR-2 | US-D1 | detailed-design-hub.md | WP-7 | TC-H02 |
| FR-H3 | แสดงประวัติการติดตั้งและย้อนกลับของแต่ละจุด | BR-10 | US-D2 | detailed-design-hub.md | WP-9, WP-10 | TC-H04 |
| FR-H4 | แสดงรายการ release พร้อมจำนวนจุดที่ใช้ ผลชุดภาพมาตรฐาน และลิงก์ไป p... | BR-2, BR-8 | US-D2 | detailed-design-hub.md | WP-9, WP-10 | TC-H05 |
| FR-H5 | แจ้งเตือนเมื่อจุดใดค้างรุ่นเก่าเกินจำนวนวันที่กำหนด หรือไม่รายงานเก... | BR-2 | US-D3 | detailed-design-hub.md | WP-14 | TC-H09 |
| FR-H6 | Hub ไม่มีการกระทำที่เปลี่ยนสถานะของระบบ | BR-3 | US-D2 | detailed-design-hub.md | WP-9 | TC-H06 |
| FR-S1 | หลัง sign in เปิด roscore และ CiRA CORE พร้อม flow ของรุ่นปัจจุบันเอง | BR-4 | US-C1, US-C2 | detailed-design-updater.md §5 | WP-5 | TC-S01, TC-S04 |
| FR-S2 | CiRA CORE เปิดในโหมดรัน ไม่มีแถบเครื่องมือแก้ flow | BR-1 | US-C1 | detailed-design-updater.md §5 | WP-5 | TC-S02 |
| FR-S3 | flow เขียนสถานะรุ่น (heartbeat) ลงไฟล์ในเครื่องเป็นระยะ | BR-2 | US-C1 | detailed-design-updater.md §5 | WP-2 | TC-S03 |
| FR-S4 | ตรวจจับไฟล์ใน release ที่ถูกแก้ที่หน้างาน โดยเทียบ sha256 กับ manifest | BR-1 | US-C3 | detailed-design-updater.md §5 | WP-12 | TC-S05 |
| FR-G1 | dataset ทุกเวอร์ชันแก้ไม่ได้ และมี manifest พร้อม sha256 ของทุกไฟล์ | BR-7 | US-E1 | ai-governance.md | WP-18 | TC-G01, TC-G02, TC-G04 |
| FR-G2 | ทะเบียน dataset อยู่ใน git และเพิ่มเวอร์ชันผ่าน PR | BR-7, BR-10 | US-E1 | ai-governance.md | WP-18 | TC-G01 |
| FR-G3 | ปฏิเสธการลงทะเบียน dataset สำหรับเทรนที่มีภาพซ้ำกับชุดภาพมาตรฐาน | BR-8 | US-E1 | ai-governance.md | WP-18 | TC-G03 |
| FR-G4 | model ทุกเวอร์ชันมี model card ที่อ้าง dataset version ด้วย sha256 | BR-7 | US-E2 | ai-governance.md | WP-19 | TC-G05 |
| FR-G5 | หลักฐานการเทรนเก็บจากไฟล์ของ DeepTrain โดยเครื่องมือ | BR-7 | US-E2 | ai-governance.md | WP-19 | TC-G05, TC-G06 |
| FR-G6 | pipeline ปฏิเสธ release ที่อ้าง model ซึ่ง model card ไม่ครบ หรือสถ... | BR-7 | US-E3 | ai-governance.md | WP-20 | TC-G07, TC-G08 |
| FR-G7 | เกณฑ์ผ่านของชุดภาพมาตรฐานกำหนดราย class และขึ้นกับระดับความเสี่ยงขอ... | BR-8 | US-E3 | ai-governance.md | WP-20 | TC-G09 |
| FR-G8 | pipeline ปฏิเสธ model ที่ผู้อนุมัติเป็นคนเดียวกับผู้เทรน | BR-7 | US-E3 | ai-governance.md | WP-20 | TC-G10 |
| FR-G9 | จากจุดติดตั้งไล่ย้อนถึง release, model, dataset, ผู้เทรน และผู้อนุม... | BR-7 | US-E4 | ai-governance.md | WP-21 | TC-G11 |
| FR-G10 | เก็บสถิติการใช้งานของ model จากหน้างานกลับมาที่ส่วนกลาง | BR-7 | US-E5 | ai-governance.md | WP-22 | TC-G12 |

## Non-functional requirements

| ความต้องการ | สรุป | การออกแบบ | Work package | กรณีทดสอบ |
|---|---|---|---|---|
| NFR-1 | ไม่เปิด port ขาเข้าบนเครื่องหน้างานเพิ่มจากที่มีอยู่ | security.md | WP-4, WP-5 | TC-N01 |
| NFR-2 | เครื่องหน้างานมีสิทธิ์อ่านอย่างเดียวต่อ Release Store ยกเว้นโฟลเดอร... | data-design.md §3 | WP-1 | TC-N02 |
| NFR-3 | ไม่มีรหัสผ่าน token หรือ license key ใน repo หรือใน bundle | security.md | WP-0 | TC-N03 |
| NFR-4 | การติดตั้งที่ถูกขัดจังหวะ ณ ขั้นใดก็ตาม ต้องไม่ทิ้งเครื่องในสถานะที... | detailed-design-updater.md §4.3 | WP-0, WP-3 | TC-U23, TC-U24 |
| NFR-5 | Updater และสคริปต์ติดตั้งใช้ Python standard library เท่านั้น | dev-guide.md §1 | WP-0 | TC-N04 |
| NFR-6 | เก็บ release ย้อนหลังบนเครื่องอย่างน้อย 3 รุ่น | detailed-design-updater.md §2 | WP-0 | TC-N05 |
| NFR-7 | ข้อความบนหน้าจอ Updater เป็นภาษาไทย ไม่มีศัพท์ของ developer ตามรายก... | ui/design-system.md | WP-4 | TC-U13, TC-N06, TC-N15 |
| NFR-8 | เป้ากดบน Updater สูงไม่ต่ำกว่า 44 px ใช้ได้ทั้งจอสัมผัสและเมาส์ | ui/design-system.md | WP-4 | TC-N07 |
| NFR-9 | Hub ล่มแล้วการอัปเดตที่หน้างานยังทำได้ | architecture.md §8 | WP-9 | TC-H08 |
| NFR-10 | ตั้งแต่กดจนกลับมาใช้งานได้ ไม่เกิน 10 นาทีที่ bundle ขนาด 100 MB บน... | detailed-design-updater.md §4.2 | WP-8 | TC-U07 |
| NFR-11 | รายงานและ log ของการติดตั้งเก็บไว้อย่างน้อย 2 ปี และแก้ไขย้อนหลังไม... | data-design.md §3, §6 | WP-1, WP-3 | TC-N02 |
| NFR-12 | ข้อความมีคอนทราสต์อย่างน้อย 4.5:1 ทุก control ใช้คีย์บอร์ดได้ สถานะ... | ui/frontend-spec.md §3 | WP-4, WP-10 | TC-N08 |
| NFR-13 | โค้ดของการติดตั้ง การตรวจ และการย้อนกลับ มี unit test ครอบคลุมทุกเส... | dev-guide.md §6 | WP-0, WP-3 | TC-N14 |
| NFR-14 | Updater ของรุ่นเก่าต้องอ่านไฟล์ channel ของรุ่นใหม่ได้ ตราบที่เลข `... | data-design.md §2 | WP-1, WP-3 | TC-N12 |
| NFR-15 | สร้าง Hub ใหม่จากศูนย์ได้จากข้อมูลใน Release Store และ git เท่านั้น | detailed-design-hub.md §2 | WP-9 | TC-H07 |
| NFR-16 | รองรับอย่างน้อย 50 จุดติดตั้งและ 5 application โดยไม่เปลี่ยนสถาปัตย... | architecture.md §8 | WP-9 | TC-N13 |

## Business requirements

| ความต้องการทางธุรกิจ | สรุป | ความต้องการของซอฟต์แวร์ |
|---|---|---|
| BR-1 | งาน CiRA CORE ทุกชิ้นที่ใช้ในการผลิตต้องมาจากต้นฉบับที่ควบคุมเวอร์ชัน | FR-P1, FR-P2, FR-P4, FR-P5, FR-U6, FR-S2, FR-S4 |
| BR-2 | ต้องรู้ได้ทันทีว่าแต่ละจุดติดตั้งใช้รุ่นใด | FR-U2, FR-U10, FR-H1, FR-H2, FR-H4, FR-H5, FR-S3 |
| BR-3 | การนำรุ่นใหม่ไปใช้ต้องผ่านการอนุมัติ | FR-P6, FR-U3, FR-H6 |
| BR-4 | พนักงานหน้างานอัปเดตได้เองโดยไม่ต้องมี developer | FR-U1, FR-U2, FR-U4, FR-U5, FR-U9, FR-S1 |
| BR-5 | ย้อนกลับไปรุ่นก่อนหน้าได้เร็ว | FR-P7, FR-U7, FR-U8 |
| BR-6 | การอัปเดตต้องไม่เกิดขึ้นเองระหว่างการผลิต | FR-U4, FR-U11 |
| BR-7 | model ที่ใช้งานต้องตามรอยถึง dataset ผลทดสอบ และผู้อนุมัติ | FR-G1, FR-G2, FR-G4, FR-G5, FR-G6, FR-G8, FR-G9, FR-G10 |
| BR-8 | model ที่ด้อยกว่ารุ่นที่ใช้อยู่ต้องไม่ถูกนำไปใช้ | FR-P3, FR-H4, FR-G3, FR-G7 |
| BR-9 | ระบบต้องไม่เพิ่มช่องทางเชื่อมต่อเข้าเครื่องผลิต | FR-P8, FR-U11, FR-U12 |
| BR-10 | ต้องมีบันทึกว่าใครทำอะไรเมื่อไรตลอดเส้นทาง | FR-P4, FR-U10, FR-H3, FR-G2 |
