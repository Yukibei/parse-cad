import { state } from "./state.js?v=13";
import { $, formatDuration, parseTimestamp, text } from "./utils.js?v=13";
import { render, updateClocks } from "./render.js?v=16";
import { bindDragDrop, bindLightbox, toast } from "./ui.js?v=13";

let pollTimer = null;
let pendingRequest;

export async function fetchState() {
  pendingRequest?.abort();
  const request = new AbortController();
  pendingRequest = request;
  try {
    const query = state.viewJobId ? `?job=${encodeURIComponent(state.viewJobId)}` : "";
    const response = await fetch(`/api/state${query}`, { cache: "no-store", signal: request.signal });
    if (!response.ok) throw new Error(`状态接口异常：${response.status}`);
    const payload = await response.json();
    const previousStatus = state.job?.status || "";
    if (request.signal.aborted) return;
    if (previousStatus && previousStatus !== "running" && previousStatus === payload.job.status
        && state.job.job_id === payload.job.job_id && state.resultJobId === payload.resultJobId
        && state.resultJob?.status === payload.resultJob?.status
        && state.jobs.length === payload.jobs.length && state.jobs[0]?.id === payload.jobs[0]?.id) return;
    if (state.resultJobId !== payload.resultJobId) state.aiDiagnosis = null;
    Object.assign(state, payload);
    if (state.job?.status === "running") {
      state.sawRunning = true;
      state.viewJobId = ""; // 新任务运行时切回实时视图
    }
    if (previousStatus === "running" && state.job?.status !== "running") {
      onJobFinished(state.job);
    }
    render();
  } catch (error) {
    if (!request.signal.aborted) throw error;
  } finally {
    if (pendingRequest === request) {
      pendingRequest = null;
      schedulePoll();
    }
  }
}

function schedulePoll() {
  window.clearTimeout(pollTimer);
  const interval = state.job?.status === "running" ? 1000 : 6000;
  pollTimer = window.setTimeout(() => {
    fetchState().catch(() => schedulePoll());
  }, interval);
}

function onJobFinished(job) {
  if (!job) return;
  const started = parseTimestamp(job.started_at);
  const ended = parseTimestamp(job.ended_at);
  const took = started && ended ? formatDuration((ended.getTime() - started.getTime()) / 1000) : "";
  if (job.status === "done") {
    toast(took ? `解析完成，用时 ${took}，结果已刷新` : "解析完成，结果已刷新", "success", 6000);
  } else if (job.status === "failed") {
    toast(`解析失败：${job.message || "请查看运行日志"}`, "error", 8000);
  }
}

export function loadHistoryJob(jobId) {
  if (!jobId || state.job?.status === "running") return;
  state.viewJobId = jobId;
  state.sawRunning = false;
  toast("正在加载历史任务结果", "info");
  fetchState().catch((error) => toast(error.message, "error"));
}

async function importFiles() {
  const input = $("#fileInput");
  const files = Array.from(input?.files || []);
  if (!files.length) return;
  for (const selector of ["#importBtn", "#importBtnMain"]) {
    const btn = $(selector);
    if (btn) {
      btn.disabled = true;
      btn.textContent = "正在上传…";
    }
  }
  const form = new FormData();
  files.forEach((file) => form.append("files", file));
  try {
    const response = await fetch("/api/import", { method: "POST", body: form });
    if (!response.ok) {
      const error = await response.json().catch(() => ({}));
      throw new Error(error.detail || `导入失败：${response.status}`);
    }
    input.value = "";
    state.sawRunning = true;
    state.viewJobId = "";
    toast(`已上传 ${files.length} 个文件，开始解析`, "info");
    await fetchState();
  } catch (error) {
    toast(error.message, "error", 7000);
    await fetchState();
  }
}

async function runDiagnosis() {
  const buttons = document.querySelectorAll(".diagnose-trigger");
  buttons.forEach((button) => {
    button.disabled = true;
    button.textContent = "AI 诊断中…";
  });
  text("#diagnoseStatus", "正在生成诊断");
  try {
    const jobId = state.viewJobId || state.resultJobId || "";
    const query = jobId ? `?job=${encodeURIComponent(jobId)}` : "";
    const response = await fetch(`/api/ai-diagnose${query}`, { method: "POST" });
    if (!response.ok) {
      const error = await response.json().catch(() => ({}));
      throw new Error(error.detail || `AI 诊断失败：${response.status}`);
    }
    state.aiDiagnosis = await response.json();
    render();
    activateTab("diagnose");
    document.querySelector("#diagnose")?.scrollIntoView({ behavior: "smooth", block: "start" });
  } catch (error) {
    state.aiDiagnosis = { ok: false, error: "AI 诊断失败", diagnosis: error.message };
    render();
  } finally {
    buttons.forEach((button) => {
      button.disabled = false;
      button.textContent = "开始 AI 诊断";
    });
  }
}

function openWorkbench() {
  document.body.classList.add("show-workbench");
  window.history.replaceState(null, "", "#workbench");
  window.scrollTo({ top: 0, behavior: "smooth" });
}

function backLanding() {
  document.body.classList.remove("show-workbench");
  window.history.replaceState(null, "", "#intro");
  window.scrollTo({ top: 0, behavior: "smooth" });
}

function restoreViewFromHash() {
  const params = new URLSearchParams(window.location.search);
  const hash = window.location.hash.replace(/^#/, "");
  const tabFromRoute = params.get("tab") || (isKnownTab(hash) ? hash : "");
  const wantsWorkbench = hash === "workbench" || Boolean(tabFromRoute) || params.get("view") === "workbench";

  if (wantsWorkbench) {
    document.body.classList.add("show-workbench");
  }
  if (tabFromRoute) activateTab(tabFromRoute);
}

export function bindTabs() {
  document.body.dataset.activeTab = state.activeTab;
  document.querySelectorAll(".tab").forEach((tab) => {
    tab.addEventListener("click", () => activateTab(tab.dataset.tab));
  });
}

function activateTab(tabId) {
  if (!isKnownTab(tabId)) return;
  const changed = state.activeTab !== tabId;
  state.activeTab = tabId;
  document.body.dataset.activeTab = tabId;
  document.querySelectorAll(".tab").forEach((node) => node.classList.toggle("active", node.dataset.tab === tabId));
  document.querySelectorAll(".view").forEach((view) => view.classList.toggle("active", view.id === tabId));
  if (changed) render();
}

function isKnownTab(tabId) {
  return ["overview", "reconcile", "wiring", "components", "diagnose", "delivery"].includes(tabId);
}

function setInputFiles(files) {
  const input = $("#fileInput");
  if (!input) return;
  const transfer = new DataTransfer();
  files.forEach((file) => transfer.items.add(file));
  input.files = transfer.files;
}

function addFiles(newFiles, rejected = 0) {
  if (rejected > 0) toast(`已忽略 ${rejected} 个不支持的文件（仅支持 DWG/DXF/XLSX）`, "error");
  if (!newFiles.length) return;
  const input = $("#fileInput");
  const existing = Array.from(input?.files || []);
  const names = new Set(existing.map((file) => file.name.toLowerCase()));
  const merged = [...existing, ...newFiles.filter((file) => !names.has(file.name.toLowerCase()))];
  setInputFiles(merged);
  toast(`已选择 ${merged.length} 个文件，点击「导入并解析」开始`, "info");
  render();
  openWorkbench();
}

function removeStagedFile(index) {
  const input = $("#fileInput");
  const files = Array.from(input?.files || []);
  files.splice(index, 1);
  setInputFiles(files);
  render();
}

function bindSorting() {
  const handler = (event) => {
    const th = event.target.closest?.("th.sortable");
    if (!th) return;
    const table = th.closest("table");
    const group = table?.dataset.sort;
    if (!group || !state.sort[group]) return;
    const key = th.dataset.key;
    const current = state.sort[group];
    if (current.key === key) {
      current.dir = current.dir === 1 ? -1 : 1;
    } else {
      state.sort[group] = { key, dir: 1 };
    }
    render();
  };
  document.addEventListener("click", handler);
  document.addEventListener("keydown", (event) => {
    if (event.key === "Enter" || event.key === " ") {
      const th = event.target.closest?.("th.sortable");
      if (th) {
        event.preventDefault();
        handler(event);
      }
    }
  });
}

export function bindControls() {
  restoreViewFromHash();
  $("#jobHistory").addEventListener("click", event => {
    loadHistoryJob(event.target.closest("[data-job-id]")?.dataset.jobId);
  });
  $("#importBtn")?.addEventListener("click", importFiles);
  $("#importBtnMain")?.addEventListener("click", importFiles);
  document.querySelectorAll(".import-action").forEach((button) => button.addEventListener("click", importFiles));
  document.querySelectorAll(".choose-files").forEach((button) => button.addEventListener("click", () => $("#fileInput")?.click()));
  $("#fileInput")?.addEventListener("change", () => render());
  $("#componentSearch")?.addEventListener("input", render);
  $("#wiringSearch")?.addEventListener("input", render);
  document.querySelectorAll(".open-workbench").forEach((button) => button.addEventListener("click", openWorkbench));
  document.querySelectorAll(".back-landing").forEach((button) => button.addEventListener("click", backLanding));
  document.querySelectorAll(".diagnose-trigger").forEach((button) => button.addEventListener("click", runDiagnosis));
  document.querySelectorAll("[data-mode-option]").forEach((button) => button.addEventListener("click", () => selectMode(button.dataset.modeOption)));
  document.querySelectorAll("#downloadLink, #deliveryDownload").forEach((link) => {
    link.addEventListener("click", (event) => {
      if (!state.workbookUrl) event.preventDefault();
    });
  });

  const dropzone = $("#dropzone");
  if (dropzone) {
    dropzone.addEventListener("click", () => $("#fileInput")?.click());
    dropzone.addEventListener("keydown", (event) => {
      if (event.key === "Enter" || event.key === " ") {
        event.preventDefault();
        $("#fileInput")?.click();
      }
    });
  }
  $("#stagedChips")?.addEventListener("click", (event) => {
    const button = event.target.closest?.(".chip-remove");
    if (button) removeStagedFile(Number(button.dataset.index));
  });

  bindDragDrop(addFiles);
  bindLightbox();
  bindSorting();

  window.setInterval(() => {
    if (state.job?.status === "running") updateClocks();
  }, 500);
}

function selectMode(mode) {
  if (!["drawing", "acceptance"].includes(mode)) return;
  state.modePreference = mode;
  try {
    localStorage.setItem("cad-audit-mode", mode);
  } catch {
    // 本地存储不可用时，仅保留本次页面状态。
  }
  if (state.activeTab === "overview") render();
  else activateTab("overview");
}
