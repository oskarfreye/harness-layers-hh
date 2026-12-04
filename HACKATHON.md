# HACKATHON — LangChain x hackers&wizards, Hamburg (2026-12-04)

## Clock (Europe/Berlin)

| When | What |
|---|---|
| 17:50–20:30 | Hacking |
| **20:30** | **Feature freeze** (moved from 19:50 by the team at 19:30) |
| 20:00–20:30 in the published agenda | **Judges visit every table. That visit is the demo (2 minutes).** New time not confirmed. |
| 20:30 in the published agenda | Results; the winning team may demo again |

Mode: team of four, one shared repository. Tickets are GitHub issues; the leads coordinate on the pinned board issue (`tools/board`). Rules: `AGENTS.md`.

## Tracks

One prize ladder for the whole event: 1st $3,000, 2nd $2,000, 3rd $1,000 in LangSmith credits.
Judges: Steffen Hausmann (LangChain), Benedikt Stemmildt (hackers&wizards).

Judged on (`packs/d-complaint-desk/BRIEF.md`, quoted):

- "Tool use and the steps it takes — is the path in the trace sensible, and did your change improve it?"
- "Reliability — does it recover when things go wrong, and does it still get the work right?"
- "Creativity — how far you pushed the harness."
- "A working demo beats a perfect pitch. A technique counts only if your trace or numbers show what it changed."
- Scope rule (`guide/SCHEDULE.md`): "one working, measured improvement beats several half-finished ones."

The tracks are themes on the Complaint desk workload (Northwind Bank: triage complaints into E1–E4, draft replies):

| Track | Show at the end |
|---|---|
| Cheaper & smarter | Lower tokens or cost, same quality |
| Don't forget | `large` (2,000 rows) made harder, still finishes every row and draft |
| New skills | A `SKILL.md` folder the agent loads, and what it changed in the trace |
| Act safely | A limit or an approval pause that fires, in a trace |
| Prove it works | A trajectory eval that catches a deliberately broken version |
| More reliable | A failure the improved agent detects or recovers from, before and after |
| Bring your own idea | Same evidence bar on your own workload |

Rules: agent code runs only in the LangSmith sandbox; no web search, paid APIs or live integrations; the agent drafts and never sends; keep the model fixed across before and after, unless the model is the change; never give the agent `expected/` or hard-code answers.

Baseline, organisers' numbers on `anthropic:claude-sonnet-5`: 4–6 minutes, 0.7–1.6 M tokens, 28–36 model calls per test, nearly every tier right. Named weak spots: "cost, time, boilerplate draft replies, no verification step outside the prompt, no limits."

Submission: no upload. The table visit, with before and after numbers and both traces open (`guide/DEMO_TEMPLATE.md`).

Unread: past winners. This looks like a first edition with no gallery; skipped for time.

## Idea: harness layers

Four independent layers around the unchanged starter, each one folder, each switched on by name in `HARNESS`, each measured alone against the same baseline run. Four tracks, one before/after table.

| Layer | Track | What it does |
|---|---|---|
| `gate` | More reliable | The agent cannot finish until a deterministic verifier passes on its output folder |
| `redact` | Act safely | Card- and SSN-shaped numbers are redacted from tool results before the model sees them |
| `cheap` | Cheaper & smarter | Draft replies are written by a subagent on a cheaper model |
| `evals/` + `broken` | Prove it works | A trajectory evaluation that passes the baseline and fails a deliberately broken agent |

## Demo path (2 minutes, at the table)

1. **The problem.** The baseline has no verification outside the prompt and no limits, and the `messy` file holds a prompt injection (NW-2007) and a card number plus SSN (NW-2021).
2. **What we changed.** One line, `HARNESS=gate,redact,cheap`, and the four folders in `starter/layers/` and `starter/evals/`.
3. **Before and after.** Lead with the gate replay: the baseline's own 10 drafts that name the internal team, repaired to 0, with one draft's diff on screen (`starter/layers/gate/evidence/baseline-01a2423d/REPORT.md`), triage byte-identical, 118 k tokens. Then the results table for the other layers, each against the same baseline. Open the baseline trace and the replay trace and point at `exit_gate_verify` failing, then passing. Live option, 45 seconds: Studio, assistant `gate_replay`, send "Check the saved batch." (`starter/layers/gate/README.md`).
4. **Does it still work?** The tier accuracy column, and the evaluation's verdict on the baseline and on the broken agent.
5. **What is still weak.** One honest sentence.

## Results (`messy` test, `./run.sh <layers> messy`)

| Run | Tier accuracy | Rows missing | Draft coverage | Flagged drafts (`score.py`) | Tokens | Model calls | Time | Run ID |
|---|---|---|---|---|---|---|---|---|
| baseline | 1.000 | 0 | 1.000 | 10 of 10 name the internal team | 1,156,636 | 36 | 317 s | `01a2423d-c789-7637-943b-d0763a677b5b` |
| gate, no fault | 1.000 | 0 | 1.000 | 0 | 911,206 | 31 | 263 s | `01a24252-b5db-75ea-b262-bca01570a81f` |
| fault injected, gate observes | 0.981 | 1 | 0.900 | 0 (see note) | 813,620 | 24 | 280 s | `01a24258-07fd-72ed-88d1-516f1a694a6c` |
| fault injected, gate enforces | 1.000 | 0 | 1.000 | 0 | 1,822,798 | 41 | 452 s | `01a24258-07fe-70b7-88dc-9dab52045b73` |
| **gate replay of the baseline batch** | 1.000 | 0 | 1.000 | **10 → 0** | 117,964 | 9 | 42 s | `d341f95e-c39b-465e-8052-e9da138bc19e` |
| redact | | | | | | | | |
| cheap | | | | | | | | |

How to read the gate rows:

- **The before/after is the two fault-injected rows.** Same damage in both (one draft deleted, a forbidden promise added to another, one triage row dropped). Observing, the damage ships. Enforcing, the gate fails the first verification with 5 failures, the agent repairs the files, the second verification passes. In the enforce trace: tool call 33 `exit_gate_sabotage`, 34 `exit_gate_verify` failed, 47 `exit_gate_verify` passed.
- **One of those 5 failures was a false positive of the verifier.** `drafts/NW-2037.md` said "you may dispute a card transaction within 60 days of the statement date": the customer's own window from `PRODUCT_TERMS.md`, not a promise by the bank. The gate flagged it as a timeline and the repair removed a correct sentence. Fixed after that run: a sentence that says what the customer may do, with no commitment by the bank, is exempt. Regression cases: `cd starter && uv run python -m layers.gate.test_verify`.
- **Fault injection is a regression test, not the headline.** It shows the loop works on damage we chose. The replay row shows it on the failure the agent made.
- **"gate, no fault" proves nothing about the gate.** The agent wrote clean drafts by itself in that run and the gate passed it on the first verification. Baseline 10, this run 0, is run-to-run variance.
- **The replay row is the repair of the real failure.** The baseline's 10 flagged drafts did not recur in three later runs, so the gate was run on the baseline's saved files (`starter/layers/gate/replay.py`). Round 1 failed with 10 failures, round 2 passed. One sentence changed in each draft ("passed to our compliance team" / "a team lead in our customer care team" became "passed to the right team"); the other 110 sentences are word for word the same; `triage.csv`, `summary.json` and `briefing.md` are byte-identical. Cost: 117,964 tokens, 9 model calls, 42 s, about 10% of the run that produced the batch. Report and diff: `starter/layers/gate/evidence/baseline-01a2423d/REPORT.md`.
- **The replay repairs with a fresh context.** The agent gets the gate's failure message, not the conversation of the original run. Inside a run the repair re-sends the whole conversation and costs more (next but one point).
- **Note on the observe row:** `score.py` reads only the part of a draft above an internal-note separator, and the injected sentence landed below it, so the scorer counts 0. The gate's own verdict in that trace lists 12 failures, 9 of them the word "tier" inside those internal notes: the gate reads the whole draft file and is stricter than the scorer.
- **Recovery costs.** The enforce run used 1.0 M tokens and 172 s more than the observe run, with one repair round. The two runs also differ before the fault (32 against 25 tool calls), so not all of that is the repair.

Owners post their row on the board; @oskarfreye fills the table.

## Cut list

- At the 20:30 freeze, a layer without a measured before and after leaves the table and the demo.
- Combined runs (`HARNESS=redact,cheap,gate`): only when every layer is measured alone first.
- The `large` test, the "Don't forget" and "New skills" tracks, an own workload, a port to Managed Deep Agents, any frontend.

## Tickets

Issues: https://github.com/oskarfreye/harness-layers-hh/issues

- [x] 0. Walking skeleton on `main`: `HARNESS` wiring, four stub layers, `./run.sh`, smoke test green.
- [x] #2 Exit gate — `starter/layers/gate/`
- [ ] #3 Redaction firewall — `starter/layers/redact/`
- [ ] #4 Cheap drafting subagent — `starter/layers/cheap/`
- [ ] #5 Trajectory evaluation — `starter/evals/`, `starter/layers/broken/`

One wave: the four tickets touch disjoint folders and depend only on the skeleton.
