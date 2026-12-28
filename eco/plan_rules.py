"""Closed Chinese grammar for local, read-only file checks. No tool or path inference."""

import re
from pathlib import PureWindowsPath

from .settings import MAX_CHECKS
from .tools import READ_LOCAL_FILE

_QUOTED = r'(?:「[^「」]{1,256}」|“[^“”]{1,256}”|"[^"]{1,256}")'
_START = re.compile(r"请?(?:帮我)?\s*+先?")
_CLAUSE = re.compile(
    rf"\s*(?:检查|核对|确认)\s*+(?:文件\s*)?(?P<file>{_QUOTED})\s*+(?:的内容\s*+)?(?:是否\s*)?"
    rf"(?:(?P<check>包含|等于)\s*(?P<value>{_QUOTED})"
    r"|(?:与|和)上一份一致|(?:的\s*)?(?i:SHA)-?256\s*(?:为|是)\s*(?P<digest>[0-9a-fA-F]{64}))"
)
_NEXT = re.compile(r"\s*(?:[，,；;]\s*(?:然后|再)?|然后|再)")
_END = re.compile(r"\s*+[。！？?]?\s*")


def valid_filename(name):
    return bool(
        re.fullmatch(r"[\w-][\w .-]{0,100}\.(?ai:txt|md|csv|json|log)", name)
        and not PureWindowsPath(name).is_reserved()
    )


def parse_checks(text):
    """Consume entire clauses, including quoted punctuation. Never accept a valid prefix alone."""
    if not text.isprintable():
        raise ValueError("请使用单行可见文字")
    steps = []
    pos = _START.match(text).end()
    while True:
        clause = _CLAUSE.match(text, pos)
        if not clause or len(steps) >= MAX_CHECKS:
            raise ValueError(f"请按示例描述 1 至 {MAX_CHECKS} 项文件核验，文件名和查找内容需加引号")
        filename = clause["file"][1:-1]
        if not valid_filename(filename):
            raise ValueError("仅支持专用目录内的 txt、md、csv、json 或 log 文件名")
        if clause["check"]:
            value = clause["value"][1:-1]
            if not value.strip():
                raise ValueError("核验内容不可为空白")
            expect = {"contains" if clause["check"] == "包含" else "equals": value}
        elif clause["digest"]:
            expect = {"sha256": clause["digest"].lower()}
        elif steps:
            expect = {"same_as": steps[-1]["name"]}
        else:
            raise ValueError("请先指定上一份文件及核验条件")
        steps.append({
            "name": f"step{len(steps) + 1}",
            "tool": READ_LOCAL_FILE,
            "args": {"op": "read", "path": filename},
            "expect": expect,
            "deps": [steps[-1]["name"]] if steps else [],
        })
        if _END.fullmatch(text, clause.end()):
            return steps
        separator = _NEXT.match(text, clause.end())
        if not separator:
            raise ValueError("未能解析完整指令，请用“，再”连接核验步骤")
        pos = separator.end()
