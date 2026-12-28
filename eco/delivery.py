"""Autonomous task delivery + result verification core (E255)."""

import hashlib
import json

from pydantic import BaseModel, ConfigDict, Field, model_validator


def receipt_succeeded(receipt):
    """A proposal can have ok=True without having executed anything."""
    return (
        isinstance(receipt, dict)
        and receipt.get("ok") is True
        and receipt.get("state") == "succeeded"
        and receipt.get("truncated", False) is False
        and receipt.get("result") is not None
    )


class Expectation(BaseModel):
    """One explicit acceptance criterion. Preserve whitespace in expected text."""

    model_config = ConfigDict(strict=True, extra="forbid", frozen=True)
    equals: str | list[str] | None = None
    contains: str | None = Field(default=None, min_length=1)
    sha256: str | None = Field(default=None, pattern="^[a-f0-9]{64}$")
    same_as: str | None = Field(default=None, min_length=1)

    @model_validator(mode="after")
    def one_check(self):
        if len(self.model_fields_set) != 1 or getattr(self, next(iter(self.model_fields_set))) is None:
            raise ValueError("one check required")
        return self

    def verify(self, tool, receipt, previous):
        """Return evidence for a verified text or directory read, never the raw content."""
        if not receipt_succeeded(receipt) or receipt.get("tool") != tool:
            return None
        value = receipt["result"]
        if isinstance(value, str):
            kind, data = "text", value
        elif isinstance(value, list) and all(isinstance(item, str) for item in value):
            kind, data = "entries", json.dumps(value, ensure_ascii=False, separators=(",", ":"))
        else:
            return None
        digest = hashlib.sha256(data.encode("utf-8")).hexdigest()
        if self.equals is not None:
            passed = value == self.equals
        elif self.contains is not None:
            passed = self.contains in value
        elif self.same_as is not None:
            passed = value == previous.get(self.same_as)
        else:
            passed = kind == "text" and digest == self.sha256
        if passed:
            return {"kind": kind, "sha256": digest, "check": next(iter(self.model_fields_set))}
        return None


class Delivery:
    def __init__(self):
        self.receipts = []
        self.takeover = False
        self.attempts = 0

    def verify(self, expected, actual):
        ok = expected == actual
        self.receipts.append(("pass" if ok else "fail", expected))
        return ok

    def _attempt(self, fn, expected, index):
        return self.verify(expected, fn(index))

    def run(self, fn, expected, max_retries=2):
        for i in range(max_retries + 1):
            if self.takeover:
                return "blocked_takeover"
            self.attempts += 1
            if self._attempt(fn, expected, i):
                return "delivered"
        return "failed_takeover"

    def report(self):
        return {
            "attempts": self.attempts,
            "receipts": len(self.receipts),
            "evidence": "simulated",
            "note": "no claim versus Skydive",
        }


class DeliveryCompat(Delivery):
    """Compatibility API takes a zero-argument callback and records actuals."""

    def verify(self, expected, actual):
        return "pass" if expected == actual else "fail"

    def _attempt(self, fn, expected, index):
        actual = fn()
        self.receipts.append(actual)
        return self.verify(expected, actual) == "pass"

    def report(self):
        return {**super().report(), "receipts": list(self.receipts)}
