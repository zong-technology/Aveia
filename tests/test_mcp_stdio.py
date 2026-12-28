"""Real child process and pipe tests. No third-party server, credentials or network."""

import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from eco.mcp import StdioMCP
from eco.store import Store
from eco.tools import ToolRegistry

SERVER = Path(__file__).resolve().parent / "fixtures" / "mcp_server.py"
HANDSHAKE = ["initialize", "notifications/initialized", "tools/list"]
LOOKUP = {"name": "copy", "tool": "mcp:lookup", "args": {"item": "greeting"}, "expect": {"equals": "你好，ECO\n"}}


def allow(*args):
    return True


class StdioTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.trace = self.root / "trace"
        self.enterContext(patch.dict(os.environ, ECO_KEY_DIR=str(self.root / "keys"), ECO_TEST_PRIVATE="marker"))

    def client(self, mode="ok", timeout=5):
        return StdioMCP(
            [sys.executable, "-I", str(SERVER), mode, str(self.trace)], {"lookup": ["item"]}, timeout=timeout
        )

    def registry(self, mode="ok"):
        self.store = Store(self.root / "data")
        return ToolRegistry(local_root=self.root / "files", plan_store=self.store, mcp=self.client(mode))

    def methods(self):
        return self.trace.read_text(encoding="utf-8").splitlines()

    def test_true_stdio_roundtrip_cross_checks_a_real_file_before_delivery(self):
        registry = self.registry()
        files = self.root / "files"
        files.mkdir()
        (files / "source.txt").write_bytes("你好，ECO\n".encode())
        plan = registry.toolchain.propose(
            [
                {**LOOKUP, "expect": {"same_as": "file"}},
                {
                    "name": "file",
                    "tool": "read_local_file",
                    "args": {"path": "source.txt"},
                    "expect": {"contains": "ECO"},
                },
            ]
        )
        self.assertFalse(self.trace.exists())
        approved = Mock(return_value=True)
        report = registry.toolchain.confirm(plan["plan_id"], authorize=approved)
        self.assertEqual(report["state"], "delivered")
        self.assertEqual(report["results"]["copy"], "你好，ECO\n")
        self.assertEqual(self.methods(), [*HANDSHAKE, "tools/call"])
        self.assertEqual([call.args[1].name for call in approved.call_args_list], ["file", "copy", "copy"])
        events = self.store.rows("SELECT event FROM audit WHERE proposal_id=? ORDER BY id", (plan["plan_id"],))
        self.assertEqual(
            [e["event"] for e in events][-4:],
            [
                "tool.plan.2.mcp.1.launch_authorized",
                "tool.plan.2.mcp.1.call_authorized",
                "tool.plan.2.mcp.1.verified",
                "tool.plan.delivered",
            ],
        )
        for sensitive in ("lookup", "greeting", "你好", "source.txt", "sensitive details"):
            self.assertNotIn(sensitive, str(events))
        self.assertNotIn("mcp:lookup", registry.names())

    def test_host_configuration_is_mandatory_and_cannot_be_supplied_by_step(self):
        for command in ([], "echo", ["relative"], [str(self.root / "run.cmd")]):
            with self.assertRaises(ValueError):
                StdioMCP(command, {})
        chain = self.registry().toolchain
        for item in (
            {"command": ["other"]},
            {"tool": "mcp:other"},
            {"args": {"item": "a", "command": "b"}},
            {"args": {"item": {"key": "v"}}},
            {"tool": "mcp:lookup\n"},
        ):
            self.assertFalse(chain.propose([{**LOOKUP, **item}])["ok"])
        self.assertFalse(self.trace.exists())

    def test_denied_or_credential_bearing_arguments_do_not_start_a_process(self):
        client = self.client()
        with self.assertRaises(PermissionError):
            client.call("lookup", {}, permit=lambda phase: 1)
        with self.assertRaises(ValueError):
            client.call("lookup", {"item": "%E7%9F%AD"}, permit=allow, credentials={"短"})
        chain = self.registry().toolchain
        pid = chain.propose([LOOKUP])["plan_id"]
        self.assertEqual(chain.confirm(pid)["state"], "denied")
        self.assertFalse(self.trace.exists())

    def test_revoked_after_discovery_sends_no_arguments(self):
        registry = self.registry()
        pid = registry.toolchain.propose([LOOKUP])["plan_id"]

        def authorize(plan_id, step, attempt):
            if self.trace.exists():
                registry.revoke_all()
            return True

        report = registry.toolchain.confirm(pid, authorize=authorize)
        self.assertEqual(report["state"], "revoked")
        self.assertEqual(self.methods(), HANDSHAKE)
        self.assertFalse(registry.toolchain.confirm(pid, authorize=allow)["ok"])

    def test_credentials_refreshed_after_discovery_prevent_call(self):
        chain = self.registry().toolchain
        pid = chain.propose([LOOKUP])["plan_id"]

        def authorize(plan_id, step, attempt):
            if self.trace.exists():
                self.store.save_provider("test", {}, "greeting", False)
            return True

        report = chain.confirm(pid, authorize=authorize)
        self.assertEqual(report["state"], "blocked_credential")
        self.assertEqual(self.methods(), HANDSHAKE)

    def test_mcp_tool_error_is_never_retried_or_returned(self):
        chain = self.registry("tool-error").toolchain
        pid = chain.propose([LOOKUP])["plan_id"]
        report = chain.confirm(pid, authorize=allow, max_retries=2)
        self.assertEqual(report["state"], "failed")
        self.assertEqual(report["results"], {})
        self.assertNotIn("你好", str(report))
        self.assertNotIn("sensitive", str(report))
        self.assertEqual(self.methods(), [*HANDSHAKE, "tools/call"])

    def test_bad_frames_version_and_catalog_stop_before_call(self):
        for mode in (
            "version",
            "no-tools",
            "bool",
            "garbage",
            "duplicate",
            "nonfinite",
            "oversized",
            "truncated",
            "error",
            "changed",
            "invalid",
            "ambiguous",
            "page",
        ):
            with self.subTest(mode=mode), self.assertRaises(ValueError) as raised:
                self.client(mode).call("lookup", {"item": "greeting"}, permit=allow)
            self.assertNotIn("sensitive", str(raised.exception))
        self.assertNotIn("tools/call", self.methods())

    def test_oversized_argument_is_never_sent(self):
        with self.assertRaises(ValueError):
            self.client().call("lookup", {"item": "a" * 65536}, permit=allow)
        self.assertEqual(self.methods(), HANDSHAKE)

    def test_wrong_request_id_or_non_text_is_not_evidence(self):
        for mode in ("wrong-id", "image"):
            with self.subTest(mode=mode), self.assertRaises(ValueError):
                self.client(mode).call("lookup", {"item": "greeting"}, permit=allow)

    def test_unresponsive_server_has_a_deadline_and_is_reaped(self):
        start = time.monotonic()
        with self.assertRaises(TimeoutError):
            self.client("hang", timeout=0.5).call("lookup", {"item": "greeting"}, permit=allow)
        self.assertLess(time.monotonic() - start, 5)

    def test_unicode_request_and_forced_shutdown_after_completed_call(self):
        start = time.monotonic()
        result = self.client("ignore-eof").call("lookup", {"item": "物品"}, permit=allow)
        self.assertEqual(result, "已登记")
        self.assertLess(time.monotonic() - start, 5)
