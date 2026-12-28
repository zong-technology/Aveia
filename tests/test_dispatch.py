import unittest

from eco.dispatch import Registry, dispatch, filter_context


class DispatchTests(unittest.TestCase):
    def setUp(self):
        self.r = Registry()
        self.r.register("read_local_file", "read")
        self.r.register("create_local_task", "write")
        self.h = {"read_local_file": lambda a: "content", "create_local_task": lambda a: "created"}

    def test_dispatch_and_write_proposal(self):
        self.assertEqual(dispatch({"name": "read_local_file"}, self.r, self.h)["status"], "ok")
        p = dispatch({"name": "create_local_task"}, self.r, self.h)
        self.assertEqual(p["status"], "proposal")
        self.assertFalse(p["executed"])
        self.assertEqual(dispatch({"name": "create_local_task"}, self.r, self.h, confirmed=True)["status"], "ok")

    def test_unauthorized_revoked(self):
        self.assertEqual(dispatch({"name": "shell"}, self.r, self.h)["status"], "rejected_unauthorized")
        self.r.revoke("read_local_file")
        self.assertEqual(dispatch({"name": "read_local_file"}, self.r, self.h)["status"], "rejected_revoked")

    def test_context_filter(self):
        self.assertEqual(filter_context(["hello", "my password x", "note"]), ["hello", "note"])


if __name__ == "__main__":
    unittest.main()
