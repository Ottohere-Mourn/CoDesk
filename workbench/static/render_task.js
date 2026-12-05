(function () {
  var esc = window.esc;

  window.renderTaskSpecPanel = function (task, suiteMap) {
    var el = document.getElementById("panel-spec");
    if (!task) {
      el.innerHTML = '<div class="card">请在左侧选择一项任务查看详细设定、初始资源与评测指标。</div>';
      return;
    }
    var suite = suiteMap[task.suite_id] || {};
    var swBadges = (task.software || []).map(function (s) {
      return '<span class="badge badge-neutral">' + esc(s) + '</span>';
    }).join(" ");

    var rolesHtml = (task.roles || []).map(function (r) {
      var promptBlock = r.prompt
        ? '<details class="prompt-box"><summary>查看该角色原始任务指令 (Prompt)</summary><pre class="code-pre" style="margin-top:6px;max-height:240px;">' + esc(r.prompt) + '</pre></details>'
        : "";
      return '<div style="padding:8px 10px;border:1px solid #e2e8f0;border-radius:6px;margin-bottom:8px;background:#fcfdff;">' +
        '<div style="font-weight:700;font-size:13px;color:#1e3a8a;margin-bottom:3px;">' + esc(r.role) + '</div>' +
        '<div style="font-size:12.5px;line-height:1.5;">' + esc(r.goal_zh) + '</div>' +
        promptBlock + '</div>';
    }).join("");

    var resList = (task.initial_resources || []).map(function (x) {
      return '<li style="margin-bottom:5px;">' + esc(x) + '</li>';
    }).join("");

    var budgetPairs = Object.keys(task.budget_spec || {}).map(function (k) {
      var v = task.budget_spec[k];
      return '<div><span style="color:#64748b;">' + esc(k) + '：</span><strong>' + esc(typeof v === "object" ? JSON.stringify(v) : v) + '</strong></div>';
    }).join("");

    var metricList = (task.evaluation_metrics || []).map(function (m) {
      return '<li style="margin-bottom:5px;">' + esc(m) + '</li>';
    }).join("");

    var gateRows = (task.gate_items || []).map(function (g) {
      var cls = g.sample_passed ? "status-pass" : "status-fail";
      return '<tr><td>' + esc(g.scope) + '</td><td>' + esc(g.label_zh) + '</td><td style="font-family:monospace;font-size:11.5px;color:#64748b;">' + esc(g.key) + '</td><td><span class="' + cls + '">' + (g.sample_passed ? "样本通过" : "样本未过") + '</span></td></tr>';
    }).join("");

    var resRows = (task.model_results || []).map(function (r) {
      var s = String(r.summary || "");
      var badgeCls = (s.indexOf("FAIL") >= 0 || s.indexOf("受损") >= 0 || s.indexOf("0.0") >= 0) ? "status-fail" : "status-pass";
      return '<tr><td><strong>' + esc(r.model) + '</strong></td><td>' + esc(r.mode) + '</td><td><span class="' + badgeCls + '">' + esc(s) + '</span></td></tr>';
    }).join("");

    var keyShotHtml = task.key_screenshot
      ? '<div class="card" style="margin-top:14px;"><h3><span>桌面关键证据帧预览</span><span style="font-size:12px;color:#64748b;">点击图片可放大查看</span></h3>' +
        '<img src="/api/media/' + encodeURI(task.key_screenshot) + '" data-preview-img="/api/media/' + encodeURI(task.key_screenshot) + '" data-preview-lbl="' + esc(task.id) + ' 关键证据帧" style="max-height:280px;border-radius:6px;border:1px solid #dde3ec;cursor:pointer;" /></div>'
      : '';

    el.innerHTML = [
      '<div class="card">',
      '  <div style="display:flex;justify-content:space-between;align-items:flex-start;gap:12px;flex-wrap:wrap;">',
      '    <div>',
      '      <div style="display:flex;gap:6px;align-items:center;margin-bottom:6px;flex-wrap:wrap;">',
      '        <span class="badge badge-' + esc(task.origin_line) + '">' + esc(suite.short_name || task.suite_id) + '</span>',
      '        <span class="badge badge-neutral">' + esc(task.concurrency) + '</span>',
      '        <span class="badge badge-neutral">' + esc(task.interaction_mode) + '</span>',
      '        <span class="badge badge-traj">' + esc(task.headline_status) + '</span>',
      '      </div>',
      '      <h2>' + esc(task.title_zh) + '</h2>',
      '      <div style="font-size:12px;color:#64748b;margin-bottom:8px;">任务 ID: <code>' + esc(task.id) + '</code> · 原始副标题: ' + esc(task.subtitle || "-") + '</div>',
      '      <div style="display:flex;gap:5px;flex-wrap:wrap;">' + swBadges + '</div>',
      '    </div>',
      '    <div style="display:flex;gap:8px;">',
      (task.trajectory_count > 0 ? '<button class="btn btn-primary" data-switch-tab="trajectory">打开轨迹回放 (' + task.trajectory_count + ')</button>' : ''),
      '      <button class="btn btn-light" data-switch-tab="tuning">调整此任务 / 看源码</button>',
      '    </div>',
      '  </div>',
      '</div>',
      '<div class="card">',
      '  <h3><span>预设冲突点与并发干扰机制</span><span class="badge badge-mourn">' + esc(task.conflict_family_zh) + '</span></h3>',
      '  <p style="margin:0;font-size:13px;line-height:1.6;">' + esc(task.conflict_point_zh) + '</p>',
      '</div>',
      '<div class="grid-2">',
      '  <div class="card" style="margin-bottom:0;"><h3>各角色分工目标与原始指令</h3>' + rolesHtml + '</div>',
      '  <div class="card" style="margin-bottom:0;">',
      '    <h3>初始资源与环境预置</h3><ul style="margin:0 0 12px;padding-left:18px;font-size:12.5px;line-height:1.55;">' + resList + '</ul>',
      '    <h3>运行预算与实验臂参数</h3><div style="font-size:12.5px;line-height:1.7;background:#f8fafc;padding:8px 10px;border-radius:6px;border:1px solid #e2e8f0;">' + (budgetPairs || "默认套件规范") + '</div>',
      '  </div>',
      '</div>',
      '<div class="grid-2" style="margin-top:14px;">',
      '  <div class="card" style="margin-bottom:0;"><h3>评测指标与 Oracle 判分准则</h3><ul style="margin:0;padding-left:18px;font-size:12.5px;line-height:1.6;">' + metricList + '</ul></div>',
      '  <div class="card" style="margin-bottom:0;"><h3>多模型 / 多实验臂实测结果</h3><table class="table"><thead><tr><th>参测模型</th><th>运行模式 / 实验臂</th><th>核心结果</th></tr></thead><tbody>' + resRows + '</tbody></table></div>',
      '</div>',
      keyShotHtml,
      (gateRows ? '<div class="card" style="margin-top:14px;"><h3>细粒度检查项门限字典（中英对照）</h3><table class="table"><thead><tr><th style="width:110px;">归属范围</th><th>中文检查项释义</th><th>原始字段名</th><th style="width:95px;">代表局状态</th></tr></thead><tbody>' + gateRows + '</tbody></table></div>' : '')
    ].join("");
  };

  window.renderTuningPanel = function (task, allTasks) {
    var el = document.getElementById("panel-tuning");
    if (!task) {
      el.innerHTML = '<div class="card">请先在左侧选择一项任务。</div>';
      return;
    }
    var t = task.tuning || {};
    var statuses = ["待评估", "保持原样", "需收紧冲突点", "需放宽步数或超时", "需修正评分Oracle", "优先复跑"];
    var stOpts = statuses.map(function (s) {
      return '<option value="' + esc(s) + '"' + ((t.tuning_status || "待评估") === s ? " selected" : "") + '>' + esc(s) + '</option>';
    }).join("");
    var prios = ["常规", "高优", "暂缓"];
    var prOpts = prios.map(function (p) {
      return '<option value="' + esc(p) + '"' + ((t.priority || "常规") === p ? " selected" : "") + '>' + esc(p) + '</option>';
    }).join("");

    var srcBtns = (task.source_files || []).map(function (sf, idx) {
      return '<button class="btn btn-light src-file-btn" data-src-path="' + esc(sf) + '">' + (idx === 0 ? "📄 " : "📑 ") + esc(sf) + '</button>';
    }).join(" ");

    var tunedRows = (allTasks || []).filter(function (x) {
      return x.tuning && x.tuning.tuning_status && x.tuning.tuning_status !== "待评估";
    }).map(function (x) {
      return '<tr class="clickable" data-jump-task="' + esc(x.id) + '"><td><strong>' + esc(x.id) + '</strong></td><td><span class="badge badge-tuned">' + esc(x.tuning.tuning_status) + '</span></td><td>' + esc(x.tuning.priority || "") + '</td><td>' + esc(x.tuning.notes || x.tuning.conflict_adjustment || "-") + '</td></tr>';
    }).join("");

    el.innerHTML = [
      '<div class="grid-2">',
      '  <div class="card" style="margin-bottom:0;">',
      '    <h3><span>任务参数调整与复盘标注 · ' + esc(task.id) + '</span><span id="tuning-save-msg" style="font-size:12px;color:#15803d;">' + (t.updated_at ? "上次保存: " + esc(t.updated_at) : "") + '</span></h3>',
      '    <div style="display:grid;grid-template-columns:1fr 1fr;gap:10px;margin-bottom:10px;">',
      '      <div><label style="font-size:12px;color:#475569;">调优状态标签</label><select id="tune-status" class="input-select">' + stOpts + '</select></div>',
      '      <div><label style="font-size:12px;color:#475569;">调整优先级</label><select id="tune-priority" class="input-select">' + prOpts + '</select></div>',
      '      <div><label style="font-size:12px;color:#475569;">建议单角色超时 (秒)</label><input id="tune-timeout" class="input-text" value="' + esc(t.proposed_timeout_s || "") + '" placeholder="如 1800 / 3600" /></div>',
      '      <div><label style="font-size:12px;color:#475569;">建议步数 / 动作上限</label><input id="tune-steps" class="input-text" value="' + esc(t.proposed_step_budget || "") + '" placeholder="如 90 步 / 不限 CLI" /></div>',
      '    </div>',
      '    <div style="margin-bottom:8px;"><label style="font-size:12px;color:#475569;">冲突点 / 初始资源调整设想</label><textarea id="tune-conflict" rows="2" placeholder="例如：增加门户签收版本锁提示、调整 SSO 过期时间、收紧共享文档初始状态…">' + esc(t.conflict_adjustment || "") + '</textarea></div>',
      '    <div style="margin-bottom:8px;"><label style="font-size:12px;color:#475569;">评测指标 / Oracle 判分修正方案</label><textarea id="tune-oracle" rows="2" placeholder="例如：拆分耦合总重子门限、区分超时与有效业务失败、放宽像素容差…">' + esc(t.oracle_adjustment || "") + '</textarea></div>',
      '    <div style="margin-bottom:10px;"><label style="font-size:12px;color:#475569;">轨迹分析备注</label><textarea id="tune-notes" rows="2" placeholder="记录轨迹中观察到的根因与改进方向…">' + esc(t.notes || "") + '</textarea></div>',
      '    <button id="btn-save-tuning" class="btn btn-primary" data-task-id="' + esc(task.id) + '">保存任务调整方案</button>',
      '  </div>',
      '  <div class="card" style="margin-bottom:0;">',
      '    <h3>已标注调优的任务清单</h3>',
      (tunedRows ? '<table class="table"><thead><tr><th>任务ID</th><th>状态</th><th>优先级</th><th>调整摘要</th></tr></thead><tbody>' + tunedRows + '</tbody></table>' : '<p style="font-size:12.5px;color:#64748b;">当前尚无已标注调优的任务。在左侧表单保存后将在此汇总，并支持一键导出 JSON 清单。</p>'),
      '  </div>',
      '</div>',
      '<div class="card" style="margin-top:14px;">',
      '  <h3><span>关联任务源码与评测审计报告查看器</span></h3>',
      '  <div style="display:flex;gap:8px;flex-wrap:wrap;margin-bottom:10px;">' + (srcBtns || '<span style="font-size:12px;color:#64748b;">无关联源码路径</span>') + '</div>',
      '  <pre id="source-viewer" class="code-pre">点击上方任一源码或 Markdown 报告按钮，即可在此直接对照阅读原始定义、Fixture 与评分细节。</pre>',
      '</div>'
    ].join("");
  };
})();
