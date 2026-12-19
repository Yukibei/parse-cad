import { state } from "./state.js?v=13";
import { $, escapeHtml, text } from "./utils.js?v=13";
import { currentMode, hasAcceptanceReconcile } from "./mode.js?v=13";

// 历史任务面板 + 结果来源标注（原工程启动台已并入上传区）

export function renderJobHistory() {
  const host = $("#jobHistory");
  if (!host) return;
  const jobs = state.jobs || [];
  if (!jobs.length) {
    host.textContent = "暂无历史任务";
    return;
  }
  host.innerHTML = jobs
    .map((job) => {
      const active = job.id === state.resultJobId;
      const rate = job.summary?.matchRate != null ? `${(Number(job.summary.matchRate) * 100).toFixed(1)}%` : "";
      const meta = [
        `${(job.files || []).length} 个文件`,
        rate ? `匹配 ${rate}` : "",
        job.status === "failed" ? "失败" : "",
      ].filter(Boolean).join(" · ");
      return `<button class="job-history-item${active ? " active" : ""}" type="button" ${state.job?.status === "running" ? "disabled" : ""} data-job-id="${escapeHtml(job.id)}">
        <strong>${escapeHtml(job.label || "未命名任务")}</strong>
        <span>${escapeHtml(job.createdAt || "")} · #${escapeHtml(job.id.slice(-4))}</span>
        <em>${escapeHtml(meta)}</em>
      </button>`;
    })
    .join("");
}

export function renderResultProvenance() {
  const target = $("#resultProvenance");
  if (!target) return;
  const job = state.resultJob;
  const summary = state.summary || {};
  const rc = state.reconcile?.summary || {};
  if (!job || !summary.source_file_count) {
    target.dataset.state = "idle";
    target.textContent = "尚未解析任务，上传图纸开始。";
    return;
  }
  const isCurrent = state.job?.job_id === job.id && state.job?.status === "done";
  target.dataset.state = "ready";
  const base = `${isCurrent ? "本次解析结果" : `历史任务 · 解析于 ${job.createdAt}`}：${summary.source_file_count ?? "-"} 张图纸，${summary.wiring_count} 条配线记录`;
  const ref = currentMode().id === "acceptance" && hasAcceptanceReconcile()
    ? `，已与 ${rc["参考记录数"]} 条验收记录对账`
    : hasAcceptanceReconcile() ? "，图纸解析模式，可切换查看验收对账" : "，图纸解析模式，未接入验收表";
  target.textContent = `${base}${ref}。`;
}

export function publicStageName(value) {
  const raw = String(value || "");
  if (!raw) return "";
  if (raw.includes("转换")) return "整理图纸资料";
  if (raw.includes("读取")) return "读取图纸内容";
  if (raw.includes("端子") || raw.includes("插针")) return "整理端子与插针";
  if (raw.includes("拓扑") || raw.includes("融合")) return "核验连接关系";
  if (raw.includes("器件")) return "归集器件信息";
  if (raw.includes("对账") || raw.includes("AI")) return "验收对账与复核";
  if (raw.includes("Excel")) return "生成 Excel 交付";
  return raw.replace(/拓扑/g, "连接关系").replace(/融合/g, "核验");
}

export function publicLogText(value) {
  return String(value || "")
    .replace(/\[stage\]\s*转换图纸格式/g, "[阶段] 整理图纸资料")
    .replace(/\[stage\]\s*读取图纸实体/g, "[阶段] 读取图纸内容")
    .replace(/\[stage\]\s*解析端子与插针表/g, "[阶段] 整理端子与插针")
    .replace(/\[stage\]\s*拓扑吸附与融合/g, "[阶段] 核验连接关系")
    .replace(/\[stage\]\s*器件聚合与样式取样/g, "[阶段] 归集器件信息")
    .replace(/\[stage\]\s*对账与 AI 审查/g, "[阶段] 验收对账与复核")
    .replace(/\[stage\]\s*生成 Excel 交付/g, "[阶段] 生成 Excel 交付")
    .replace(/DXF/g, "图纸")
    .replace(/DWG/g, "图纸")
    .replace(/实体/g, "内容")
    .replace(/按坐标聚合/g, "整理")
    .replace(/连通分量/g, "连接关系")
    .replace(/拓扑吸附/g, "连接关系核验")
    .replace(/拓扑/g, "连接关系")
    .replace(/融合/g, "核验")
    .replace(/parser/gi, "解析")
    .replace(/join/gi, "合并");
}
