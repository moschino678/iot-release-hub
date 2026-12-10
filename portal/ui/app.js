/* Unified CiRA CORE IoT Release Hub Single-Page Application Logic */
(() => {
  const TAB_META = {
    overview: {
      title: "ภาพรวมจุดติดตั้ง",
      sub: "ติดตามสถานะเครื่องสายการผลิตและรุ่นที่ประกาศในแต่ละกลุ่ม",
    },
    releases: {
      title: "จัดการปล่อยรุ่นและเลื่อนชั้น (Release Pipeline)",
      sub: "ตรวจสอบชุดอัปเดตที่ผ่าน Golden Set และอนุมัติประกาศรุ่นลงกลุ่มพร้อมลายเซ็น Ed25519",
    },
    operator: {
      title: "เครื่องหน้างาน (Site Operator Console)",
      sub: "หน้าควบคุมการตรวจรุ่น อัปเดต 6 ขั้นตอน และย้อนรุ่นของเครื่องจุดติดตั้งจริง",
    },
    governance: {
      title: "โมเดล AI, เส้นทางย้อนรอย และคลังชุดข้อมูลภาพ",
      sub: "ตรวจสอบใบรับรองโมเดล (Model Card), ผู้เทรน/ผู้อนุมัติ และภาพจริงใน Dataset Store",
    },
    reports: {
      title: "ประวัติรายงานการติดตั้ง (Immutable Execution Reports)",
      sub: "หลักฐานรายงานการตรวจรุ่น อัปเดต และย้อนรุ่นจากทุกจุดติดตั้งแบบแก้ไขย้อนหลังไม่ได้",
    },
    devops: {
      title: "เชื่อมต่อ GitHub & ทดสอบคุณภาพระบบอัตโนมัติ",
      sub: "ตรวจสอบสถานะ Git ทั้ง 2 Repositories ส่งโค้ดขึ้น GitHub และรันชุดตรวจสอบมาตรฐาน",
    },
  };

  const STATUS_TH = {
    current: "✓ ตรงรุ่น",
    update_available: "↑ มีรุ่นใหม่",
    restart_required: "↻ รอเปิดใหม่",
    failed: "✕ ล้มเหลว",
    silent: "? ไม่รายงาน",
    success: "✓ สำเร็จ",
    rolled_back: "↩ ย้อนกลับอัตโนมัติ",
    approved: "✓ อนุมัติแล้ว",
  };

  let appState = null;
  let activeTab = "overview";
  let siteFilter = "all";
  let selectedSiteId = "plant-a-line-1";
  let pollTimer = null;

  function esc(val) {
    if (val === null || val === undefined) return "-";
    return String(val)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function badge(status) {
    const label = STATUS_TH[status] || status || "-";
    return `<span class="status-badge st-${esc(status)}">${esc(label)}</span>`;
  }

  function showToast(msg, isError = false) {
    const el = document.getElementById("toastBanner");
    el.textContent = msg;
    el.className = isError ? "toast error" : "toast";
    el.hidden = false;
    clearTimeout(el._t);
    el._t = setTimeout(() => {
      el.hidden = true;
    }, 5500);
  }

  function switchTab(tabId) {
    activeTab = tabId;
    document.querySelectorAll(".tab-btn").forEach((btn) => {
      btn.classList.toggle("active", btn.dataset.tab === tabId);
    });
    document.querySelectorAll(".tab-panel").forEach((panel) => {
      panel.hidden = panel.id !== `panel-${tabId}`;
      panel.classList.toggle("active", panel.id === `panel-${tabId}`);
    });
    const meta = TAB_META[tabId] || TAB_META.overview;
    document.getElementById("pageTitle").textContent = meta.title;
    document.getElementById("pageSubtitle").textContent = meta.sub;
  }

  async function fetchState() {
    const res = await fetch("/api/portal/state");
    appState = await res.json();
    renderAll();

    const running = appState.operator && appState.operator.job && appState.operator.job.running;
    if (running && !pollTimer) {
      pollTimer = setInterval(fetchState, 1200);
    } else if (!running && pollTimer) {
      clearInterval(pollTimer);
      pollTimer = null;
    }
  }

  function renderAll() {
    if (!appState) return;
    document.getElementById("railAppName").textContent = appState.app;
    document.getElementById("navCountSites").textContent = appState.overview.counts.total;
    document.getElementById("navCountReleases").textContent = appState.releases.length;
    document.getElementById("navCountModels").textContent = appState.models.length;
    document.getElementById("navCountReports").textContent = appState.events.length;
    document.getElementById("navSiteVer").textContent =
      appState.operator.status.current || "-";
    document.getElementById("syncTime").textContent =
      "ซิงก์ล่าสุด: " + new Date().toLocaleTimeString("th-TH");

    renderOverview();
    renderReleases();
    renderOperator();
    renderGovernance();
    renderReports();
    renderDevops();
  }

  function renderOverview() {
    const c = appState.overview.counts;
    const tiles = [
      ["เครื่องทั้งหมด", c.total, ""],
      ["ตรงรุ่น (Current)", c.current, "color:var(--ok)"],
      ["มีรุ่นใหม่รออัปเดต", c.update_available, "color:var(--wait)"],
      ["อัปเดตล้มเหลว", c.failed, "color:var(--fail)"],
      ["ไม่ส่งรายงานเกินกำหนด", c.silent, "color:var(--ink-muted)"],
    ];
    document.getElementById("overviewStatusStrip").innerHTML = tiles
      .map(
        ([lbl, num, style]) => `
        <div class="stat-tile">
          <div class="stat-label">${esc(lbl)}</div>
          <div class="stat-num" style="${style}">${esc(num)}</div>
        </div>`
      )
      .join("");

    const tbody = document.querySelector("#sitesTable tbody");
    const rows = appState.overview.sites.filter(
      (s) => siteFilter === "all" || s.status === siteFilter
    );
    tbody.innerHTML = rows
      .map(
        (s) => `
        <tr data-site="${esc(s.site)}" class="${s.site === selectedSiteId ? "selected" : ""}">
          <td><strong>${esc(s.site)}</strong><br><small style="color:var(--ink-muted)">${esc(s.description || "")}</small></td>
          <td><span class="mono-tag">${esc(s.channel)}</span></td>
          <td><span class="mono-tag">${esc(s.current_version || "-")}</span></td>
          <td><span class="mono-tag">${esc(s.target_version || "-")}</span></td>
          <td>${badge(s.status)}</td>
          <td>${esc(s.owner || "-")}</td>
          <td><small>${esc(s.last_report_at || "ยังไม่เคยรายงาน")}</small></td>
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
    const siteEvents = appState.events.filter((e) => e.site === chosen.site).slice(0, 6);
    const latestEv = siteEvents[0];
    document.getElementById("siteInspectorBody").innerHTML = `
      <dl class="kv-list">
        <dt>รหัสจุดติดตั้ง</dt><dd><strong>${esc(chosen.site)}</strong></dd>
        <dt>กลุ่มรับรุ่น</dt><dd><span class="mono-tag">${esc(chosen.channel)}</span></dd>
        <dt>สถานะปัจจุบัน</dt><dd>${badge(chosen.status)}</dd>
        <dt>รุ่นที่ใช้งาน / เป้าหมาย</dt>
        <dd><span class="mono-tag">${esc(chosen.current_version || "-")}</span> → <span class="mono-tag">${esc(chosen.target_version || "-")}</span></dd>
        <dt>CiRA CORE Build</dt><dd><span class="mono-tag">${esc(latestEv ? latestEv.cira_core_build : "1.9.4@260516")}</span></dd>
        <dt>ไฟล์ถูกแก้ไขหน้างาน</dt>
        <dd>${latestEv && latestEv.drift && latestEv.drift.length ? `<span style="color:var(--fail)">${esc(latestEv.drift.join(", "))}</span>` : "ไม่พบการแก้ไขไฟล์นอกระบบ (ปกติ)"}</dd>
      </dl>
      <h3 style="font-size:0.85rem;margin:18px 0 8px">ประวัติเหตุการณ์ล่าสุดของเครื่องนี้</h3>
      ${
        siteEvents.length
          ? `<table class="data-table"><thead><tr><th>เวลา</th><th>คำสั่ง</th><th>รุ่น</th><th>ผลลัพธ์</th></tr></thead><tbody>` +
            siteEvents
              .map(
                (ev) => `<tr>
                  <td><small>${esc(ev.finished_at)}</small></td>
                  <td>${esc(ev.action)}</td>
                  <td><span class="mono-tag">${esc(ev.from_version || "-")} → ${esc(ev.to_version || "-")}</span></td>
                  <td>${badge(ev.result)}</td>
                </tr>`
              )
              .join("") +
            `</tbody></table>`
          : `<div class="helper-copy">ยังไม่มีรายงานจากจุดติดตั้งนี้</div>`
      }
    `;
  }

  function renderReleases() {
    const chOrder = ["staging", "pilot", "production"];
    document.getElementById("channelCardsRow").innerHTML = chOrder
      .map((ch) => {
        const info = appState.channels[ch] || {};
        return `
        <div class="stat-tile">
          <div style="display:flex;justify-content:space-between;align-items:center">
            <span class="mono-tag">${esc(ch)}</span>
            ${info.signature ? `<span class="status-badge st-approved">✓ Ed25519 Signed</span>` : ""}
          </div>
          <div class="stat-num">${esc(info.version || "-")}</div>
          <div class="stat-label">
            ${info.rollback ? "โหมดย้อนรุ่น (Rollback) · " : ""}ประกาศโดย ${esc(info.published_by || "-")}
          </div>
          <div class="stat-label" style="margin-top:4px">${esc(info.notes || "")}</div>
        </div>`;
      })
      .join("");

    document.querySelector("#releasesTable tbody").innerHTML = appState.releases
      .map(
        (r) => `
        <tr>
          <td><strong><span class="mono-tag">${esc(r.version)}</span></strong></td>
          <td>${r.channels.map((c) => `<span class="mono-tag">${esc(c)}</span>`).join(" ") || "-"}</td>
          <td>${r.golden_accuracy !== null && r.golden_accuracy !== undefined ? `${(r.golden_accuracy * 100).toFixed(1)}%` : "-"}</td>
          <td>${(r.models || []).map((m) => `<span class="mono-tag">${esc(m.name)} v${esc(m.version)}</span>`).join(" ") || "-"}</td>
          <td>${r.signed ? badge("approved") : "-"}</td>
          <td>${esc(r.sites_using)} เครื่อง</td>
          <td><span class="mono-tag">${esc((r.git_commit || "").slice(0, 8))}</span></td>
        </tr>`
      )
      .join("");

    document.querySelector("#channelHistoryTable tbody").innerHTML = appState.channel_history
      .map(
        (h) => `
        <tr>
          <td><small>${esc(h.published_at)}</small></td>
          <td><span class="mono-tag">${esc(h.channel)}</span></td>
          <td><span class="mono-tag">${esc(h.previous || "-")} → ${esc(h.version)}</span></td>
          <td>${h.rollback ? `<span class="status-badge st-warning">ย้อนรุ่น</span>` : `<span class="status-badge st-current">เลื่อนชั้น</span>`}</td>
          <td>${esc(h.published_by)}</td>
          <td><small>${esc(h.notes || "-")}</small></td>
        </tr>`
      )
      .join("");

    const sel = document.getElementById("pubVersion");
    const prevVal = sel.value;
    sel.innerHTML = appState.releases
      .map((r) => `<option value="${esc(r.version)}">รุ่น ${esc(r.version)}</option>`)
      .join("");
    if (prevVal && appState.releases.some((r) => r.version === prevVal)) {
      sel.value = prevVal;
    }
  }

  function renderOperator() {
    const st = appState.operator.status;
    const hb = appState.operator.heartbeat;
    const drift = appState.operator.drift || [];
    document.getElementById("opRootPath").textContent = appState.paths.site_root;

    const stateHeadline = {
      up_to_date: "เครื่องนี้ใช้รุ่นล่าสุดของกลุ่มแล้ว",
      available:
        st.direction === "downgrade"
          ? `ส่วนกลางสั่งย้อนกลับไปรุ่น ${st.target}`
          : `มีรุ่นใหม่พร้อมอัปเดต (${st.target})`,
      updating: "กำลังดำเนินการอัปเดต กรุณาอย่าปิดเครื่อง...",
      rolling_back: "กำลังย้อนกลับไปรุ่นก่อนหน้า...",
      success: "ดำเนินการสำเร็จ เครื่องพร้อมทำงาน",
      rolled_back: "อัปเดตไม่ผ่าน ระบบย้อนกลับไปรุ่นเดิมให้อัตโนมัติแล้ว",
      failed: "พบปัญหาในการตรวจสอบหรือติดตั้ง",
      offline: "ติดต่อที่เก็บรุ่นไม่ได้ (สามารถติดตั้งจากไฟล์ออฟไลน์ได้)",
    }[st.state] || st.state;

    let errHtml = "";
    if (st.error) {
      errHtml = `
        <div style="margin-top:12px;padding:12px;border-radius:6px;background:var(--fail-tint);color:var(--fail)">
          <div><strong>[${esc(st.error.code)}] ${esc(st.error.message)}</strong></div>
          <div>${esc(st.error.machine_state)}</div>
          <div>คำแนะนำ: ${esc(st.error.next_action)}</div>
        </div>`;
    }

    document.getElementById("opHeroCard").innerHTML = `
      <div style="display:flex;justify-content:space-between;align-items:center">
        <span>เครื่อง: <strong>${esc(st.site)}</strong> · กลุ่ม <span class="mono-tag">${esc(st.channel)}</span></span>
        <span class="mono-tag">CiRA CORE ${esc(st.cira_core_build || "-")}</span>
      </div>
      <div class="ver-compare">
        <div>
          <div style="font-size:12px;color:var(--ink-muted)">รุ่นที่ใช้อยู่</div>
          <div class="ver-big">${esc(st.current || "-")}</div>
        </div>
        <div style="font-size:20px;color:var(--ink-muted)">→</div>
        <div>
          <div style="font-size:12px;color:var(--ink-muted)">รุ่นที่ประกาศในกลุ่ม</div>
          <div class="ver-big" style="color:var(--brand)">${esc(st.target || "-")}</div>
        </div>
      </div>
      <div><strong>สถานะ:</strong> ${esc(stateHeadline)}</div>
      ${st.notes ? `<div style="margin-top:6px;font-size:13px;color:var(--ink-muted)">หมายเหตุรุ่น: ${esc(st.notes)}</div>` : ""}
      ${errHtml}
    `;

    const btnInstall = document.getElementById("btnOpInstall");
    const btnRollback = document.getElementById("btnOpRollback");
    if (st.state === "available" && st.target) {
      btnInstall.hidden = false;
      btnInstall.textContent =
        st.direction === "downgrade"
          ? `ทำตามประกาศย้อนไปรุ่น ${st.target}`
          : `อัปเดตเป็นรุ่น ${st.target}`;
    } else {
      btnInstall.hidden = true;
    }

    if (st.can_rollback && st.previous) {
      btnRollback.hidden = false;
      btnRollback.textContent = `ย้อนกลับไปรุ่นก่อนหน้า (${st.previous})`;
    } else {
      btnRollback.hidden = true;
    }

    const stepBadge = {
      pending: `<span class="mono-tag">รอดำเนินการ</span>`,
      active: `<span class="status-badge st-warning">กำลังทำ...</span>`,
      done: `<span class="status-badge st-current">✓ เสร็จสิ้น</span>`,
      failed: `<span class="status-badge st-failed">✕ ไม่สำเร็จ</span>`,
    };
    document.getElementById("opStepList").innerHTML = (st.steps || [])
      .map(
        (step) => `
        <li>
          <span>${esc(step.label)}</span>
          ${stepBadge[step.state] || esc(step.state)}
        </li>`
      )
      .join("");

    document.getElementById("opHealthBody").innerHTML = `
      <dl class="kv-list">
        <dt>ไฟล์ Heartbeat</dt>
        <dd>${hb ? badge("current") : `<span class="status-badge st-silent">ยังไม่มีสัญญาณ</span>`}</dd>
        <dt>รุ่นที่รันจริง / แพ็กเกจ</dt>
        <dd><span class="mono-tag">${esc(hb ? hb.release : "-")}</span> / <span class="mono-tag">${esc(hb ? hb.package : "-")}</span></dd>
        <dt>ต้องเปิดโปรแกรมใหม่</dt>
        <dd>${hb && hb.restart_required ? `<span style="color:var(--fail)">ต้องเปิดใหม่</span>` : "ไม่ต้อง (ตรงรุ่น)"}</dd>
        <dt>เวลาสัญญาณล่าสุด</dt>
        <dd><span class="mono-tag">${esc(hb ? hb.updated_at : "-")}</span> (PID: ${esc(hb ? hb.pid : "-")})</dd>
        <dt>ตรวจไฟล์ถูกแก้หน้างาน</dt>
        <dd>${drift.length ? `<span style="color:var(--fail)">พบไฟล์ถูกแก้: ${esc(drift.join(", "))}</span>` : "✓ ไฟล์ทุกตัวตรงตาม Manifest"}</dd>
      </dl>
    `;
  }

  function renderGovernance() {
    document.getElementById("modelsCardsContainer").innerHTML = appState.models
      .map((m) => {
        const ds = (m.training || {}).dataset || {};
        const ev = (m.evaluation || {}).result || {};
        const perClass = ev.per_class || {};
        const lin = m.lineage || { releases: [], sites: [] };
        return `
        <div class="model-card-block">
          <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px">
            <div>
              <strong style="font-size:1.05rem">${esc(m.name)} รุ่น ${esc(m.version)}</strong>
              <span class="mono-tag" style="margin-left:8px">${esc(m.task)} · ${esc(m.framework)}</span>
            </div>
            <div>
              ${badge(m.status)}
              <span class="mono-tag">ความเสี่ยง: ${esc(m.risk_level)}</span>
            </div>
          </div>
          <p style="margin:8px 0;font-size:13.5px">${esc(m.intended_use)}</p>
          <div style="font-size:12.5px;color:var(--ink-muted)">
            <strong>ข้อจำกัดที่ทราบ:</strong> ${esc(m.known_limitations)}
          </div>

          <div class="lineage-chain">
            <div>
              <div style="font-size:11.5px;color:var(--ink-muted)">1. จุดติดตั้งที่ใช้งานอยู่</div>
              <strong>${lin.sites.length ? esc(lin.sites.join(", ")) : "ยังไม่มีเครื่องใช้งาน"}</strong>
            </div>
            <div>
              <div style="font-size:11.5px;color:var(--ink-muted)">2. รุ่นซอฟต์แวร์ที่บรรจุ</div>
              <strong>${lin.releases.map((v) => `<span class="mono-tag">${esc(v)}</span>`).join(" ") || "-"}</strong>
            </div>
            <div>
              <div style="font-size:11.5px;color:var(--ink-muted)">3. ผู้เทรน ≠ ผู้อนุมัติ (FR-G8)</div>
              <div>เทรนโดย: <code>${esc((m.training || {}).trained_by)}</code></div>
              <div>อนุมัติโดย: <code>${esc(m.approved_by)}</code></div>
            </div>
            <div>
              <div style="font-size:11.5px;color:var(--ink-muted)">4. ชุดข้อมูล &amp; ความแม่นยำ Golden</div>
              <div>Dataset: <code>${esc(ds.name)}@${esc(ds.version)}</code></div>
              <div>Accuracy: <strong>${ev.accuracy !== undefined ? (ev.accuracy * 100).toFixed(1) + "%" : "-"}</strong>
              (${Object.entries(perClass).map(([k, v]) => `${esc(k)}:${(v * 100).toFixed(0)}%`).join(", ")})</div>
            </div>
          </div>
        </div>`;
      })
      .join("");

    document.getElementById("datasetsGalleryContainer").innerHTML = appState.datasets
      .map(
        (d) => `
        <div class="dataset-block">
          <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap">
            <div>
              <strong>${esc(d.name)} รุ่น ${esc(d.version)}</strong>
              <span class="mono-tag" style="margin-left:8px">วัตถุประสงค์: ${esc(d.purpose)}</span>
            </div>
            <div style="font-size:12.5px;color:var(--ink-muted)">
              จำนวนภาพ: <strong>${esc((d.counts || {}).images || 0)}</strong> ภาพ ·
              สร้างโดย <code>${esc(d.created_by)}</code> · กำกับป้ายโดย <code>${esc(d.labeled_by)}</code>
            </div>
          </div>
          <div class="thumb-grid">
            ${(d.sample_images || [])
              .map(
                (img) => `
                <div class="thumb-item">
                  <img src="/dataset-images/${encodeURIComponent(d.name)}/${encodeURIComponent(d.version)}/${encodeURIComponent(img)}"
                       alt="${esc(img)}" loading="lazy">
                  <div>${esc(img)}</div>
                </div>`
              )
              .join("")}
          </div>
        </div>`
      )
      .join("");
  }

  function renderReports() {
    const tbody = document.querySelector("#reportsTable tbody");
    tbody.innerHTML = appState.events
      .map(
        (ev, idx) => `
        <tr data-idx="${idx}">
          <td><span class="mono-tag">${esc(ev.report_id)}</span></td>
          <td><strong>${esc(ev.site)}</strong></td>
          <td>${esc(ev.action)}</td>
          <td><span class="mono-tag">${esc(ev.from_version || "-")} → ${esc(ev.to_version || "-")}</span></td>
          <td>${badge(ev.result)}</td>
          <td><small>${esc(ev.windows_user)}</small></td>
          <td><small>${esc(ev.finished_at)}</small></td>
        </tr>`
      )
      .join("");

    tbody.querySelectorAll("tr").forEach((tr) => {
      tr.addEventListener("click", () => {
        const item = appState.events[Number(tr.dataset.idx)];
        document.getElementById("reportJsonViewer").textContent = JSON.stringify(
          item,
          null,
          2
        );
      });
    });
    if (appState.events.length && document.getElementById("reportJsonViewer").textContent.startsWith("คลิก")) {
      document.getElementById("reportJsonViewer").textContent = JSON.stringify(
        appState.events[0],
        null,
        2
      );
    }
  }

  function renderDevops() {
    const gp = appState.git.platform;
    const ga = appState.git.application;
    const renderRepo = (title, g) => `
      <div style="border:1px solid var(--line);border-radius:6px;padding:12px;margin-bottom:12px">
        <div style="display:flex;justify-content:space-between;flex-wrap:wrap">
          <strong>${esc(title)}</strong>
          <span class="mono-tag">${esc(g.path)}</span>
        </div>
        <div style="font-size:12.5px;margin-top:6px">
          Branch: <code>${esc(g.branch)}</code> ·
          Tags: ${(g.tags || []).map((t) => `<span class="mono-tag">${esc(t)}</span>`).join(" ") || "-"} ·
          Remote: <code>${esc(g.origin || "ยังไม่ได้ผูก origin")}</code>
        </div>
        <ul style="margin:8px 0 0;padding-left:18px;font-size:12px;color:var(--ink-muted)">
          ${(g.commits || [])
            .slice(0, 3)
            .map((c) => `<li><code>${esc(c.hash)}</code> ${esc(c.subject)} (${esc(c.date)})</li>`)
            .join("")}
        </ul>
      </div>`;
    document.getElementById("gitReposSummary").innerHTML =
      renderRepo("1. Platform Repo (iot-release-hub)", gp) +
      renderRepo("2. Application Repo (box-inspect)", ga);
  }

  // Event Listeners
  document.querySelectorAll(".tab-btn").forEach((btn) => {
    btn.addEventListener("click", () => switchTab(btn.dataset.tab));
  });

  document.querySelectorAll("#siteFilterBar .chip").forEach((chip) => {
    chip.addEventListener("click", () => {
      siteFilter = chip.dataset.filter;
      document
        .querySelectorAll("#siteFilterBar .chip")
        .forEach((c) => c.classList.toggle("active", c === chip));
      renderOverview();
    });
  });

  document.getElementById("btnRefreshAll").addEventListener("click", async () => {
    await fetchState();
    showToast("ซิงก์ข้อมูลทุกส่วนเรียบร้อยแล้ว");
  });

  document.getElementById("publishChannelForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const payload = {
      channel: document.getElementById("pubChannel").value,
      version: document.getElementById("pubVersion").value,
      published_by: document.getElementById("pubApprover").value,
      notes: document.getElementById("pubNotes").value,
      rollback: document.getElementById("pubRollback").checked,
    };
    const res = await fetch("/api/portal/channels/publish", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    const out = await res.json();
    if (out.ok) {
      showToast(out.message);
      await fetchState();
    } else {
      showToast(out.error || "ประกาศรุ่นไม่สำเร็จ", true);
    }
  });

  async function triggerOperator(action, extra = {}) {
    const res = await fetch("/api/portal/operator/action", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ action, ...extra }),
    });
    const out = await res.json();
    if (out.ok) {
      showToast(out.message || "ดำเนินการเรียบร้อย");
      await fetchState();
    } else {
      showToast(out.error || out.message || "ดำเนินการไม่สำเร็จ", true);
    }
  }

  document
    .getElementById("btnOpCheck")
    .addEventListener("click", () => triggerOperator("check"));
  document
    .getElementById("btnOpInstall")
    .addEventListener("click", () => triggerOperator("install"));
  document
    .getElementById("btnOpRollback")
    .addEventListener("click", () => triggerOperator("rollback"));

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
      showToast(
        vOut.error ? `${vOut.error.code}: ${vOut.error.message}` : "ไฟล์ชุดอัปเดตไม่ผ่านการตรวจสอบ",
        true
      );
      return;
    }
    await triggerOperator("install_file", { file_path: fp });
  });

  async function runVerification(kind) {
    const box = document.getElementById("verifyOutputBox");
    box.textContent = "กำลังตรวจสอบระบบ...";
    const res = await fetch("/api/portal/verify", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ kind }),
    });
    const out = await res.json();
    box.textContent = JSON.stringify(out, null, 2);
    showToast(
      out.ok ? "ผลการตรวจสอบผ่านทุกข้อ" : "พบข้อผิดพลาดในการตรวจสอบ",
      !out.ok
    );
  }

  document
    .getElementById("btnVerifyAll")
    .addEventListener("click", () => runVerification("all"));
  document
    .getElementById("btnVerifyGovernance")
    .addEventListener("click", () => runVerification("governance"));

  document.getElementById("githubPushForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const outBox = document.getElementById("ghPushOutput");
    outBox.hidden = false;
    outBox.textContent = "กำลังส่งโค้ดและ Tags ขึ้น GitHub...";
    const res = await fetch("/api/portal/github/push", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        platform_url: document.getElementById("ghPlatformUrl").value,
        app_url: document.getElementById("ghAppUrl").value,
      }),
    });
    const out = await res.json();
    outBox.textContent = out.output || JSON.stringify(out, null, 2);
    showToast(
      out.ok ? "ส่งโค้ดขึ้น GitHub สำเร็จ" : "ส่งขึ้น GitHub ไม่สำเร็จ (ตรวจสอบว่าสร้าง Repo บนเว็บหรือยัง)",
      !out.ok
    );
    await fetchState();
  });

  fetchState();
})();
