export const $ = (selector) => document.querySelector(selector);

export function text(selector, value) {
  const node = $(selector);
  if (node) node.textContent = value;
}

export function escapeHtml(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#039;");
}

export function rate(value, decimals = 1) {
  const numeric = Number(value || 0);
  return `${(numeric * 100).toFixed(decimals)}%`;
}

export function qualityTag(value) {
  return Number(value || 0) >= 0.98 ? "good" : "warn";
}

export function formatSize(value) {
  const size = Number(value || 0);
  if (size > 1024 * 1024) return `${(size / 1024 / 1024).toFixed(1)} MB`;
  if (size > 1024) return `${Math.round(size / 1024)} KB`;
  return `${size} B`;
}

export function parseTimestamp(value) {
  if (!value) return null;
  const date = new Date(String(value).replace(" ", "T"));
  return Number.isNaN(date.getTime()) ? null : date;
}

export function formatDuration(totalSeconds) {
  const seconds = Math.max(0, Math.floor(Number(totalSeconds) || 0));
  const mm = String(Math.floor(seconds / 60)).padStart(2, "0");
  const ss = String(seconds % 60).padStart(2, "0");
  return `${mm}:${ss}`;
}

export function aiReviewLabel(aiReview, issues = []) {
  if ((aiReview?.suggestions || []).length || issues.some((item) => item["AI诊断"])) {
    return "AI 审查已融入问题清单";
  }
  if (aiReview?.enabled === false) return "AI 审查未配置，显示确定性结果";
  if (aiReview?.message && !String(aiReview.message).includes("失败")) return aiReview.message;
  return "AI 复核待运行";
}
