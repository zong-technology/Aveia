"""Compatibility and revocation across optional E453 adapters."""

import io
import unittest
from datetime import datetime
from http.server import BaseHTTPRequestHandler, HTTPServer
from threading import Thread
from unittest.mock import Mock

from eco.autonomy import AutonomyPlanner
from eco.browser_tools import BrowserReadTool
from eco.carrier import Carrier, CarrierCompat
from eco.clients import Clients, ClientsCompat, Session
from eco.delivery import Delivery, DeliveryCompat
from eco.dispatch import Registry, dispatch
from eco.embodiment import VoiceSession
from eco.multimodal import SessionCompat
from eco.proactive import ProactivePolicy
from eco.readonly_tools import GitHubReadTool
from eco.screen_tools import Screen
from eco.sync_client import SyncClient, SyncCompat
from eco.tools import ToolRegistry


class AdapterAlignmentTests(unittest.TestCase):
    def test_loopback_browser_does_not_follow_redirects(self):
        requests = []

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                requests.append(self.path)
                if self.path == "/start":
                    self.send_response(302)
                    self.send_header("Location", "/other")
                    self.end_headers()
                else:
                    self.send_response(200)
                    self.end_headers()
                    self.wfile.write(b"<p>loopback</p>")

            def log_message(self, *_):
                pass

        with HTTPServer(("127.0.0.1", 0), Handler) as server:
            thread = Thread(target=server.serve_forever, args=(0.01,), daemon=True)
            thread.start()
            try:
                tool = BrowserReadTool({"127.0.0.1"})
                origin = f"http://127.0.0.1:{server.server_port}"
                self.assertEqual(tool.execute(origin + "/page")[0], "loopback")
                for url in (origin + "/start", origin + "/file%2Eexe", "file:///a", "http://user@127.0.0.1/"):
                    self.assertFalse(tool.execute(url)[1].ok)
                self.assertEqual(requests, ["/page", "/start"])
            finally:
                server.shutdown()
                thread.join(timeout=2)

    def test_repository_read_quotes_path_and_does_not_report_bad_responses_as_empty_files(self):
        opener = Mock(side_effect=[io.BytesIO(b'[{"name":"one"}]'), io.BytesIO(b'{"encoding":"none"}')])
        tool = GitHubReadTool({"owner/repo"}, opener=opener)
        params = {"repo": "owner/repo", "path": "docs/a #1.md"}
        self.assertEqual(tool.execute(params)[0], ["one"])
        req = opener.call_args.args[0]
        self.assertTrue(req.full_url.endswith("/contents/docs/a%20%231.md"))
        self.assertNotIn("Authorization", req.headers)
        self.assertFalse(tool.execute(params)[1].ok)

    def test_dispatch_scope_and_key_reference(self):
        r = Registry()
        with self.assertRaises(ValueError):
            r.register("read_local_file", "read", key_ref="Bearer synthetic")
        r.register("create_local_task", "read")
        handler = Mock()
        result = dispatch({"name": "create_local_task"}, r, {"create_local_task": handler}, confirmed=True)
        self.assertEqual(result["status"], "rejected_unauthorized")
        handler.assert_not_called()

    def test_daytime_quiet_window_uses_runtime_boundaries(self):
        policy = ProactivePolicy(quiet=(12, 14))
        for hour, expected in ((11, True), (12, False), (13, False), (14, True)):
            self.assertEqual(policy.should_remind(datetime(2026, 12, 27, hour)), expected)

    def test_queue_conflict_policies_and_revocation(self):
        for adapter in (Clients(), SyncCompat()):
            self.assertEqual(adapter.push("id", "doc", version=1, current=1), "conflict")
            self.assertEqual(adapter.replay(), [])
            self.assertEqual(adapter.push("id", "doc", version=2, current=1), "ok")
            self.assertEqual(adapter.replay(), ["doc"])
        for adapter in (ClientsCompat(), SyncClient()):
            self.assertEqual(adapter.push("id", "doc", version=1, current=1), "ok")
            self.assertEqual(adapter.conflicts, ["doc"])
            self.assertEqual(adapter.replay(), ["doc"])
        r = ToolRegistry()
        r.clients.push("before", "doc")
        r.clients.revoke("doc")
        self.assertEqual(r.clients.replay(), [])
        self.assertEqual(r.clients.push("after", "doc"), "blocked_revoked")
        self.assertFalse(r.sync_clients_chain("after", "doc")["ok"])
        self.assertEqual(r.sync_client.replay(), [])

    def test_offline_queues_respect_later_revocation(self):
        session = Session()
        session.online = False
        session.send("phone", "one")
        session.send("tablet", "two")
        session.revoke("phone")
        self.assertEqual(session.reconnect(), ["two"])
        carrier = Carrier()
        self.assertEqual(carrier.move(), "stopped")
        carrier.send("pending")
        carrier.take_over()
        self.assertEqual(carrier.reconnect(), [])
        with self.assertRaises(PermissionError):
            carrier.set_expression("happy")

    def test_compat_carrier_reuses_offline_and_takeover_gates(self):
        carrier = CarrierCompat("esp8266")
        self.assertEqual(carrier.heartbeat(False), "offline")
        self.assertEqual(carrier.send("test"), "queued")
        self.assertEqual(carrier.express("idle"), "offline")
        self.assertEqual(carrier.reconnect(), ["test"])
        self.assertEqual(carrier.express("idle"), "idle")
        self.assertEqual(carrier.move(obstacle=True), "stopped_obstacle")
        self.assertEqual(carrier.gate(True, False), "cross_compiled_not_physical")
        carrier.take_over()
        self.assertEqual(carrier.send("test"), "blocked_takeover")
        self.assertEqual(carrier.move(), "blocked_takeover")
        self.assertEqual(carrier.express("idle"), "blocked_takeover")

    def test_voice_and_frames_do_not_resume_after_revoke(self):
        voice = VoiceSession()
        self.assertFalse(voice.speak("test"))
        voice.grant_consent()
        self.assertTrue(voice.speak("test"))
        voice.revoke_consent()
        self.assertFalse(voice.start_listening())
        self.assertFalse(voice.speak("test"))
        voice.grant_consent()
        voice.human_takeover()
        self.assertFalse(voice.start_listening())
        session = SessionCompat()
        self.assertEqual(session.speak(), "blocked")
        session.grant()
        self.assertEqual(session.speak(), "speaking")
        self.assertEqual(session.frame(True, sensitive=True), "masked")
        self.assertEqual(session.revoke(), "revoked")
        session.barge()
        self.assertEqual(session.avatar, "idle")
        self.assertEqual(session.frame(True), "rejected")
        self.assertEqual(session.speak(), "blocked")

    def test_confirmation_status_compatibility(self):
        screen = Screen()
        self.assertEqual(screen.frame(), "rejected")
        screen.authorized = True
        self.assertEqual(screen.frame(), "ok")
        self.assertEqual(screen.act("open"), "proposal_only")
        self.assertEqual(screen.act("delete", True, True), "needs_second_confirmation")
        self.assertEqual(screen.act("delete", True, True, True), "executed:delete")
        screen.revoke()
        self.assertEqual(screen.act("delete", True, True, True), "blocked_revoked")
        self.assertEqual(screen.frame(), "rejected")

    def test_compat_retry_and_takeover(self):
        planner = AutonomyPlanner()
        attempts = Mock(side_effect=[ValueError(), None, "ready"])
        self.assertEqual(planner.run(attempts, authorized=False), "rejected_unauthorized")
        attempts.assert_not_called()
        self.assertEqual(planner.run(attempts), "ok:ready")
        self.assertEqual(planner.report()["attempts"], 3)
        self.assertEqual(planner.run(lambda: True), "ok")
        self.assertEqual(planner.run(lambda: False, retries=0), "failed_takeover")
        delivery = DeliveryCompat()
        self.assertEqual(delivery.run(Mock(side_effect=["hold", "ready"]), "ready"), "delivered")
        self.assertEqual(delivery.report()["receipts"], ["hold", "ready"])
        delivery.takeover = True
        self.assertEqual(delivery.run(lambda: "ready", "ready"), "blocked_takeover")
        self.assertEqual(Delivery().run(lambda i: i, 3, max_retries=1), "failed_takeover")
