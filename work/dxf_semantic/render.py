from __future__ import annotations

import re
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from dxf_semantic.models import Box, Point, ShapeItem, TextItem


LINE_COLOR = "#111827"
TEXT_COLOR = "#111827"
HIGHLIGHT_COLOR = "#e11d48"
ANCHOR_COLOR = "#be123c"
BORDER_COLOR = "#d7dde4"
BG_COLOR = "#ffffff"
IMAGE_WIDTH = 1000
IMAGE_HEIGHT = 620
IMAGE_MARGIN = 45
CONTEXT_FACTOR = 1.45


def safe_name(value: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]+", "_", value).strip("_") or "item"


def render_style(
    token: str,
    anchor: Point,
    texts: list[TextItem],
    shapes: list[ShapeItem],
    output_dir: Path,
    radius: float,
) -> str:
    output_dir.mkdir(parents=True, exist_ok=True)
    sample_box = box_around(anchor, radius)
    view_box = box_around(anchor, radius * CONTEXT_FACTOR)
    local_texts = [item for item in texts if view_box.contains(item.point)]
    local_shapes = [item for item in shapes if view_box.intersects(item.bbox)]
    if not local_texts:
        local_texts = [TextItem("", "", "", token, anchor, 0.0, "TEXT")]
    image = Image.new("RGB", (IMAGE_WIDTH, IMAGE_HEIGHT), BG_COLOR)
    draw = ImageDraw.Draw(image)
    font = load_font(18)
    for shape in local_shapes:
        draw_shape(draw, shape, view_box)
    for text in local_texts:
        draw_text(draw, text, view_box, font)
    draw_box(draw, sample_box, view_box, HIGHLIGHT_COLOR, 3)
    draw_anchor(draw, anchor, view_box)
    draw.rectangle((1, 1, IMAGE_WIDTH - 2, IMAGE_HEIGHT - 2), outline=BORDER_COLOR)
    path = output_dir / f"{safe_name(token)}.png"
    image.save(path)
    return str(path.relative_to(output_dir.parent)).replace("\\", "/")


def render_dxf_body(
    token: str,
    anchor: Point,
    texts: list[TextItem],
    shapes: list[ShapeItem],
    output_dir: Path,
    radius: float,
) -> str:
    output_dir.mkdir(parents=True, exist_ok=True)
    search_box = box_around(anchor, radius)
    local_texts = [item for item in texts if search_box.contains(item.point)]
    local_shapes = [item for item in shapes if search_box.intersects(item.bbox)]
    if not local_texts:
        local_texts = [TextItem("", "", "", token, anchor, 0.0, "TEXT")]
    view_box = fitted_content_box(local_texts, local_shapes, search_box)
    image = Image.new("RGB", (IMAGE_WIDTH, IMAGE_HEIGHT), BG_COLOR)
    draw = ImageDraw.Draw(image)
    font = load_font(20)
    for shape in local_shapes:
        draw_shape(draw, shape, view_box)
    for text in local_texts:
        draw_text(draw, text, view_box, font)
    draw.rectangle((1, 1, IMAGE_WIDTH - 2, IMAGE_HEIGHT - 2), outline=BORDER_COLOR)
    path = output_dir / f"{safe_name(token)}.png"
    image.save(path)
    return str(path.relative_to(output_dir.parent)).replace("\\", "/")


def fitted_content_box(texts: list[TextItem], shapes: list[ShapeItem], fallback: Box) -> Box:
    boxes = [shape.bbox for shape in shapes]
    boxes.extend(text_box(text) for text in texts)
    if not boxes:
        return fallback
    x0 = min(box.x0 for box in boxes)
    y0 = min(box.y0 for box in boxes)
    x1 = max(box.x1 for box in boxes)
    y1 = max(box.y1 for box in boxes)
    width = max(10.0, x1 - x0)
    height = max(8.0, y1 - y0)
    cx = (x0 + x1) / 2
    cy = (y0 + y1) / 2
    return Box(cx - width / 2, cy - height / 2, cx + width / 2, cy + height / 2).pad(3.0)


def text_box(text: TextItem) -> Box:
    width = max(8.0, len(text.text) * 1.4)
    return Box(text.point.x - 1.5, text.point.y - 1.4, text.point.x + width, text.point.y + 2.0)


def box_around(center: Point, radius: float) -> Box:
    return Box(center.x - radius, center.y - radius, center.x + radius, center.y + radius)


def to_px(point: Point, box: Box) -> tuple[int, int]:
    width = max(1e-6, box.x1 - box.x0)
    height = max(1e-6, box.y1 - box.y0)
    scale = min((IMAGE_WIDTH - IMAGE_MARGIN * 2) / width, (IMAGE_HEIGHT - IMAGE_MARGIN * 2) / height)
    offset_x = (IMAGE_WIDTH - width * scale) / 2
    offset_y = (IMAGE_HEIGHT - height * scale) / 2
    x = offset_x + (point.x - box.x0) * scale
    y = IMAGE_HEIGHT - (offset_y + (point.y - box.y0) * scale)
    return int(round(x)), int(round(y))


def draw_shape(draw: ImageDraw.ImageDraw, shape: ShapeItem, box: Box) -> None:
    if shape.entity_type == "LINE" and len(shape.points) >= 2:
        draw.line([to_px(shape.points[0], box), to_px(shape.points[1], box)], fill=LINE_COLOR, width=2)
    elif shape.entity_type in {"LWPOLYLINE", "POLYLINE"} and len(shape.points) >= 2:
        draw.line([to_px(point, box) for point in shape.points], fill=LINE_COLOR, width=2)
    elif shape.entity_type in {"CIRCLE", "ARC"} and shape.points:
        center = shape.points[0]
        p0 = to_px(Point(center.x - shape.radius, center.y - shape.radius), box)
        p1 = to_px(Point(center.x + shape.radius, center.y + shape.radius), box)
        bbox = (p0[0], p1[1], p1[0], p0[1])
        if shape.entity_type == "ARC":
            draw.arc(bbox, start=-shape.end_angle, end=-shape.start_angle, fill=LINE_COLOR, width=2)
        else:
            draw.ellipse(bbox, outline=LINE_COLOR, width=2)


def draw_text(draw: ImageDraw.ImageDraw, text: TextItem, box: Box, font: ImageFont.ImageFont) -> None:
    x, y = to_px(text.point, box)
    value = text.text[:24]
    draw.text((x + 2, y - 10), value, fill=TEXT_COLOR, font=font)


def draw_box(draw: ImageDraw.ImageDraw, source: Box, view: Box, color: str, width: int) -> None:
    p0 = to_px(Point(source.x0, source.y0), view)
    p1 = to_px(Point(source.x1, source.y1), view)
    rect = (min(p0[0], p1[0]), min(p0[1], p1[1]), max(p0[0], p1[0]), max(p0[1], p1[1]))
    draw.rectangle(rect, outline=color, width=width)


def draw_anchor(draw: ImageDraw.ImageDraw, anchor: Point, box: Box) -> None:
    x, y = to_px(anchor, box)
    draw.ellipse((x - 5, y - 5, x + 5, y + 5), fill=ANCHOR_COLOR, outline=ANCHOR_COLOR)


def load_font(size: int) -> ImageFont.ImageFont:
    for path in ("C:/Windows/Fonts/msyh.ttc", "C:/Windows/Fonts/simhei.ttf", "C:/Windows/Fonts/arial.ttf"):
        try:
            return ImageFont.truetype(path, size)
        except Exception:
            continue
    return ImageFont.load_default()
