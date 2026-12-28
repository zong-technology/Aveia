import unittest

from eco.screen_tools import ActionController, AppAction, ScreenGate, find_element


class ScreenToolsTests(unittest.TestCase):
    def test_gate_and_locate(self):
        g = ScreenGate()
        with self.assertRaises(PermissionError):
            g.capture(b"frame secret")
        g.consent = True
        out = g.capture(b"frame secret", sensitive=[b"secret"])
        self.assertNotIn(b"secret", out["frame"])
        self.assertTrue(out["hash"])
        tree = {"role": "window", "label": "main", "children": [{"role": "button", "label": "Save", "children": []}]}
        self.assertEqual(find_element(tree, "button", "Save")["label"], "Save")
        self.assertIsNone(find_element(tree, "button", "Nope"))

    def test_confirmation_flow(self):
        calls = []

        def ex(k, t):
            calls.append((k, t))
            return "ok"

        a = AppAction("click", "Save", ex)
        with self.assertRaises(PermissionError):
            a.execute()
        a.confirm()
        r = a.execute()
        self.assertEqual(calls, [("click", "Save")])
        self.assertTrue(r["hash"])
        self.assertTrue(a.undo())
        self.assertEqual(calls[-1], ("undo", "Save"))

    def test_dangerous_and_controller(self):
        def ex(k, t):
            return "done"

        d = AppAction("delete", "file", ex)
        d.confirm()
        with self.assertRaises(PermissionError):
            d.execute()
        d.confirm()
        self.assertEqual(d.execute()["result"], "done")
        c = ActionController()
        c.taken_over = True
        with self.assertRaises(PermissionError):
            c.propose("click", "x", ex)
