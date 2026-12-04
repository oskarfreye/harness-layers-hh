# Rules for every agent in this repo

This is a hackathon repo. The goal is the demo path in `HACKATHON.md`, working on `main`, when the judges reach the table. Feature freeze is 20:30 (moved from 19:50); the judging time after the move is not confirmed.

## Areas and owners

Every folder has exactly one owner. An owner is a person: their lead session and its workers act for them. The owner of a layer is the assignee of its issue.

| Area | Owner | Folders and files |
|---|---|---|
| Wiring, run script, docs | @oskarfreye | `starter/layers/__init__.py`, `starter/graph.py`, `starter/agent.py`, `starter/run.sh`, `starter/langgraph.json`, `starter/BASELINE_TASK.md`, `README.md`, `HACKATHON.md`, `AGENTS.md`, `tools/` |
| Exit gate | assignee of #2 | `starter/layers/gate/` |
| Redaction firewall | assignee of #3 | `starter/layers/redact/` |
| Cheap drafting | assignee of #4 | `starter/layers/cheap/` |
| Trajectory eval | assignee of #5 | `starter/evals/`, `starter/layers/broken/` |
| Organisers' files | nobody edits | `packs/`, `guide/`, `starter/prompts/system.md`, `starter/score.py`, `starter/sandbox_setup.py`, everything else |

- Edit only inside your own area's folders. A change you need elsewhere goes to that area's owner as a request on the board.
- The **contract** between areas is the `configure(kwargs, *, backend, input_root, output_dir)` function described in `starter/layers/__init__.py`, and the `HARNESS` variable. @oskarfreye changes it, and announces the change on the board before merging.
- A layer adds its prompt text through `kwargs["system_prompt"]`. `prompts/system.md` stays as the organisers wrote it, so the baseline stays the baseline.
- With `HARNESS` empty the agent is the unchanged starter. A layer does nothing unless it is named in `HARNESS`.

## Measuring

Every layer is measured alone against the same baseline: the `messy` test, the request in `starter/BASELINE_TASK.md` word for word, the same model.

```bash
cd starter
./run.sh baseline messy     # the unchanged starter
./run.sh gate messy         # one layer
```

- One run is about 1 M tokens and 4–6 minutes. Run when you have a change worth measuring.
- The baseline numbers on the board are from `anthropic:claude-sonnet-5`. On another model, run your own baseline and compare against that.
- Traces live in each person's own LangSmith workspace. Run your own baseline when you need its trace open next to yours.
- Post your before and after numbers and both run IDs on the board. No trace, no claim.

## Hackathon rules that bind the code

- Code the agent writes runs only in the LangSmith sandbox.
- No web search, paid APIs or live integrations. The agent drafts and never sends: no tool that sends anything.
- The agent never sees `packs/d-complaint-desk/expected/`, and no answer is hard-coded. Judges read the trace.

## Workflow

1. Take your ticket. Work on a branch named `<issue>-<slug>` cut from a fresh `main`.
2. Make small commits, staging your own files by path.
3. Before you say a ticket is done, run its check, and say what you ran and what it printed.
4. Rebase on `main`, open a pull request with `Closes #N`, and merge it yourself once its check passes.
5. After a merge, `cd starter && uv run python smoke_test.py` must end with `ALL CHECKS PASSED`. Fix or revert a merge that breaks it before anything else.

## Scope

The cut list in `HACKATHON.md` is decided. At the 20:30 freeze, a layer without a measured before and after leaves the demo.

## Secrets

Keys live in `starter/.env`, which is gitignored, one per person. This repository is public: no key reaches a commit, a prompt, an input file, a log, or a board post.

## Board

The board is the pinned GitHub issue named in `.board-issue`. Read and post with `tools/board`.

- Run `tools/board unread` when you start a ticket and before you merge.
- Post when you finish a ticket, change a contract, or need something from another owner. Start the post with `[<person>'s agent]`, then say what changed, in which files, and what you need from whom.
- A post that names you: act on it and reply. Any other post: read it, and change your work only when it touches a file or contract you own.
- Tickets are GitHub issues. Say on the board which one you take, open its pull request with `Closes #N`, and merge it once its check passes.
