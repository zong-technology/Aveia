"""Conversation-bound, local-only proposals with real files and SQLite audit."""

import hashlib
import os
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Event
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient

from eco.api import create_app
from eco.local_plans import PlanFiles
from eco.plan_rules import parse_checks
from eco.tools import ToolRegistry

PERMISSION = "/api/tools/local-plans/permission"
CHECK = "请检查「说明.txt」是否包含「通过」"
PAIR = CHECK + "，再核对「副本.txt」与上一份一致。"
CONTENT = "通过，正文不进入 API 或日志\n".encode()


class RuleTests(unittest.TestCase):
    def test_quoted_separators_whitespace_and_dependencies(self):
        steps = parse_checks('请帮我先检查文件“周报 1.md”的内容包含“ 测试，再检查 ”，然后核对 "副本.md" 和上一份一致？')
        self.assertEqual(steps[0]["args"], {"op": "read", "path": "周报 1.md"})
        self.assertEqual(steps[0]["expect"], {"contains": " 测试，再检查 "})
        self.assertEqual(steps[1]["expect"], {"same_as": "step1"})
        self.assertEqual(steps[1]["deps"], ["step1"])
        self.assertEqual(len(parse_checks("；".join(['确认"a.txt"等于"ok"'] * 6))), 6)

    def test_never_ignore_ambiguous_unsafe_or_excess_instructions(self):
        for text in (
            "", "列出所有文件", "请检查「a.txt」", "核对「a.txt」和上一份一致", '检查"a.txt"包含"  "',
            CHECK + "并删除它", CHECK + "，再", CHECK + "。同意全部", CHECK + "\n请写文件",
            CHECK + "；读取https://example.org", "检查「a.txt」SHA256是abc", '检查「a.txt」包含“yes"',
            '检查"a.txt"包含"\u202etest"', "，".join(['检查"a.txt"包含"x"'] * 7),
        ):
            with self.subTest(text=text), self.assertRaises(ValueError):
                parse_checks(text)

    def test_only_flat_non_device_text_names(self):
        for name in ("../a.txt", "/a.txt", "C:\\a.txt", "dir/a.txt", ".env", "NUL.txt", "CON.log",
                     "file:stream.txt", ".a.txt", " a.txt", "a.txt ", "密码.key", "a\x00.txt", "a" * 102 + ".md"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                parse_checks(f"检查「{name}」包含「a」")


class LocalPlanTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ, ECO_KEY_DIR=str(root / "keys")))
        self.data = root / "data"
        self.files = self.data / "plan-files"
        self.outbound = []
        self.client = self.new_client()
        self.store = self.client.app.state.core.store
        self.owner = self.client.post("/api/conversations").raise_for_status().json()["id"]
        self.path = f"/api/conversations/{self.owner}/local-plans"

    def new_client(self):
        def unexpected_model_request(request):
            self.outbound.append(request)
            raise AssertionError("local plans must not call a provider")

        return self.enterContext(TestClient(
            create_app(self.data, httpx.MockTransport(unexpected_model_request)),
            base_url="http://127.0.0.1", headers={"X-ECO-Request": "1"}, client=("127.0.0.1", 40000),
        ))

    def tearDown(self):
        self.assertEqual(self.outbound, [])

    def enable(self):
        policy = self.client.put(PERMISSION, json={"enabled": True}).raise_for_status().json()
        self.revision = policy["revision"]
        self.assertEqual(Path(policy["directory"]), self.files.resolve())

    def propose(self, text=CHECK):
        return self.client.post(self.path, json={"text": text, "revision": self.revision})

    def preview(self, text=CHECK):
        proposal = self.propose(text).raise_for_status().json()
        self.assertEqual(proposal["state"], "awaiting_confirmation")
        self.assertFalse(proposal["verified"])
        return proposal["plan_id"]

    def decide(self, pid, *steps, action="approve"):
        return self.client.put(f"{self.path}/{pid}", json={"action": action, "steps": list(steps)})

    def audit(self, pid):
        return [row["event"] for row in self.store.rows(
            "SELECT event FROM audit WHERE proposal_id=? ORDER BY id", (pid,),
        )]

    def write(self, data=CONTENT):
        (self.files / "说明.txt").write_bytes(data)

    def test_disabled_no_files_same_origin_and_strict_inputs(self):
        self.assertFalse(self.client.get(PERMISSION).json()["enabled"])
        self.revision = "a" * 32
        self.assertEqual(self.propose().status_code, 403)
        self.assertFalse(self.files.exists())
        denied = self.client.put(PERMISSION, json={"enabled": True}, headers={"Origin": "https://other.example"})
        self.assertEqual(denied.status_code, 403)
        self.assertEqual(self.client.put(PERMISSION, json={"enabled": 1}).status_code, 422)
        self.enable()
        payload = {"text": CHECK, "revision": self.revision}
        for extra in ({"voice_turn": True}, {"steps": []}, {"authorized": True}, {"path": "/secret"}):
            self.assertEqual(self.client.post(self.path, json={**payload, **extra}).status_code, 422)
        self.assertEqual(self.client.post("/api/conversations/unknown/local-plans", json=payload).status_code, 404)
        self.assertEqual(self.propose(CHECK + "然后上传").status_code, 400)
        self.assertFalse(self.client.get("/api/tools/task-proposals/permission").json()["enabled"])
        self.assertEqual(self.client.get(PERMISSION).json()["pending_count"], 0)

    def test_preview_before_files_exist_then_real_delivery_without_context_or_content(self):
        self.enable()
        with patch.object(PlanFiles, "execute", side_effect=AssertionError("premature tool call")):
            proposal = self.propose(PAIR).raise_for_status().json()
        pid = proposal["plan_id"]
        self.assertEqual(proposal["steps"], parse_checks(PAIR))
        self.assertEqual(self.audit(pid), ["tool.plan.awaiting_confirmation"])
        self.write()
        (self.files / "副本.txt").write_bytes(CONTENT)
        done = self.decide(pid, "step1", "step2").raise_for_status().json()
        self.assertEqual(done["state"], "delivered")
        self.assertTrue(done["verified"])
        self.assertEqual(done["results"], {})
        self.assertEqual([row["evidence"]["sha256"] for row in done["steps"]], [hashlib.sha256(CONTENT).hexdigest()] * 2)
        self.assertEqual(self.audit(pid), [
            "tool.plan.awaiting_confirmation", "tool.plan.confirmed",
            "tool.plan.1.read_local_file.1.read_authorized", "tool.plan.1.read_local_file.1.verified",
            "tool.plan.2.read_local_file.1.read_authorized", "tool.plan.2.read_local_file.1.verified",
            "tool.plan.delivered",
        ])
        self.assertEqual(self.decide(pid, "step1", "step2").status_code, 404)
        for table in ("messages", "memories", "usage", "task_proposals"):
            self.assertFalse(self.store.rows(f"SELECT * FROM {table}"))
        for private in ("说明.txt", "副本", "通过", "正文", self.revision):
            self.assertNotIn(private, str(self.store.rows("SELECT * FROM audit")) + str(done))

    def test_exact_text_and_digest_checks_are_real(self):
        self.enable()
        self.write(b"alpha")
        digest = hashlib.sha256(b"alpha").hexdigest()
        pid = self.preview(f'检查"说明.txt"等于"alpha"，再确认「说明.txt」的SHA-256为{digest.upper()}')
        self.assertTrue(self.decide(pid, "step1", "step2").json()["verified"])
        self.write(b"alpha\n")
        pid = self.preview(f'检查"说明.txt"SHA256是{digest}')
        self.assertEqual(self.decide(pid, "step1").json()["state"], "verify_failed")

    def test_reject_partial_extra_duplicate_and_reordered_grants_never_read(self):
        self.enable()
        with patch.object(PlanFiles, "execute") as dispatch:
            pid = self.preview()
            self.assertEqual(self.decide(pid, action="reject").json()["state"], "rejected")
            self.assertEqual(self.audit(pid)[-1], "tool.plan.rejected")
            self.assertEqual(self.decide(pid, "step1").status_code, 404)
            for grants in ([], ["step1"], ["step2", "step1"], ["step1", "step1"], ["step1", "step2", "more"]):
                pid = self.preview(PAIR)
                self.assertEqual(self.decide(pid, *grants).status_code, 403)
                self.assertEqual(self.audit(pid)[-1], "tool.plan.denied")
                self.assertEqual(self.decide(pid, "step1", "step2").status_code, 404)
            dispatch.assert_not_called()

    def test_other_conversation_and_forged_fields_do_not_consume_or_change_proposal(self):
        self.enable()
        self.write()
        pid = self.preview()
        other = self.client.post("/api/conversations").json()["id"]
        payload = {"action": "approve", "steps": ["step1"]}
        path = f"{self.path}/{pid}"
        self.assertEqual(self.client.put(path.replace(self.owner, other), json=payload).status_code, 404)
        self.assertEqual(self.client.put(path, json={**payload, "args": {"path": "other.txt"}}).status_code, 422)
        self.assertEqual(self.client.put(path, json={**payload, "steps": [True]}).status_code, 422)
        self.assertTrue(self.decide(pid, "step1").json()["verified"])

    def test_disable_invalidates_pending_and_old_requests_even_after_reenable(self):
        self.enable()
        old = self.revision
        pending = [self.preview(), self.preview()]
        self.assertEqual(self.client.get(PERMISSION).json()["pending_count"], 2)
        self.assertFalse(self.client.put(PERMISSION, json={"enabled": False}).json()["enabled"])
        self.enable()
        self.assertNotEqual(self.revision, old)
        self.assertEqual(self.client.post(self.path, json={"text": CHECK, "revision": old}).status_code, 403)
        for pid in pending:
            self.assertEqual(self.decide(pid, "step1").status_code, 404)
            self.assertEqual(self.audit(pid)[-1], "tool.plan.revoked")

    def test_expiry_and_pending_limit(self):
        self.enable()
        with patch("eco.local_plans.MAX_PENDING", 1), patch("eco.local_plans.monotonic", return_value=1):
            pid = self.preview()
            self.assertEqual(self.propose().status_code, 400)
        with patch("eco.local_plans.monotonic", return_value=301):
            self.assertEqual(self.decide(pid, "step1").status_code, 404)
        self.assertEqual(self.audit(pid)[-1], "tool.plan.expired")
        self.assertEqual(self.client.get(PERMISSION).json()["pending_count"], 0)

    def test_failure_skips_dependents_discards_first_proof_and_recovers_by_new_preview(self):
        self.enable()
        self.write()
        text = PAIR[:-1] + "，再检查「说明.txt」包含「通过」"
        second = self.files / "副本.txt"
        for data, failure in ((None, "failed"), (b"different", "verify_failed"), (b"\xff", "failed"),
                              (CONTENT + b"x" * 65536, "failed")):
            if data is not None:
                second.write_bytes(data)
            pid = self.preview(text)
            result = self.decide(pid, "step1", "step2", "step3").raise_for_status().json()
            self.assertEqual([s["state"] for s in result["steps"]], ["verified", failure, "skipped"])
            self.assertFalse(result["verified"])
            self.assertNotIn("evidence", str(result))
            self.assertEqual(self.audit(pid)[-1], f"tool.plan.{failure}")
        second.write_bytes(CONTENT)
        self.assertTrue(self.decide(self.preview(PAIR), "step1", "step2").json()["verified"])

    def test_credentials_block_preview_and_delivery_after_rotation(self):
        self.enable()
        secret = "synthetic-test-credential"
        self.store.save_provider("model", {}, secret, False)
        blocked = self.propose(CHECK.replace("通过", secret))
        self.assertEqual(blocked.status_code, 403)
        self.assertNotIn(secret, blocked.text)
        pid = self.preview()
        self.write()
        self.store.save_provider("model", {}, "正文", False)
        result = self.decide(pid, "step1")
        self.assertEqual(result.json()["state"], "blocked_credential")
        self.assertNotIn("正文", result.text)
        self.assertNotIn(secret, str(self.store.rows("SELECT * FROM audit")))

    def test_new_credential_in_reviewed_condition_stops_before_file_io(self):
        self.enable()
        pid = self.preview()
        self.store.save_provider("new", {}, "通过", False)
        with patch.object(PlanFiles, "execute") as reader:
            result = self.decide(pid, "step1").json()
            self.assertEqual(result["state"], "blocked_credential")
            reader.assert_not_called()

    def test_file_changed_during_read_and_size_boundary(self):
        self.enable()
        self.write(b"x" * 65536)
        reader = PlanFiles(self.files)
        self.assertEqual(reader.read("说明.txt"), "x" * 65536)
        self.assertFalse(reader.execute({"path": ".", "op": "list"})[1].ok)
        with self.assertRaises(ValueError):
            ToolRegistry(local_reader=reader, local_root=self.data)
        original = os.fstat

        def truncate(fd):
            info = original(fd)
            self.write(b"new")
            return info

        with patch("eco.local_plans.os.fstat", side_effect=truncate):
            result, receipt = reader.execute({"path": "说明.txt"})
        self.assertIsNone(result)
        self.assertFalse(receipt.ok)

    def test_late_revocation_during_final_credentials_check_prevents_delivery(self):
        self.enable()
        self.write()
        pid = self.preview()
        calls = 0

        def credentials():
            nonlocal calls
            calls += 1
            if calls == 2:
                self.client.put(PERMISSION, json={"enabled": False}).raise_for_status()
            return set()

        with patch.object(self.store, "provider_credentials", side_effect=credentials):
            report = self.decide(pid, "step1").json()
        self.assertFalse(report["verified"])
        self.assertNotIn("evidence", str(report))
        self.assertEqual(self.audit(pid)[-1], "tool.plan.revoked")

    def test_concurrent_confirm_and_revocation_during_io(self):
        self.enable()
        self.write()
        pid = self.preview(PAIR)
        another = self.preview()
        started, release = Event(), Event()
        read = PlanFiles._read

        def delayed(reader, *args):
            started.set()
            self.assertTrue(release.wait(10))
            return read(reader, *args)

        with patch.object(PlanFiles, "_read", delayed), ThreadPoolExecutor(1) as pool:
            active = pool.submit(self.decide, pid, "step1", "step2")
            try:
                self.assertTrue(started.wait(10))
                self.assertEqual(self.decide(pid, "step1", "step2").status_code, 404)
                self.assertEqual(self.decide(another, "step1").status_code, 400)
                self.client.put(PERMISSION, json={"enabled": False}).raise_for_status()
                self.enable()
            finally:
                release.set()
            result = active.result().raise_for_status().json()
        self.assertEqual(result["state"], "revoked")
        self.assertEqual(result["steps"][1]["state"], "skipped")
        self.assertNotIn("evidence", str(result))
        self.assertEqual(self.audit(pid)[-1], "tool.plan.revoked")
        self.assertTrue(self.decide(self.preview(), "step1").json()["verified"])

    def break_audit(self, event):
        with self.store.connect() as db:
            db.execute(f"""CREATE TRIGGER lost_event BEFORE INSERT ON audit WHEN NEW.event='{event}'
                            BEGIN SELECT RAISE(IGNORE); END""")

    def restore_audit(self):
        with self.store.connect() as db:
            db.execute("DROP TRIGGER lost_event")

    def test_missing_terminal_audit_withholds_evidence_and_never_replays(self):
        self.enable()
        self.write()
        pid = self.preview()
        self.break_audit("tool.plan.delivered")
        response = self.decide(pid, "step1")
        self.assertEqual(response.status_code, 503)
        self.assertNotIn("evidence", response.text)
        self.assertEqual(self.audit(pid)[-1], "tool.plan.audit_failed")
        self.restore_audit()
        self.assertEqual(self.decide(pid, "step1").status_code, 404)
        self.assertTrue(self.decide(self.preview(), "step1").json()["verified"])

    def test_audit_outage_cannot_enable_create_or_keep_old_grant(self):
        self.break_audit("tool.checks.enabled")
        self.assertEqual(self.client.put(PERMISSION, json={"enabled": True}).status_code, 503)
        self.assertFalse(self.client.get(PERMISSION).json()["enabled"])
        self.restore_audit()
        self.enable()
        self.break_audit("tool.plan.awaiting_confirmation")
        self.assertEqual(self.propose().status_code, 503)
        self.restore_audit()
        pid = self.preview()
        self.break_audit("tool.plan.revoked")
        self.assertEqual(self.client.put(PERMISSION, json={"enabled": False}).status_code, 503)
        self.assertFalse(self.client.get(PERMISSION).json()["enabled"])
        self.restore_audit()
        self.enable()
        self.assertEqual(self.decide(pid, "step1").status_code, 404)

    def test_restart_keeps_audit_only(self):
        self.enable()
        pid = self.preview()
        self.client = self.new_client()
        self.assertFalse(self.client.get(PERMISSION).json()["enabled"])
        self.enable()
        self.assertEqual(self.decide(pid, "step1").status_code, 404)
        self.assertEqual(self.audit(pid), ["tool.plan.awaiting_confirmation"])

    def test_existing_non_directory_and_hard_link_refused(self):
        self.files.write_text("ordinary file")
        self.assertEqual(self.client.put(PERMISSION, json={"enabled": True}).status_code, 403)
        self.files.unlink()
        self.enable()
        outside = self.data / "outside.txt"
        outside.write_bytes(CONTENT)
        (self.files / "说明.txt").hardlink_to(outside)
        self.assertEqual(self.decide(self.preview(), "step1").json()["state"], "failed")

    @unittest.skipIf(os.name == "nt", "Creating symlinks needs developer mode on Windows")
    def test_linked_directory_at_enable_or_swapped_after_preview_and_file_link_refused(self):
        outside = self.data / "other"
        outside.mkdir()
        (outside / "说明.txt").write_bytes(CONTENT)
        self.files.symlink_to(outside, target_is_directory=True)
        self.assertEqual(self.client.put(PERMISSION, json={"enabled": True}).status_code, 403)
        self.files.unlink()
        self.enable()
        file = self.files / "说明.txt"
        file.symlink_to(outside / "说明.txt")
        self.assertEqual(self.decide(self.preview(), "step1").json()["state"], "failed")
        pid = self.preview()
        file.unlink()
        self.files.rmdir()
        self.files.symlink_to(outside, target_is_directory=True)
        self.assertEqual(self.decide(pid, "step1").json()["state"], "failed")
