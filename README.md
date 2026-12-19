# Parse CAD · 电气配线审查工作台

从 DWG / DXF 中提取配线，逐条核对 Excel 验收表。发现脚位不一致时，点击线号就能回到图纸，检查两端的器件和标注。

[![Python 3.12](https://img.shields.io/badge/Python-3.12-356D97)](scripts/setup.sh)
[![FastAPI](https://img.shields.io/badge/Web-FastAPI-00796B)](work/cad_app/server.py)
[![ezdxf](https://img.shields.io/badge/DXF-ezdxf-415A77)](work/dxf_semantic/dxf_reader.py)
[![MIT](https://img.shields.io/badge/License-MIT-287D61)](LICENSE)

[产品预览](#产品预览) · [审查流程](#审查流程) · [技术架构](#技术架构) · [本地启动](#本地启动) · [输入规范](docs/runbook.md) · [参与贡献](CONTRIBUTING.md)

## 产品预览

[**下载演示视频**](https://github.com/Yukibei/parse-cad/releases/download/demo/CAD.mp4) · 2 分 05 秒 · MP4 / HEVC · 131 MiB · [查看发布页](https://github.com/Yukibei/parse-cad/releases/tag/demo)

<a href="https://github.com/Yukibei/parse-cad/releases/tag/demo"><img src="assets/screenshots/CAD-index.png" width="100%" alt="CAD 图纸配线解析与审查平台首页，点击进入视频发布页"></a>

**如何读懂一次对账**　这组截图里，237 条验收记录中有 235 条找到了对应连接。其中 234 条连脚位也一致，另有 1 条脚位不同。剩余 2 条需要回到图纸和工艺资料中确认。数字只描述这次演示。

| 验收总览与待确认项 | 按线号查找图纸标注 |
| :---: | :---: |
| <img src="assets/screenshots/CAD-final.png" alt="精确匹配数量、缺失项及字段差异" width="100%"> | <img src="assets/screenshots/CAD-watch.png" alt="图纸查看器中的连接器对应图" width="100%"> |
| **跨图合并后的配线表** | **器件本体与来源局部** |
| <img src="assets/screenshots/CAD-tb.png" alt="每条配线的端点、融合状态与来源" width="100%"> | <img src="assets/screenshots/CAD-dwg.png" alt="器件型号、关联线数与图纸局部重绘" width="100%"> |

<details>
<summary>查看解析进度和 Excel 交付结果</summary>

| 分阶段解析与运行日志 | 导出的配线工作表 |
| :---: | :---: |
| <img src="assets/screenshots/CAD-sum.png" alt="从整理图纸到生成 Excel 的七个阶段" width="100%"> | <img src="assets/screenshots/CAD-excel.png" alt="Excel 中的线号、器件、脚位和来源列" width="100%"> |

</details>

## 审查流程

| 需要回答的问题 | 工作台如何处理 |
| --- | --- |
| 同一根线分散在哪几张图里？ | 按文字坐标重建端子排表、插针表和竖排对应图，按线号和两端器件合并记录，保留来源。 |
| 表格只给出了对端器件，脚位在哪里？ | 从原理图线段的连通关系和触点标注中查找脚位。配线表标明哪些记录经过补全。 |
| 验收表把起点和终点写反了怎么办？ | 按无向连接匹配。先核对线号、器件和脚位，再尝试只匹配线号和器件，单列脚位与线型差异。 |
| 如何复查一条异常？ | 从问题清单跳到图纸文字，切换图页或逐个查看命中位置。器件表同时提供局部重绘。 |
| 复核后如何交接？ | 下载多工作表 Excel，或将工作簿、清单和 JSON 证据打包。可以从历史任务重新查看结果。 |

## 技术架构

```mermaid
flowchart TD
    UI["浏览器工作台 · JavaScript / Canvas"] --> API["FastAPI · 导入与任务管理"]
    API --> JOB["按任务保存输入文件"]
    JOB -->|DXF| DXF["ezdxf · 读取文字、块与几何实体"]
    JOB -->|DWG| ODA["ODA File Converter"] --> DXF
    DXF --> T["按坐标重建表格"]
    DXF --> S["原理图连通分析"]
    T --> W["合并配线与补全脚位"]
    S --> W
    W --> R["汇总配线与问题"]
    JOB -. 可选 XLSX .-> Q["验收对账"]
    W --> Q --> R
    R -. 可选 .-> AI["模型审查建议"]
    AI -.-> OUT["JSON / CSV / Excel"]
    R --> OUT
    OUT --> DL["结果查询与 ZIP 下载"]
```

解析在独立子进程中执行，工作台轮询任务状态。图纸预览从 DXF 重新读取几何和文字，Excel 由 openpyxl 写入，ZIP 在下载时生成。详见[解析与对账原理](docs/architecture.md)。

## 本地启动

准备 Windows、Git Bash 和 [uv](https://docs.astral.sh/uv/getting-started/installation/)。在 Git Bash 中执行以下命令，安装脚本会在新项目中创建 Python 3.12 虚拟环境。

```bash
git clone https://github.com/Yukibei/parse-cad.git
cd parse-cad
bash scripts/setup.sh
bash scripts/run_cad_app.sh
```

打开终端打印的地址，默认从 [127.0.0.1:8765](http://127.0.0.1:8765) 开始选择可用端口。点击 **进入工作台**，选取自备的 DXF，再点击 **导入并解析**。首次运行无需数据库、模型密钥或前端构建。

在启动终端按 `Ctrl+C`，也可以在同一目录的另一个 Git Bash 窗口运行 `bash scripts/stop_cad_app.sh` 停止本项目服务。

- **DWG** 需要自行安装 ODA File Converter 并按[运行手册](docs/runbook.md)放置转换器。仅解析 DXF 可跳过。
- **XLSX** 需符合[验收表列定义](docs/runbook.md#验收表)。解析规则针对特定电气制图约定，其他图框、器件代号和表头可能需要适配。
- **AI 审查** 可选。使用 `cp -n .env.example .env.local` 创建本地配置，按[数据说明](docs/runbook.md#模型与数据)填写。启用后解析会向模型服务发送问题和配线样本，可能产生费用。

## 项目结构

| 目录 | 职责 |
| --- | --- |
| [work/cad_app](work/cad_app) | Web 接口、任务目录、工作台和图纸查看器 |
| [work/dxf_semantic](work/dxf_semantic) | DXF 实体、表格、原理图、配线合并和验收对账 |
| [work/sheets_py](work/sheets_py) | 工作簿、任务摘要和器件证据图 |
| [scripts](scripts) | 环境准备、服务启停和可选布局检查 |

## 许可

项目代码采用 [MIT](LICENSE)。ODA File Converter 由其提供方单独授权，仓库不包含转换器和原始工程文件。展示素材中的图纸、商标及第三方图标归各自权利人所有。
