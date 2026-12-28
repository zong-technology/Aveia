import base64
import json
import tempfile
import unittest
from pathlib import Path

from eco.models import FunctionCall, InvalidToolCall
from eco.readonly_tools import GitHubReadTool, LocalFileReadTool, ReadOnlyError
from eco.tools import validate_readonly_call


class T(unittest.TestCase):
    def test_local_read_list_and_traversal(self):
        with tempfile.TemporaryDirectory() as d:
            Path(d, "a.txt").write_text("hello")
            t = LocalFileReadTool(d)
            self.assertEqual(t.read("a.txt"), "hello")
            self.assertEqual(t.list("."), ["a.txt"])
            with self.assertRaises(ReadOnlyError):
                t.read("../secret")
            result, receipt = t.execute({"path": "../secret", "token": "synthetic"})
            self.assertIsNone(result)
            self.assertFalse(receipt.ok)
            self.assertEqual(receipt.as_dict()["params"]["token"], "***")
            self.assertTrue(receipt.at)

    def test_github_allowlist_and_token_not_in_receipt(self):
        seen = {}

        class Resp:
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def read(self):
                return json.dumps({"content": base64.b64encode(b"code").decode()}).encode()

        def opener(req):
            seen["auth"] = req.headers.get("Authorization")
            seen["method"] = req.get_method()
            return Resp()

        t = GitHubReadTool({"owner/repo"}, token_provider=lambda: "synthetic-token", opener=opener)
        result, receipt = t.execute({"repo": "owner/repo", "path": "README.md"})
        self.assertEqual(result, "code")
        self.assertTrue(receipt.ok)
        self.assertEqual(seen["method"], "GET")
        self.assertNotIn("synthetic-token", json.dumps(receipt.as_dict()))
        with self.assertRaises(ReadOnlyError):
            t.read("other/repo", "x")

    def test_whitelist_rejects_write(self):
        ok = FunctionCall(name="read_local_file", arguments='{"path":"a.txt"}')
        self.assertEqual(validate_readonly_call(ok), {"path": "a.txt"})
        for name in ("write_file", "delete_file", "push_github"):
            with self.assertRaises(InvalidToolCall):
                validate_readonly_call(FunctionCall(name=name, arguments='{"path":"a"}'))
        with self.assertRaises(InvalidToolCall):
            validate_readonly_call(FunctionCall(name="read_local_file", arguments='{"path":"a","extra":1}'))


if __name__ == "__main__":
    unittest.main()
