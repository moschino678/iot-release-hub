# คู่มือเชื่อมต่อ GitHub, Self-Hosted Runner และ Approval Gate สำหรับใช้งานจริง

เอกสารนี้สรุปขั้นตอนตั้งค่าบนเว็บ **GitHub** (แทน Azure DevOps) เพื่อเชื่อมกับ Git Repositories จริงทั้ง 2 ตัวในเครื่อง (`D:\ciracore` และ `D:\box-inspect-app`) รวมถึงที่เก็บจริง `D:\ReleaseStore`

---

## 1. สร้าง Private GitHub Repositories 2 ตัว

1. เปิดเว็บ **https://github.com/new** แล้วสร้าง Repository 2 ตัว (เลือก **Private** และ **ไม่ต้องติ๊ก Add a README file** เพื่อรับประวัติ Git จากเครื่องโดยตรง):
   - Repo ตัวที่ 1 (Platform): `iot-release-hub`
   - Repo ตัวที่ 2 (Application): `box-inspect`
2. ส่งโค้ดและ Tags (`v0.1.0`, `v0.2.0`) จากเครื่องนี้ขึ้น GitHub ผ่าน HTTPS ด้วยคำสั่งเดียว:
   ```powershell
   powershell -ExecutionPolicy Bypass -File d:\ciracore\tools\connect_github.ps1 `
     -PlatformRepoUrl "https://github.com/<ชื่อผู้ใช้หรือองค์กร>/iot-release-hub.git" `
     -AppRepoUrl "https://github.com/<ชื่อผู้ใช้หรือองค์กร>/box-inspect.git"
   ```
   *(หากต้องการส่งเฉพาะ Platform Repo ตัวเดียวก่อน สามารถระบุแค่ `-PlatformRepoUrl` อย่างเดียวได้)*
3. ตั้ง **Branch Protection Rules** บน `main` (**Settings > Branches > Add branch ruleset / protection rule**):
   - เปิด **Require a pull request before merging** และ **Require approvals = 1**
   - เปิด **Require status checks to pass** (`lint-and-static`, `unit-tests` หรือ `ci-validate`)

---

## 2. ตั้งค่า GitHub Environments และผู้อนุมัติ (Approval Gate)

ใน Repo `box-inspect` (และ `iot-release-hub` สำหรับสั่งย้อนรุ่น):

1. ไปที่ **Settings > Environments > New environment** สร้าง 3 รายการ:
   - `staging` — ไม่ต้องตั้ง Required reviewers (ประกาศอัตโนมัติหลังผ่าน Golden Set และสร้าง Bundle)
   - `pilot` — เปิด **Required reviewers** ระบุผู้อนุมัติกลุ่มนำร่อง
   - `production` — เปิด **Required reviewers** ระบุผู้อนุมัติสายการผลิต และเปิด **Prevent self-review** (ห้ามผู้กด tag อนุมัติขึ้น Production เองตามกฎ `T9`)
2. ไปที่ **Settings > Secrets and variables > Actions > New repository secret**:
   - เพิ่ม Secret ชื่อ `RHUB_SIGNING_KEY` โดยนำค่า Hex จากไฟล์ `D:\ReleaseStore\.keys\pipeline_ed25519.key` มาใส่ เพื่อให้ GitHub Actions เซ็นรับรอง Bundle และ Channel ด้วย Ed25519 อัตโนมัติ

---

## 3. ลงทะเบียนเครื่อง Build เป็น GitHub Self-Hosted Runner (`cira-build`)

เนื่องจาก CiRA CORE บน Windows ต้องรันใน Desktop Session ที่มีผู้ใช้ Sign-in อยู่:

1. ในหน้า GitHub ไปที่ **Settings > Actions > Runners > New self-hosted runner** (เลือก **Windows x64**)
2. แตกไฟล์ไว้ที่ `D:\actions-runner` แล้วรันตั้งค่าพร้อมติดป้าย Label `cira-build` **แบบ Interactive (ไม่รันเป็น Windows Service)**:
   ```powershell
   cd D:\actions-runner
   .\config.cmd --url https://github.com/<owner>/box-inspect --token <RUNNER_TOKEN> --labels cira-build
   .\run.cmd
   ```

---

## 4. Workflows ที่เตรียมไว้ให้พร้อมใช้งานทันทีใน `.github/workflows/`

1. **[platform-ci.yml](file:///d:/ciracore/.github/workflows/platform-ci.yml)** — ตรวจ `ruff`, JSON Schemas, Stdlib Isolation และรัน Unit Tests ทั้งบน Windows และ Ubuntu อัตโนมัติทุกครั้งที่ Push / เปิด PR
2. **[app-release.yml](file:///d:/ciracore/.github/workflows/app-release.yml)** — Reusable Workflow สำหรับแอป CiRA CORE: ตรวจ Flow + Model Card → ทดสอบ Golden Set → สร้างและเซ็นชื่อ Bundle → ประกาศ `staging` อัตโนมัติ → รออนุมัติผ่าน GitHub Environments เพื่อเลื่อนชั้นสู่ `pilot` และ `production`
3. **[rollback-channel.yml](file:///d:/ciracore/.github/workflows/rollback-channel.yml)** — กดรันจากหน้า **Actions > Rollback Channel Pointer > Run workflow** เพื่อสั่งย้อนรุ่นของกลุ่ม (`pilot` หรือ `production`) ด้วยการอนุมัติครั้งเดียว
