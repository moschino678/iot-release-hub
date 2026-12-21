# คู่มือการใช้งานรายบทบาท และ Go-Live Checklist

คู่มือฉบับย่อสำหรับใช้งานจริงในโรงงาน และรายการตรวจสอบก่อนเปิดใช้งานระบบ IoT Release Hub เต็มรูปแบบ

---

## 1. คู่มือพนักงานหน้างาน (Site Operator)

1. **เปิดหน้าจออัปเดต**: ดับเบิลคลิกไอคอน **"อัปเดต CiRA"** บนหน้า Desktop
2. **ดูสถานะเครื่อง**:
   - **ใช้รุ่นล่าสุดแล้ว**: ไม่ต้องทำอะไร ปิดหน้าต่างได้ทันที
   - **มีรุ่นใหม่พร้อมอัปเดต**: อ่านหมายเหตุจากทีมพัฒนา เลือกช่วงเวลาที่หยุดสายพานได้ แล้วกดปุ่ม **"อัปเดตเป็นรุ่น X.Y.Z"**
3. **ระหว่างอัปเดต**: ห้ามปิดเครื่องหรือปิดหน้าต่าง ระบบจะทำงาน 6 ขั้นอัตโนมัติ (ดาวน์โหลด → ตรวจไฟล์ → ปิด CiRA CORE → ติดตั้ง → เปิด CiRA CORE ใหม่ → ตรวจการทำงาน) หากล้มเหลวระบบจะย้อนกลับรุ่นเดิมให้เอง
4. **ย้อนกลับด้วยตนเอง**: หากพบว่ารุ่นใหม่ทำงานผิดปกติ กดปุ่ม **"กลับไปรุ่นก่อนหน้า"** และยืนยัน
5. **กรณีเครือข่ายล่ม (Offline)**: นำไฟล์ `.tar.gz` และ `.sha256` ใส่แฟลชไดรฟ์ แล้วกด **"ติดตั้งจากไฟล์"**

---

## 2. คู่มือหัวหน้างาน / ผู้ดูแลจุดติดตั้ง (Supervisor & Site Owner)

1. เปิดเบราว์เซอร์ไปที่ URL ของ Hub (เช่น `http://<hub-server>:8080`) และล็อกอินด้วยบัญชีที่ได้รับ
2. **แท็บภาพรวม**: จุดที่มีปัญหา (`ล้มเหลว` หรือ `ไม่รายงาน`) จะเรียงอยู่บนสุดเสมอ
3. **แท็บจุดติดตั้ง**: คลิกชื่อจุดเพื่อดูประวัติการอัปเดตย้อนหลัง ผู้กดอัปเดต และไฟล์ที่ถูกแก้ที่หน้างาน (`drift`)
4. **แท็บ Releases / Models**: ตรวจสอบว่ารุ่นที่ใช้งานอยู่ผ่านชุดภาพมาตรฐานแล้ว และไล่ย้อนจากจุดติดตั้ง → Release → Model Card → Dataset ได้ครบในหน้าเดียว
5. **หมายเหตุ**: หน้าจอ Hub เป็นแบบ **ดูอย่างเดียว** ไม่สามารถสั่งอัปเดตหรืออนุมัติรุ่นจากหน้านี้ได้

---

## 3. คู่มือทีมพัฒนาและผู้อนุมัติ (Developer & Release Approver)

1. แก้ไข Flow ใน CiRA CORE แล้วบันทึกทับใน `flows/main.npj` ของ Application Repo (เช่น `D:\box-inspect-app`)
2. ตรวจสอบโค้ดและ AI Governance ก่อนเปิด PR:
   ```powershell
   rhub flow check flows
   rhub model check --model-store D:\ModelStore --dataset-store D:\DatasetStore
   ```
3. ปรับเลขรุ่นใน `app.json` เปิด Pull Request ให้เพื่อนร่วมทีม Review และ Merge เข้า `main`
4. ออกรุ่นด้วยการติด Tag และ Push ขึ้น GitHub:
   ```powershell
   git tag v0.4.0
   git push origin main --tags
   ```
5. **ผู้อนุมัติ (Release Approver)**: เข้าหน้า **GitHub → Actions** ของ Repo กด **Review deployments → Approve** ทีละกลุ่ม (`pilot` ก่อน แล้วจึงอนุมัติ `production`)

---

## 4. คู่มือติดตั้งสำหรับฝ่าย IT และ Platform Maintainer

| เครื่อง | สคริปต์ติดตั้ง |
|---|---|
| **File Server (Release Store)** | `.\tools\setup_store_acl.ps1 -ReleaseStore "D:\ReleaseStore" -CreateSmbShare -PipelineAccount ... -SiteAccount ... -HubAccount ...` |
| **เครื่อง Build (Windows + CiRA CORE)** | `.\installers\install_build_machine.ps1` ตามด้วย `.\installers\setup_github_runner.ps1` |
| **เครื่อง Hub (Windows Service + Login)** | `.\installers\install_hub_service.ps1 -StorePath "\\server\ReleaseStore" -AdminUser admin -AdminPass "<รหัสผ่าน>"` |
| **เครื่องหน้างานแต่ละจุด** | `.\installers\install_site_machine.ps1 -SiteName "plant-a-line-2" -Channel production -StorePath "\\server\ReleaseStore"` |

---

## 5. Go-Live Checklist (รายการตรวจสอบก่อนขึ้นใช้งานจริง)

- [ ] **โค้ดและชุดทดสอบ**: `ruff check .`, `tools/check_docs.py` และ `pytest -v` ผ่าน 100%
- [ ] **GitHub & Runner**: สร้าง Repo `iot-release-hub` และ `box-inspect`, ติดตั้ง Self-hosted Runner (`cira-build`), ตั้ง Required reviewers ให้ `pilot` และ `production`, และใส่ Secret `RHUB_SIGNING_KEY`
- [ ] **Release Store & สิทธิ์**: สร้าง SMB Share และทดสอบจริงว่าบัญชีหน้างาน **สร้างไฟล์ใน `reports/` ได้ แต่ลบหรือแก้ไฟล์เดิมไม่ได้**
- [ ] **เครื่อง Hub**: ติดตั้งด้วย `install_hub_service.ps1`, ตั้งรหัสผ่านล็อกอิน, ทดสอบรีบูตเครื่องแล้ว Hub เปิดเอง และตรวจ log ที่ `C:\ProgramData\ReleaseHub\logs\hub.log`
- [ ] **ทดสอบ 2 เครื่องจริง (M3)**: อัปเดตและย้อนกลับบนจุดนำร่อง 2 เครื่องผ่าน GitHub Actions Pipeline จริง
- [ ] **ข้อมูลและ Model จริง**: ลงทะเบียน Dataset จริงและ Model ที่เทรนจาก DeepTrain จริง พร้อม Model Card ที่ผ่านการอนุมัติ
- [ ] **UAT และลงนาม**: พนักงานหน้างานทดสอบกดอัปเดตและย้อนกลับเองได้ตาม `docs/05-testing/uat-plan.md` และลงนามประตูคุณภาพ
