import unittest

from eco.tools import ToolRegistry


class ScreenWiringTests(unittest.TestCase):
    def test_entry_visible_and_frame_consent(self):
        r = ToolRegistry()
        self.assertEqual(r.capture_frame(b"secret-data", sensitive=(b"secret",))["state"], "denied")
        r.screen_gate.consent = True
        out = r.capture_frame(b"secret-data", sensitive=(b"secret",))
        self.assertTrue(out["ok"])
        self.assertNotIn(b"secret", out["result"]["frame"])
        self.assertEqual(r.capture_frame(b"x", authorized=False)["state"], "denied")

    def test_dangerous_second_confirmation(self):
        r = ToolRegistry()
        calls = []
        p = r.propose_action("delete", "f", lambda k, t: calls.append(k) or "done")
        aid = p["result"]["action_id"]
        self.assertEqual(r.confirm_action(aid)["state"], "awaiting_confirmation")
        self.assertFalse(calls)
        self.assertEqual(r.confirm_action(aid)["state"], "executed")
        self.assertEqual(calls, ["delete"])

    def test_normal_action_and_unauthorized(self):
        r = ToolRegistry()
        self.assertEqual(r.propose_action("open", "app", lambda k, t: "ok", authorized=False)["state"], "denied")
        p = r.propose_action("open", "app", lambda k, t: "ok")
        self.assertEqual(r.confirm_action(p["result"]["action_id"])["state"], "executed")

    def test_revoke_stops_everything(self):
        r = ToolRegistry()
        r.session.grant()
        r.carrier.heartbeat()
        self.assertEqual(r.speak("hi")["state"], "speaking")
        self.assertEqual(r.barge_in()["state"], "interrupted")
        r.revoke_all()
        self.assertEqual(r.speak("hi")["state"], "denied")
        self.assertEqual(r.carrier_send("m")["state"], "denied")
        self.assertEqual(r.propose_action("open", "a", lambda k, t: 1)["state"], "denied")
