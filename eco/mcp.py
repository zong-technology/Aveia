"""Minimal synchronous MCP stdio client for locally reviewed read-only tools."""

import json
import os
import re
import subprocess
from pathlib import Path
from threading import Event, Timer
from urllib.parse import unquote

from . import VERSION

PROTOCOL = "2025-11-25"
MAX_LINE = 64 * 1024


def _object(pairs):
    data = dict(pairs)
    if len(data) != len(pairs):
        raise ValueError("duplicate field")
    return data


def _invalid_number(_):
    raise ValueError("non-finite JSON number")


def _send(server, method, params, request_id=None):
    message = {"jsonrpc": "2.0", "method": method, "params": params}
    if request_id is not None:
        message["id"] = request_id
    line = json.dumps(message, ensure_ascii=False).encode("utf-8") + b"\n"
    if len(line) > MAX_LINE:
        raise ValueError("oversized request")
    server.stdin.write(line)
    server.stdin.flush()


def _request(server, request_id, method, params):
    _send(server, method, params, request_id)
    line = server.stdout.readline(MAX_LINE + 1)
    if len(line) > MAX_LINE or not line.endswith(b"\n"):
        raise ValueError("invalid frame")
    try:
        response = json.loads(line.decode("utf-8"), object_pairs_hook=_object, parse_constant=_invalid_number)
    except (ValueError, RecursionError):
        raise ValueError("invalid JSON") from None
    if (
        not isinstance(response, dict)
        or response.get("jsonrpc") != "2.0"
        or type(response.get("id")) is not int
        or response["id"] != request_id
        or "method" in response
        or "error" in response
        or not isinstance(response.get("result"), dict)
    ):
        raise ValueError("invalid or failed response")
    return response["result"]


def _discover(server, name, fields):
    hello = _request(
        server,
        1,
        "initialize",
        {
            "protocolVersion": PROTOCOL,
            "capabilities": {},
            "clientInfo": {"name": "eco", "version": VERSION},
        },
    )
    info, caps = hello.get("serverInfo"), hello.get("capabilities")
    if (
        hello.get("protocolVersion") != PROTOCOL
        or not isinstance(info, dict)
        or not all(isinstance(info.get(k), str) and info[k] for k in ("name", "version"))
        or not isinstance(caps, dict)
        or not isinstance(caps.get("tools"), dict)
    ):
        raise ValueError("incompatible server")
    _send(server, "notifications/initialized", {})
    catalog = _request(server, 2, "tools/list", {})
    tools = catalog.get("tools")
    if not isinstance(tools, list) or "nextCursor" in catalog or not all(isinstance(t, dict) for t in tools):
        raise ValueError("invalid or paginated catalog")
    matches = [t for t in tools if t.get("name") == name]
    if len(matches) != 1:
        raise ValueError("missing or ambiguous tool")
    schema = matches[0].get("inputSchema")
    if not isinstance(schema, dict) or schema.get("type") != "object":
        raise ValueError("unsupported schema")
    props, required = schema.get("properties", {}), schema.get("required", [])
    if (
        not isinstance(props, dict)
        or props.keys() != fields
        or not isinstance(required, list)
        or not all(isinstance(k, str) and k in fields for k in required)
        or not all(isinstance(p, dict) and p.get("type") == "string" for p in props.values())
    ):
        raise ValueError("tool signature changed")


class StdioMCP:
    """One process per call. Command and exact flat string fields come only from the host."""

    def __init__(self, command, read_tools, *, timeout=5):
        if (
            not isinstance(command, (list, tuple))
            or not command
            or not Path(command[0]).is_absolute()
            or Path(command[0]).suffix.lower() in {".cmd", ".bat"}
            or not 0 < timeout <= 60
        ):
            raise ValueError("invalid server configuration")
        self._command = tuple(command)
        self._tools = {name: frozenset(fields) for name, fields in read_tools.items()}
        self._timeout = timeout

    def validate(self, name, arguments, credentials=()):
        if (
            not re.fullmatch(r"[\w.-]+", name, re.ASCII)
            or not isinstance(arguments, dict)
            or self._tools.get(name) != arguments.keys()
            or not all(isinstance(v, str) for v in arguments.values())
        ):
            raise ValueError("unapproved tool or arguments")
        strings = [name, *arguments, *arguments.values()]
        if any(secret and (secret in value or secret in unquote(value)) for secret in credentials for value in strings):
            raise ValueError("credential in call")

    def call(self, name, arguments, *, permit, credentials=()):
        arguments = dict(arguments)
        if permit("launch") is not True:
            raise PermissionError
        self.validate(name, arguments, credentials)
        # Never inherit provider keys, proxy settings, or a model-supplied command.
        env = {"SystemRoot": os.environ["SystemRoot"]} if os.name == "nt" else {}
        with subprocess.Popen(
            self._command,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            env=env,
        ) as server:
            expired = Event()

            def expire():
                expired.set()
                server.kill()

            timer = Timer(self._timeout, expire)
            timer.start()
            try:
                _discover(server, name, self._tools[name])
                if permit("call") is not True:
                    raise PermissionError
                self.validate(name, arguments, credentials)
                result = _request(server, 3, "tools/call", {"name": name, "arguments": arguments})
                content = result.get("content")
                if (
                    result.get("isError", False) is not False
                    or not isinstance(content, list)
                    or len(content) != 1
                    or not isinstance(content[0], dict)
                    or content[0].get("type") != "text"
                    or not isinstance(content[0].get("text"), str)
                ):
                    raise ValueError("expected a successful text result")
                return content[0]["text"]
            finally:
                try:
                    server.stdin.close()
                    try:
                        server.wait(timeout=0.2)
                    except subprocess.TimeoutExpired:
                        server.kill()
                finally:
                    timer.cancel()
                    timer.join()
                if expired.is_set():
                    raise TimeoutError("MCP deadline exceeded")
