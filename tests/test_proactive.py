import unittest
from datetime import datetime

from eco.proactive import MemoryGovernance, Persona, ProactivePolicy, TaskProposal


class ProactiveTests(unittest.TestCase):
    def test_quiet_and_limit(self):
        p = ProactivePolicy()
        self.assertFalse(p.should_remind(datetime(2026, 1, 1, 23, 0)))
        self.assertTrue(p.should_remind(datetime(2026, 1, 1, 23, 0), "critical"))
        for _ in range(3):
            p.record(datetime(2026, 1, 1, 10, 0))
        self.assertFalse(p.should_remind(datetime(2026, 1, 1, 11, 0)))

    def test_memory_governance(self):
        m = MemoryGovernance()
        self.assertEqual(m.add("k", "my password is x"), "private")
        self.assertEqual(m.add("a", "v1"), "stored")
        self.assertEqual(m.add("a", "v2"), "conflict_kept")
        self.assertIsNotNone(m.recall("a"))
        self.assertIsNotNone(m.recall("a:conflict"))
        self.assertTrue(m.delete("a"))
        self.assertIsNone(m.recall("a"))

    def test_persona_and_task(self):
        persona = Persona()
        self.assertEqual(persona.switch("work")["tone"], "concise")
        with self.assertRaises(ValueError):
            persona.switch("bogus")
        t = TaskProposal("call")
        with self.assertRaises(PermissionError):
            t.create()
        t.confirmed = True
        self.assertEqual(t.create()["status"], "created")


if __name__ == "__main__":
    unittest.main()
