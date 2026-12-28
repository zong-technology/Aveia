import unittest

from eco.sync_client import SyncClient


class STests(unittest.TestCase):
    def test_idem_conflict(self):
        s = SyncClient()
        self.assertEqual(s.push("i", "a", version=1, current=1), "ok")
        self.assertEqual(s.conflicts, ["a"])
        self.assertEqual(s.push("i", "a"), "duplicate")

    def test_sensitive_delete(self):
        s = SyncClient()
        self.assertEqual(s.push("i", "a", "password=x"), "blocked_sensitive")
        self.assertEqual(s.delete("a"), "delete_not_propagated")

    def test_replay(self):
        s = SyncClient()
        s.push("1", "a")
        s.push("2", "b")
        self.assertEqual(s.replay(), ["a", "b"])


if __name__ == "__main__":
    unittest.main()
