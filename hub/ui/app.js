/* Release Hub Read-Only Dashboard SPA (Vanilla JS, XSS-safe textContent) */
(function () {
  "use strict";

  const STATUS_TEXT = {
    current: "ตรงรุ่น",
    update_available: "มีรุ่นใหม่",
    restart_required: "รอเปิดใหม่",
    failed: "ล้มเหลว",
    silent: "ไม่รายงาน",
    approved: "อนุมัติแล้ว",
    experimental: "ทดลอง",
    retired: "เลิกใช้",
    success: "สำเร็จ",
    rolled_back: "ย้อนกลับอัตโนมัติ",
    interrupted: "ถูกขัดจังหวะ",
  };

  const STATUS_GLYPH = {
    current: "✓",
    approved: "✓",
    success: "✓",
    update_available: "↑",
    experimental: "↑",
    restart_required: "↻",
    failed: "▲",
    rolled_back: "▲",
    retired: "▲",
    silent: "◌",
    interrupted: "◌",
  };

  const appSelect = document.getElementById("app-selector");
  const breadcrumb = document.getElementById("breadcrumb");
  const viewRoot = document.getElementById("hub-view");
  let activeApp = null;

  function el(tag, cls, text) {
    const node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text !== undefined && text !== null) node.textContent = String(text);
    return node;
  }

  function makeBadge(code) {
    const b = el("span", "badge badge-" + code);
    b.appendChild(el("span", "", STATUS_GLYPH[code] || "•"));
    b.appendChild(el("span", "", STATUS_TEXT[code] || code));
    return b;
  }

  function makeMetricCard(label, num, desc) {
    const c = el("div", "card");
    c.appendChild(el("div", "label", label));
    c.appendChild(el("div", "metric-num", num));
    c.appendChild(el("div", "caption", desc));
    return c;
  }

  async function getJson(url) {
    const resp = await fetch(url);
    return resp.json();
  }

  function navigate(path) {
    window.history.pushState({}, "", path);
    route();
  }

  function spaLink(label, href, extraCls) {
    const a = el("a", "row-link " + (extraCls || ""), label);
    a.href = href;
    a.addEventListener("click", function (ev) {
      ev.preventDefault();
      navigate(href);
    });
    return a;
  }

  function highlightNav(key) {
    document.querySelectorAll(".nav-link").forEach(function (link) {
      link.classList.toggle("active", link.getAttribute("data-nav") === key);
    });
  }

  async function renderOverview() {
    highlightNav("overview");
    breadcrumb.textContent = "ภาพรวมจุดติดตั้ง";
    const data = await getJson("/api/apps/" + encodeURIComponent(activeApp) + "/overview");
    viewRoot.textContent = "";
    viewRoot.appendChild(el("h1", "page-title", "ภาพรวมจุดติดตั้ง (" + activeApp + ")"));

    const counts = data.counts || {};
    const actionRequired =
      (counts.failed || 0) + (counts.silent || 0) + (counts.restart_required || 0);
    const grid = el("section", "summary-grid");
    grid.appendChild(makeMetricCard("จุดติดตั้งทั้งหมด", counts.total || 0, "ลงทะเบียนในระบบ"));
    grid.appendChild(makeMetricCard("ตรงรุ่น", counts.current || 0, "ใช้รุ่นตามที่อนุมัติ"));
    grid.appendChild(makeMetricCard("มีรุ่นใหม่", counts.update_available || 0, "รอกดอัปเดตหน้างาน"));
    grid.appendChild(makeMetricCard("ต้องดำเนินการ", actionRequired, "ล้มเหลว ไม่รายงาน หรือรอเปิดใหม่"));
    viewRoot.appendChild(grid);

    const chGrid = el("section", "summary-grid");
    (data.channels || []).forEach(function (ch) {
      const card = el("div", "card");
      card.appendChild(el("div", "label", "กลุ่ม " + ch.channel));
      const v = el("div", "ver-tag", ch.version || "—");
      v.style.margin = "8px 0";
      card.appendChild(v);
      card.appendChild(
        el(
          "div",
          "caption",
          "อนุมัติโดย " + (ch.published_by || "—") + " · " + ch.sites + " จุดติดตั้ง"
        )
      );
      chGrid.appendChild(card);
    });
    viewRoot.appendChild(chGrid);

    const tw = el("div", "table-wrap");
    const tbl = el("table");
    const thead = el("thead");
    const hr = el("tr");
    ["จุดติดตั้ง", "สถานะ", "กลุ่ม", "รุ่นปัจจุบัน", "รุ่นที่ประกาศ", "รายงานล่าสุด", "ผู้รับผิดชอบ"].forEach(
      function (h) {
        hr.appendChild(el("th", "", h));
      }
    );
    thead.appendChild(hr);
    tbl.appendChild(thead);

    const tbody = el("tbody");
    (data.sites || []).forEach(function (s) {
      const tr = el("tr");
      const tdSite = el("td");
      tdSite.appendChild(spaLink(s.site, "/sites/" + encodeURIComponent(s.site), "mono"));
      if (s.has_drift) {
        const driftSpan = el("span", "badge badge-failed", "ไฟล์ถูกแก้");
        driftSpan.style.marginLeft = "8px";
        tdSite.appendChild(driftSpan);
      }
      tr.appendChild(tdSite);
      const tdSt = el("td");
      tdSt.appendChild(makeBadge(s.status));
      tr.appendChild(tdSt);
      tr.appendChild(el("td", "", s.channel));
      const tdCur = el("td");
      tdCur.appendChild(el("span", "ver-tag", s.current_version || "—"));
      tr.appendChild(tdCur);
      const tdTar = el("td");
      tdTar.appendChild(el("span", "ver-tag", s.target_version || "—"));
      tr.appendChild(tdTar);
      tr.appendChild(el("td", "caption", s.last_report_at || "ไม่เคยรายงาน"));
      tr.appendChild(el("td", "", s.owner || "—"));
      tbody.appendChild(tr);
    });
    tbl.appendChild(tbody);
    tw.appendChild(tbl);
    viewRoot.appendChild(tw);
  }

  async function renderSiteDetail(siteName) {
    highlightNav("overview");
    breadcrumb.textContent = "ภาพรวมจุดติดตั้ง / " + siteName;
    const data = await getJson(
      "/api/apps/" + encodeURIComponent(activeApp) + "/sites/" + encodeURIComponent(siteName)
    );
    viewRoot.textContent = "";
    viewRoot.appendChild(el("h1", "page-title", "จุดติดตั้ง " + siteName));

    const infoCard = el("div", "card");
    infoCard.appendChild(el("div", "card-header", "ข้อมูลเครื่องและรุ่นปัจจุบัน"));
    [
      ["สถานะ", data.status],
      ["กลุ่มรับรุ่น", data.channel],
      ["รุ่นปัจจุบัน", data.current_version || "—"],
      ["รุ่นที่ประกาศ", data.target_version || "—"],
      ["รุ่น CiRA CORE", data.cira_core_build || "—"],
      ["ผู้รับผิดชอบ", data.owner || "—"],
      ["ไฟล์ที่ถูกแก้ที่หน้างาน", (data.drift || []).join(", ") || "ไม่พบการแก้ไข"],
    ].forEach(function (row) {
      const line = el("div", "kv-line");
      line.appendChild(el("span", "label", row[0]));
      if (row[0] === "สถานะ") {
        line.appendChild(makeBadge(row[1]));
      } else {
        line.appendChild(el("span", "mono", row[1]));
      }
      infoCard.appendChild(line);
    });
    viewRoot.appendChild(infoCard);

    viewRoot.appendChild(renderEventsTable(data.events || []));
  }

  async function renderReleases() {
    highlightNav("releases");
    breadcrumb.textContent = "รุ่นทั้งหมด";
    const data = await getJson("/api/apps/" + encodeURIComponent(activeApp) + "/releases");
    viewRoot.textContent = "";
    viewRoot.appendChild(el("h1", "page-title", "รายการรุ่นที่เผยแพร่"));

    const tw = el("div", "table-wrap");
    const tbl = el("table");
    const thead = el("thead");
    const hr = el("tr");
    ["รุ่น", "กลุ่มที่ประกาศ", "จุดที่ใช้อยู่", "ผลชุดภาพมาตรฐาน", "รหัส Commit", "เวลาสร้าง", "Pipeline"].forEach(
      function (h) {
        hr.appendChild(el("th", "", h));
      }
    );
    thead.appendChild(hr);
    tbl.appendChild(thead);

    const tbody = el("tbody");
    (data.releases || []).forEach(function (r) {
      const tr = el("tr");
      const tdV = el("td");
      tdV.appendChild(el("span", "ver-tag", r.version));
      tr.appendChild(tdV);
      tr.appendChild(el("td", "", (r.channels || []).join(", ") || "—"));
      tr.appendChild(el("td", "mono", String(r.sites_using)));
      const acc =
        r.golden_result && r.golden_result.accuracy !== undefined
          ? Math.round(r.golden_result.accuracy * 100) + "%"
          : "—";
      tr.appendChild(el("td", "mono", acc));
      tr.appendChild(el("td", "mono", (r.git_commit || "").slice(0, 10)));
      tr.appendChild(el("td", "caption", r.built_at || "—"));
      const tdP = el("td");
      if (r.pipeline_run) {
        const ext = el("a", "row-link", "ดูประวัติ Build");
        ext.href = r.pipeline_run;
        ext.target = "_blank";
        ext.rel = "noopener noreferrer";
        tdP.appendChild(ext);
      } else {
        tdP.textContent = "—";
      }
      tr.appendChild(tdP);
      tbody.appendChild(tr);
    });
    tbl.appendChild(tbody);
    tw.appendChild(tbl);
    viewRoot.appendChild(tw);
  }

  async function renderModels(selectedName, selectedVer) {
    highlightNav("models");
    breadcrumb.textContent = "การกำกับดูแล Model และ Dataset";
    const data = await getJson("/api/apps/" + encodeURIComponent(activeApp) + "/models");
    const models = data.models || [];
    viewRoot.textContent = "";
    viewRoot.appendChild(el("h1", "page-title", "ทะเบียน AI Model และเส้นทางย้อนกลับ"));

    const split = el("div", "split-lineage");
    const tw = el("div", "table-wrap");
    const tbl = el("table");
    const thead = el("thead");
    const hr = el("tr");
    ["Model", "สถานะ", "ความเสี่ยง", "Dataset", "ความแม่นยำ", "จุดที่ใช้"].forEach(function (h) {
      hr.appendChild(el("th", "", h));
    });
    thead.appendChild(hr);
    tbl.appendChild(thead);

    const activeModel =
      models.find(function (m) {
        return m.name === selectedName && m.version === selectedVer;
      }) || models[0];

    const tbody = el("tbody");
    models.forEach(function (m) {
      const isSel = activeModel && m.name === activeModel.name && m.version === activeModel.version;
      const tr = el("tr", isSel ? "selected-row" : "");
      const tdName = el("td");
      tdName.appendChild(
        spaLink(
          m.name + " v" + m.version,
          "/models/" + encodeURIComponent(m.name) + "/" + encodeURIComponent(m.version),
          "mono"
        )
      );
      tr.appendChild(tdName);
      const tdSt = el("td");
      tdSt.appendChild(makeBadge(m.status));
      tr.appendChild(tdSt);
      tr.appendChild(el("td", "", m.risk_level));
      tr.appendChild(
        el("td", "mono", (m.dataset.name || "—") + "@" + (m.dataset.version || "—"))
      );
      tr.appendChild(
        el("td", "mono", m.accuracy !== null && m.accuracy !== undefined ? Math.round(m.accuracy * 100) + "%" : "—")
      );
      tr.appendChild(el("td", "mono", String(m.sites_using)));
      tbody.appendChild(tr);
    });
    tbl.appendChild(tbody);
    tw.appendChild(tbl);
    split.appendChild(tw);

    const lineageCard = el("div", "card");
    lineageCard.appendChild(el("div", "card-header", "เส้นทางย้อนกลับ (Lineage Traceability)"));
    if (activeModel) {
      const detail = await getJson(
        "/api/apps/" +
          encodeURIComponent(activeApp) +
          "/models/" +
          encodeURIComponent(activeModel.name) +
          "/" +
          encodeURIComponent(activeModel.version)
      );
      const lin = detail.lineage || {};
      const trn = detail.training || {};
      const ds = lin.dataset || {};
      const ev = detail.evaluation || {};
      [
        ["จุดติดตั้งที่ใช้งานอยู่", (lin.sites || []).join(", ") || "ไม่มี"],
        ["รุ่น Release ที่อ้างอิง", (lin.releases || []).join(", ") || "—"],
        ["Model", detail.name + " รุ่น " + detail.version + " (" + detail.family || trn.family + ")"],
        ["ผลทดสอบชุดมาตรฐาน", ev.result ? Math.round(ev.result.accuracy * 100) + "%" : "—"],
        ["Dataset ที่ใช้เทรน", (ds.name || "—") + " รุ่น " + (ds.version || "—") + " (" + (ds.images || 0) + " ภาพ)"],
        ["ผู้เทรน", trn.trained_by || "—"],
        ["ผู้อนุมัติ Model", detail.approved_by || "—"],
        ["มีภาพบุคคล (PDPA)", ds.contains_people ? "มี" : "ไม่มี"],
      ].forEach(function (pair) {
        const line = el("div", "kv-line");
        line.appendChild(el("span", "label", pair[0]));
        line.appendChild(el("span", "mono", pair[1]));
        lineageCard.appendChild(line);
      });
    } else {
      lineageCard.appendChild(el("p", "caption", "ยังไม่มีทะเบียน Model ในระบบ"));
    }
    split.appendChild(lineageCard);
    viewRoot.appendChild(split);
  }

  function renderEventsTable(events) {
    const tw = el("div", "table-wrap");
    const tbl = el("table");
    const thead = el("thead");
    const hr = el("tr");
    ["เวลา", "จุดติดตั้ง", "การกระทำ", "ผลลัพธ์", "จากรุ่น → ไปรุ่น", "บัญชีผู้สั่งงาน", "รหัสข้อผิดพลาด"].forEach(
      function (h) {
        hr.appendChild(el("th", "", h));
      }
    );
    thead.appendChild(hr);
    tbl.appendChild(thead);

    const tbody = el("tbody");
    events.forEach(function (ev) {
      const tr = el("tr");
      tr.appendChild(el("td", "caption", ev.finished_at));
      tr.appendChild(el("td", "mono", ev.site));
      tr.appendChild(el("td", "mono", ev.action));
      const tdRes = el("td");
      tdRes.appendChild(makeBadge(ev.result));
      tr.appendChild(tdRes);
      tr.appendChild(
        el("td", "mono", (ev.from_version || "—") + " → " + (ev.to_version || ev.current_version || "—"))
      );
      tr.appendChild(el("td", "mono", ev.windows_user || "—"));
      tr.appendChild(el("td", "mono", ev.error_code || "—"));
      tbody.appendChild(tr);
    });
    tbl.appendChild(tbody);
    tw.appendChild(tbl);
    return tw;
  }

  async function renderAllEvents() {
    highlightNav("events");
    breadcrumb.textContent = "ประวัติเหตุการณ์ทั้งหมด";
    viewRoot.textContent = "";
    viewRoot.appendChild(el("h1", "page-title", "ประวัติการติดตั้งและตรวจสอบ"));

    const bar = el("div", "filter-bar");
    const selResult = el("select", "filter-select");
    [
      ["", "ผลลัพธ์ทั้งหมด"],
      ["success", "สำเร็จ"],
      ["rolled_back", "ย้อนกลับอัตโนมัติ"],
      ["failed", "ล้มเหลว"],
      ["interrupted", "ถูกขัดจังหวะ"],
    ].forEach(function (opt) {
      const o = el("option", "", opt[1]);
      o.value = opt[0];
      selResult.appendChild(o);
    });
    bar.appendChild(selResult);
    viewRoot.appendChild(bar);

    const container = el("div");
    viewRoot.appendChild(container);

    async function reloadEvents() {
      let url = "/api/apps/" + encodeURIComponent(activeApp) + "/events";
      if (selResult.value) url += "?result=" + encodeURIComponent(selResult.value);
      const data = await getJson(url);
      container.textContent = "";
      container.appendChild(renderEventsTable(data.events || []));
    }

    selResult.addEventListener("change", reloadEvents);
    await reloadEvents();
  }

  async function route() {
    if (!activeApp) return;
    const p = window.location.pathname;
    if (p.startsWith("/sites/")) {
      const siteId = decodeURIComponent(p.slice("/sites/".length));
      await renderSiteDetail(siteId);
    } else if (p.startsWith("/releases")) {
      await renderReleases();
    } else if (p.startsWith("/models/")) {
      const parts = p.slice("/models/".length).split("/");
      await renderModels(decodeURIComponent(parts[0] || ""), decodeURIComponent(parts[1] || ""));
    } else if (p === "/models") {
      await renderModels(null, null);
    } else if (p === "/events") {
      await renderAllEvents();
    } else {
      await renderOverview();
    }
  }

  document.querySelectorAll(".nav-link").forEach(function (link) {
    link.addEventListener("click", function (ev) {
      ev.preventDefault();
      navigate(link.getAttribute("href"));
    });
  });

  appSelect.addEventListener("change", function () {
    activeApp = appSelect.value;
    route();
  });

  window.addEventListener("popstate", route);

  (async function boot() {
    const data = await getJson("/api/apps");
    const apps = data.apps || [];
    appSelect.textContent = "";
    apps.forEach(function (a) {
      const opt = el("option", "", a.name);
      opt.value = a.name;
      appSelect.appendChild(opt);
    });
    if (apps.length > 0) {
      activeApp = apps[0].name;
      await route();
    } else {
      viewRoot.appendChild(el("p", "", "ยังไม่มีข้อมูลงานในที่เก็บรุ่นส่วนกลาง"));
    }
  })();
})();
