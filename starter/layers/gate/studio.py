"""The gate replay as a Studio assistant: `gate_replay` in langgraph.json.

In Studio pick the assistant `gate_replay`, start a new thread and send any message, for example
"Check the saved batch." Before the model runs, the thread's output folder is filled with the saved
failing batch (evidence/<name>/before) and the gate verifies it. The gate's failure message becomes
the agent's task; when the agent finishes, the gate verifies again. About 40 seconds and 0.12 M tokens,
against 5 minutes and 1 M for a full run.

In the chat you see the gate's message and the repair. In the trace: `exit_gate_verify` failed, the
edits, `exit_gate_verify` passed.

    GATE_REPLAY_EVIDENCE=baseline-01a2423d   the batch in evidence/ (default)
    GATE_REPLAY_TEST=messy                   the test folder it came from (default)

Terminal version with the before/after report: `uv run python -m layers.gate.replay ...`.
"""
from __future__ import annotations

import asyncio
import os
import shlex
from pathlib import Path

from deepagents import create_deep_agent
from deepagents.backends.langsmith import LangSmithSandbox
from langchain.agents.middleware import AgentMiddleware
from langchain_core.messages import HumanMessage
from langchain_core.runnables import RunnableConfig
from langgraph_sdk.runtime import ServerRuntime

from graph import system_prompt
from layers.gate import ExitGate
from sandbox_setup import INPUTS, OUTPUTS, ensure_setup, get_or_create_sandbox, model_name

EVIDENCE = Path(__file__).resolve().parent / "evidence"


class SeedBatch(AgentMiddleware):
    """Before the agent starts: put the saved batch in the output folder and let the gate check it."""

    def __init__(self, gate: ExitGate, batch: Path, test: str):
        super().__init__()
        self.gate, self.batch, self.test = gate, batch, test

    def before_agent(self, state, runtime):
        out = self.gate.output_dir
        if self.gate.backend.execute(f"test -n \"$(ls -A {shlex.quote(out)} 2>/dev/null)\"").exit_code != 0:
            self.gate.backend.upload_files([(f"{out}/{p.relative_to(self.batch).as_posix()}", p.read_bytes())
                                            for p in sorted(self.batch.rglob("*")) if p.is_file()])
        first = self.gate._verify(1, self.test)
        if first["passed"]:
            return None
        return {"messages": [
            HumanMessage(f"Use the input files in {INPUTS}/{self.test}/.\n\nA deliverable from an earlier run is "
                         f"saved in {out}. An automatic check of it follows."),
            self.gate.failure_message(first, 1)]}


async def agent(config: RunnableConfig, runtime: ServerRuntime):
    thread_id = config.get("configurable", {}).get("thread_id", "no-thread")
    if runtime.execution_runtime is None:   # Studio is only reading the graph's shape or a thread's history
        return create_deep_agent(model=model_name(), system_prompt=system_prompt(thread_id))
    sandbox = await asyncio.to_thread(get_or_create_sandbox)
    backend = LangSmithSandbox(sandbox=sandbox)
    await asyncio.to_thread(ensure_setup, backend)
    gate = ExitGate(backend, INPUTS, f"{OUTPUTS}/{thread_id}", max_rounds=int(os.environ.get("GATE_MAX_ROUNDS", "3")))
    batch = EVIDENCE / os.environ.get("GATE_REPLAY_EVIDENCE", "baseline-01a2423d") / "before"
    seed = SeedBatch(gate, batch, os.environ.get("GATE_REPLAY_TEST", "messy"))
    return create_deep_agent(model=model_name(), system_prompt=system_prompt(thread_id), backend=backend,
                             middleware=[seed, gate])
