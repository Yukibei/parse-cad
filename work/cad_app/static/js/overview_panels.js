import { state, displayedJob } from "./state.js?v=13";
import { $, aiReviewLabel, escapeHtml, text } from "./utils.js?v=13";
import { currentMode, hasAcceptanceReconcile } from "./mode.js?v=13";
import { publicLogText } from "./launchpad.js?v=13";

export function renderSideEvidence() {
  const target = $("#sideEvidenceList");
  if (!target) return;
  const summary = state.summary || {};
  if (!summary.wiring_count && !state.wiring.length) {
    target.innerHTML = '<div class="side-evidence-empty">等待图纸解析</div>';
    return;
  }
  const rc = state.reconcile?.summary || {};
  const mode = currentMode();
  const acceptanceReady = hasAcceptanceReconcile();
  const items = [
    ["图纸", `${summary.source_file_count ?? "-"} 张 / ${summary.title_field_count ?? "-"} 字段`],
    ["配线", `${summary.wiring_count ?? state.wiring.length} 条记录`],
    [
      mode.id === "acceptance" ? "对账" : "模式",
      mode.id === "acceptance" && rc["参考记录数"] != null
        ? `${rc["匹配数"] ?? "-"} / ${rc["参考记录数"]} 命中`
        : acceptanceReady ? "图纸解析 / 可切换对账" : "图纸解析",
    ],
    ["AI", aiReviewLabel(state.aiReview, state.issues)],
  ];
  target.innerHTML = items
    .map(([label, value]) => `<div><span>${escapeHtml(label)}</span><strong>${escapeHtml(value)}</strong></div>`)
    .join("");
}

export function renderOverviewLog() {
  const log = $("#overviewLog");
  if (!log) return;
  const job = displayedJob();
  const content = publicLogText(job.log_tail || "暂无运行日志。");
  if (log.textContent !== content) {
    log.textContent = content;
    log.scrollTop = log.scrollHeight;
  }
  text("#overviewLogStatus", logStatus(job.status));
}

export function issueRowsWithAi() {
  const buckets = new Map();
  (state.aiReview?.suggestions || []).forEach((item) => {
    const key = `${item["线号"] || ""}|${item["类别"] || ""}`;
    if (!buckets.has(key)) buckets.set(key, []);
    buckets.get(key).push(item["建议"] || "");
  });
  return (state.issues || []).map((issue) => {
    if (issue["AI诊断"]) return issue;
    const key = `${issue["线号"] || ""}|${issue["类别"] || ""}`;
    const bucket = buckets.get(key) || [];
    return { ...issue, "AI诊断": bucket.shift() || "" };
  });
}

function logStatus(status) {
  if (status === "running") return "实时滚动";
  if (status === "done") return "解析完成";
  if (status === "failed") return "解析失败";
  return "待运行";
}
