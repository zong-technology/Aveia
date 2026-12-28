"""Opt-in file and repository readers. Results stay separate from audit receipts."""

import base64
import json
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from urllib.error import URLError
from urllib.parse import quote
from urllib.request import HTTPRedirectHandler, Request, build_opener

from .clock import now
from .security import private_file


@dataclass
class ExecutionReceipt:
    tool: str
    params: dict
    ok: bool
    summary: str
    at: str = field(default_factory=now)
    retryable: bool = False
    truncated: bool = False

    @classmethod
    def failed(cls, tool, params, summary, error):
        # Retry only known transport interruptions. Scope, parse and HTTP errors are terminal.
        reason = error.reason if isinstance(error, URLError) else error
        return cls(tool, params, False, summary, retryable=isinstance(reason, (TimeoutError, ConnectionError)))

    def __post_init__(self):
        # Never retain the submitted values, even on failures or nested inputs.
        self.params = {key: "***" for key in self.params}

    def flags(self):
        return {name: True for name in ("retryable", "truncated") if getattr(self, name)}

    def as_dict(self):
        return {
            "tool": self.tool,
            "params": self.params.copy(),
            "ok": self.ok,
            "summary": self.summary,
            "at": self.at,
            **self.flags(),
        }


class ReadOnlyError(ValueError):
    pass


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        # The allowlist and any bearer credential apply only to the first URL.
        return None


def open_read_request(request, timeout=10):
    return build_opener(_NoRedirect()).open(request, timeout=timeout)


class LocalFileReadTool:
    name = "read_local_file"

    def __init__(self, root):
        self.root = Path(root).resolve()

    def _resolve(self, rel):
        if Path(rel).anchor:
            raise ReadOnlyError("relative path required")
        path = (self.root / rel).resolve()
        if not path.is_relative_to(self.root):
            raise ReadOnlyError("path escapes authorized directory")
        return path

    def read(self, rel, max_bytes=65536):
        return self._read(rel, max_bytes)[0]

    def _read(self, rel, max_bytes=65536):
        path = self._resolve(rel)
        if not path.is_file() or max_bytes < 0:
            raise ReadOnlyError("invalid file or size limit")
        with private_file(path).open("rb") as stream:
            data = stream.read(max_bytes)
            return data.decode("utf-8", "replace"), len(data) != os.fstat(stream.fileno()).st_size

    def list(self, rel="."):
        path = self._resolve(rel)
        if not path.is_dir():
            raise ReadOnlyError("not a directory")
        return sorted(e.name + ("/" if e.is_dir() else "") for e in path.iterdir())

    def execute(self, params):
        try:
            op = params.get("op", "read")
            truncated = False
            if op == "list":
                result = self.list(params.get("path", "."))
                summary = f"{len(result)} entries"
            elif op == "read":
                result, truncated = self._read(params["path"])
                summary = f"{len(result)} chars"
            else:
                raise ReadOnlyError("invalid operation")
            return result, ExecutionReceipt(self.name, params, True, summary, truncated=truncated)
        except (OSError, ValueError, TypeError, KeyError, RuntimeError) as exc:
            return None, ExecutionReceipt.failed(self.name, params, "本地读取失败", exc)


class GitHubReadTool:
    name = "read_github_file"

    def __init__(self, allowed_repos, token_provider=None, opener=None):
        self.allowed = set(allowed_repos)
        self.token_provider = token_provider or (lambda: None)
        self.opener = opener

    def read(self, repo, path):
        if repo not in self.allowed or not re.fullmatch(r"[\w-]+/[\w.-]+", repo) or repo.split("/")[1] in {".", ".."}:
            raise ReadOnlyError("repository not authorized")
        if path.startswith("/") or "\\" in path or ".." in path.split("/"):
            raise ReadOnlyError("path traversal rejected")
        url = f"https://api.github.com/repos/{repo}/contents/{quote(path)}"
        req = Request(url, method="GET", headers={"Accept": "application/vnd.github+json"})
        token = self.token_provider()
        if token:
            req.add_header("Authorization", f"Bearer {token}")
        limit = 2 * 1024 * 1024
        with (self.opener or open_read_request)(req) as resp:
            body = resp.read() if self.opener else resp.read(limit + 1)
        if len(body) > limit:
            raise ReadOnlyError("response too large")
        payload = json.loads(body)
        if isinstance(payload, list):
            return [e["name"] for e in payload]
        if payload.get("encoding", "base64") != "base64":
            raise ReadOnlyError("unsupported file encoding")
        return base64.b64decode("".join(payload["content"].split()), validate=True).decode("utf-8", "replace")

    def execute(self, params):
        try:
            result = self.read(params["repo"], params["path"])
            summary = f"{len(result)} chars" if isinstance(result, str) else f"{len(result)} entries"
            return result, ExecutionReceipt(self.name, params, True, summary)
        except Exception as exc:
            return None, ExecutionReceipt.failed(self.name, params, "仓库读取失败", exc)
