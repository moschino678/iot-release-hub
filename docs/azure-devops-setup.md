# คู่มือเชื่อมต่อ Azure DevOps, Agent Pool และ Approval Gate สำหรับใช้งานจริง

เอกสารนี้สรุปขั้นตอนตั้งค่าบนเว็บ **Azure DevOps** เพื่อให้เชื่อมกับ Git Repositories จริงทั้ง 2 ตัวในเครื่อง (`D:\ciracore` และ `D:\box-inspect-app`) รวมถึงที่เก็บจริง `D:\ReleaseStore`

---

## 1. สร้างโปรเจกต์และ Git Repositories 2 ตัวบน Azure DevOps

1. เปิดเว็บ Azure DevOps (`https://dev.azure.com/<ชื่อองค์กร>`) แล้วกด **New project**
   - **Project name**: `CiRA-Release-Hub`
   - **Visibility**: `Private` (บังคับตามหลักความปลอดภัย `T11`)
2. เข้าเมนู **Repos > Files** แล้วสร้าง Repository 2 ตัว (เลือก **Initialize** เป็น **ปิด/ไม่ต้องสร้าง README** เพื่อรับประวัติ Git จากเครื่อง):
   - Repo ตัวที่ 1 (Platform): `iot-release-hub`
   - Repo ตัวที่ 2 (Application): `box-inspect`
3. ส่งโค้ดและ Tags (`v0.1.0`, `v0.2.0`) จากเครื่องนี้ขึ้น Azure DevOps ผ่าน HTTPS ด้วยคำสั่งเดียว:
   ```powershell
   powershell -ExecutionPolicy Bypass -File d:\ciracore\tools\connect_azure_devops.ps1 `
     -PlatformRepoUrl "https://dev.azure.com/<org>/CiRA-Release-Hub/_git/iot-release-hub" `
     -AppRepoUrl "https://dev.azure.com/<org>/CiRA-Release-Hub/_git/box-inspect"
   ```
4. ตั้ง **Branch Policies** บน `main` ของทั้ง 2 Repo (**Project Settings > Repositories > Policies > main**):
   - เปิด **Require a minimum number of reviewers** = `1` (ห้ามผู้อนุมัติเป็นคนเดียวกับผู้เปิด PR)
   - เปิด **Build Validation** ให้รัน Stage `CI` ก่อน Merge ทุกครั้ง

---

## 2. ลงทะเบียนเครื่อง Build เป็น Self-Hosted Agent Pool (`cira-build`)

เนื่องจาก CiRA CORE (`DeepDetect`) บน Windows ต้องรันใน Desktop Session ที่มีผู้ใช้ Sign-in อยู่:

1. บนเว็บ Azure DevOps ไปที่ **Project Settings > Agent pools > Add pool**
   - ตั้งชื่อ Pool ว่า: `cira-build`
2. กด **New agent** (เลือก Windows x64) ดาวน์โหลดไฟล์ zip แตกไว้ที่ `D:\azagent`
3. เปิด PowerShell ลงทะเบียน Agent **แบบ Interactive (ไม่รันเป็น Windows Service)**:
   ```powershell
   cd D:\azagent
   .\config.cmd --url "https://dev.azure.com/<org>" --auth pat --token "<PAT>" --pool "cira-build" --agent "cira-win11-build"
   .\run.cmd
   ```

---

## 3. ตั้งค่า Environments และผู้อนุมัติ (Approval Gate)

การอนุมัติรุ่นอยู่ที่ Azure Pipelines ที่เดียว (`DC-8` / `ADR-0004`):

1. ไปที่เมนู **Pipelines > Environments > New environment** สร้าง 3 รายการโดยเลือก Resource = **None** (ไม่มี Agent บนเครื่องหน้างาน):
   - `staging` — ไม่ต้องตั้ง Approval (ประกาศอัตโนมัติหลังผ่าน Golden Set และสร้าง Bundle)
   - `pilot` — กดเมนู `⋮` > **Approvals and checks > Approvals** ระบุชื่อผู้อนุมัติกลุ่มนำร่อง
   - `production` — กดเมนู `⋮` > **Approvals and checks > Approvals** ระบุชื่อผู้อนุมัติสายการผลิต และติ๊ก **Allow approvers to approve their own runs = ปิด** (ผู้กด tag ห้ามอนุมัติขึ้น Production เองตาม `T9`)

---

## 4. ผูก Pipelines จากไฟล์ YAML ใน Repo

1. **Pipeline ของ Platform**:
   - ไปที่ **Pipelines > New pipeline > Azure Repos Git > `iot-release-hub` > Existing Azure Pipelines YAML file**
   - เลือก `/azure-pipelines.yml`
2. **Pipeline ของ Application (`box-inspect`)**:
   - แก้พารามิเตอร์ `store: D:\ReleaseStore` (หรือ `\\fileserver\ReleaseStore`) และ `modelStore: D:\ModelStore` ใน `D:\box-inspect-app\azure-pipelines.yml`
   - สร้าง Pipeline จาก `/azure-pipelines.yml` ของ repo `box-inspect`
3. **Pipeline สำหรับย้อนรุ่น (`rollback-channel`)**:
   - สร้าง Pipeline อีกตัวชี้ไปที่ `pipelines/rollback-channel.yml` ของ `iot-release-hub` เพื่อใช้สั่งย้อนรุ่นของกลุ่ม (`pilot` หรือ `production`) ด้วยการอนุมัติครั้งเดียว
