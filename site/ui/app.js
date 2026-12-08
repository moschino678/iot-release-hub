/* Site Updater Frontend Controller (Vanilla JS, zero external requests, XSS-safe textContent) */
(function () {
  "use strict";

  const params = new URLSearchParams(window.location.search);
  const bodyToken = document.body.getAttribute("data-token") || "";
  const token =
    bodyToken && bodyToken !== "__UPDATER_TOKEN__" ? bodyToken : params.get("t") || "";

  let latestStatus = null;
  let pollTimer = null;
  let unverifiedConfirmed = false;

  const elSite = document.getElementById("rail-site");
  const elChannel = document.getElementById("rail-channel");
  const elBuild = document.getElementById("rail-build");
  const elUpdated = document.getElementById("rail-updated");
  const elStore = document.getElementById("rail-store");
  const elTitle = document.getElementById("screen-title");
  const elBody = document.getElementById("dynamic-body");
  const elSecondary = document.getElementById("secondary-actions");
  const elPrimary = document.getElementById("primary-btn");

  const rbDialog = document.getElementById("revert-dialog");
  const rbDesc = document.getElementById("rb-desc");
  const rbConfirm = document.getElementById("rb-confirm");
  const rbCancel = document.getElementById("rb-cancel");

  const fileDialog = document.getElementById("file-dialog");
  const fileInput = document.getElementById("file-path-input");
  const fileWarning = document.getElementById("file-warning");
  const fileWarningText = document.getElementById("file-warning-text");
  const fdCancel = document.getElementById("fd-cancel");
  const fdSubmit = document.getElementById("fd-submit");

  async function apiCall(path, method, payload) {
    const opts = {
      method: method || "GET",
      headers: {
        "X-Updater-Token": token,
      },
    };
    if (payload !== undefined) {
      opts.headers["Content-Type"] = "application/json";
      opts.body = JSON.stringify(payload);
    }
    const resp = await fetch(path, opts);
    let data = null;
    try {
      data = await resp.json();
    } catch (_err) {
      data = null;
    }
    return { status: resp.status, data: data };
  }

  function makeEl(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined && text !== null) node.textContent = String(text);
    return node;
  }

  function formatTime(isoStr) {
    if (!isoStr) return "—";
    const d = new Date(isoStr);
    if (Number.isNaN(d.getTime())) return String(isoStr);
    return d.toLocaleString("th-TH");
  }

  function createKvCard(headerText, rows) {
    const card = makeEl("section", "card");
    card.appendChild(makeEl("div", "card-header", headerText));
    rows.forEach(function (pair) {
      const row = makeEl("div", "kv-row");
      row.appendChild(makeEl("span", "kv-key", pair[0]));
      const val = makeEl("span", pair[2] ? "kv-val mono" : "kv-val", pair[1]);
      row.appendChild(val);
      card.appendChild(row);
    });
    return card;
  }

  function renderErrorCard(errObj, reportId) {
    const wrap = document.createDocumentFragment();
    const banner = makeEl("div", "banner banner-fail");
    const msgCol = makeEl("div");
    msgCol.appendChild(makeEl("strong", "", errObj.message || "เกิดข้อผิดพลาดระหว่างดำเนินการ"));
    banner.appendChild(msgCol);
    wrap.appendChild(banner);

    const rows = [
      ["สภาพของเครื่อง", errObj.machine_state || "เครื่องยังใช้รุ่นเดิม", false],
      ["สิ่งที่ต้องทำต่อ", errObj.next_action || "แจ้งผู้ดูแลระบบ", false],
    ];
    if (errObj.code) rows.push(["รหัสข้อผิดพลาด", errObj.code, true]);
    if (reportId) rows.push(["รหัสรายงาน", reportId, true]);
    wrap.appendChild(createKvCard("รายละเอียดและแนวทางแก้ไข", rows));
    return wrap;
  }

  function renderSteps(steps) {
    const frag = document.createDocumentFragment();
    const doneCount = (steps || []).filter(function (s) {
      return s.state === "done";
    }).length;
    const total = (steps || []).length || 6;
    const pct = Math.round((doneCount / total) * 100);

    const track = makeEl("div", "progress-track");
    const fill = makeEl("div", "progress-fill");
    fill.style.width = pct + "%";
    track.appendChild(fill);
    frag.appendChild(track);

    const ul = makeEl("ul", "step-list");
    (steps || []).forEach(function (st) {
      const li = makeEl("li", "step-item");
      const dot = makeEl("span", "step-dot step-" + st.state);
      if (st.state === "done") dot.textContent = "✓";
      else if (st.state === "running") dot.textContent = "•";
      else if (st.state === "failed") dot.textContent = "×";
      li.appendChild(dot);
      li.appendChild(makeEl("span", "", st.label));
      ul.appendChild(li);
    });
    frag.appendChild(ul);
    return frag;
  }

  function openRollbackModal(prevVer) {
    rbDesc.textContent = "ต้องการเปลี่ยนกลับไปใช้รุ่น " + prevVer + " ที่ติดตั้งไว้ในเครื่องหรือไม่";
    rbConfirm.textContent = "กลับไปรุ่น " + prevVer;
    rbDialog.classList.remove("hidden");
    rbConfirm.focus();
  }

  function openFileModal() {
    unverifiedConfirmed = false;
    fileWarning.classList.add("hidden");
    fdSubmit.textContent = "เริ่มติดตั้งจากไฟล์";
    fileDialog.classList.remove("hidden");
    fileInput.focus();
  }

  async function quitWindow() {
    try {
      await apiCall("/api/quit", "POST");
    } catch (_e) {
      /* ignore */
    }
    window.close();
  }

  function renderStatus(st) {
    latestStatus = st;
    elSite.textContent = st.site || "—";
    elChannel.textContent = st.channel || "—";
    elBuild.textContent = st.cira_core_build || "ไม่พบข้อมูล";
    elUpdated.textContent = formatTime(st.last_updated_at);

    if (st.store_reachable) {
      elStore.className = "store-pill store-online";
      elStore.textContent = "เชื่อมต่อปกติ";
    } else {
      elStore.className = "store-pill store-offline";
      elStore.textContent = "ติดต่อที่เก็บรุ่นไม่ได้";
    }

    elBody.textContent = "";
    elSecondary.textContent = "";
    elPrimary.className = "btn-primary hidden";
    elPrimary.onclick = null;

    function addSecondary(label, cls, handler) {
      const b = makeEl("button", cls || "btn-secondary", label);
      b.type = "button";
      b.addEventListener("click", handler);
      elSecondary.appendChild(b);
    }

    function setPrimary(label, handler) {
      elPrimary.textContent = label;
      elPrimary.className = "btn-primary";
      elPrimary.onclick = handler;
    }

    if (st.state === "checking") {
      elTitle.textContent = "กำลังตรวจหารุ่นใหม่";
      elBody.appendChild(makeEl("p", "", "ระบบกำลังตรวจสอบรุ่นที่ได้รับอนุมัติจากส่วนกลาง"));
      return;
    }

    if (st.state === "up_to_date") {
      elTitle.textContent = "เครื่องนี้ใช้รุ่นล่าสุดแล้ว";
      const okBanner = makeEl("div", "banner banner-ok");
      okBanner.appendChild(
        makeEl("span", "", "รุ่นที่ใช้งานอยู่ตรงตามที่ได้รับอนุมัติสำหรับกลุ่ม " + st.channel)
      );
      elBody.appendChild(okBanner);
      elBody.appendChild(
        createKvCard("ข้อมูลรุ่นที่ใช้งานอยู่", [
          ["รุ่นปัจจุบัน", st.current || "—", true],
          ["ผู้อนุมัติ", st.published_by || "—", false],
          ["เวลาที่อนุมัติ", formatTime(st.published_at), false],
        ])
      );
      if (st.previous) {
        addSecondary("กลับไปรุ่น " + st.previous, "btn-danger-outline", function () {
          openRollbackModal(st.previous);
        });
      }
      addSecondary("ติดตั้งจากไฟล์", "btn-secondary", openFileModal);
      setPrimary("ปิดหน้าต่าง", quitWindow);
      return;
    }

    if (st.state === "available") {
      if (st.direction === "downgrade") {
        elTitle.textContent = "ต้องเปลี่ยนเป็นรุ่น " + st.target + " ตามที่อนุมัติ";
      } else {
        elTitle.textContent = "มีรุ่นใหม่พร้อมติดตั้ง";
      }

      const cmp = makeEl("section", "version-compare");
      const left = makeEl("div");
      left.appendChild(makeEl("div", "ver-label", "รุ่นปัจจุบันในเครื่อง"));
      left.appendChild(makeEl("div", "ver-large", st.current || "—"));
      const arrow = makeEl("div", "ver-large", "→");
      const right = makeEl("div");
      right.appendChild(makeEl("div", "ver-label", "รุ่นที่อนุมัติให้ติดตั้ง"));
      right.appendChild(makeEl("div", "ver-large", st.target || "—"));
      cmp.appendChild(left);
      cmp.appendChild(arrow);
      cmp.appendChild(right);
      elBody.appendChild(cmp);

      const waitBanner = makeEl("div", "banner banner-wait");
      waitBanner.appendChild(
        makeEl("span", "", "ระบบตรวจจับจะหยุดประมาณ 3 นาทีระหว่างอัปเดต")
      );
      elBody.appendChild(waitBanner);

      elBody.appendChild(
        createKvCard("ที่มาและการอนุมัติ", [
          ["ผู้อนุมัติ", st.published_by || "—", false],
          ["เวลาที่อนุมัติ", formatTime(st.published_at), false],
          ["ผลการตรวจชุดภาพมาตรฐาน", st.golden_passed ? "ผ่านตามเกณฑ์" : "—", false],
        ])
      );

      if (st.notes) {
        const notesCard = makeEl("section", "card");
        notesCard.appendChild(makeEl("div", "card-header", "หมายเหตุจากผู้ออกรุ่น"));
        // T6 / TC-N10: plain textContent only, never innerHTML
        notesCard.appendChild(makeEl("div", "notes-box", st.notes));
        elBody.appendChild(notesCard);
      }

      addSecondary("ไว้ทีหลัง", "btn-secondary", quitWindow);
      addSecondary("ติดตั้งจากไฟล์", "btn-secondary", openFileModal);
      if (st.previous) {
        addSecondary("กลับไปรุ่น " + st.previous, "btn-danger-outline", function () {
          openRollbackModal(st.previous);
        });
      }

      const btnVerb =
        st.direction === "downgrade"
          ? "เปลี่ยนเป็นรุ่น " + st.target
          : "อัปเดตเป็นรุ่น " + st.target;
      setPrimary(btnVerb, async function () {
        await apiCall("/api/install", "POST");
        schedulePoll(300);
      });
      return;
    }

    if (st.state === "installing" || st.state === "needs_user_close") {
      elTitle.textContent = "กำลังอัปเดตเป็นรุ่น " + (st.target || "");
      const warn = makeEl("div", "banner banner-wait");
      warn.appendChild(
        makeEl(
          "span",
          "",
          st.state === "needs_user_close"
            ? "กรุณากดยืนยันปิดหน้าต่างโปรแกรมตรวจจับเพื่อให้การอัปเดตดำเนินต่อ"
            : "กรุณาอย่าปิดเครื่องหรือปิดหน้าต่างนี้จนกว่าขั้นตอนทั้งหมดจะเสร็จสมบูรณ์"
        )
      );
      elBody.appendChild(warn);
      elBody.appendChild(renderSteps(st.steps));
      return;
    }

    if (st.state === "success") {
      elTitle.textContent = "อัปเดตเรียบร้อย เครื่องพร้อมใช้งาน";
      const okBanner = makeEl("div", "banner banner-ok");
      okBanner.appendChild(
        makeEl("span", "", "ระบบตรวจจับเปิดทำงานด้วยรุ่น " + (st.current || "") + " เรียบร้อยแล้ว")
      );
      elBody.appendChild(okBanner);
      const rows = [["รุ่นที่ใช้งานอยู่", st.current || "—", true]];
      if (st.report_id) rows.push(["รหัสรายงาน", st.report_id, true]);
      elBody.appendChild(createKvCard("สรุปผลการดำเนินการ", rows));

      if (st.previous) {
        addSecondary("กลับไปรุ่น " + st.previous, "btn-danger-outline", function () {
          openRollbackModal(st.previous);
        });
      }
      setPrimary("ปิดหน้าต่าง", quitWindow);
      return;
    }

    if (st.state === "offline") {
      elTitle.textContent = "ติดต่อที่เก็บรุ่นไม่ได้";
      elBody.appendChild(
        createKvCard("สถานะปัจจุบันของเครื่อง", [
          ["สภาพของเครื่อง", "เครื่องยังใช้รุ่น " + (st.current || "เดิม") + " ตามเดิม", false],
          [
            "สิ่งที่ต้องทำต่อ",
            "ตรวจสอบการเชื่อมต่อเครือข่ายแล้วกดลองอีกครั้ง หรือติดตั้งจากไฟล์ในสื่อบันทึก",
            false,
          ],
        ])
      );
      addSecondary("ติดตั้งจากไฟล์", "btn-secondary", openFileModal);
      setPrimary("ลองอีกครั้ง", async function () {
        const res = await apiCall("/api/retry", "POST");
        if (res.data) renderStatus(res.data);
      });
      return;
    }

    // rolled_back, failed, interrupted
    elTitle.textContent =
      st.state === "rolled_back"
        ? "อัปเดตไม่สำเร็จ เครื่องกลับมาใช้รุ่นเดิมแล้ว"
        : "ดำเนินการไม่สำเร็จ เครื่องยังใช้รุ่นเดิม";

    const errPayload = st.error || {
      message: "การอัปเดตถูกขัดจังหวะและระบบกู้คืนสภาพเครื่องแล้ว",
      machine_state: "เครื่องยังใช้รุ่น " + (st.current || "เดิม") + " ตามเดิม",
      next_action: "ตรวจสอบความพร้อมของเครื่องแล้วลองอัปเดตอีกครั้ง",
    };
    elBody.appendChild(renderErrorCard(errPayload, st.report_id));

    addSecondary("ลองอัปเดตอีกครั้ง", "btn-secondary", async function () {
      const res = await apiCall("/api/retry", "POST");
      if (res.data) renderStatus(res.data);
    });
    setPrimary("ปิดหน้าต่าง", quitWindow);
  }

  rbCancel.addEventListener("click", function () {
    rbDialog.classList.add("hidden");
  });

  rbConfirm.addEventListener("click", async function () {
    rbDialog.classList.add("hidden");
    await apiCall("/api/rollback", "POST");
    schedulePoll(300);
  });

  fdCancel.addEventListener("click", function () {
    fileDialog.classList.add("hidden");
  });

  fdSubmit.addEventListener("click", async function () {
    const candidatePath = fileInput.value.trim();
    if (!candidatePath) return;
    const res = await apiCall("/api/install-file", "POST", {
      path: candidatePath,
      confirm_unverified: unverifiedConfirmed,
    });
    if (res.status === 202) {
      fileDialog.classList.add("hidden");
      schedulePoll(300);
    } else if (res.status === 428) {
      unverifiedConfirmed = true;
      fileWarningText.textContent =
        (res.data && res.data.message) ||
        "ติดต่อที่เก็บรุ่นไม่ได้ กรุณากดยืนยันอีกครั้งเพื่อติดตั้งโดยไม่เทียบกับส่วนกลาง";
      fileWarning.classList.remove("hidden");
      fdSubmit.textContent = "ยืนยันติดตั้งโดยไม่ตรวจกับส่วนกลาง";
    } else if (res.data && res.data.error) {
      fileDialog.classList.add("hidden");
      renderStatus(
        Object.assign({}, latestStatus || {}, {
          state: "failed",
          error: res.data.error,
        })
      );
    }
  });

  async function pollOnce() {
    try {
      const res = await apiCall("/api/status", "GET");
      if (res.status === 200 && res.data) {
        renderStatus(res.data);
        const interval = res.data.state === "installing" ? 1000 : 5000;
        schedulePoll(interval);
        return;
      }
    } catch (_err) {
      /* server exited */
    }
    schedulePoll(5000);
  }

  function schedulePoll(ms) {
    if (pollTimer) clearTimeout(pollTimer);
    pollTimer = setTimeout(pollOnce, ms);
  }

  window.addEventListener("beforeunload", function () {
    if (latestStatus && latestStatus.state !== "installing") {
      navigator.sendBeacon &&
        fetch("/api/quit", {
          method: "POST",
          headers: { "X-Updater-Token": token },
          keepalive: true,
        });
    }
  });

  pollOnce();
})();
