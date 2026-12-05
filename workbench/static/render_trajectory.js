(function () {
  var esc = window.esc;

  function computeOverlapText(roleSpans, maxT) {
    var keys = Object.keys(roleSpans || {});
    if (keys.length < 2 || maxT <= 0) return "单角色/汇总视图";
    var starts = keys.map(function (k) { return roleSpans[k].start_s || 0; });
    var ends = keys.map(function (k) { return roleSpans[k].end_s || 0; });
    var ovStart = Math.max.apply(null, starts);
    var ovEnd = Math.min.apply(null, ends);
    var ov = Math.max(0, ovEnd - ovStart);
    var pct = Math.min(100, Math.round((ov / maxT) * 1000) / 10);
    return ov.toFixed(1) + "s (" + pct + "% 共同重叠)";
  }

  window.renderTrajectoryPanel = function (task, bundle, trajIndex, filterState) {
    var el = document.getElementById("panel-trajectory");
    if (!task) {
      el.innerHTML = '<div class="card">请先在左侧选择一项任务。</div>';
      return;
    }
    var trajs = task.trajectories || [];
    if (!trajs.length) {
      el.innerHTML = '<div class="card"><h3>该任务当前仅收录结构化评测成绩单或题库定义</h3><p style="font-size:13px;color:#64748b;">仓库中未存放此任务的逐动作原始轨迹文件，可在“任务设定”或“任务调整与源码对照”标签页查看完整三臂得分审计与任务源码。</p></div>';
      return;
    }
    var selOpts = trajs.map(function (tr, idx) {
      return '<option value="' + idx + '"' + (idx === trajIndex ? " selected" : "") + '>' + esc(tr.label) + '</option>';
    }).join("");

    if (!bundle) {
      el.innerHTML = '<div class="card"><h3>正在按需加载轨迹包…</h3></div>';
      return;
    }
    if (bundle.error) {
      el.innerHTML = '<div class="card"><h3>轨迹加载异常</h3><p style="color:#b91c1c;">' + esc(bundle.error) + '</p></div>';
      return;
    }

    var maxT = Math.max(bundle.max_t_s || 1, 1);
    var overlapTxt = computeOverlapText(bundle.role_spans, maxT);
    var cc = bundle.channel_counts || {};

    var roles = bundle.roles || Object.keys(bundle.role_spans || {});
    var swimRows = roles.map(function (r) {
      var sp = (bundle.role_spans || {})[r] || { start_s: 0, end_s: 0, count: 0 };
      var leftPct = Math.min(98, Math.max(0, (sp.start_s / maxT) * 100));
      var widthPct = Math.max(1.5, Math.min(100 - leftPct, ((sp.end_s - sp.start_s) / maxT) * 100));
      var rEvents = (bundle.events || []).filter(function (e) { return e.role === r; });
      var stride = Math.max(1, Math.ceil(rEvents.length / 80));
      var dots = rEvents.filter(function (_, i) { return i % stride === 0; }).map(function (ev) {
        var p = Math.min(99, Math.max(0.5, ((ev.t_s || 0) / maxT) * 100));
        var ch = ev.channel || "other";
        return '<span class="swimlane-dot ch-' + esc(ch) + '" style="left:' + p.toFixed(2) + '%;" data-jump-seq="' + ev.seq + '" title="[' + esc(ev.t_s) + 's] ' + esc(ev.label_zh) + ': ' + esc(ev.summary) + '"></span>';
      }).join("");
      return '<div class="swimlane-row">' +
        '<div class="swimlane-label" title="' + esc(r) + '">' + esc(r) + ' <span style="color:#64748b;font-weight:400;">(' + sp.count + ')</span></div>' +
        '<div class="swimlane-track"><div class="swimlane-span" style="left:' + leftPct.toFixed(2) + '%;width:' + widthPct.toFixed(2) + '%;"></div>' + dots + '</div>' +
        '<div style="width:95px;font-size:11px;color:#64748b;text-align:right;">' + sp.start_s.toFixed(0) + 's–' + sp.end_s.toFixed(0) + 's</div>' +
        '</div>';
    }).join("");

    var vidsHtml = "";
    if (bundle.videos && bundle.videos.length) {
      var vIdx = filterState.videoIdx || 0;
      if (vIdx >= bundle.videos.length) vIdx = 0;
      var curVid = bundle.videos[vIdx];
      var vBtns = bundle.videos.map(function (v, i) {
        return '<button class="btn ' + (i === vIdx ? "btn-primary" : "btn-light") + '" data-vid-idx="' + i + '">' + esc(v.label) + '</button>';
      }).join(" ");
      vidsHtml = '<div class="card"><h3><span>真实桌面实验录像回放 (' + bundle.videos.length + ' 段)</span></h3>' +
        '<div style="display:flex;gap:6px;flex-wrap:wrap;margin-bottom:10px;">' + vBtns + '</div>' +
        '<video controls preload="metadata" style="width:100%;max-height:460px;background:#000;border-radius:6px;" src="/api/media/' + encodeURI(curVid.path) + '"></video></div>';
    }

    var drcVerHtml = "";
    if ((bundle.drc_series && bundle.drc_series.length) || (bundle.version_series && bundle.version_series.length)) {
      var drcBars = (bundle.drc_series || []).slice(0, 80).map(function (d, i) {
        var tot = Math.max(1, d.total_count || 1);
        var h = Math.max(12, Math.round(((d.passed_count || 0) / tot) * 56));
        var bg = d.all_passed ? "#16a34a" : "#2563eb";
        return '<div title="第' + (i + 1) + '次 [' + d.t_s + 's] ' + esc(d.role) + ': ' + d.passed_count + '/' + d.total_count + '" style="width:9px;height:' + h + 'px;background:' + bg + ';border-radius:2px 2px 0 0;flex-shrink:0;"></div>';
      }).join("");
      var verChips = (bundle.version_series || []).slice(0, 36).map(function (v) {
        return '<span class="badge badge-neutral" title="源文件: ' + esc(v.source_file) + '">[' + v.t_s + 's] ' + esc(v.sha12) + '</span>';
      }).join(" ");
      drcVerHtml = '<div class="grid-2">' +
        '<div class="card" style="margin-bottom:0;"><h3>DRC 仿真门限收敛曲线 (' + (bundle.drc_series || []).length + ' 轮)</h3>' +
        (drcBars ? '<div style="display:flex;align-items:flex-end;gap:3px;height:62px;overflow-x:auto;padding:4px;background:#f8fafc;border-radius:6px;">' + drcBars + '</div>' : '<span style="font-size:12px;color:#94a3b8;">无 DRC 调用记录</span>') + '</div>' +
        '<div class="card" style="margin-bottom:0;"><h3>共享工程文件 SHA-256 版本演化 (' + (bundle.version_series || []).length + ' 版)</h3>' +
        '<div style="display:flex;flex-wrap:wrap;gap:4px;max-height:72px;overflow-y:auto;">' + (verChips || '<span style="font-size:12px;color:#94a3b8;">无版本时间线记录</span>') + '</div></div>' +
        '</div>';
    }

    var checksHtml = "";
    if (bundle.check_items && bundle.check_items.length) {
      var ckBadges = bundle.check_items.map(function (c) {
        return '<span class="' + (c.passed ? "status-pass" : "status-fail") + '" style="display:inline-block;margin:3px;">' + (c.passed ? "✓ " : "✗ ") + '[' + esc(c.scope) + '] ' + esc(c.label_zh) + '</span>';
      }).join("");
      var seBadges = (bundle.side_effects || []).map(function (s) {
        return '<span class="badge badge-mourn">' + esc(s.label_zh) + ': ' + esc(s.count) + '</span>';
      }).join(" ");
      checksHtml = '<div class="card" style="margin-top:14px;"><h3><span>本局终态检查项逐条核验 (' + bundle.check_items.length + ' 项)</span><span>' + seBadges + '</span></h3><div>' + ckBadges + '</div></div>';
    }

    var shotsHtml = "";
    if (bundle.screenshots && bundle.screenshots.length) {
      var scards = bundle.screenshots.slice(0, 18).map(function (s) {
        return '<div class="shot-card" data-preview-img="/api/media/' + encodeURI(s.path) + '" data-preview-lbl="' + esc(s.label) + '">' +
          '<img loading="lazy" src="/api/media/' + encodeURI(s.path) + '" alt="' + esc(s.label) + '" />' +
          '<div>' + esc(s.label) + '</div></div>';
      }).join("");
      shotsHtml = '<div class="card" style="margin-top:14px;"><h3>桌面关键帧截图 (' + bundle.screenshots.length + ' 张，点击放大)</h3><div class="shot-grid">' + scards + '</div></div>';
    }

    var ticketsQuotesHtml = "";
    var hasTickets = bundle.role_tickets && bundle.role_tickets.length > 0;
    var hasQuotes = bundle.quotes && bundle.quotes.length > 0;
    var hasDiag = bundle.diagnostics && Object.keys(bundle.diagnostics).length > 0;
    if (hasTickets || hasQuotes || hasDiag) {
      var tkHtml = (bundle.role_tickets || []).map(function (tk) {
        return '<details class="prompt-box"><summary>工单 · 角色 ' + esc(tk.role) + '</summary><pre class="code-pre" style="margin-top:6px;max-height:220px;">' + esc(tk.content) + '</pre></details>';
      }).join("");
      var qtHtml = (bundle.quotes || []).map(function (q) {
        return '<div style="font-size:12px;padding:6px 8px;background:#fefce8;border-left:3px solid #d97706;margin-bottom:5px;border-radius:4px;"><strong>[' + esc(q.role) + ']</strong> ' + esc(q.text) + '</div>';
      }).join("");
      var diagStr = hasDiag ? JSON.stringify(bundle.diagnostics, null, 2) : "";
      ticketsQuotesHtml = '<div class="card" style="margin-top:14px;"><h3>本局角色工单 · 并发竞争感知记录 · 诊断遥测</h3>' +
        (tkHtml ? '<div style="margin-bottom:8px;">' + tkHtml + '</div>' : '') +
        (qtHtml ? '<div style="margin-bottom:8px;">' + qtHtml + '</div>' : '') +
        (diagStr ? '<details class="prompt-box"><summary>展开底层诊断与物理指标 JSON (diagnostics)</summary><pre class="code-pre" style="margin-top:6px;max-height:240px;">' + esc(diagStr) + '</pre></details>' : '') +
        '</div>';
    }

    var roleFilter = filterState.role || "all";
    var chFilter = filterState.channel || "all";
    var kw = (filterState.kw || "").toLowerCase();
    var filteredEvents = (bundle.events || []).filter(function (e) {
      if (roleFilter !== "all" && e.role !== roleFilter) return false;
      if (chFilter !== "all" && e.channel !== chFilter) return false;
      if (kw && (String(e.summary) + " " + String(e.detail) + " " + String(e.label_zh)).toLowerCase().indexOf(kw) < 0) return false;
      return true;
    });

    var roleOpts = '<option value="all">全部角色</option>' + roles.map(function (r) {
      return '<option value="' + esc(r) + '"' + (roleFilter === r ? " selected" : "") + '>' + esc(r) + '</option>';
    }).join("");

    var evHtml = filteredEvents.slice(0, 250).map(function (ev) {
      var shotBtn = ev.screenshot ? ' <button class="btn btn-light" style="padding:2px 6px;font-size:11px;" data-preview-img="/api/media/' + encodeURI(ev.screenshot) + '" data-preview-lbl="Step ' + ev.seq + '">查看截图</button>' : '';
      return '<details class="event-row" id="ev-seq-' + ev.seq + '">' +
        '<summary>' +
        '  <span style="font-family:monospace;color:#64748b;min-width:58px;">+' + Number(ev.t_s || 0).toFixed(1) + 's</span>' +
        '  <span class="badge badge-yuke">' + esc(ev.role) + '</span>' +
        '  <span class="badge badge-neutral">' + esc(ev.label_zh) + '</span>' +
        '  <span style="flex:1;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">' + esc(ev.summary) + '</span>' +
        shotBtn +
        '</summary>' +
        '<pre class="code-pre" style="margin:8px 0 0;max-height:220px;">' + esc(ev.detail) + '</pre>' +
        '</details>';
    }).join("");

    el.innerHTML = [
      '<div class="card">',
      '  <div style="display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap;margin-bottom:10px;">',
      '    <div style="display:flex;align-items:center;gap:8px;flex:1;min-width:260px;">',
      '      <strong style="white-space:nowrap;font-size:13px;">切换轨迹包：</strong>',
      '      <select id="traj-bundle-select" class="input-select" style="max-width:460px;">' + selOpts + '</select>',
      '    </div>',
      '    <div style="display:flex;gap:8px;flex-wrap:wrap;font-size:12px;">',
      '      <span class="badge badge-neutral">总跨度: ' + maxT.toFixed(1) + 's (' + (maxT / 60).toFixed(1) + 'm)</span>',
      '      <span class="badge badge-traj">并发窗口: ' + esc(overlapTxt) + '</span>',
      '      <span class="badge badge-mourn">GUI: ' + (cc.gui || 0) + '</span>',
      '      <span class="badge badge-yuke">CLI: ' + (cc.cli || 0) + '</span>',
      '      <span class="badge badge-external_bench">DRC/门户: ' + (cc.drc || 0) + '</span>',
      '    </div>',
      '  </div>',
      '  <h3 style="margin-top:8px;"><span>多角色并发活跃泳道图（圆点代表动作：橙=GUI · 蓝=CLI · 绿=DRC · 灰=观察，点击圆点跳转步骤）</span></h3>',
      '  <div>' + swimRows + '</div>',
      '</div>',
      vidsHtml,
      drcVerHtml,
      checksHtml,
      ticketsQuotesHtml,
      shotsHtml,
      '<div class="card" style="margin-top:14px;">',
      '  <h3><span>分步执行轨迹明细（匹配 ' + filteredEvents.length + ' / 共 ' + (bundle.events || []).length + ' 步）</span></h3>',
      '  <div style="display:grid;grid-template-columns:160px 160px 1fr;gap:8px;margin-bottom:10px;">',
      '    <select id="ev-role-filter" class="input-select">' + roleOpts + '</select>',
      '    <select id="ev-ch-filter" class="input-select">',
      '      <option value="all"' + (chFilter === "all" ? " selected" : "") + '>全部渠道</option>',
      '      <option value="gui"' + (chFilter === "gui" ? " selected" : "") + '>GUI 桌面操作</option>',
      '      <option value="cli"' + (chFilter === "cli" ? " selected" : "") + '>CLI 终端命令</option>',
      '      <option value="drc"' + (chFilter === "drc" ? " selected" : "") + '>物理 DRC / 门户</option>',
      '      <option value="obs"' + (chFilter === "obs" ? " selected" : "") + '>观察 / 截图</option>',
      '    </select>',
      '    <input id="ev-kw-filter" class="input-text" value="' + esc(filterState.kw || "") + '" placeholder="在步骤命令、坐标、DRC 指标中搜索关键字…" />',
      '  </div>',
      '  <div>' + (evHtml || '<p style="font-size:12.5px;color:#94a3b8;">无匹配步骤记录（部分汇总型运行仅记录版本时间线与终局门限）。</p>') + '</div>',
      '</div>'
    ].join("");
  };
})();
