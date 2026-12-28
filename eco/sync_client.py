"""Local synchronization simulation with explicit conflict handling."""

from .clients import ItemQueue
from .privacy import classify


class SyncClient(ItemQueue):
    queue_conflicts = True

    def __init__(self):
        super().__init__()
        self.revoked = False

    def push(self, idem, item, payload="", version=1, current=0):
        if self.revoked:
            return "blocked_revoked"
        if classify(payload) != "public":
            return "blocked_sensitive"
        return self._enqueue(idem, item, version, current)

    def delete(self, k):
        return "delete_not_propagated"

    def revoke(self):
        self.revoked = True
        self.queue.clear()


class SyncCompat(SyncClient):
    """Registry policy rejects conflicts before queuing."""

    queue_conflicts = False
