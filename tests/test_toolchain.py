"""Exercise real registry reads, SQLite events and delivery gates without a model."""

import base64
import hashlib
import io
import json
import os
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
from urllib.error import URLError

from eco.delivery import Expectation
from eco.models import FunctionCall
from eco.readonly_tools import ExecutionReceipt
from eco.store import Store
from eco.tools import READ_GITHUB_FILE, READ_LOCAL_FILE, READ_WEB_PAGE, ToolRegistry


def allow(plan_id, step, attempt):
    return True


def local(name="source", path="note.txt", **expect):
    return {"name": name, "tool": READ_LOCAL_FILE, "args": {"path": path}, "expect": expect or {"equals": "note\n"}}


def page(**expect):
    return {
        "name": "page",
        "tool": READ_WEB_PAGE,
        "args": {"url": "https://example.org/private-path"},
        "expect": expect or {"contains": "text"},
    }


class VerificationTests(unittest.TestCase):
    def test_acceptance_criteria_are_explicit_and_typed(self):
        for invalid in (
            {},
            {"equals": None},
            {"equals": False},
            {"equals": "a", "contains": "a"},
            {"contains": ""},
            {"sha256": "xx"},
            {"same_as": ""},
            {"ok": True},
        ):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                Expectation.model_validate(invalid)

    def test_requires_the_correct_completed_tool_and_real_read_result(self):
        check = Expectation(equals="x")
        receipt = {"ok": True, "tool": READ_LOCAL_FILE, "result": "x", "state": "succeeded"}
        for item in (
            None,
            True,
            {},
            {**receipt, "tool": READ_WEB_PAGE},
            {**receipt, "ok": 1},
            {**receipt, "state": "awaiting_confirmation"},
            {**receipt, "ok": False},
            *({**receipt, "result": value} for value in (" x ", None, False, 1, {}, ["x", 1])),
        ):
            self.assertIsNone(check.verify(READ_LOCAL_FILE, item, {}))
        self.assertTrue(check.verify(READ_LOCAL_FILE, receipt, {}))

    def test_directory_membership_and_text_digest_are_distinct(self):
        receipt = {"tool": READ_LOCAL_FILE, "state": "succeeded", "ok": True, "result": ["文档.md"]}
        proof = Expectation(contains="文档.md").verify(READ_LOCAL_FILE, receipt, {})
        self.assertEqual(proof["kind"], "entries")
        self.assertIsNone(Expectation(sha256=proof["sha256"]).verify(READ_LOCAL_FILE, receipt, {}))
        self.assertIsNone(Expectation(contains="文档").verify(READ_LOCAL_FILE, receipt, {}))
        self.assertIsNone(Expectation(same_as="missing").verify(READ_LOCAL_FILE, receipt, {}))
        self.assertTrue(Expectation(equals=[]).verify(READ_LOCAL_FILE, {**receipt, "result": []}, {}))

    def test_legacy_callback_rejects_failed_and_proposal_only_receipts(self):
        registry = ToolRegistry()
        for call in (FunctionCall(READ_LOCAL_FILE, "{}"), FunctionCall("create_local_task", '{"title":"x"}')):
            plan = registry.propose_plan(
                [{"name": "first", "action": "read"}, {"name": "next", "action": "read", "deps": ["first"]}]
            )
            execute = Mock(return_value=registry.dispatch(call))
            result = registry.confirm_plan(plan["result"]["plan_id"], execute)
            self.assertFalse(result["ok"])
            self.assertEqual(result["result"]["results"]["next"], "blocked_dependency")
            execute.assert_called_once()


class ToolChainTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ, ECO_KEY_DIR=str(root / "keys")))
        self.files = root / "files"
        self.files.mkdir()
        (self.files / "note.txt").write_bytes(b"note\n")
        self.store = Store(root / "data")
        self.fetch = Mock(return_value="<p>page text</p>")
        self.opener = Mock(
            return_value=io.BytesIO(
                json.dumps({"encoding": "base64", "content": base64.b64encode(b"note\n").decode()}).encode()
            )
        )
        self.registry = ToolRegistry(
            local_root=self.files,
            allowed_domains={"example.org"},
            browser_fetcher=self.fetch,
            allowed_repos={"owner/repo"},
            github_opener=self.opener,
            plan_store=self.store,
        )
        self.chain = self.registry.toolchain

    def propose(self, *steps):
        pending = self.chain.propose(list(steps))
        self.assertEqual(pending["state"], "awaiting_confirmation")
        self.assertFalse(pending["verified"])
        return pending["plan_id"]

    def execute(self, *steps, authorize=allow, **options):
        return self.chain.confirm(self.propose(*steps), authorize=authorize, **options)

    def events(self, plan_id):
        rows = self.store.rows("SELECT * FROM audit WHERE proposal_id=? ORDER BY id", (plan_id,))
        self.assertTrue(all(row["created_at"].endswith("+00:00") for row in rows))
        return [row["event"].removeprefix("tool.plan.") for row in rows]

    def test_file_directory_and_repository_produce_ordered_verified_evidence(self):
        repo = {
            "name": "repository",
            "tool": READ_GITHUB_FILE,
            "args": {"repo": "owner/repo", "path": "note.txt"},
            "expect": {"same_as": "source"},
        }
        digest = hashlib.sha256(b"note\n").hexdigest()
        listing = local("listing", ".", contains="note.txt")
        listing["args"]["op"] = "list"
        pid = self.propose(repo, {**local(sha256=digest), "deps": ["listing"]}, listing)
        self.opener.assert_not_called()
        approved = Mock(return_value=True)
        done = self.chain.confirm(pid, authorize=approved)
        self.assertTrue(done["verified"])
        self.assertEqual(done["state"], "delivered")
        self.assertEqual(list(done["results"]), ["listing", "source", "repository"])
        self.assertEqual(done["results"]["repository"], "note\n")
        self.assertEqual([call.args[1].name for call in approved.call_args_list], list(done["results"]))
        self.assertEqual(done["steps"][1]["evidence"], {"kind": "text", "sha256": digest, "check": "sha256"})
        self.assertEqual(done["steps"][2]["evidence"]["sha256"], digest)
        self.assertEqual(self.opener.call_args.args[0].method, "GET")
        self.assertFalse(self.chain.confirm(pid, authorize=allow)["ok"])
        self.opener.assert_called_once()
        self.store = Store(self.store.directory)
        self.assertEqual(
            self.events(pid),
            [
                "awaiting_confirmation",
                "confirmed",
                "1.read_local_file.1.read_authorized",
                "1.read_local_file.1.verified",
                "2.read_local_file.1.read_authorized",
                "2.read_local_file.1.verified",
                "3.read_github_file.1.read_authorized",
                "3.read_github_file.1.verified",
                "delivered",
            ],
        )

    def test_compile_rejects_invalid_graph_write_or_unconfigured_step_before_any_read(self):
        self.assertIsNone(ToolRegistry().toolchain)
        read = local()
        for steps in (
            [],
            [None],
            [read] * 33,
            [read, read],
            [{**read, "deps": ["unknown"]}],
            [local(same_as="other"), local("other", same_as="source")],
            [page(), {**read, "tool": "create_local_task"}],
            [page(), {**read, "tool": "mcp:undeclared"}],
            [{**read, "args": {"path": "a", "op": "write"}}],
            [{**read, "authorized": True}],
            [{**read, "expect": {}}],
        ):
            with self.subTest(steps=steps):
                rejected = self.chain.propose(steps)
                self.assertEqual(rejected["state"], "rejected")
                self.assertEqual(self.events(rejected["plan_id"]), ["rejected"])
        self.fetch.assert_not_called()
        empty = ToolRegistry(plan_store=self.store)
        self.assertFalse(empty.toolchain.propose([read])["ok"])

    def test_mutating_source_or_authorization_view_does_not_replace_target_or_checks(self):
        read = local(path=" note.txt ", equals="note\n")
        pid = self.propose(read)
        read["args"]["path"] = "later"
        read["expect"]["equals"] = "later"
        seen = []

        def authorize(plan_id, candidate, attempt):
            seen.append((plan_id, candidate.args["path"], attempt))
            candidate.args["path"] = "other"
            return True

        done = self.chain.confirm(pid, authorize=authorize)
        self.assertEqual(seen, [(pid, "note.txt", 1)])
        self.assertTrue(done["verified"])

    def test_approval_is_fail_closed_and_errors_are_redacted(self):
        for decision in (None, Mock(return_value=1), Mock(side_effect=OSError("private reason"))):
            done = self.execute(page(), authorize=decision)
            self.assertEqual(done["state"], "denied")
            self.assertNotIn("private", str(done) + str(self.events(done["plan_id"])))
        self.fetch.assert_not_called()
        self.assertFalse(self.chain.confirm(["invalid"])["ok"])

    def test_second_step_denied_discards_prior_results_and_stops_independent_sibling(self):
        done = self.execute(local(), page(), local("other"), authorize=Mock(side_effect=[True, False]))
        self.assertEqual([s["state"] for s in done["steps"]], ["verified", "denied", "skipped"])
        self.assertEqual(done["results"], {})
        self.assertNotIn("sha256", str(done))
        self.assertFalse(done["verified"])
        self.fetch.assert_not_called()

    def test_transient_failure_reauthorizes_each_attempt_and_audits_retry(self):
        self.fetch.side_effect = [URLError(ConnectionResetError("private")), "<p>text</p>"]
        approve = Mock(return_value=True)
        done = self.execute(page(), authorize=approve)
        self.assertTrue(done["verified"])
        self.assertEqual(done["steps"][0]["attempts"], 2)
        self.assertEqual([c.args[2] for c in approve.call_args_list], [1, 2])
        self.assertEqual(
            self.events(done["plan_id"]),
            [
                "awaiting_confirmation",
                "confirmed",
                "1.read_web_page.1.read_authorized",
                "1.read_web_page.1.retry",
                "1.read_web_page.2.read_authorized",
                "1.read_web_page.2.verified",
                "delivered",
            ],
        )

    def test_denial_or_revocation_during_retry_prevents_second_fetch(self):
        self.fetch.side_effect = TimeoutError
        approve = Mock(side_effect=[True, False])
        done = self.execute(page(), authorize=approve)
        self.assertEqual(done["state"], "denied")
        self.fetch.assert_called_once()

        def revoke_on_retry(pid, step, attempt):
            if attempt == 2:
                self.registry.revoke_all()
            return True

        done = self.execute(page(), authorize=revoke_on_retry)
        self.assertEqual(done["state"], "revoked")
        self.assertEqual(self.fetch.call_count, 2)

    def test_retry_limit_cannot_be_negative_boolean_or_unbounded(self):
        for cap in (-1, True, 3):
            self.assertEqual(self.execute(page(), max_retries=cap)["state"], "rejected")
        self.fetch.assert_not_called()
        self.fetch.side_effect = TimeoutError("sensitive")
        done = self.execute(page(), {**local(), "deps": ["page"]}, max_retries=2)
        self.assertEqual(self.fetch.call_count, 3)
        self.assertEqual(done["state"], "failed")
        self.assertEqual(done["steps"][-1]["attempts"], 0)
        self.assertNotIn("sensitive", str(self.events(done["plan_id"])) + str(done))

    def test_scope_error_is_terminal_and_never_calls_transport(self):
        done = self.execute({**page(), "args": {"url": "https://untrusted.example/file"}}, max_retries=2)
        self.assertEqual(done["state"], "failed")
        self.assertEqual(done["steps"][0]["attempts"], 1)
        self.fetch.assert_not_called()

    def test_revoke_invalidates_all_pending_and_blocks_new_proposals(self):
        ids = [self.propose(page()), self.propose(local())]
        self.assertTrue(self.registry.revoke_all()["ok"])
        for pid in ids:
            self.assertEqual(self.events(pid), ["awaiting_confirmation", "revoked"])
            self.assertFalse(self.chain.confirm(pid, authorize=allow)["ok"])
        self.assertEqual(self.chain.propose([page()])["state"], "denied")
        self.fetch.assert_not_called()

    def test_revocation_inside_last_read_withholds_the_response(self):
        def fetch(url, timeout):
            self.registry.revoke_all()
            return "text"

        self.fetch.side_effect = fetch
        done = self.execute(page())
        self.assertEqual(done["state"], "revoked")
        self.assertEqual(done["results"], {})

    def test_mismatched_evidence_never_retries_or_delivers_partial_data(self):
        done = self.execute(page(same_as="source"), local(), max_retries=2)
        self.assertEqual(done["state"], "verify_failed")
        self.assertNotIn("page text", str(done))
        self.assertEqual(done["results"], {})
        self.fetch.assert_called_once()
        self.assertEqual(self.events(done["plan_id"])[-2:], ["2.read_web_page.1.verify_failed", "verify_failed"])

    def test_matching_prefix_cannot_verify_a_truncated_file_or_web_page(self):
        prefix = b"A" * 65536
        path = self.files / "note.txt"
        path.write_bytes(prefix + b"unexpected")
        read = local(sha256=hashlib.sha256(prefix).hexdigest())
        self.assertEqual(self.execute(read)["state"], "verify_failed")
        path.write_bytes(prefix)
        self.assertTrue(self.execute(read)["verified"])
        self.fetch.return_value = "text" + "a" * 20000
        self.assertEqual(self.execute(page())["state"], "verify_failed")

    def test_wrong_underlying_reader_cannot_be_relabelled_by_dispatch(self):
        reader = self.registry._readonly[READ_LOCAL_FILE]
        wrong = ExecutionReceipt(READ_GITHUB_FILE, {}, True, "ok")
        with patch.object(reader, "execute", return_value=("note\n", wrong)):
            self.assertEqual(self.execute(local())["state"], "verify_failed")

    def test_malformed_or_wrong_tool_receipts_do_not_pass(self):
        for receipt in (
            None,
            {"ok": True, "state": "succeeded", "tool": "other", "result": "page text"},
            {"ok": True, "state": "succeeded", "tool": READ_WEB_PAGE, "result": "\ud800text"},
        ):
            with patch.object(self.registry, "dispatch", return_value=receipt):
                self.assertEqual(self.execute(page())["state"], "verify_failed")

    def test_caller_and_store_credentials_cannot_escape_in_inputs_results_or_audit(self):
        self.store.save_provider("fixture", {}, "private-path", False)
        done = self.execute(page())
        self.assertEqual(done["state"], "blocked_credential")
        self.fetch.assert_not_called()
        self.assertEqual(self.execute(local(), credentials={"note."})["state"], "blocked_credential")
        done = self.execute(local(), credentials={"note\n"})
        self.assertEqual(done["state"], "blocked_credential")
        self.assertNotIn("note", str(done))
        audit = self.store.rows("SELECT * FROM audit")
        for marker in ("note", "private-path", "page text", "source", "https://"):
            self.assertNotIn(marker, str(audit))

    def test_credential_added_while_reading_blocks_delivery(self):
        def fetch(url, timeout):
            self.store.save_provider("fixture", {}, "late-secret", False)
            return "text late-secret"

        self.fetch.side_effect = fetch
        done = self.execute(page())
        self.assertEqual(done["state"], "blocked_credential")
        self.assertNotIn("late-secret", str(done))

    def test_unreadable_credentials_fail_closed_before_io_or_delivery(self):
        for answers in ([ValueError("private")], [set(), ValueError("private")]):
            with patch.object(self.store, "provider_credentials", side_effect=answers):
                self.assertEqual(self.execute(page())["state"], "blocked_credential")
        self.fetch.assert_called_once()

    def test_failed_authorization_audit_prevents_io_and_consumes_plan(self):
        pid = self.propose(page())
        with self.store.connect() as db:
            db.execute("""CREATE TRIGGER lost BEFORE INSERT ON audit WHEN NEW.event LIKE '%authorized'
                          BEGIN SELECT RAISE(IGNORE); END""")
        self.assertEqual(self.chain.confirm(pid, authorize=allow)["state"], "audit_failed")
        self.assertFalse(self.chain.confirm(pid, authorize=allow)["ok"])
        self.fetch.assert_not_called()

    def test_changed_audit_prefix_blocks_the_next_read(self):
        pid = self.propose(page())
        with self.store.connect() as db:
            db.execute("UPDATE audit SET created_at='2000-01-01T00:00:00.000+00:00' WHERE proposal_id=?", (pid,))
        done = self.chain.confirm(pid, authorize=allow)
        self.assertEqual(done["state"], "audit_failed")
        self.assertEqual(self.events(pid), ["awaiting_confirmation", "audit_failed"])
        self.fetch.assert_not_called()

    def test_revocation_after_last_verification_still_blocks_delivery(self):
        record = self.store.audit_plan_event

        def revoke_on_verified(plan_id, event, **kwargs):
            saved = record(plan_id, event, **kwargs)
            if event.endswith(".verified"):
                self.registry.revoke_all()
            return saved

        with patch.object(self.store, "audit_plan_event", side_effect=revoke_on_verified):
            done = self.execute(local())
        self.assertEqual(done["state"], "revoked")
        self.assertEqual(done["results"], {})
        self.assertEqual(self.events(done["plan_id"])[-2:], ["1.read_local_file.1.verified", "revoked"])

    def test_missing_old_event_rolls_back_delivery_event_and_withholds_output(self):
        pid = self.propose(page())
        with self.store.connect() as db:
            db.execute("""CREATE TRIGGER lost AFTER INSERT ON audit WHEN NEW.event='tool.plan.delivered'
                          BEGIN DELETE FROM audit WHERE event='tool.plan.confirmed'; END""")
        done = self.chain.confirm(pid, authorize=allow)
        self.assertEqual(done["state"], "audit_failed")
        self.assertEqual(done["results"], {})
        self.assertIn("confirmed", self.events(pid))
        self.assertNotIn("delivered", self.events(pid))

    def test_failed_proposal_and_revocation_logs_do_not_grant_execution(self):
        pid = self.propose(page())
        with patch.object(self.store, "audit_plan_event", side_effect=sqlite3.OperationalError):
            self.assertEqual(self.chain.propose([page()])["state"], "audit_failed")
            self.assertEqual(self.registry.revoke_all()["state"], "audit_failed")
        self.assertFalse(self.chain.confirm(pid, authorize=allow)["ok"])
        self.fetch.assert_not_called()
