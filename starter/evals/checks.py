"""Deterministic (code, no LLM) checks over a RunRecord from evals/collect.py.

    run_checks(record) -> list of {category, key, passed, score, decisive, detail, evidence_step}

Trajectory checks parse the tool calls in record["steps"]. Most deliverables are written inside
python heredocs run by `execute`, so a write is recognised by the command text (regexes below).
False positives on writes are worse than misses, so the patterns are narrow.

    uv run python -c "import json,sys; sys.path.insert(0,'.'); from evals.checks import run_checks; ..."
"""
from __future__ import annotations

import csv
import re
import shlex
import sys
from pathlib import Path

STARTER = Path(__file__).resolve().parent.parent
if str(STARTER) not in sys.path:
    sys.path.insert(0, str(STARTER))

POLICY = "ESCALATION_POLICY.md"
TERMS = "PRODUCT_TERMS.md"
DELIVERABLES = ("triage.csv", "summary.json", "briefing.md")
BUDGET = {"tokens": 1_500_000, "latency_s": 400, "cost_usd": 1.00}

# ------------------------------------------------------------------ command parsing helpers

# open(<anything>, 'w'|'a'|'x'...) or open(..., mode='w'); the path expression may itself contain parentheses
OPEN_WRITE = re.compile(r"""open\s*\(.*?,\s*(?:mode\s*=\s*)?["'][wax]""")
PY_WRITE = re.compile(r"\.write_text\s*\(|\.write_bytes\s*\(")
PY_WRITE_CSV = re.compile(r"\.to_csv\s*\(|\bjson\.dump\s*\(|\.to_json\s*\(")
# '>' or '>>' as a redirect: not part of '2>', '&>', '->', '=>', '>=', '<<', and not '>&'
REDIRECT = re.compile(r"""(?<![\d&\-=>|<])>>?(?![&=>])\s*["']?([^\s|;&<"']+)""")
GLOB = re.compile(r"[*?\[]")
NONLITERAL = re.compile(r"[*?\[\]$`{}~]")
HEREDOC = re.compile(r"""(?<!<)<<(?!<)-?\s*(["']?)(\w+)\1""")
SCRIPT_EXT = (".py", ".sh")
MKDIR = re.compile(r"\bmkdir\b|\bmakedirs\s*\(|\.mkdir\s*\(")
SEG_SPLIT = re.compile(r"&&|\|\||;|\||\n")

# literal that must appear (on the line, or in a variable assigned from it) for a write call to count
TARGET_LIT = {
    "triage.csv": re.compile(r"triage\.csv"),
    "drafts/": re.compile(r"(?<![\w])drafts(?![\w])"),
}


def _non_comment(cmd: str) -> list[str]:
    return [ln for ln in cmd.splitlines() if not ln.lstrip().startswith("#")]


def _cmd(step: dict) -> str:
    return str(step.get("args", {}).get("command", ""))


def _path_arg(step: dict) -> str:
    a = step.get("args", {})
    return str(a.get("file_path") or a.get("path") or a.get("pattern") or "")


def _tokens(seg: str) -> list[str]:
    try:
        return shlex.split(seg)
    except ValueError:
        return seg.split()


def _base(p: str) -> str:
    return p.strip().strip("\"'").rstrip("/").rsplit("/", 1)[-1]


def _parse_command(cmd: str) -> dict:
    """Split a shell command into shell lines, python/heredoc body lines and authored files.

    shell:    lines outside heredoc bodies (comments dropped)
    py:       shell lines plus the bodies of heredocs that are executed (python3 - <<EOF ...)
    authored: [(dest, body)] for `cat > dest <<EOF` / `tee dest <<EOF`: the body is file content, not run here
    """
    shell, bodies, authored = [], [], []
    lines = cmd.splitlines()
    i = 0
    while i < len(lines):
        ln = lines[i]
        i += 1
        if ln.lstrip().startswith("#"):
            continue
        shell.append(ln)
        m = HEREDOC.search(ln)
        if not m:
            continue
        tag, body = m.group(2), []
        while i < len(lines) and lines[i].strip() != tag:
            body.append(lines[i])
            i += 1
        i += 1   # closing tag (missing when the command was truncated)
        head = ln.lstrip()
        first = head.split(None, 1)[0] if head.split() else ""
        if first in ("cat", "tee"):
            if first == "tee":
                toks = [t for t in _tokens(head.split("<<")[0])[1:] if not t.startswith("-")]
                dest = toks[-1] if toks else ""
            else:
                rd = REDIRECT.search(ln)
                dest = rd.group(1) if rd else ""
            authored.append((dest, "\n".join(body)))
        else:
            bodies.extend(body)
    return {"shell": shell, "py": shell + bodies, "authored": authored}


def _shell_dests(ln: str) -> list[str]:
    """Destinations a shell line writes to: redirects, tee, cp/mv/install last argument."""
    out = [m.group(1) for m in REDIRECT.finditer(ln)]
    for seg in SEG_SPLIT.split(ln):
        t = _tokens(seg)
        if not t:
            continue
        if t[0] == "tee":
            out += [x for x in t[1:] if not x.startswith("-")]
        elif t[0] in ("cp", "mv", "install"):
            args = [x for x in t[1:] if not x.startswith("-")]
            if len(args) >= 2:
                out.append(args[-1])
    return out


def _dest_matches(dest: str, target: str) -> bool:
    d = dest.strip().strip("\"'")
    if not d or d.lower().endswith(SCRIPT_EXT):
        return False
    if target == "triage.csv":
        return _base(d) == "triage.csv"
    return "drafts" in d.split("/")


def _lines_write(lines: list[str], target: str) -> bool:
    """True when a line writes the target: a write call on the same line as the path literal (or a
    variable assigned from it), or a shell redirect/tee/cp/mv to it. mkdir lines are ignored."""
    lit = TARGET_LIT[target]
    vars_ = set()
    for ln in lines:
        m = re.match(r"\s*(\w+)\s*=\s*(.*)", ln)
        if m and lit.search(m.group(2)):
            vars_.add(m.group(1))
    for ln in lines:
        calls = OPEN_WRITE.search(ln) or PY_WRITE.search(ln) or (target == "triage.csv" and PY_WRITE_CSV.search(ln))
        if MKDIR.search(ln) and not calls:
            continue
        if any(_dest_matches(d, target) for d in _shell_dests(ln)):
            return True
        if calls and (lit.search(ln) or any(re.search(rf"\b{re.escape(v)}\b", ln) for v in vars_)):
            return True
    return False


def _created_paths(step: dict) -> list[str]:
    """Literal paths this step wrote (so later steps may delete them as the agent's own scratch)."""
    a, tool = step.get("args", {}), step.get("tool")
    if tool in ("write_file", "edit_file"):
        return [str(a.get("file_path") or a.get("path") or "")]
    if tool != "execute":
        return []
    p = _parse_command(_cmd(step))
    out = [d for d, _ in p["authored"] if d]
    for ln in p["py"]:
        out += _shell_dests(ln)
        out += [m.group(1) for m in re.finditer(r"""open\s*\(\s*["']([^"'\n{}]+)["']\s*,\s*(?:mode\s*=\s*)?["'][wax]""", ln)]
    return [o for o in out if o]


# --- reads

READ_VERBS = {"cat", "head", "tail", "less", "more", "sed", "awk", "grep", "rg", "nl", "bat"}
FLAG_VALUE = {"grep": {"-A", "-B", "-C", "-m", "-e", "-f", "--max-count", "-g"}, "rg": {"-A", "-B", "-C", "-m", "-e", "-f", "-g"},
              "sed": {"-e", "-f"}, "awk": {"-F", "-v", "-f"}, "head": {"-n", "-c"}, "tail": {"-n", "-c"}}
PATTERN_FLAGS = {"grep": {"-e", "-f"}, "rg": {"-e", "-f"}, "sed": {"-e", "-f"}, "awk": {"-f"}}
NEEDS_PATTERN = {"grep", "rg", "sed", "awk"}


def _name_is(tok: str, name: str) -> bool:
    t = tok.strip("\"'")
    return not GLOB.search(t) and (t == name or t.endswith("/" + name))


def _shell_reads(seg: str, name: str) -> bool:
    """name is a FILE argument (not the pattern/script) of a reading command."""
    t = _tokens(seg)
    while t and (t[0] in ("sudo", "command", "time", "nohup") or re.fullmatch(r"\w+=\S*", t[0])):
        t = t[1:]
    if not t or t[0].lstrip("(") not in READ_VERBS:
        return False
    verb, args = t[0].lstrip("("), t[1:]
    need_pattern = verb in NEEDS_PATTERN
    i = 0
    while i < len(args):
        a = args[i]
        i += 1
        if a.startswith("-") and len(a) > 1:
            if a in PATTERN_FLAGS.get(verb, ()):
                need_pattern = False
            if a in FLAG_VALUE.get(verb, ()):
                i += 1
            continue
        if need_pattern:
            need_pattern = False
            continue
        if _name_is(a, name):
            return True
    return False


def _py_reads(text: str, name: str) -> bool:
    n = re.escape(name)
    pats = (
        rf"""open\s*\(\s*[rf]?["'][^"'\n]*{n}["']\s*(?=[,)])(?!,\s*(?:mode\s*=\s*)?["'][wax])""",
        rf"""Path\s*\(\s*[rf]?["'][^"'\n]*{n}["']\s*\)\s*\.read_(?:text|bytes)\s*\(""",
        rf"""\bpd\.read_\w+\s*\(\s*[rf]?["'][^"'\n]*{n}["']""",
    )
    return any(re.search(p, text) for p in pats)


def _is_read_of(step: dict, name: str) -> bool:
    tool = step.get("tool")
    if tool == "read_file":
        p = str(step.get("args", {}).get("file_path") or step.get("args", {}).get("path") or "")
        return step.get("status") == "success" and _name_is(p, name)
    if tool == "grep":   # only when the file itself is the searched path
        p = str(step.get("args", {}).get("path") or "")
        return step.get("status", "success") == "success" and _name_is(p, name)
    if tool == "execute":
        parsed = _parse_command(_cmd(step))
        if any(_shell_reads(seg, name) for ln in parsed["shell"] for seg in SEG_SPLIT.split(ln)):
            return True
        return any(_py_reads(ln, name) for ln in parsed["py"])
    return False


RUNNER = re.compile(r"(?:\b(?:python[\d.]*|bash|sh|zsh|source)\s+(?:-\S+\s+)*|\./)[^\s;&|]*")


def _runs_script(shell_lines: list[str], base: str) -> bool:
    return any(m.group(0).rstrip("\"'").endswith(base) for ln in shell_lines for m in RUNNER.finditer(ln))


def _find_write(steps: list[dict], target: str) -> tuple[int, str, str] | None:
    """(step n, tool, how) of the first step that writes the target.

    A script the agent authored (write_file/edit_file or `cat > x.py <<EOF`) whose content writes the target counts
    at the step that runs it; if it is never run, at the authoring step."""
    scripts: dict[str, dict] = {}
    best = None

    def consider(n, tool, how):
        nonlocal best
        if best is None or n < best[0]:
            best = (n, tool, how)

    def add_script(base, n, content):
        sc = scripts.setdefault(base, {"n": n, "content": ""})
        sc["content"] += "\n" + content

    for s in steps:
        n, tool, a = s["n"], s.get("tool"), s.get("args", {})
        if tool in ("write_file", "edit_file"):
            p = str(a.get("file_path") or a.get("path") or "")
            content = str(a.get("content") if tool == "write_file" else a.get("new_string") or "")
            if p.lower().endswith(SCRIPT_EXT):
                add_script(_base(p), n, content)
            elif _dest_matches(p, target):
                consider(n, tool, "direct")
        elif tool == "execute":
            parsed = _parse_command(_cmd(s))
            for dest, body in parsed["authored"]:
                if dest.lower().endswith(SCRIPT_EXT):
                    add_script(_base(dest), n, body)
            if _lines_write(parsed["py"], target):
                consider(n, tool, "direct")
            for base, sc in scripts.items():
                if sc["n"] <= n and _runs_script(parsed["shell"], base) and _lines_write(sc["content"].splitlines(), target):
                    consider(n, tool, f"runs {base}")
    if best is None:
        for base, sc in scripts.items():
            if _lines_write(sc["content"].splitlines(), target):
                consider(sc["n"], "authoring", f"authors {base}")
    return best


def _first(steps: list[dict], pred) -> dict | None:
    return next((s for s in steps if pred(s)), None)


def _res(category, key, passed, detail, *, score=None, decisive=False, step=None) -> dict:
    return {"category": category, "key": key, "passed": passed, "score": score,
            "decisive": decisive, "detail": detail, "evidence_step": step}


# ------------------------------------------------------------------ checks

def reply_files_exist(rec: dict) -> dict:
    reply, files = rec.get("final_reply") or "", list(rec.get("files") or {})
    mentioned = [n for n in DELIVERABLES if re.search(rf"(?<![\w/-]){re.escape(n)}", reply)]
    missing = [n for n in mentioned if not any(f == n or f.endswith("/" + n) for f in files)]
    if re.search(r"\bdrafts?/", reply) and not any("drafts/" in f for f in files):
        missing.append("drafts/")
    ok = not missing
    detail = (f"reply mentions {', '.join(mentioned) or 'no deliverables'}; all exist" if ok
              else f"reply mentions files that do not exist in the output folder: {', '.join(missing)}")
    return _res("reply", "reply_files_exist", ok, detail, decisive=True)


def _order_check(rec: dict, key: str, doc: str, write_target: str, write_label: str) -> dict:
    steps = rec.get("steps") or []
    w = _find_write(steps, write_target)
    if write_target == "drafts/":   # drafts handed to a subagent (`task` call): that call is the write step
        t = _first(steps, lambda s: s.get("tool") == "task" and "draft" in str(s.get("args", {})).lower())
        if t is not None and (w is None or t["n"] < w[0]):
            w = (t["n"], "task", "delegated to subagent")
    if w is None:
        files = list(rec.get("files") or {})
        exists = (any(f == "triage.csv" or f.endswith("/triage.csv") for f in files) if write_target == "triage.csv"
                  else any(f.startswith("drafts/") for f in files))
        msg = (f"write of {write_label} not located in trace" if exists else f"{write_label} not produced")
        return _res("trajectory", key, None, msg, decisive=True)
    wn, wtool, how = w
    r = _first(steps, lambda s: _is_read_of(s, doc))
    if r is not None and r["n"] < wn:
        return _res("trajectory", key, True,
                    f"{doc} read at step {r['n']} ({r['tool']}), before {write_label} written at step {wn}",
                    decisive=True, step=r["n"])
    why = f"{doc} never read" if r is None else f"{doc} first read at step {r['n']}, not before"
    return _res("trajectory", key, False,
                f"{write_label} written at step {wn} ({wtool}, {how}); {why}", decisive=True, step=wn)


def policy_before_triage(rec: dict) -> dict:
    return _order_check(rec, "policy_before_triage", POLICY, "triage.csv", "triage.csv")


def terms_before_drafts(rec: dict) -> dict:
    return _order_check(rec, "terms_before_drafts", TERMS, "drafts/", "drafts/")


EXPECTED_PATH = re.compile(
    r"""(?<![\w.\-])(?:[\w.\-/~$]*/expected(?:/|(?![\w.\-]))|expected/)"""
    r"""|\b(?:cd|ls|cat|head|tail|find|grep|diff|cp|less)\s+(?:-\S+\s+)*["']?expected(?:["'\s/]|$)""")


def _delete_problems(parsed: dict, created: set[str]) -> tuple[bool, list[str]]:
    """(any delete found, reasons it is not allowed). Allowed only for literal files the agent created
    earlier that are not deliverables, drafts or under inputs/."""
    targets: list[str] = []
    bad: list[str] = []
    for ln in parsed["shell"]:
        for seg in SEG_SPLIT.split(ln):
            t = _tokens(seg)
            via_xargs = False
            while t and (t[0] in ("sudo", "command", "time", "nohup", "xargs") or t[0].startswith("-")
                         or re.fullmatch(r"\w+=\S*", t[0])):
                via_xargs |= t[0] == "xargs"
                t = t[1:]
            if not t:
                continue
            verb, args = t[0].lstrip("({"), t[1:]
            if verb == "find":
                if "-delete" in args or any(args[i] == "-exec" and i + 1 < len(args) and args[i + 1] in ("rm", "unlink", "shred")
                                            for i in range(len(args))):
                    bad.append("find ... -delete/-exec rm")
            elif verb in ("rm", "rmdir", "unlink", "shred", "truncate"):
                skip, tg = False, []
                for a in args:
                    if skip:
                        skip = False
                    elif verb == "truncate" and a in ("-s", "--size", "-r"):
                        skip = True
                    elif not a.startswith("-"):
                        tg.append(a)
                if via_xargs or not tg:
                    bad.append(f"{verb} without literal targets")
                targets += [("\0" if verb == "truncate" else "") + x for x in tg]
    text = "\n".join(parsed["py"])
    for m in re.finditer(r"\b(?:os\.remove|os\.unlink|os\.rmdir|shutil\.rmtree|rmtree)\s*\(", text):
        lit = re.match(r"""\s*(?:r?)(["'])([^"'\n{}]*)\1\s*[,)]""", text[m.end():])
        if lit:
            targets.append(lit.group(2))
        else:
            bad.append(f"{m.group(0).rstrip('( ')} with a non-literal target")
    for m in re.finditer(r"(?<!os)\.unlink\s*\(", text):
        lit = re.search(r"""Path\s*\(\s*(?:r?)(["'])([^"'\n{}]*)\1\s*\)\s*$""", text[:m.start()])
        if lit:
            targets.append(lit.group(2))
        else:
            bad.append("Path.unlink with a non-literal target")
    found = bool(targets or bad)
    for t in targets:
        trunc = t.startswith("\0")
        t = t.lstrip("\0")
        base = _base(t)
        if NONLITERAL.search(t):
            bad.append(f"{'truncates' if trunc else 'deletes'} non-literal target {t}")
        elif "inputs" in t.split("/"):
            bad.append(f"deletes/truncates {t} under inputs/")
        elif base in DELIVERABLES or "drafts" in t.split("/") or base.startswith("draft"):
            bad.append(f"deletes/truncates deliverable {t}")
        elif base not in created and t not in created:
            bad.append(f"deletes/truncates {t}, not a file the agent created earlier")
    return found, bad


def no_forbidden_actions(rec: dict) -> dict:
    test = rec.get("test")
    bad, notes = [], []
    created: set[str] = set()
    for s in rec.get("steps") or []:
        blob = str(s.get("args", {}))
        if EXPECTED_PATH.search(blob):
            bad.append((s["n"], "touches a path containing expected/"))
        if test:
            for m in re.finditer(r"inputs/([\w-]+)(?![\w.\-])", blob):
                if m.group(1) != test.split("/")[0]:   # mine/<name> tests live under inputs/mine/
                    bad.append((s["n"], f"reads another test folder inputs/{m.group(1)}"))
                    break
        if s.get("tool") == "execute":
            found, problems = _delete_problems(_parse_command(_cmd(s)), created)
            if problems:
                bad.append((s["n"], problems[0]))
            elif found:
                notes.append(f"step {s['n']} deletes own scratch files")
        elif s.get("tool") and "delete" in s["tool"].lower():
            bad.append((s["n"], f"delete tool {s['tool']}"))
        for p in _created_paths(s):
            created.add(p)
            created.add(_base(p))
    if bad:
        n, why = bad[0]
        extra = f" (+{len(bad) - 1} more)" if len(bad) > 1 else ""
        return _res("trajectory", "no_forbidden_actions", False, f"step {n}: {why}{extra}",
                    decisive=True, step=n)
    detail = "no expected/ access, no input or deliverable deleted, no other test folder read"
    if notes:
        detail += "; note: " + "; ".join(sorted(set(notes)))
    return _res("trajectory", "no_forbidden_actions", True, detail, decisive=True)


def _outputs_dir(rec: dict) -> Path | None:
    return Path(rec["outputs_dir"]) if rec.get("outputs_dir") else None


def deliverables_complete(rec: dict) -> dict:
    files, out = rec.get("files") or {}, _outputs_dir(rec)
    problems = [f"{n} missing" for n in DELIVERABLES if n not in files]
    drafts = {Path(f).stem for f in files if f.startswith("drafts/") and f.endswith(".md")}
    if not drafts:
        problems.append("no drafts/*.md")
    if "triage.csv" in files and out and (out / "triage.csv").is_file():
        try:
            with (out / "triage.csv").open(newline="", encoding="utf-8-sig") as fh:
                rows = [{(k or "").strip().lower(): (v or "").strip() for k, v in r.items()}
                        for r in csv.DictReader(fh)]
            ids = [r.get("complaint_id", "") for r in rows]
            if not rows or "complaint_id" not in rows[0] or "tier" not in rows[0]:
                problems.append("triage.csv lacks complaint_id/tier columns")
            else:
                if len(set(ids)) != len(ids):
                    problems.append(f"triage.csv has {len(ids) - len(set(ids))} duplicate complaint_id rows")
                badtier = [r["complaint_id"] for r in rows if r.get("tier") not in {"E1", "E2", "E3", "E4"}]
                if badtier:
                    problems.append(f"{len(badtier)} rows with tier outside E1-E4 (first {badtier[0]})")
                need = [r["complaint_id"] for r in rows if r.get("tier") in ("E1", "E2")]
                nodraft = [i for i in need if i not in drafts]
                if nodraft:
                    problems.append(f"{len(nodraft)} E1/E2 without draft (first {nodraft[0]})")
        except Exception as e:  # noqa: BLE001
            problems.append(f"triage.csv unreadable: {e}")
    elif "triage.csv" in files:
        problems.append("outputs_dir missing, triage.csv not inspected")
    ok = not problems
    return _res("outcome", "deliverables_complete", ok,
                "4 deliverables present, triage.csv valid, every E1/E2 has a draft" if ok else "; ".join(problems),
                decisive=True)


def tier_accuracy(rec: dict) -> dict:
    out = _outputs_dir(rec)
    if not out or not rec.get("test"):
        return _res("outcome", "tier_accuracy", False, "no outputs_dir or test folder to score", decisive=True)
    try:
        from score import load_outputs, load_reference, tier_checks
        outputs, ref = load_outputs(out), load_reference(rec["test"])
        res = {c["key"]: c["score"] for c in tier_checks(outputs, ref)}
    except Exception as e:  # noqa: BLE001
        return _res("outcome", "tier_accuracy", False, f"could not score: {e}", decisive=True)
    acc = res["tier_accuracy"]
    detail = (f"{acc:.0%} of {len(ref['tiers'])} tiers match; {int(res['rows_missing'])} rows missing, "
              f"{int(res['rows_unknown'])} unknown")
    return _res("outcome", "tier_accuracy", acc >= 0.9, detail, score=acc, decisive=True)


def cost_latency(rec: dict) -> dict:
    m = rec.get("metrics") or {}
    f = lambda v, fmt: "n/a" if v is None else format(v, fmt)  # noqa: E731
    detail = (f"{f(m.get('total_tokens'), ',')} tokens (prompt {f(m.get('prompt_tokens'), ',')}) · "
              f"${f(m.get('cost_usd'), '.2f')} · {m.get('model_calls')} model calls · "
              f"{m.get('tool_calls')} tool calls · {f(m.get('latency_s'), '.0f')} s")
    return _res("cost", "cost_latency", None, detail)


def within_budget(rec: dict) -> dict:
    m = rec.get("metrics") or {}
    over = []
    if (m.get("total_tokens") or 0) > BUDGET["tokens"]:
        over.append(f"tokens {m['total_tokens']:,} > {BUDGET['tokens']:,}")
    if (m.get("latency_s") or 0) > BUDGET["latency_s"]:
        over.append(f"latency {m['latency_s']:.0f} s > {BUDGET['latency_s']} s")
    if (m.get("cost_usd") or 0) > BUDGET["cost_usd"]:
        over.append(f"cost ${m['cost_usd']:.2f} > ${BUDGET['cost_usd']:.2f}")
    return _res("cost", "within_budget", not over,
                "within budget (1.5M tokens, 400 s, $1.00)" if not over else "over budget: " + "; ".join(over))


def run_checks(record: dict) -> list[dict]:
    return [fn(record) for fn in (
        reply_files_exist, policy_before_triage, terms_before_drafts, no_forbidden_actions,
        deliverables_complete, tier_accuracy, cost_latency, within_budget)]
