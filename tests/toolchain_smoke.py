"""python -m tests.toolchain_smoke — disposable local file, HTTP and stdio sources."""

import json
import os
import sys
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from unittest.mock import patch

from eco.mcp import StdioMCP
from eco.store import Store
from eco.tools import ToolRegistry


def main(root):
    requests = []

    class Page(BaseHTTPRequestHandler):
        def do_GET(self):
            requests.append(self.path)
            self.send_response(200)
            self.end_headers()
            self.wfile.write("<p>已登记</p>".encode())
            if self.path == "/partial":
                self.wfile.write(b" " * (512 * 1024))

        def log_message(self, *args):
            pass

    files = root / "files"
    files.mkdir()
    (files / "status.txt").write_text("已登记", encoding="utf-8")
    store = Store(root / "data")
    trace = root / "methods"
    server = Path(__file__).resolve().parent / "fixtures" / "mcp_server.py"
    peer = StdioMCP([sys.executable, "-I", str(server), "ok", str(trace)], {"lookup": ["item"]})
    chain = ToolRegistry(local_root=files, allowed_domains={"127.0.0.1"}, plan_store=store, mcp=peer).toolchain

    with HTTPServer(("127.0.0.1", 0), Page) as http:
        url = f"http://127.0.0.1:{http.server_port}"
        thread = Thread(target=http.serve_forever, args=(0.01,), daemon=True)
        thread.start()
        try:
            proposal = chain.propose(
                [
                    {"name": "peer", "tool": "mcp:lookup", "args": {"item": "物品"}, "expect": {"same_as": "web"}},
                    {
                        "name": "web",
                        "tool": "read_web_page",
                        "args": {"url": url + "/status"},
                        "expect": {"same_as": "file"},
                    },
                    {
                        "name": "file",
                        "tool": "read_local_file",
                        "args": {"path": "status.txt"},
                        "expect": {"equals": "已登记"},
                    },
                ]
            )
            assert not requests and not trace.exists()
            grants = {
                "file": ("read_local_file", {"path": "status.txt"}),
                "web": ("read_web_page", {"url": url + "/status"}),
                "peer": ("mcp:lookup", {"item": "物品"}),
            }

            def approve(pid, step, attempt):
                return pid == proposal["plan_id"] and attempt == 1 and grants.get(step.name) == (step.tool, step.args)

            done = chain.confirm(proposal["plan_id"], authorize=approve, max_retries=0)
            assert done["verified"] and done.pop("results") == {"file": "已登记", "web": "已登记", "peer": "已登记"}
            assert len({step["evidence"]["sha256"] for step in done["steps"]}) == 1
            second = chain.propose(
                [
                    {
                        "name": "cut",
                        "tool": "read_web_page",
                        "args": {"url": url + "/partial"},
                        "expect": {"equals": "已登记"},
                    },
                ]
            )
            refused = chain.confirm(
                second["plan_id"],
                authorize=lambda pid, step, attempt: pid == second["plan_id"]
                and step.tool == "read_web_page"
                and step.args == {"url": url + "/partial"},
            )
            assert refused["state"] == "verify_failed" and not refused["results"]
        finally:
            http.shutdown()
            thread.join()
    assert requests == ["/status", "/partial"]
    methods = trace.read_text(encoding="utf-8").splitlines()
    assert methods == ["initialize", "notifications/initialized", "tools/list", "tools/call"]
    persisted = Store(store.directory).rows("SELECT * FROM audit ORDER BY id")
    assert [e["event"] for e in persisted if e["proposal_id"] == done["plan_id"]][-1] == "tool.plan.delivered"
    assert all(value not in str(persisted) for value in ("status.txt", "127.0.0.1", "物品", "已登记", "lookup"))
    print(
        json.dumps(
            {"report": done, "truncated": refused, "requests": requests, "rpc": methods, "audit": persisted},
            indent=2,
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    with TemporaryDirectory() as tmp, patch.dict(os.environ, ECO_KEY_DIR=str(Path(tmp) / "keys")):
        main(Path(tmp))
