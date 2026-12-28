import unittest

from eco.clients import Session, SharedState, clients_for


class ClientTests(unittest.TestCase):
    def test_caps(self):
        self.assertIn("windows", clients_for("screen"))
        self.assertNotIn("web", clients_for("screen"))

    def test_revoke_and_offline(self):
        s = Session()
        s.revoke("phone")
        with self.assertRaises(PermissionError):
            s.send("phone", "x")
        s.online = False
        self.assertEqual(s.send("pc", "y"), "queued_offline")
        self.assertEqual(s.reconnect(), ["y"])

    def test_shared_conflict_idem(self):
        st = SharedState()
        st.sync("k", "v1", 1, "i1")
        self.assertEqual(st.sync("k", "v1", 1, "i1"), "duplicate")
        self.assertEqual(st.sync("k", "v2", 1, "i2"), "conflict_kept_both")


if __name__ == "__main__":
    unittest.main()
