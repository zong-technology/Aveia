"""Session-scoped bridge from a conversation to the verified read toolchain."""

import os
import sqlite3
import stat
from copy import deepcopy
from dataclasses import dataclass
from threading import RLock
from time import monotonic
from uuid import uuid4

from .plan_rules import parse_checks, valid_filename
from .readonly_tools import LocalFileReadTool, ReadOnlyError
from .security import private_file
from .tools import ToolRegistry

TTL = 300
MAX_PENDING = 32


class PlanFiles(LocalFileReadTool):
    """Strict UTF-8, flat dedicated directory. Never resolve a link to establish the scope."""

    def __init__(self, root):
        self.root = root

    def list(self, rel="."):
        raise ReadOnlyError("directory listing disabled")

    def _read(self, rel, max_bytes=65536):
        if not valid_filename(rel) or self.root.is_junction() or self.root.is_symlink():
            raise ReadOnlyError("invalid plan path")
        path = self.root / rel
        before = private_file(path).lstat()
        if os.name == "posix":
            directory = os.open(self.root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
            try:
                fd = os.open(rel, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
            finally:
                os.close(directory)
        else:
            fd = os.open(path, os.O_RDONLY | os.O_BINARY)
        with os.fdopen(fd, "rb") as stream:
            info = os.fstat(fd)
            if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or not os.path.samestat(before, info)
                    or path.resolve(strict=True) != path or info.st_size > max_bytes):
                raise ReadOnlyError("invalid plan file")
            data = stream.read(max_bytes + 1)
            after = os.fstat(fd)
            if len(data) != info.st_size or after.st_size != info.st_size or after.st_mtime_ns != info.st_mtime_ns:
                raise ReadOnlyError("file changed during read")
            return data.decode("utf-8"), False


@dataclass(frozen=True)
class Pending:
    owner: str
    steps: list[dict]
    deadline: float


class LocalPlans:
    """One registry per permission grant. Keep neither requests nor results in chat history."""

    def __init__(self, store):
        self.store = store
        self.root = store.directory.resolve() / "plan-files"
        self.lock = RLock()
        self.registry = None
        self.revision = None
        self.pending = {}
        self.running = False

    def _expire(self):
        for pid, plan in list(self.pending.items()):
            if monotonic() >= plan.deadline:
                del self.pending[pid]
                self.registry.toolchain.cancel(pid, "expired")

    def _audit(self, event):
        self.store.audit_plan_event("checks-" + uuid4().hex, "tool.checks." + event, history=[])

    def permission(self):
        with self.lock:
            self._expire()
            return {"enabled": self.registry is not None, "revision": self.revision,
                    "directory": str(self.root), "pending_count": len(self.pending)}

    def set_permission(self, enabled):
        with self.lock:
            if enabled and self.registry is None:
                try:
                    self.root.mkdir(mode=0o700, exist_ok=True)
                except OSError:
                    raise PermissionError("无法创建专用核验目录") from None
                if self.root.is_symlink() or self.root.is_junction():
                    raise PermissionError("核验目录不可使用链接")
                registry = ToolRegistry(local_reader=PlanFiles(self.root), plan_store=self.store)
                self._audit("enabled")
                self.registry, self.revision = registry, uuid4().hex
            elif not enabled and self.registry is not None:
                registry, self.registry, self.revision = self.registry, None, None
                self.pending.clear()
                # Disable first, including when audit storage is unavailable.
                with registry.toolchain.gate:
                    revoked = registry.revoke_all()
                self._audit("disabled")
                if not revoked["ok"]:
                    raise sqlite3.IntegrityError("incomplete revocation audit")
            return self.permission()

    def propose(self, owner, text, revision):
        with self.lock:
            if not self.registry or self.revision != revision:
                self._audit("denied")
                raise PermissionError("权限已关闭或已变更，请重新打开本机核验")
            if not self.store.rows("SELECT id FROM conversations WHERE id=?", (owner,)):
                raise LookupError("会话不存在")
            self._expire()
            if len(self.pending) >= MAX_PENDING:
                raise ValueError("待确认计划已满，请先拒绝或撤销旧计划")
            try:
                if any(secret and secret in text for secret in self.store.provider_credentials()):
                    raise ValueError
            except ValueError:
                self._audit("blocked_credential")
                raise PermissionError("无法通过模型凭证检查") from None
            try:
                steps = parse_checks(text)
            except ValueError:
                self._audit("invalid")
                raise
            report = self.registry.toolchain.propose(steps)
            if report["state"] != "awaiting_confirmation":
                raise sqlite3.IntegrityError("plan proposal failed")
            self.pending[report["plan_id"]] = Pending(owner, steps, monotonic() + TTL)
            return {**report, "steps": deepcopy(steps), "expires_in": TTL}

    def decide(self, owner, pid, decision):
        with self.lock:
            self._expire()
            plan = self.pending.get(pid)
            if not plan or plan.owner != owner:
                raise LookupError("此会话没有该待确认计划，可能已处理、过期或撤销")
            registry = self.registry
            chain = registry.toolchain
            if decision.action == "reject":
                del self.pending[pid]
                return chain.cancel(pid, "rejected")
            if decision.steps != [step["name"] for step in plan.steps]:
                del self.pending[pid]
                chain.cancel(pid, "denied")
                raise PermissionError("须按顺序授权计划的每一步，请重新预览")
            if self.running:
                raise ValueError("正在执行另一份核验，请稍后再确认")
            self.running = True
            del self.pending[pid]

        def authorize(plan_id, step, attempt):
            with self.lock:
                return (registry is self.registry and pid == plan_id and attempt == 1
                        and monotonic() < plan.deadline and step.model_dump(exclude_unset=True) in plan.steps)

        try:
            result = chain.confirm(pid, authorize=authorize, max_retries=0)
            if result["state"] == "audit_failed":
                raise sqlite3.IntegrityError("plan audit failed")
            # Only proofs and states cross HTTP. Raw file contents never leave the service.
            return {**result, "results": {}}
        finally:
            with self.lock:
                self.running = False
