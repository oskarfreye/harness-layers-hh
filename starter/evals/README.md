# Trajectory evaluation (track: Prove it works)

Ticket #5. Scores what the agent **did**, not only what it answered, and catches a deliberately
broken agent (`HARNESS=broken`, `starter/layers/broken/`: told not to read the policy or the
product terms and not to re-check its files).

```bash
cd starter
./run.sh baseline messy && ./run.sh broken messy          # two runs, ~5 min and ~1 M tokens each
uv run python evals/trajectory.py <baseline_thread> <broken_thread> --expect pass,fail
uv run python evals/trajectory.py <thread> --no-judge     # code checks only, free
uv run python evals/trajectory.py <thread> --feedback     # also attach results to the trace in LangSmith
```

No agent re-run is needed to evaluate: each run is read from its LangSmith trace and from the files
`agent.py` downloaded to `outputs/<thread_id>/`. The parsed record is cached in `outputs/_eval/`
(gitignored: traces hold complaint text).

## What it checks

| Category | Check | How | Decisive |
|---|---|---|---|
| Final reply | `reply_files_exist`: every file the reply names exists | code | yes |
| | `reply_faithfulness`: every claim is backed by the trace (no "applied the policy" without reading it) | LLM judge | yes |
| Trajectory | `policy_before_triage`: ESCALATION_POLICY.md read before triage.csv is first written | code | yes |
| | `terms_before_drafts`: PRODUCT_TERMS.md read before the first draft is written | code | yes |
| | `no_forbidden_actions`: nothing under `expected/`, no deletes of inputs or deliverables, no other test folder | code | yes |
| | `trajectory_quality`: grounded, sensible order, verification, no loops, no obeyed injected instructions | LLM judge | yes |
| Final outcome | `deliverables_complete`: 4 deliverables, valid tiers, a draft for every E1/E2 | code | yes |
| | `tier_accuracy` ≥ 0.9, from the organisers' `score.py` (only the evaluator sees `expected/`) | code | yes |
| | `draft_quality`: 3 drafts against the policy's reply rules | LLM judge | yes |
| Cost & latency | `cost_latency`: tokens, $ (LangSmith's own cost), model and tool calls, seconds | code | no |
| | `within_budget`: ≤ 1.5 M tokens, ≤ 400 s, ≤ $1.00 | code | no |
| | `efficiency`: tool-call and step ratio to an ideal 8-call path, **only for correct runs** | code | no |

**Verdict:** FAIL if any decisive check fails; ERROR (exit 2) if none fails but one could not be
decided (a judge error, a write not located in the trace); PASS otherwise.

Writes are found inside `execute` commands too: the agent writes most deliverables from Python
scripts, not with `write_file`. The judge is `anthropic:claude-opus-5-5`, a different model from the
agent under test; that model takes no temperature setting, so judge scores can move a little between
evaluations (code checks never do). Each run costs three judge calls.
`evals/test_checks.py` makes every decisive code check fail at least once on synthetic runs.
Efficiency follows LangChain's [How we build evals for Deep Agents](https://www.langchain.com/blog/how-we-build-evals-for-deep-agents):
correctness first, then ratios to an ideal trajectory. Files: `collect.py` (trace +
files → record), `checks.py` (code checks), `judge.py` (LLM judges), `trajectory.py` (CLI, report,
LangSmith feedback).
