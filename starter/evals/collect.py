"""Collect one agent run into a RunRecord: the shared input of every check and judge in evals/.

A RunRecord is a plain dict (JSON-serialisable) built from two sources, no agent re-run needed:
- the LangSmith trace of the run (final reply, ordered tool calls with the reasoning before each,
  tokens, cost, latency), found by the thread ID like score.py does;
- the run's files as downloaded by agent.py to outputs/<thread_id>/ (the final environment state).

Schema (keys are stable; checks.py and judge.py depend on them):
    thread_id, run_id, run_name, harness, test, request, final_reply,
    steps: [ {n, tool, args, target, reasoning, result, status} ]   # one per tool call, in order
    metrics: {latency_s, total_tokens, prompt_tokens, completion_tokens, cost_usd,
              model_calls, tool_calls}
    outputs_dir: str | None, files: {relative_path: size_bytes}

    uv run python evals/collect.py <thread_id>     # prints the record summary, caches the JSON
"""
from __future__ import annotations

import json
import re
import sys
import warnings
from pathlib import Path

HERE = Path(__file__).resolve().parent
STARTER = HERE.parent
sys.path.insert(0, str(STARTER))

from sandbox_setup import load_env  # noqa: E402
from score import LOCAL_OUTPUTS, find_run  # noqa: E402  (imported, not edited)

CACHE = LOCAL_OUTPUTS / "_eval"          # gitignored with outputs/: traces may hold complaint text
MAX_RESULT = 600
MAX_REASONING = 800


def _text_and_thinking(content) -> str:
    """The visible text and the thinking of one AI message, joined."""
    if isinstance(content, str):
        return content
    parts = []
    for block in content or []:
        if isinstance(block, dict):
            if block.get("type") == "text":
                parts.append(block.get("text", ""))
            elif block.get("type") == "thinking":
                parts.append(block.get("thinking", ""))
    return "\n".join(p for p in parts if p).strip()


def _cut(text, limit: int) -> str:
    text = text if isinstance(text, str) else json.dumps(text, default=str)
    return text if len(text) <= limit else text[:limit] + f"... [{len(text) - limit} more chars]"


def _target(tool: str, args: dict) -> str:
    """A one-line summary of what the call touched: a path, or the first lines of a command."""
    for key in ("file_path", "path", "pattern"):
        if args.get(key):
            return str(args[key])
    if tool == "execute":
        lines = [ln.strip() for ln in str(args.get("command", "")).splitlines() if ln.strip()]
        return " ⏎ ".join(lines[:2])[:160]   # ⏎, not |: a pipe would misstate the command
    if tool == "task":
        return _cut(args.get("description", ""), 160)
    return _cut(args, 160)


def _test_folder(request: str) -> str | None:
    m = re.search(r"inputs/([\w/-]+?)/?(?:\s|\.|$)", request)
    return m.group(1).rstrip("/.") if m else None


def build_record(thread_id: str) -> dict:
    from langsmith import Client
    load_env()
    warnings.filterwarnings("ignore", message=r".*is deprecated")
    run_id = find_run(thread_id)
    if not run_id:
        raise SystemExit(f"No LangSmith run with thread_id {thread_id}.")
    root = Client().read_run(run_id)
    messages = (root.outputs or {}).get("messages", [])

    request = next((_text_and_thinking(m.get("content")) for m in messages if m.get("type") == "human"), "")
    results = {m.get("tool_call_id"): m for m in messages if m.get("type") == "tool"}
    steps, model_calls, final_reply = [], 0, ""
    for m in messages:
        if m.get("type") != "ai":
            continue
        model_calls += 1
        reasoning = _text_and_thinking(m.get("content"))
        calls = m.get("tool_calls") or []
        if not calls:
            final_reply = reasoning if reasoning else final_reply
        for call in calls:
            args = call.get("args") or {}
            res = results.get(call.get("id"), {})
            steps.append({
                "n": len(steps) + 1,
                "tool": call.get("name"),
                "args": args,                      # full, untruncated: checks parse whole commands
                "target": _target(call.get("name"), args),
                "reasoning": _cut(reasoning, MAX_REASONING),
                "result": _cut(_text_and_thinking(res.get("content")) if res else "", MAX_RESULT),
                "status": res.get("status", "missing"),
            })
            reasoning = ""   # the reasoning belongs to the first call of a parallel batch

    out_dir = LOCAL_OUTPUTS / thread_id
    files = ({str(p.relative_to(out_dir)): p.stat().st_size for p in sorted(out_dir.rglob("*")) if p.is_file()}
             if out_dir.is_dir() else {})
    meta = (root.extra or {}).get("metadata", {})
    latency = (root.end_time - root.start_time).total_seconds() if root.end_time else None
    return {
        "thread_id": thread_id,
        "run_id": str(run_id),
        "run_name": root.name,
        "harness": meta.get("harness", "unknown"),
        "test": _test_folder(request),
        "request": request,
        "final_reply": final_reply,
        "steps": steps,
        "metrics": {
            "latency_s": latency,
            "total_tokens": root.total_tokens,
            "prompt_tokens": root.prompt_tokens,
            "completion_tokens": root.completion_tokens,
            "cost_usd": float(root.total_cost) if root.total_cost is not None else None,
            "model_calls": model_calls,
            "tool_calls": len(steps),
        },
        "outputs_dir": str(out_dir) if out_dir.is_dir() else None,
        "files": files,
    }


def load_record(thread_id: str, refresh: bool = False) -> dict:
    """The RunRecord for a thread, from the local cache when present."""
    path = CACHE / f"{thread_id}.json"
    if path.exists() and not refresh:
        record = json.loads(path.read_text(encoding="utf-8"))
    else:
        record = build_record(thread_id)
        finished = record["metrics"]["latency_s"] is not None and record["outputs_dir"]
        if finished:   # never cache a run still going or not yet downloaded: it would stick
            CACHE.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(record, indent=1, ensure_ascii=False), encoding="utf-8")
    _refresh_files(record)
    return record


def _refresh_files(record: dict) -> None:
    """The file list always comes from disk, so it matches what the checks read."""
    out_dir = LOCAL_OUTPUTS / record["thread_id"]
    record["outputs_dir"] = str(out_dir) if out_dir.is_dir() else None
    record["files"] = ({str(p.relative_to(out_dir)): p.stat().st_size for p in sorted(out_dir.rglob("*"))
                        if p.is_file()} if out_dir.is_dir() else {})


if __name__ == "__main__":
    for tid in sys.argv[1:]:
        r = load_record(tid, refresh=True)
        print(f"{tid}: {r['run_name']} harness={r['harness']} test={r['test']} "
              f"steps={len(r['steps'])} files={len(r['files'])} metrics={r['metrics']}")
        print(f"  cached: {CACHE / (tid + '.json')}")
