import unittest

from eco.tools import ToolRegistry

STEPS = [{"name": "a", "deps": [], "action": "read"}]


class PipelineWiringTests(unittest.TestCase):
    def test_privacy_dispatch_filters_and_write_proposal(self):
        r = ToolRegistry()
        out = r.privacy_dispatch("read_file", ["hello", "password=synthetic", "world"])
        self.assertTrue(out["ok"])
        self.assertEqual(out["result"]["kept"], ["hello", "world"])
        self.assertEqual(out["result"]["dropped"], 1)
        w = r.privacy_dispatch("write_file", ["hello"])
        self.assertFalse(w["ok"])
        self.assertEqual(w["state"], "proposal_only")
        r.dispatch_core.revoke("read_file")
        self.assertEqual(r.privacy_dispatch("read_file", ["hello"])["state"], "rejected_revoked")
        self.assertEqual(r.privacy_dispatch("read_file", ["x"], authorized=False)["state"], "denied")

    def test_plan_action_dangerous_second_confirmation(self):
        r = ToolRegistry()
        calls = []
        out = r.plan_action_chain(
            STEPS,
            "delete",
            "f",
            lambda k, t: calls.append(k) or "done",
            lambda s, i: "done:" + s["name"],
            expected={"a": "done:a"},
        )
        self.assertEqual(out["state"], "awaiting_confirmation")
        self.assertEqual(calls, [])
        done = r.confirm_plan_action_chain(
            out["result"]["plan_id"],
            out["result"]["action_id"],
            lambda s, i: "done:" + s["name"],
            expected={"a": "done:a"},
        )
        self.assertTrue(done["ok"])
        self.assertEqual(done["state"], "succeeded")
        self.assertEqual(calls, ["delete"])

    def test_sync_clients_sensitive_conflict_revoke(self):
        r = ToolRegistry()
        out = r.sync_clients_chain("i1", "doc", "hello", 2, 1, granted=["doc"], catalog_items=["doc", "x"])
        self.assertTrue(out["ok"])
        self.assertEqual(out["result"]["catalog"], ["doc"])
        self.assertEqual(out["result"]["delete"], "delete_not_propagated")
        dup = r.sync_clients_chain("i1", "doc", "hello", 2, 1)
        self.assertEqual(dup["state"], "duplicate")
        bad = r.sync_clients_chain("i2", "doc", "password=synthetic", 2, 1)
        self.assertFalse(bad["ok"])
        self.assertEqual(bad["state"], "blocked_sensitive")
        conf = r.sync_clients_chain("i3", "doc", "hello", 1, 1)
        self.assertFalse(conf["ok"])
        self.assertEqual(conf["state"], "conflict")
        r.sync_client.revoke()
        self.assertEqual(r.sync_clients_chain("i4", "doc", "hello", 2, 1)["state"], "blocked_revoked")

    def test_frame_speak_carrier_and_revoke_all(self):
        r = ToolRegistry()
        r.screen_gate.consent = True
        r.session.grant()
        r.carrier.heartbeat()
        out = r.frame_speak_carrier(b"secret-data", (b"secret",), "hi", "msg")
        self.assertTrue(out["ok"])
        self.assertGreaterEqual(out["result"]["masked"], 1)
        self.assertEqual(out["result"]["speak"], "speaking")
        r.revoke_all()
        self.assertIs(r.frame_speak_carrier(b"x", (), "hi", "msg")["ok"], False)
