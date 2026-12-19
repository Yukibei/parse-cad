import { drawingLink } from "../viewer/viewer.js?v=16";
import { state } from "./state.js?v=13";
import { $, escapeHtml, qualityTag, rate, text } from "./utils.js?v=13";
import { currentMode, hasDrawingResult } from "./mode.js?v=13";

export function renderReconcile() {
  const rc = state.reconcile;
  if (!rc?.available) {
    const drawingReady = hasDrawingResult();
    const wantsAcceptance = currentMode().id === "acceptance";
    text("#refCount", drawingReady ? "未接入" : "-");
    text("#matchedCount", wantsAcceptance ? "待接入" : drawingReady ? "图纸解析" : "-");
    text("#preciseCount", "-");
    text("#missingCount", "-");
    text("#diffCount", "-");
    ["#missingTable", "#extraTable", "#diffTable"].forEach((id) => {
      const node = $(id);
      if (node) node.innerHTML = `<div class="empty">${wantsAcceptance ? "验收对账待接入：请补充 XLSX 后重新解析，系统会生成匹配、缺失和字段差异。" : drawingReady ? "当前为图纸解析模式：这里不评价人工匹配率，配线页和器件页保留图纸侧证据。" : "上传 DWG/DXF 后先生成图纸侧结果；附带 XLSX 后自动进入验收对账。"}</div>`;
    });
    return;
  }
  const s = rc.summary || {};
  text("#refCount", s["参考记录数"] ?? "-");
  for (const [id, key] of [["#matchedCount", "匹配"], ["#preciseCount", "精确匹配"]]) {
    const fraction = s[key + "率"];
    text(id, `${s[key + "数"] ?? "-"}${fraction == null ? "" : " · " + (fraction * 100).toFixed(2) + "%"}`);
  }
  text("#missingCount", s["缺失数"] ?? "-");
  text("#diffCount", (rc.fieldDiffs || []).length);
  renderSimpleTable("#missingTable", ["验收序号", "线号", "起始", "终止", "线型", "备注"], rc.missing || []);
  renderSimpleTable("#extraTable", ["线号", "起始", "终止", "来源", "说明"], rc.extra || []);
  renderSimpleTable("#diffTable", ["验收序号", "线号", "字段", "提取值", "验收值"], rc.fieldDiffs || []);
}

export function renderWiring() {
  const target = $("#wiringTable");
  if (!target) return;
  const rows = sortRows(wiringRows(), state.sort.wiring, WIRING_COLUMNS);
  text("#wiringTotal", rows.length === state.wiring.length ? `${rows.length}` : `${rows.length}/${state.wiring.length}`);
  if (!rows.length) {
    target.innerHTML = `<div class="empty">没有匹配的配线记录。</div>`;
    return;
  }
  target.innerHTML = `<div class="table-surface"><div class="table-scroll"><table data-sort="wiring">
    <thead><tr>${sortableHead(WIRING_COLUMNS, state.sort.wiring)}</tr></thead>
    <tbody>${rows.map(wiringRow).join("")}</tbody></table></div></div>`;
}

export function renderComponents() {
  const target = $("#componentTable");
  if (!target) return;
  const rows = sortRows(componentRows(), state.sort.components, COMPONENT_COLUMNS);
  text("#componentTotal", rows.length === state.components.length ? `${rows.length}` : `${rows.length}/${state.components.length}`);
  if (!rows.length) {
    target.innerHTML = `<div class="empty">没有匹配的器件记录。</div>`;
    return;
  }
  const head = `${sortableHead(COMPONENT_COLUMNS, state.sort.components)}<th>图纸本体</th><th>来源局部</th><th>图形证据</th>`;
  target.innerHTML = `<div class="table-surface"><div class="table-scroll"><table data-sort="components">
    <thead><tr>${head}</tr></thead>
    <tbody>${rows.map(componentRow).join("")}</tbody></table></div></div>`;
}

export function renderSimpleTable(selector, headers, rows) {
  const target = $(selector);
  if (!target) return;
  if (!rows.length) {
    target.innerHTML = `<div class="empty">无记录</div>`;
    return;
  }
  const columns = headers.map(normalizeColumn);
  const wire = columns.find(column => column.label === "线号");
  if (wire) wire.render = (value, row) => {
    const context = columns.filter(column => column !== wire && column.label !== "AI诊断")
      .map(column => [column.label, cellValue(row, column.keys)])
      .filter(([, detail]) => detail)
      .map(([name, detail]) => name + " " + detail);
    return drawingLink(value, ["线号 " + value, ...context].join(" · "));
  };
  const head = columns.map((column) => `<th>${escapeHtml(column.label)}</th>`).join("");
  const body = rows
    .map((row) => {
      const rowClass = selector === "#issueTable" ? ' class="issue-row"' : "";
      const cells = columns
        .map((column) => {
          const value = cellValue(row, column.keys);
          const html = column.render ? column.render(value, row) : escapeHtml(value);
          return `<td>${html}</td>`;
        })
        .join("");
      return `<tr${rowClass}>${cells}</tr>`;
    })
    .join("");
  target.innerHTML = `<div class="table-surface"><div class="table-scroll"><table><thead><tr>${head}</tr></thead><tbody>${body}</tbody></table></div></div>`;
}

export function issueCategory(value) {
  const textValue = String(value || "待确认");
  const cls = textValue.includes("缺失") ? "bad" : textValue.includes("差异") || textValue.includes("不一致") ? "warn" : "";
  return `<span class="tag ${cls}">${escapeHtml(textValue)}</span>`;
}

const WIRING_COLUMNS = [
  { label: "#", key: "index", num: true },
  { label: "线号", key: "wire_no" },
  { label: "起始", key: "start_code" },
  { label: "终止", key: "end_code" },
  { label: "线型", key: "wire_type" },
  { label: "状态", key: "status" },
  { label: "来源", key: "sources" },
  { label: "置信度", key: "confidence", num: true },
];

const COMPONENT_COLUMNS = [
  { label: "器件", key: "name" },
  { label: "型号", key: "model" },
  { label: "类型", key: "kind" },
  { label: "对象口径", key: "object_scope" },
  { label: "BOM口径", key: "bom_scope" },
  { label: "关联线数", key: "wire_count", num: true },
  { label: "端子数", key: "terminal_count", num: true },
];

function sortRows(rows, config, columns) {
  if (!config.key) return rows;
  const column = columns.find((item) => item.key === config.key);
  if (!column) return rows;
  const sorted = [...rows].sort((a, b) => {
    const va = a[config.key];
    const vb = b[config.key];
    if (column.num) return (Number(va) || 0) - (Number(vb) || 0);
    return String(va ?? "").localeCompare(String(vb ?? ""), "zh-Hans-CN", { numeric: true });
  });
  return config.dir === -1 ? sorted.reverse() : sorted;
}

function sortableHead(columns, config) {
  return columns
    .map((column) => {
      const active = config.key === column.key;
      const arrow = active ? (config.dir === 1 ? "↑" : "↓") : "";
      const ariaSort = active ? (config.dir === 1 ? "ascending" : "descending") : "none";
      return `<th data-key="${column.key}" role="button" tabindex="0" aria-sort="${ariaSort}" class="sortable${active ? " sorted" : ""}">${escapeHtml(column.label)}<i class="sort-arrow">${arrow}</i></th>`;
    })
    .join("");
}

function wiringRows() {
  const keyword = ($("#wiringSearch")?.value || "").trim().toLowerCase();
  return state.wiring.filter((item) => {
    const haystack = `${item.wire_no} ${item.start} ${item.end} ${item.start_code} ${item.end_code} ${item.status} ${item.wire_type}`.toLowerCase();
    return !keyword || haystack.includes(keyword);
  });
}

function wiringRow(item) {
  const confidence = Number(item.confidence || 0);
  const statusClass = item.status === "两侧互证" || item.status === "表内完整" ? "good" : "warn";
  return `<tr>
    <td>${escapeHtml(item.index)}</td><td>${drawingLink(item.wire_no, [item.wire_no, item.start_code || item.start, item.end_code || item.end, item.status].filter(Boolean).join(" · "))}</td>
    <td>${escapeHtml(item.start_code || item.start)}</td><td>${escapeHtml(item.end_code || item.end)}</td>
    <td>${escapeHtml(item.wire_type)}</td><td><span class="tag ${statusClass}">${escapeHtml(item.status)}</span></td>
    <td>${escapeHtml(item.sources)}</td><td><span class="tag ${qualityTag(confidence)}">${rate(confidence)}</span></td>
  </tr>`;
}

function componentRows() {
  const keyword = ($("#componentSearch")?.value || "").trim().toLowerCase();
  return state.components.filter((item) => {
    const haystack = `${item.name} ${item.kind} ${item.object_scope} ${item.bom_scope} ${item.style_source}`.toLowerCase();
    return !keyword || haystack.includes(keyword);
  });
}

function componentRow(item) {
  const sourceClass = item.style_source?.includes("DXF") || item.style_source === "矢量符号" ? "good" : "warn";
  const caption = `${item.name} ${item.model || ""} · ${item.kind || ""}`.trim();
  const bodyImage = item.body_url
    ? `<img class="style-img" src="${escapeHtml(item.body_url)}" alt="${escapeHtml(item.name)} 图纸本体" data-caption="${escapeHtml(`${caption} · 图纸本体：${item.body_note || item.body_source || ""}`)}" loading="lazy" title="点击放大" />`
    : `<span class="tag warn">无图纸本体</span>`;
  const sourceImage = item.style_url
    ? `<img class="style-img" src="${escapeHtml(item.style_url)}" alt="${escapeHtml(item.name)} 来源局部" data-caption="${escapeHtml(`${caption} · 来源局部`)}" loading="lazy" title="点击放大" />`
    : `<span class="tag warn">无来源局部</span>`;
  return `<tr>
    <td>${drawingLink(item.name, caption)}</td>
    <td>${escapeHtml(item.model || "-")}</td>
    <td>${escapeHtml(item.kind)}</td>
    <td><span class="tag">${escapeHtml(item.object_scope || "待确认")}</span></td>
    <td><span class="tag warn">${escapeHtml(item.bom_scope || "待确认")}</span></td>
    <td>${escapeHtml(item.wire_count)}</td>
    <td>${escapeHtml(item.terminal_count || "-")}</td>
    <td>${bodyImage}</td>
    <td>${sourceImage}</td>
    <td><span class="tag ${sourceClass}">${escapeHtml(styleEvidence(item.style_source))}</span></td>
  </tr>`;
}

function styleEvidence(value) {
  return value ? "图纸提取" : "未知";
}

function normalizeColumn(column) {
  if (typeof column === "string") return { label: column, keys: [column], render: null };
  return { label: column.label, keys: column.keys || [column.label], render: column.render || null };
}

function cellValue(row, keys) {
  for (const key of keys) {
    if (row[key] != null) return row[key];
  }
  return "";
}
