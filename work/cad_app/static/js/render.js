import { state, displayedJob } from "./state.js?v=13";
import { $, escapeHtml, formatDuration, formatSize, parseTimestamp, text } from "./utils.js?v=13";
import { renderPipelineSteps, setStat } from "./ui.js?v=13";
import { renderDiagnosis } from "./diagnosis.js?v=13";
import { renderDelivery } from "./delivery.js?v=13";
import { publicLogText, publicStageName, renderJobHistory, renderResultProvenance } from "./launchpad.js?v=13";
import { issueCategory, renderComponents, renderReconcile, renderSimpleTable, renderWiring } from "./render_tables.js?v=16";
import { currentMode, overviewLabels } from "./mode.js?v=13";
import { issueRowsWithAi, renderOverviewLog, renderSideEvidence } from "./overview_panels.js?v=13";

export function render() {
  renderMode();
  renderStatus();
  renderPipeline();
  renderJobHistory();
  renderResultProvenance();
  renderOverview();
  renderInputFiles();
  renderComponents();
  renderWiring();
  renderReconcile();
  renderDiagnosis();
  renderDelivery();
}

const STATUS_MAP = { idle: "等待任务", running: "正在解析", done: "解析完成", failed: "解析失败" };
const PROGRESS_COLUMNS = 64, PROGRESS_ROWS = 3;
const PROGRESS_PIXEL_COUNT = PROGRESS_COLUMNS * PROGRESS_ROWS;

function renderMode() {
  const mode = currentMode();
  document.body.dataset.workMode = mode.id;
  const tab = $(".tab.active")?.textContent;
  text("#workModeTitle", state.activeTab === "overview" ? mode.title : tab);
  $("#workModeTitle").title = mode.hint;
  $("#openDrawing").disabled = !state.resultJobId || state.resultJob?.status !== "done";
  document.querySelectorAll("[data-mode-option]").forEach((button) => {
    const active = button.dataset.modeOption === (mode.id === "acceptance" ? "acceptance" : "drawing");
    button.classList.toggle("active", active);
    button.setAttribute("aria-pressed", active ? "true" : "false");
  });
}

function renderStatus() {
  const job = displayedJob();
  const statusNode = $("#jobStatus");
  if (statusNode) statusNode.dataset.status = job.status || "idle";
  text("#jobStatusText", STATUS_MAP[job.status] || "未知");
  const messageNode = $("#jobMessage");
  if (messageNode) {
    messageNode.hidden = job.status === "done";
    messageNode.textContent = job.status === "done" ? "" : (job.status === "idle" ? "" : job.message || "");
  }

  const progress = $("#jobProgressBar");
  if (progress) {
    const total = Number(job.stage_total) || 0;
    const index = Number(job.stage_index) || 0;
    const percent = job.status === "done" ? 100 : total ? Math.round((Math.max(index - 0.4, 0) / total) * 100) : 0;
    const progressBox = progress.parentElement;
    progress.style.width = `${percent}%`;
    if (progressBox) {
      progressBox.dataset.status = job.status || "idle";
      progressBox.setAttribute("aria-valuenow", String(percent));
      progressBox.setAttribute("aria-label", job.status === "done" ? "解析进度 100%，解析完成" : `解析进度 ${percent}%`);
    }
  }

  const running = job.status === "running";
  const selectedCount = $("#fileInput")?.files?.length || 0;

  const importLabel = selectedCount ? `导入并解析 ${selectedCount} 个文件` : "导入并解析";
  for (const selector of ["#importBtn", "#importBtnMain"]) {
    const btn = $(selector);
    if (!btn) continue;
    btn.disabled = running || selectedCount === 0;
    btn.textContent = running ? "解析中…" : importLabel;
  }

  const dropzone = $("#dropzone");
  if (dropzone) dropzone.classList.toggle("busy", running);

  const staged = $("#stagedRow");
  if (staged) staged.hidden = running || selectedCount === 0;

  for (const selector of ["#downloadLink", "#deliveryDownload"]) {
    const link = $(selector);
    if (!link) continue;
    link.href = state.workbookUrl || "#";
    link.setAttribute("aria-disabled", state.workbookUrl ? "false" : "true");
  }
}

function renderPipeline() {
  const board = $("#pipelineBoard");
  if (!board) return;
  const job = state.job || {};
  const active = job.status === "running" || (!state.viewJobId && (job.status === "failed" || (job.status === "done" && state.sawRunning)));
  board.hidden = !active;
  if (!active) return;
  board.dataset.status = job.status;
  renderPipelineSteps(Number(job.stage_index) || 0, job.status);

  const titles = {
    running: job.stage ? `正在${publicStageName(job.stage)}…` : "正在解析…",
    done: "解析完成，结果已刷新",
    failed: `解析失败：${job.message || "请查看日志"}`,
  };
  text("#pipelineTitle", titles[job.status] || "解析流水线");
  const total = Number(job.stage_total) || 0;
  const index = Number(job.stage_index) || 0;
  const percent = job.status === "done" ? 100 : total ? Math.round((Math.max(index - 0.4, 0) / total) * 100) : 0;
  text("#pipelineStageText", total ? `阶段 ${Math.max(index, 1)}/${total}` : "-");
  text("#pipelineProgressText", job.status === "done" ? "解析完成" : `${percent}%`);
  const progress = $("#pipelineProgress");
  const progressGrid = $("#pipelineProgressGrid");
  if (progress) {
    progress.dataset.status = job.status || "idle";
    progress.setAttribute("aria-valuenow", String(percent));
    progress.setAttribute("aria-label", job.status === "done" ? "解析进度 100%，解析完成" : `解析进度 ${percent}%`);
  }
  updateProgressPixels(progressGrid, percent, job.status || "idle");
  updateClocks();

  const log = $("#pipelineLog");
  if (log) {
    const content = publicLogText(job.log_tail || "等待日志输出…");
    if (log.textContent !== content) {
      log.textContent = content;
      log.scrollTop = log.scrollHeight;
    }
  }
}

function updateProgressPixels(grid, percent, status) {
  if (!grid) return;
  if (grid.children.length !== PROGRESS_PIXEL_COUNT) {
    grid.innerHTML = Array.from({ length: PROGRESS_PIXEL_COUNT }, (_, index) => {
      const rank = pixelRank(index);
      return `<span class="pixel" data-rank="${rank}" style="--delay:${rank * 30}ms;--finish-delay:${rank * 4}ms"></span>`;
    }).join("");
  }
  const activeCount = status === "running" || status === "done"
    ? PROGRESS_PIXEL_COUNT
    : Math.max(0, Math.min(PROGRESS_PIXEL_COUNT, Math.round((percent / 100) * PROGRESS_PIXEL_COUNT)));
  Array.from(grid.children).forEach((pixel) => {
    const rank = Number(pixel.dataset.rank || 0);
    const on = rank < activeCount;
    pixel.classList.toggle("is-on", on);
    pixel.classList.toggle("is-current", status !== "running" && on && rank === activeCount - 1 && activeCount < PROGRESS_PIXEL_COUNT);
  });
}

function pixelRank(index) {
  const column = index % PROGRESS_COLUMNS;
  const row = Math.floor(index / PROGRESS_COLUMNS);
  return column % 2 === 0
    ? column * PROGRESS_ROWS + row
    : column * PROGRESS_ROWS + (PROGRESS_ROWS - 1 - row);
}

export function updateClocks() {
  const job = state.job || {};
  const started = parseTimestamp(job.started_at);
  if (!started) return;
  const ended = parseTimestamp(job.ended_at) || new Date();
  const seconds = (ended.getTime() - started.getTime()) / 1000;
  text("#pipelineElapsed", formatDuration(seconds));
}

function renderOverview() {
  const summary = state.summary || {};
  const rc = state.reconcile?.summary || {};
  const available = Boolean(state.reconcile?.available);
  const wiringCount = summary.wiring_count ?? state.wiring.length;
  const mode = currentMode();

  const title = $("#verdictTitle");
  const sub = $("#verdictSub");
  if (title && sub) {
    if (mode.id === "acceptance" && available) {
      const extra = rc["多余数"] ?? 0;
      const missing = rc["缺失数"] ?? 0;
      const diffs = state.reconcile?.fieldDiffs?.length ?? 0;
      title.textContent = `${rc["精确匹配数"] ?? "-"} / ${rc["参考记录数"]} 条精确匹配`;
      sub.textContent = `验收对账有 ${missing} 条缺失、${diffs} 条字段差异、${extra} 条多余。含图内冲突共 ${state.issues.length} 条待确认。`;
    } else if (mode.id === "acceptance" && wiringCount) {
      title.textContent = "验收对账待接入：图纸解析结果已准备好。";
      sub.textContent = "当前已有图纸侧结构化结果；补充 XLSX 验收表后即可生成匹配率、缺失和字段差异。";
    } else if (wiringCount) {
      title.textContent = `图纸解析完成：${wiringCount} 条配线记录已结构化。`;
      sub.textContent = "当前为图纸解析模式，结果以 DWG/DXF 证据链、融合状态和待确认项为主；验收表可作为后续对账增强。";
    } else {
      title.textContent = "等待图纸解析任务。";
      sub.textContent = "上传图纸并完成解析后，这里会先展示图纸侧结构化结果。";
    }
  }

  setStat("#sourceCount", summary.source_file_count ?? "-");
  setStat("#wiringCount", wiringCount || "-");
  applyOverviewLabels(overviewLabels(mode.id));
  if (mode.id === "acceptance") {
    if (available) {
      setStat("#heroMatchRate", Number(rc["匹配率"]) * 100, { decimals: 2, suffix: "%" });
      setStat("#exactRate", Number(rc["精确匹配率"]) * 100, { decimals: 2, suffix: "%" });
      setStat("#exactMatchCount", rc["精确匹配数"] ?? "-");
      setStat("#overviewDiffCount", state.reconcile?.fieldDiffs?.length ?? "-");
    } else {
      setStat("#heroMatchRate", "待接入");
      setStat("#exactRate", "-");
      setStat("#exactMatchCount", "-");
      setStat("#overviewDiffCount", "-");
    }
  } else {
    setStat("#heroMatchRate", wiringCount || "-");
    setStat("#exactMatchCount", summary.verified_count ?? "-");
    setStat("#exactRate", (summary.component_count ?? state.components.length) || "-");
    setStat("#overviewDiffCount", summary.title_field_count ?? "-");
  }
  setStat("#issueCount", state.resultJob ? state.issues.length : "-");

  const aiCount = (state.aiReview?.suggestions || []).length;
  text("#issuePanelCount", state.issues.length ? `${state.issues.length} 条 / AI ${aiCount} 条` : "-");
  renderSideEvidence();
  renderOverviewLog();
  renderSimpleTable(
    "#issueTable",
    [
      { label: "类别", keys: ["类别", "category", "type"], render: issueCategory },
      { label: "线号", keys: ["线号", "wire_no", "wireNo"] },
      { label: "说明", keys: ["说明", "message", "description"] },
      { label: "来源", keys: ["来源", "source"] },
      { label: "AI诊断", keys: ["AI诊断", "ai_diagnosis", "aiDiagnosis"] },
    ],
    issueRowsWithAi(),
  );
}

function applyOverviewLabels(labels) {
  Object.entries(labels).forEach(([selector, value]) => text(selector, value));
}

function renderInputFiles() {
  const selected = Array.from($("#fileInput")?.files || []).map((file) => ({ name: file.name, size: file.size }));
  const sidebar = $("#inputFiles");
  if (sidebar) {
    const rows = selected.length ? selected : state.inputFiles;
    text("#inputSummary", (selected.length ? "待导入" : "任务文件") + " · " + (rows?.length || 0));
    if (!rows?.length) {
      sidebar.textContent = "未导入文件";
    } else {
      sidebar.innerHTML = rows
        .map((file) => `<span title="${escapeHtml(file.name)}">${escapeHtml(file.name)} · ${formatSize(file.size)}</span>`)
        .join("");
    }
  }
  const chips = $("#stagedChips");
  if (chips) {
    chips.innerHTML = selected
      .map(
        (file, index) => `<span class="chip" title="${escapeHtml(file.name)}">
          <i class="chip-ext">${escapeHtml(file.name.split(".").pop()?.toUpperCase() || "")}</i>
          <span class="chip-name">${escapeHtml(file.name)}</span>
          <em>${formatSize(file.size)}</em>
          <button class="chip-remove" type="button" data-index="${index}" aria-label="移除 ${escapeHtml(file.name)}">×</button>
        </span>`,
      )
      .join("");
  }
}
