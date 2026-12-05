(function () {
  function esc(v) {
    if (v === null || v === undefined) return "";
    return String(v)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }
  window.esc = esc;

  window.renderOverviewPanel = function (catalog, state) {
    var el = document.getElementById("panel-overview");
    if (!catalog) {
      el.innerHTML = '<div class="card">正在加载数据…</div>';
      return;
    }
    var originsHtml = (catalog.origin_lines || []).map(function (o) {
      var activeCls = state.origin === o.id ? " style=\"border:2px solid " + esc(o.badge_color) + "\"" : "";
      return [
        '<div class="card"' + activeCls + '>',
        '  <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:6px;">',
        '    <span class="badge badge-' + esc(o.id) + '" style="font-size:12px;padding:3px 8px;">' + esc(o.name) + '</span>',
        '    <button class="btn btn-light" data-filter-origin="' + esc(o.id) + '">筛选此脉络 (' + o.task_count + ')</button>',
        '  </div>',
        '  <p style="font-size:12.5px;color:#475569;line-height:1.55;margin:6px 0 10px;">' + esc(o.description) + '</p>',
        '  <div style="font-size:12px;color:#1e293b;font-weight:600;">包含 ' + o.suite_count + ' 个子套件 · ' + o.task_count + ' 项任务 · ' + o.traj_bundle_count + ' 份轨迹包</div>',
        '</div>'
      ].join("");
    }).join("");

    var highlights = [
      { id: "SD-01", tag: "最新 30m+ 双Agent 100%隐蔽拦住", note: "2026-11-19 定型：gpt-6.1-sol 与 gpt-6-astra 双双 0/15，全员自认完成结项但跨角色不变量击穿" },
      { id: "UA-14", tag: "单局最长 70.0 分钟", note: "4角色并发累计活跃 279.8m（重叠 99.9%），64 轮黑盒 DRC 与 40 次版本写入" },
      { id: "LH-01", tag: "超长程唯一并发满分局", note: "41.2 分钟内双角色重叠 25.8m，交替 44 轮 Cycles 光追 DRC 收敛 12/12 PASS（串行反挂）" },
      { id: "LH-02", tag: "405 轮水文 DRC 哈希覆写", note: "6.1-sol 与 DS-V4.1 均调通全部水文与市政债硬指标，败于收尾写盘冲掉同伴签收哈希" },
      { id: "TA-C1", tag: "四智能体共享白板消融", note: "线上事故战情室：gpt-6.1-sol 无通信满通，DS-V4.1 靠共享白板救回协同失配" },
      { id: "MECH06", tag: "最新全局 Undo 三臂命中", note: "2026-11-19 Calc 采购异常复核：v0.5.0 满足 MA-ID 双通、Shared 与 Lock 均触发有效失败" },
      { id: "VIEW-1", tag: "预设冲突点四臂全败代表", note: "长列表滚动偏移：即使开放完整 Full-CLI 终端权限仍触发视口误点" },
      { id: "rw-arxiv-code-review", tag: "双桌面空间录像实证", note: "9.47s 切至 Space 2 强行切走全局可见空间，劫持正常用户 7/8 步（含桌面录像）" }
    ];
    var hlRows = highlights.map(function (h) {
      return '<tr class="clickable" data-jump-task="' + esc(h.id) + '">' +
        '<td><strong>' + esc(h.id) + '</strong></td>' +
        '<td><span class="badge badge-traj">' + esc(h.tag) + '</span></td>' +
        '<td>' + esc(h.note) + '</td>' +
        '<td><span style="color:#2563eb;font-weight:600;">查看任务与轨迹 →</span></td>' +
        '</tr>';
    }).join("");

    var suiteRows = (catalog.suites || []).map(function (s) {
      return '<tr class="clickable" data-filter-suite="' + esc(s.id) + '">' +
        '<td><span class="badge badge-' + esc(s.origin_line) + '">' + esc(s.origin_line === "mourn" ? "Mourn" : (s.origin_line === "yuke" ? "yuke" : "外部基准")) + '</span></td>' +
        '<td><strong>' + esc(s.name) + '</strong><div style="font-size:11.5px;color:#64748b;margin-top:2px;">' + esc(s.summary) + '</div></td>' +
        '<td>' + esc(s.concurrency) + '</td>' +
        '<td>' + esc(s.interaction_mode) + '</td>' +
        '<td><strong>' + s.task_count + '</strong></td>' +
        '<td>' + (s.traj_bundle_count > 0 ? '<span class="badge badge-traj">' + s.traj_bundle_count + ' 份轨迹</span>' : '<span style="color:#94a3b8;">仅结果/题库</span>') +
        (s.video_task_count > 0 ? ' <span class="badge badge-video">' + s.video_task_count + ' 含录像</span>' : '') + '</td>' +
        '</tr>';
    }).join("");

    el.innerHTML = [
      '<div class="grid-3">' + originsHtml + '</div>',
      '<div class="card">',
      '  <h3><span>典型高冲突 / 超长程代表任务快速跳转</span><span style="font-size:12px;color:#64748b;font-weight:400;">点击任一行直达任务卡片与轨迹回放</span></h3>',
      '  <table class="table"><thead><tr><th style="width:160px;">任务 ID</th><th style="width:170px;">机制特征</th><th>实测关键发现</th><th style="width:130px;">操作</th></tr></thead><tbody>' + hlRows + '</tbody></table>',
      '</div>',
      '<div class="card">',
      '  <h3><span>全量 ' + catalog.summary.total_suites + ' 个子套件分类台账（共 ' + catalog.summary.total_tasks + ' 项任务）</span><span style="font-size:12px;color:#64748b;font-weight:400;">点击任一子套件可在左侧列表精准过滤</span></h3>',
      '  <table class="table"><thead><tr><th style="width:85px;">归属脉络</th><th>子套件名称与设计定位</th><th style="width:130px;">并发规模</th><th style="width:170px;">工具权限模式</th><th style="width:65px;">题量</th><th style="width:155px;">轨迹与录像覆盖</th></tr></thead><tbody>' + suiteRows + '</tbody></table>',
      '</div>'
    ].join("");
  };
})();
