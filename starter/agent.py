"""Terminal fallback: the same agent as graph.py, for when your browser cannot reach `langgraph dev`.

    uv run python agent.py --inputs-test normal                    # then type your request at you>
    uv run python agent.py --inputs-test messy --task-file my_task.md
    uv run python agent.py "Use inputs/normal. Triage every complaint ..." --label normal

It uses your personal sandbox (shared with Studio; it is never deleted here), streams the agent's
tool calls, keeps the conversation going until you type `exit`, and after every turn downloads
the conversation's output folder to outputs/<time>-<label>/ in the repo root.
"""
import argparse
import os
import uuid
from datetime import datetime
from pathlib import Path

from deepagents import create_deep_agent                     # the agent harness
from deepagents.backends.langsmith import LangSmithSandbox    # sandbox = file system + shell
from langgraph.checkpoint.memory import InMemorySaver         # remembers the conversation

import layers                                                 # switchable harness layers (HARNESS=...)
from sandbox_setup import (INPUTS, LOCAL_OUTPUTS, OUTPUTS, download_outputs, ensure_setup,
                           get_or_create_sandbox, load_env, model_name, trace_location)
from graph import system_prompt                               # same prompt as in Studio

HERE = Path(__file__).resolve().parent


def run_turn(agent, text: str, config: dict) -> None:
    """Send one message and print tool calls and the final answer as they stream in."""
    for step in agent.stream({"messages": [{"role": "user", "content": text}]}, config,
                             stream_mode="updates"):
        for update in step.values():
            for msg in (update or {}).get("messages", []) if isinstance(update, dict) else []:
                for call in getattr(msg, "tool_calls", None) or []:
                    print(f"  -> {call['name']}({str(call['args'])[:120]})")
                if msg.type == "ai" and not getattr(msg, "tool_calls", None):
                    print("\n--- agent ---\n" + msg.text + "\n-------------")


def main() -> None:
    load_env()
    os.environ.setdefault("LANGSMITH_TRACING", "true")
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("message", nargs="?", help="your first message (else: --task-file or prompt)")
    parser.add_argument("--inputs-test", metavar="FOLDER",
                        help="test folder in inputs/: normal, missing-info, messy, large, or mine/<name>")
    parser.add_argument("--task-file", type=Path, help="read the first message from a file")
    parser.add_argument("--label", help="short name for this run, e.g. messy-v2")
    parser.add_argument("--team", default=os.environ.get("TEAM_NAME") or "team")
    args = parser.parse_args()
    label = (args.label or args.inputs_test or "run").replace("/", "-")
    team = args.team.lower().replace(" ", "-")

    text = args.task_file.read_text(encoding="utf-8") if args.task_file else args.message
    text = text or input("you> ")
    if args.inputs_test:
        text = f"Use the input files in {INPUTS}/{args.inputs_test}/.\n\n{text}"

    backend = LangSmithSandbox(sandbox=get_or_create_sandbox())
    ensure_setup(backend)
    thread_id = str(uuid.uuid4())
    kwargs = dict(model=model_name(), system_prompt=system_prompt(thread_id),
                  backend=backend, checkpointer=InMemorySaver())
    layers.apply(kwargs, backend=backend, input_root=INPUTS, output_dir=f"{OUTPUTS}/{thread_id}")
    agent = create_deep_agent(**kwargs)
    on = layers.enabled()
    # Saved under the thread ID, like Studio runs, so `score.py <thread_id> <test> --trace` finds the trace.
    local_dir = LOCAL_OUTPUTS / thread_id
    print(f"Sandbox {backend.id}, thread {thread_id}. Type `exit` to stop.")
    print(f"Layers: {', '.join(on) or 'none (baseline)'}. Started {datetime.now():%H:%M:%S}.")
    print(f"Traces: {trace_location()}, runs named {team}:{label}:turn<n>.")

    turn = 0
    while text.strip().lower() not in ("exit", "quit"):
        turn += 1
        config = {"configurable": {"thread_id": thread_id},
                  "run_name": f"{team}:{label}:turn{turn}",            # name in the trace list
                  "tags": [team, label, *(f"layer:{name}" for name in on)],
                  "metadata": {"team": team, "label": label, "turn": turn, "harness": ",".join(on) or "baseline"}}
        try:
            run_turn(agent, text, config)
        except Exception as exc:  # noqa: BLE001 - e.g. a rate limit: keep the conversation
            print(f"Turn failed: {type(exc).__name__}: {exc}\nSend it again or type exit.")
        finally:                  # also on Ctrl-C: keep what the agent already wrote
            for path in download_outputs(backend, thread_id, local_dir):
                print("  saved", path.relative_to(HERE.parent))
        text = input("\nyou> ")


if __name__ == "__main__":
    try:
        main()
    except (KeyboardInterrupt, EOFError):
        print("\nStopped. Your sandbox keeps running until it is idle; outputs are in ../outputs/ (repo root).")
