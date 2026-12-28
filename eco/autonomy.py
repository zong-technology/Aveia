"""Autonomy planning and benchmark core (E237). Simulated executor."""

from graphlib import TopologicalSorter

from .delivery import receipt_succeeded

BLOCKED_RESULTS = ("blocked_unauthorized", "blocked_dependency", "failed_takeover", "blocked_revoked")


def topo_sort(steps):
    """Order a complete graph. Reject duplicate steps and missing dependencies."""
    graph = {}
    for name, deps in steps:
        if not isinstance(name, str) or not name or name in graph or isinstance(deps, str):
            raise ValueError("invalid step")
        graph[name] = tuple(deps)
    if any(dep not in graph for deps in graph.values() for dep in deps):
        raise ValueError("unknown dependency")
    return list(TopologicalSorter(graph).static_order())


def difficulty(text):
    n = len(text or "")
    hard = any(k in (text or "") for k in ("设计", "架构", "迁移", "design", "migrate"))
    if hard or n > 500:
        return 5
    if n > 200:
        return 4
    if n > 80:
        return 3
    if n > 20:
        return 2
    return 1


class Planner:
    def __init__(self, allowed=("read", "plan")):
        self.allowed = set(allowed)
        self.report = []

    def run(self, steps, executor, max_retries=1, *, permitted=lambda: True):
        self.report = []
        steps = list(steps)
        order = topo_sort((s["name"], s.get("deps", ())) for s in steps)
        by_name = {s["name"]: s for s in steps}
        results = {}
        for name in order:
            step = by_name[name]
            # A field in a submitted step cannot expand the caller's allowlist.
            if step.get("action") not in self.allowed:
                results[name] = "blocked_unauthorized"
            elif any(results[dep] in BLOCKED_RESULTS for dep in step.get("deps", ())):
                results[name] = "blocked_dependency"
            else:
                for attempt in range(max_retries + 1):
                    if not permitted():
                        results[name] = "blocked_revoked"
                        break
                    try:
                        result = executor(step, attempt)
                        is_receipt = isinstance(result, dict) and {"tool", "ok", "state"} <= result.keys()
                        if is_receipt and not receipt_succeeded(result):
                            result = None
                        results[name] = "failed_takeover" if result is None or result is False else result
                        break
                    except Exception:
                        if attempt == max_retries:
                            results[name] = "failed_takeover"
            status = results[name] if results[name] in BLOCKED_RESULTS else "succeeded"
            self.report.append({"step": name, "result": status})
        return results

    def make_report(self):
        return {"steps": list(self.report), "note": "simulated executor; no claim versus Skydive"}


def benchmark(runs):
    # runs: list of dicts success/first_response_s/total_s/interventions
    n = len(runs) or 1
    return {
        "success_rate": sum(1 for r in runs if r["success"]) / n,
        "avg_first_response_s": sum(r["first_response_s"] for r in runs) / n,
        "avg_total_s": sum(r["total_s"] for r in runs) / n,
        "avg_interventions": sum(r["interventions"] for r in runs) / n,
        "cpu_mem": "placeholder_not_measured",
        "note": "synthetic benchmark; not a Skydive comparison claim",
    }


class AutonomyPlanner:
    """Unified ext Planner (E382 dedup of autonomy_ext/ext2/ext3).

    Semantics merged: unauthorized rejected; up to retries+1 attempts;
    falsy result retries; True -> "ok", other truthy -> "ok:<result>".
    """

    def __init__(self):
        self.attempts = 0

    def topo(self, deps):
        return topo_sort(deps.items())

    def run(self, fn, authorized=True, retries=2):
        if not authorized:
            return "rejected_unauthorized"
        for _ in range(retries + 1):
            self.attempts += 1
            try:
                result = fn()
            except Exception:
                continue
            if result is True:
                return "ok"
            if result:
                return "ok:" + str(result)
        return "failed_takeover"

    def report(self):
        return {"attempts": self.attempts, "note": "no claim versus Skydive"}
