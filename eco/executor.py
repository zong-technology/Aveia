"""Executor core (E264)."""


def action_status(action, confirmed, danger, second):
    if danger and not second:
        return "needs_second_confirmation"
    if not confirmed:
        return "proposal_only"
    return f"executed:{action}"


class Executor:
    def __init__(self):
        self.revoked = False
        self.nodes = {}

    def register(self, n, caps):
        self.nodes[n] = caps

    def execute(self, node, action, confirmed=False, danger=False, second=False):
        if self.revoked:
            return "blocked_revoked"
        if node not in self.nodes:
            return "rejected_unauthorized"
        return action_status(action, confirmed, danger, second)

    def revoke(self):
        self.revoked = True
