import unittest

from eco.browser_tools import BrowserReadTool
from eco.task_loop import DeskBoxTaskAdapter, SimulatedDeskBoxEndpoint, Step, TaskLoop


class T(unittest.TestCase):
    def test_browser_allowlist_and_extract(self):
        tool = BrowserReadTool(
            {"example.com"}, fetcher=lambda u, t: "<html><script>evil()</script><body>Hello <b>world</b></body></html>"
        )
        text, receipt = tool.execute("https://example.com/page")
        self.assertEqual(text, "Hello world")
        self.assertTrue(receipt.ok)
        text, receipt = tool.execute("https://evil.test/page")
        self.assertIsNone(text)
        self.assertFalse(receipt.ok)
        text, receipt = tool.execute("https://example.com/file.exe")
        self.assertIsNone(text)
        self.assertFalse(receipt.ok)

    def test_deskbox_unconfirmed_not_executed(self):
        endpoint = SimulatedDeskBoxEndpoint()
        adapter = DeskBoxTaskAdapter(endpoint)
        p = adapter.propose("workflow.run", {"id": "w1", "token": "secret-value"})
        self.assertEqual(endpoint.executed, [])
        done = adapter.confirm(p.id)
        self.assertEqual(done.state, "succeeded")
        self.assertEqual(len(endpoint.executed), 1)
        self.assertNotIn("secret-value", str(done.receipt.as_dict()))

    def test_retry_then_success_and_failure(self):
        calls = {"n": 0}

        def flaky():
            calls["n"] += 1
            if calls["n"] < 3:
                raise RuntimeError("boom")
            return 1

        loop = TaskLoop([Step("a", flaky, verify=lambda o: o == 1)], max_retries=2)
        loop.run()
        self.assertEqual(loop.steps[0].state, "succeeded")
        self.assertEqual(loop.steps[0].attempts, 3)
        loop2 = TaskLoop([Step("b", lambda: (_ for _ in ()).throw(RuntimeError("x")))], max_retries=1)
        loop2.run()
        self.assertEqual(loop2.steps[0].state, "failed")

    def test_pause_cancel_takeover(self):
        loop = TaskLoop([Step("a", lambda: 1)])
        loop.pause()
        loop.run()
        self.assertEqual(loop.steps[0].state, "paused")
        loop2 = TaskLoop([Step("a", lambda: 1)])
        loop2.cancel()
        loop2.run()
        self.assertEqual(loop2.steps[0].state, "cancelled")
        loop3 = TaskLoop([Step("a", lambda: 1)])
        loop3.mark_takeover()
        self.assertTrue(loop3.takeover and loop3.paused)


if __name__ == "__main__":
    unittest.main()
