import json
import tempfile
import unittest
from pathlib import Path

from eco.models import FunctionCall
from eco.task_loop import SimulatedDeskBoxEndpoint
from eco.tools import ToolRegistry


def call(name, **kw):
    return FunctionCall(name=name, arguments=json.dumps(kw))


def reg(tmp):
    Path(tmp, "a.txt").write_text("hello", encoding="utf-8")
    return ToolRegistry(
        local_root=tmp,
        allowed_domains={"example.com"},
        deskbox_endpoint=SimulatedDeskBoxEndpoint(),
        browser_fetcher=lambda url, timeout: "<p>page text</p>",
    )


class ToolRegistryWiringTests(unittest.TestCase):
    def test_registry_visible(self):
        with tempfile.TemporaryDirectory() as tmp:
            names = reg(tmp).names()
            self.assertIn("create_local_task", names)
            self.assertIn("read_local_file", names)
            self.assertIn("read_web_page", names)
            self.assertNotIn("read_github_file", names)

    def test_readonly_callable_and_browser(self):
        with tempfile.TemporaryDirectory() as tmp:
            r = reg(tmp)
            out = r.dispatch(call("read_local_file", path="a.txt"))
            self.assertTrue(out["ok"])
            self.assertEqual(out["state"], "succeeded")
            self.assertEqual(out["result"], "hello")
            out = r.dispatch(call("read_web_page", url="https://example.com/x"))
            self.assertTrue(out["ok"])
            self.assertIn("page text", out["result"])
            out = r.dispatch(call("read_web_page", url="https://evil.test/x"))
            self.assertFalse(out["ok"])

    def test_write_proposal_only_and_unknown(self):
        with tempfile.TemporaryDirectory() as tmp:
            r = reg(tmp)
            out = r.dispatch(call("create_local_task", title="t"))
            self.assertIn(out["state"], ("awaiting_confirmation", "rejected"))
            out = r.dispatch(call("delete_file", path="a.txt"))
            self.assertFalse(out["ok"])
            self.assertEqual(out["state"], "proposal_required")
            self.assertTrue(Path(tmp, "a.txt").exists())

    def test_unauthorized_denied(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = reg(tmp).dispatch(call("read_local_file", path="a.txt"), authorized=False)
            self.assertFalse(out["ok"])
            self.assertEqual(out["state"], "denied")

    def test_deskbox_two_step(self):
        with tempfile.TemporaryDirectory() as tmp:
            r = reg(tmp)
            out = r.propose_deskbox("open_project", {"id": "p1"})
            self.assertEqual(out["state"], "awaiting_confirmation")
            self.assertEqual(r.deskbox.endpoint.executed, [])
            out = r.confirm_deskbox(out["result"]["proposal_id"])
            self.assertTrue(out["ok"])
            self.assertEqual(out["state"], "succeeded")
            self.assertEqual(r.deskbox.endpoint.executed, [("open_project", {"id": "p1"})])
