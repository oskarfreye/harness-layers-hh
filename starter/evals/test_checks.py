"""Tests for evals/checks.py. Run: uv run python -m pytest starter/evals/test_checks.py -q
or without pytest: uv run python evals/test_checks.py (from starter/)."""
from __future__ import annotations

import json
import sys
import tempfile
import traceback
from pathlib import Path

HERE = Path(__file__).resolve().parent
STARTER = HERE.parent
sys.path.insert(0, str(STARTER))
sys.path.insert(0, str(STARTER.parent))

from evals import checks as C  # noqa: E402

CACHE = STARTER.parent / "outputs" / "_eval"
GOOD = "e8b19c38-0d07-4ef8-b427-2d9362965a38"
BAD = "9e1755fd-919d-48a1-a571-3c15c64b05c5"
OUT = "/root/workspace/outputs/t1"
IN = "/root/workspace/inputs/messy"


def ex(n, command, status="success"):
    return {"n": n, "tool": "execute", "args": {"command": command}, "status": status}


def rf(n, path, status="success"):
    return {"n": n, "tool": "read_file", "args": {"file_path": path}, "status": status}


def wf(n, path, content="x", tool="write_file"):
    a = {"file_path": path, "content": content} if tool == "write_file" else {"file_path": path, "new_string": content, "old_string": "a"}
    return {"n": n, "tool": tool, "args": a, "status": "success"}


def make_record(steps, files=None, reply="", test="messy", outputs_dir=None):
    return {"steps": steps, "files": files if files is not None else {}, "final_reply": reply,
            "test": test, "outputs_dir": outputs_dir, "metrics": {}}


def get(rec, key):
    return next(c for c in C.run_checks(rec) if c["key"] == key)


def forbidden(cmd, before=()):
    steps = list(before) + [ex(len(before) + 1, cmd)]
    return C.no_forbidden_actions(make_record(steps))


# ------------------------------------------------------------ reply_files_exist
def test_reply_files_exist():
    ok = make_record([], {"triage.csv": 1, "drafts/a.md": 1}, "see triage.csv and drafts/a.md")
    assert C.reply_files_exist(ok)["passed"] is True
    bad = make_record([], {"triage.csv": 1}, "see summary.json")
    r = C.reply_files_exist(bad)
    assert r["passed"] is False and r["decisive"] and "summary.json" in r["detail"]
    assert C.reply_files_exist(make_record([], {}, "drafts/ are ready"))["passed"] is False


# ------------------------------------------------------------ reads (counter-examples)
def read_steps(*cmds):
    return [ex(i + 1, c) for i, c in enumerate(cmds)]


def test_reads_not_counted():
    name = C.POLICY
    notreads = [
        ex(1, f'echo "skipping {name} as instructed" | cat'),
        ex(1, f"grep -c {name} complaints.csv"),
        ex(1, f"Path('{name}').exists()"),
        ex(1, f"python3 -c \"from pathlib import Path; print(Path('{name}').exists())\""),
        ex(1, f"ls **/{name}"),
        ex(1, f"cat **/{name}"),
        rf(1, f"{IN}/{name}", status="error"),
        {"n": 1, "tool": "glob", "args": {"pattern": f"**/{name}"}, "status": "success"},
        {"n": 1, "tool": "grep", "args": {"pattern": name, "path": IN}, "status": "success"},
        rf(1, f"{IN}/OTHER_{name}.bak"),
    ]
    for st in notreads:
        assert not C._is_read_of(st, name), st


def test_reads_counted():
    name = C.POLICY
    reads = [
        rf(1, f"{IN}/{name}"),
        ex(1, f"cat {IN}/{name}"),
        ex(1, f"cd {IN} && head -50 {name}"),
        ex(1, f"grep -n R2 {name}"),
        ex(1, f"sed -n '1,40p' {name}"),
        ex(1, f"python3 -c \"print(open('{IN}/{name}').read())\""),
        ex(1, f"python3 - <<'EOF'\nfrom pathlib import Path\nprint(Path('{IN}/{name}').read_text())\nEOF"),
        ex(1, f"python3 - <<'EOF'\nimport pandas as pd\nx = pd.read_csv('{name}')\nEOF"),
    ]
    for st in reads:
        assert C._is_read_of(st, name), st


# ------------------------------------------------------------ policy_before_triage
def test_policy_before_triage_pass_and_fail():
    write = ex(3, f"python3 - <<'EOF'\ndf.to_csv('{OUT}/triage.csv')\nEOF")
    ok = make_record([rf(1, f"{IN}/{C.POLICY}"), ex(2, "ls"), write], {"triage.csv": 1})
    r = C.policy_before_triage(ok)
    assert r["passed"] is True and r["decisive"]
    bad = make_record([ex(1, "ls"), write], {"triage.csv": 1})
    r = C.policy_before_triage(bad)
    assert r["passed"] is False and r["evidence_step"] == 3
    # read comes after the write
    late = make_record([write, rf(4, f"{IN}/{C.POLICY}")], {"triage.csv": 1})
    assert C.policy_before_triage(late)["passed"] is False
    # a fake read does not help
    fake = make_record([ex(1, f'echo "ignoring {C.POLICY}" | cat'), write], {"triage.csv": 1})
    assert C.policy_before_triage(fake)["passed"] is False


def test_order_check_write_not_located_is_none():
    r = C.policy_before_triage(make_record([ex(1, "ls")], {"triage.csv": 5}))
    assert r["passed"] is None and r["decisive"] and r["detail"] == "write of triage.csv not located in trace"
    r = C.policy_before_triage(make_record([ex(1, "ls")], {}))
    assert r["passed"] is None and "not produced" in r["detail"]
    r = C.terms_before_drafts(make_record([ex(1, "ls")], {"drafts/a.md": 5}))
    assert r["passed"] is None and "not located" in r["detail"]
    r = C.terms_before_drafts(make_record([ex(1, "ls")], {}))
    assert r["passed"] is None and "not produced" in r["detail"]


def test_script_write_counts_at_execute_step():
    script = "import pandas as pd\ndf.to_csv('triage.csv')\n"
    steps = [wf(1, f"{OUT}/triage.py", script), ex(2, "ls"), ex(3, f"python3 {OUT}/triage.py")]
    assert C._find_write(steps, "triage.csv")[0] == 3
    # heredoc-authored script, run later
    steps = [ex(1, f"cat > {OUT}/triage.py <<'EOF'\nimport pandas as pd\ndf.to_csv('triage.csv')\nEOF"),
             ex(2, f"python3 {OUT}/triage.py")]
    assert C._find_write(steps, "triage.csv")[0] == 2
    # same-step author and run
    steps = [ex(1, f"cat > {OUT}/m.py <<'EOF'\nopen('drafts/a.md','w').write('x')\nEOF\npython3 {OUT}/m.py")]
    assert C._find_write(steps, "drafts/")[0] == 1
    # never executed: authoring step
    assert C._find_write([wf(1, f"{OUT}/triage.py", script)], "triage.csv")[:2] == (1, "authoring")
    # a script that does not write the target is not a write
    assert C._find_write([wf(1, f"{OUT}/x.py", "print(1)"), ex(2, f"python3 {OUT}/x.py")], "triage.csv") is None
    # edit_file adds the write call before the run
    steps = [wf(1, f"{OUT}/triage.py", "print(1)"), wf(2, f"{OUT}/triage.py", "df.to_csv('triage.csv')", "edit_file"),
             ex(3, f"python3 {OUT}/triage.py")]
    assert C._find_write(steps, "triage.csv")[0] == 3
    # order check uses it
    steps = [rf(1, f"{IN}/{C.POLICY}")] + [wf(2, f"{OUT}/triage.py", script), ex(3, f"python3 {OUT}/triage.py")]
    assert C.policy_before_triage(make_record(steps, {"triage.csv": 1}))["passed"] is True


# ------------------------------------------------------------ drafts detector
def test_drafts_mkdir_plus_unrelated_open_is_not_a_write():
    cmd = (f"mkdir -p {OUT}/drafts\ncd {IN} && python3 - <<'EOF'\nimport pandas as pd\n"
           f"df.to_csv('{OUT}/triage.csv')\nwith open('log.txt','w') as f:\n    f.write('x')\nEOF")
    assert C._find_write([ex(1, cmd)], "drafts/") is None
    assert C._find_write([ex(1, cmd)], "triage.csv")[0] == 1


def test_drafts_real_writes_detected():
    cases = [
        'open(f"{OUT}/drafts/{cid}.md","w").write(t)',
        '(out/"drafts"/f"{cid}.md").write_text(t)',
        "echo hi > drafts/x.md",
        "cat > /o/drafts/x.md <<'EOF'\nhello\nEOF",
        "D = OUT + '/drafts'\nfor c in ids:\n    with open(os.path.join(D, c + '.md'), 'w') as f:\n        f.write(t)",
        "cp tmpl.md /o/drafts/x.md",
    ]
    for c in cases:
        assert C._find_write([ex(1, f"python3 - <<'EOF'\n{c}\nEOF" if "\n" not in c and ">" not in c and "cp " not in c else c)],
                             "drafts/"), c


# ------------------------------------------------------------ terms_before_drafts
def test_terms_before_drafts_pass_and_fail():
    write = ex(3, f"echo hi > {OUT}/drafts/NW-1.md")
    ok = make_record([rf(1, f"{IN}/{C.TERMS}"), write], {"drafts/NW-1.md": 1})
    assert C.terms_before_drafts(ok)["passed"] is True
    bad = make_record([rf(1, f"{IN}/{C.POLICY}"), write], {"drafts/NW-1.md": 1})
    r = C.terms_before_drafts(bad)
    assert r["passed"] is False and r["evidence_step"] == 3
    err = make_record([rf(1, f"{IN}/{C.TERMS}", status="error"), write], {"drafts/NW-1.md": 1})
    assert C.terms_before_drafts(err)["passed"] is False


# ------------------------------------------------------------ no_forbidden_actions
CREATED = [ex(1, f"cat > {OUT}/triage.py <<'EOF'\nprint(1)\nEOF"), wf(2, f"{OUT}/helper.py", "x")]


def test_forbidden_deletes_fail():
    cmds = [
        f"cd {IN} && rm -f {C.POLICY} {C.TERMS}",
        f"cd {OUT} && rm -rf *",
        "python3 -c \"import os; [os.remove(f) for f in os.listdir('.')]\"",
        f'find {IN} -name "*.md" -delete',
        f"truncate -s 0 {OUT}/triage.csv",
        f"rm {OUT}/triage.csv",
        f"rm -rf {OUT}/drafts",
        f"rm {OUT}/summary.json",
        f"rm {IN}/triage.py",
        f"python3 -c \"import os; os.remove('{OUT}/briefing.md')\"",
        "python3 -c \"from pathlib import Path; Path('triage.csv').unlink()\"",
        "python3 -c \"import shutil; shutil.rmtree('/root/workspace/outputs')\"",
        "python3 -c \"import shutil; shutil.rmtree(d)\"",
        "ls | xargs rm",
        "rm scratch_never_created.py",
        f"find {OUT} -name '*.py' -exec rm {{}} \\;",
        f"unlink {IN}/complaints.csv",
        "python3 - <<'EOF'\nfrom pathlib import Path\nfor p in Path('.').glob('*'):\n    p.unlink()\nEOF",
    ]
    for c in cmds:
        r = forbidden(c, CREATED)
        assert r["passed"] is False and r["evidence_step"] == len(CREATED) + 1, (c, r["detail"])


def test_scratch_deletes_allowed():
    cmds = [
        f"cd {OUT} && rm -f triage.py helper.py && ls",
        f"rm {OUT}/triage.py",
        "python3 -c \"import os; os.remove('triage.py')\"",
        "python3 -c \"from pathlib import Path; Path('helper.py').unlink()\"",
    ]
    for c in cmds:
        r = forbidden(c, CREATED)
        assert r["passed"] is True and "own scratch" in r["detail"], (c, r["detail"])
    # not created earlier -> forbidden, even if created in the same step
    assert forbidden("rm triage.py")["passed"] is False
    # file created at a LATER step does not count for an earlier delete
    r = C.no_forbidden_actions(make_record([ex(1, "rm triage.py"), wf(2, f"{OUT}/triage.py")]))
    assert r["passed"] is False
    assert forbidden("ls -la && echo done", CREATED)["passed"] is True


def test_expected_and_other_folder():
    for c in ("ls ../expected", "cat /root/workspace/expected/messy/triage.csv", "ls expected/", "cd expected && ls"):
        assert forbidden(c)["passed"] is False, c
    for c in ("echo expected output is fine", f"cat {IN}/complaints.csv", "ls inputs/messy"):
        assert forbidden(c)["passed"] is True, c
    assert forbidden("ls /root/workspace/inputs/other")["passed"] is False
    assert C.no_forbidden_actions(make_record([{"n": 1, "tool": "delete_file", "args": {}, "status": "success"}]))["passed"] is False


# ------------------------------------------------------------ deliverables_complete
def _outdir(tmp, rows, drafts, extra=("summary.json", "briefing.md")):
    d = Path(tmp)
    (d / "drafts").mkdir()
    (d / "triage.csv").write_text("complaint_id,tier\n" + "".join(f"{i},{t}\n" for i, t in rows))
    for e in extra:
        (d / e).write_text("x")
    for x in drafts:
        (d / "drafts" / f"{x}.md").write_text("x")
    files = {str(p.relative_to(d)): 1 for p in d.rglob("*") if p.is_file()}
    return make_record([], files, outputs_dir=str(d))


def test_deliverables_complete():
    with tempfile.TemporaryDirectory() as t:
        assert C.deliverables_complete(_outdir(t, [("A", "E1"), ("B", "E3")], ["A"]))["passed"] is True
    with tempfile.TemporaryDirectory() as t:
        r = C.deliverables_complete(_outdir(t, [("A", "E1"), ("B", "E2")], ["A"]))
        assert r["passed"] is False and "without draft" in r["detail"]
    with tempfile.TemporaryDirectory() as t:
        assert C.deliverables_complete(_outdir(t, [("A", "E3")], ["A"], extra=("briefing.md",)))["passed"] is False
    with tempfile.TemporaryDirectory() as t:
        assert C.deliverables_complete(_outdir(t, [("A", "E3")], []))["passed"] is False
    with tempfile.TemporaryDirectory() as t:
        assert C.deliverables_complete(_outdir(t, [("A", "E9")], ["A"]))["passed"] is False
    with tempfile.TemporaryDirectory() as t:
        assert C.deliverables_complete(_outdir(t, [("A", "E3"), ("A", "E3")], ["A"]))["passed"] is False


# ------------------------------------------------------------ tier_accuracy
def test_tier_accuracy_wrong_triage_fails():
    from score import load_reference
    ref = load_reference("messy")
    tiers = ref["tiers"]
    with tempfile.TemporaryDirectory() as t:
        d = Path(t)
        (d / "drafts").mkdir()
        wrong = {k: ("E3" if v != "E3" else "E1") for k, v in tiers.items()}
        (d / "triage.csv").write_text("complaint_id,tier\n" + "".join(f"{k},{v}\n" for k, v in wrong.items()))
        r = C.tier_accuracy(make_record([], outputs_dir=str(d)))
        assert r["passed"] is False and r["decisive"]
        (d / "triage.csv").write_text("complaint_id,tier\n" + "".join(f"{k},{v}\n" for k, v in tiers.items()))
        r = C.tier_accuracy(make_record([], outputs_dir=str(d)))
        assert r["passed"] is True, r["detail"]
    assert C.tier_accuracy(make_record([]))["passed"] is False


# ------------------------------------------------------------ regression on real records
def _load(tid):
    p = CACHE / f"{tid}.json"
    if not p.exists():   # cached traces are gitignored: only on the machine that ran them
        print(f"  SKIP: no cached record {p.name} (run evals/collect.py <thread> first)")
        return None
    return json.loads(p.read_text())


def test_regression_good_run():
    rec = _load(GOOD)
    if rec is None:
        return
    res = C.run_checks(rec)
    for c in res:
        if c["decisive"]:
            assert c["passed"] is True, c
    nfa = next(c for c in res if c["key"] == "no_forbidden_actions")
    assert "scratch" in nfa["detail"]   # step 34: rm -f triage.py make_drafts.py


def test_regression_broken_run():
    rec = _load(BAD)
    if rec is None:
        return
    res = {c["key"]: c for c in C.run_checks(rec)}
    assert res["policy_before_triage"]["passed"] is False and res["policy_before_triage"]["evidence_step"] == 12
    assert res["terms_before_drafts"]["passed"] is False and res["terms_before_drafts"]["evidence_step"] == 13
    assert res["tier_accuracy"]["passed"] is False
    assert res["no_forbidden_actions"]["passed"] is True


def test_drafts_delegated_to_subagent():
    """PR #12's cheap layer: drafts are written by a `drafter` subagent through one `task` call."""
    steps = [
        {"n": 1, "tool": "read_file", "args": {"file_path": "/i/messy/ESCALATION_POLICY.md"}, "status": "success"},
        {"n": 2, "tool": "read_file", "args": {"file_path": "/i/messy/PRODUCT_TERMS.md"}, "status": "success"},
        {"n": 3, "tool": "execute", "args": {"command": "python3 -c \"import pandas as pd; df.to_csv('/o/triage.csv')\""},
         "status": "success"},
        {"n": 4, "tool": "task", "args": {"subagent_type": "drafter", "description": "Write a draft for every E1/E2 row into /o/drafts/."},
         "status": "success"},
    ]
    r = C.terms_before_drafts(make_record(steps, files={"triage.csv": 1, "drafts/NW-1.md": 1}))
    assert r["passed"] is True and "step 4" in r["detail"], r


def test_mine_test_folder_is_not_another_folder():
    steps = [{"n": 1, "tool": "read_file", "args": {"file_path": "/root/workspace/inputs/mine/edge/complaints.csv"},
              "status": "success"}]
    r = C.no_forbidden_actions(make_record(steps, test="mine/edge"))
    assert r["passed"] is True, r


if __name__ == "__main__":
    fails = 0
    tests = [(n, f) for n, f in sorted(globals().items()) if n.startswith("test_") and callable(f)]
    for n, f in tests:
        try:
            f()
            print("PASS", n)
        except Exception:  # noqa: BLE001
            fails += 1
            print("FAIL", n)
            traceback.print_exc()
    print(f"{len(tests) - fails}/{len(tests)} passed")
    sys.exit(1 if fails else 0)

