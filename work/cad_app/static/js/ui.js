import { $, escapeHtml } from "./utils.js?v=13";

// ---------- toast ----------

export function toast(message, kind = "info", duration = 4200) {
  const host = $("#toasts");
  if (!host) return;
  const node = document.createElement("div");
  node.className = `toast ${kind}`;
  node.setAttribute("role", "status");
  node.innerHTML = `<span class="toast-dot" aria-hidden="true"></span><span>${escapeHtml(message)}</span>`;
  host.appendChild(node);
  requestAnimationFrame(() => node.classList.add("show"));
  window.setTimeout(() => {
    node.classList.remove("show");
    window.setTimeout(() => node.remove(), 320);
  }, duration);
}

// ---------- count-up numbers ----------

const lastValues = new Map();
const running = new Map();

function formatStat(value, decimals, suffix) {
  const factor = 10 ** decimals;
  const rounded = Math.round(value * factor) / factor;
  return `${rounded}${suffix}`;
}

export function setStat(selector, value, { decimals = 0, suffix = "" } = {}) {
  const node = $(selector);
  if (!node) return;
  const target = Number(value);
  if (value === "" || value == null || !Number.isFinite(target)) {
    node.textContent = value == null || value === "" ? "-" : String(value);
    lastValues.delete(selector);
    return;
  }
  const prev = lastValues.get(selector);
  lastValues.set(selector, target);
  if (prev == null || prev === target) {
    node.textContent = formatStat(target, decimals, suffix);
    return;
  }
  const startedAt = performance.now();
  const durationMs = 650;
  running.set(selector, startedAt);
  const step = (now) => {
    if (running.get(selector) !== startedAt) return;
    const progress = Math.min(1, (now - startedAt) / durationMs);
    const eased = 1 - (1 - progress) ** 3;
    node.textContent = formatStat(prev + (target - prev) * eased, decimals, suffix);
    if (progress < 1) requestAnimationFrame(step);
    else running.delete(selector);
  };
  requestAnimationFrame(step);
}

// ---------- lightbox ----------

export function bindLightbox() {
  const box = $("#lightbox");
  const img = $("#lightboxImg");
  const caption = $("#lightboxCaption");
  if (!box || !img) return;
  document.addEventListener("click", (event) => {
    const source = event.target.closest?.(".style-img");
    if (source) {
      img.src = source.src;
      img.alt = source.alt || "";
      if (caption) caption.textContent = source.dataset.caption || source.alt || "";
      box.hidden = false;
      document.body.classList.add("lightbox-open");
      return;
    }
    if (!box.hidden) {
      closeLightbox();
    }
  });
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && !box.hidden) closeLightbox();
  });
}

function closeLightbox() {
  const box = $("#lightbox");
  if (!box) return;
  box.hidden = true;
  document.body.classList.remove("lightbox-open");
}

// ---------- drag & drop ----------

const ACCEPTED = new Set([".dwg", ".dxf", ".xlsx"]);

export function bindDragDrop(onFiles) {
  const overlay = $("#dropOverlay");
  if (!overlay) return;
  let depth = 0;
  const show = () => {
    overlay.hidden = false;
    requestAnimationFrame(() => overlay.classList.add("show"));
  };
  const hide = () => {
    depth = 0;
    overlay.classList.remove("show");
    window.setTimeout(() => {
      if (!overlay.classList.contains("show")) overlay.hidden = true;
    }, 180);
  };
  window.addEventListener("dragenter", (event) => {
    if (!event.dataTransfer?.types?.includes("Files")) return;
    event.preventDefault();
    depth += 1;
    show();
  });
  window.addEventListener("dragover", (event) => {
    if (!event.dataTransfer?.types?.includes("Files")) return;
    event.preventDefault();
  });
  window.addEventListener("dragleave", (event) => {
    if (!event.dataTransfer?.types?.includes("Files")) return;
    depth = Math.max(0, depth - 1);
    if (depth === 0) hide();
  });
  window.addEventListener("drop", (event) => {
    if (!event.dataTransfer?.types?.includes("Files")) return;
    event.preventDefault();
    hide();
    const files = Array.from(event.dataTransfer.files || []);
    const accepted = files.filter((file) => ACCEPTED.has(`.${file.name.split(".").pop()?.toLowerCase()}`));
    const rejected = files.length - accepted.length;
    onFiles(accepted, rejected);
  });
}

// ---------- pipeline board ----------

export const PIPELINE_STAGES = [
  "整理图纸资料",
  "读取图纸内容",
  "整理端子与插针",
  "核验连接关系",
  "归集器件信息",
  "验收对账与复核",
  "生成 Excel 交付",
];

export function renderPipelineSteps(stageIndex, status) {
  const host = $("#pipelineSteps");
  if (!host) return;
  host.innerHTML = PIPELINE_STAGES.map((name, i) => {
    const order = i + 1;
    let cls = "pending";
    if (status === "done") cls = "done";
    else if (order < stageIndex) cls = "done";
    else if (order === stageIndex) cls = status === "failed" ? "failed" : "active";
    return `<li class="${cls}">
      <span class="step-marker" aria-hidden="true">${cls === "done" ? "✓" : order}</span>
      <span class="step-name">${escapeHtml(name)}</span>
    </li>`;
  }).join("");
}
