"""Serial, one-shot read plans. Only the trusted host can supply authorization."""

import json
import sqlite3
from contextlib import suppress
from copy import deepcopy
from threading import RLock
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field

from .autonomy import topo_sort
from .delivery import Expectation
from .models import FunctionCall, InvalidToolCall
from .tools import READONLY_TOOL_NAMES, validate_readonly_call


class ReadStep(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", frozen=True)
    name: str = Field(min_length=1, max_length=64)
    tool: str = Field(min_length=1, max_length=128)
    args: dict[str, str]
    expect: Expectation
    deps: list[str] = Field(default_factory=list, max_length=32)

    def call(self):
        return FunctionCall(self.tool, json.dumps(self.args, ensure_ascii=False))

    @property
    def category(self):
        # Never persist host-defined tool names, labels or any arguments.
        return self.tool if self.tool in READONLY_TOOL_NAMES else "mcp"


class _Audit:
    def __init__(self, store):
        self.store = store
        self.plan_id = "read-" + uuid4().hex
        self.events = []

    def record(self, event):
        try:
            saved = self.store.audit_plan_event(self.plan_id, "tool.plan." + event, history=self.events)
        except sqlite3.Error:
            with suppress(sqlite3.Error):
                self.store.audit_plan_event(self.plan_id, "tool.plan.audit_failed")
            raise
        self.events.append(saved)


def _report(plan_id, state, steps=None, results=None):
    delivered = state == "delivered"
    return {
        "plan_id": plan_id,
        "state": state,
        "ok": delivered or state == "awaiting_confirmation",
        "verified": delivered,
        "steps": steps or [],
        "results": results if delivered else {},
    }


def _has_secret(value, credentials):
    items = [value] if isinstance(value, str) else value
    return any(secret and secret in item for secret in credentials for item in items)


class _CredentialBlocked(Exception):
    pass


class ToolChain:
    """Owned by one ToolRegistry. No callback supplied by a step is executable."""

    def __init__(self, registry, store, mcp):
        self.registry = registry
        self.store = store
        self.mcp = mcp
        self._pending = {}
        # The host may revoke between reads. Serialize claiming a proposal and
        # committing the terminal audit with revocation, never the tool I/O.
        self.gate = RLock()

    def _compile(self, steps):
        if not isinstance(steps, list) or not 1 <= len(steps) <= 32:
            raise ValueError("invalid plan size")
        parsed = []
        for data in steps:
            if not isinstance(data, dict):
                raise ValueError("invalid step")
            step = ReadStep.model_validate(deepcopy(data))
            if step.tool in self.registry._readonly:
                # Review exactly the normalized arguments the registry will use.
                params = validate_readonly_call(step.call())
                step = step.model_copy(update={"args": params})
            elif self.mcp and step.tool.startswith("mcp:"):
                self.mcp.validate(step.tool[4:], step.args)
            else:
                raise ValueError("unconfigured or non-read tool")
            if step.expect.same_as and step.expect.same_as not in step.deps:
                step.deps.append(step.expect.same_as)
            parsed.append(step)
        order = topo_sort((step.name, step.deps) for step in parsed)
        by_name = {step.name: step for step in parsed}
        return [by_name[name] for name in order]

    def propose(self, steps):
        audit = _Audit(self.store)
        state = "denied"
        if self.registry._allowed(True):
            try:
                ordered = self._compile(steps)
                state = "awaiting_confirmation"
            except (ValueError, InvalidToolCall):
                state = "rejected"
        try:
            audit.record(state)
        except sqlite3.Error:
            return _report(audit.plan_id, "audit_failed")
        if state == "awaiting_confirmation":
            self._pending[audit.plan_id] = (ordered, audit)
        return _report(audit.plan_id, state)

    def cancel(self, plan_id, reason):
        if reason not in {"rejected", "expired", "denied"}:
            raise ValueError("invalid cancellation")
        with self.gate:
            _, audit = self._pending.pop(plan_id)
            audit.record(reason)
            return _report(plan_id, reason)

    def revoke_pending(self):
        pending, self._pending = self._pending, {}
        audited = True
        for _, audit in pending.values():
            try:
                audit.record("revoked")
            except sqlite3.Error:
                audited = False
        return audited

    def confirm(self, plan_id, *, authorize=None, max_retries=1, credentials=()):
        """Consume once. authorize(plan_id, step_copy, attempt) must return exactly True."""
        with self.gate:
            pending = self._pending.pop(plan_id, None) if isinstance(plan_id, str) else None
        if pending is None:
            return _report(None, "rejected")
        ordered, audit = pending
        try:
            if type(max_retries) is not int or not 0 <= max_retries <= 2:
                audit.record("rejected")
                return _report(plan_id, "rejected")
            audit.record("confirmed")
            return self._run(ordered, audit, authorize, max_retries, set(credentials))
        except sqlite3.Error:
            # A lost audit write must never trigger a tool retry or release staged results.
            return _report(plan_id, "audit_failed")

    def _run(self, ordered, audit, authorize, retries, secrets):
        results, evidence, rows = {}, [], []
        state = "delivered"
        for number, step in enumerate(ordered, start=1):
            prefix = f"{number}.{step.category}"
            row = {"step": number, "tool": step.category, "attempts": 0, "state": "skipped"}
            rows.append(row)
            if state != "delivered":
                audit.record(f"{prefix}.skipped")
                continue
            for attempt in range(1, retries + 2):
                event = f"{prefix}.{attempt}"
                row["attempts"] = attempt
                outcome, receipt = self._attempt(step, audit, event, attempt, authorize, secrets)
                if outcome == "returned":
                    try:
                        proof = step.expect.verify(step.tool, receipt, results)
                    except UnicodeError:
                        proof = None
                    if proof is None:
                        outcome = "verify_failed"
                    elif _has_secret(receipt["result"], secrets):
                        outcome = "blocked_credential"
                    else:
                        results[step.name] = deepcopy(receipt["result"])
                        evidence.append(proof)
                        outcome = "verified"
                if outcome == "transient" and attempt <= retries:
                    audit.record(f"{event}.retry")
                    continue
                row["state"] = "failed" if outcome == "transient" else outcome
                audit.record(f"{event}.{row['state']}")
                if outcome != "verified":
                    state = row["state"]
                break
        if state == "delivered":
            if not self.registry._allowed(True):
                state = "revoked"
            else:
                try:
                    secrets.update(self.store.provider_credentials())
                    if any(_has_secret(value, secrets) for value in (*results, *results.values())):
                        state = "blocked_credential"
                except ValueError:
                    state = "blocked_credential"
        with self.gate:
            if state == "delivered" and not self.registry._allowed(True):
                state = "revoked"
            audit.record(state)
        if state == "delivered":
            for row, proof in zip(rows, evidence, strict=True):
                row["evidence"] = proof
        return _report(audit.plan_id, state, rows, results)

    def _attempt(self, step, audit, event, attempt, authorize, secrets):
        def permit(phase):
            if not self.registry._allowed(True) or not callable(authorize):
                return False
            try:
                granted = authorize(audit.plan_id, step.model_copy(deep=True), attempt)
            except Exception:
                return False
            if granted is not True or not self.registry._allowed(True):
                return False
            try:
                secrets.update(self.store.provider_credentials())
            except ValueError:
                raise _CredentialBlocked from None
            expected = next(iter(step.expect.model_dump(exclude_unset=True).values()))
            if _has_secret([step.name, *step.args.values()], secrets) or _has_secret(expected, secrets):
                raise _CredentialBlocked
            audit.record(f"{event}.{phase}_authorized")
            return self.registry._allowed(True)

        try:
            if step.tool in READONLY_TOOL_NAMES:
                if not permit("read"):
                    raise PermissionError
                receipt = self.registry.dispatch(step.call(), authorized=True, credentials=secrets)
            else:
                text = self.mcp.call(step.tool[4:], step.args, permit=permit, credentials=secrets)
                receipt = self.registry._receipt(step.tool, True, "succeeded", "", text)
        except _CredentialBlocked:
            return "blocked_credential", None
        except PermissionError:
            return ("denied" if self.registry._allowed(True) else "revoked"), None
        except (ValueError, OSError):
            return "failed", None
        if not self.registry._allowed(True):
            return "revoked", None
        if (
            isinstance(receipt, dict)
            and receipt.get("tool") == step.tool
            and receipt.get("state") == "failed"
            and receipt.get("ok") is False
        ):
            retry = step.tool in READONLY_TOOL_NAMES and receipt.get("retryable") is True
            return ("transient" if retry else "failed"), None
        return "returned", receipt
