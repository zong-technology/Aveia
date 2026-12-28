"""Voice session, vision frame consent and ESP carrier protocol core (E228). Simulated devices only."""

from __future__ import annotations

import time


class VoiceSession:
    def __init__(self, consent=False):
        self.state = "idle"
        self.consent = consent
        self.muted = False
        self.takeover = False
        self.avatar = "idle"
        self.spoken = []

    def grant_consent(self):
        self.consent = True

    def revoke_consent(self):
        self.consent = False
        self.state = "idle"
        self.avatar = "idle"

    @property
    def active(self):
        return self.consent and not self.muted and not self.takeover

    def start_listening(self):
        if not self.active:
            return False
        self.state = "listening"
        self.avatar = "listening"
        return True

    def think(self):
        if self.active:
            self.state = "thinking"
            self.avatar = "thinking"

    def speak(self, text):
        if not self.active:
            return False
        self.state = "speaking"
        self.avatar = "speaking"
        self.spoken.append(text)
        return True

    def barge_in(self):
        """Interrupt playback immediately and return to listening."""
        interrupted = self.state == "speaking"
        self.state = "listening" if self.active else "idle"
        self.avatar = self.state
        return interrupted

    def cancel(self):
        self.state = "idle"
        self.avatar = "idle"

    def mute(self):
        self.muted = True
        self.cancel()

    def human_takeover(self):
        self.takeover = True
        self.cancel()


class VisionFrameGate:
    def __init__(self, consent=False, sensitive_regions=()):
        self.consent = consent
        self.regions = list(sensitive_regions)
        self.dropped = 0

    def process(self, frame_id, regions_hit=()):
        if not self.consent:
            self.dropped += 1
            return None
        masked = [r for r in regions_hit if r in self.regions]
        return {"frame": frame_id, "masked": masked, "kept": True}


class CarrierDevice:
    def __init__(self, device_id, kind, power="usb"):
        if kind not in ("esp32-s3", "esp8266"):
            raise ValueError("unknown carrier kind")
        self.device_id = device_id
        self.kind = kind
        self.power = power
        self.last_heartbeat = None
        self.expression = "idle"
        self.online = False

    def heartbeat(self, now=None):
        self.last_heartbeat = time.time() if now is None else now
        self.online = True

    def check_timeout(self, now, timeout=30):
        if self.last_heartbeat is None or now - self.last_heartbeat > timeout:
            self.online = False
            return True
        return False

    def reconnect(self, now):
        self.heartbeat(now)
        return self.online

    def set_expression(self, expression):
        if not self.online:
            return False
        self.expression = expression
        return True


class CarrierRegistry:
    def __init__(self):
        self.devices = {}

    def register(self, device):
        self.devices[device.device_id] = device
        return device

    def sync_avatar(self, expression):
        return {d_id: d.set_expression(expression) for d_id, d in self.devices.items()}
