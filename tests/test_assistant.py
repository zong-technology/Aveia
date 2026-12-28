import unittest

from eco.assistant import Assistant


class ATests(unittest.TestCase):
    def test_aggregate(self):
        self.assertEqual(Assistant().aggregate(["task", "task", "reminder"]), {"task": 2, "reminder": 1})

    def test_proposal_quiet(self):
        a = Assistant()
        self.assertEqual(a.propose("x"), "proposal_only")
        self.assertTrue(a.quiet(23))
        self.assertFalse(a.quiet(12))

    def test_revoke(self):
        a = Assistant()
        a.revoke()
        self.assertEqual(a.propose("x", True), "blocked_revoked")


if __name__ == "__main__":
    unittest.main()
