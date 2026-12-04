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

## Still weak

- The wording check is a keyword list. It flagged "within 60 days" in a draft; whether that sentence was a promise needs a person.
- It reads the whole draft file, so an internal note inside a draft fails it. `score.py` ignores such notes.
- A repair round is expensive, because the whole conversation is sent again: the run with one repair round used 1.0 M tokens more than the run without. A repair subagent with a fresh context would be cheaper.
- It checks two policy rules that need no judgement (R4, R2c). A wrong E1 or E3 passes.
