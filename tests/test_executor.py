import unittest

from eco.executor import Executor


class ETests(unittest.TestCase):
    def test_unauthorized(self):
        self.assertEqual(Executor().execute("n", "x", True), "rejected_unauthorized")

    def test_proposal_danger(self):
        e = Executor()
        e.register("n", ["browser"])
        self.assertEqual(e.execute("n", "click"), "proposal_only")
        self.assertEqual(e.execute("n", "del", True, True), "needs_second_confirmation")

    def test_revoke(self):
        e = Executor()
        e.register("n", [])
        e.revoke()
        self.assertEqual(e.execute("n", "x", True), "blocked_revoked")


if __name__ == "__main__":
    unittest.main()
