"""Unified tool dispatch + MCP/API registry core (E243)."""

from .privacy import classify
from .privacy import filter_context as filter_context

READ_TOOLS = {"read_local_file", "read_github_file", "browser_read", "screen_locate"}
WRITE_TOOLS = {"create_local_task", "deskbox_action", "app_action"}


class Registry:
    def __init__(self):
        self.tools = {}
        self.revoked = set()

    def register(self, name, scope, key_ref=None):
        if key_ref and ("sk-" in key_ref or key_ref.startswith("Bearer ")):
            raise ValueError("key_ref_only")
        self.tools[name] = {"scope": scope, "key_ref": key_ref}

    def revoke(self, name):
        self.revoked.add(name)


def dispatch(call, registry, handlers, confirmed=False):
    name = call.get("name")
    if name in registry.revoked:
        return {"status": "rejected_revoked", "name": name}
    scope = "read" if name in READ_TOOLS else "write"
    if name not in READ_TOOLS | WRITE_TOOLS or registry.tools.get(name, {}).get("scope") != scope:
        return {"status": "rejected_unauthorized", "name": name}
    if name in WRITE_TOOLS and not confirmed:
        return {"status": "proposal", "name": name, "executed": False}
    result = handlers[name](call.get("args", {}))
    return {"status": "ok", "name": name, "result": result, "receipt": True}


class Dispatch:
    READ = {"read_file", "browser_get", "screen_read"}
    WRITE = {"write_file", "deskbox_write"}

    def __init__(self):
        self.revoked = set()
        self.receipts = []

    def revoke(self, t):
        self.revoked.add(t)

    def run(self, tool, ctx=""):
        if tool in self.revoked:
            return "rejected_revoked"
        if classify(ctx) != "public":
            return "blocked_sensitive"
        if tool in self.WRITE:
            return "proposal_only"
        if tool not in self.READ:
            return "rejected_unauthorized"
        self.receipts.append(tool)
        return "ok"
