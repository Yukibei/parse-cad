"""Web 导入任务入口：DWG→DXF 转换（ODA File Converter 直调）+ 解析管线。

替代原 WSL bash + PowerShell 套娃脚本，纯 Windows Python 执行。
"""
from __future__ import annotations

import argparse
import shutil
import subprocess
import time
from pathlib import Path

from dxf_semantic.pipeline import run


def convert_dwg(source_dir: Path, dxf_dir: Path, oda_exe: Path, timeout: float = 120.0) -> list[Path]:
    """ODA File Converter 批量转换 source_dir 下 DWG 到 dxf_dir。"""
    dwg_files = sorted(source_dir.glob("*.dwg"))
    if not dwg_files:
        return []
    if not oda_exe.exists():
        raise FileNotFoundError(f"未找到 ODAFileConverter: {oda_exe}")
    subprocess.run(
        [str(oda_exe), str(source_dir), str(dxf_dir), "ACAD2013", "DXF", "0", "1", "*.DWG"],
        check=False,
        capture_output=True,
        timeout=timeout,
    )
    deadline = time.monotonic() + timeout
    expected = {path.stem.lower() for path in dwg_files}
    while time.monotonic() < deadline:
        produced = {path.stem.lower() for path in dxf_dir.glob("*.dxf")}
        if expected.issubset(produced):
            break
        time.sleep(1.0)
    return sorted(dxf_dir.glob("*.dxf"))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source-dir", required=True, help="上传文件目录（DWG/DXF 混合）")
    parser.add_argument("--dxf-dir", required=True, help="DXF 汇集目录")
    parser.add_argument("--output", required=True)
    parser.add_argument("--reference", default="")
    parser.add_argument("--oda-exe", default="")
    args = parser.parse_args()

    source_dir = Path(args.source_dir)
    dxf_dir = Path(args.dxf_dir)
    dxf_dir.mkdir(parents=True, exist_ok=True)
    for stale in dxf_dir.glob("*.dxf"):
        stale.unlink()

    for dxf in source_dir.glob("*.dxf"):
        shutil.copy2(dxf, dxf_dir / dxf.name)

    root_dir = Path(__file__).resolve().parents[2]
    oda_exe = Path(args.oda_exe) if args.oda_exe else root_dir / ".tools" / "ODAFileConverter" / "ODAFileConverter.exe"
    dwg_count = len(sorted(source_dir.glob("*.dwg")))
    print("[stage] 转换图纸格式", flush=True)
    print(f"发现 {dwg_count} 个 DWG 文件，开始 ODA 转换…", flush=True)
    converted = convert_dwg(source_dir, dxf_dir, oda_exe)
    print(f"DXF 就绪：{len(converted) or len(sorted(dxf_dir.glob('*.dxf')))} 个文件", flush=True)

    if not any(dxf_dir.glob("*.dxf")):
        raise SystemExit("没有可解析的 DXF 文件")
    run(dxf_dir, Path(args.output), args.reference)


if __name__ == "__main__":
    main()
