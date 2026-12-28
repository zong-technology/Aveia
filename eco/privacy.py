"""Privacy tiers and authorization core (E249)."""

from .memory import is_sensitive, normalized


def classify(text):
    t = normalized(text)
    if is_sensitive(text) or "token" in t:
        return "sensitive"
    if "private" in t or "私人" in t:
        return "private"
    return "public"


def filter_context(items):
    return [i for i in items if classify(str(i)) == "public"]


def redact(message):
    return message if classify(message) == "public" else "***"


class Consent:
    def __init__(self):
        self.granted = set()
        self.paused = False
        self.takeover = False
        self.audit = []

    def grant(self, scope):
        self.granted.add(scope)

    def revoke(self, scope):
        self.granted.discard(scope)

    def check(self, scope):
        if self.takeover:
            raise PermissionError("human_takeover")
        if self.paused:
            raise PermissionError("paused")
        if scope not in self.granted:
            raise PermissionError("revoked_or_ungranted")
        return True

    def log(self, msg):
        clean = redact(msg)
        self.audit.append(clean)
        return clean


class Privacy:
    def __init__(self):
        self.revoked = False
        self.paused = False
        self.takeover = False

    classify = staticmethod(classify)
    context = staticmethod(filter_context)
    audit = staticmethod(redact)

    def check(self):
        if self.revoked:
            return "blocked_revoked"
        if self.paused or self.takeover:
            return "blocked_paused_takeover"
        return "ok"

    def revoke(self):
        self.revoked = True

    def pause(self):
        self.paused = True
