import { state } from "./state.js?v=13";
import { $, escapeHtml, formatSize, rate, text } from "./utils.js?v=13";
import { currentMode, hasAcceptanceReconcile } from "./mode.js?v=13";

const SHEET_HINTS = {
  "摘要": ["总览", "源图纸、配线记录、匹配率和最终问题数量。"],
  "配线表(验收格式)": ["主表", "按验收口径输出的配线交付表。"],
  "问题清单": ["复核", "集中展示差异、缺失和 AI 诊断建议。"],
  "对账-匹配": ["命中", "已命中人工验收表的记录。"],
  "对账-缺失": ["缺失", "人工有、图纸核验结果未覆盖的记录。"],
  "对账-多余": ["多余", "图纸核验结果多出的记录。"],
  "对账-字段差异": ["差异", "字段值不一致的重点复核项。"],
  "器件候选表": ["器件", "器件型号、样式图和复核线索。"],
  "连接器物料": ["物料", "连接器相关物料信息。"],
  "标题栏字段": ["标题", "图纸编号、版本等基础信息。"],
};

export function renderDelivery() {
  const workbook = state.workbook || {};
  const mode = currentMode();
  const rc = state.reconcile?.summary || {};
  const missing = state.reconcile?.missing || [];
  const extra = state.reconcile?.extra || [];
  const diffs = state.reconcile?.fieldDiffs || [];
  const issueCount = state.issues?.length || 0;
  text("#deliveryPanelKicker", mode.id === "acceptance" ? "验收对账交付包" : "图纸解析交付包");
  text("#deliveryPanelTitle", mode.id === "acceptance" ? "可翻验、可留档" : "图纸结果可复核");
  text("#deliveryFileName", workbook.exists ? workbook.filename : "-");
  text("#deliveryFileSize", workbook.exists ? formatSize(workbook.bytes) : "-");
  text("#deliveryUpdatedAt", workbook.modifiedAt ? formatDate(workbook.modifiedAt) : "-");
  text("#deliverySheetCount", workbook.sheets?.length ? `${workbook.sheets.length} 个` : "-");
  text(
    "#deliveryFileMeta",
    workbook.exists
      ? `${mode.id === "acceptance" ? "对账交付" : "图纸解析"}文件已生成，包含 ${workbook.sheets?.length || 0} 个 sheet，可直接用于复核留档。`
      : "完成图纸解析后会生成 Excel 交付文件。",
  );
  renderDeliverySummary(rc, missing, extra, diffs, issueCount);
  const packageLink = $("#deliveryPackageDownload");
  if (packageLink) {
    const jobId = state.resultJobId;
    const ready = Boolean(workbook.exists && jobId);
    packageLink.href = ready ? `/api/jobs/${encodeURIComponent(jobId)}/download/delivery-package` : "#";
    packageLink.setAttribute("aria-disabled", ready ? "false" : "true");
  }
  renderSheetList(workbook.sheets || []);
}

function renderDeliverySummary(rc, missing, extra, diffs, issueCount) {
  const total = Number(rc["参考记录数"] || 0);
  const matched = Number(rc["匹配数"] || 0);
  const exact = Number(rc["精确匹配数"] || 0);
  const wiring = Number(state.summary?.wiring_count || state.wiring?.length || 0);
  const verified = Number(state.summary?.verified_count || 0);
  const components = Number(state.summary?.component_count || state.components?.length || 0);
  const comparison = state.acceptanceComparison || {};
  const acceptanceReady = hasAcceptanceReconcile();
  const riskText = `${missing.length} 缺失 / ${diffs.length} 字段差异 / ${extra.length} 多余`;
  const mode = currentMode();
  if (mode.id === "acceptance" && mode.dataReady) {
    text("#deliveryPrimaryLabel", "对账命中");
    text("#deliveryIssueLabel", "问题闭环");
    text("#deliveryCommandLabel", "复核指挥台");
    text("#deliveryFocusLabel1", "匹配率");
    text("#deliveryFocusLabel2", "精确率");
    text("#deliveryFocusLabel3", "逐行对比");
    text("#deliveryFocusLabel4", "问题清单");
    text("#deliveryMatchedSummary", `${matched}/${total} 命中，匹配率 ${rate(rc["匹配率"], 2)}`);
    text("#deliveryIssueSummary", issueCount ? `${issueCount} 条问题已写入清单，${riskText}` : "暂无问题清单");
    text("#deliveryPriority", deliveryPriority(missing, diffs));
    text("#deliveryNextAction", missing.length || diffs.length ? "先翻验问题清单，再核对逐行对比表。" : "可直接下载 Excel 与交付包留档。");
    text("#deliveryReadyLabel", `${workbookReadyLabel()} · ${total} 条验收记录`);
    text("#deliveryMatchRate", rate(rc["匹配率"], 2));
    text("#deliveryExactRate", `${exact}/${matched || "-"} · ${rate(rc["精确匹配率"], 2)}`);
    text("#deliveryMatchNote", `${wiring} 条识别配线进入对账。`);
    text("#deliveryExactNote", "用于判断字段值是否一致。");
    text("#deliveryComparisonState", comparison.exists ? `${formatSize(comparison.bytes)} · ${total || "-"} 行` : "未生成");
    text("#deliveryComparisonNote", comparison.exists ? "用于逐行检查验收表覆盖情况。" : "完成对账后生成。");
    text("#deliveryRiskState", issueCount ? `${issueCount} 条` : "0 条");
    text("#deliveryRiskNote", missing.length || diffs.length ? "优先处理缺失和字段差异。" : "当前没有高优先级复核项。");
    return;
  }
  if (mode.id === "acceptance") {
    text("#deliveryPrimaryLabel", "对账状态");
    text("#deliveryIssueLabel", "图纸结果");
    text("#deliveryCommandLabel", "对账待接入");
    text("#deliveryFocusLabel1", "匹配率");
    text("#deliveryFocusLabel2", "精确率");
    text("#deliveryFocusLabel3", "验收对账");
    text("#deliveryFocusLabel4", "待确认项");
    text("#deliveryMatchedSummary", "未接入验收表");
    text("#deliveryIssueSummary", wiring ? `${wiring} 条图纸配线已准备` : "等待图纸解析");
    text("#deliveryReadyLabel", workbookReadyLabel());
    text("#deliveryMatchRate", "-");
    text("#deliveryExactRate", "-");
    text("#deliveryMatchNote", "补充 XLSX 后显示命中情况。");
    text("#deliveryExactNote", "补充 XLSX 后判断字段一致性。");
    text("#deliveryComparisonState", "待接入");
    text("#deliveryComparisonNote", "接入 XLSX 后生成逐行对比。");
    text("#deliveryRiskState", issueCount ? `${issueCount} 条` : "0 条");
    text("#deliveryRiskNote", issueCount ? "可先处理图纸侧待确认项。" : "当前没有高优先级复核项。");
    return;
  }
  text("#deliveryPrimaryLabel", "图纸解析");
  text("#deliveryIssueLabel", "待确认项");
  text("#deliveryCommandLabel", "解析指挥台");
  text("#deliveryFocusLabel1", "配线记录");
  text("#deliveryFocusLabel2", "两侧互证");
  text("#deliveryFocusLabel3", "验收对账");
  text("#deliveryFocusLabel4", "待确认项");
  text("#deliveryMatchedSummary", wiring ? `${wiring} 条配线 / ${components} 个器件` : "等待图纸解析");
  text("#deliveryIssueSummary", issueCount ? `${issueCount} 条待确认项已写入清单` : "暂无待确认项");
  text("#deliveryPriority", issueCount ? "先翻验问题清单和来源局部图。" : "按图纸解析结果归档即可");
  text("#deliveryNextAction", "如需人工基准准确率，补充 XLSX 验收表后重新解析。");
  text("#deliveryReadyLabel", workbookReadyLabel());
  text("#deliveryMatchRate", wiring ? `${wiring} 条` : "-");
  text("#deliveryExactRate", verified ? `${verified} 条` : "-");
  text("#deliveryMatchNote", "由图纸表格、拓扑和跨图融合生成。");
  text("#deliveryExactNote", "图纸内部双向证据一致的连接。");
  text("#deliveryComparisonState", acceptanceReady ? "可切换查看" : "未接入验收表");
  text("#deliveryComparisonNote", acceptanceReady ? "切换至验收对账模式查看逐行对比。" : "接入 XLSX 后生成逐行对比。");
  text("#deliveryRiskState", issueCount ? `${issueCount} 条` : "0 条");
  text("#deliveryRiskNote", issueCount ? "优先处理图纸侧证据不足项。" : "当前没有高优先级复核项。");
}

function workbookReadyLabel() {
  return state.workbook?.exists ? "已生成" : "等待生成";
}

function deliveryPriority(missing, diffs) {
  if (diffs.length) {
    const first = diffs[0];
    return `先看 #${first["验收序号"] || "-"} ${first["线号"] || ""} 字段差异`;
  }
  if (missing.length) {
    const first = missing[0];
    return `先看 #${first["验收序号"] || "-"} ${first["线号"] || ""} 缺失项`;
  }
  return "无高风险差异，按摘要页归档即可";
}

function renderSheetList(sheets) {
  const target = $("#deliverySheetList");
  if (!target) return;
  if (!sheets.length) {
    target.innerHTML = '<div class="empty-hint">完成解析后，这里会列出工作簿中的各个 sheet。</div>';
    return;
  }
  target.innerHTML = sheets
    .map((name, index) => {
      const [kind, hint] = SHEET_HINTS[name] || ["交付", "工作簿交付内容，可用于复核。"];
      return `<div class="sheet-row" data-kind="${escapeHtml(kind)}">
      <span>${String(index + 1).padStart(2, "0")}</span>
      <strong><i>${escapeHtml(kind)}</i>${escapeHtml(name)}</strong>
      <em>${escapeHtml(sheetMetric(name))}</em>
      <p>${escapeHtml(hint)}</p>
    </div>`;
    })
    .join("");
}

function sheetMetric(name) {
  const rc = state.reconcile?.summary || {};
  const summary = state.summary || {};
  if (currentMode().id !== "acceptance" && name.startsWith("对账-")) return hasAcceptanceReconcile() ? "可切换" : "待接入";
  const metrics = {
    "摘要": `${summary.source_file_count ?? "-"} 图纸`,
    "配线表(验收格式)": `${summary.wiring_count ?? state.wiring.length} 条`,
    "问题清单": `${state.issues.length} 条`,
    "对账-匹配": `${rc["匹配数"] ?? "-"} 条`,
    "对账-缺失": `${rc["缺失数"] ?? state.reconcile?.missing?.length ?? "-"} 条`,
    "对账-多余": `${rc["多余数"] ?? state.reconcile?.extra?.length ?? "-"} 条`,
    "对账-字段差异": `${state.reconcile?.fieldDiffs?.length ?? "-"} 条`,
    "器件候选表": `${state.components.length} 个`,
    "连接器物料": `${state.materials.length} 条`,
    "标题栏字段": `${summary.title_field_count ?? "-"} 项`,
  };
  return metrics[name] || "可复核";
}

function formatDate(value) {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleString("zh-CN", { hour12: false });
}
