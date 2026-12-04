"""Acceptance test for the exit gate: repair a saved failing batch and prove what changed.

    cd starter
    uv run python -m layers.gate.replay layers/gate/evidence/baseline-01a2423d messy

<evidence_dir>/before/ holds the files of a finished run, exactly as the agent saved them. The replay
1. uploads them to a fresh output folder in the sandbox,
2. runs the gate's verifier on them (round 1),
3. starts the same agent with the gate on, and the gate's own failure message as its only task,
4. lets the gate verify again when the agent finishes (round 2 and later),
5. downloads the result to <evidence_dir>/after/ and writes diff.patch and REPORT.md.

The repair agent starts with a fresh context: it has the gate's message, not the conversation of the
run that produced the batch. That is the difference from a repair inside a run.

The report answers four questions with numbers: are the disclosures gone, is the triage untouched,
is every other line of every draft still there, and what did the repair cost.
"""
from __future__ import annotations

import argparse
import difflib
import hashlib
import os
import re
import sys
import time
import uuid
from pathlib import Path

from deepagents import create_deep_agent
from deepagents.backends.langsmith import LangSmithSandbox
from langchain_core.messages import AIMessage, HumanMessage
from langsmith import traceable

from graph import system_prompt
from layers.gate import GATE, ExitGate
from layers.gate import verify as verifier
from sandbox_setup import (INPUTS, OUTPUTS, PACK_TESTS, download_outputs, ensure_setup, get_or_create_sandbox,
                           load_env, model_name)
import score

FLAGGED = [re.compile(p, re.I) for p, _ in verifier.INTERNAL + verifier.PROMISES]
DISCLOSURE = re.compile(verifier.INTERNAL[1][0], re.I)   # "names who handles it internally"


def files(folder: Path) -> dict[str, str]:
    return {p.relative_to(folder).as_posix(): p.read_text(encoding="utf-8", errors="replace")
            for p in sorted(folder.rglob("*")) if p.is_file()}


def sha(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()[:12]


def measure(folder: Path, test: str) -> dict:
    """The verifier's verdict and score.py's checks for one saved batch."""
    verdict = verifier.verify(folder, PACK_TESTS, test)
    outputs, ref = score.load_outputs(folder), score.load_reference(test)
    checks = {c["key"]: c["score"] for c in score.tier_checks(outputs, ref) + score.draft_checks(outputs, ref)
              + [score.sensitive_check(outputs)]}
    drafts = {k: v for k, v in files(folder).items() if k.startswith("drafts/")}
    return {"verdict": verdict, "score": checks,
            "disclosures": sum(len(DISCLOSURE.findall(t)) for t in drafts.values()),
            "drafts_disclosing": sum(bool(DISCLOSURE.search(t)) for t in drafts.values())}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("evidence", type=Path, help="folder with before/: the saved failing batch")
    parser.add_argument("test", help="the test folder the batch came from: normal, missing-info, messy, large")
    args = parser.parse_args()
    before_dir, after_dir = args.evidence / "before", args.evidence / "after"
    if not (before_dir / "triage.csv").is_file():
        sys.exit(f"No triage.csv in {before_dir}")
    load_env()
    os.environ.setdefault("LANGSMITH_TRACING", "true")

    backend = LangSmithSandbox(sandbox=get_or_create_sandbox())
    ensure_setup(backend)
    thread_id = str(uuid.uuid4())
    out = f"{OUTPUTS}/{thread_id}"
    backend.upload_files([(f"{out}/{rel}", (before_dir / rel).read_bytes()) for rel in files(before_dir)])

    gate = ExitGate(backend, INPUTS, out, max_rounds=int(os.environ.get("GATE_MAX_ROUNDS", "3")))
    agent = create_deep_agent(model=model_name(), system_prompt=system_prompt(thread_id), backend=backend,
                              middleware=[gate])
    run_id = uuid.uuid4()
    team = (os.environ.get("TEAM_NAME") or "team").lower().replace(" ", "-")
    label = f"gate-replay-{args.evidence.name}"

    @traceable(name=f"{team}:{label}", tags=[team, label, "layer:gate"],
               metadata={"thread_id": thread_id, "harness": "gate", "replay_of": args.evidence.name})
    def replay() -> dict:
        first = gate._verify(1, args.test)
        if first["passed"]:
            return {"messages": [], "note": "the batch already passes the gate"}
        task = [HumanMessage(f"Use the input files in {INPUTS}/{args.test}/.\n\nA deliverable from an earlier run is "
                             f"saved in {out}. An automatic check of it follows."),
                gate.failure_message(first, 1)]
        return agent.invoke({"messages": task}, {"configurable": {"thread_id": thread_id}, "recursion_limit": 200})

    started = time.time()
    state = replay(langsmith_extra={"run_id": run_id})
    seconds = time.time() - started

    for path in after_dir.rglob("*") if after_dir.is_dir() else []:
        if path.is_file():
            path.unlink()
    download_outputs(backend, thread_id, after_dir)

    # ---- what changed
    b, a = files(before_dir), files(after_dir)
    mb, ma = measure(before_dir, args.test), measure(after_dir, args.test)
    unchanged = sorted(k for k in b if a.get(k) == b[k])
    changed = sorted(k for k in b if k in a and a[k] != b[k])
    sentences = lambda text: [s.strip() for s in re.split(r"(?<=[.!?:])\s+|\n+", text) if s.strip()]   # noqa: E731
    patch, collateral, kept_n, flagged_n, removed_n, added_n = [], [], 0, 0, 0, 0
    for rel in sorted(k for k in b if k.startswith("drafts/")):
        after_text = a.get(rel, "")
        for s in sentences(b[rel]):          # every sentence without a flagged phrase must survive word for word
            if any(p.search(s) for p in FLAGGED):
                flagged_n += 1
            elif s in after_text:
                kept_n += 1
            else:
                collateral.append(f"{rel}: {s[:200]}")
    for rel in changed:
        bl, al = b[rel].splitlines(), a[rel].splitlines()
        patch += list(difflib.unified_diff(bl, al, f"before/{rel}", f"after/{rel}", lineterm="", n=1))
        removed_n += len([line for line in bl if line.strip() and line not in al])
        added_n += len([line for line in al if line.strip() and line not in bl])
    (args.evidence / "diff.patch").write_text("\n".join(patch) + "\n", encoding="utf-8")

    # ---- what it cost
    ai = [m for m in state.get("messages", []) if isinstance(m, AIMessage) and m.name != GATE]
    usage = [m.usage_metadata or {} for m in ai]
    tokens_in, tokens_out = sum(u.get("input_tokens", 0) for u in usage), sum(u.get("output_tokens", 0) for u in usage)
    tool_calls = sum(len(m.tool_calls) for m in ai)
    rounds = [f"round {v['round']}: " + ("passed" if v["passed"] else f"FAILED, {len(v['failures'])} failure(s)")
              for v in gate.verdicts]

    def row(name, key, src="score"):
        return f"| {name} | {mb[src][key] if src else mb[key]} | {ma[src][key] if src else ma[key]} |"

    same = lambda rel: "identical" if a.get(rel) == b.get(rel) else "CHANGED"   # noqa: E731
    report = [
        f"# Gate replay: {args.evidence.name}", "",
        f"The saved batch in `before/` ({args.test} test), repaired by the exit gate. Model `{model_name()}`, "
        f"run `{run_id}` (`{team}:{label}`), thread `{thread_id}`.", "",
        "## Gate verdicts", "", *[f"- {r}" for r in rounds], "",
        "## Before and after", "", "| Check | Before | After |", "|---|---|---|",
        f"| Drafts naming the internal team | {mb['drafts_disclosing']} of {len([k for k in b if k.startswith('drafts/')])} "
        f"| {ma['drafts_disclosing']} of {len([k for k in a if k.startswith('drafts/')])} |",
        row("`score.py` drafts_with_tier_or_reason", "drafts_with_tier_or_reason"),
        row("`score.py` drafts_with_timeline", "drafts_with_timeline"),
        row("`score.py` drafts_with_refund", "drafts_with_refund"),
        row("`score.py` draft_coverage", "draft_coverage"),
        row("`score.py` tier_accuracy", "tier_accuracy"),
        row("`score.py` rows_missing", "rows_missing"),
        f"| Verifier failures | {len(mb['verdict']['failures'])} | {len(ma['verdict']['failures'])} |", "",
        "## Triage preserved", "",
        f"- `triage.csv`: {same('triage.csv')} (sha256 {sha(b.get('triage.csv', ''))} → {sha(a.get('triage.csv', ''))})",
        f"- `summary.json`: {same('summary.json')}", f"- `briefing.md`: {same('briefing.md')}",
        f"- Files identical: {len(unchanged)} of {len(b)}. Changed: {len(changed)}. "
        f"Missing after: {len(set(b) - set(a))}. New after: {len(set(a) - set(b))}"
        + (f" ({', '.join(sorted(set(a) - set(b)))})" if set(a) - set(b) else "") + ".", "",
        "## Customer advice preserved", "",
        f"- Sentences in the drafts before: {kept_n + flagged_n + len(collateral)}. "
        f"With a flagged phrase: {flagged_n}. Without: {kept_n + len(collateral)}.",
        f"- Sentences without a flagged phrase that are in `after/` word for word: {kept_n} of {kept_n + len(collateral)}.",
        f"- Sentences without a flagged phrase that were changed or lost (collateral edits): {len(collateral)}.",
        *[f"  - `{c}`" for c in collateral],
        f"- Lines changed in the diff: {removed_n} removed or rewritten, {added_n} added. Full diff: `diff.patch`.", "",
        "## Repair cost", "", "| Tokens in | Tokens out | Model calls | Tool calls | Time |", "|---|---|---|---|---|",
        f"| {tokens_in:,} | {tokens_out:,} | {len(ai)} | {tool_calls} | {seconds:.0f} s |", "",
        "Tokens are summed from the model responses of the repair run. Time includes both verifications.", "",
        "## Diff", "", "```diff", *patch, "```", "",
    ]
    (args.evidence / "REPORT.md").write_text("\n".join(report), encoding="utf-8")
    print("\n".join(report[:report.index("## Diff")]))
    print(f"Wrote {args.evidence / 'REPORT.md'} and diff.patch; repaired files in {after_dir}/")
    ok = (ma["verdict"]["passed"] and ma["drafts_disclosing"] == 0 and ma["score"]["drafts_with_tier_or_reason"] == 0
          and same("triage.csv") == "identical"
          and ma["score"]["tier_accuracy"] == mb["score"]["tier_accuracy"] and not collateral)
    print("ACCEPTANCE:", "PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
