"""Integration boundaries between the local task flow and the optional registry."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

from eco.autonomy import AutonomyPlanner
from eco.dispatch import filter_context
from eco.models import FunctionCall, InvalidToolCall
from eco.privacy import Privacy
from eco.readonly_tools import GitHubReadTool, LocalFileReadTool, ReadOnlyError
from eco.screen_tools import AppAction
from eco.task_loop import SimulatedDeskBoxEndpoint, Step, TaskLoop
from eco.tools import CREATE_TASK, CREATE_TASK_SPEC, ToolRegistry, validate_task_call


def call(name, **args):
    return FunctionCall(name, json.dumps(args))


class ToolAlignmentTests(unittest.TestCase):
    def test_task_uses_same_schema_and_all_provider_credentials(self):
        registry = ToolRegistry()
        self.assertEqual(registry.specs(), [CREATE_TASK_SPEC])
        secrets = {"短码", "synthetic-other-provider"}
        task = call(CREATE_TASK, title="交接", remind_at="2026-12-30T10:00:00+08:00")
        result = registry.dispatch(task, credentials=secrets)
        self.assertEqual(result["state"], "awaiting_confirmation")
        self.assertEqual(result["result"], validate_task_call(task, secrets))
        for secret in secrets:
            for field in ("title", "notes"):
                args = {"title": "交接", field: "prefix" + secret}
                blocked = call(CREATE_TASK, **args)
                with self.assertRaises(InvalidToolCall):
                    validate_task_call(blocked, secrets)
                receipt = registry.dispatch(blocked, credentials=secrets)
                self.assertEqual(receipt["state"], "rejected")
                self.assertNotIn(secret, str(receipt))

    def test_registry_schema_isolated_from_chat(self):
        schema = ToolRegistry().specs()[0]["function"]["parameters"]
        self.assertIsNot(schema, CREATE_TASK_SPEC["function"]["parameters"])
        with self.assertRaises(InvalidToolCall):
            validate_task_call(call("read_local_file", path="a.txt"), set())

    def test_credential_filter_covers_every_read_tool_before_io(self):
        fetch = Mock(return_value="page")
        opener = Mock(side_effect=AssertionError("unexpected request"))
        with tempfile.TemporaryDirectory() as root:
            registry = ToolRegistry(
                local_root=root,
                allowed_domains={"example.org"},
                allowed_repos={"owner/repo"},
                browser_fetcher=fetch,
                github_opener=opener,
            )
            for request in (
                call("read_local_file", path="短码.txt"),
                call("read_github_file", repo="owner/repo", path="短码.txt"),
                call("read_web_page", url="https://example.org/短码"),
                call("read_web_page", url="https://example.org/%E7%9F%AD%E7%A0%81"),
            ):
                with self.subTest(tool=request.name):
                    receipt = registry.dispatch(request, credentials={"短码"})
                    self.assertEqual(receipt["state"], "rejected")
                    self.assertNotIn("短码", str(receipt))
            fetch.assert_not_called()
            opener.assert_not_called()

    def test_read_arguments_match_declared_types_and_enum(self):
        fetch = Mock(return_value="text")
        with tempfile.TemporaryDirectory() as root:
            registry = ToolRegistry(local_root=root, allowed_domains={"example.org"}, browser_fetcher=fetch)
            for request in (
                call("read_local_file", path=".", op="write"),
                call("read_local_file", path=["file"]),
                call("read_local_file", path=""),
                call("read_web_page", url="https://example.org/", extra=True),
                FunctionCall("read_web_page", "[]"),
                FunctionCall("read_web_page", "{"),
            ):
                with self.subTest(request=request):
                    self.assertEqual(registry.dispatch(request)["state"], "rejected")
            fetch.assert_not_called()

    def test_local_reads_respect_authorized_root_and_byte_limit(self):
        with tempfile.TemporaryDirectory() as root:
            file = Path(root, "example.txt")
            file.write_bytes(b"abcdef")
            tool = LocalFileReadTool(root)
            self.assertEqual(tool.read("example.txt", 2), "ab")
            self.assertEqual(tool.execute({"op": "list", "path": "."})[0], ["example.txt"])
            with self.assertRaises(ReadOnlyError):
                tool.list("example.txt")
            with self.assertRaises(ReadOnlyError):
                tool.read(str(file))
            with self.assertRaises(ReadOnlyError):
                tool.read(".")

    def test_failed_read_receipt_does_not_retain_credentials_or_exception_text(self):
        marker = "synthetic-private-value"
        opener = Mock(side_effect=OSError(marker))
        tool = GitHubReadTool({"owner/repo"}, opener=opener)
        result, receipt = tool.execute({"repo": "owner/repo", "path": marker, "config": {"token": marker}})
        self.assertIsNone(result)
        self.assertFalse(receipt.ok)
        self.assertNotIn(marker, str(receipt))
        self.assertNotIn(marker, str(receipt.as_dict()))
        with self.assertRaises(ReadOnlyError):
            tool.read("owner/repo", "../a")

    def test_shared_privacy_filter_and_pause(self):
        items = ["public", "验证码 1234", "Bearer synthetic", "private note", "token=synthetic"]
        self.assertEqual(filter_context(items), ["public"])
        self.assertEqual(Privacy().context(items), ["public"])
        r = ToolRegistry()
        r.privacy.pause()
        self.assertFalse(r.privacy_dispatch("read_file", items)["ok"])

    def test_revocation_also_invalidates_pending_plans_frames_and_deskbox(self):
        endpoint = SimulatedDeskBoxEndpoint()
        registry = ToolRegistry(deskbox_endpoint=endpoint)
        registry.screen_gate.consent = True
        proposal = registry.propose_deskbox("read", {})["result"]["proposal_id"]
        plan = registry.propose_plan([{"name": "a", "action": "read"}])["result"]["plan_id"]
        executor = Mock()
        action = registry.propose_action("open", "a", executor)["result"]["action_id"]
        registry.revoke_all()
        for receipt in (
            registry.capture_frame(b"test"),
            registry.confirm_plan(plan, executor),
            registry.confirm_deskbox(proposal),
            registry.confirm_action(action),
            registry.dispatch(call(CREATE_TASK, title="a")),
            registry.propose_deskbox("read", {}),
            registry.sync_clients_chain("id", "item"),
            registry.privacy_dispatch("read_file", ["hello"]),
        ):
            self.assertFalse(receipt["ok"], receipt)
        executor.assert_not_called()
        self.assertEqual(endpoint.executed, [])

    def test_deskbox_confirmation_uses_snapshot_and_no_double_execution(self):
        endpoint = SimulatedDeskBoxEndpoint()
        registry = ToolRegistry(deskbox_endpoint=endpoint)
        params = {"selection": ["requested"]}
        pid = registry.propose_deskbox("lookup", params)["result"]["proposal_id"]
        params["selection"].append("later")
        self.assertTrue(registry.confirm_deskbox(pid)["ok"])
        self.assertFalse(registry.confirm_deskbox(pid)["ok"])
        self.assertEqual(endpoint.executed, [("lookup", {"selection": ["requested"]})])
        self.assertFalse(ToolRegistry().confirm_deskbox(pid)["ok"])

    def test_plan_snapshot_dependency_order_and_report_isolation(self):
        registry = ToolRegistry()
        steps = [{"name": "z", "action": "read"}, {"name": "a", "action": "read", "deps": ["z"]}]
        pid = registry.propose_plan(steps)["result"]["plan_id"]
        steps[0]["action"] = "delete"
        results = registry.confirm_plan(pid, lambda s, attempt: s["action"])["result"]["results"]
        self.assertEqual(results, {"z": "read", "a": "read"})
        self.assertEqual(AutonomyPlanner().topo({"a": ["z"], "z": []}), ["z", "a"])
        new = registry.propose_plan([{"name": "other", "action": "read"}])["result"]["plan_id"]
        report = registry.confirm_plan(new, lambda s, attempt: True)["result"]["report"]
        self.assertEqual([step["step"] for step in report["steps"]], ["other"])

    def test_blocked_or_failed_dependency_never_reports_success_or_runs_dependents(self):
        for action in ("delete", "read"):
            with self.subTest(action=action):
                registry = ToolRegistry()
                steps = [
                    {"name": "a", "action": action, "confirmed": True},
                    {"name": "b", "action": "read", "deps": ["a"]},
                ]
                pid = registry.propose_plan(steps)["result"]["plan_id"]
                executor = Mock(side_effect=RuntimeError("synthetic"))
                done = registry.confirm_plan(pid, executor)
                self.assertFalse(done["ok"])
                self.assertEqual(executor.call_count, 0 if action == "delete" else 2)
                self.assertFalse(registry.confirm_plan(pid, executor)["ok"])

    def test_cancelled_or_executed_actions_stay_terminal(self):
        executor = Mock(return_value="ok")
        action = AppAction("open", "item", executor)
        self.assertTrue(action.cancel())
        action.confirm()
        with self.assertRaises(PermissionError):
            action.execute()
        self.assertFalse(action.undo())
        action = AppAction("open", "item", executor)
        action.confirm()
        action.execute()
        self.assertFalse(action.cancel())
        action.confirm()
        with self.assertRaises(PermissionError):
            action.execute()
        executor.assert_called_once()

    def test_chain_does_not_accept_unrelated_plan_or_run_after_denied_action(self):
        registry = ToolRegistry()
        action = Mock(return_value="done")
        execute = Mock(return_value="ok")
        steps = [{"name": "a", "action": "read"}]
        ids = registry.plan_action_chain(steps, "delete", "file", action, execute)["result"]
        other = registry.propose_plan(steps)["result"]["plan_id"]
        self.assertFalse(registry.confirm_plan_action_chain(other, ids["action_id"], execute)["ok"])
        action.assert_not_called()
        registry.actions.paused = True
        self.assertFalse(registry.confirm_plan_action_chain(ids["plan_id"], ids["action_id"], execute)["ok"])
        execute.assert_not_called()

    def test_loop_resumes_without_repeating_completed_work(self):
        loop = TaskLoop([])
        first = Mock(side_effect=loop.pause)
        second = Mock(return_value="done")
        loop.steps = [Step("one", first), Step("two", second)]
        loop.run()
        self.assertEqual(loop.steps[1].state, "paused")
        loop.resume()
        loop.run()
        first.assert_called_once()
        second.assert_called_once()

    def test_invalid_plan_is_rejected_before_action(self):
        r = ToolRegistry()
        step = {"name": "a", "action": "read"}
        executor = Mock()
        for steps in ([], [step, step], [{**step, "deps": ["missing"]}], [{**step, "deps": ["a"]}]):
            self.assertEqual(r.propose_plan(steps)["state"], "rejected")
        result = r.plan_action_chain([{"name": "b", "action": "delete"}], "open", "app", executor, executor)
        self.assertFalse(result["ok"])
        executor.assert_not_called()

    def test_revoke_during_retry_stops_remaining_attempts(self):
        r = ToolRegistry()
        steps = [{"name": "a", "action": "read"}, {"name": "b", "action": "read"}]
        pid = r.propose_plan(steps)["result"]["plan_id"]
        calls = []

        def revoke_before_retry(step, attempt):
            calls.append(step["name"])
            r.revoke_all()
            raise RuntimeError("synthetic")

        result = r.confirm_plan(pid, revoke_before_retry)
        self.assertEqual(result["state"], "blocked_revoked")
        self.assertEqual(calls, ["a"])

    def test_chain_confirmation_cannot_swap_execution_or_verification(self):
        r = ToolRegistry()
        action = Mock(return_value="done")
        original = Mock(return_value="ok")
        substitute = Mock(return_value="other")
        expected = {"a": "ok"}
        ids = r.plan_action_chain([{"name": "a", "action": "read"}], "open", "app", action, original, expected)[
            "result"
        ]
        pid, aid = ids["plan_id"], ids["action_id"]
        expected["a"] = "other"
        self.assertFalse(r.confirm_action(aid)["ok"])
        self.assertFalse(r.confirm_plan(pid, substitute)["ok"])
        self.assertFalse(r.confirm_plan_action_chain(pid, aid, substitute, authorized=False)["ok"])
        action.assert_not_called()
        receipt = r.confirm_plan_action_chain(pid, aid, substitute, expected)
        self.assertEqual(receipt["state"], "succeeded")
        self.assertTrue(receipt["result"]["plan"]["verified"])
        original.assert_called_once()
        action.assert_called_once()
        substitute.assert_not_called()
        self.assertFalse(r.confirm_plan_action_chain(pid, aid, original)["ok"])

    def test_failed_action_and_missing_deskbox_result_are_terminal(self):
        endpoint = Mock()
        endpoint.execute.return_value = None
        r = ToolRegistry(deskbox_endpoint=endpoint)
        pid = r.propose_deskbox("lookup", {})["result"]["proposal_id"]
        self.assertEqual(r.confirm_deskbox(pid)["state"], "failed")
        self.assertFalse(r.confirm_deskbox(pid)["ok"])
        endpoint.execute.assert_called_once()
        action = Mock(side_effect=RuntimeError("synthetic-private-value"))
        aid = r.propose_action("open", "app", action)["result"]["action_id"]
        receipt = r.confirm_action(aid)
        self.assertEqual(receipt["state"], "failed")
        self.assertNotIn("synthetic-private-value", str(receipt))
        self.assertFalse(r.confirm_action(aid)["ok"])
        action.assert_called_once()
