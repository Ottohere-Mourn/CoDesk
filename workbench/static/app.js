(function () {
  var esc = window.esc;
  var state = {
    catalog: null,
    suiteMap: {},
    origin: "all",
    suite: "all",
    search: "",
    onlyTraj: false,
    onlyVideo: false,
    onlyTuned: false,
    activeTab: "overview",
    selectedTaskId: null,
    trajIndex: 0,
    trajBundle: null,
    trajFilter: { role: "all", channel: "all", kw: "", videoIdx: 0 }
  };

  function getSelectedTask() {
    if (!state.catalog || !state.selectedTaskId) return null;
    var tasks = state.catalog.tasks || [];
    for (var i = 0; i < tasks.length; i++) {
      if (tasks[i].id === state.selectedTaskId) return tasks[i];
    }
    return tasks[0] || null;
  }

  function switchTab(tabName) {
    state.activeTab = tabName;
    document.querySelectorAll(".tab-btn").forEach(function (b) {
      b.classList.toggle("active", b.getAttribute("data-tab") === tabName);
    });
    document.querySelectorAll(".tab-panel").forEach(function (p) {
      p.classList.toggle("active", p.id === "panel-" + tabName);
    });
    if (tabName === "trajectory") ensureTrajectoryLoaded();
  }

  function renderHeaderAndFilters() {
    var cat = state.catalog;
    var sum = cat.summary || {};
    document.getElementById("header-subtitle").textContent =
      "覆盖 Mourn 预设冲突点 · yuke 专业软件/超长程/四智能体 · OSWorld/WeaveBench 外部基准（更新于 " + (cat.generated_at || "") + "）";
    document.getElementById("kpi-strip").innerHTML = [
      '<span class="kpi-chip"><strong>' + sum.total_tasks + '</strong>总任务</span>',
      '<span class="kpi-chip"><strong>' + sum.total_suites + '</strong>子套件</span>',
      '<span class="kpi-chip"><strong>' + sum.total_trajectory_bundles + '</strong>轨迹包</span>',
      '<span class="kpi-chip"><strong>' + sum.tasks_with_videos + '</strong>含录像</span>',
      '<span class="kpi-chip"><strong>' + (sum.tuned_tasks || 0) + '</strong>已标调优</span>'
    ].join("");

    var pills = [{ id: "all", short_name: "全部脉络 (" + sum.total_tasks + ")" }].concat(
      (cat.origin_lines || []).map(function (o) {
        return { id: o.id, short_name: o.short_name + " (" + o.task_count + ")" };
      })
    );
    document.getElementById("origin-pills").innerHTML = pills.map(function (p) {
      return '<button class="origin-pill' + (state.origin === p.id ? " active" : "") + '" data-origin="' + esc(p.id) + '">' + esc(p.short_name) + '</button>';
    }).join("");

    var suiteSel = document.getElementById("suite-select");
    var suiteOpts = ['<option value="all">全部子套件</option>'];
    (cat.suites || []).forEach(function (s) {
      if (state.origin === "all" || s.origin_line === state.origin) {
        suiteOpts.push('<option value="' + esc(s.id) + '"' + (state.suite === s.id ? " selected" : "") + '>' + esc(s.short_name) + " (" + s.task_count + ")</option>");
      }
    });
    suiteSel.innerHTML = suiteOpts.join("");
  }

  function renderSidebarList() {
    var tasks = (state.catalog && state.catalog.tasks) || [];
    var kw = state.search.trim().toLowerCase();
    var filtered = tasks.filter(function (t) {
      if (state.origin !== "all" && t.origin_line !== state.origin) return false;
      if (state.suite !== "all" && t.suite_id !== state.suite) return false;
      if (state.onlyTraj && !t.trajectory_count) return false;
      if (state.onlyVideo && !t.has_video) return false;
      if (state.onlyTuned && !(t.tuning && t.tuning.tuning_status && t.tuning.tuning_status !== "待评估")) return false;
      if (kw) {
        var hay = [t.id, t.title_zh, t.subtitle, t.conflict_family_zh, t.conflict_point_zh, (t.software || []).join(" ")].join(" ").toLowerCase();
        if (hay.indexOf(kw) < 0) return false;
      }
      return true;
    });

    document.getElementById("list-counter").innerHTML =
      "<span>筛选结果: <strong>" + filtered.length + "</strong> / " + tasks.length + " 项</span>" +
      (state.origin !== "all" || state.suite !== "all" || kw ? '<a href="#" id="reset-filters" style="color:#2563eb;text-decoration:none;">重置筛选</a>' : "");

    if (!state.selectedTaskId && filtered.length) {
      state.selectedTaskId = "UA-01";
    }
    var listEl = document.getElementById("task-list");
    listEl.innerHTML = filtered.map(function (t) {
      var sMeta = state.suiteMap[t.suite_id] || {};
      var tuned = t.tuning && t.tuning.tuning_status && t.tuning.tuning_status !== "待评估";
      return '<div class="task-item' + (t.id === state.selectedTaskId ? " active" : "") + '" data-task-id="' + esc(t.id) + '">' +
        '<div class="task-item-top"><span class="task-id">' + esc(t.id) + '</span><span class="badge badge-' + esc(t.origin_line) + '">' + esc(sMeta.short_name || t.suite_id) + '</span></div>' +
        '<div class="task-title">' + esc(t.title_zh) + '</div>' +
        '<div class="task-badges">' +
        '<span class="badge badge-neutral">' + esc(t.concurrency.split("（")[0]) + '</span>' +
        (t.trajectory_count ? '<span class="badge badge-traj">轨迹×' + t.trajectory_count + '</span>' : '') +
        (t.has_video ? '<span class="badge badge-video">录像</span>' : '') +
        (tuned ? '<span class="badge badge-tuned">' + esc(t.tuning.tuning_status) + '</span>' : '') +
        '</div></div>';
    }).join("");
  }

  function selectTask(taskId, openTab) {
    state.selectedTaskId = taskId;
    state.trajIndex = 0;
    state.trajBundle = null;
    state.trajFilter = { role: "all", channel: "all", kw: "", videoIdx: 0 };
    var task = getSelectedTask();
    document.getElementById("tab-traj-badge").textContent = task ? String(task.trajectory_count || 0) : "0";
    renderSidebarList();
    window.renderTaskSpecPanel(task, state.suiteMap);
    window.renderTuningPanel(task, state.catalog ? state.catalog.tasks : []);
    window.renderTrajectoryPanel(task, null, 0, state.trajFilter);
    if (openTab) switchTab(openTab);
    else if (state.activeTab === "trajectory") ensureTrajectoryLoaded();
  }

  function ensureTrajectoryLoaded() {
    var task = getSelectedTask();
    if (!task || !task.trajectories || !task.trajectories.length) {
      window.renderTrajectoryPanel(task, null, 0, state.trajFilter);
      return;
    }
    if (state.trajBundle) {
      window.renderTrajectoryPanel(task, state.trajBundle, state.trajIndex, state.trajFilter);
      return;
    }
    var spec = task.trajectories[state.trajIndex] || task.trajectories[0];
    window.renderTrajectoryPanel(task, null, state.trajIndex, state.trajFilter);
    fetch("/api/trajectory", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(spec)
    })
      .then(function (r) { return r.json(); })
      .then(function (bundle) {
        state.trajBundle = bundle;
        window.renderTrajectoryPanel(task, bundle, state.trajIndex, state.trajFilter);
      })
      .catch(function (err) {
        window.renderTrajectoryPanel(task, { error: String(err) }, state.trajIndex, state.trajFilter);
      });
  }

  function loadCatalog(refresh) {
    fetch("/api/catalog" + (refresh ? "?refresh=1" : ""))
      .then(function (r) { return r.json(); })
      .then(function (cat) {
        state.catalog = cat;
        state.suiteMap = {};
        (cat.suites || []).forEach(function (s) { state.suiteMap[s.id] = s; });
        renderHeaderAndFilters();
        window.renderOverviewPanel(cat, state);
        selectTask(state.selectedTaskId || "UA-01");
      });
  }

  document.addEventListener("click", function (e) {
    var t = e.target;
    var tabBtn = t.closest(".tab-btn");
    if (tabBtn) { switchTab(tabBtn.getAttribute("data-tab")); return; }
    var swTab = t.closest("[data-switch-tab]");
    if (swTab) { switchTab(swTab.getAttribute("data-switch-tab")); return; }
    var taskEl = t.closest(".task-item");
    if (taskEl) {
      selectTask(taskEl.getAttribute("data-task-id"), state.activeTab === "overview" ? "spec" : null);
      return;
    }
    var jumpEl = t.closest("[data-jump-task]");
    if (jumpEl) { selectTask(jumpEl.getAttribute("data-jump-task"), "spec"); return; }
    var origBtn = t.closest("[data-origin]");
    if (origBtn) {
      state.origin = origBtn.getAttribute("data-origin");
      state.suite = "all";
      renderHeaderAndFilters();
      renderSidebarList();
      window.renderOverviewPanel(state.catalog, state);
      return;
    }
    var fOrig = t.closest("[data-filter-origin]");
    if (fOrig) {
      state.origin = fOrig.getAttribute("data-filter-origin");
      state.suite = "all";
      renderHeaderAndFilters();
      renderSidebarList();
      window.renderOverviewPanel(state.catalog, state);
      return;
    }
    var fSuite = t.closest("[data-filter-suite]");
    if (fSuite) {
      state.suite = fSuite.getAttribute("data-filter-suite");
      state.origin = "all";
      renderHeaderAndFilters();
      renderSidebarList();
      return;
    }
    if (t.id === "reset-filters") {
      e.preventDefault();
      state.origin = "all"; state.suite = "all"; state.search = "";
      document.getElementById("search-input").value = "";
      renderHeaderAndFilters();
      renderSidebarList();
      return;
    }
    var srcBtn = t.closest(".src-file-btn");
    if (srcBtn) {
      var p = srcBtn.getAttribute("data-src-path");
      var viewer = document.getElementById("source-viewer");
      viewer.textContent = "正在读取 " + p + " …";
      fetch("/api/source?path=" + encodeURIComponent(p))
        .then(function (r) { return r.json(); })
        .then(function (d) { viewer.textContent = d.content || d.error || "空文件"; });
      return;
    }
    if (t.id === "btn-save-tuning") {
      var tid = t.getAttribute("data-task-id");
      var payload = {
        tuning_status: document.getElementById("tune-status").value,
        priority: document.getElementById("tune-priority").value,
        proposed_timeout_s: document.getElementById("tune-timeout").value,
        proposed_step_budget: document.getElementById("tune-steps").value,
        conflict_adjustment: document.getElementById("tune-conflict").value,
        oracle_adjustment: document.getElementById("tune-oracle").value,
        notes: document.getElementById("tune-notes").value
      };
      fetch("/api/task/" + encodeURIComponent(tid) + "/tuning", {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload)
      }).then(function (r) { return r.json(); }).then(function (res) {
        var cur = getSelectedTask();
        if (cur) cur.tuning = res.tuning;
        loadCatalog(false);
      });
      return;
    }
    var dot = t.closest("[data-jump-seq]");
    if (dot) {
      var seqEl = document.getElementById("ev-seq-" + dot.getAttribute("data-jump-seq"));
      if (seqEl) { seqEl.open = true; seqEl.scrollIntoView({ behavior: "smooth", block: "center" }); }
      return;
    }
    var vidBtn = t.closest("[data-vid-idx]");
    if (vidBtn) {
      state.trajFilter.videoIdx = Number(vidBtn.getAttribute("data-vid-idx"));
      window.renderTrajectoryPanel(getSelectedTask(), state.trajBundle, state.trajIndex, state.trajFilter);
      return;
    }
    var prev = t.closest("[data-preview-img]");
    if (prev) {
      document.getElementById("modal-img").src = prev.getAttribute("data-preview-img");
      document.getElementById("modal-title").textContent = prev.getAttribute("data-preview-lbl") || "截图预览";
      document.getElementById("img-modal").classList.remove("hidden");
      return;
    }
    if (t.id === "modal-close" || t.id === "modal-close-btn") {
      document.getElementById("img-modal").classList.add("hidden");
    }
  });

  document.addEventListener("change", function (e) {
    var t = e.target;
    if (t.id === "suite-select") { state.suite = t.value; renderSidebarList(); }
    else if (t.id === "chk-has-traj") { state.onlyTraj = t.checked; renderSidebarList(); }
    else if (t.id === "chk-has-video") { state.onlyVideo = t.checked; renderSidebarList(); }
    else if (t.id === "chk-tuned") { state.onlyTuned = t.checked; renderSidebarList(); }
    else if (t.id === "traj-bundle-select") {
      state.trajIndex = Number(t.value);
      state.trajBundle = null;
      ensureTrajectoryLoaded();
    } else if (t.id === "ev-role-filter") {
      state.trajFilter.role = t.value;
      window.renderTrajectoryPanel(getSelectedTask(), state.trajBundle, state.trajIndex, state.trajFilter);
    } else if (t.id === "ev-ch-filter") {
      state.trajFilter.channel = t.value;
      window.renderTrajectoryPanel(getSelectedTask(), state.trajBundle, state.trajIndex, state.trajFilter);
    }
  });

  document.addEventListener("input", function (e) {
    if (e.target.id === "search-input") { state.search = e.target.value; renderSidebarList(); }
    else if (e.target.id === "ev-kw-filter") {
      state.trajFilter.kw = e.target.value;
      window.renderTrajectoryPanel(getSelectedTask(), state.trajBundle, state.trajIndex, state.trajFilter);
    }
  });

  document.getElementById("btn-refresh").addEventListener("click", function () { loadCatalog(true); });
  document.getElementById("btn-export-tuning").addEventListener("click", function () {
    fetch("/api/overrides/export").then(function (r) { return r.json(); }).then(function (d) {
      var blob = new Blob([JSON.stringify(d, null, 2)], { type: "application/json" });
      var a = document.createElement("a");
      a.href = URL.createObjectURL(blob);
      a.download = "paragui_task_tuning_overrides.json";
      a.click();
    });
  });

  loadCatalog(false);
})();
