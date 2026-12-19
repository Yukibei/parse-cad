"""AI 审查层（预留接口）：对确定性解析的问题清单做语义审查与字段归一建议。

当前定位：确定性解析已覆盖表格图全部内容且零误报，AI 层用于：
1. 审查问题清单（器件侧脚位缺失、单侧记录）并给出补全建议；
2. 后续接原理图（XLA）视觉识别，补器件触点脚位与器件互连线；
3. 字段归一与异常解释。

未配置 OPENAI_API_KEY（.env.local）时整层跳过，不阻塞主流程。
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any, NotRequired, TypedDict
from urllib import error, request


REQUEST_TIMEOUT_SECONDS = 60


@dataclass(frozen=True)
class ModelConfig:
    api_key: str
    base_url: str
    model: str
    wire_api: str
    reasoning_effort: str

    @property
    def enabled(self) -> bool:
        return bool((self.api_key or "").strip())


def load_dotenv(path: Path) -> None:
    if not path.exists():
        return
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def load_model_config(root_dir: Path) -> ModelConfig:
    load_dotenv(root_dir / ".env.local")
    return ModelConfig(
        api_key=os.getenv("OPENAI_API_KEY", ""),
        base_url=os.getenv("OPENAI_BASE_URL", "https://api.openai.com").rstrip("/").removesuffix("/v1"),
        model=os.getenv("OPENAI_MODEL", "gpt-5.5"),
        wire_api=os.getenv("OPENAI_WIRE_API", "responses"),
        reasoning_effort=os.getenv("OPENAI_REASONING_EFFORT", "").strip(),
    )


def review_issues(config: ModelConfig, issues: list[dict[str, Any]], sample_rows: list[dict[str, Any]]) -> dict[str, Any]:
    """审查问题清单。无 key 时返回跳过说明；有 key 时请求模型输出结构化建议。"""
    if not config.enabled:
        return {
            "enabled": False,
            "message": "未配置 OPENAI_API_KEY（.env.local），AI 审查层已跳过。确定性解析结果不受影响。",
            "suggestions": [],
        }
    prompt = (
        "你是电气配线表审查助手。以下是从 CAD 图纸确定性解析出的配线问题清单（JSON）。"
        "请对每条给出：可能原因、建议动作（人工复核/查原理图/可忽略）。只输出 JSON 数组，"
        '每项 {"线号":"","类别":"","建议":""}。\n问题清单：'
        + json.dumps(issues[:50], ensure_ascii=False)
        + "\n配线样本（前10行，供上下文）："
        + json.dumps(sample_rows[:10], ensure_ascii=False, default=str)
    )
    try:
        text = chat_completion(config, prompt)
        suggestions = json.loads(extract_json(text))
        return {"enabled": True, "message": "AI 审查完成", "suggestions": suggestions}
    except Exception as exc:  # AI 层任何失败都不阻塞主流程
        return {"enabled": True, "message": f"AI 审查失败：{exc}", "suggestions": []}


def attach_suggestions(issues: list[dict[str, Any]], ai_result: dict[str, Any]) -> list[dict[str, Any]]:
    buckets: dict[tuple[str, str], list[str]] = {}
    for item in ai_result.get("suggestions", []) or []:
        key = (str(item.get("线号", "")), str(item.get("类别", "")))
        buckets.setdefault(key, []).append(str(item.get("建议", "")))
    enriched: list[dict[str, Any]] = []
    for issue in issues:
        key = (str(issue.get("线号", "")), str(issue.get("类别", "")))
        suggestions = buckets.get(key, [])
        row = dict(issue)
        row["AI诊断"] = suggestions.pop(0) if suggestions else ""
        enriched.append(row)
    return enriched


class Reasoning(TypedDict):
    effort: str


class ResponseRequest(TypedDict):
    model: str
    input: str
    reasoning: NotRequired[Reasoning]


def chat_completion(config: ModelConfig, prompt: str) -> str:
    """调用文本模型。密钥只放在本进程请求头里，不出现在命令行参数中。"""
    if config.wire_api == "chat_completions":
        return chat_completions(config, prompt)
    body: ResponseRequest = {"model": config.model, "input": prompt}
    if config.reasoning_effort:
        body["reasoning"] = {"effort": config.reasoning_effort}
    payload_bytes = json.dumps(body, ensure_ascii=False).encode("utf-8")
    req = request.Request(
        f"{config.base_url}/v1/responses",
        data=payload_bytes,
        headers={
            "Authorization": f"Bearer {config.api_key}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    try:
        with request.urlopen(req, timeout=REQUEST_TIMEOUT_SECONDS) as response:
            raw = response.read().decode("utf-8", errors="replace")
    except error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:300]
        raise RuntimeError(f"AI 服务返回 HTTP {exc.code}: {detail}") from exc
    except error.URLError as exc:
        raise RuntimeError(f"AI 服务连接失败: {exc.reason}") from exc
    except TimeoutError as exc:
        raise RuntimeError("AI 服务响应超时") from exc

    payload = json.loads(raw)
    if payload.get("error"):
        raise RuntimeError(str(payload["error"]))
    # 优先取 output_text；否则从 output 数组拼接文本
    if payload.get("output_text"):
        return payload["output_text"]
    parts: list[str] = []
    for item in payload.get("output", []):
        for chunk in item.get("content", []) or []:
            if chunk.get("type") in ("output_text", "text") and chunk.get("text"):
                parts.append(chunk["text"])
    if not parts:
        raise RuntimeError(f"响应无文本内容: {raw[:300]}")
    return "\n".join(parts)


def chat_completions(config: ModelConfig, prompt: str) -> str:
    body = {
        "model": config.model,
        "messages": [{"role": "user", "content": prompt}],
        "temperature": 0,
    }
    payload_bytes = json.dumps(body, ensure_ascii=False).encode("utf-8")
    req = request.Request(
        f"{config.base_url}/v1/chat/completions",
        data=payload_bytes,
        headers={
            "Authorization": f"Bearer {config.api_key}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    try:
        with request.urlopen(req, timeout=REQUEST_TIMEOUT_SECONDS) as response:
            raw = response.read().decode("utf-8", errors="replace")
    except error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:300]
        raise RuntimeError(f"AI 服务返回 HTTP {exc.code}: {detail}") from exc
    except error.URLError as exc:
        raise RuntimeError(f"AI 服务连接失败: {exc.reason}") from exc
    except TimeoutError as exc:
        raise RuntimeError("AI 服务响应超时") from exc

    payload = json.loads(raw)
    if payload.get("error"):
        raise RuntimeError(str(payload["error"]))
    choices = payload.get("choices") or []
    if not choices:
        raise RuntimeError(f"响应无候选内容: {raw[:300]}")
    message = choices[0].get("message") or {}
    content = message.get("content")
    if not content:
        raise RuntimeError(f"响应无文本内容: {raw[:300]}")
    return str(content)


def extract_json(text: str) -> str:
    stripped = text.strip()
    if stripped.startswith("```"):
        stripped = stripped.strip("`")
        if stripped.lower().startswith("json"):
            stripped = stripped[4:]
    start = stripped.find("[")
    end = stripped.rfind("]")
    if start >= 0 and end > start:
        return stripped[start : end + 1]
    return stripped
