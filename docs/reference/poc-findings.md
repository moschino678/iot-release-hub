# ข้อเท็จจริงจาก POC

| | |
|---|---|
| รหัสเอกสาร | RH-REF-001 |
| เจ้าของเอกสาร | Developer ของ platform |
| ผู้อนุมัติ | เจ้าของโครงการ |
| สถานะ | บันทึกผลทดสอบ (ไม่ใช่ร่าง) |
| ที่มา | `docs/poc-checklist.md` ใน repo `AmnadTaowsoam/CiRA_CORE_POC` ที่ tag `v0.1.6` |
| วันที่ทดสอบ | 2026-11-24 |
| เครื่อง | Windows 11 Pro 10.0.26300, NVIDIA RTX 4050 Laptop 6 GB, driver 592.00 |
| CiRA CORE | `1.9.4@260516` ติดตั้งที่ `C:\CiRA-CORE`, ROS Melodic, license แบบ Startup หมดอายุ 2026-12-27 |

เอกสารนี้สรุปเฉพาะสิ่งที่ทดสอบจริง ทุกข้อใช้กับ build `1.9.4@260516` บน Windows เว้นแต่ระบุไว้
เมื่อทดสอบเพิ่มในโครงการนี้ ให้เพิ่มในหัวข้อ 9 พร้อมวันที่ build และเครื่อง

## 1. โปรแกรมและเวอร์ชัน

| ข้อเท็จจริง | ผลต่อการออกแบบ |
|---|---|
| เลข build อ่านได้จาก `C:\CiRA-CORE\release_notes.txt` และมุมขวาบนของหน้าจอ ไฟล์ exe ไม่มี version resource | `cira_control.cira_core_build()` อ่านจากไฟล์นี้ |
| ตัว Windows เป็น `1.9.4@260516` ส่วน Docker ของผู้ผลิตเป็น `1.9.4@250903` | อ้างด้วยเลข build เต็ม (DC-6) |
| เปิดโปรแกรมด้วย `exec\ciracore.bat` ซึ่งเรียก `rosrun cira_core cira_core_run` ต้องมี roscore (`exec\roscore.bat`) ก่อน | autostart เปิด roscore ก่อน |
| ROS Melodic บน Windows ใช้ Python 2.7 ส่วนกล่อง Python+ รัน Python 3 แยก | Python ของ CiRA เป็น Python 3.10 ที่กำหนดเอง |

## 2. ไฟล์ flow

| ข้อเท็จจริง | ผลต่อการออกแบบ |
|---|---|
| เป็น JSON (UTF-8) ซ้อนสองชั้น: `{"scene_array": [{"name": "Main", "data": "<JSON string>"}]}` กราฟของ scene อยู่ใน string เดียว | `rhub flow` ต้องอ่าน JSON ซ้อน และ diff ใน PR เป็นบรรทัดเดียว (WP-13) |
| แต่ละกล่องมี `id`, `model.name`, `model.data`, `position` | ใช้ระบุชนิดกล่อง |
| แก้หนึ่งค่าแล้ว save: เปลี่ยนเฉพาะค่าที่แก้ ไม่มี id ตำแหน่ง หรือเวลาเปลี่ยนเอง | เก็บใน git ได้ |
| save ซ้ำโดยไม่แก้ ได้ไฟล์เดิมทุก byte | sha256 ของ flow มีความหมาย |

## 3. กล่อง Python+

| ข้อเท็จจริง | ผลต่อการออกแบบ |
|---|---|
| โค้ดฝังในไฟล์ flow ที่ `model.data.code` พร้อม `python_path`, `auto_start`, `not_use_image` | `rhub flow check` ตรวจว่าเป็น shim |
| ตอนรันไม่เขียนไฟล์ `.py` แต่เรียก `python.exe -c "<โค้ดผู้ใช้> + <template ของ CiRA>"` โค้ดผู้ใช้อยู่ก่อน template | ใช้ `cv2`, `np`, `rospy` ของ template ได้เฉพาะในฟังก์ชัน |
| หนึ่งกล่องคือหนึ่ง process เป็น ROS service ชนิด `cira_msgs/CiraFlowService2` | — |
| ชื่อ service (`PY...`) สุ่มใหม่ทุกครั้งที่เปิด | health check ใช้ไฟล์ heartbeat (ADR-0006) ระบบอื่นรับผลผ่าน MQTT หรือ REST |
| `python_path` เป็น absolute และบันทึกต่อกล่อง | installer เขียนใหม่ตอนติดตั้ง |
| แก้โค้ดใน package แล้วไม่ต้องปิด CiRA CORE แต่ต้อง Stop แล้ว Start กล่อง | Updater ปิดและเปิดทั้งโปรแกรม |
| `auto_start: true` ทำให้กล่องเริ่มเองเมื่อเปิด flow | flow ที่ deploy ต้องเปิดค่านี้ |
| ปิด CiRA CORE แล้ว process ของกล่องปิดตาม ไม่ค้าง (ทดสอบกับการปิดปกติที่ยืนยัน dialog) | ยังไม่ได้ทดสอบกับการบังคับปิด (WP-2) |
| Python ที่ไม่มี package ตาม `requirements.lock` ทำให้กล่องไม่ทำงาน ชุดขั้นต่ำที่ทดสอบ: numpy 1.23.5, opencv-python, pyyaml, ros_numpy | installer ตรวจ package ก่อนสลับ |

## 4. การเปิดจาก command line

| ข้อเท็จจริง | ผลต่อการออกแบบ |
|---|---|
| `C:\CiRA-CORE\exec\ciracore_launch.exe --file "<flow.npj>"` เปิดในโหมดรันเต็มจอ ไม่มีแถบเครื่องมือแก้ flow | FR-S1, FR-S2 |
| flow โหลดในราว 30 ถึง 45 วินาที (เครื่องที่มีระบบแอนติไวรัสองค์กรสแกน `setup.bat` อาจใช้เวลารวมถึง ~160 วินาที) | เวลาหมดของ health check ตั้งไว้ 240 วินาที |
| สลับ junction `current` ระหว่างโปรแกรมเปิดอยู่ โปรแกรมยังรันรุ่นเดิม ปิดแล้วเปิดด้วยคำสั่งเดิมได้รุ่นใหม่ | Updater มีขั้น stop และ start |
| **การปิดหน้าต่างมี dialog "Do you want to close window?"** | ใช้ `taskkill` ปิด process และ fallback `/F /T` ใน `cira_control.stop()` |
| Ubuntu: `rosrun cira_core cira_core_run _file:=<flow>` และ `QT_QPA_PLATFORM=offscreen` ถ้าไม่มีจอ | สำหรับ WP-15 |

## 5. Headless และ Docker

| ข้อเท็จจริง | ผลต่อการออกแบบ |
|---|---|
| Windows: flow ที่มีแต่ Python+ รันแบบ `offscreen` ได้ | — |
| **Windows: flow ที่มี DeepDetect ล่มทันทีที่โหลด model ทั้ง `offscreen` และ `minimal`** (0xC0000005) | เครื่องหน้างานและเครื่อง build ต้องมี session ที่มี desktop (C7) |
| Windows: ระบบทำงานต่อได้ขณะหน้าจอล็อก | ล็อกหน้าจอได้ |
| Linux (Docker ของผู้ผลิต และตัวติดตั้ง Ubuntu 24.04 ใน container): DeepDetect รันแบบ offscreen ได้พร้อม GPU ชุดภาพมาตรฐานผ่าน 30/30 | ทางเลือกในอนาคตสำหรับเครื่อง build (ADR-0009) |
| Docker ของผู้ผลิตต้อง build เอง image 16 GB การ build พึ่งแหล่งภายนอกที่ล่มได้ และสคริปต์ติดตั้งไม่รายงาน error | ถ้าใช้ ต้อง build ครั้งเดียวแล้วเก็บ image เอง |
| container ที่ยังไม่ activate ใช้ license แบบ Education อัตโนมัติ | ต้องถามผู้ผลิตก่อนใช้งานจริง (พักไว้ตาม C4) |
| โหมด VNC ไม่มีรหัสผ่าน และ CiRA CORE ล่มหลัง client ตัดการเชื่อมต่อ | ไม่ใช้ VNC กับเครื่องที่ต้องรันตลอด |
| model ที่เทรนบน Windows build `260516` ใช้กับ Docker build `250903` ได้ | — |

## 6. Model

| ข้อเท็จจริง | ผลต่อการออกแบบ |
|---|---|
| DeepTrain มีสองตระกูล: Darknet (V4-tiny, V5-tiny, V5, V8-s, V8-m, Fastest) และ Ultralytics (yolo11) | — |
| label: `.gt` เป็น JSON list ของ `{filename, obj_array:[{bbox:"x,y,w,h", label, label_index}]}` โดย `label_index` เริ่มที่ 1 | `rhub dataset add` ตรวจรูปแบบ |
| `*.coco.json` ต้องใช้ `image_id` และ `category_id` เริ่มที่ 0 ไม่ใช่ 1 ตามมาตรฐาน | ตรวจและเตือน |
| Generate สร้าง `data_gen/` มี `obj.data`, `obj.names`, `train.cfg`, `test.cfg`, `classes.data`, `version`, `img/` และเพิ่มภาพ 80 เป็น 879 | แหล่งของหลักฐานการเทรน (FR-G5) |
| เทรนด้วย darknet จนกด Stop checkpoint ที่ `backup/train_last.weights` | เทรนซ้ำให้ได้ไฟล์เดิมไม่ได้ |
| Export ได้โฟลเดอร์สามไฟล์: `test.cfg`, `train.weights`, `obj.names` | หน่วยของ model store |
| **`train.weights` ใช้นอก CiRA CORE ไม่ได้** (OpenCV DNN ให้ผล NaN) ไม่ได้พยายามถอดการป้องกัน | ทดสอบ model ผ่าน CiRA CORE เท่านั้น (DC-5) |
| กล่อง DeepDetect เก็บ `map_det_cfgs[].config_path` เป็นโฟลเดอร์ของ model แบบ absolute | installer เขียนใหม่ให้ชี้ `<root>/current/models/` |
| **ถ้า `config_path` ชี้โฟลเดอร์ที่ไม่มี CiRA CORE แสดง dialog ที่ต้องมีคนกด OK** | installer ตรวจก่อนสลับ และ health check มีเวลาหมด (R-9) |
| แถบบนแสดง `AI Model : n/8` | อาจจำกัดจำนวน model (R-18) |
| yolo11: ต้องใช้ `ultralytics` ไม่เกิน 8.3.192 เทรนได้ แต่ **Export ใน DeepTrain ล้ม** | ใช้ตระกูล Darknet (R-17) |

## 7. การทดสอบ model

| ข้อเท็จจริง | ผลต่อการออกแบบ |
|---|---|
| flow `golden_detect` = RosServer (service `golden_detect`) → DeepDetect → RosResponse | flow ทดสอบของ application |
| service ชนิด `cira_msgs/CiraFlowService` รับ `CompressedImage` (jpeg) ตอบ `{"payload": {"DeepDetect": {"counts": {...}, "objects": [...]}}}` | `rhub golden eval` |
| class ที่นับได้ 0 ไม่อยู่ใน `counts` | ตัวเทียบผลต้องถือว่าไม่มีเท่ากับ 0 |
| ชุดภาพสังเคราะห์ 30 ภาพผ่าน 30/30 ราว 0.1 วินาทีต่อภาพ และ exit 1 เมื่อผลไม่ตรง | กลไกใช้ได้ คุณภาพของ model จริงยังไม่ได้พิสูจน์ (R-13) |
| API Server ของผู้ผลิต (Flask ในกล่อง Python+ พอร์ต 8082) ทำให้เรียกผ่าน HTTP ได้โดยไม่ต้องมี ROS ได้ 30/30 | ทางเลือกของ client แต่ไม่มีการยืนยันตัวตนและฟังที่ `0.0.0.0` |
| บน Git Bash ชื่อ service ที่ขึ้นต้นด้วย `/` ถูกแปลงเป็น path | ใส่ชื่อโดยไม่มี `/` นำหน้า |

## 8. การติดตั้ง อัปเกรด และย้อนกลับ

| ข้อเท็จจริง | ผลต่อการออกแบบ |
|---|---|
| `install.py` ติดตั้ง bundle สร้าง `releases/<ver>`, junction `current`, `state.json` และติดตั้ง wheel ได้ | ย้ายมาเป็น `site/install.py` |
| ติดตั้งทับขณะ CiRA CORE เปิดอยู่: heartbeat รายงาน `release` ใหม่ แต่ `package` เก่า และ `restart_required: true` | สถานะ `restart_required` |
| `rollback.py` กลับรุ่นก่อนหน้าได้ และติดตั้ง wheel เดิมกลับ | — |
| bundle ที่ถูกแก้หนึ่ง byte ถูกปฏิเสธทั้งที่ระดับไฟล์ bundle และระดับไฟล์ภายใน โดย `current` ไม่เปลี่ยน | FR-U7 |
| ขั้นที่อาจล้มทำก่อนสลับ `current` | NFR-4 |
| heartbeat หา `<root>` ได้จากไฟล์ pointer ใน `sys.prefix` เมื่อไม่มี env | ไม่ต้องตั้ง env ของระบบ |
| `restart_required` เทียบ string ตรง ๆ เวอร์ชันแบบ pre-release ทำให้ผิด | ใช้เลขแบบ `X.Y.Z` เท่านั้น |
| build bundle จาก working tree ที่ไม่สะอาดทำให้ `git_commit` ไม่ตรงกับเนื้อหา | ปฏิเสธ tree ที่ไม่สะอาด (FR-P4) |
| self-hosted runner บนเครื่อง dev กลับมาเองหลังรีสตาร์ทเมื่อ sign in แต่ roscore ไม่เปิดเอง | เครื่อง build ต้องตั้งให้เปิด roscore |
| test หนึ่งข้อของ `set_python_path` ผ่านบน Windows แต่ล้มบน Linux เพราะ `Path(...).as_posix()` | แก้ใน WP-0 (dev guide หัวข้อ 3) |

## 9. สิ่งที่ POC ไม่ได้ทดสอบ

| เรื่อง | จะทดสอบใน |
|---|---|
| ปิดและเปิด CiRA CORE จากสคริปต์โดยไม่มีคนกด | WP-2 |
| การบังคับปิด process แล้ว process ของกล่อง Python+ ค้างหรือไม่ | WP-2 |
| มากกว่าหนึ่งเครื่อง | WP-8 |
| การขัดจังหวะระหว่างติดตั้ง (ไฟดับ ปิด process) | WP-3, WP-8 |
| Release Store บนโฟลเดอร์แชร์จริงและสิทธิ์แบบสร้างได้แก้ไม่ได้ | WP-1, WP-3 |
| pipeline บน GitHub Actions แบบครบวงจร (staging → pilot → production) | WP-6 |
| DeepTrain คัดลอกภาพโดยไม่แก้ไฟล์หรือไม่ | WP-19 |
| เครื่อง Ubuntu จริงที่มี desktop และ Jetson | WP-15 |
| ชุดภาพมาตรฐานจากงานจริง | WP-16 |
| license ทุกประเด็น | พักไว้ (C4) |

## 10. ผลทดสอบเพิ่มเติมของโครงการนี้

| วันที่ | CiRA CORE build | เครื่อง | เรื่อง | ผล | WP |
|---|---|---|---|---|---|
| 2026-12-09 | `1.9.4@260516` | Windows 11 (`BTG\PuttipongSr`) | เปิด `rosmaster` โดยตรง + `ciracore_launch.exe` และวัดเวลาเขียน `heartbeat.json` | สำเร็จใน `157.5s` (ปรับ `health_timeout` เป็น `240s`) | WP-2 |

## ประวัติการแก้ไข

| รุ่น | วันที่ | ผู้แก้ | การเปลี่ยนแปลง |
|---|---|---|---|
| 0.1 | 2026-11-24 | Claude ตามข้อมูลและการตัดสินใจของเจ้าของโครงการ | รุ่นแรก |
