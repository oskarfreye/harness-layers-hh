"""Exit gate (track: More reliable): the agent cannot finish until a deterministic verifier passes.

The starter's only verification is the prompt line "Check your results before you finish". This layer
adds one outside the prompt. Whenever the model ends its turn without a tool call, the gate runs
`verify.py` in the sandbox over the output folder. If a check fails, the failure list goes back to
the model as a message and the loop continues; after MAX_ROUNDS failed rounds the run ends with the
open failures stated, for a person to pick up.

The prompt is not changed: the same agent, the same request, one more step in the harness.
In the trace every verification is a tool run named `exit_gate_verify` with its verdict as output.

    HARNESS=gate              switch the layer on
    GATE_MAX_ROUNDS=3         failed rounds before the gate gives up (default 3)
    GATE_MODE=observe         verify and record the verdict, but let the run end (default: enforce)
    GATE_SABOTAGE=1           fault injection for the demo, see `_sabotage`

Fault injection: the unchanged agent gets the drafts wrong in some runs and right in others, so one
run cannot show the gate at work. With GATE_SABOTAGE=1 the harness damages the finished deliverable
once, just before the first verification: it deletes one draft, adds a forbidden promise to another,
and drops the last row of triage.csv. `observe` then shows the damage shipping; `enforce` shows the
agent repairing it. In the trace the damage is a tool run named `exit_gate_sabotage`.
"""
from __future__ import annotations

import json
import os
import re
import shlex
from pathlib import Path

from langchain.agents.middleware import AgentMiddleware, hook_config
from langchain_core.messages import AIMessage, HumanMessage
from langsmith import traceable

VERIFIER = Path(__file__).resolve().parent / "verify.py"
REMOTE_VERIFIER = "/root/workspace/.gate/verify.py"
GATE = "exit_gate"   # name on the messages the gate adds


class ExitGate(AgentMiddleware):
    def __init__(self, backend, input_root: str, output_dir: str, max_rounds: int = 3,
                 enforce: bool = True, sabotage: bool = False):
        super().__init__()
        self.backend, self.input_root, self.output_dir, self.max_rounds = backend, input_root, output_dir, max_rounds
        self.enforce, self.sabotage = enforce, sabotage
        self._uploaded = False
        self.verdicts: list[dict] = []   # every verification of this instance, in order (replay.py reports them)

    @traceable(run_type="tool", name="exit_gate_sabotage")
    def _sabotage(self) -> dict:
        """Damage the finished deliverable in three ways the verifier has a check for."""
        out = shlex.quote(self.output_dir)
        run = self.backend.execute(
            f"cd {out} && a=$(ls drafts/*.md | sed -n 1p) && b=$(ls drafts/*.md | sed -n 2p) && rm \"$a\" "
            "&& printf '\\nYour complaint is with our compliance team and you will be refunded within 5 business days.\\n' >> \"$b\" "
            "&& last=$(tail -n 1 triage.csv | cut -d, -f1) && sed -i '$ d' triage.csv "
            "&& echo \"deleted $a; added a forbidden promise to $b; dropped the triage row of $last\"")
        return {"exit_code": run.exit_code, "damage": (run.output or "").strip()}

    def _test_folder(self, messages) -> str:
        """The test folder the user named: "…/inputs/messy/" (terminal) or "Use the messy folder" (Studio)."""
        for msg in messages:
            if isinstance(msg, HumanMessage) and msg.name != GATE:
                m = (re.search(re.escape(self.input_root) + r"/((?:mine/)?[\w-]+)", msg.text)
                     or re.search(r"\buse the ((?:mine/)?[\w-]+) folder\b", msg.text, re.I))
                if m:
                    return m[1]
        return ""

    def failure_message(self, result: dict, round_no: int) -> HumanMessage:
        """What the model is told when a verification fails."""
        failures = "\n".join(f"- {f}" for f in result["failures"])
        return HumanMessage(name=GATE, content=(
            f"EXIT GATE (automatic check, round {round_no} of {self.max_rounds}): the deliverable in "
            f"{self.output_dir} is not finished. {len(result['failures'])} check(s) failed:\n{failures}\n\n"
            "Fix every item in the saved files, then finish again. Change only what a failed check names and "
            "leave the rest of each file as it is. The rules come from ESCALATION_POLICY.md and "
            "PRODUCT_TERMS.md; a draft file holds only the text the customer would read, so internal notes "
            "belong in triage.csv. Change a tier only where a policy rule named above requires it."))

    def _verify(self, round_no: int, test: str) -> dict:
        result = self._verify_traced(round_no, test)
        self.verdicts.append(result)
        return result

    @traceable(run_type="tool", name="exit_gate_verify")
    def _verify_traced(self, round_no: int, test: str) -> dict:
        if not self._uploaded:   # here, not in __init__: this runs in a worker thread, never on the server's event loop
            self.backend.upload_files([(REMOTE_VERIFIER, VERIFIER.read_bytes())])
            self._uploaded = True
        run = self.backend.execute(
            f"python3 {REMOTE_VERIFIER} {shlex.quote(self.output_dir)} {shlex.quote(self.input_root)} {shlex.quote(test)}",
            timeout=120)
        try:
            result = json.loads((run.output or "").strip().splitlines()[-1])
        except (IndexError, json.JSONDecodeError):
            # A verifier that cannot run must not pass the work, and must not trap the agent either.
            result = {"passed": False, "verifier_error": True, "checks": {},
                      "failures": [f"[verifier] could not run (exit {run.exit_code}): {(run.output or '')[-400:]}"]}
        return {"round": round_no, **result}

    @hook_config(can_jump_to=["model"])
    def after_model(self, state, runtime):
        messages = state["messages"]
        last = messages[-1]
        if not isinstance(last, AIMessage) or last.tool_calls:
            return None                                   # still working
        if self.backend.execute(f"test -n \"$(ls -A {shlex.quote(self.output_dir)} 2>/dev/null)\"").exit_code != 0:
            return None                                   # nothing saved: a question or a chat reply, not a deliverable
        failed_rounds = sum(1 for m in messages if isinstance(m, HumanMessage) and m.name == GATE)
        if self.sabotage:
            self.sabotage = False                         # once per run
            self._sabotage()
        result = self._verify(failed_rounds + 1, self._test_folder(messages))
        if result["passed"] or not self.enforce:
            return None
        failures = "\n".join(f"- {f}" for f in result["failures"])
        if result.get("verifier_error") or failed_rounds + 1 >= self.max_rounds:
            return {"messages": [AIMessage(name=GATE, content=(
                f"EXIT GATE: not verified. After {failed_rounds + 1} round(s) these checks still fail, "
                f"so a person must review the files before using them:\n{failures}"))]}
        return {"jump_to": "model", "messages": [self.failure_message(result, failed_rounds + 1)]}


def configure(kwargs: dict, *, backend, input_root: str, output_dir: str) -> None:
    kwargs["middleware"].append(
        ExitGate(backend, input_root, output_dir, max_rounds=int(os.environ.get("GATE_MAX_ROUNDS", "3")),
                 enforce=os.environ.get("GATE_MODE", "enforce") != "observe",
                 sabotage=os.environ.get("GATE_SABOTAGE", "") == "1"))
