"""DeskBox authorized task chain + plan/execute/verify loop (E226)."""

import uuid
from copy import deepcopy
from dataclasses import dataclass, field

from .readonly_tools import ExecutionReceipt


class SimulatedDeskBoxEndpoint:
    """Stand-in for DeskBox; records executions for verification."""

    def __init__(self):
        self.executed = []

    def execute(self, capability, parameters):
        self.executed.append((capability, dict(parameters)))
        return {"capability": capability, "result": "ok", "echo": dict(parameters)}


@dataclass
class Proposal:
    id: str
    capability: str
    parameters: dict
    state: str = "awaiting_confirmation"
    receipt: object = None
    result: object = None


class DeskBoxTaskAdapter:
    """Proposal -> confirmation -> execution receipt state machine.
    Nothing executes before explicit confirmation."""

    def __init__(self, endpoint):
        self.endpoint = endpoint
        self.proposals = {}

    def propose(self, capability, parameters):
        p = Proposal(uuid.uuid4().hex, capability, deepcopy(parameters))
        self.proposals[p.id] = p
        return p

    def confirm(self, proposal_id):
        p = self.proposals[proposal_id]
        if p.state != "awaiting_confirmation":
            raise ValueError(f"cannot confirm from {p.state}")
        p.state = "running"
        try:
            p.result = self.endpoint.execute(p.capability, deepcopy(p.parameters))
            if p.result is None:
                raise ValueError("missing execution result")
            p.state = "succeeded"
            p.receipt = ExecutionReceipt("deskbox:" + p.capability, p.parameters, True, "executed")
        except Exception:
            p.state = "failed"
            p.receipt = ExecutionReceipt("deskbox:" + p.capability, p.parameters, False, "DeskBox 执行失败")
        return p

    def cancel(self, proposal_id):
        p = self.proposals[proposal_id]
        if p.state == "awaiting_confirmation":
            p.state = "cancelled"
        return p


@dataclass
class Step:
    name: str
    action: object
    verify: object = None
    state: str = "pending"
    attempts: int = 0
    error: str = ""


@dataclass
class TaskLoop:
    """Plan/execute/verify with retry, pause, cancel, human takeover mark."""

    steps: list = field(default_factory=list)
    max_retries: int = 2
    paused: bool = False
    cancelled: bool = False
    takeover: bool = False

    def pause(self):
        self.paused = True

    def resume(self):
        self.paused = False

    def cancel(self):
        self.cancelled = True

    def mark_takeover(self):
        self.takeover = True
        self.paused = True

    def run(self):
        for step in self.steps:
            if step.state in {"succeeded", "cancelled"}:
                continue
            if step.state == "failed":
                break
            while True:
                if self.cancelled:
                    step.state = "cancelled"
                    break
                if self.paused or self.takeover:
                    step.state = "paused"
                    break
                step.attempts += 1
                step.state = "running"
                try:
                    out = step.action()
                    if step.verify is not None and not step.verify(out):
                        raise ValueError("verification failed")
                    step.state = "succeeded"
                    step.error = ""
                    break
                except Exception:
                    step.error = "step failed"
                    if step.attempts > self.max_retries:
                        step.state = "failed"
                        break
                    step.state = "retrying"
            if step.state == "failed":
                break
        return self.steps
