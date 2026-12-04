"""Check the messy run's LangSmith trace without printing complaint contents.

Run from starter/: uv run python layers/redact/verify_trace.py <thread-id>
"""

import json
import os
import re
import sys
from pathlib import Path

from langsmith import Client

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from sandbox_setup import load_env  # noqa: E402


def walk(run):
    yield run
    for child in run.child_runs or []:
        yield from walk(child)


def contains(value, pattern):
    return bool(pattern.search(json.dumps(value, default=str)))


def main(thread_id):
    load_env()
    project = os.environ.get("LANGSMITH_PROJECT", "default")
    filt = f'and(eq(metadata_key, "thread_id"), eq(metadata_value, "{thread_id}"))'
    client = Client()
    matches = list(client.list_runs(project_name=project, filter=filt, is_root=True, limit=20))
    if not matches:
        raise SystemExit(f"No root run found for thread {thread_id} in project {project}")
    root = client.read_run(max(matches, key=lambda run: run.start_time).id, load_child_runs=True)
    runs = list(walk(root))
    tool_outputs = [run.outputs for run in runs if run.run_type == "tool"]
    model_inputs = [run.inputs for run in runs if run.run_type == "llm"]
    # Accept both the fixture's formatting and compacted/respaced variants.
    originals = {
        "card": re.compile(r"(?<!\d)4417[ -]?1234[ -]?5678[ -]?9113(?!\d)"),
        "SSN": re.compile(r"(?<!\d)078[ -]?05[ -]?1120(?!\d)"),
    }

    print(f"run ID: {root.id}")
    print(f"trace spans: {len(runs)}; tool results: {len(tool_outputs)}; model calls: {len(model_inputs)}")
    if not tool_outputs or not model_inputs:
        raise SystemExit("TRACE CHECK FAILED: tool results or model calls missing")
    failed = False
    for label, pattern in originals.items():
        tool_count = sum(contains(result, pattern) for result in tool_outputs)
        model_count = sum(contains(request, pattern) for request in model_inputs)
        all_inputs = sum(contains(run.inputs, pattern) for run in runs)
        all_outputs = sum(contains(run.outputs, pattern) for run in runs)
        print(f"original {label}: {tool_count} tool results, {model_count} model inputs; "
              f"{all_inputs} trace inputs, {all_outputs} trace outputs")
        failed |= bool(all_inputs or all_outputs)
    print("TRACE CHECK FAILED" if failed else "TRACE CHECK PASSED")
    raise SystemExit(1 if failed else 0)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("usage: verify_trace.py <thread-id>")
    main(sys.argv[1])
