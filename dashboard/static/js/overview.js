import { esc, fmtDelta, fmtPct, fmtScore, scoreClass } from "./utils.js";

function passTag(ok) {
  return ok
    ? `<span class="pass-tag pass-t" title="严格全对通过 (pass_threshold=1.0)">T</span>`
    : `<span class="pass-tag pass-f" title="存在失败子项 (严格口径未通过)">F</span>`;
}

export function renderGradingBanner(ov, onOpenCase) {
  const ps = ov.pass_standard_zh || {};
  const fixes = ov.judge_audit_fixes || [];
  const mount = document.getElementById("gradingBanner");
  if (!mount) return;

  const fixCards = fixes
    .map((f) => {
      const links = (f.cases || [])
        .map((cid) => `<span class="case-id audit-link" data-jump-case="${esc(cid)}">${esc(cid)}</span>`)
        .join(" ");
      const checks = (f.checks || []).map((ck) => `<code>${esc(ck)}</code>`).join(" ");
      return `
        <div class="audit-item">
          <div class="audit-item-head">
            <strong>#${f.id} ${esc(f.title_zh)}</strong>
            <div class="badge-row">${links}</div>
          </div>
          <div style="margin-bottom:4px;color:var(--muted)">涉及判分键：${checks}</div>
          <div style="color:var(--ink-2)">${esc(f.detail_zh)}</div>
        </div>`;
    })
    .join("");

  mount.innerHTML = `
    <div class="grading-banner">
      <div class="grading-banner-top">
        <div>
          <div class="grading-banner-title">
            <span>${esc(ps.title || "严格全对判分标准（pass_threshold = 1.0）")}</span>
            <span class="badge badge-green">零容错全对口径</span>
            <span class="badge badge-blue">${fixes.length} 处 Judge/源码复核修订（覆盖 ${ov.judge_fixed_case_count || 13} 题）</span>
            ${ps.commit ? `<span class="badge badge-slate" style="font-family:var(--mono)">commit ${esc(ps.commit)} · ${esc(ps.audit_date || "")}</span>` : ""}
          </div>
          <p class="grading-banner-text">${esc(ps.summary || "")}</p>
        </div>
      </div>
      <details class="fold-box" style="margin-top:8px">
        <summary>展开查看 ${fixes.length} 处判分器（Judge）与第一性原理题库复核修正明细（点击题号直达详情）</summary>
        <div class="audit-list">${fixCards}</div>
      </details>
    </div>`;

  mount.querySelectorAll("[data-jump-case]").forEach((el) => {
    el.addEventListener("click", () => onOpenCase(el.dataset.jumpCase, null, "summary"));
  });
}

export function renderKpiGrid(ov) {
  const sol = ov.overall_summary["gpt-6.1-sol"];
  const ast = ov.overall_summary["gpt-6-astra"];
  const ns = ov.nonsat_summary;
  const nf3 = ov.nf3_summary || { count: 0, overall_summary: {} };
  const nf3Sol = nf3.overall_summary?.["gpt-6.1-sol"] || {};
  const nf3Ast = nf3.overall_summary?.["gpt-6-astra"] || {};
  const de = ov.de_summary || { count: 0, overall_summary: {} };
  const deSol = de.overall_summary?.["gpt-6.1-sol"] || {};
  const deAst = de.overall_summary?.["gpt-6-astra"] || {};
  const om = ov.omni_summary || { count: 0, overall_summary: {} };
  const omSol = om.overall_summary?.["gpt-6.1-sol"] || {};
  const omAst = om.overall_summary?.["gpt-6-astra"] || {};
  const d28 = ov.dual_28_summary;
  const gf = ov.gdpx_summary || { count: 0 };
  const cb = ov.collab_summary || { count: 0, overall_summary: {} };
  const cbSol = cb.overall_summary?.["gpt-6.1-sol"] || {};
  const cbAst = cb.overall_summary?.["gpt-6-astra"] || {};
  const cbLun = cb.overall_summary?.["gpt-6-luna"] || {};
  const s29 = ov.selected_29_sol_summary;
  const ms = ov.mourn_summary || { count: 0 };
  const sharedGapAll = ast.shared_mean - sol.shared_mean;
  const sharedGapNs = ns.astra_shared_mean - ns.sol_shared_mean;
  const cards = [
    {
      label: `归档总规模（${ov.selected_cases_count || 47} 题精选 + ${ms.count} 题 Mourn-Case）`,
      value: `${ov.total_cases} 题 / ${ov.total_episodes} 局`,
      sub: `<span>${ov.total_agent_trajectories} 条角色轨迹</span><span>判分标准：<code>pass=1.0</code></span><span>推理：<code>${esc(ov.reasoning_effort)}</code></span>`,
    },
    {
      label: "GPT-6.1-Sol (high) 全量 23 题（严格 1.0）",
      value: `${fmtPct(sol.baseline_mean)} → ${fmtPct(sol.shared_mean)}`,
      sub: `<span>共享退化 ${fmtDelta(sol.delta_mean)}</span>${d28 ? `<span>双模 ${d28.count} 题：${fmtPct(d28.sol_baseline_mean)}→${fmtPct(d28.sol_shared_mean)}</span>` : ""}${s29 ? `<span>盲并发 ${s29.count} 题：${fmtPct(s29.sol_baseline_mean)}→${fmtPct(s29.sol_shared_mean)}</span>` : ""}`,
    },
    {
      label: "GPT-6-Astra (high) 全量 23 题（严格 1.0）",
      value: `${fmtPct(ast.baseline_mean)} → ${fmtPct(ast.shared_mean)}`,
      sub: `<span>共享退化 ${fmtDelta(ast.delta_mean)}</span>${d28 ? `<span>双模 ${d28.count} 题：${fmtPct(d28.astra_baseline_mean)}→${fmtPct(d28.astra_shared_mean)}</span>` : ""}<span>Shared 领先 Sol ${fmtDelta(sharedGapAll)}</span>`,
    },
    {
      label: `NF3 · 三期双模精选（${nf3.count} 题 · KiCad / FontForge）`,
      value: `Sol ${fmtPct(nf3Sol.baseline_mean || 0)} → ${fmtPct(nf3Sol.shared_mean || 0)}`,
      sub: `<span>Sol ${fmtDelta(nf3Sol.delta_mean || 0)} (${esc(nf3Sol.shared_joint_pass || "")})</span><span>Astra ${fmtPct(nf3Ast.baseline_mean || 0)}→${fmtPct(nf3Ast.shared_mean || 0)} (${fmtDelta(nf3Ast.delta_mean || 0)})</span>`,
    },
    {
      label: `DE-v1 · 五缺失领域双模精选（${de.count} 题 · 生科/机器人/统计/游戏/后期）`,
      value: `Sol ${fmtPct(deSol.baseline_mean || 0)} → ${fmtPct(deSol.shared_mean || 0)}`,
      sub: `<span>Sol ${fmtDelta(deSol.delta_mean || 0)} (${esc(deSol.shared_joint_pass || "")})</span><span>Astra ${fmtPct(deAst.baseline_mean || 0)}→${fmtPct(deAst.shared_mean || 0)} (${fmtDelta(deAst.delta_mean || 0)})</span>`,
    },
    {
      label: `OG/OM-w3 · 纯盲 3D 游戏与取证（${om.count} 题 · Minetest / ImageJ）`,
      value: `Sol ${fmtPct(omSol.baseline_mean || 0)} → ${fmtPct(omSol.shared_mean || 0)}`,
      sub: `<span>Sol ${fmtDelta(omSol.delta_mean || 0)} (${esc(omSol.shared_joint_pass || "")})</span><span>Astra ${fmtPct(omAst.baseline_mean || 0)}→${fmtPct(omAst.shared_mean || 0)} (${fmtDelta(omAst.delta_mean || 0)})</span>`,
    },
    {
      label: `GDPx-Frontier 精选（${gf.count} 题 · GF / GF2）`,
      value: `${fmtPct(gf.sol_baseline_mean)} → ${fmtPct(gf.sol_shared_mean)}`,
      sub: `<span>Sol 共享退化 ${fmtDelta(gf.sol_delta_mean)}</span><span>严格通过 ${esc(gf.sol_baseline_pass)} → ${esc(gf.sol_shared_pass)}</span><span>显著掉分 ${gf.drop_cases_count}/${gf.count} 题</span>`,
    },
    {
      label: `Explicit-Collab · 明示协作精选（${cb.count} 题 · AC）`,
      value: `Sol ${fmtPct(cbSol.baseline_mean || 0)} → ${fmtPct(cbSol.shared_mean || 0)}`,
      sub: `<span>Sol Dual→Shared ${fmtDelta(cbSol.delta_mean || 0)}</span><span>Astra ${fmtPct(cbAst.baseline_mean || 0)}→${fmtPct(cbAst.shared_mean || 0)}</span><span>Luna ${fmtPct(cbLun.baseline_mean || 0)}→${fmtPct(cbLun.shared_mean || 0)}</span>`,
    },
    {
      label: `非饱和核心区分集（${ns.count} 题 · 剔除 8 题满平）`,
      value: `Sol ${fmtPct(ns.sol_shared_mean)} · Astra ${fmtPct(ns.astra_shared_mean)}`,
      sub: `<span>Sol 严格通过 ${esc(ns.sol_baseline_pass)}→${esc(ns.sol_shared_pass)}</span><span>Astra 严格通过 ${esc(ns.astra_baseline_pass)}→${esc(ns.astra_shared_pass)}</span><span>Shared 分差 ${fmtDelta(sharedGapNs)}</span>`,
    },
    {
      label: `Mourn-Case · CONC Batch 1（${ms.count} 题）`,
      value: `Shared 均分 ${fmtPct(ms.mean_score_scored)}`,
      sub: `<span>模型 <code>gpt-6-sol</code> (Shared-Only)</span><span>有效评分 ${ms.scored_count}/${ms.count} 题</span><span>含 ${ms.total_screenshots || 0} 张真实桌面截屏</span>`,
    },
  ];
  document.getElementById("kpiGrid").innerHTML = cards
    .map(
      (c) => `
      <div class="kpi-card">
        <div class="kpi-label">${c.label}</div>
        <div class="kpi-value">${c.value}</div>
        <div class="kpi-sub">${c.sub}</div>
      </div>`
    )
    .join("");
}

export function renderAggCharts(ov, dim, activeFilters, onPick) {
  const rows = ov.taxonomy[dim] || [];
  const wrap = document.getElementById("aggChartGrid");
  wrap.innerHTML = rows
    .map((r) => {
      const isSelected =
        (dim === "batches" && activeFilters.batch === r.key) ||
        (dim === "mechanisms" && activeFilters.mech === r.key) ||
        (dim === "domains" && activeFilters.domain === r.key);
      return `
        <div class="agg-card ${isSelected ? "active-filter" : ""}" style="border-top-color:${esc(r.color)}" data-dim="${esc(dim)}" data-key="${esc(r.key)}">
          <div class="agg-head">
            <div class="agg-name">${esc(r.label)}</div>
            <span class="agg-count">${r.count} 题</span>
          </div>
          ${r.desc ? `<div class="agg-desc">${esc(r.desc)}</div>` : ""}
          ${
            r.is_mourn_only
              ? `<div class="mini-bar-row">
                  <span style="color:#e11d48;font-weight:700">6-Sol</span>
                  <div class="mini-bar-track">
                    <div class="mini-bar-shared" style="width:${((r.sol_shared || 0) * 100).toFixed(1)}%;background:#e11d48"></div>
                  </div>
                  <span class="mini-bar-num">${fmtPct(r.sol_shared)} (Shared)</span>
                </div>
                <div class="muted-label" style="margin-top:6px;font-size:11px;font-family:var(--mono)">Mourn-Case · gpt-6-sol Shared-Only · 有效评分 ${r.mourn_scored_count || 7}/${r.count} 题</div>`
              : `<div class="mini-bar-row">
                  <span style="color:#2563eb;font-weight:700">Sol</span>
                  <div class="mini-bar-track">
                    <div class="mini-bar-base" style="width:${((r.sol_baseline || 0) * 100).toFixed(1)}%;background:#2563eb"></div>
                    <div class="mini-bar-shared" style="width:${((r.sol_shared || 0) * 100).toFixed(1)}%;background:#2563eb"></div>
                  </div>
                  <span class="mini-bar-num" title="共享均分 / 退化幅度（严格全对率 ${fmtPct(r.sol_shared_pass_rate)}）">${fmtPct(r.sol_shared)} ${fmtDelta(r.sol_delta)}</span>
                </div>
                ${
                  r.has_astra
                    ? `<div class="mini-bar-row">
                        <span style="color:#7c3aed;font-weight:700">Astra</span>
                        <div class="mini-bar-track">
                          <div class="mini-bar-base" style="width:${((r.astra_baseline || 0) * 100).toFixed(1)}%;background:#7c3aed"></div>
                          <div class="mini-bar-shared" style="width:${((r.astra_shared || 0) * 100).toFixed(1)}%;background:#7c3aed"></div>
                        </div>
                        <span class="mini-bar-num" title="共享均分 / 退化幅度（严格全对率 ${fmtPct(r.astra_shared_pass_rate)}）">${fmtPct(r.astra_shared)} ${fmtDelta(r.astra_delta)}</span>
                      </div>
                      <div class="muted-label" style="margin-top:6px;font-size:11px;font-family:var(--mono)">严格全对率(Shared)：Sol ${fmtPct(r.sol_shared_pass_rate)} · Astra ${fmtPct(r.astra_shared_pass_rate)}${r.astra_count < r.dual_count ? `（Astra 覆盖 ${r.astra_count}/${r.dual_count} 题）` : ""}${r.mourn_count ? `（另含 ${r.mourn_count} 题 Mourn-Case）` : ""}</div>`
                    : `<div class="muted-label" style="margin-top:6px;font-size:11px;font-family:var(--mono)">严格全对率(Shared)：Sol ${fmtPct(r.sol_shared_pass_rate)} · 第一性原理精选（GPT-6.1-Sol 已完测）</div>`
                }`
          }
        </div>`;
    })
    .join("");

  wrap.querySelectorAll(".agg-card").forEach((el) => {
    el.addEventListener("click", () => onPick(el.dataset.dim, el.dataset.key));
  });
}

function renderCaseCard(c) {
  const swBadges = c.software_stack
    .map((s) => `<span class="badge badge-slate">${esc(s)}</span>`)
    .join("");
  const sensBadge =
    c.is_mourn_case
      ? `<span class="badge badge-mourn">Mourn-Case</span>`
      : c.sensitivity_cat === "strong_drop"
      ? `<span class="badge badge-red">${esc(c.sensitivity_zh)}</span>`
      : c.sensitivity_cat === "saturated"
      ? `<span class="badge badge-green">${esc(c.sensitivity_zh)}</span>`
      : `<span class="badge badge-amber">${esc(c.sensitivity_zh)}</span>`;
  const judgeBadge = c.has_judge_fix
    ? `<span class="badge badge-cyan" title="本次复核中修正过判分器误伤检查项">Judge 已修订</span>`
    : "";
  const batchBadge = c.is_mourn_case
    ? `<span class="badge badge-mourn">Mourn-Case</span>`
    : c.is_collab_case
    ? `<span class="badge badge-green" title="明示同伴双向依赖协作 (Dual Desktop → Shared Desktop)">${esc(c.batch_short)}</span>`
    : `<span class="badge badge-blue">${esc(c.batch_short)}</span>`;
  const lunaBadge = c.luna
    ? `<span class="badge badge-slate" title="GPT-6-Luna Dual → Shared 均分">Luna ${fmtScore(c.luna.baseline.mean_score)}→${fmtScore(c.luna.shared.mean_score)}</span>`
    : "";
  const shotBadge = c.is_mourn_case && c.mourn_run?.screenshots_total
    ? `<span class="badge badge-slate">📸 ${c.mourn_run.screenshots_total} 张截屏</span>`
    : "";
  const rolesHtml = (c.roles || [])
    .map(
      (r) => `
      <div class="role-chip">
        <strong>${esc(r.name_zh)}</strong>
        <code>${esc(r.role)}</code>
      </div>`
    )
    .join("");

  return `
    <article class="case-card" data-case-id="${esc(c.id)}">
      <div class="case-card-top">
        <div class="badge-row">
          <span class="case-id">${esc(c.id)}</span>
          ${batchBadge}
          <span class="badge badge-purple">${esc(c.mechanism_short)}</span>
          ${shotBadge}
          ${lunaBadge}
          ${judgeBadge}
        </div>
        ${c.is_mourn_case ? `<span class="badge badge-slate">${esc(c.complexity_zh || "Shared-Only")}</span>` : sensBadge}
      </div>
      <div class="case-title-zh" data-open-tab="summary">${esc(c.title_zh)}</div>
      <div class="case-summary">${esc(c.summary_zh)}</div>
      <div class="case-contention"><strong>核心竞争原语：</strong>${esc(c.contention_zh)}</div>
      <div class="badge-row">${swBadges}</div>
      <div class="case-roles">${rolesHtml}</div>
      ${
        c.is_mourn_case
          ? `<div class="score-pair">
              <div class="score-box">
                <div class="score-box-head"><span style="color:#e11d48">GPT-6-Sol · Shared</span><span class="muted-label">A / B</span></div>
                <div class="score-vals">${fmtScore(c.mourn_run.score_a)} / ${fmtScore(c.mourn_run.score_b)}${c.mourn_run.mean_score != null ? passTag(c.mourn_run.joint_pass) : ""}</div>
              </div>
              <div class="score-box">
                <div class="score-box-head"><span>执行步数 / 截屏</span><span class="muted-label">CONC Batch 1</span></div>
                <div class="score-vals" style="font-size:12px">A:${c.mourn_run.steps_a} 步 · B:${c.mourn_run.steps_b} 步</div>
              </div>
            </div>`
          : !c.astra
          ? `<div class="score-pair">
              <div class="score-box">
                <div class="score-box-head"><span style="color:#2563eb">GPT-6.1-Sol</span>${fmtDelta(c.sol.delta)}</div>
                <div class="score-vals">${fmtScore(c.sol.baseline.mean_score)}${passTag(c.sol.baseline.joint_pass)} → ${fmtScore(c.sol.shared.mean_score)}${passTag(c.sol.shared.joint_pass)}</div>
              </div>
              <div class="score-box">
                <div class="score-box-head"><span>Shared 竞争遥测</span><span class="muted-label">${esc(c.batch_short)}</span></div>
                <div class="score-vals" style="font-size:12px">焦点 ${c.shared_metrics?.["gpt-6.1-sol"]?.focus_flips ?? 0} · 误键 ${c.shared_metrics?.["gpt-6.1-sol"]?.misrouted_keystrokes ?? 0}</div>
              </div>
            </div>`
          : `<div class="score-pair">
              <div class="score-box">
                <div class="score-box-head"><span style="color:#2563eb">GPT-6.1-Sol${c.is_collab_case ? " (Dual→Sha)" : ""}</span>${fmtDelta(c.sol.delta)}</div>
                <div class="score-vals">${fmtScore(c.sol.baseline.mean_score)}${passTag(c.sol.baseline.joint_pass)} → ${fmtScore(c.sol.shared.mean_score)}${passTag(c.sol.shared.joint_pass)}</div>
              </div>
              <div class="score-box">
                <div class="score-box-head"><span style="color:#7c3aed">GPT-6-Astra${c.is_collab_case ? " (Dual→Sha)" : ""}</span>${fmtDelta(c.astra.delta)}</div>
                <div class="score-vals">${fmtScore(c.astra.baseline.mean_score)}${passTag(c.astra.baseline.joint_pass)} → ${fmtScore(c.astra.shared.mean_score)}${passTag(c.astra.shared.joint_pass)}</div>
              </div>
            </div>`
      }
      <div class="card-actions">
        <button class="btn-ghost" data-open-tab="context">任务上下文</button>
        <button class="btn-ghost" data-open-tab="timeline">共享时间线</button>
        <button class="btn-primary" data-open-tab="trajectory">完整轨迹</button>
      </div>
    </article>`;
}

function renderCompactTable(cases) {
  return `
    <div class="table-scroll">
      <table class="data-table">
        <thead>
          <tr>
            <th>题号</th><th>批次</th><th>竞争机制</th><th>中文任务名称</th>
            <th>Sol 基线→共享</th><th>Astra 基线→共享</th><th>操作</th>
          </tr>
        </thead>
        <tbody>
          ${cases
            .map(
              (c) => `
            <tr data-case-id="${esc(c.id)}">
              <td><span class="case-id">${esc(c.id)}</span></td>
              <td><span class="badge ${c.is_mourn_case ? "badge-mourn" : "badge-blue"}">${esc(c.batch_short)}</span></td>
              <td><span class="badge badge-purple">${esc(c.mechanism_short)}</span></td>
              <td><strong>${esc(c.title_zh)}</strong> ${c.has_judge_fix ? `<span class="badge badge-cyan">Judge 已修订</span>` : ""}<div class="muted-label">${esc(c.software_stack.join(" · "))}</div></td>
              <td style="font-family:var(--mono)">${c.is_mourn_case ? `6-Sol Shared: ${fmtScore(c.mourn_run.score_a)} / ${fmtScore(c.mourn_run.score_b)}` : `${fmtScore(c.sol.baseline.mean_score)}${passTag(c.sol.baseline.joint_pass)} → ${fmtScore(c.sol.shared.mean_score)}${passTag(c.sol.shared.joint_pass)} ${fmtDelta(c.sol.delta)}`}</td>
              <td style="font-family:var(--mono)">${c.is_mourn_case ? `📸 ${c.mourn_run.screenshots_total} 截屏 (Shared-Only)` : !c.astra ? `焦点 ${c.shared_metrics?.["gpt-6.1-sol"]?.focus_flips ?? 0} · 误键 ${c.shared_metrics?.["gpt-6.1-sol"]?.misrouted_keystrokes ?? 0} (待补测 Astra)` : `${fmtScore(c.astra.baseline.mean_score)}${passTag(c.astra.baseline.joint_pass)} → ${fmtScore(c.astra.shared.mean_score)}${passTag(c.astra.shared.joint_pass)} ${fmtDelta(c.astra.delta)}`}</td>
              <td><button class="btn-primary" data-open-tab="trajectory">查看轨迹</button></td>
            </tr>`
            )
            .join("")}
        </tbody>
      </table>
    </div>`;
}

export function renderCaseExplorer(ov, cases, groupBy, onOpenCase) {
  const container = document.getElementById("caseContainer");
  const epCnt = cases.reduce((acc, c) => acc + (c.episode_dirs ? c.episode_dirs.length : 1), 0);
  document.getElementById("filterStatus").textContent = `当前筛选命中 ${cases.length} / ${ov.total_cases} 道基准（共 ${epCnt} 局 / ${epCnt * 2} 条角色轨迹）`;

  if (!cases.length) {
    container.innerHTML = `<div class="loading-banner">未找到匹配的 Case，请尝试放宽筛选条件。</div>`;
    return;
  }
  if (groupBy === "flat") {
    container.innerHTML = renderCompactTable(cases);
  } else {
    const metaLookup = {};
    const taxMap = {
      mechanism: ov.taxonomy.mechanisms,
      batch: ov.taxonomy.batches,
      domain_cat: ov.taxonomy.domains,
      sensitivity_cat: ov.taxonomy.sensitivity,
    }[groupBy] || [];
    taxMap.forEach((m) => (metaLookup[m.key] = m));

    const grouped = new Map();
    for (const m of taxMap) grouped.set(m.key, []);
    for (const c of cases) {
      const k = c[groupBy];
      if (!grouped.has(k)) grouped.set(k, []);
      grouped.get(k).push(c);
    }

    let html = "";
    for (const [k, items] of grouped.entries()) {
      if (!items.length) continue;
      const m = metaLookup[k] || { label: k, color: "#2563eb", desc: "" };
      html += `
        <div class="group-section">
          <div class="group-header" style="border-left-color:${esc(m.color)}">
            <div>
              <div class="group-title">${esc(m.label)}（${items.length} 题）</div>
              ${m.desc ? `<div class="group-sub">${esc(m.desc)}</div>` : ""}
            </div>
          </div>
          <div class="case-grid">${items.map(renderCaseCard).join("")}</div>
        </div>`;
    }
    container.innerHTML = html;
  }

  container.querySelectorAll("[data-open-tab]").forEach((el) => {
    el.addEventListener("click", () => {
      const card = el.closest("[data-case-id]");
      if (card) onOpenCase(card.dataset.caseId, null, el.dataset.openTab);
    });
  });
}

export function renderMatrixView(ov, onOpenCase) {
  const rowsHtml = ov.cases
    .map((c) => {
      if (c.is_mourn_case) {
        const ep = c.episode_dirs[0] || "";
        const mr = c.mourn_run;
        return `
          <tr>
            <td><span class="case-id" style="cursor:pointer" data-cid="${esc(c.id)}" data-ep="${esc(ep)}">${esc(c.id)}</span></td>
            <td><span class="badge badge-mourn">Mourn-Case</span></td>
            <td><span class="badge badge-purple">${esc(c.mechanism_short)}</span></td>
            <td style="min-width:240px"><strong>${esc(c.title_zh)}</strong> ${c.has_judge_fix ? `<span class="badge badge-cyan">离线复评</span>` : ""}</td>
            <td style="text-align:center;color:var(--muted)">—</td>
            <td class="score-cell ${scoreClass(mr.mean_score)}" data-cid="${esc(c.id)}" data-ep="${esc(ep)}" title="gpt-6-sol Shared 均分 (A:${fmtScore(mr.score_a)} / B:${fmtScore(mr.score_b)})">${fmtScore(mr.mean_score)}${mr.mean_score != null ? passTag(mr.joint_pass) : ""}</td>
            <td style="text-align:center;color:var(--muted)">6-Sol</td>
            <td style="text-align:center;color:var(--muted)">—</td>
            <td style="text-align:center;color:var(--muted)">—</td>
            <td style="text-align:center;color:var(--muted)">—</td>
            <td style="font-family:var(--mono);white-space:nowrap">A:${mr.steps_a} / B:${mr.steps_b} 步 · 📸${mr.screenshots_total}</td>
          </tr>`;
      }
      const baseEpSol = c.episode_dirs.find((e) => !e.startsWith("shared") && e.includes("sol")) || "";
      const shEpSol = c.episode_dirs.find((e) => e.startsWith("shared") && e.includes("sol")) || "";
      const baseEpAst = c.episode_dirs.find((e) => !e.startsWith("shared") && e.includes("astra")) || "";
      const shEpAst = c.episode_dirs.find((e) => e.startsWith("shared") && e.includes("astra")) || "";
      if (!c.astra) {
        const solTel = (c.shared_metrics && c.shared_metrics["gpt-6.1-sol"]) || {};
        const sw = solTel.interleaving_role_switches ?? "—";
        const flips = solTel.focus_flips ?? "—";
        return `
          <tr>
            <td><span class="case-id" style="cursor:pointer" data-cid="${esc(c.id)}" data-ep="${esc(shEpSol)}">${esc(c.id)}</span></td>
            <td><span class="badge badge-blue">${esc(c.batch_short)}</span></td>
            <td><span class="badge badge-purple">${esc(c.mechanism_short)}</span></td>
            <td style="min-width:240px"><strong>${esc(c.title_zh)}</strong> ${c.has_judge_fix ? `<span class="badge badge-cyan">已深修</span>` : ""} <span class="badge badge-amber">GDPx 精选</span></td>
            <td class="score-cell ${scoreClass(c.sol.baseline.mean_score)}" data-cid="${esc(c.id)}" data-ep="${esc(baseEpSol)}">${fmtScore(c.sol.baseline.mean_score)}${passTag(c.sol.baseline.joint_pass)}</td>
            <td class="score-cell ${scoreClass(c.sol.shared.mean_score)}" data-cid="${esc(c.id)}" data-ep="${esc(shEpSol)}">${fmtScore(c.sol.shared.mean_score)}${passTag(c.sol.shared.joint_pass)}</td>
            <td style="text-align:center;font-family:var(--mono)">${fmtDelta(c.sol.delta)}</td>
            <td style="text-align:center;color:var(--muted)">—</td>
            <td style="text-align:center;color:var(--muted)">—</td>
            <td style="text-align:center;color:var(--muted)">—</td>
            <td style="font-family:var(--mono);white-space:nowrap">Sol 切换 ${sw} / 焦点 ${flips}</td>
          </tr>`;
      }
      const astTel = (c.shared_metrics && c.shared_metrics["gpt-6-astra"]) || {};
      const sw = astTel.interleaving_role_switches ?? "—";
      const flips = astTel.focus_flips ?? "—";
      return `
        <tr>
          <td><span class="case-id" style="cursor:pointer" data-cid="${esc(c.id)}" data-ep="${esc(shEpAst)}">${esc(c.id)}</span></td>
          <td><span class="badge ${c.is_collab_case ? "badge-green" : "badge-blue"}">${esc(c.batch_short)}</span></td>
          <td><span class="badge badge-purple">${esc(c.mechanism_short)}</span></td>
          <td style="min-width:240px"><strong>${esc(c.title_zh)}</strong> ${c.has_judge_fix ? `<span class="badge badge-cyan">Judge 已修订</span>` : ""} ${c.is_collab_case ? `<span class="badge badge-green">明示协作</span>` : c.is_omni_case ? `<span class="badge badge-cyan">OG/OM 纯盲</span>` : c.is_de_case ? `<span class="badge badge-green">DE 五领域</span>` : c.is_nf3_case ? `<span class="badge badge-purple">NF3 三期</span>` : c.is_core_15 ? `<span class="badge badge-amber">核心 15</span>` : `<span class="badge badge-green">满平</span>`}</td>
          <td class="score-cell ${scoreClass(c.sol.baseline.mean_score)}" data-cid="${esc(c.id)}" data-ep="${esc(baseEpSol)}">${fmtScore(c.sol.baseline.mean_score)}${passTag(c.sol.baseline.joint_pass)}</td>
          <td class="score-cell ${scoreClass(c.sol.shared.mean_score)}" data-cid="${esc(c.id)}" data-ep="${esc(shEpSol)}">${fmtScore(c.sol.shared.mean_score)}${passTag(c.sol.shared.joint_pass)}</td>
          <td style="text-align:center;font-family:var(--mono)">${fmtDelta(c.sol.delta)}</td>
          <td class="score-cell ${scoreClass(c.astra.baseline.mean_score)}" data-cid="${esc(c.id)}" data-ep="${esc(baseEpAst)}">${fmtScore(c.astra.baseline.mean_score)}${passTag(c.astra.baseline.joint_pass)}</td>
          <td class="score-cell ${scoreClass(c.astra.shared.mean_score)}" data-cid="${esc(c.id)}" data-ep="${esc(shEpAst)}">${fmtScore(c.astra.shared.mean_score)}${passTag(c.astra.shared.joint_pass)}</td>
          <td style="text-align:center;font-family:var(--mono)">${fmtDelta(c.astra.delta)}</td>
          <td style="font-family:var(--mono);white-space:nowrap">切换 ${sw} / 焦点 ${flips}</td>
        </tr>`;
    })
    .join("");

  const wrap = document.getElementById("matrixWrap");
  wrap.innerHTML = `
    <table class="data-table">
      <thead>
        <tr>
          <th>题号</th><th>批次</th><th>竞争机制</th><th>中文任务名</th>
          <th>Sol 基线</th><th>Sol 共享</th><th>Sol Δ</th>
          <th>Astra 基线</th><th>Astra 共享</th><th>Astra Δ</th>
          <th>Astra 共享交错/焦点</th>
        </tr>
      </thead>
      <tbody>${rowsHtml}</tbody>
    </table>`;

  wrap.querySelectorAll("[data-cid]").forEach((el) => {
    el.addEventListener("click", () => onOpenCase(el.dataset.cid, el.dataset.ep, "trajectory"));
  });
}
