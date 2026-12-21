# ADR-0009: ทดสอบ model ผ่าน CiRA CORE บนเครื่อง build ที่เป็น Windows

| | |
|---|---|
| สถานะ | เสนอ |
| วันที่ | 2026-11-24 |

## บริบท

POC พบว่าไฟล์ model ที่ export จาก DeepTrain ใช้นอก CiRA CORE ไม่ได้ และบน Windows กล่อง DeepDetect รันแบบไม่มีจอไม่ได้ ส่วนบน Docker ของ Linux รันได้แต่ container ที่ไม่ได้ activate ใช้ license แบบ Education

## การตัดสินใจ

ขั้นทดสอบ model ของ pipeline รันบนเครื่อง build ที่เป็น Windows มี CiRA CORE build เดียวกับหน้างาน และมีผู้ใช้ sign in ค้างไว้ agent รันใน session นั้น

## ทางเลือกที่ไม่เลือก

| ทางเลือก | เหตุผลที่ไม่เลือก |
|---|---|
| Docker บน Linux แบบ offscreen | ทำซ้ำได้ดีกว่า แต่ติดเรื่อง license ใน container ซึ่งอยู่นอกขอบเขต และ build ของ Docker ต่างจาก Windows |
| ประเมินนอก CiRA CORE | ทำไม่ได้ เพราะไฟล์ model ถูกเข้ารหัส |

## ผลที่ตามมา

- สภาพแวดล้อมทดสอบตรงกับหน้างาน
- เครื่อง build เป็นจุดเดียวที่ล้มแล้วออกรุ่นไม่ได้ และขึ้นกับ license ของเครื่องนั้น
- ทบทวนเมื่อเรื่อง license ใน container ชัดเจน
