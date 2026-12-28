"""Multimodal voice/vision session core (E252)."""


class Session:
    def __init__(self):
        self.consent = False
        self.muted = False
        self.speaking = False
        self.avatar = "idle"
        self.revoked = False

    def grant(self):
        self.consent = True

    def revoke(self):
        self.revoked = True
        self.consent = False
        self.speaking = False
        self.avatar = "idle"

    def speak(self, text):
        if self.revoked:
            raise PermissionError("revoked_stop")
        if not self.consent or self.muted:
            return "blocked"
        self.speaking = True
        self.avatar = "speaking"
        return "speaking"

    def barge_in(self):
        self.speaking = False
        self.avatar = "listening" if self.consent and not self.revoked and not self.muted else "idle"
        return "interrupted"

    def frame(self, regions):
        if not self.consent or self.revoked:
            raise PermissionError("frame_unauthorized")
        return [("masked" if r == "sensitive" else r) for r in regions]


class SessionCompat(Session):
    """Compatibility return codes with the same revocation gate."""

    def speak(self, text=None):
        return "blocked" if self.revoked else super().speak(text)

    def barge(self):
        return self.barge_in()

    def frame(self, authorized, sensitive=False):
        if not authorized or self.revoked:
            return "rejected"
        return "masked" if sensitive else "ok"

    def revoke(self):
        super().revoke()
        return "revoked"
