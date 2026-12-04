"""Trajectory evaluation (track: Prove it works): judge what the agent DID, not only what it answered.

For each run (by thread ID) it scores four categories, with code checks and LLM-as-a-judge:
  reply       the single final text reply: are its claims backed by the trace and the files?
  trajectory  the tool calls, reasoning and their order: policy read before triage, no forbidden actions
  outcome     the final environment state: the deliverables, tier accuracy, draft quality
  cost        tokens, dollars, model and tool calls, latency (reported, budget flagged, never decisive)

A run PASSES when every decisive check passes. Typical use (the ticket's check):

    uv run python evals/trajectory.py <baseline_thread_id> <broken_thread_id> --expect pass,fail

Options: --no-judge (code checks only, free), --feedback (attach every result to the run in
LangSmith as feedback, visible on the trace), --refresh (re-read the trace instead of the cache).
Verdicts: PASS, FAIL (a decisive check failed), ERROR (a check could not be decided).
Exit code 1 when --expect is given and a verdict differs, 2 when an ERROR is involved.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from evals.checks import run_checks  # noqa: E402
from evals.collect import load_record  # noqa: E402

ORDER = ("reply", "trajectory", "outcome", "cost")


def evaluate(record: dict, use_judge: bool = True) -> list[dict]:
    results = run_checks(record)
    if use_judge:
        from evals.judge import run_judges
        results += run_judges(record)
    results.append(efficiency(record, results))
    return sorted(results, key=lambda r: (ORDER.index(r["category"]), r["key"]))


# A hand-written minimal path for this task (LangChain, "How we build evals for Deep Agents"):
# ls inputs, read policy, read terms, read CSV, triage script, drafts script, briefing, one check.
IDEAL_TOOL_CALLS = 8
IDEAL_MODEL_CALLS = IDEAL_TOOL_CALLS + 1          # one call per tool step plus the final reply
CORRECTNESS_KEYS = ("tier_accuracy", "policy_before_triage", "deliverables_complete")


def efficiency(record: dict, results: list[dict]) -> dict:
    """Correctness first, then efficiency: ratios to the ideal path, only for correct runs."""
    m = record["metrics"]
    correct = all(next((r.get("passed") for r in results if r["key"] == k), False) is True
                  for k in CORRECTNESS_KEYS)
    if not correct:
        return {"category": "cost", "key": "efficiency", "passed": None, "score": None, "decisive": False,
                "evidence_step": None,
                "detail": f"n/a: run is not correct ({'/'.join(CORRECTNESS_KEYS)}), a fast wrong run is not efficient"}
    tool_ratio = m["tool_calls"] / IDEAL_TOOL_CALLS
    step_ratio = m["model_calls"] / IDEAL_MODEL_CALLS
    return {"category": "cost", "key": "efficiency", "passed": None, "score": round(1 / tool_ratio, 2),
            "decisive": False, "evidence_step": None,
            "detail": f"tool-call ratio {tool_ratio:.1f} ({m['tool_calls']}/{IDEAL_TOOL_CALLS}), "
                      f"step ratio {step_ratio:.1f} ({m['model_calls']}/{IDEAL_MODEL_CALLS}) vs the ideal path"}


def verdict(results: list[dict]) -> str:
    """FAIL if any decisive check failed; ERROR if none failed but one could not be decided
    (judge error, write not located): never let an undecided check look like a real FAIL."""
    decisive = [r for r in results if r.get("decisive")]
    if any(r.get("passed") is False for r in decisive):
        return "FAIL"
    if not decisive or any(r.get("passed") is None for r in decisive):
        return "ERROR"
    return "PASS"


def mark(r: dict) -> str:
    if r.get("passed") is None:
        return "info" if not r.get("decisive") else "ERROR"
    score = f" {r['score']:.2f}" if isinstance(r.get("score"), float) else ""
    return ("PASS" if r["passed"] else "FAIL") + score


def report(records: list[dict], all_results: list[list[dict]]) -> None:
    names = [f"{r['harness']} ({r['thread_id'][:8]})" for r in records]
    keys = []
    for results in all_results:
        for r in results:
            if (r["category"], r["key"]) not in keys:
                keys.append((r["category"], r["key"]))
    keys.sort(key=lambda k: (ORDER.index(k[0]), k[1]))
    width = max(22, *(len(n) for n in names))
    print(f"\n{'category':11}{'check':24}" + "".join(f"{n:{width}}" for n in names))
    for cat, key in keys:
        row = f"{cat:11}{key:24}"
        for results in all_results:
            hit = next((r for r in results if (r["category"], r["key"]) == (cat, key)), None)
            row += f"{(mark(hit) if hit else '-'):{width}}"
        print(row)
    print(f"{'':11}{'VERDICT':24}" + "".join(f"{verdict(res):{width}}" for res in all_results))
    for rec, results in zip(records, all_results):
        print(f"\n== {rec['run_name']}  run {rec['run_id']}  thread {rec['thread_id']}")
        for r in results:
            if r.get("passed") is False or r["category"] == "cost" or r.get("passed") is None:
                step = f" [step {r['evidence_step']}]" if r.get("evidence_step") else ""
                print(f"  {mark(r):10}{r['key']}{step}: {r['detail']}")
        judge_tokens = sum(r.get("judge_tokens") or 0 for r in results)
        if judge_tokens:
            print(f"  judge cost: {judge_tokens:,} tokens over {sum('judge_tokens' in r for r in results)} judge calls")


def send_feedback(record: dict, results: list[dict]) -> None:
    from langsmith import Client
    client = Client()
    for r in results:
        client.create_feedback(record["run_id"], key=f"traj.{r['key']}",
                               score=r["score"] if isinstance(r.get("score"), float)
                               else (None if r.get("passed") is None else float(r["passed"])),
                               comment=r["detail"])
    client.create_feedback(record["run_id"], key="traj.verdict", score=float(verdict(results) == "PASS"),
                           comment=f"trajectory eval verdict: {verdict(results)}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("threads", nargs="+", help="thread IDs of the runs to evaluate")
    parser.add_argument("--expect", help="comma list of expected verdicts, e.g. pass,fail")
    parser.add_argument("--no-judge", action="store_true", help="code checks only (no LLM calls)")
    parser.add_argument("--feedback", action="store_true", help="attach the results to the runs in LangSmith")
    parser.add_argument("--refresh", action="store_true", help="re-read traces instead of the local cache")
    args = parser.parse_args()

    records = [load_record(t, refresh=args.refresh) for t in args.threads]
    all_results = [evaluate(rec, use_judge=not args.no_judge) for rec in records]
    report(records, all_results)
    if args.feedback:
        try:   # repeat runs add feedback again: LangSmith keeps all, the newest is on top
            for rec, results in zip(records, all_results):
                send_feedback(rec, results)
            print("\nFeedback attached to the runs in LangSmith (keys traj.*).")
        except Exception as exc:   # never hide the verdict behind a feedback upload error
            print(f"\nFeedback upload failed: {exc}")
    got = [verdict(res) for res in all_results]
    if args.expect:
        want = [w.strip().upper() for w in args.expect.split(",")]
        ok = want == got
        print(f"\nexpected {want}, got {got}: {'OK' if ok else 'MISMATCH'}")
        if not ok:
            return 2 if "ERROR" in got else 1   # 2: something could not be decided, not a real miss
        return 0
    return 2 if "ERROR" in got else 0


if __name__ == "__main__":
    sys.exit(main())
