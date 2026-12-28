"""Offline stdio peer. Its trace contains only the names of received methods."""

import json
import os
import sys
import time
from pathlib import Path

mode, trace = sys.argv[1:]
protocol = "2025-11-25"


def receive(method, request_id=None):
    message = json.loads(sys.stdin.buffer.readline())
    assert message["jsonrpc"] == "2.0" and message["method"] == method
    if request_id is None:
        assert "id" not in message
    else:
        assert message["id"] == request_id
    with Path(trace).open("a", encoding="utf-8") as output:
        print(method, file=output)
    return message["params"]


def reply(request_id, result):
    msg = {"jsonrpc": "2.0", "id": request_id, "result": result}
    sys.stdout.buffer.write(json.dumps(msg, ensure_ascii=False).encode() + b"\n")
    sys.stdout.buffer.flush()


assert "ECO_TEST_PRIVATE" not in os.environ
hello = receive("initialize", 1)
assert hello["protocolVersion"] == protocol and hello["clientInfo"]["name"] == "eco" and hello["capabilities"] == {}
if mode == "hang":
    time.sleep(30)
if mode in ("garbage", "duplicate", "nonfinite", "oversized", "error", "truncated"):
    bad = {
        "garbage": "not JSON",
        "duplicate": '{"id":0,"id":1}',
        "nonfinite": '{"value":NaN}',
        "oversized": "x" * 70000,
        "error": '{"jsonrpc":"2.0","id":1,"error":{"code":-32602,"message":"sensitive details"}}',
        "truncated": "{}",
    }
    print(bad[mode], end="" if mode == "truncated" else "\n", flush=True)
    sys.exit()
reply(
    True if mode == "bool" else 1,
    {
        "protocolVersion": "other" if mode == "version" else protocol,
        "capabilities": {} if mode == "no-tools" else {"tools": {}},
        "serverInfo": {"name": "local-fixture", "version": "1"},
    },
)
receive("notifications/initialized")
receive("tools/list", 2)
schema = {"type": "object", "properties": {"item": {"type": "string"}}, "required": ["item"]}
if mode == "changed":
    schema["properties"]["item"]["type"] = "integer"
tool = {"name": "lookup", "inputSchema": None if mode == "invalid" else schema}
catalog = {"tools": [tool, {"name": "other", "inputSchema": {"type": "object"}}]}
if mode == "ambiguous":
    catalog["tools"].append(tool)
if mode == "page":
    catalog["nextCursor"] = "more"
reply(2, catalog)
request = receive("tools/call", 3)
assert request["name"] == "lookup"
data = {"greeting": "你好，ECO\n", "物品": "已登记"}
result = data[request["arguments"]["item"]]
print("sensitive details on stderr", file=sys.stderr)
reply(
    4 if mode == "wrong-id" else 3,
    {
        "isError": mode == "tool-error",
        "content": [{"type": "image" if mode == "image" else "text", "text": result}],
    },
)
if mode == "ignore-eof":
    time.sleep(30)
assert sys.stdin.buffer.read() == b""
