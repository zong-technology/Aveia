"""Browser read-only tool (E226): domain allowlist, GET text extraction."""

import html
import re
import urllib.request
from urllib.parse import unquote, urlparse

from .readonly_tools import ExecutionReceipt, ReadOnlyError, open_read_request

BLOCKED_SUFFIXES = (".exe", ".zip", ".msi", ".dmg", ".bin", ".sh", ".bat", ".ps1", ".js")


class BrowserReadTool:
    name = "read_web_page"

    def __init__(self, allowed_domains, fetcher=None, timeout=10, max_chars=20000):
        self.allowed = {d.lower() for d in allowed_domains}
        self.fetcher = fetcher
        self.timeout = timeout
        self.max_chars = max_chars

    def _fetch(self, url):
        if self.fetcher is not None:
            return self.fetcher(url, self.timeout), False
        req = urllib.request.Request(url, method="GET", headers={"User-Agent": "ECO-readonly"})
        with open_read_request(req, timeout=self.timeout) as resp:
            limit = 512 * 1024
            data = resp.read(limit + 1)
            return data[:limit].decode("utf-8", "replace"), len(data) > limit

    @staticmethod
    def extract_text(page):
        page = re.sub(r"(?is)<(script|style).*?</\1>", " ", page)
        text = re.sub(r"(?s)<[^>]+>", " ", page)
        return re.sub(r"\s+", " ", html.unescape(text)).strip()

    def execute(self, url):
        try:
            parsed = urlparse(url)
            if (
                parsed.scheme not in ("http", "https")
                or not parsed.hostname
                or parsed.username is not None
                or "\\" in url
                or any(char.isspace() or ord(char) < 32 for char in url)
            ):
                raise ReadOnlyError("only http/https GET allowed")
            host = (parsed.hostname or "").lower()
            if host not in self.allowed and not any(host.endswith("." + d) for d in self.allowed):
                raise ReadOnlyError(f"domain not allowlisted: {host}")
            if unquote(parsed.path).lower().endswith(BLOCKED_SUFFIXES):
                raise ReadOnlyError("script/download blocked")
            page, truncated = self._fetch(url)
            extracted = self.extract_text(page)
            text = extracted[: self.max_chars]
            return text, ExecutionReceipt(
                self.name, {"url": url}, True, f"{len(text)} chars", truncated=truncated or text != extracted
            )
        except Exception as exc:
            return None, ExecutionReceipt.failed(self.name, {"url": url}, "网页读取失败", exc)
