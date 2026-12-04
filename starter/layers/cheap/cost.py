"""Estimated cost per model of one run, read from its LangSmith trace.

    uv run python -m layers.cheap.cost <run_id> [<run_id> ...]     # e.g. baseline and cheap

Tokens are not cost: a cheap model may use more tokens for less money. Prices are Anthropic list
prices in $ per 1M tokens (input, output), https://www.anthropic.com/pricing; cache reads cost 0.1x
input, cache writes 1.25x input. The last line is LangSmith's own total_cost for the run, as a check.
"""
from __future__ import annotations

import sys
import warnings
from collections import defaultdict

from sandbox_setup import load_env

PRICES = {"haiku": (0.10, 0.50), "sonnet": (2.00, 10.00), "opus": (4.00, 20.00)}


def model_of(run) -> str:
    extra = run.extra or {}
    meta = extra.get("metadata") or {}
    params = extra.get("invocation_params") or {}
    return str(meta.get("ls_model_name") or params.get("model") or params.get("model_name") or run.name)


def cache_tokens(run) -> tuple[int, int]:
    """(cache_read, cache_creation) input tokens, from the trace's usage details when present."""
    details = getattr(run, "prompt_token_details", None) or {}
    if not details:
        try:
            gen = (run.outputs or {}).get("generations", [[{}]])[0][0]
            usage = gen.get("message", {}).get("kwargs", {}).get("usage_metadata", {})
            details = usage.get("input_token_details", {}) or {}
        except (IndexError, AttributeError, TypeError):
            details = {}
    return int(details.get("cache_read") or 0), int(details.get("cache_creation") or 0)


def price(model: str) -> tuple[float, float] | None:
    return next((p for key, p in PRICES.items() if key in model.lower()), None)


def report(run_id: str) -> None:
    from langsmith import Client

    def walk(run):
        yield run
        for child in run.child_runs or []:
            yield from walk(child)

    root = Client().read_run(run_id, load_child_runs=True)
    per = defaultdict(lambda: defaultdict(int))
    for run in walk(root):
        if run.run_type != "llm":
            continue
        m = per[model_of(run)]
        read, write = cache_tokens(run)
        m["calls"] += 1
        m["input"] += run.prompt_tokens or 0
        m["output"] += run.completion_tokens or 0
        m["cache_read"] += read
        m["cache_write"] += write
    print(f"\n{root.name} ({run_id})")
    print(f"{'model':32}{'calls':>6}{'input':>11}{'cache rd':>11}{'output':>9}{'est. $':>9}")
    total = 0.0
    for model, m in sorted(per.items()):
        p = price(model)
        if p:
            fresh = max(m["input"] - m["cache_read"] - m["cache_write"], 0)
            cost = (fresh * p[0] + m["cache_read"] * p[0] * 0.1 + m["cache_write"] * p[0] * 1.25
                    + m["output"] * p[1]) / 1e6
            total += cost
        print(f"{model[:31]:32}{m['calls']:>6}{m['input']:>11,}{m['cache_read']:>11,}{m['output']:>9,}"
              + (f"{cost:>9.3f}" if p else f"{'?':>9}"))
    print(f"{'total':32}{sum(m['calls'] for m in per.values()):>6}"
          f"{sum(m['input'] for m in per.values()):>11,}{'':>11}{sum(m['output'] for m in per.values()):>9,}{total:>9.3f}")
    ls_cost = getattr(root, "total_cost", None)   # second source: LangSmith's own cost for the run
    print(f"{'LangSmith total_cost':32}{'':>37}" + (f"{float(ls_cost):>9.3f}" if ls_cost is not None else f"{'n/a':>9}"))


if __name__ == "__main__":
    load_env()
    warnings.filterwarnings("ignore", message=r".*is deprecated")
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    for rid in sys.argv[1:]:
        report(rid)
