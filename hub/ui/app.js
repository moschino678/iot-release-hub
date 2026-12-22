/* Release Hub Modern Read-Only SPA with RBAC & 30s Real-Time Auto-Refresh */
(function () {
  "use strict";

  const REFRESH_SECONDS = 30;

  let currentLang = window.localStorage.getItem("rhub_lang") || "th";
  let currentTheme = window.localStorage.getItem("rhub_theme") || "light";

  const I18N = {
    th: {
      nav_overview: "ภาพรวมจุดติดตั้ง",
      nav_releases: "รุ่นทั้งหมด",
      nav_models: "Model และ Dataset",
      nav_events: "ประวัติเหตุการณ์",
      nav_admin: "ตั้งค่าและจัดการระบบ",
      refresh: "รีเฟรช",
      pause: "พัก",
      resume: "เปิดอัตโนมัติ",
      profile: "โปรไฟล์",
      logout: "ออกจากระบบ",
      readonly: "ดูอย่างเดียว (Read-Only)",
      admin_mode: "ผู้ดูแลระบบ (จัดการได้)",
    },
    en: {
      nav_overview: "Fleet Overview",
      nav_releases: "Releases",
      nav_models: "Models & Datasets",
      nav_events: "Event History",
      nav_admin: "Admin & Settings",
      refresh: "Refresh",
      pause: "Pause",
      resume: "Resume",
      profile: "Profile",
      logout: "Logout",
      readonly: "Read-Only",
      admin_mode: "Admin (Manage)",
    },
  };

  function t(key) {
    return (I18N[currentLang] && I18N[currentLang][key]) || I18N.th[key] || key;
  }

  function applyTheme(theme) {
    currentTheme = theme;
    document.documentElement.setAttribute("data-theme", theme);
    window.localStorage.setItem("rhub_theme", theme);
    const btn = document.getElementById("btn-theme");
    if (btn) btn.textContent = theme === "dark" ? "Light" : "Dark";
  }

  function applyLanguage(lang) {
    currentLang = lang;
    window.localStorage.setItem("rhub_lang", lang);
    const btnLang = document.getElementById("btn-lang");
    if (btnLang) btnLang.textContent = lang === "th" ? "EN" : "ไทย";
    const map = [
      ['a[data-nav="overview"] span', "nav_overview"],
      ['a[data-nav="releases"] span', "nav_releases"],
      ['a[data-nav="models"] span', "nav_models"],
      ['a[data-nav="events"] span', "nav_events"],
      ['a[data-nav="admin"] span', "nav_admin"],
    ];
    map.forEach(function (pair) {
      document.querySelectorAll(".hub-chrome " + pair[0]).forEach(function (n) {
        n.textContent = t(pair[1]);
      });
    });
    const rSpan = document.querySelector("#btn-refresh span");
    if (rSpan) rSpan.textContent = t("refresh");
    const pBtn = document.getElementById("btn-profile");
    if (pBtn) pBtn.textContent = t("profile");
    const lBtn = document.getElementById("btn-logout");
    if (lBtn) lBtn.textContent = t("logout");
    const modePill = document.getElementById("mode-pill");
    if (modePill) {
      modePill.textContent = currentUser.admin_actions_enabled ? t("admin_mode") : t("readonly");
    }
  }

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

  const topLoader = document.getElementById("top-loader");
  const appSelect = document.getElementById("app-selector");
  const breadcrumb = document.getElementById("breadcrumb");
  const viewRoot = document.getElementById("hub-view");
  const lastUpdatedEl = document.getElementById("last-updated");
  const countdownText = document.getElementById("countdown-text");
  const countdownBar = document.getElementById("countdown-bar");
  const liveDot = document.getElementById("live-dot");
  const btnRefresh = document.getElementById("btn-refresh");
  const refreshIcon = document.getElementById("refresh-icon");
  const btnToggleAuto = document.getElementById("btn-toggle-auto");

  let activeApp = null;
  let currentUser = {
    username: "guest",
    role: "admin",
    label_th: "ผู้ดูแลระบบ",
    permissions: ["overview", "sites", "releases", "models", "events"],
    allowed_sites: [],
  };
  let autoEnabled = true;
  let secondsLeft = REFRESH_SECONDS;
  let isFetching = false;

  function el(tag, cls, text) {
    const node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text !== undefined && text !== null) node.textContent = String(text);
    return node;
  }

  function hasPerm(perm) {
    return (currentUser.permissions || []).indexOf(perm) !== -1;
  }

  function setLoading(loading) {
    isFetching = loading;
    if (loading) {
      topLoader.className = "top-loader loading";
      refreshIcon.classList.add("spinning");
    } else {
      topLoader.className = "top-loader done";
      refreshIcon.classList.remove("spinning");
      setTimeout(function () {
        if (!isFetching) topLoader.className = "top-loader";
      }, 280);
    }
  }

  function formatTimeNow() {
    const d = new Date();
    const pad = function (n) {
      return n < 10 ? "0" + n : String(n);
    };
    return pad(d.getHours()) + ":" + pad(d.getMinutes()) + ":" + pad(d.getSeconds());
  }

  function makeBadge(code) {
    const b = el("span", "badge badge-" + code);
    b.appendChild(el("span", "", STATUS_GLYPH[code] || "•"));
    b.appendChild(el("span", "", STATUS_TEXT[code] || code));
    return b;
  }

  function makeMetricCard(label, num, desc, numCls, accentCls, iconText, iconCls) {
    const c = el("div", "card " + (accentCls || ""));
    const head = el("div", "metric-head");
    head.appendChild(el("div", "label", label));
    if (iconText) {
      head.appendChild(el("span", "metric-ico " + (iconCls || "ico-brand"), iconText));
    }
    c.appendChild(head);
    c.appendChild(el("div", "metric-num " + (numCls || ""), num));
    c.appendChild(el("div", "caption", desc));
    return c;
  }

  async function getJson(url) {
    const resp = await fetch(url, { cache: "no-store" });
    const data = await resp.json();
    if (!resp.ok) {
      const err = new Error((data && data.error && data.error.message) || "HTTP " + resp.status);
      err.status = resp.status;
      throw err;
    }
    return data;
  }

  async function postJson(url, payload, method) {
    const resp = await fetch(url, {
      method: method || "POST",
      headers: { "Content-Type": "application/json" },
      body: payload !== undefined ? JSON.stringify(payload) : undefined,
      cache: "no-store",
    });
    const data = await resp.json();
    if (!resp.ok) {
      const err = new Error((data && data.error && data.error.message) || "HTTP " + resp.status);
      err.status = resp.status;
      throw err;
    }
    return data;
  }

  function navigate(path) {
    window.history.pushState({}, "", path);
    route(true);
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
    document.querySelectorAll(".nav-link, .m-tab").forEach(function (link) {
      link.classList.toggle("active", link.getAttribute("data-nav") === key);
    });
  }

  function applyUserProfile(me) {
    currentUser = me;
    document.getElementById("user-name").textContent = me.username || "guest";
    document.getElementById("user-avatar").textContent = (me.username || "G").slice(0, 1).toUpperCase();
    document.getElementById("user-role").textContent = me.label_th || me.role;
    const scopeEl = document.getElementById("user-scope");
    if (me.allowed_sites && me.allowed_sites.length > 0) {
      scopeEl.textContent = "ขอบเขตสิทธิ์: " + me.allowed_sites.join(", ");
    } else {
      scopeEl.textContent = "ขอบเขตสิทธิ์: ทุกจุดติดตั้ง";
    }
    document.querySelectorAll(".nav-menu li[data-perm], .mobile-tabbar a[data-perm]").forEach(function (node) {
      const perm = node.getAttribute("data-perm");
      node.style.display = hasPerm(perm) ? "" : "none";
    });
    const adminNav = document.getElementById("nav-admin-item");
    const mAdminNav = document.getElementById("m-nav-admin");
    const modePill = document.getElementById("mode-pill");
    if (me.admin_actions_enabled) {
      if (adminNav) adminNav.style.display = "";
      if (mAdminNav) mAdminNav.style.display = "";
      if (modePill) {
        modePill.textContent = "ผู้ดูแลระบบ (จัดการได้)";
        modePill.classList.add("admin-mode");
      }
    } else {
      if (adminNav) adminNav.style.display = "none";
      if (mAdminNav) mAdminNav.style.display = "none";
      if (modePill) {
        modePill.textContent = "ดูอย่างเดียว (Read-Only)";
        modePill.classList.remove("admin-mode");
      }
    }
  }

  function renderForbidden(msg) {
    viewRoot.textContent = "";
    viewRoot.appendChild(
      el("div", "forbidden-box", "ไม่มีสิทธิ์เข้าถึงหน้านี้: " + (msg || "บทบาทของคุณไม่ได้รับอนุญาต"))
    );
  }

  function renderSkeleton() {
    viewRoot.textContent = "";
    const grid = el("section", "summary-grid");
    for (let i = 0; i < 4; i++) {
      const c = el("div", "card");
      c.appendChild(el("div", "skeleton"));
      grid.appendChild(c);
    }
    viewRoot.appendChild(grid);
  }

  async function renderOverview() {
    highlightNav("overview");
    breadcrumb.textContent = "ภาพรวมจุดติดตั้ง";
    const data = await getJson("/api/apps/" + encodeURIComponent(activeApp) + "/overview");
    viewRoot.textContent = "";

    const counts = data.counts || {};
    const total = counts.total || 0;
    const okCount = counts.current || 0;
    const updCount = counts.update_available || 0;
    const failCount = (counts.failed || 0) + (counts.restart_required || 0);
    const silentCount = counts.silent || 0;
    const pct = total > 0 ? Math.round((okCount / total) * 100) : 0;

    // Executive Hero Banner
    const hero = el("section", "hero-banner");
    const hLeft = el("div");
    hLeft.appendChild(
      el("div", "hero-kicker", "● สวัสดีคุณ " + (currentUser.username || "guest") + " · " + (currentUser.label_th || currentUser.role))
    );
    hLeft.appendChild(el("h1", "hero-title", "ศูนย์ควบคุมและติดตามรุ่น · " + activeApp));
    hLeft.appendChild(
      el("div", "hero-sub", "ตรวจสอบสถานะจุดติดตั้ง CiRA CORE, รุ่นที่อนุมัติ และความปลอดภัยแบบเรียลไทม์")
    );
    hero.appendChild(hLeft);

    const hRing = el("div", "hero-ring");
    const hStat = el("div");
    hStat.appendChild(el("div", "hero-pct", pct + "%"));
    hStat.appendChild(el("div", "hero-pct-sub", "ตรงรุ่น " + okCount + " จาก " + total + " จุด"));
    hRing.appendChild(hStat);
    hero.appendChild(hRing);
    viewRoot.appendChild(hero);

    // Compliance progress bar card
    const barCard = el("section", "card health-bar-card");
    const barHead = el("div", "health-bar-head");
    barHead.appendChild(el("div", "label", "สัดส่วนสถานะจุดติดตั้งทั้งหมด"));
    barHead.appendChild(el("div", "health-pct", pct + "% ตรงรุ่น"));
    barCard.appendChild(barHead);

    const track = el("div", "progress-track");
    if (total > 0) {
      [
        ["prog-ok", okCount],
        ["prog-warn", updCount],
        ["prog-fail", failCount],
        ["prog-silent", silentCount],
      ].forEach(function (pair) {
        if (pair[1] > 0) {
          const s = el("div", "prog-seg " + pair[0]);
          s.style.width = ((pair[1] / total) * 100).toFixed(1) + "%";
          track.appendChild(s);
        }
      });
    }
    barCard.appendChild(track);
    viewRoot.appendChild(barCard);

    const grid = el("section", "summary-grid");
    grid.appendChild(
      makeMetricCard("จุดติดตั้งทั้งหมด", total, "ในขอบเขตสิทธิ์ของคุณ", "", "card-accent-brand", "◎", "ico-brand")
    );
    grid.appendChild(
      makeMetricCard("ตรงรุ่น", okCount, "ใช้รุ่นตามที่อนุมัติแล้ว", "metric-ok", "card-accent-ok", "✓", "ico-ok")
    );
    grid.appendChild(
      makeMetricCard("มีรุ่นใหม่", updCount, "รอกดอัปเดตหน้างาน", "metric-warn", "card-accent-warn", "↑", "ico-warn")
    );
    grid.appendChild(
      makeMetricCard(
        "ต้องดำเนินการ",
        failCount + silentCount,
        "ล้มเหลว ไม่รายงาน หรือรอเปิดใหม่",
        "metric-fail",
        "card-accent-fail",
        "!",
        "ico-fail"
      )
    );
    viewRoot.appendChild(grid);

    if ((data.channels || []).length > 0) {
      const chGrid = el("section", "summary-grid");
      data.channels.forEach(function (ch) {
        const card = el("div", "card");
        card.appendChild(el("span", "ch-pill " + ch.channel, ch.channel));
        const v = el("div", "ver-tag", ch.version || "—");
        v.style.margin = "10px 0 8px";
        card.appendChild(v);
        card.appendChild(
          el("div", "caption", "อนุมัติโดย " + (ch.published_by || "—") + " · " + ch.sites + " จุดติดตั้ง")
        );
        chGrid.appendChild(card);
      });
      viewRoot.appendChild(chGrid);
    }

    // Interactive Search + Status Filter Toolbar
    const allSites = data.sites || [];
    let filterStatus = "all";
    let searchQuery = "";

    const toolbar = el("div", "toolbar");
    const searchBox = el("input", "search-input");
    searchBox.type = "search";
    searchBox.placeholder = "ค้นหาชื่อจุดติดตั้ง, กลุ่ม หรือผู้ดูแล...";
    toolbar.appendChild(searchBox);

    const chipsWrap = el("div", "filter-chips");
    const chipDefs = [
      ["all", "ทั้งหมด (" + allSites.length + ")"],
      ["current", "ตรงรุ่น (" + okCount + ")"],
      ["update_available", "มีรุ่นใหม่ (" + updCount + ")"],
      ["action", "ต้องดำเนินการ (" + (failCount + silentCount) + ")"],
    ];

    const wrap = el("div", "table-wrap");
    const tbl = el("table");
    const thead = el("thead");
    const hr = el("tr");
    ["จุดติดตั้ง", "กลุ่ม", "รุ่นปัจจุบัน", "รุ่นที่ประกาศ", "สถานะ", "รายงานล่าสุด", "ผู้ดูแล"].forEach(
      function (h) {
        hr.appendChild(el("th", "", h));
      }
    );
    thead.appendChild(hr);
    tbl.appendChild(thead);
    const tbody = el("tbody");
    tbl.appendChild(tbody);
    wrap.appendChild(tbl);

    function renderRows() {
      tbody.textContent = "";
      const q = searchQuery.toLowerCase();
      const filtered = allSites.filter(function (s) {
        if (filterStatus === "current" && s.status !== "current") return false;
        if (filterStatus === "update_available" && s.status !== "update_available") return false;
        if (
          filterStatus === "action" &&
          s.status !== "failed" &&
          s.status !== "silent" &&
          s.status !== "restart_required"
        ) {
          return false;
        }
        if (q) {
          const hay = (s.site + " " + s.channel + " " + (s.owner || "")).toLowerCase();
          if (hay.indexOf(q) === -1) return false;
        }
        return true;
      });
      if (filtered.length === 0) {
        const tr = el("tr");
        const td = el("td", "caption", "ไม่พบจุดติดตั้งที่ตรงกับเงื่อนไขที่เลือก");
        td.colSpan = 7;
        td.style.textAlign = "center";
        td.style.padding = "24px";
        tr.appendChild(td);
        tbody.appendChild(tr);
        return;
      }
      filtered.forEach(function (s) {
        const tr = el("tr");
        const tdSite = el("td");
        tdSite.appendChild(spaLink(s.site, "/sites/" + encodeURIComponent(s.site)));
        if (s.has_drift) {
          tdSite.appendChild(el("span", "badge badge-failed", "มีการแก้ไฟล์"));
        }
        tr.appendChild(tdSite);
        const tdCh = el("td");
        tdCh.appendChild(el("span", "ch-pill " + s.channel, s.channel));
        tr.appendChild(tdCh);
        tr.appendChild(el("td", "mono", s.current_version || "—"));
        tr.appendChild(el("td", "mono", s.target_version || "—"));
        const tdSt = el("td");
        tdSt.appendChild(makeBadge(s.status));
        tr.appendChild(tdSt);
        tr.appendChild(el("td", "mono", s.last_report_at || "—"));
        tr.appendChild(el("td", "", s.owner || "—"));
        tbody.appendChild(tr);
      });
    }

    chipDefs.forEach(function (def) {
      const btn = el("button", "chip" + (def[0] === "all" ? " active" : ""), def[1]);
      btn.type = "button";
      btn.addEventListener("click", function () {
        filterStatus = def[0];
        chipsWrap.querySelectorAll(".chip").forEach(function (c) {
          c.classList.remove("active");
        });
        btn.classList.add("active");
        renderRows();
      });
      chipsWrap.appendChild(btn);
    });
    toolbar.appendChild(chipsWrap);
    searchBox.addEventListener("input", function () {
      searchQuery = searchBox.value.trim();
      renderRows();
    });

    viewRoot.appendChild(toolbar);
    renderRows();
    viewRoot.appendChild(wrap);
  }

  async function renderSiteDetail(siteId) {
    highlightNav("overview");
    breadcrumb.textContent = "จุดติดตั้ง / " + siteId;
    const data = await getJson(
      "/api/apps/" + encodeURIComponent(activeApp) + "/sites/" + encodeURIComponent(siteId)
    );
    viewRoot.textContent = "";

    const head = el("div", "page-header");
    const left = el("div");
    left.appendChild(el("h1", "page-title", data.site));
    left.appendChild(
      el("div", "page-sub", "กลุ่ม " + data.channel + " · ผู้ดูแล " + (data.owner || "—"))
    );
    head.appendChild(left);
    head.appendChild(makeBadge(data.status));
    viewRoot.appendChild(head);

    const grid = el("section", "summary-grid");
    grid.appendChild(makeMetricCard("รุ่นปัจจุบัน", data.current_version || "—", "ที่เครื่องหน้างานกำลังรัน"));
    grid.appendChild(makeMetricCard("รุ่นที่ประกาศ", data.target_version || "—", "เป้าหมายของกลุ่ม " + data.channel));
    grid.appendChild(makeMetricCard("CiRA CORE Build", data.cira_core_build || "—", "เลข build ที่รายงานล่าสุด"));
    viewRoot.appendChild(grid);

    const wrap = el("div", "table-wrap");
    const tbl = el("table");
    const thead = el("thead");
    const hr = el("tr");
    ["เวลา", "การกระทำ", "จากรุ่น", "ไปรุ่น", "ผลลัพธ์", "ผู้ดำเนินการ"].forEach(function (h) {
      hr.appendChild(el("th", "", h));
    });
    thead.appendChild(hr);
    tbl.appendChild(thead);
    const tbody = el("tbody");
    (data.events || []).forEach(function (ev) {
      const tr = el("tr");
      tr.appendChild(el("td", "mono", ev.finished_at || "—"));
      tr.appendChild(el("td", "", ev.action));
      tr.appendChild(el("td", "mono", ev.from_version || "—"));
      tr.appendChild(el("td", "mono", ev.to_version || "—"));
      const tdRes = el("td");
      tdRes.appendChild(makeBadge(ev.result));
      tr.appendChild(tdRes);
      tr.appendChild(el("td", "mono", ev.windows_user || "—"));
      tbody.appendChild(tr);
    });
    tbl.appendChild(tbody);
    wrap.appendChild(tbl);
    viewRoot.appendChild(wrap);
  }

  async function renderReleases() {
    highlightNav("releases");
    breadcrumb.textContent = "รุ่นทั้งหมด (Releases)";
    if (!hasPerm("releases")) return renderForbidden();
    const data = await getJson("/api/apps/" + encodeURIComponent(activeApp) + "/releases");
    viewRoot.textContent = "";
    viewRoot.appendChild(el("h1", "page-title", "รุ่นทั้งหมด · " + activeApp));

    const wrap = el("div", "table-wrap");
    const tbl = el("table");
    const thead = el("thead");
    const hr = el("tr");
    ["เวอร์ชัน", "เวลาสร้าง", "Git Commit", "กลุ่มที่ประกาศ", "จุดที่ใช้งาน", "Pipeline Run"].forEach(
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
      tr.appendChild(el("td", "mono", r.built_at || "—"));
      tr.appendChild(el("td", "mono", (r.git_commit || "").slice(0, 10) || "—"));
      tr.appendChild(el("td", "", (r.channels || []).join(", ") || "—"));
      tr.appendChild(el("td", "", String(r.sites_using || 0) + " จุด"));
      const tdRun = el("td");
      if (r.pipeline_run && r.pipeline_run.indexOf("http") === 0) {
        const a = el("a", "", "เปิดดู Pipeline ↗");
        a.href = r.pipeline_run;
        a.target = "_blank";
        a.rel = "noopener noreferrer";
        tdRun.appendChild(a);
      } else {
        tdRun.textContent = "—";
      }
      tr.appendChild(tdRun);
      tbody.appendChild(tr);
    });
    tbl.appendChild(tbody);
    wrap.appendChild(tbl);
    viewRoot.appendChild(wrap);
  }

  async function renderModels() {
    highlightNav("models");
    breadcrumb.textContent = "Model และ Dataset";
    if (!hasPerm("models")) return renderForbidden();
    const data = await getJson("/api/apps/" + encodeURIComponent(activeApp) + "/models");
    viewRoot.textContent = "";
    viewRoot.appendChild(el("h1", "page-title", "ทะเบียน Model และ Dataset · " + activeApp));

    const wrap = el("div", "table-wrap");
    const tbl = el("table");
    const thead = el("thead");
    const hr = el("tr");
    ["Model", "รุ่น", "สถานะ", "ระดับความเสี่ยง", "Dataset ที่ใช้", "ความแม่นยำ", "จุดที่ใช้งาน"].forEach(
      function (h) {
        hr.appendChild(el("th", "", h));
      }
    );
    thead.appendChild(hr);
    tbl.appendChild(thead);
    const tbody = el("tbody");
    (data.models || []).forEach(function (m) {
      const tr = el("tr");
      tr.appendChild(el("td", "", m.name));
      tr.appendChild(el("td", "mono", m.version));
      const tdS = el("td");
      tdS.appendChild(makeBadge(m.status));
      tr.appendChild(tdS);
      tr.appendChild(el("td", "", m.risk_level || "—"));
      const ds = m.dataset || {};
      tr.appendChild(el("td", "mono", ds.name ? ds.name + "@" + ds.version : "—"));
      tr.appendChild(
        el("td", "mono", m.accuracy !== null && m.accuracy !== undefined ? (m.accuracy * 100).toFixed(1) + "%" : "—")
      );
      tr.appendChild(el("td", "", String(m.sites_using || 0) + " จุด"));
      tbody.appendChild(tr);
    });
    tbl.appendChild(tbody);
    wrap.appendChild(tbl);
    viewRoot.appendChild(wrap);
  }

  async function renderEvents() {
    highlightNav("events");
    breadcrumb.textContent = "ประวัติเหตุการณ์";
    if (!hasPerm("events")) return renderForbidden();
    const data = await getJson("/api/apps/" + encodeURIComponent(activeApp) + "/events?limit=100");
    viewRoot.textContent = "";
    viewRoot.appendChild(el("h1", "page-title", "ประวัติเหตุการณ์ทั้งหมด · " + activeApp));

    const wrap = el("div", "table-wrap");
    const tbl = el("table");
    const thead = el("thead");
    const hr = el("tr");
    ["เวลา", "จุดติดตั้ง", "การกระทำ", "จากรุ่น", "ไปรุ่น", "ผลลัพธ์", "ผู้ดำเนินการ"].forEach(
      function (h) {
        hr.appendChild(el("th", "", h));
      }
    );
    thead.appendChild(hr);
    tbl.appendChild(thead);
    const tbody = el("tbody");
    (data.events || []).forEach(function (ev) {
      const tr = el("tr");
      tr.appendChild(el("td", "mono", ev.finished_at || "—"));
      const tdS = el("td");
      tdS.appendChild(spaLink(ev.site, "/sites/" + encodeURIComponent(ev.site)));
      tr.appendChild(tdS);
      tr.appendChild(el("td", "", ev.action));
      tr.appendChild(el("td", "mono", ev.from_version || "—"));
      tr.appendChild(el("td", "mono", ev.to_version || "—"));
      const tdR = el("td");
      tdR.appendChild(makeBadge(ev.result));
      tr.appendChild(tdR);
      tr.appendChild(el("td", "mono", ev.windows_user || "—"));
      tbody.appendChild(tr);
    });
    tbl.appendChild(tbody);
    wrap.appendChild(tbl);
    viewRoot.appendChild(wrap);
  }

  async function renderAdmin() {
    highlightNav("admin");
    breadcrumb.textContent = "จัดการระบบ (Admin)";
    if (!currentUser.admin_actions_enabled) {
      return renderForbidden("เฉพาะผู้ดูแลระบบ (Admin) เท่านั้นที่เข้าหน้านี้ได้");
    }

    const results = await Promise.all([
      getJson("/api/admin/users"),
      getJson("/api/admin/settings"),
      getJson("/api/apps/" + encodeURIComponent(activeApp) + "/releases"),
      getJson("/api/apps/" + encodeURIComponent(activeApp) + "/overview"),
    ]);
    const usersData = results[0];
    const settingsData = results[1];
    const relsData = results[2];
    const ovData = results[3];

    viewRoot.textContent = "";
    viewRoot.appendChild(el("h1", "page-title", "จัดการระบบ (Admin Control Center)"));

    // 0. Factory / Site Management Card (Add / Edit / Delete Sites)
    const siteCard = el("section", "card");
    siteCard.appendChild(el("h2", "card-title", "จัดการโรงงานและจุดติดตั้ง (" + activeApp + ")"));
    const sForm = el("div", "admin-grid");
    const sf1 = el("div", "form-row");
    sf1.appendChild(el("label", "", "รหัสจุดติดตั้ง / โรงงาน (Site ID)"));
    const sIdInp = el("input", "form-input");
    sIdInp.placeholder = "เช่น plant-c-line-1";
    sf1.appendChild(sIdInp);

    const sf2 = el("div", "form-row");
    sf2.appendChild(el("label", "", "กลุ่มจุดติดตั้ง (Channel)"));
    const sChSel = el("select", "form-select");
    ["staging", "pilot", "production"].forEach(function (c) {
      const o = el("option", "", c);
      o.value = c;
      sChSel.appendChild(o);
    });
    sChSel.value = "production";
    sf2.appendChild(sChSel);

    const sf3 = el("div", "form-row");
    sf3.appendChild(el("label", "", "ผู้ดูแลจุดติดตั้ง (Owner)"));
    const sOwnInp = el("input", "form-input");
    sOwnInp.placeholder = "เช่น วิศวกรโรงงาน C";
    sf3.appendChild(sOwnInp);

    const sf4 = el("div", "form-row");
    sf4.appendChild(el("label", "", "รายละเอียดโรงงาน / สายพาน"));
    const sDescInp = el("input", "form-input");
    sDescInp.placeholder = "เช่น สายพานตรวจคุณภาพบรรจุภัณฑ์ C1";
    sf4.appendChild(sDescInp);

    sForm.appendChild(sf1);
    sForm.appendChild(sf2);
    sForm.appendChild(sf3);
    sForm.appendChild(sf4);
    siteCard.appendChild(sForm);

    const sMsg = el("div");
    const btnAddSite = el("button", "btn-primary", "เพิ่ม / อัปเดตจุดติดตั้ง");
    btnAddSite.type = "button";
    btnAddSite.addEventListener("click", async function () {
      sMsg.textContent = "";
      try {
        await postJson("/api/admin/sites", {
          app: activeApp,
          site: sIdInp.value,
          channel: sChSel.value,
          owner: sOwnInp.value,
          description: sDescInp.value,
        });
        await renderAdmin();
      } catch (e) {
        sMsg.appendChild(el("div", "toast-err", e.message));
      }
    });
    const sAct = el("div", "form-actions");
    sAct.appendChild(btnAddSite);
    siteCard.appendChild(sAct);
    siteCard.appendChild(sMsg);

    const sWrap = el("div", "table-wrap");
    sWrap.style.marginTop = "14px";
    const sTbl = el("table");
    const sHead = el("thead");
    const sHr = el("tr");
    ["จุดติดตั้ง", "กลุ่ม", "ผู้ดูแล", "รุ่นปัจจุบัน", "จัดการ"].forEach(function (h) {
      sHr.appendChild(el("th", "", h));
    });
    sHead.appendChild(sHr);
    sTbl.appendChild(sHead);
    const sBody = el("tbody");
    (ovData.sites || []).forEach(function (st) {
      const tr = el("tr");
      tr.appendChild(el("td", "mono", st.site));
      const tdCh = el("td");
      tdCh.appendChild(el("span", "ch-pill " + st.channel, st.channel));
      tr.appendChild(tdCh);
      tr.appendChild(el("td", "", st.owner || "—"));
      tr.appendChild(el("td", "mono", st.current_version || "—"));
      const tdOp = el("td");
      const delS = el("button", "btn-danger", "ลบ");
      delS.type = "button";
      delS.addEventListener("click", async function () {
        await postJson(
          "/api/admin/sites/" + encodeURIComponent(activeApp) + "/" + encodeURIComponent(st.site),
          undefined,
          "DELETE"
        );
        await renderAdmin();
      });
      tdOp.appendChild(delS);
      tr.appendChild(tdOp);
      sBody.appendChild(tr);
    });
    sTbl.appendChild(sBody);
    sWrap.appendChild(sTbl);
    siteCard.appendChild(sWrap);
    viewRoot.appendChild(siteCard);

    const grid = el("div", "admin-grid");

    // 1. Channel Promote / Rollback card
    const chCard = el("section", "card");
    chCard.appendChild(el("h2", "card-title", "ประกาศรุ่น / ย้อนรุ่นของกลุ่ม (" + activeApp + ")"));
    const chRow = el("div", "form-row");
    chRow.appendChild(el("label", "", "กลุ่มจุดติดตั้ง (Channel)"));
    const chSel = el("select", "form-select");
    ["staging", "pilot", "production"].forEach(function (c) {
      const o = el("option", "", c);
      o.value = c;
      chSel.appendChild(o);
    });
    chRow.appendChild(chSel);
    chCard.appendChild(chRow);

    const verRow = el("div", "form-row");
    verRow.appendChild(el("label", "", "เลือกรุ่นใน Release Store"));
    const verSel = el("select", "form-select");
    (relsData.releases || []).forEach(function (r) {
      const o = el("option", "", r.version);
      o.value = r.version;
      verSel.appendChild(o);
    });
    verRow.appendChild(verSel);
    chCard.appendChild(verRow);

    const noteRow = el("div", "form-row");
    noteRow.appendChild(el("label", "", "หมายเหตุถึงพนักงานหน้างาน"));
    const noteInp = el("input", "form-input");
    noteInp.placeholder = "เช่น อนุมัติรุ่นใหม่ใช้งานจริง";
    noteRow.appendChild(noteInp);
    chCard.appendChild(noteRow);

    const rbLbl = el("label", "form-check");
    const rbChk = document.createElement("input");
    rbChk.type = "checkbox";
    rbLbl.appendChild(rbChk);
    rbLbl.appendChild(el("span", "", "ย้อนรุ่นกลับเป็นเวอร์ชันเก่า (Rollback)"));
    chCard.appendChild(rbLbl);

    const chMsg = el("div");
    const btnPub = el("button", "btn-primary", "ประกาศรุ่นลง Release Store");
    btnPub.type = "button";
    btnPub.addEventListener("click", async function () {
      chMsg.textContent = "";
      try {
        await postJson("/api/admin/channels/publish", {
          app: activeApp,
          channel: chSel.value,
          version: verSel.value,
          notes: noteInp.value,
          rollback: rbChk.checked,
        });
        chMsg.appendChild(
          el("div", "toast-ok", "ประกาศรุ่น " + verSel.value + " ให้กลุ่ม " + chSel.value + " สำเร็จ!")
        );
      } catch (e) {
        chMsg.appendChild(el("div", "toast-err", e.message));
      }
    });
    const chAct = el("div", "form-actions");
    chAct.appendChild(btnPub);
    chCard.appendChild(chAct);
    chCard.appendChild(chMsg);
    grid.appendChild(chCard);

    // 2. Settings & Rescan card
    const setCard = el("section", "card");
    setCard.appendChild(el("h2", "card-title", "ตั้งค่าระบบและการสแกนข้อมูล"));
    const silRow = el("div", "form-row");
    silRow.appendChild(el("label", "", "เกณฑ์ถือว่าไม่รายงาน (วัน)"));
    const silInp = el("input", "form-input");
    silInp.type = "number";
    silInp.min = "1";
    silInp.value = String(settingsData.silent_after_days || 7);
    silRow.appendChild(silInp);
    setCard.appendChild(silRow);

    const intRow = el("div", "form-row");
    intRow.appendChild(el("label", "", "รอบสแกน Release Store เบื้องหลัง (วินาที)"));
    const intInp = el("input", "form-input");
    intInp.type = "number";
    intInp.min = "5";
    intInp.value = String(settingsData.ingest_interval_sec || 60);
    intRow.appendChild(intInp);
    setCard.appendChild(intRow);

    const setMsg = el("div");
    const btnSaveSet = el("button", "btn-primary", "บันทึกการตั้งค่า");
    btnSaveSet.type = "button";
    btnSaveSet.addEventListener("click", async function () {
      setMsg.textContent = "";
      try {
        await postJson("/api/admin/settings", {
          silent_after_days: Number(silInp.value),
          ingest_interval_sec: Number(intInp.value),
        });
        setMsg.appendChild(el("div", "toast-ok", "บันทึกการตั้งค่าเรียบร้อย!"));
      } catch (e) {
        setMsg.appendChild(el("div", "toast-err", e.message));
      }
    });

    const btnRescan = el("button", "btn-ghost", "สแกน Release Store ทันที");
    btnRescan.type = "button";
    btnRescan.addEventListener("click", async function () {
      setMsg.textContent = "";
      try {
        await postJson("/api/admin/rescan", {});
        setMsg.appendChild(el("div", "toast-ok", "สแกนข้อมูลจาก Release Store เรียบร้อย!"));
      } catch (e) {
        setMsg.appendChild(el("div", "toast-err", e.message));
      }
    });

    const setAct = el("div", "form-actions");
    setAct.appendChild(btnSaveSet);
    setAct.appendChild(btnRescan);
    setCard.appendChild(setAct);
    setCard.appendChild(setMsg);
    grid.appendChild(setCard);
    viewRoot.appendChild(grid);

    // 3. RBAC Users Management card
    const uCard = el("section", "card");
    uCard.appendChild(el("h2", "card-title", "จัดการบัญชีผู้ใช้และสิทธิ์ (RBAC)"));

    const uForm = el("div", "admin-grid");
    const f1 = el("div", "form-row");
    f1.appendChild(el("label", "", "ชื่อผู้ใช้ (Username)"));
    const uNameInp = el("input", "form-input");
    uNameInp.placeholder = "เช่น owner_a";
    f1.appendChild(uNameInp);

    const f2 = el("div", "form-row");
    f2.appendChild(el("label", "", "รหัสผ่าน (เว้นว่างถ้าแก้สิทธิ์ผู้ใช้เดิม)"));
    const uPwdInp = el("input", "form-input");
    uPwdInp.type = "password";
    f2.appendChild(uPwdInp);

    const f3 = el("div", "form-row");
    f3.appendChild(el("label", "", "บทบาท (Role)"));
    const uRoleSel = el("select", "form-select");
    (usersData.roles || ["admin", "supervisor", "auditor", "site_owner", "operator"]).forEach(
      function (r) {
        const o = el("option", "", r);
        o.value = r;
        uRoleSel.appendChild(o);
      }
    );
    f3.appendChild(uRoleSel);

    const f4 = el("div", "form-row");
    f4.appendChild(el("label", "", "จุดติดตั้งที่เข้าถึงได้ (คั่นด้วย , หรือเว้นว่าง = ทุกจุด)"));
    const uSitesInp = el("input", "form-input");
    uSitesInp.placeholder = "เช่น plant-a-line-1";
    f4.appendChild(uSitesInp);

    uForm.appendChild(f1);
    uForm.appendChild(f2);
    uForm.appendChild(f3);
    uForm.appendChild(f4);
    uCard.appendChild(uForm);

    const uMsg = el("div");
    const btnAddU = el("button", "btn-primary", "เพิ่ม / อัปเดตผู้ใช้");
    btnAddU.type = "button";
    btnAddU.addEventListener("click", async function () {
      uMsg.textContent = "";
      try {
        await postJson("/api/admin/users", {
          username: uNameInp.value,
          password: uPwdInp.value,
          role: uRoleSel.value,
          sites: uSitesInp.value,
        });
        await renderAdmin();
      } catch (e) {
        uMsg.appendChild(el("div", "toast-err", e.message));
      }
    });
    const uAct = el("div", "form-actions");
    uAct.appendChild(btnAddU);
    uCard.appendChild(uAct);
    uCard.appendChild(uMsg);

    const uWrap = el("div", "table-wrap");
    uWrap.style.marginTop = "16px";
    const uTbl = el("table");
    const uHead = el("thead");
    const uHr = el("tr");
    ["ชื่อผู้ใช้", "บทบาท", "ขอบเขตจุดติดตั้ง", "จัดการ"].forEach(function (h) {
      uHr.appendChild(el("th", "", h));
    });
    uHead.appendChild(uHr);
    uTbl.appendChild(uHead);
    const uBody = el("tbody");
    (usersData.users || []).forEach(function (u) {
      const tr = el("tr");
      tr.appendChild(el("td", "mono", u.username));
      tr.appendChild(el("td", "", u.label_th || u.role));
      tr.appendChild(el("td", "mono", (u.sites && u.sites.length) ? u.sites.join(", ") : "ทุกจุดติดตั้ง"));
      const tdOp = el("td");
      if (u.username !== currentUser.username) {
        const delBtn = el("button", "btn-danger", "ลบ");
        delBtn.type = "button";
        delBtn.addEventListener("click", async function () {
          await postJson("/api/admin/users/" + encodeURIComponent(u.username), undefined, "DELETE");
          await renderAdmin();
        });
        tdOp.appendChild(delBtn);
      } else {
        tdOp.appendChild(el("span", "caption", "บัญชีปัจจุบัน"));
      }
      tr.appendChild(tdOp);
      uBody.appendChild(tr);
    });
    uTbl.appendChild(uBody);
    uWrap.appendChild(uTbl);
    uCard.appendChild(uWrap);
    viewRoot.appendChild(uCard);
  }

  async function route(showSkeleton) {
    if (!activeApp) return;
    if (showSkeleton) renderSkeleton();
    setLoading(true);
    try {
      const path = window.location.pathname;
      if (path.indexOf("/sites/") === 0) {
        await renderSiteDetail(decodeURIComponent(path.slice(7)));
      } else if (path === "/releases") {
        await renderReleases();
      } else if (path === "/models") {
        await renderModels();
      } else if (path === "/events") {
        await renderEvents();
      } else if (path === "/admin") {
        await renderAdmin();
      } else {
        await renderOverview();
      }
      lastUpdatedEl.textContent = "อัปเดตล่าสุด " + formatTimeNow();
    } catch (err) {
      if (err && err.status === 403) {
        renderForbidden(err.message);
      } else {
        viewRoot.textContent = "";
        viewRoot.appendChild(el("div", "forbidden-box", "ไม่สามารถโหลดข้อมูลได้: " + err.message));
      }
    } finally {
      setLoading(false);
      secondsLeft = REFRESH_SECONDS;
      updateCountdownUi();
    }
  }

  function updateCountdownUi() {
    if (!autoEnabled) {
      countdownText.textContent = "พักการรีเฟรชอัตโนมัติ";
      countdownBar.style.width = "0%";
      liveDot.classList.add("paused");
      btnToggleAuto.textContent = "เปิดอัตโนมัติ";
      return;
    }
    liveDot.classList.remove("paused");
    btnToggleAuto.textContent = "พัก";
    countdownText.textContent = "รีเฟรชใน " + secondsLeft + " วิ";
    countdownBar.style.width = ((secondsLeft / REFRESH_SECONDS) * 100).toFixed(1) + "%";
  }

  setInterval(function () {
    if (!autoEnabled || isFetching || !activeApp) return;
    secondsLeft -= 1;
    if (secondsLeft <= 0) {
      route(false);
    } else {
      updateCountdownUi();
    }
  }, 1000);

  btnRefresh.addEventListener("click", function () {
    route(false);
  });
  btnToggleAuto.addEventListener("click", function () {
    autoEnabled = !autoEnabled;
    if (autoEnabled) secondsLeft = REFRESH_SECONDS;
    updateCountdownUi();
  });

  // Theme & Language Toggles
  const btnTheme = document.getElementById("btn-theme");
  if (btnTheme) {
    btnTheme.addEventListener("click", function () {
      applyTheme(currentTheme === "dark" ? "light" : "dark");
    });
  }
  const btnLang = document.getElementById("btn-lang");
  if (btnLang) {
    btnLang.addEventListener("click", function () {
      applyLanguage(currentLang === "th" ? "en" : "th");
    });
  }

  // Profile Modal & Logout (Switch Account)
  const profileModal = document.getElementById("profile-modal");
  const profileInfo = document.getElementById("profile-info");
  const profileMsg = document.getElementById("profile-msg");
  const inpNewPwd = document.getElementById("inp-new-pwd");

  function openProfileModal() {
    if (!profileModal) return;
    profileMsg.textContent = "";
    inpNewPwd.value = "";
    profileInfo.textContent =
      "บัญชี: " +
      (currentUser.username || "guest") +
      " · บทบาท: " +
      (currentUser.label_th || currentUser.role);
    profileModal.style.display = "flex";
  }

  async function doLogout() {
    // Force browser to clear cached Basic Auth credentials and re-prompt login
    try {
      await fetch("/api/me", {
        headers: { Authorization: "Basic " + btoa("logout:logout") },
        cache: "no-store",
      });
    } catch (_e) {
      // ignore
    }
    window.location.reload();
  }

  const btnProfile = document.getElementById("btn-profile");
  if (btnProfile) btnProfile.addEventListener("click", openProfileModal);
  const btnCloseProfile = document.getElementById("btn-close-profile");
  if (btnCloseProfile) {
    btnCloseProfile.addEventListener("click", function () {
      profileModal.style.display = "none";
    });
  }
  const btnSaveProfile = document.getElementById("btn-save-profile");
  if (btnSaveProfile) {
    btnSaveProfile.addEventListener("click", async function () {
      profileMsg.textContent = "";
      try {
        await postJson("/api/me/profile", { new_password: inpNewPwd.value });
        profileMsg.appendChild(
          el("div", "toast-ok", "เปลี่ยนรหัสผ่านสำเร็จ! กรุณาล็อกอินใหม่ด้วยรหัสผ่านใหม่")
        );
        inpNewPwd.value = "";
      } catch (e) {
        profileMsg.appendChild(el("div", "toast-err", e.message));
      }
    });
  }
  const btnLogout = document.getElementById("btn-logout");
  if (btnLogout) btnLogout.addEventListener("click", doLogout);
  const btnModalLogout = document.getElementById("btn-modal-logout");
  if (btnModalLogout) btnModalLogout.addEventListener("click", doLogout);

  applyTheme(currentTheme);
  applyLanguage(currentLang);

  document.querySelectorAll(".nav-link, .m-tab").forEach(function (a) {
    a.addEventListener("click", function (ev) {
      ev.preventDefault();
      navigate(a.getAttribute("href"));
    });
  });

  appSelect.addEventListener("change", function () {
    activeApp = appSelect.value;
    route(true);
  });

  window.addEventListener("popstate", function () {
    route(false);
  });

  async function boot() {
    setLoading(true);
    try {
      const me = await getJson("/api/me");
      applyUserProfile(me);
      const appsData = await getJson("/api/apps");
      const apps = appsData.apps || [];
      appSelect.textContent = "";
      apps.forEach(function (a) {
        const opt = el("option", "", a.name);
        opt.value = a.name;
        appSelect.appendChild(opt);
      });
      if (apps.length > 0) {
        activeApp = apps[0].name;
        appSelect.value = activeApp;
        await route(true);
      } else {
        viewRoot.textContent = "";
        viewRoot.appendChild(el("div", "card", "ยังไม่มีข้อมูลแอปพลิเคชันใน Release Store"));
      }
    } catch (err) {
      viewRoot.textContent = "";
      viewRoot.appendChild(el("div", "forbidden-box", "เชื่อมต่อ Hub ไม่สำเร็จ: " + err.message));
    } finally {
      setLoading(false);
    }
  }

  boot();
})();
