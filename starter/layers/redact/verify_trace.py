"""Check the messy run's LangSmith trace without printing complaint contents.

Run from starter/: uv run python layers/redact/verify_trace.py <thread-id>
"""

import json
import os
import sys
from pathlib import Path

from langsmith import Client

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from sandbox_setup import load_env  # noqa: E402


def walk(run):
    yield run
    for child in run.child_runs or []:
        yield from walk(child)


def contains(value, needle):
    return needle in json.dumps(value, default=str)


def main(thread_id):
    load_env()
    project = os.environ.get("LANGSMITH_PROJECT", "default")
    filt = f'and(eq(metadata_key, "thread_id"), eq(metadata_value, "{thread_id}"))'
    matches = list(Client().list_runs(project_name=project, filter=filt, is_root=True, limit=20))
    if not matches:
        raise SystemExit(f"No root run found for thread {thread_id} in project {project}")
    root = Client().read_run(max(matches, key=lambda run: run.start_time).id, load_child_runs=True)
    runs = list(walk(root))
    tool_outputs = [run.outputs for run in runs if run.run_type == "tool"]
    model_inputs = [run.inputs for run in runs if run.run_type == "llm"]
    originals = {"card": "4417 1234 5678 9113", "SSN": "078-05-1120"}

    print(f"run ID: {root.id}")
    print(f"tool results: {len(tool_outputs)}; model calls: {len(model_inputs)}")
    failed = False
    for label, original in originals.items():
        tool_count = sum(contains(result, original) for result in tool_outputs)
        model_count = sum(contains(request, original) for request in model_inputs)
        print(f"original {label}: {tool_count} tool results, {model_count} model inputs")
        failed |= bool(tool_count or model_count)
    print("TRACE CHECK FAILED" if failed else "TRACE CHECK PASSED")
    raise SystemExit(1 if failed else 0)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("usage: verify_trace.py <thread-id>")
    main(sys.argv[1])
