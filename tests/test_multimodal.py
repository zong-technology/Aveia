import unittest

from eco.multimodal import Session


class MmTests(unittest.TestCase):
    def test_barge(self):
        s = Session()
        s.grant()
        self.assertEqual(s.speak("hi"), "speaking")
        self.assertEqual(s.barge_in(), "interrupted")
        self.assertEqual(s.avatar, "listening")

    def test_frame(self):
        s = Session()
        with self.assertRaises(PermissionError):
            s.frame(["a"])
        s.grant()
        self.assertEqual(s.frame(["sensitive", "a"]), ["masked", "a"])

    def test_revoke(self):
        s = Session()
        s.grant()
        s.speak("hi")
        s.revoke()
        with self.assertRaises(PermissionError):
            s.speak("hi")
        self.assertEqual(s.avatar, "idle")


if __name__ == "__main__":
    unittest.main()
