import { state } from "./state.js?v=13";
import { $, aiReviewLabel, escapeHtml, rate, text } from "./utils.js?v=13";
import { currentMode, hasDrawingResult } from "./mode.js?v=13";

export function renderDiagnosis() {
  const payload = state.aiDiagnosis;
  const markdown = payload?.diagnosis || "";
  renderDiagnoseHeader();
  text("#diagnoseStatus", diagnosisStatus(payload));
  text("#diagnoseModel", payload?.model || "-");
  text("#diagnoseElapsed", payload?.elapsedMs != null ? `${payload.elapsedMs} ms` : "-");
  renderDiagnoseMetrics();
  renderCommandCenter();
  renderDiagnoseEvidence();
  renderMarkdown("#diagnoseResult", markdown);
}

function renderDiagnoseHeader() {
  const mode = currentMode();
  text("#diagnoseHeroTitle", mode.id === "acceptance" ? "验收对账结果进入 AI 实时诊断。" : "图纸解析结果进入 AI 实时诊断。");
  text(
    "#diagnoseHeroCopy",
    mode.id === "acceptance"
      ? "基于当前任务的对账结果生成审查报告，逐条解释字段差异与缺失记录。"
      : "基于当前任务的图纸侧结果生成审查报告，优先解释待确认项和证据不足记录。",
  );
}

export function markdownToHtml(value) {
  const lines = String(value || "").split(/\r?\n/);
  const html = [];
  let list = [];
  const flushList = () => {
    if (!list.length) return;
    html.push(`<ul>${list.join("")}</ul>`);
    list = [];
  };
  for (const raw of lines) {
    const line = raw.trim();
    if (!line) {
      flushList();
      continue;
    }
    if (line.startsWith("## ")) {
      flushList();
      html.push(`<h3>${inlineMarkdown(line.slice(3))}</h3>`);
    } else if (line.startsWith("- ")) {
      list.push(`<li>${inlineMarkdown(line.slice(2))}</li>`);
    } else {
      flushList();
      html.push(`<p>${inlineMarkdown(line)}</p>`);
    }
  }
  flushList();
  return html.join("");
}

function renderMarkdown(selector, markdown) {
  const target = $(selector);
  if (!target) return;
  target.innerHTML = markdownToHtml(markdown || "等待 AI 诊断结果。");
}

function inlineMarkdown(value) {
  return escapeHtml(value).replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>");
}

function diagnosisStatus(payload) {
  if (payload?.ok) return "AI 实时诊断完成";
  if (payload?.error) return payload.error;
  return "等待 AI 诊断";
}

function renderDiagnoseMetrics() {
  const summary = state.summary || {};
  const rc = state.reconcile?.summary || {};
  if (currentMode().id === "acceptance") {
    text("#diagnoseMetric1Label", "匹配率");
    text("#diagnoseMetric2Label", "精确匹配率");
    text("#diagnoseMetric3Label", "配线记录");
    text("#diagnoseMetric4Label", "多余误报");
    text("#diagnoseMatchRate", rc["匹配率"] != null ? rate(rc["匹配率"], 2) : "-");
    text("#diagnoseExactRate", rc["精确匹配率"] != null ? rate(rc["精确匹配率"], 2) : "-");
    text("#diagnoseWiringCount", summary.wiring_count ?? state.wiring.length ?? "-");
    text("#diagnoseExtraCount", rc["多余数"] ?? "-");
    return;
  }
  text("#diagnoseMetric1Label", "配线记录");
  text("#diagnoseMetric2Label", "两侧互证");
  text("#diagnoseMetric3Label", "器件对象");
  text("#diagnoseMetric4Label", "待确认项");
  text("#diagnoseMatchRate", summary.wiring_count ?? state.wiring.length ?? "-");
  text("#diagnoseExactRate", summary.verified_count ?? "-");
  text("#diagnoseWiringCount", summary.component_count ?? state.components.length ?? "-");
  text("#diagnoseExtraCount", state.issues?.length || "-");
}

function renderDiagnoseEvidence() {
  const target = $("#diagnoseEvidence");
  if (!target) return;
  const available = Boolean(state.reconcile?.available);
  if (!available) {
    if (!hasDrawingResult()) {
      target.innerHTML = '<div class="empty-hint">完成图纸解析后，这里会展示图纸证据链。</div>';
      return;
    }
    const summary = state.summary || {};
    const items = [
      ["图纸资料", `${summary.source_file_count ?? "-"} 张图纸 / ${summary.title_field_count ?? "-"} 个标题栏字段`],
      ["图纸解析", `${summary.wiring_count ?? state.wiring.length} 条配线记录，${summary.verified_count ?? "-"} 条两侧互证`],
      ["AI 复核闭环", aiReviewLabel(state.aiReview, state.issues)],
    ];
    target.innerHTML = items.map(([label, value]) => `<div><span>${escapeHtml(label)}</span><strong>${escapeHtml(value)}</strong></div>`).join("");
    return;
  }
  const diffs = state.reconcile?.fieldDiffs || [];
  const missing = state.reconcile?.missing || [];
  const diff = diffs[0];
  const items = [
    [
      "字段差异",
      diff
        ? `${diff["线号"] || "-"}：图面 ${diff["提取值"] || "-"} vs 验收表 ${diff["验收值"] || "-"}（共 ${diffs.length} 条）`
        : "未发现字段差异",
    ],
    ["缺失记录", missing.length ? `${missing.length} 条人工有 / 识别无` : "无缺失记录"],
    ["AI 复核闭环", aiReviewLabel(state.aiReview, state.issues)],
  ];
  target.innerHTML = items
    .map(([label, value]) => `<div><span>${escapeHtml(label)}</span><strong>${escapeHtml(value)}</strong></div>`)
    .join("");
}

function renderCommandCenter() {
  const available = Boolean(state.reconcile?.available);
  const diffs = state.reconcile?.fieldDiffs || [];
  const missing = state.reconcile?.missing || [];
  const summary = state.reconcile?.summary || {};
  const diff = diffs[0];

  if (!available) {
    const drawingReady = hasDrawingResult();
    text("#ambiguityTitle", drawingReady ? "图纸解析模式：待确认项优先复核" : "等待图纸解析");
    text("#ambiguitySummary", drawingReady ? "当前未接入验收表，系统先聚焦图纸内部证据不足、单侧记录和脚位缺失。" : "上传图纸并完成解析后，这里会展示图纸侧重点复核项。");
    text("#drawingPinValue", drawingReady ? `${state.summary?.wiring_count ?? state.wiring.length} 条` : "-");
    text("#acceptancePinValue", "未接入");
    text("#ambiguityRoute", drawingReady ? "先查看配线页与器件页证据；如提供 XLSX，可继续生成验收对账差异。" : "等待解析结果。");
    text("#riskStackCount", drawingReady ? `${state.issues?.length || 0} 条` : "-");
  } else if (diff) {
    const no = diff["验收序号"] || "-";
    const wire = diff["线号"] || "-";
    const field = diff["字段"] || "字段";
    text("#ambiguityTitle", `#${no} ${wire} ${field}歧义`);
    text("#ambiguitySummary", `同一条配线在图纸侧与验收表侧出现${field}不一致，系统已单独标出，建议优先复核。`);
    text("#drawingPinValue", diff["提取值"] || "-");
    text("#acceptancePinValue", diff["验收值"] || "-");
    text("#ambiguityRoute", routeText(diff));
    text("#riskStackCount", `${missing.length} 条`);
  } else {
    text("#ambiguityTitle", "未发现字段差异");
    text("#ambiguitySummary", "本次对账没有字段不一致的记录。");
    text("#drawingPinValue", "-");
    text("#acceptancePinValue", "-");
    text("#ambiguityRoute", "无需复核字段差异。");
    text("#riskStackCount", `${missing.length} 条`);
  }
  text("#deliveryStatus", state.workbookUrl ? "Excel 已生成" : "等待生成");
  text("#deliverySummary", deliveryText(summary));
  if (available) renderGroundRisks(missing);
  else renderDrawingRisks(hasDrawingResult() ? state.issues || [] : []);
}

function routeText(diff) {
  const start = diff["起始"] || "";
  const end = diff["终止"] || "";
  const route = start || end ? `${start} → ${end}，` : "";
  return `${route}建议由制图人员确认最终口径后回写验收表或图纸。`;
}

function deliveryText(summary) {
  const matched = summary["匹配数"];
  const total = summary["参考记录数"];
  const extra = summary["多余数"];
  if (matched != null && total != null) {
    return `${matched}/${total} 条命中，${extra ?? 0} 条多余误报；Excel 已包含摘要、配线表、问题清单和逐项对账结果。`;
  }
  if (hasDrawingResult()) return "Excel 已按图纸解析结果生成，包含配线表、器件证据和待确认项；接入验收表后可追加逐行对账。";
  return "完成图纸解析后可下载 Excel，按待确认项逐条翻验。";
}

function renderGroundRisks(missing) {
  const target = $("#groundRiskList");
  if (!target) return;
  if (!missing.length) {
    target.innerHTML = '<div class="empty-hint">暂无待确认的缺失记录。</div>';
    return;
  }
  target.innerHTML = missing.slice(0, 3).map((item) => {
    const no = item["验收序号"] || "-";
    const start = item["起始"] || "-";
    const end = item["终止"] || "-";
    const wire = item["线号"] || "";
    return `<article>
      <span>#${escapeHtml(no)} 缺失记录</span>
      <strong>${escapeHtml(start)} → ${escapeHtml(end)}</strong>
      <em>${escapeHtml(wire ? `线号 ${wire}` : "人工验收表有，图纸侧未表达")}</em>
    </article>`;
  }).join("");
}

function renderDrawingRisks(issues) {
  const target = $("#groundRiskList");
  if (!target) return;
  if (!issues.length) {
    target.innerHTML = '<div class="empty-hint">暂无图纸侧待确认项。</div>';
    return;
  }
  target.innerHTML = issues.slice(0, 3).map((item) => `<article>
    <span>${escapeHtml(item["类别"] || "待确认项")}</span>
    <strong>${escapeHtml(item["线号"] || "图纸证据")}</strong>
    <em>${escapeHtml(item["说明"] || item["来源"] || "建议人工复核")}</em>
  </article>`).join("");
}
