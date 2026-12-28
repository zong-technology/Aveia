"""Cross-client catalog + unified access core (E240). Simulated endpoints."""

CAPS = {
    "windows": {"screen", "voice", "files"},
    "iphone": {"voice", "push"},
    "android": {"voice", "push"},
    "macos": {"screen", "voice"},
    "linux": {"screen", "files"},
    "web": {"chat"},
    "esp": {"voice", "expression"},
}


def clients_for(cap):
    return sorted(k for k, v in CAPS.items() if cap in v)


class Session:
    def __init__(self):
        self.revoked = set()
        self.queue = []
        self.online = True

    def revoke(self, device):
        self.revoked.add(device)

    def send(self, device, item):
        if device in self.revoked:
            raise PermissionError("revoked")
        if not self.online:
            self.queue.append((device, item))
            return "queued_offline"
        return "sent"

    def reconnect(self):
        self.online = True
        sent = [item for device, item in self.queue if device not in self.revoked]
        self.queue.clear()
        return sent


class SharedState:
    def __init__(self):
        self.data = {}
        self.seen = set()

    def sync(self, key, value, version, idem):
        if idem in self.seen:
            return "duplicate"
        self.seen.add(idem)
        cur = self.data.get(key)
        if cur and cur[1] == version and cur[0] != value:
            self.data[key + ":conflict"] = (value, version)
            return "conflict_kept_both"
        self.data[key] = (value, version)
        return "ok"


class ItemQueue:
    """Shared idempotency and conflict policy for in-memory sync adapters."""

    queue_conflicts = False

    def __init__(self):
        self.queue = []
        self.seen = set()
        self.conflicts = []

    def _enqueue(self, idem, item, version, current):
        if idem in self.seen:
            return "duplicate"
        if version == current:
            self.conflicts.append(item)
            if not self.queue_conflicts:
                return "conflict"
        self.seen.add(idem)
        self.queue.append(item)
        return "ok"

    def replay(self):
        queued, self.queue = self.queue, []
        return queued


class Clients(ItemQueue):
    def __init__(self):
        super().__init__()
        self.revoked = set()

    def catalog(self, granted, items):
        return sorted(x for x in items if x in granted and x not in self.revoked)

    def push(self, idem, item, version=1, current=0):
        if item in self.revoked:
            return "blocked_revoked"
        return self._enqueue(idem, item, version, current)

    def revoke(self, x):
        self.revoked.add(x)
        self.queue = [item for item in self.queue if item != x]


class ClientsCompat(Clients):
    """Compatibility policy keeps both versions in the local queue."""

    queue_conflicts = True
