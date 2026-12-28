import unittest

from eco.embodiment import CarrierDevice, CarrierRegistry, VisionFrameGate, VoiceSession


class EmbodimentCoreTests(unittest.TestCase):
    def test_barge_in_and_consent(self):
        v = VoiceSession()
        self.assertFalse(v.start_listening())
        v.grant_consent()
        self.assertTrue(v.start_listening())
        v.think()
        self.assertTrue(v.speak("hi"))
        self.assertTrue(v.barge_in())
        self.assertEqual(v.state, "listening")
        self.assertEqual(v.avatar, "listening")
        v.mute()
        self.assertEqual(v.state, "idle")
        v.human_takeover()
        self.assertFalse(v.speak("x"))

    def test_vision_gate(self):
        g = VisionFrameGate(sensitive_regions=["password-field"])
        self.assertIsNone(g.process(1))
        self.assertEqual(g.dropped, 1)
        g.consent = True
        out = g.process(2, regions_hit=["password-field", "desk"])
        self.assertEqual(out["masked"], ["password-field"])

    def test_carrier_lifecycle(self):
        d = CarrierDevice("eye-1", "esp8266", power="usb")
        reg = CarrierRegistry()
        reg.register(d)
        self.assertFalse(d.set_expression("happy"))
        d.heartbeat(now=100)
        self.assertTrue(d.set_expression("happy"))
        self.assertTrue(d.check_timeout(now=200, timeout=30))
        self.assertFalse(d.online)
        self.assertTrue(d.reconnect(now=201))
        self.assertEqual(reg.sync_avatar("listening"), {"eye-1": True})
        with self.assertRaises(ValueError):
            CarrierDevice("x", "unknown")


if __name__ == "__main__":
    unittest.main()
