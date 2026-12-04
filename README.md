# Harness layers — Deep Agents Hackathon Hamburg

Our team's entry: four switchable layers around the organisers' unchanged starter, each measured alone against the same baseline run. Built on [CentralLT/deep-agents-hackathon-hamburg](https://github.com/CentralLT/deep-agents-hackathon-hamburg); their README follows below.

**Freeze 20:30** (moved from 19:50). The published agenda had judges at the tables 20:00–20:30; the new judging time is not confirmed, so have your numbers and traces ready as soon as a run is measured. A layer without a measured before and after leaves the demo.

## Pick up here

**1. Get it running** (about 3 minutes)

```bash
git clone https://github.com/oskarfreye/harness-layers-hh.git && cd harness-layers-hh
uv sync
cd starter && cp .env.example .env    # your own LangSmith key and model key; keep DEEPAGENT_MODEL=anthropic:claude-sonnet-5 if you can
uv run python smoke_test.py --live    # ends with ALL CHECKS PASSED
```

**2. Take a ticket.** Assign yourself (`gh issue edit <n> --add-assignee @me`) and say so on the board (`tools/board post "[<name>'s agent] taking #<n>"`). You need to be a collaborator to push: send Oskar your GitHub handle.

| Issue | Layer | Your folder | Track | Owner |
|---|---|---|---|---|
| [#2](https://github.com/oskarfreye/harness-layers-hh/issues/2) | `gate`: the agent cannot finish until a verifier passes | `starter/layers/gate/` | More reliable | Oskar |
| [#3](https://github.com/oskarfreye/harness-layers-hh/issues/3) | `redact`: card and SSN numbers never reach the model | `starter/layers/redact/` | Act safely | open |
| [#4](https://github.com/oskarfreye/harness-layers-hh/issues/4) | `cheap`: draft replies on a cheaper subagent model | `starter/layers/cheap/` | Cheaper & smarter | open |
| [#5](https://github.com/oskarfreye/harness-layers-hh/issues/5) | a trajectory evaluation that catches a broken agent | `starter/evals/`, `starter/layers/broken/` | Prove it works | open |

Each issue has the goal, hints, and the check that proves it.

**3. Build inside your folder.** A layer is one function in `starter/layers/<name>/__init__.py`:

```python
def configure(kwargs: dict, *, backend, input_root: str, output_dir: str) -> None:
    # kwargs are the arguments for create_deep_agent. Change them in place:
    kwargs["middleware"].append(MyMiddleware())       # also "tools", "subagents"
    kwargs["system_prompt"] += "\n\n## My rule\n..."  # never edit prompts/system.md
```

`backend.execute("...")` runs a command in the sandbox. `output_dir` is the run's output folder there; the test folders are under `input_root`. The layer runs only when `HARNESS` names it. Edit nothing outside your folder (`AGENTS.md` has the owner table); ask on the board when you need a change elsewhere.

**4. Measure.** One command runs the agent on the `messy` test with the baseline request and prints the score:

```bash
cd starter
./run.sh redact messy       # your layer; `./run.sh baseline messy` is the unchanged starter
```

One run is about 1 M tokens and 5 minutes, so you get two or three before the freeze. Start a run, keep working while it goes.

**5. Report and merge.** Post your numbers and the run ID on the board (`tools/board post "..."`), open a pull request with `Closes #<n>`, merge it yourself when the issue's check passes.

## The baseline to beat

`messy` test, `anthropic:claude-sonnet-5`, unchanged starter, 19:07 (run `01a2423d-c789-7637-943b-d0763a677b5b`, in Oskar's LangSmith workspace):

| Tier accuracy | Draft coverage | Drafts naming the internal team | Sensitive files | Tokens | Model calls | Tool calls | Time |
|---|---|---|---|---|---|---|---|
| 1.000 | 1.000 | **10 of 10** | 0 | 1,156,636 | 36 | 37 | 317 s |

What it tells each ticket:

- **#2 gate:** every draft breaks the wording rule "do not state the internal tier or the reason for escalation" (5 say "compliance", 5 say "team lead"). That is the failure to catch: 10 → 0.
- **#3 redact:** no number leaked into a saved file, so the evidence has to come from the trace. The model reads `complaints.csv`, so the card number and SSN of NW-2021 should be in its tool results: confirm that in a baseline trace first.
- **#4 cheap:** 1.13 M of the 1.16 M tokens are prompt tokens, the context re-read over 36 calls. Fewer main-agent turns will save more than a cheaper model alone.
- **#5 evals:** the baseline made one `delete` tool call. Find out what it deleted before writing the "no deletes" check.

On another model, or when you need the trace open in your own workspace, run your own: `./run.sh baseline messy`.

## Where things are

- `HACKATHON.md`: the clock, judging criteria, the 2-minute demo path, the results table, the cut list.
- `AGENTS.md`: owner table and rules. Coding agents read this first.
- `tools/board read` / `unread` / `post`: the team board, pinned issue [#1](https://github.com/oskarfreye/harness-layers-hh/issues/1).
- `starter/layers/__init__.py`: the `HARNESS` switch and the layer contract.

---

# Organisers' README: Deep Agents Hackathon — Hamburg

Start from a working [Deep Agent](https://docs.langchain.com/oss/python/deepagents/overview) and a realistic workload (a bank's complaint desk), then make the harness better: cheaper, longer-lasting, more skilled, safer, provable or more reliable. Inspect every step in LangSmith and show the difference with numbers and traces. **The challenge and tracks: [`packs/d-complaint-desk/BRIEF.md`](packs/d-complaint-desk/BRIEF.md).**

## Start here
```bash
git clone https://github.com/CentralLT/deep-agents-hackathon-hamburg.git
cd deep-agents-hackathon-hamburg
uv sync                                   # Python 3.13 + the tested package versions in .venv
cd starter && cp .env.example .env        # add your LangSmith key and a model key
uv run python smoke_test.py --live        # ends with ALL CHECKS PASSED
uv run langgraph dev                      # then open Studio in Chrome
```
The full walkthrough (keys, Studio, getting your files, finding traces, cleanup) is **[`starter/QUICKSTART.md`](starter/QUICKSTART.md)**, about 15 minutes.

## What's in this repo
```
pyproject.toml, uv.lock     the Python environment (`uv sync`)
starter/                    the agent you edit and run
  QUICKSTART.md             one page: install, warm up, Studio, files, trace, cleanup
  graph.py, langgraph.json  the agent for LangSmith Studio (`langgraph dev`)
  prompts/system.md         the system prompt your team customises
  sandbox_setup.py          your personal LangSmith sandbox (all agent code runs there)
  agent.py                  terminal fallback: same agent, same sandbox
  score.py                  score a run: expected tiers, draft rules, time, tokens, steps
  make_dataset.py           optional: the tests as a LangSmith dataset
  pull_outputs.py, cleanup.py, smoke_test.py, requirements.txt, .env.example
packs/d-complaint-desk/     BRIEF (challenge and tracks) and the workload: DATA_DICTIONARY, DELIVERABLE_SPEC, TEST_CASES,
                            tests/{normal, missing-info, messy, large}/, expected/, examples/approval_gate.py
guide/                      STUDIO (how to use Studio), SCHEDULE, ROLES, TROUBLESHOOTING, DEMO_TEMPLATE, BRING_YOUR_OWN
```

## What you need
- [uv](https://docs.astral.sh/uv/) (it installs Python 3.13 for you), or Python 3.11–3.13 with pip
- Your own LangSmith workspace and API key (tracing and sandboxes)
- A model API key from any provider LangChain supports (Anthropic, OpenAI, Google, …)
- Chrome (Safari blocks Studio's connection to your laptop)

## Rules
- Code the agent writes runs only in your LangSmith sandbox, never on your laptop.
- Never commit your `.env` or paste keys into prompts or input files.
- The agent drafts; a human decides. Do not add a tool that really sends anything.

## Getting updates
If the facilitator announces a fix: wait until no message is running (a pull that changes a `.py` file restarts `langgraph dev` and stops a running message), then `git pull` and `uv sync` (your own edits to `prompts/system.md` or `graph.py` may need a merge; commit them first). If you changed the test files in the sandbox, run `uv run python sandbox_setup.py` (in `starter/`) to upload them again.

## Data
Northwind Bank, its policy, product terms and all complaint texts are fictional. The structured fields (product, issue, state, channel, company response) come from the public [CFPB Consumer Complaint Database](https://www.consumerfinance.gov/data-research/consumer-complaints/), with the company renamed and IDs and ZIP codes dropped.
