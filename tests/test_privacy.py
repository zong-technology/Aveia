import unittest

from eco.privacy import Consent, classify, filter_context


class PrivacyTests(unittest.TestCase):
    def test_classify_filter(self):
        self.assertEqual(classify("my password is x"), "sensitive")
        self.assertEqual(filter_context(["hello", "token=abc"]), ["hello"])

    def test_consent(self):
        c = Consent()
        c.grant("screen")
        self.assertTrue(c.check("screen"))
        c.revoke("screen")
        with self.assertRaises(PermissionError):
            c.check("screen")
        c.grant("screen")
        c.paused = True
        with self.assertRaises(PermissionError):
            c.check("screen")
        c.paused = False
        c.takeover = True
        with self.assertRaises(PermissionError):
            c.check("screen")

    def test_audit(self):
        c = Consent()
        out = c.log("x password=hunter2 sk-abc")
        self.assertNotIn("hunter2", out)
        self.assertNotIn("sk-abc", out)


if __name__ == "__main__":
    unittest.main()
