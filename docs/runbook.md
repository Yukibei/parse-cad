# 运行手册

[返回首页](../README.md#本地启动) · [解析与对账原理](architecture.md)

## 启动与停止

在 Windows 的 Git Bash 中，从仓库根目录执行 `bash scripts/setup.sh`。新环境使用 Python 3.12，已有的 `.venv` 会被复用，安装步骤会更新其中的依赖。启动时执行 `bash scripts/run_cad_app.sh`。仅需重新启动时可跳过安装。

服务仅监听本机。端口从 8765 起连续尝试 50 个，可用 `CAD_APP_PORT=8900 bash scripts/run_cad_app.sh` 改变起始值。使用终端打印的地址，访问同一地址下的 `/api/health` 可查看服务与转换器状态。

在服务终端按 `Ctrl+C` 停止。脚本 `bash scripts/stop_cad_app.sh` 会停止匹配当前项目路径的服务进程，先等解析任务完成。仅查看目标可运行 `CAD_APP_STOP_DRY_RUN=1 bash scripts/stop_cad_app.sh`。

## 图纸

至少选择一张图纸。首次使用建议先导入含可选中文字的 DXF。DWG 需要自行从 [Open Design Alliance](https://www.opendesign.com/guestfiles/oda_file_converter) 获取转换器并遵循其许可。将完整安装目录放在项目的 `.tools/ODAFileConverter/` 下，确保可执行文件为 `.tools/ODAFileConverter/ODAFileConverter.exe`，并保留配套依赖。

不要在同一批次中混用同名的 DWG 和 DXF。转换会写入任务的 DXF 目录。图纸数量、实体是否可读以及表格规则是否命中是三个不同问题。图纸能预览但配线为空时，先检查表头文字、器件代号和行列方向。扫描图、PDF 和 EXB 不在此导入流程内。

## 验收表

可选一份 XLSX。上传多份时只读取第一份。当前读取器按工作表名称 **车下交流箱2.7车** 和固定列号定位，第一行为表头，从第二行开始读取。序号需唯一，序号为空的行会跳过。建议将含前导零的线号和脚位存成文本。

| 列 | A | B | C | D | F | I | M | P | R |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 值 | 序号 | 线型 | 长度 | 线号 | 起始器件 | 起始脚位 | 终止器件 | 终止脚位 | 备注（可选） |

至少保留至 P 列。导出工作簿的列位置与验收输入不同，不能直接作为下一次验收表。使用其他模板时，请先在副本中对齐工作表名称与列位置，或调整 [load_reference](../work/dxf_semantic/reconcile.py)。

## 模型与数据

不使用模型时无需创建配置。请同时确认启动终端没有设置 `OPENAI_API_KEY`，已有环境变量的优先级高于 `.env.local`。

需要模型建议时，在仓库根目录运行 `cp -n .env.example .env.local`，在本地修改服务地址、模型名和密钥。服务地址填写至域名或 API 基础路径，末尾可带 `/v1`。接口类型支持 `responses` 和 `chat_completions`，前者可按服务商支持情况设置推理强度。编辑后重启服务。

**费用与隐私**　配置密钥后，解析过程中会自动请求模型，发送前 50 项问题和前 10 行配线样本。另行触发诊断还会发送任务摘要、问题、对账内容及已有建议，可能包括本地路径。两类请求都可能计费。请先确认数据外发权限。

任务按编号保存在 `inputs/jobs/` 和 `outputs/jobs/`，无需初始化数据库。输入文件、历史结果和日志会留在本机。交付 ZIP 可能带有文件名、路径、器件和线号等信息，外发前请检查清单与 JSON 文件。
