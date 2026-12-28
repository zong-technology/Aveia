"""Assistant core (E258)."""

from collections import Counter

from .proactive import quiet_hour


class Assistant:
    def __init__(self):
        self.revoked = False

    def aggregate(self, items):
        return dict(Counter(items))

    def propose(self, action, confirmed=False):
        if self.revoked:
            return "blocked_revoked"
        return "executed:" + action if confirmed else "proposal_only"

    def quiet(self, hour):
        return quiet_hour(hour)

    def revoke(self):
        self.revoked = True
