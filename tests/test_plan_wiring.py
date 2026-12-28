import unittest

from eco.tools import ToolRegistry

STEPS = [{"name": "a", "deps": [], "action": "read"}, {"name": "b", "deps": ["a"], "action": "read"}]


class PlanWiringTests(unittest.TestCase):
    def test_entry_visible_propose_zero_execution(self):
        r = ToolRegistry()
        calls = []
        rec = r.propose_plan(STEPS)
        self.assertTrue(rec["ok"])
        self.assertEqual(rec["state"], "awaiting_confirmation")
        self.assertEqual(calls, [])

    def test_confirm_executes_and_verifies(self):
        r = ToolRegistry()
        pid = r.propose_plan(STEPS)["result"]["plan_id"]
        rec = r.confirm_plan(pid, lambda s, i: "done:" + s["name"], expected={"a": "done:a", "b": "done:b"})
        self.assertTrue(rec["ok"])
        self.assertTrue(rec["result"]["verified"])

    def test_verify_failure_and_takeover_marker(self):
        r = ToolRegistry()
        pid = r.propose_plan(STEPS)["result"]["plan_id"]
        rec = r.confirm_plan(pid, lambda s, i: "x", expected={"a": "y", "b": "y"})
        self.assertFalse(rec["ok"])
        self.assertEqual(rec["state"], "verify_failed")
        r2 = ToolRegistry()
        pid2 = r2.propose_plan(STEPS)["result"]["plan_id"]

        def boom(s, i):
            raise RuntimeError("fail")

        rec2 = r2.confirm_plan(pid2, boom)
        self.assertEqual(rec2["state"], "failed_takeover")

    def test_unauthorized_and_revoked_denied(self):
        r = ToolRegistry()
        self.assertFalse(r.propose_plan(STEPS, authorized=False)["ok"])
        pid = r.propose_plan(STEPS)["result"]["plan_id"]
        r.revoke()
        self.assertFalse(r.confirm_plan(pid, lambda s, i: "x")["ok"])
        self.assertFalse(r.propose_plan(STEPS)["ok"])


if __name__ == "__main__":
    unittest.main()
