"""Screen understanding + app action authorization core (E231). Simulated executor."""

import hashlib

from .executor import action_status

DANGEROUS = {"delete", "send", "pay", "install", "shutdown"}


class ScreenGate:
    def __init__(self):
        self.consent = False

    def capture(self, frame: bytes, sensitive=()):
        if not self.consent:
            raise PermissionError("screen consent required")
        masked = frame
        for region in sensitive:
            masked = masked.replace(region, b"[MASKED]")
        return {"frame": masked, "hash": hashlib.sha256(masked).hexdigest(), "masked": len(sensitive)}


def find_element(tree, role=None, label=None):
    stack = [tree]
    while stack:
        node = stack.pop()
        if (role is None or node.get("role") == role) and (label is None or node.get("label") == label):
            return node
        stack.extend(node.get("children", []))
    return None


class AppAction:
    def __init__(self, kind, target, executor):
        self.kind, self.target, self.executor = kind, target, executor
        self.state = "awaiting"
        self.confirmations = 0
        self.receipt = None
        self.undone = False

    @property
    def dangerous(self):
        return self.kind.strip().lower() in DANGEROUS

    def confirm(self):
        if self.state != "awaiting":
            return self.state
        self.confirmations += 1
        needed = 2 if self.dangerous else 1
        if self.confirmations >= needed:
            self.state = "confirmed"
        return self.state

    def execute(self):
        if self.state != "confirmed":
            raise PermissionError("action not confirmed")
        self.state = "running"
        try:
            result = self.executor(self.kind, self.target)
        except Exception:
            self.state = "failed"
            raise
        self.state = "executed"
        self.receipt = {
            "kind": self.kind,
            "target": self.target,
            "result": result,
            "hash": hashlib.sha256(f"{self.kind}|{self.target}|{result}".encode()).hexdigest(),
        }
        return self.receipt

    def undo(self):
        if self.state != "executed":
            return False
        self.executor("undo", self.target)
        self.undone = True
        self.state = "undone"
        return True

    def cancel(self):
        if self.state in ("awaiting", "confirmed"):
            self.state = "cancelled"
            return True
        return False


class ActionController:
    def __init__(self):
        self.paused = False
        self.taken_over = False
        self.actions = []

    def propose(self, kind, target, executor):
        if self.taken_over:
            raise PermissionError("human takeover")
        action = AppAction(kind, target, executor)
        self.actions.append(action)
        return action

    def run(self, action):
        if self.paused or self.taken_over:
            raise PermissionError("paused/taken over")
        return action.execute()


class Screen:
    """Compatibility status API. This simulation never invokes a handler."""

    def __init__(self):
        self.revoked = False
        self.authorized = False

    def frame(self):
        return "ok" if self.authorized and not self.revoked else "rejected"

    def act(self, action, confirmed=False, danger=False, second=False):
        if self.revoked:
            return "blocked_revoked"
        return action_status(action, confirmed, danger, second)

    def revoke(self):
        self.revoked = True
