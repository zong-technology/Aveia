import unittest

from eco.autonomy import Planner, benchmark, difficulty, topo_sort


class AutonomyTests(unittest.TestCase):
    def test_topo_and_difficulty(self):
        self.assertEqual(topo_sort([("b", ["a"]), ("a", [])]), ["a", "b"])
        with self.assertRaises(ValueError):
            topo_sort([("a", ["b"]), ("b", ["a"])])
        self.assertEqual(difficulty("hi"), 1)
        self.assertEqual(difficulty("架构设计迁移"), 5)

    def test_retry_and_unauthorized(self):
        planner = Planner(allowed=("read",))
        steps = [{"name": "a", "action": "read"}, {"name": "b", "deps": ["a"], "action": "delete"}]
        calls = {"n": 0}

        def executor(step, attempt):
            calls["n"] += 1
            if calls["n"] == 1:
                raise RuntimeError("flaky")
            return "ok"

        results = planner.run(steps, executor)
        self.assertEqual(results["a"], "ok")
        self.assertEqual(results["b"], "blocked_unauthorized")
        self.assertIn("steps", planner.make_report())

    def test_benchmark(self):
        out = benchmark(
            [
                {"success": True, "first_response_s": 1, "total_s": 3, "interventions": 0},
                {"success": False, "first_response_s": 2, "total_s": 5, "interventions": 2},
            ]
        )
        self.assertEqual(out["success_rate"], 0.5)
        self.assertEqual(out["avg_total_s"], 4)
        self.assertIn("not a Skydive", out["note"])


if __name__ == "__main__":
    unittest.main()
