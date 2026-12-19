import { state } from "../js/state.js?v=13";
import { $, text, escapeHtml } from "../js/utils.js?v=13";
import { createViewport } from "./canvas.js?v=13";

/** @typedef {import("./canvas.js").Sheet} Sheet */
/** @typedef {{sheets:Sheet[], failed:string[]}} Preview */

export function drawingLink(value, evidence = "") {
  if (!value) return "—";
  return `<button type="button" class="cad-link" data-cad="${escapeHtml(value)}"
    data-evidence="${escapeHtml(evidence)}" title="在 CAD 图纸中查找" aria-haspopup="dialog">${escapeHtml(value)} ↗</button>`;
}

export function bindViewer() {
  const dialog = $("#cadViewer");
  const viewport = createViewport($("#cadCanvas"));
  const picker = $("#cadSheet");
  const query = $("#cadQuery");
  const controls = dialog.querySelectorAll("button:not(#cadClose),input,select");
  /** @type {Sheet[]} */
  let sheets = [];
  /** @type {{index:number,label:import("./canvas.js").Label}[]} */
  let hits = [];
  let current = -1;
  let cachedId = "";
  let warning = "";
  let controller;

  function show(index, label = null) {
    picker.selectedIndex = index;
    viewport.show(sheets[index], label);
    text("#cadDetail", label
      ? `${label.value} · ${label.layer} · X ${label.x.toFixed(2)}  Y ${label.y.toFixed(2)}`
      : `${index + 1} / ${sheets.length} 张图纸`);
    text("#cadCount", hits.length ? `${current + 1} / ${hits.length}` : "0 处");
    $("#cadPrev").disabled = $("#cadNext").disabled = hits.length < 2;
    text("#cadNotice", warning);
  }

  function jump(position) {
    if (!hits.length) return;
    current = (position + hits.length) % hits.length;
    const { index, label } = hits[current];
    show(index, label);
  }

  function search(strict = false) {
    const key = query.value.trim().toUpperCase();
    hits = [];
    current = -1;
    if (key) {
      const partial = [];
      sheets.forEach((sheet, index) => {
        for (const label of sheet.labels) {
          const value = label.value.toUpperCase();
          if (value === key) hits.push({ index, label });
          else if (!strict && value.includes(key)) partial.push({ index, label });
        }
      });
      hits.push(...partial);
    }
    if (hits.length) return jump(0);
    show(Math.max(0, picker.selectedIndex));
    if (key) text("#cadNotice", [strict ? "未找到完全一致的标注，可点查找进行包含搜索" : "所加载的图纸中未找到该文字", warning].filter(Boolean).join(" · "));
  }

  async function open(button) {
    const id = state.resultJobId;
    if (!id || dialog.open) return;
    query.value = button.dataset.cad;
    const evidence = $("#cadEvidence");
    evidence.textContent = button.dataset.evidence || "";
    evidence.hidden = !evidence.textContent;
    dialog.showModal();
    if (id !== cachedId) {
      controller = new AbortController();
      const { signal } = controller;
      cachedId = "";
      sheets = [];
      hits = [];
      viewport.clear();
      picker.replaceChildren();
      controls.forEach(control => { control.disabled = true; });
      text("#cadNotice", "正在读取图纸与文字标注…");
      text("#cadDetail", "");
      text("#cadCount", "");
      try {
        const response = await fetch(`/api/jobs/${encodeURIComponent(id)}/drawings`, { signal });
        if (!response.ok) throw new Error(response.status === 404
          ? "该任务没有可预览的 DXF 图纸" : "图纸读取失败，请关闭后重试");
        /** @type {Preview} */
        const preview = await response.json();
        if (signal.aborted) return;
        sheets = preview.sheets;
        warning = preview.failed.length ? "无法预览 " + preview.failed.join("、") : "";
        sheets.forEach((sheet, index) => picker.add(new Option(sheet.name, String(index))));
        cachedId = id;
        controls.forEach(control => { control.disabled = false; });
      } catch (error) {
        if (!signal.aborted) text("#cadNotice", error.message);
        return;
      }
    }
    search(true);
    query.focus();
    query.select();
  }

  $("#workbench").addEventListener("click", event => {
    const button = event.target.closest("[data-cad]");
    if (button) open(button);
  });
  $("#cadSearch").onsubmit = event => {
    event.preventDefault();
    search();
  };
  picker.onchange = () => {
    const i = hits.findIndex(hit => hit.index === picker.selectedIndex);
    if (i >= 0) return jump(i);
    current = -1;
    show(picker.selectedIndex);
    if (hits.length) text("#cadNotice", "本图无匹配，使用上下箭头跨图定位");
  };
  query.oninput = () => {
    if (!query.value) search();
  };
  $("#cadClose").onclick = () => dialog.close();
  dialog.onclose = () => controller?.abort();
  $("#cadPrev").onclick = () => jump(current < 0 ? hits.length - 1 : current - 1);
  $("#cadNext").onclick = () => jump(current + 1);
  $("#cadPlus").onclick = () => viewport.zoom(1.35);
  $("#cadMinus").onclick = () => viewport.zoom(1 / 1.35);
  $("#cadFit").onclick = viewport.fit;
}
