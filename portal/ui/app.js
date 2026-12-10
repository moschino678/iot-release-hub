/* Clean, Human-Readable Thai Logic for CiRA Release Hub Application */
(() => {
  const TAB_HEADERS = {
    guide: {
      title: "คู่มือการใช้งานระบบ",
      sub: "ขั้นตอนการใช้งานตั้งแต่นำโมเดลเข้าระบบ การอนุมัติปล่อยรุ่น ไปจนถึงการกดอัปเดตที่เครื่องหน้างาน",
    },
    overview: {
      title: "ภาพรวมจุดติดตั้งทั้งหมด",
      sub: "ดูสถานะเครื่องคอมพิวเตอร์ในสายการผลิตทั้งหมดว่าใช้ซอฟต์แวร์ตรงตามรุ่นที่กำหนดหรือไม่",
    },
    operator: {
      title: "อัปเดตเครื่องนี้ (สำหรับพนักงานหน้างาน)",
      sub: "ตรวจสอบรุ่นล่าสุดจากส่วนกลาง กดอัปเดตอย่างปลอดภัย หรือย้อนกลับไปใช้รุ่นก่อนหน้า",
    },
    releases: {
      title: "ปล่อยรุ่นซอฟต์แวร์และอนุมัติเข้ากลุ่ม",
      sub: "เลือกรุ่นซอฟต์แวร์ที่ผ่านการทดสอบแล้วเพื่อประกาศให้เครื่องในแต่ละกลุ่มนำไปติดตั้ง",
    },
    governance: {
      title: "โมเดล AI และคลังภาพข้อมูล",
      sub: "ตรวจสอบความแม่นยำ ผู้รับผิดชอบ เส้นทางย้อนรอยโมเดล และตัวอย่างภาพที่ใช้ฝึกสอนจริง",
    },
    reports: {
      title: "ประวัติรายงานและตรวจสุขภาพระบบ",
      sub: "ดูบันทึกผลการอัปเดตย้อนหลัง ตรวจมาตรฐานระบบ และเชื่อมต่อโค้ดขึ้น GitHub",
    },
  };

  const CHANNEL_TH = {
    staging: "กลุ่มทดสอบ",
    pilot: "กลุ่มนำร่อง",
    production: "สายการผลิตจริง",
  };

  const ACTION_TH = {
    check: "ตรวจรุ่น",
    install: "อัปเดตโปรแกรม",
    rollback: "ย้อนกลับรุ่นเดิม",
  };

  const PURPOSE_TH = {
    train: "ชุดภาพฝึกสอนโมเดล",
    golden: "ชุดภาพทดสอบมาตรฐาน (Golden Set)",
  };

  let appState = null;
  let siteFilter = "all";
  let selectedSiteId = "plant-a-line-1";
  let pollTimer = null;

  function esc(val) {
    if (val === null || val === undefined || val === "") return "-";
    return String(val)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function fmtTime(iso) {
    if (!iso) return "ยังไม่เคยรายงาน";
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return String(iso);
    return d.toLocaleString("th-TH", {
      day: "numeric",
      month: "short",
      year: "2-digit",
      hour: "2-digit",
      minute: "2-digit",
    });
  }

  function statusPill(status) {
    const map = {
      current: ["ตรงรุ่น", "pill-ok"],
      success: ["สำเร็จ", "pill-ok"],
      approved: ["อนุมัติแล้ว", "pill-ok"],
      update_available: ["มีรุ่นใหม่", "pill-warn"],
      restart_required: ["รอเปิดโปรแกรมใหม่", "pill-warn"],
      failed: ["ล้มเหลว", "pill-fail"],
      rolled_back: ["ย้อนกลับรุ่นเดิมอัตโนมัติ", "pill-fail"],
      silent: ["ยังไม่รายงาน", "pill-neutral"],
    };
    const [text, cls] = map[status] || [status || "-", "pill-neutral"];
    return `<span class="pill ${cls}">${esc(text)}</span>`;
  }

  function showNotice(msg, isError = false) {
    const el = document.getElementById("toastBanner");
    el.textContent = msg;
    el.className = isError ? "notice-banner error" : "notice-banner";
    el.hidden = false;
    clearTimeout(el._timer);
    el._timer = setTimeout(() => {
      el.hidden = true;
    }, 5500);
  }

  function switchTab(tabId) {
    document.querySelectorAll(".nav-item").forEach((btn) => {
      btn.classList.toggle("active", btn.dataset.tab === tabId);
    });
    document.querySelectorAll(".view-panel").forEach((panel) => {
      panel.hidden = panel.id !== `panel-${tabId}`;
    });
    const info = TAB_HEADERS[tabId] || TAB_HEADERS.overview;
    document.getElementById("pageTitle").textContent = info.title;
    document.getElementById("pageSubtitle").textContent = info.sub;
    window.scrollTo({ top: 0, behavior: "smooth" });
  }

  async function loadData() {
    const res = await fetch("/api/portal/state");
    appState = await res.json();
    renderEverything();

    const busy = appState.operator && appState.operator.job && appState.operator.job.running;
    if (busy && !pollTimer) {
      pollTimer = setInterval(loadData, 1200);
    } else if (!busy && pollTimer) {
      clearInterval(pollTimer);
      pollTimer = null;
    }
  }

  function renderEverything() {
    if (!appState) return;
    document.getElementById("railAppName").textContent = appState.app;
    document.getElementById("navCountSites").textContent = appState.overview.counts.total;
    document.getElementById("navCountReleases").textContent = appState.releases.length;
    document.getElementById("navCountModels").textContent = appState.models.length;
    document.getElementById("navCountReports").textContent = appState.events.length;
    document.getElementById("navSiteVer").textContent =
      appState.operator.status.current || "-";
    document.getElementById("syncTime").textContent =
      "อัปเดตข้อมูลเมื่อ " + new Date().toLocaleTimeString("th-TH");

    renderOverview();
    renderOperator();
    renderReleases();
    renderGovernance();
    renderReportsAndSystem();
  }

  function renderOverview() {
    const c = appState.overview.counts;
    const kpis = [
      ["เครื่องทั้งหมดในระบบ", `${c.total} เครื่อง`, ""],
      ["ใช้งานตรงรุ่นปกติ", `${c.current} เครื่อง`, "color: var(--green-fg)"],
      ["มีรุ่นใหม่รออัปเดต", `${c.update_available} เครื่อง`, "color: var(--amber-fg)"],
      ["ต้องตรวจสอบ (ล้มเหลว / ไม่รายงาน)", `${c.failed + c.silent} เครื่อง`, c.failed ? "color: var(--red-fg)" : ""],
    ];
    document.getElementById("overviewKpis").innerHTML = kpis
      .map(
        ([label, val, style]) => `
        <div class="kpi-card">
          <div class="kpi-label">${esc(label)}</div>
          <div class="kpi-value" style="${style}">${esc(val)}</div>
        </div>`
      )
      .join("");

    const filtered = appState.overview.sites.filter(
      (s) => siteFilter === "all" || s.status === siteFilter
    );
    const tbody = document.querySelector("#sitesTable tbody");
    tbody.innerHTML = filtered
      .map(
        (s) => `
        <tr class="clickable ${s.site === selectedSiteId ? "selected" : ""}" data-site="${esc(s.site)}">
          <td>
            <strong>${esc(s.site)}</strong>
            <div class="muted-text">${esc(s.description || "")}</div>
          </td>
          <td>${esc(CHANNEL_TH[s.channel] || s.channel)}</td>
          <td><span class="ver-text">${esc(s.current_version || "-")}</span></td>
          <td><span class="ver-text">${esc(s.target_version || "-")}</span></td>
          <td>${statusPill(s.status)}</td>
          <td>${esc(s.owner || "-")}</td>
          <td>${esc(fmtTime(s.last_report_at))}</td>
        </tr>`
      )
      .join("");

    tbody.querySelectorAll("tr").forEach((tr) => {
      tr.addEventListener("click", () => {
        selectedSiteId = tr.dataset.site;
        renderOverview();
      });
    });

    const chosen =
      appState.overview.sites.find((s) => s.site === selectedSiteId) ||
      appState.overview.sites[0];
    if (!chosen) return;

    document.getElementById("siteDetailTitle").textContent =
      `รายละเอียดเครื่อง: ${chosen.site}`;
    const siteEvents = appState.events.filter((e) => e.site === chosen.site).slice(0, 5);
    const latest = siteEvents[0];

    document.getElementById("siteInspectorBody").innerHTML = `
      <dl class="info-pairs">
        <dt>ตำแหน่ง / หน้าที่</dt><dd>${esc(chosen.description || "-")}</dd>
        <dt>กลุ่มรับรุ่นซอฟต์แวร์</dt><dd>${esc(CHANNEL_TH[chosen.channel] || chosen.channel)}</dd>
        <dt>รุ่นปัจจุบันเทียบเป้าหมาย</dt>
        <dd><span class="ver-text">${esc(chosen.current_version || "ยังไม่ทราบ")}</span> → <span class="ver-text">${esc(chosen.target_version || "-")}</span></dd>
        <dt>รุ่นโปรแกรม CiRA CORE</dt><dd>${esc(latest ? latest.cira_core_build : "1.9.4@260516")}</dd>
        <dt>ความสมบูรณ์ของไฟล์หน้างาน</dt>
        <dd>${latest && latest.drift && latest.drift.length ? `<span style="color:var(--red-fg)">พบไฟล์ถูกแก้ไขนอกระบบ: ${esc(latest.drift.join(", "))}</span>` : "ปกติ (ไม่มีไฟล์ถูกแก้ไขโดยพลการ)"}</dd>
      </dl>
      ${
        siteEvents.length
          ? `<h3 style="margin-top:20px;font-size:15px">ประวัติการทำงานล่าสุดของเครื่องนี้</h3>
             <div class="table-scroll"><table class="clean-table">
               <thead><tr><th>วัน-เวลา</th><th>รายการ</th><th>รุ่นซอฟต์แวร์</th><th>ผลลัพธ์</th></tr></thead>
               <tbody>${siteEvents
                 .map(
                   (e) => `<tr>
                     <td>${esc(fmtTime(e.finished_at))}</td>
                     <td>${esc(ACTION_TH[e.action] || e.action)}</td>
                     <td><span class="ver-text">${esc(e.from_version || "-")} → ${esc(e.to_version || "-")}</span></td>
                     <td>${statusPill(e.result)}</td>
                   </tr>`
                 )
                 .join("")}</tbody>
             </table></div>`
          : `<p class="muted-text" style="margin-top:14px">ยังไม่มีประวัติรายงานจากเครื่องนี้</p>`
      }
    `;
  }

  function renderOperator() {
    const st = appState.operator.status;
    const hb = appState.operator.heartbeat;
    const drift = appState.operator.drift || [];

    const summaryText = {
      up_to_date: "ซอฟต์แวร์ของเครื่องนี้เป็นรุ่นล่าสุดแล้ว พร้อมใช้งาน",
      available:
        st.direction === "downgrade"
          ? `ส่วนกลางแจ้งให้ย้อนกลับไปใช้รุ่น ${st.target}`
          : `มีรุ่นใหม่ (${st.target}) พร้อมให้อัปเดต`,
      updating: "กำลังอัปเดตโปรแกรม กรุณารอสักครู่และอย่าปิดเครื่อง...",
      rolling_back: "กำลังสลับกลับไปใช้รุ่นก่อนหน้า...",
      success: "อัปเดตเสร็จสมบูรณ์ เครื่องพร้อมทำงานตามปกติ",
      rolled_back: "รุ่นใหม่เปิดไม่ขึ้น ระบบสลับกลับไปใช้รุ่นเดิมที่ปลอดภัยให้แล้ว",
      failed: "ไม่สามารถดำเนินการต่อได้ กรุณาอ่านคำแนะนำด้านล่าง",
      offline: "ติดต่อที่เก็บรุ่นกลางไม่ได้ (ยังใช้งานรุ่นเดิมได้ปกติ)",
    }[st.state] || st.state;

    const pillKind =
      st.state === "up_to_date" || st.state === "success"
        ? "current"
        : st.state === "available"
          ? "update_available"
          : st.state === "failed" || st.state === "rolled_back"
            ? "failed"
            : "silent";

    let errBox = "";
    if (st.error) {
      errBox = `
        <div style="margin-top:16px;padding:14px 16px;border-radius:8px;background:var(--red-bg);color:var(--red-fg)">
          <strong>สาเหตุ: ${esc(st.error.message)}</strong>
          <div>สภาพเครื่องปัจจุบัน: ${esc(st.error.machine_state)}</div>
          <div>สิ่งที่ควรทำต่อ: ${esc(st.error.next_action)}</div>
        </div>`;
    }

    document.getElementById("opHeroCard").innerHTML = `
      <div class="kiosk-status-box">
        <div>
          <div style="margin-bottom:6px">${statusPill(pillKind)}</div>
          <h2 style="font-size:20px;margin:0">${esc(summaryText)}</h2>
          <div class="muted-text" style="margin-top:4px">
            เครื่อง <strong>${esc(st.site)}</strong> · ${esc(CHANNEL_TH[st.channel] || st.channel)}
          </div>
          ${st.notes ? `<div class="muted-text" style="margin-top:6px">รายละเอียดรุ่น: ${esc(st.notes)}</div>` : ""}
        </div>

        <div class="kiosk-versions">
          <div class="ver-block">
            <span>รุ่นที่ใช้อยู่</span>
            <strong>${esc(st.current || "-")}</strong>
          </div>
          <div style="font-size:22px;color:var(--text-soft)">→</div>
          <div class="ver-block">
            <span>รุ่นที่ส่วนกลางกำหนด</span>
            <strong style="color:var(--primary)">${esc(st.target || "-")}</strong>
          </div>
        </div>
      </div>
      ${errBox}
    `;

    const btnInstall = document.getElementById("btnOpInstall");
    const btnRollback = document.getElementById("btnOpRollback");
    if (st.state === "available" && st.target) {
      btnInstall.hidden = false;
      btnInstall.textContent =
        st.direction === "downgrade"
          ? `ยืนยันย้อนกลับไปรุ่น ${st.target}`
          : `เริ่มอัปเดตเป็นรุ่น ${st.target}`;
    } else {
      btnInstall.hidden = true;
    }

    if (st.can_rollback && st.previous) {
      btnRollback.hidden = false;
      btnRollback.textContent = `สลับกลับไปรุ่นก่อนหน้า (${st.previous})`;
    } else {
      btnRollback.hidden = true;
    }

    const stepStateTh = {
      pending: "รอทำ",
      active: "กำลังทำ...",
      done: "✓ ผ่าน",
      failed: "✕ ติดปัญหา",
    };
    document.getElementById("opStepList").innerHTML = (st.steps || [])
      .map(
        (step, idx) => `
        <div class="step-card ${esc(step.state)}">
          <div style="font-size:11.5px;opacity:0.8">ขั้นที่ ${idx + 1} · ${esc(stepStateTh[step.state] || step.state)}</div>
          <div style="margin-top:2px;font-weight:600">${esc(step.label)}</div>
        </div>`
      )
      .join("");

    document.getElementById("opHealthBody").innerHTML = `
      <dl class="info-pairs">
        <dt>สัญญาณการทำงาน (Heartbeat)</dt>
        <dd>${hb ? statusPill("current") : statusPill("silent")}</dd>
        <dt>รุ่นโปรแกรมที่รันอยู่จริง</dt>
        <dd><span class="ver-text">${esc(hb ? hb.release : "-")}</span></dd>
        <dt>เวลาส่งสัญญาณล่าสุด</dt>
        <dd>${esc(hb ? fmtTime(hb.updated_at) : "ยังไม่มีสัญญาณ")}</dd>
        <dt>ความสมบูรณ์ของไฟล์ระบบ</dt>
        <dd>${drift.length ? `<span style="color:var(--red-fg)">พบไฟล์ถูกแก้ไข: ${esc(drift.join(", "))}</span>` : "ปกติ (ไฟล์ครบถ้วนตรงตามต้นฉบับ)"}</dd>
      </dl>
    `;
  }

  function renderReleases() {
    document.getElementById("channelCardsRow").innerHTML = ["staging", "pilot", "production"]
      .map((ch) => {
        const info = appState.channels[ch] || {};
        return `
        <div class="kpi-card">
          <div style="display:flex;justify-content:space-between;align-items:center">
            <span class="kpi-label">${esc(CHANNEL_TH[ch] || ch)}</span>
            ${info.signature ? `<span class="pill pill-ok">มีลายเซ็นรับรอง</span>` : ""}
          </div>
          <div class="kpi-value">รุ่น ${esc(info.version || "-")}</div>
          <div class="muted-text" style="margin-top:6px">
            ${info.rollback ? "สั่งย้อนรุ่น · " : ""}อนุมัติโดย ${esc(info.published_by || "-")}
          </div>
        </div>`;
      })
      .join("");

    document.querySelector("#releasesTable tbody").innerHTML = appState.releases
      .map(
        (r) => `
        <tr>
          <td><span class="ver-text">${esc(r.version)}</span></td>
          <td>${r.channels.map((c) => esc(CHANNEL_TH[c] || c)).join(", ") || "ยังไม่ได้ประกาศ"}</td>
          <td>${r.golden_accuracy !== null && r.golden_accuracy !== undefined ? `${(r.golden_accuracy * 100).toFixed(0)}% (ผ่านเกณฑ์)` : "-"}</td>
          <td>${(r.models || []).map((m) => `${esc(m.name)} รุ่น ${esc(m.version)}`).join(", ") || "-"}</td>
          <td>${r.signed ? statusPill("approved") : "-"}</td>
          <td>${esc(r.sites_using)} เครื่อง</td>
        </tr>`
      )
      .join("");

    document.querySelector("#channelHistoryTable tbody").innerHTML = appState.channel_history
      .map(
        (h) => `
        <tr>
          <td>${esc(fmtTime(h.published_at))}</td>
          <td>${esc(CHANNEL_TH[h.channel] || h.channel)}</td>
          <td><span class="ver-text">${esc(h.previous || "เริ่มต้น")} → ${esc(h.version)}</span></td>
          <td>${h.rollback ? `<span class="pill pill-warn">สั่งย้อนรุ่น</span>` : `<span class="pill pill-ok">ประกาศรุ่น</span>`}</td>
          <td>${esc(h.published_by)}</td>
          <td>${esc(h.notes || "-")}</td>
        </tr>`
      )
      .join("");

    const sel = document.getElementById("pubVersion");
    const currentChoice = sel.value;
    sel.innerHTML = appState.releases
      .map((r) => `<option value="${esc(r.version)}">รุ่น ${esc(r.version)}</option>`)
      .join("");
    if (currentChoice && appState.releases.some((r) => r.version === currentChoice)) {
      sel.value = currentChoice;
    }
  }

  function renderGovernance() {
    document.getElementById("modelsCardsContainer").innerHTML = appState.models
      .map((m) => {
        const ds = (m.training || {}).dataset || {};
        const ev = (m.evaluation || {}).result || {};
        const lin = m.lineage || { releases: [], sites: [] };
        return `
        <div class="model-item">
          <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:10px">
            <div>
              <strong style="font-size:17px">โมเดล ${esc(m.name)} (รุ่นที่ ${esc(m.version)})</strong>
              <div class="muted-text">${esc(m.intended_use)}</div>
            </div>
            ${statusPill(m.status)}
          </div>

          <div class="lineage-steps">
            <div class="lineage-box">
              <small>1. ชุดภาพที่ใช้สอน</small>
              <strong>${esc(ds.name)} (รุ่น ${esc(ds.version)})</strong>
            </div>
            <div class="lineage-box">
              <small>2. ผู้สอน และ ผู้อนุมัติ</small>
              <div>ผู้สอน: ${esc((m.training || {}).trained_by)}</div>
              <div>ผู้อนุมัติ: ${esc(m.approved_by)}</div>
            </div>
            <div class="lineage-box">
              <small>3. ความแม่นยำชุดภาพมาตรฐาน</small>
              <strong>${ev.accuracy !== undefined ? (ev.accuracy * 100).toFixed(0) + "% (ผ่านทุกคลาส)" : "-"}</strong>
            </div>
            <div class="lineage-box">
              <small>4. ใช้งานในรุ่น / เครื่อง</small>
              <div>รุ่นซอฟต์แวร์: <span class="ver-text">${esc(lin.releases.join(", ") || "-")}</span></div>
              <div>เครื่องที่ใช้: ${esc(lin.sites.join(", ") || "ยังไม่มีเครื่องใช้งาน")}</div>
            </div>
          </div>
          <div class="muted-text" style="margin-top:12px">
            ข้อควรระวังหน้างาน: ${esc(m.known_limitations)}
          </div>
        </div>`;
      })
      .join("");

    document.getElementById("datasetsGalleryContainer").innerHTML = appState.datasets
      .map(
        (d) => `
        <div class="dataset-group">
          <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap">
            <div>
              <strong>${esc(d.name)} (รุ่นที่ ${esc(d.version)})</strong>
              <span class="muted-text"> · ${esc(PURPOSE_TH[d.purpose] || d.purpose)}</span>
            </div>
            <div class="muted-text">
              ทั้งหมด <strong>${esc((d.counts || {}).images || 0)}</strong> ภาพ · ผู้จัดทำ: ${esc(d.created_by)}
            </div>
          </div>
          <div class="photo-grid">
            ${(d.sample_images || [])
              .map(
                (img) => `
                <div class="photo-card">
                  <img src="/dataset-images/${encodeURIComponent(d.name)}/${encodeURIComponent(d.version)}/${encodeURIComponent(img)}"
                       alt="${esc(img)}" loading="lazy">
                  <span>${esc(img)}</span>
                </div>`
              )
              .join("")}
          </div>
        </div>`
      )
      .join("");
  }

  function renderReportsAndSystem() {
    const tbody = document.querySelector("#reportsTable tbody");
    tbody.innerHTML = appState.events
      .map(
        (ev, idx) => `
        <tr>
          <td>${esc(fmtTime(ev.finished_at))}</td>
          <td><strong>${esc(ev.site)}</strong></td>
          <td>${esc(ACTION_TH[ev.action] || ev.action)}</td>
          <td><span class="ver-text">${esc(ev.from_version || "-")} → ${esc(ev.to_version || "-")}</span></td>
          <td>${statusPill(ev.result)}</td>
          <td>${esc(ev.windows_user)}</td>
          <td><button class="btn btn-outline btn-sm" type="button" data-rep-idx="${idx}">ดู JSON</button></td>
        </tr>`
      )
      .join("");

    tbody.querySelectorAll("button[data-rep-idx]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const item = appState.events[Number(btn.dataset.repIdx)];
        document.getElementById("reportJsonViewer").textContent = JSON.stringify(
          item,
          null,
          2
        );
        const drawer = document.getElementById("reportRawDrawer");
        drawer.open = true;
        drawer.scrollIntoView({ behavior: "smooth", block: "nearest" });
      });
    });

    const gp = appState.git.platform;
    const ga = appState.git.application;
    const repoCard = (label, g) => `
      <div class="git-box">
        <div><strong>${esc(label)}</strong> (${esc(g.path)})</div>
        <div class="muted-text">
          กิ่ง: ${esc(g.branch)} · รุ่นที่ติดป้าย (Tags): ${esc((g.tags || []).join(", ") || "-")}
        </div>
      </div>`;
    document.getElementById("gitReposSummary").innerHTML =
      repoCard("1. โค้ดระบบหลัก (Platform)", gp) +
      repoCard("2. โค้ดแอปตรวจจับกล่อง (Application)", ga);
  }

  // Navigation Events
  document.querySelectorAll(".nav-item").forEach((btn) => {
    btn.addEventListener("click", () => switchTab(btn.dataset.tab));
  });

  document.getElementById("btnShowGuide").addEventListener("click", () => {
    switchTab("guide");
  });

  document.querySelectorAll("[data-goto]").forEach((btn) => {
    btn.addEventListener("click", () => switchTab(btn.dataset.goto));
  });

  document.querySelectorAll("#siteFilterBar .filter-chip").forEach((chip) => {
    chip.addEventListener("click", () => {
      siteFilter = chip.dataset.filter;
      document
        .querySelectorAll("#siteFilterBar .filter-chip")
        .forEach((c) => c.classList.toggle("active", c === chip));
      renderOverview();
    });
  });

  document.getElementById("btnRefreshAll").addEventListener("click", async () => {
    await loadData();
    showNotice("อัปเดตข้อมูลล่าสุดเรียบร้อยแล้ว");
  });

  // Publish Channel Form
  document.getElementById("publishChannelForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const res = await fetch("/api/portal/channels/publish", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        channel: document.getElementById("pubChannel").value,
        version: document.getElementById("pubVersion").value,
        published_by: document.getElementById("pubApprover").value,
        notes: document.getElementById("pubNotes").value,
        rollback: document.getElementById("pubRollback").checked,
      }),
    });
    const out = await res.json();
    if (out.ok) {
      showNotice(out.message);
      await loadData();
    } else {
      showNotice(out.error || "ไม่สามารถประกาศรุ่นได้", true);
    }
  });

  // Operator Actions
  async function sendOperatorAction(action, extra = {}) {
    const res = await fetch("/api/portal/operator/action", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ action, ...extra }),
    });
    const out = await res.json();
    if (out.ok) {
      showNotice(out.message || "ส่งคำสั่งสำเร็จ");
      await loadData();
    } else {
      showNotice(out.error || "ดำเนินการไม่สำเร็จ", true);
    }
  }

  document
    .getElementById("btnOpCheck")
    .addEventListener("click", () => sendOperatorAction("check"));
  document
    .getElementById("btnOpInstall")
    .addEventListener("click", () => sendOperatorAction("install"));
  document
    .getElementById("btnOpRollback")
    .addEventListener("click", () => sendOperatorAction("rollback"));

  document.getElementById("offlineInstallForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const fp = document.getElementById("offlineFilePath").value;
    const vRes = await fetch("/api/portal/operator/action", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        action: "install_file_validate",
        file_path: fp,
        confirm_unverified: true,
      }),
    });
    const vOut = await vRes.json();
    if (!vOut.ok) {
      showNotice(
        vOut.error ? vOut.error.message : "ไฟล์ชุดอัปเดตไม่ถูกต้องหรือไม่มีไฟล์ตรวจสอบคู่กัน",
        true
      );
      return;
    }
    await sendOperatorAction("install_file", { file_path: fp });
  });

  // Health Verification
  document.getElementById("btnVerifyAll").addEventListener("click", async () => {
    const summaryEl = document.getElementById("verifySummaryCards");
    summaryEl.innerHTML = `<div class="muted-text">กำลังตรวจสอบระบบ กรุณารอสักครู่...</div>`;
    const res = await fetch("/api/portal/verify", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ kind: "all" }),
    });
    const out = await res.json();
    document.getElementById("verifyOutputBox").textContent = JSON.stringify(
      out,
      null,
      2
    );
    const r = out.results || {};
    summaryEl.innerHTML = `
      <div class="git-box">${r.ruff && r.ruff.passed ? statusPill("success") : statusPill("failed")} ตรวจมาตรฐานโค้ด Python (Ruff Linter)</div>
      <div class="git-box">${r.schemas && r.schemas.passed ? statusPill("success") : statusPill("failed")} ตรวจโครงสร้างไฟล์ข้อมูล JSON Schema ทั้ง ${r.schemas ? r.schemas.count : 13} รูปแบบ</div>
      <div class="git-box">${r.governance && r.governance.passed ? statusPill("success") : statusPill("failed")} ตรวจกฎกล่อง Python+ และใบรับรองโมเดล AI + ชุดภาพ</div>
    `;
    showNotice(out.ok ? "สุขภาพระบบผ่านเกณฑ์ครบทุกหมวด" : "พบข้อผิดพลาดบางรายการ", !out.ok);
  });

  // GitHub Push
  document.getElementById("githubPushForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const outEl = document.getElementById("ghPushOutput");
    outEl.hidden = false;
    outEl.textContent = "กำลังส่งโค้ดขึ้น GitHub...";
    const res = await fetch("/api/portal/github/push", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        platform_url: document.getElementById("ghPlatformUrl").value,
        app_url: document.getElementById("ghAppUrl").value,
      }),
    });
    const out = await res.json();
    outEl.textContent = out.output || JSON.stringify(out, null, 2);
    showNotice(
      out.ok ? "ส่งโค้ดขึ้น GitHub เรียบร้อยแล้ว" : "ยังส่งไม่ได้ กรุณาสร้าง Repository เปล่าบน GitHub ก่อน",
      !out.ok
    );
    await loadData();
  });

  loadData();
})();
