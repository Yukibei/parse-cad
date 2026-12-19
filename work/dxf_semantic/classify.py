from __future__ import annotations

import re


DEVICE_RE = re.compile(r"^(?:TB\d+(?:-\d+)?|XSP\d+|SHTK\d+|CIBMK\d+|CIWPMK\d+|AHeK|FDRR)$", re.IGNORECASE)
TERMINAL_RE = re.compile(r"^TB(?P<block>\d+)(?:-(?P<pin>\d+))?$", re.IGNORECASE)
CONNECTOR_RE = re.compile(r"^XSP\d+$", re.IGNORECASE)
WIRE_RE = re.compile(r"^(?:[UVW][A-Z]?\d+[A-Z0-9]*|[A-Z]{1,3}\d{1,4}[A-Z0-9]*|\d{3,4}[A-Z0-9]*)$")
PIN_RE = re.compile(r"^(?:\d{1,2}|A\d)$", re.IGNORECASE)


def normalize_token(value: str) -> str:
    return value.strip().replace(" ", "")


def is_device_token(value: str) -> bool:
    return bool(DEVICE_RE.match(normalize_token(value)))


def is_terminal_token(value: str) -> bool:
    return bool(TERMINAL_RE.match(normalize_token(value)))


def is_wire_token(value: str) -> bool:
    token = normalize_token(value)
    if not token or is_device_token(token):
        return False
    if token.startswith(("EN50264", "SD-", "C$")):
        return False
    if PIN_RE.match(token):
        return False
    return bool(WIRE_RE.match(token))


def component_kind(token: str) -> str:
    value = normalize_token(token).upper()
    if value.startswith("TB") and "-" in value:
        return "端子位"
    if value.startswith("TB"):
        return "端子排"
    if value.startswith("XSP"):
        return "连接器"
    if value.startswith("SHTK"):
        return "器件符号单元"
    if value.startswith(("CIBMK", "CIWPMK")):
        return "断路/开关类器件"
    if value == "AHEK":
        return "加热/功能器件"
    if value == "FDRR":
        return "功能继电/器件"
    return "器件候选"


def object_scope(token: str) -> str:
    kind = component_kind(token)
    if kind == "端子位":
        return "端子连接点"
    if kind == "端子排":
        return "端子排对象"
    if kind == "连接器":
        return "连接器对象"
    return "器件对象候选"


def bom_scope(token: str) -> str:
    kind = component_kind(token)
    if kind == "端子位":
        return "不直接入BOM"
    if kind == "端子排":
        return "BOM候选-需端子排规格"
    if kind == "连接器":
        return "BOM候选-需型号映射"
    return "BOM候选-需物料库映射"


def terminal_parts(token: str) -> tuple[str, str]:
    match = TERMINAL_RE.match(normalize_token(token))
    if not match:
        return token, ""
    block = f"TB{match.group('block')}"
    return block, match.group("pin") or ""
