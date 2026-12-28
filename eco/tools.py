from collections.abc import Callable
from copy import deepcopy
from dataclasses import dataclass
from typing import Literal
from urllib.parse import unquote
from uuid import uuid4

from pydantic import Field, ValidationError

from .autonomy import BLOCKED_RESULTS, Planner, topo_sort
from .models import InvalidToolCall
from .settings import Input, TaskDetails

CREATE_TASK = "create_local_task"
CREATE_TASK_SPEC = {
    "type": "function",
    "function": {
        "name": CREATE_TASK,
        "description": (
            "根据当前用户消息明确提出的需求，提议新增一条本机待办。确认前不会创建。"
            "只填写用户明确提供的信息。截止日期使用 YYYY-MM-DD，提醒时间须带时区。"
            "日期或时区不明确时先询问。不要从历史或记忆推断待办详情。"
        ),
        "parameters": TaskDetails.model_json_schema(),
    },
}


def validate_task_call(call, credentials):
    if call.name != CREATE_TASK:
        raise InvalidToolCall("本轮只允许提议新增本机待办")
    try:
        details = TaskDetails.model_validate_json(call.arguments, strict=True)
    except (ValidationError, OverflowError):
        raise InvalidToolCall("待办提议的标题、日期或提醒时间无效，可重新提议或手动新建待办") from None
    if any(secret and (secret in details.title or secret in details.notes) for secret in credentials):
        raise InvalidToolCall("待办提议包含模型凭证，已拦截")
    return details.model_dump(mode="json")


READ_LOCAL_FILE = "read_local_file"
READ_GITHUB_FILE = "read_github_file"
READ_WEB_PAGE = "read_web_page"
WRITE_TOOL_NAMES = frozenset({CREATE_TASK})


class LocalRead(Input):
    path: str = Field(min_length=1)
    op: Literal["read", "list"] = "read"


class RepositoryRead(Input):
    repo: str = Field(min_length=1)
    path: str = Field(min_length=1)


class WebRead(Input):
    url: str = Field(min_length=1)


_READ_INPUTS = {READ_LOCAL_FILE: LocalRead, READ_GITHUB_FILE: RepositoryRead, READ_WEB_PAGE: WebRead}
READONLY_TOOL_NAMES = frozenset(_READ_INPUTS)


def _read_spec(name, description):
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": _READ_INPUTS[name].model_json_schema(),
        },
    }


READONLY_SPECS = [
    _read_spec(READ_LOCAL_FILE, "只读读取授权目录内的本机文件或列目录。"),
    _read_spec(READ_GITHUB_FILE, "只读读取授权 GitHub 仓库文件或目录。"),
]
BROWSER_SPEC = _read_spec(READ_WEB_PAGE, "只读读取白名单域名网页文本。")


def validate_readonly_call(call, credentials=()):
    schema = _READ_INPUTS.get(call.name)
    if schema is None:
        raise InvalidToolCall("只允许授权只读工具，写操作须提议确认")
    try:
        params = schema.model_validate_json(call.arguments, strict=True).model_dump(exclude_unset=True)
    except ValidationError:
        raise InvalidToolCall("只读工具参数无效") from None
    values = list(params.values())
    if call.name == READ_WEB_PAGE:
        values.append(unquote(params["url"]))
    if any(secret and secret in value for secret in credentials for value in values):
        raise InvalidToolCall("参数包含模型凭证，已拦截")
    return params


@dataclass(frozen=True)
class _PlanAction:
    action_id: str
    executor: Callable
    expected: object


class ToolRegistry:
    """Optional in-process tools for a trusted caller, separate from the chat API.

    Callers provide the authorization decision and credential set. Only
    configured readers can do I/O. Opt into verified reads with plan_store.
    The legacy plan callbacks and device adapters remain simulations.
    """

    def __init__(
        self,
        local_root=None,
        allowed_repos=(),
        allowed_domains=(),
        deskbox_endpoint=None,
        browser_fetcher=None,
        github_opener=None,
        *,
        plan_store=None,
        mcp=None,
        local_reader=None,
    ):
        from .assistant import Assistant
        from .browser_tools import BrowserReadTool
        from .carrier import Carrier
        from .clients import Clients
        from .delivery import Delivery
        from .dispatch import Dispatch
        from .executor import Executor
        from .multimodal import Session
        from .privacy import Privacy
        from .readonly_tools import GitHubReadTool, LocalFileReadTool
        from .screen_tools import ActionController, ScreenGate
        from .sync_client import SyncCompat
        from .task_loop import DeskBoxTaskAdapter

        self._readonly = {}
        if local_reader is not None:
            if local_root is not None:
                raise ValueError("configure one local reader")
            self._readonly[READ_LOCAL_FILE] = local_reader
        elif local_root is not None:
            self._readonly[READ_LOCAL_FILE] = LocalFileReadTool(local_root)
        if allowed_repos:
            self._readonly[READ_GITHUB_FILE] = GitHubReadTool(allowed_repos, opener=github_opener)
        if allowed_domains:
            self._readonly[READ_WEB_PAGE] = BrowserReadTool(allowed_domains, fetcher=browser_fetcher)
        self.deskbox = DeskBoxTaskAdapter(deskbox_endpoint) if deskbox_endpoint else None
        self.planner = Planner()
        self.delivery = Delivery()
        self.assistant = Assistant()
        self._plans = {}
        self.screen_gate = ScreenGate()
        self.actions = ActionController()
        self.executor = Executor()
        self.session = Session()
        self.carrier = Carrier()
        self._pending_actions = {}
        self.privacy = Privacy()
        self.dispatch_core = Dispatch()
        self.clients = Clients()
        self.sync_client = SyncCompat()
        self._chains = {}
        self.toolchain = None
        if plan_store is not None:
            from .toolchain import ToolChain

            self.toolchain = ToolChain(self, plan_store, mcp)

    def _allowed(self, authorized):
        return authorized is True and not self.assistant.revoked and self.privacy.check() == "ok"

    def specs(self):
        out = [CREATE_TASK_SPEC]
        for spec in READONLY_SPECS + [BROWSER_SPEC]:
            if spec["function"]["name"] in self._readonly:
                out.append(spec)
        return deepcopy(out)

    def names(self):
        return [s["function"]["name"] for s in self.specs()]

    @staticmethod
    def _receipt(tool, ok, state, summary, result=None):
        return {"tool": tool, "ok": ok, "state": state, "summary": summary, "result": result}

    def dispatch(self, call, authorized=True, credentials=()):
        """call: object with .name/.arguments (JSON str). Unified receipt."""
        if not self._allowed(authorized):
            return self._receipt(call.name, False, "denied", "未授权拒绝")
        if call.name in WRITE_TOOL_NAMES:
            try:
                proposal = validate_task_call(call, credentials)
            except InvalidToolCall as exc:
                return self._receipt(call.name, False, "rejected", str(exc))
            return self._receipt(call.name, True, "awaiting_confirmation", "写工具仅提议，确认前不执行", proposal)
        if call.name not in self._readonly:
            return self._receipt(call.name, False, "proposal_required", "非白名单/写工具须走提议确认，不直接执行")
        try:
            params = validate_readonly_call(call, credentials)
        except InvalidToolCall as exc:
            return self._receipt(call.name, False, "rejected", str(exc))
        tool = self._readonly[call.name]
        result, receipt = tool.execute(params["url"] if call.name == READ_WEB_PAGE else params)
        if receipt.tool != call.name:
            return self._receipt(call.name, False, "rejected", "回执与请求工具不符")
        response = self._receipt(call.name, receipt.ok, "succeeded" if receipt.ok else "failed", receipt.summary, result)
        response.update(receipt.flags())
        return response

    def propose_deskbox(self, capability, parameters, authorized=True):
        """Two-step loop entry: proposal only until confirm_deskbox."""
        if not self._allowed(authorized) or self.deskbox is None:
            return self._receipt("deskbox:" + capability, False, "denied", "未授权或未接 DeskBox 端点")
        p = self.deskbox.propose(capability, parameters)
        return self._receipt("deskbox:" + capability, True, p.state, "已提议，确认前不执行", {"proposal_id": p.id})

    def confirm_deskbox(self, proposal_id, authorized=True):
        if not self._allowed(authorized) or self.deskbox is None:
            return self._receipt("deskbox", False, "denied", "未授权或未接 DeskBox 端点")
        try:
            p = self.deskbox.confirm(proposal_id)
        except (KeyError, ValueError):
            return self._receipt("deskbox", False, "rejected", "未知或已处理的提议")
        return self._receipt(
            "deskbox:" + p.capability, p.state == "succeeded", p.state, p.receipt.summary if p.receipt else "", p.result
        )

    def propose_plan(self, steps, authorized=True):
        """Plan proposal only: executor is never called before confirm."""
        if not self._allowed(authorized):
            return self._receipt("plan", False, "denied", "未授权/已撤销拒绝")
        try:
            snapshot = deepcopy(list(steps))
            if not snapshot or not all(
                isinstance(step, dict) and isinstance(step.get("action"), str) for step in snapshot
            ):
                raise ValueError("empty or invalid plan")
            topo_sort((step["name"], step.get("deps", ())) for step in snapshot)
        except (KeyError, TypeError, ValueError):
            return self._receipt("plan", False, "rejected", "计划步骤或依赖无效")
        plan_id = f"plan-{uuid4().hex}"
        self._plans[plan_id] = snapshot
        return self._receipt("plan", True, "awaiting_confirmation", "计划已提议，确认前零执行", {"plan_id": plan_id})

    def confirm_plan(self, plan_id, executor, expected=None, authorized=True):
        """Confirm then execute via Planner; Delivery verifies expected."""
        if not self._allowed(authorized):
            return self._receipt("plan", False, "denied", "未授权/已撤销拒绝")
        if plan_id in self._chains:
            return self._receipt("plan", False, "rejected", "须同时确认对应动作")
        steps = self._plans.pop(plan_id, None)
        if steps is None:
            return self._receipt("plan", False, "rejected", "未知计划")
        results = self.planner.run(steps, executor, permitted=lambda: self._allowed(authorized))
        verified = None
        if expected is not None:
            verified = self.delivery.verify(expected, results)
        failure = next((value for value in results.values() if value in BLOCKED_RESULTS), None)
        state = failure or ("verify_failed" if verified is False else "succeeded")
        ok = state == "succeeded"
        return self._receipt(
            "plan",
            ok,
            state,
            "确认后执行并校验" if ok else "执行/校验失败，待接管",
            {"results": results, "verified": verified, "report": self.planner.make_report()},
        )

    def revoke(self):
        self.revoke_all()

    def capture_frame(self, frame, sensitive=(), authorized=True):
        if not self._allowed(authorized):
            return self._receipt("capture_frame", False, "denied", "未授权拒绝")
        try:
            out = self.screen_gate.capture(frame, sensitive)
        except PermissionError as exc:
            return self._receipt("capture_frame", False, "denied", str(exc))
        return self._receipt("capture_frame", True, "ok", f"masked={out['masked']}", out)

    def propose_action(self, kind, target, executor, authorized=True):
        if not self._allowed(authorized):
            return self._receipt("propose_action", False, "denied", "未授权拒绝")
        try:
            action = self.actions.propose(kind, deepcopy(target), executor)
        except PermissionError as exc:
            return self._receipt("propose_action", False, "denied", str(exc))
        aid = f"action-{uuid4().hex}"
        self._pending_actions[aid] = action
        return self._receipt(
            "propose_action",
            True,
            "awaiting_confirmation",
            "危险操作需二次确认" if action.dangerous else "待确认",
            {"action_id": aid, "dangerous": action.dangerous},
        )

    def confirm_action(self, action_id, authorized=True):
        if any(chain.action_id == action_id for chain in self._chains.values()):
            return self._receipt("confirm_action", False, "rejected", "须同时确认对应计划")
        action = self._pending_actions.get(action_id)
        if not self._allowed(authorized) or action is None:
            return self._receipt("confirm_action", False, "denied", "未授权或未知动作")
        state = action.confirm()
        if state != "confirmed":
            return self._receipt(
                "confirm_action", True, "awaiting_confirmation", "危险操作需二次确认", {"action_id": action_id}
            )
        del self._pending_actions[action_id]
        try:
            receipt = self.actions.run(action)
        except PermissionError:
            return self._receipt("confirm_action", False, "denied", "动作已暂停或接管")
        except Exception:
            return self._receipt("confirm_action", False, "failed", "动作执行失败")
        return self._receipt("confirm_action", True, "executed", "已执行", receipt)

    def speak(self, text, authorized=True):
        if not self._allowed(authorized):
            return self._receipt("speak", False, "denied", "未授权拒绝")
        try:
            state = self.session.speak(text)
        except PermissionError as exc:
            return self._receipt("speak", False, "denied", str(exc))
        return self._receipt("speak", state == "speaking", state, state)

    def barge_in(self):
        return self._receipt("barge_in", True, self.session.barge_in(), "已打断")

    def carrier_send(self, msg, authorized=True):
        if not self._allowed(authorized):
            return self._receipt("carrier_send", False, "denied", "未授权拒绝")
        try:
            state = self.carrier.send(msg)
        except PermissionError as exc:
            return self._receipt("carrier_send", False, "denied", str(exc))
        return self._receipt("carrier_send", True, state, state)

    def revoke_all(self):
        self.assistant.revoke()
        self.privacy.revoke()
        self.sync_client.revoke()
        self.screen_gate.consent = False
        self._plans.clear()
        self._chains.clear()
        for action in self._pending_actions.values():
            action.cancel()
        self._pending_actions.clear()
        if self.deskbox is not None:
            for proposal_id in self.deskbox.proposals:
                self.deskbox.cancel(proposal_id)
        self.executor.revoke()
        self.session.revoke()
        self.actions.taken_over = True
        self.carrier.take_over()
        if self.toolchain is not None and not self.toolchain.revoke_pending():
            return self._receipt("revoke_all", False, "audit_failed", "已撤销，未能核实全部审计")
        return self._receipt("revoke_all", True, "revoked", "撤销立即停止")

    def privacy_dispatch(self, tool, items, authorized=True):
        """Privacy-filter context, then dispatch gate (write=proposal only)."""
        if not self._allowed(authorized):
            return self._receipt("privacy_dispatch", False, "denied", "未授权/隐私撤销拒绝")
        items = list(items)
        kept = self.privacy.context(items)
        state = self.dispatch_core.run(tool, " ".join(str(i) for i in kept))
        audit = self.privacy.audit(f"dispatch {state} kept={len(kept)}")
        return self._receipt(
            "privacy_dispatch", state == "ok", state, audit, {"kept": kept, "dropped": len(items) - len(kept)}
        )

    def plan_action_chain(self, steps, kind, target, action_executor, plan_executor, expected=None, authorized=True):
        """Propose plan + action; dangerous action needs second confirmation
        before the confirmed plan executes and is verified."""
        plan = self.propose_plan(steps, authorized=authorized)
        if not plan["ok"]:
            return plan
        pid = plan["result"]["plan_id"]
        if any(step.get("action") not in self.planner.allowed for step in self._plans[pid]):
            self._plans.pop(pid)
            return self._receipt("plan_action_chain", False, "denied", "计划包含未授权步骤")
        action = self.propose_action(kind, target, action_executor, authorized=authorized)
        if not action["ok"]:
            self._plans.pop(pid)
            return action
        aid = action["result"]["action_id"]
        dangerous = action["result"]["dangerous"]
        if dangerous:
            # E453 counts the authorized chain request as the first decision.
            # No executor is called until the paired confirmation below.
            self._pending_actions[aid].confirm()
        self._chains[pid] = _PlanAction(aid, plan_executor, deepcopy(expected))
        return self._receipt(
            "plan_action_chain",
            True,
            "awaiting_confirmation",
            "危险操作需二次确认，计划未执行" if dangerous else "计划与动作待确认",
            {"plan_id": pid, "action_id": aid, "dangerous": dangerous},
        )

    def confirm_plan_action_chain(self, plan_id, action_id, plan_executor=None, expected=None, authorized=True):
        """Confirm once. Legacy callback and expectation arguments cannot change a proposal."""
        if not self._allowed(authorized):
            return self._receipt("plan_action_chain", False, "denied", "未授权或已撤销")
        chain = self._chains.get(plan_id)
        if chain is None or chain.action_id != action_id:
            return self._receipt("plan_action_chain", False, "rejected", "计划与动作不匹配")
        del self._chains[plan_id]
        action = self.confirm_action(action_id, authorized=authorized)
        if action["state"] != "executed":
            self._plans.pop(plan_id, None)
            return action
        confirmed = self.confirm_plan(plan_id, chain.executor, expected=chain.expected, authorized=authorized)
        return self._receipt(
            "plan_action_chain",
            confirmed["ok"],
            confirmed["state"],
            confirmed["summary"],
            {"action": action["state"], "plan": confirmed["result"]},
        )

    def sync_clients_chain(
        self, idem, item, payload="", version=1, current=0, granted=(), catalog_items=(), authorized=True
    ):
        """Catalog permission filter -> sync push -> clients push/replay."""
        if not self._allowed(authorized):
            return self._receipt("sync_clients_chain", False, "denied", "未授权拒绝")
        catalog = self.clients.catalog(set(granted), list(catalog_items))
        if item in self.clients.revoked:
            return self._receipt("sync_clients_chain", False, "blocked_revoked", "客户端已撤销")
        synced = self.sync_client.push(idem, item, payload, version, current)
        if synced in ("blocked_sensitive", "blocked_revoked", "conflict"):
            return self._receipt("sync_clients_chain", False, synced, synced, {"catalog": catalog, "sync": synced})
        pushed = self.clients.push(idem, item, version, current)
        replayed = self.clients.replay()
        deleted = self.sync_client.delete(item)
        state = pushed if pushed != "ok" else synced
        return self._receipt(
            "sync_clients_chain",
            state in ("ok", "duplicate"),
            state,
            state,
            {"catalog": catalog, "sync": synced, "clients": pushed, "replayed": replayed, "delete": deleted},
        )

    def frame_speak_carrier(self, frame, sensitive, text, msg, authorized=True):
        """Masked frame capture -> speak -> carrier send; revoke stops all."""
        captured = self.capture_frame(frame, sensitive, authorized=authorized)
        if not captured["ok"]:
            return captured
        spoken = self.speak(text, authorized=authorized)
        if not spoken["ok"]:
            return spoken
        sent = self.carrier_send(msg, authorized=authorized)
        return self._receipt(
            "frame_speak_carrier",
            sent["ok"],
            sent["state"],
            sent["summary"],
            {"masked": captured["result"]["masked"], "speak": spoken["state"], "carrier": sent["state"]},
        )
