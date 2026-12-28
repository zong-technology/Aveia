import unittest

from eco.delivery import Delivery


class DTests(unittest.TestCase):
    def test_pass(self):
        d = Delivery()
        self.assertEqual(d.run(lambda i: "ok", "ok"), "delivered")

    def test_retry(self):
        d = Delivery()
        self.assertEqual(d.run(lambda i: "ok" if i else "bad", "ok"), "delivered")
        self.assertEqual(d.attempts, 2)

    def test_takeover_report(self):
        d = Delivery()
        d.takeover = True
        self.assertEqual(d.run(lambda i: "ok", "ok"), "blocked_takeover")
        self.assertIn("no claim", d.report()["note"])


if __name__ == "__main__":
    unittest.main()
