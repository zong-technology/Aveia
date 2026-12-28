"""Carrier state simulation only. No hardware or actuator calls."""


class Carrier:
    def __init__(self, kind="esp32-s3"):
        if kind not in ("esp32-s3", "esp8266"):
            raise ValueError("unknown_carrier")
        self.kind = kind
        self.online = False
        self.expression = "idle"
        self.queue = []
        self.takeover = False
        self.power = "usb"

    def heartbeat(self):
        self.online = True
        return True

    def reconnect(self):
        self.online = True
        q = self.queue
        self.queue = []
        return q

    def send(self, msg):
        if self.takeover:
            raise PermissionError("takeover")
        if not self.online:
            self.queue.append(msg)
            return "queued_offline"
        return "sent"

    def set_expression(self, e):
        if not self.online or self.takeover:
            raise PermissionError("offline or taken over")
        self.expression = e
        return e

    def move(self, obstacle=False):
        if not self.online or obstacle or self.takeover:
            return "stopped"
        return "moving"

    def take_over(self):
        self.takeover = True
        self.queue.clear()


def gate(cross_compiled, physical):
    return "physical_pass" if physical else ("cross_compiled_only" if cross_compiled else "not_ready")


class CarrierCompat(Carrier):
    """Compatibility return codes over the same simulated carrier state."""

    def heartbeat(self, ok=True):
        self.online = ok
        return "online" if ok else "offline"

    def send(self, msg):
        if self.takeover:
            return "blocked_takeover"
        return "queued" if super().send(msg) == "queued_offline" else "sent"

    def express(self, e):
        if self.takeover:
            return "blocked_takeover"
        return self.set_expression(e) if self.online else "offline"

    def move(self, obstacle=False):
        if self.takeover:
            return "blocked_takeover"
        return "stopped_obstacle" if obstacle else super().move()

    def gate(self, cross_compiled, physical):
        status = gate(cross_compiled, physical)
        return "cross_compiled_not_physical" if status == "cross_compiled_only" else status
