import unittest

from eco.carrier import Carrier, gate


class CarrierTests(unittest.TestCase):
    def test_heartbeat_queue(self):
        c = Carrier()
        self.assertEqual(c.send("hi"), "queued_offline")
        self.assertEqual(c.reconnect(), ["hi"])
        self.assertTrue(c.heartbeat())

    def test_obstacle_takeover(self):
        c = Carrier()
        c.heartbeat()
        self.assertEqual(c.move(obstacle=True), "stopped")
        c.take_over()
        self.assertEqual(c.move(), "stopped")
        with self.assertRaises(PermissionError):
            c.send("x")

    def test_expression_gate(self):
        c = Carrier()
        c.heartbeat()
        self.assertEqual(c.set_expression("smile"), "smile")
        self.assertEqual(gate(True, False), "cross_compiled_only")
        self.assertEqual(gate(True, True), "physical_pass")


if __name__ == "__main__":
    unittest.main()
