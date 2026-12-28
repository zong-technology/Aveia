"""Proactive companion + memory governance core (E234). Synthetic data."""

from datetime import time

from .privacy import classify
from .reminders import quiet_hours_active


def quiet_hour(hour, window=(22, 7)):
    start, end = window
    return quiet_hours_active(
        {
            "quiet_enabled": True,
            "quiet_start": time(start).isoformat(),
            "quiet_end": time(end).isoformat(),
        },
        time(hour),
    )


MODES = {"work": {"tone": "concise"}, "companion": {"tone": "warm"}, "professional": {"tone": "formal"}}


class ProactivePolicy:
    def __init__(self, quiet=(22, 7), daily_limit=3):
        self.quiet = quiet
        self.daily_limit = daily_limit
        self.sent = []

    def should_remind(self, now, importance="normal"):
        if quiet_hour(now.hour, self.quiet) and importance != "critical":
            return False
        today = [s for s in self.sent if s.date() == now.date()]
        if len(today) >= self.daily_limit and importance != "critical":
            return False
        return True

    def record(self, now):
        self.sent.append(now)


class MemoryGovernance:
    def __init__(self):
        self.items = {}

    def add(self, key, text, expires=None):
        private = classify(text) != "public"
        entry = {"text": text, "private": private, "expires": expires}
        if key in self.items and self.items[key]["text"] != text:
            self.items[key + ":conflict"] = entry  # keep both
            return "conflict_kept"
        self.items[key] = entry
        return "private" if private else "stored"

    def recall(self, key):
        return self.items.get(key)

    def delete(self, key):
        return self.items.pop(key, None) is not None

    def update(self, key, text):
        return self.add(key, text)

    def expiry_proposals(self, now):
        return [k for k, v in self.items.items() if v["expires"] and v["expires"] < now]


class Persona:
    def __init__(self):
        self.mode = "companion"

    def switch(self, mode):
        if mode not in MODES:
            raise ValueError(mode)
        self.mode = mode
        return MODES[mode]


class TaskProposal:
    def __init__(self, title):
        self.title = title
        self.confirmed = False

    def create(self):
        if not self.confirmed:
            raise PermissionError("task creation needs confirmation")
        return {"title": self.title, "status": "created"}
