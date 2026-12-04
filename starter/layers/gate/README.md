# Exit gate

The agent cannot finish until a deterministic verifier passes on its output folder. The prompt is unchanged: the gate is one more step in the harness.

- `__init__.py`: the middleware. When the model ends its turn without a tool call, it runs the verifier in the sandbox. On failure the failure list goes back to the model and the loop continues, for at most `GATE_MAX_ROUNDS` (3) rounds; after that the run ends with the open failures stated.
- `verify.py`: the verifier, standard library only. Nine checks, each a rule from the request, `ESCALATION_POLICY.md` or `PRODUCT_TERMS.md`. It never sees the expected tiers.

| Check | Fails when |
|---|---|
| `files_present` | `briefing.md`, `triage.csv` or `summary.json` is missing |
| `triage_columns` | `triage.csv` lacks `complaint_id` or `tier` |
| `row_coverage` | a complaint has no triage row, an unknown one, or two |
| `tiers_valid` | a tier is not E1–E4 |
| `policy_r4_r2c` | a blank narrative is not E4, or `timely_response` = No is below E2 |
| `draft_coverage` | an E1/E2 complaint has no draft, or another complaint has one |
| `draft_wording` | a draft names the tier, the handling team or the escalation reason, or promises a refund, a timeline or an outcome |
| `no_sensitive_numbers` | a saved file holds a card- or SSN-shaped number |
| `summary_matches_triage` | the tier counts in `summary.json` differ from `triage.csv` |

## Run it

```bash
cd starter
./run.sh gate messy                                                              # gate on
GATE_SABOTAGE=1 GATE_MODE=observe LABEL=gate-observe-sabotage ./run.sh gate messy  # damage ships
GATE_SABOTAGE=1 LABEL=gate-enforce-sabotage ./run.sh gate messy                    # damage repaired
```

`GATE_SABOTAGE=1` damages the finished deliverable once, just before the first verification: it deletes one draft, adds a forbidden promise to another, and drops the last row of `triage.csv`. In the trace, look for the tool runs `exit_gate_sabotage` and `exit_gate_verify`.

Measured results and how to read them: `HACKATHON.md`, section Results.

## Demo in LangSmith Studio (about 45 seconds)

```bash
cd starter && uv run langgraph dev
```

1. In Chrome open `https://smith.langchain.com/studio/?baseUrl=http://127.0.0.1:2024`.
2. Pick the assistant **`gate_replay`**, start a new thread, send `Check the saved batch.`
3. The chat shows the gate's message (`EXIT GATE … 10 check(s) failed`), the agent reading the 10 drafts and fixing one sentence in each, and its summary.
4. In the Trace panel: `exit_gate_verify` (failed, 10 failures) at the start, `exit_gate_verify` (passed) at the end.

Every new thread starts from the same saved batch, so the demo can be repeated. Measured through the local Agent Server (run `01a24273-a13a-70a0-9e51-e34105642f46`): 46 s, 128,506 tokens, 9 model calls; the files it produced are identical to `evidence/baseline-01a2423d/after/`.

The gate also works on the normal assistant: put `HARNESS=gate` in `starter/.env`, restart `langgraph dev`, pick `complaint_desk`. A full run there takes about 5 minutes.

## Regression cases, no model call

```bash
cd starter && uv run python -m layers.gate.test_verify   # ends with ALL VERIFIER CASES PASSED
```

Phrases the wording check must allow and must reject, and the two saved batches in `evidence/`. Every mistake the verifier makes becomes a case here.

## Acceptance test: repair the real failing batch

```bash
cd starter
uv run python -m layers.gate.replay layers/gate/evidence/baseline-01a2423d messy   # ends with ACCEPTANCE: PASS
```

`evidence/baseline-01a2423d/before/` is the baseline run's output, as saved: all 10 drafts name the internal team. The replay uploads it to a fresh sandbox folder, runs the gate, and writes `after/`, `diff.patch` and `REPORT.md`. It passes when the verifier passes, no draft names the internal team, `triage.csv` is byte-identical, tier accuracy is unchanged, and every draft sentence without a flagged phrase is in `after/` word for word.

Measured (run `d341f95e-c39b-465e-8052-e9da138bc19e`): 10 of 10 drafts → 0 of 10; `triage.csv`, `summary.json`, `briefing.md` identical; 110 of 110 unflagged sentences kept; one sentence rewritten per draft; 117,964 tokens, 9 model calls, 42 s.

The repair agent starts with a fresh context: the gate's failure message, not the original conversation.

## Still weak

- The wording check is a keyword list and has been wrong once: it flagged the customer's 60-day dispute window as a promised timeline, and the repair removed a correct sentence from a draft (run `01a24258-07fe`). That case is fixed and is the first regression case in `test_verify.py`; others like it are likely.
- The wording rules are tested phrases, not an understanding of the policy. "Card transactions can be disputed within 60 days" was still flagged after the first fix and needed its own case.
- The repair of the baseline batch did not need a model: replacing two literal phrases gives the same ten drafts. The replay shows a real failure detected and repaired, not that an LLM was necessary for this edit.
- It reads the whole draft file, so an internal note inside a draft fails it. `score.py` ignores such notes.
- A repair round inside a run is expensive, because the whole conversation is sent again: the run with one repair round used 1.0 M tokens more than the run without. The replay, with a fresh context, repaired 10 drafts for 0.12 M. The gate does not yet hand the repair to a fresh-context subagent inside a run. A repair subagent with a fresh context would be cheaper.
- It checks two policy rules that need no judgement (R4, R2c). A wrong E1 or E3 passes.
