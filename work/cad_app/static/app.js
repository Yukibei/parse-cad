import { fetchState, bindControls, bindTabs } from "./js/actions.js?v=16";
import { text } from "./js/utils.js?v=13";

import { bindViewer } from "./viewer/viewer.js?v=16";

const fragments = [
  ["body", "/static/viewer/dialog.html?v=14", "append"],
  ["#landingMount", "/static/fragments/landing.html"],
  ["#workbench", "/static/fragments/workbench-side.html?v=18", "append"],
  ["#workbench", "/static/fragments/workbench-main-start.html?v=16", "append"],
  ["#mainContent", "/static/fragments/workbench-main-views.html?v=7", "append"],
  ["#overlayMount", "/static/fragments/overlays.html"],
];

async function loadFragment(selector, path, mode = "replace") {
  const target = document.querySelector(selector);
  if (!target) throw new Error(`页面挂载点不存在：${selector}`);
  const response = await fetch(path);
  if (!response.ok) throw new Error(`页面片段加载失败：${path}`);
  const html = await response.text();
  if (mode === "append") target.insertAdjacentHTML("beforeend", html);
  else target.innerHTML = html;
}

try {
  for (const item of fragments) {
    await loadFragment(...item);
  }
  bindViewer();
  bindTabs();
  bindControls();
  fetchState().catch((error) => {
    text("#jobStatusText", "连接失败");
    text("#jobMessage", error.message);
  });
} catch (error) {
  document.body.innerHTML = '<main class="main"><section class="panel"><h1>页面加载失败</h1><p id="bootError"></p></section></main>';
  text("#bootError", error.message);
}
