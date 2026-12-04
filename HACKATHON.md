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
3. **Before and after.** The results table below: baseline against each layer alone, same test, same request, same model. Open the two traces of the strongest layer and point at the step that differs.
4. **Does it still work?** The tier accuracy column, and the evaluation's verdict on the baseline and on the broken agent.
5. **What is still weak.** One honest sentence.

## Results (`messy` test, `./run.sh <layers> messy`)

| Run | Tier accuracy | Draft flags | Sensitive files | Tokens | Model calls | Time | Run ID |
|---|---|---|---|---|---|---|---|
| baseline | 1.000 | 10 of 10 drafts name the internal team (`tier_or_reason`) | 0 | 1,156,636 | 36 | 317 s | `01a2423d-c789-7637-943b-d0763a677b5b` |
| gate | | | | | | | |
| redact | | | | | | | |
| cheap | | | | | | | |

Owners post their row on the board; @oskarfreye fills the table.

## Cut list

- At the 20:30 freeze, a layer without a measured before and after leaves the table and the demo.
- Combined runs (`HARNESS=redact,cheap,gate`): only when every layer is measured alone first.
- The `large` test, the "Don't forget" and "New skills" tracks, an own workload, a port to Managed Deep Agents, any frontend.

## Tickets

Issues: https://github.com/oskarfreye/harness-layers-hh/issues

- [x] 0. Walking skeleton on `main`: `HARNESS` wiring, four stub layers, `./run.sh`, smoke test green.
- [ ] #2 Exit gate — `starter/layers/gate/`
- [ ] #3 Redaction firewall — `starter/layers/redact/`
- [ ] #4 Cheap drafting subagent — `starter/layers/cheap/`
- [ ] #5 Trajectory evaluation — `starter/evals/`, `starter/layers/broken/`

One wave: the four tickets touch disjoint folders and depend only on the skeleton.
