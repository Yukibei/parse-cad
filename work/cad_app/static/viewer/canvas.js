/**
 * @typedef {{value:string, x:number, y:number, height:number, width:number,
 * rotation:number, horizontal:number, vertical:number, layer:string}} Label
 * @typedef {{name:string, lines:[number, number][][], labels:Label[]}} Sheet
 */

/** @param {HTMLCanvasElement} canvas */
export function createViewport(canvas) {
  const ctx = canvas.getContext("2d");
  /** @type {Sheet | null} */
  let sheet = null;
  /** @type {Label | null} */
  let focus = null;
  let geometry = new Path2D();
  let left, right, top, bottom;
  let x = 0, y = 0, scale = 1, fitScale = 1;
  let width = 0, height = 0, frame = 0;
  let drag = null;
  const zoomLabel = document.querySelector("#cadScale");

  function extend(px, py) {
    left = Math.min(left, px);
    right = Math.max(right, px);
    top = Math.max(top, py);
    bottom = Math.min(bottom, py);
  }

  function indexSheet(next) {
    sheet = next;
    geometry = new Path2D();
    left = bottom = Infinity;
    right = top = -Infinity;
    for (const line of sheet.lines) {
      geometry.moveTo(line[0][0], -line[0][1]);
      for (const [px, py] of line) {
        geometry.lineTo(px, -py);
        extend(px, py);
      }
    }
    for (const label of sheet.labels) extend(label.x, label.y);
  }

  function drawText(label, active) {
    const px = x + scale * label.x;
    const py = y - scale * label.y;
    const size = scale * label.height * 1.23;
    if (size < 1 && !active) return;
    const margin = size * (label.value.length + 2);
    if (px < -margin || py < -margin || px > width + margin || py > height + margin) return;
    ctx.save();
    ctx.translate(px, py);
    ctx.rotate(-label.rotation * Math.PI / 180);
    ctx.scale(label.width, 1);
    ctx.font = size + 'px "Microsoft YaHei", Arial, sans-serif';
    const rows = label.value.split("\n");
    const offset = [0, 0, 0.4, 0.8][label.vertical] * size
      - (rows.length - 1) * size * 1.2 * (label.vertical ? (3 - label.vertical) / 2 : 0);
    rows.forEach((row, i) => {
      const w = ctx.measureText(row).width;
      const dx = -label.horizontal * w / 2;
      const dy = offset + i * size * 1.2;
      if (active) {
        ctx.fillStyle = "#62f2db";
        ctx.fillRect(dx - 4, dy - size, w + 8, size * 1.3);
      }
      ctx.fillStyle = active ? "#042825" : "#eefaf9";
      ctx.fillText(row, dx, dy);
    });
    ctx.restore();
  }

  function paint() {
    frame = 0;
    const ratio = canvas.width / width;
    ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
    ctx.clearRect(0, 0, width, height);
    if (!sheet) return;
    ctx.save();
    ctx.translate(x, y);
    ctx.scale(scale, scale);
    ctx.strokeStyle = "#81babd";
    ctx.lineWidth = 1 / scale;
    ctx.stroke(geometry);
    ctx.restore();
    for (const label of sheet.labels) if (label !== focus) drawText(label, false);
    if (focus) drawText(focus, true);
    zoomLabel.textContent = Math.round(100 * scale / fitScale) + "%";
  }

  function refresh() {
    if (!frame) frame = requestAnimationFrame(paint);
  }

  function center(label) {
    if (!sheet) return;
    fitScale = 0.92 * Math.min(width / (right - left || 1), height / (top - bottom || 1));
    scale = label ? Math.max(fitScale, 19 / (label.height || 1)) : fitScale;
    x = width / 2 - scale * (label?.x ?? (left + right) / 2);
    y = height / 2 + scale * (label?.y ?? (top + bottom) / 2);
    refresh();
  }

  function resize() {
    if (!canvas.clientWidth || !canvas.clientHeight) return;
    width = canvas.clientWidth;
    height = canvas.clientHeight;
    canvas.width = Math.round(width * devicePixelRatio);
    canvas.height = Math.round(height * devicePixelRatio);
    center(focus);
  }

  function zoom(factor, px = width / 2, py = height / 2) {
    if (!sheet) return;
    const next = Math.max(fitScale / 3, Math.min(fitScale * 1000, scale * factor));
    x = px + (x - px) * next / scale;
    y = py + (y - py) * next / scale;
    scale = next;
    refresh();
  }

  new ResizeObserver(resize).observe(canvas);
  canvas.addEventListener("wheel", (event) => {
    event.preventDefault();
    zoom(event.deltaY < 0 ? 1.2 : 1 / 1.2, event.offsetX, event.offsetY);
  }, { passive: false });
  canvas.addEventListener("pointerdown", (event) => {
    if (!event.isPrimary || event.button !== 0) return;
    canvas.setPointerCapture(event.pointerId);
    drag = { x: event.clientX - x, y: event.clientY - y };
  });
  canvas.addEventListener("pointermove", (event) => {
    if (!drag || !canvas.hasPointerCapture(event.pointerId)) return;
    x = event.clientX - drag.x;
    y = event.clientY - drag.y;
    refresh();
  });
  canvas.addEventListener("lostpointercapture", () => { drag = null; });
  canvas.addEventListener("dblclick", () => center(null));

  return {
    zoom,
    fit: () => center(null),
    show(next, label = null) {
      focus = label;
      if (next !== sheet) indexSheet(next);
      resize();
    },
    clear() {
      sheet = focus = null;
      geometry = new Path2D();
      ctx.clearRect(0, 0, width, height);
      zoomLabel.textContent = "—";
    },
  };
}
