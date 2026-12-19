import { mkdirSync } from "node:fs";
import { join } from "node:path";
import { tmpdir } from "node:os";
import { chromium } from "playwright";

const url = process.env.CAD_APP_URL || "http://127.0.0.1:8765";
const outDir = process.env.CAD_APP_QA_DIR || join(tmpdir(), "cad_app_qa");

mkdirSync(outDir, { recursive: true });

const checks = [];

function check(name, pass, detail = "") {
  checks.push({ name, pass, detail });
}

async function openWorkbench(page) {
  await page.goto(url, { waitUntil: "domcontentloaded", timeout: 45000 });
  await page.waitForSelector("#mainContent", { state: "attached", timeout: 20000 });
  if (!(await page.locator("#workbench").isVisible())) {
    await page.locator(".hero-primary.open-workbench").click();
  }
  await page.waitForSelector("body.show-workbench", { timeout: 10000 });
}

async function seedLayoutState(page) {
  await page.evaluate(() => {
    const history = document.querySelector("#jobHistory");
    if (history) {
      history.innerHTML = Array.from({ length: 4 }, (_, index) => {
        const active = index === 0 ? " active" : "";
        return `<button class="job-history-item${active}" type="button">
          <strong>DEMO-WIRING-SHEET-01</strong>
          <span>2026-07-09 15:34:46</span>
          <em>5 files · match 99.2%</em>
        </button>`;
      }).join("");
    }

    const evidence = document.querySelector("#sideEvidenceList");
    if (evidence) {
      evidence.closest("details").open = true;
      const items = [
        ["Drawing", "4 sheets / 236 fields"],
        ["Wiring", "235 records"],
        ["Mode", "drawing parse"],
        ["AI", "6 suggestions"],
        ["Trace", "source maps ready"],
        ["Export", "Excel ready"],
      ];
      evidence.innerHTML = items
        .map(([label, value]) => `<div><span>${label}</span><strong>${value}</strong></div>`)
        .join("");
    }

    const issueTable = document.querySelector("#issueTable");
    if (issueTable) {
      const rows = Array.from({ length: 8 }, (_, index) => `<tr class="issue-row">
        <td><span class="tag warn">Route mismatch</span></td>
        <td>U106A${index}</td>
        <td>TB2-1:${index + 4} vs B${index}.0</td>
        <td>AI review sample text for layout check.</td>
      </tr>`).join("");
      issueTable.innerHTML = `<div class="table-surface"><div class="table-scroll"><table>
        <thead><tr><th>Category</th><th>Wire</th><th>Source</th><th>AI</th></tr></thead>
        <tbody>${rows}</tbody>
      </table></div></div>`;
    }

    const log = document.querySelector("#overviewLog");
    if (log) {
      log.textContent = Array.from({ length: 18 }, (_, index) => `[Stage] Layout check log line ${index + 1}`).join("\n");
    }
  });
}

async function verifyDoneMessage(page) {
  return page.evaluate(async () => {
    const { state } = await import("/static/js/state.js?v=13");
    const { render } = await import("/static/js/render.js?v=16");
    state.resultJob = null;
    state.job = {
      status: "done",
      message: "解析完成，结果已刷新",
      stage_index: 7,
      stage_total: 7,
    };
    render();
    const message = document.querySelector("#jobMessage");
    return {
      hidden: Boolean(message?.hidden),
      text: message?.textContent?.trim() || "",
    };
  });
}

async function main() {
  const browser = await chromium.launch({ headless: true });
  const page = await browser.newPage({ viewport: { width: 2048, height: 768 } });
  const consoleMessages = [];
  page.on("console", (message) => {
    if (["error", "warning"].includes(message.type())) {
      consoleMessages.push(`${message.type()}: ${message.text()}`);
    }
  });
  page.on("pageerror", (error) => consoleMessages.push(`pageerror: ${error.message}`));

  await openWorkbench(page);
  const doneMessage = await verifyDoneMessage(page);
  await seedLayoutState(page);
  await page.locator(".job-history-item").first().hover();

  const metrics = await page.evaluate(() => {
    const hovered = document.querySelector(".job-history-item");
    const historyBox = document.querySelector(".history-box");
    const sideEvidence = document.querySelector(".side-panels");
    const panels = Array.from(document.querySelectorAll(".evidence-grid > .panel"));
    const firstPanel = panels[0]?.getBoundingClientRect();
    const secondPanel = panels[1]?.getBoundingClientRect();
    const hoverRect = hovered?.getBoundingClientRect();
    const boxRect = historyBox?.getBoundingClientRect();
    const evidenceStyle = sideEvidence ? getComputedStyle(sideEvidence) : null;
    return {
      hoverRight: hoverRect?.right || 0,
      historyRight: boxRect?.right || 0,
      evidenceClientHeight: sideEvidence?.clientHeight || 0,
      evidenceScrollHeight: sideEvidence?.scrollHeight || 0,
      evidenceOverflowY: evidenceStyle?.overflowY || "",
      firstPanelHeight: firstPanel?.height || 0,
      secondPanelHeight: secondPanel?.height || 0,
    };
  });

  check("history hover stays inside panel", metrics.hoverRight <= metrics.historyRight + 0.5, JSON.stringify(metrics));
  check("done status message is removed", doneMessage.hidden && doneMessage.text === "", JSON.stringify(doneMessage));
  check(
    "sidebar panels share a scroll container",
    metrics.evidenceScrollHeight > metrics.evidenceClientHeight && ["auto", "scroll"].includes(metrics.evidenceOverflowY),
    JSON.stringify(metrics),
  );
  check(
    "overview evidence panels share height",
    Math.abs(metrics.firstPanelHeight - metrics.secondPanelHeight) <= 1,
    JSON.stringify(metrics),
  );
  check("console health", consoleMessages.length === 0, consoleMessages.join("\n"));

  const desktopShot = join(outDir, "cad_app_layout_fix_desktop.png");
  await page.locator(".evidence-grid").scrollIntoViewIfNeeded();
  await page.screenshot({ path: desktopShot, fullPage: false });
  await browser.close();

  const errors = checks.filter((item) => !item.pass);
  const result = { ok: errors.length === 0, checks, screenshots: { desktopShot }, metrics, doneMessage };
  console.log(JSON.stringify(result, null, 2));
  if (errors.length) process.exit(1);
}

main().catch((error) => {
  console.error(error);
  process.exit(1);
});
