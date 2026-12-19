from __future__ import annotations

import re
import shutil
from dataclasses import dataclass
from pathlib import Path

from fastapi import HTTPException, UploadFile


SUPPORTED_UPLOAD_EXTENSIONS = {".dwg", ".dxf", ".xlsx"}


@dataclass(frozen=True)
class InputFile:
    name: str
    size: int
    suffix: str


def input_files(input_dir: Path) -> list[InputFile]:
    if not input_dir.exists():
        return []
    return [
        InputFile(name=path.name, size=path.stat().st_size, suffix=path.suffix.lower())
        for path in sorted(input_dir.iterdir())
        if path.is_file()
    ]


def save_uploaded_files(files: list[UploadFile], root_dir: Path, input_dir: Path) -> list[str]:
    if not files:
        raise HTTPException(status_code=400, detail="请至少选择一个 DWG 或 DXF 文件。")
    names = [safe_filename(file.filename or "") for file in files]
    unsupported = [name for name in names if Path(name).suffix.lower() not in SUPPORTED_UPLOAD_EXTENSIONS]
    if unsupported:
        raise HTTPException(status_code=400, detail=f"暂只支持 DWG/DXF 图纸和 XLSX 验收表：{', '.join(unsupported)}")
    reset_input_dir(root_dir, input_dir)
    saved: list[str] = []
    used: set[str] = set()
    for file, original_name in zip(files, names):
        name = unique_name(original_name, used)
        with (input_dir / name).open("wb") as target:
            shutil.copyfileobj(file.file, target)
        saved.append(name)
    return saved


def safe_filename(name: str) -> str:
    value = Path(repair_mojibake(name)).name.strip()
    value = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", value)
    return value or "drawing.dwg"


def repair_mojibake(name: str) -> str:
    """修复 multipart 文件名被按 Latin-1 误解码导致的中文乱码（GBK/UTF-8 原始字节）。"""
    if not name or all(ord(ch) < 128 for ch in name):
        return name
    try:
        raw = name.encode("latin-1")
    except UnicodeEncodeError:
        return name  # 已是正常 Unicode 中文
    for encoding in ("utf-8", "gbk"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    return name


def unique_name(name: str, used: set[str]) -> str:
    path = Path(name)
    candidate = name
    index = 2
    while candidate.lower() in used:
        candidate = f"{path.stem}_{index}{path.suffix}"
        index += 1
    used.add(candidate.lower())
    return candidate


def reset_input_dir(root_dir: Path, input_dir: Path) -> None:
    inputs_root = (root_dir / "inputs").resolve()
    target = input_dir.resolve()
    try:
        target.relative_to(inputs_root)
    except ValueError as exc:
        raise HTTPException(status_code=500, detail="输入目录配置异常") from exc
    if target.exists():
        shutil.rmtree(target)
    target.mkdir(parents=True, exist_ok=True)
