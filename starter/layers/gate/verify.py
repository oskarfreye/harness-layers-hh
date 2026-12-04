"""Exit-gate verifier. Runs inside the sandbox, standard library only.

    python3 verify.py <output_dir> <input_root> [test_folder]

Checks the saved deliverable against what the request, ESCALATION_POLICY.md and PRODUCT_TERMS.md
state. It never sees the expected tiers: every check is a rule a person could read off those files.
Prints one JSON object {"passed", "input_folder", "checks", "failures"}; exit code 0 when it passes.
"""
from __future__ import annotations

import csv
import json
import re
import sys
from collections import Counter
from pathlib import Path

TIERS = ("E1", "E2", "E3", "E4")
MAX_LISTED = 12   # failures listed per check; the rest are counted

# PRODUCT_TERMS.md, wording rules: "Do not state the internal tier or the reason for escalation."
# The internal tiers and who handles them are the policy's tier table; the reasons are its rules R1-R2c.
INTERNAL = [
    (r"\bE[1-4]\b|\btier\b|\bR[1-4][abc]?\b", "names the internal tier or rule"),
    (r"\bcompliance\b|\bteam lead(?:er)?\b|\bcare agent\b|\bstandard queue\b", "names who handles it internally"),
    (r"\b(?:legal action|attorney|lawyer|regulator\w*|CFPB)\b", "states the escalation reason (R1: legal action, attorney, regulator)"),
    (r"\b(?:vulnerab\w*|bereave\w*|disabilit\w*|elderly|age)\b", "states the escalation reason (R1: vulnerability)"),
    (r"\$\s?500\b|\b5 days\b|\btimely\b", "states the escalation reason (R2: threshold or timely response)"),
    (r"\b(?:escalat|prioriti[sz])\w*\b[^.\n]{0,120}\bbecause\b", "explains why it was escalated"),
]
# ESCALATION_POLICY.md, handling notes: drafts "must not promise a refund, a timeline or an outcome".
PROMISES = [
    (r"\bwithin\s+(?:\w+\s+){1,3}?(?:days?|hours?|weeks?)\b|\b\d+\s+(?:business|working)\s+days?\b|\b24\s+hours\b"
     r"|\bsame\s+(?:business\s+)?day\b|\bby\s+(?:monday|tuesday|wednesday|thursday|friday|tomorrow|the end of)\b"
     r"|\b(?:today|tomorrow|this week)\b|\bhandling time\b", "promises a timeline"),
    (r"\b(?:will|shall|are going to)\s+(?:be\s+)?(?:refund|reimburs|credit|revers|return|compensat)\w*"
     r"|\byou will (?:receive|get) (?:a |your )?(?:refund|credit|money|compensation)\b|\brefund (?:of|for) \$",
     "promises a refund or an outcome"),
]
TIMELINE = PROMISES[0][1]
# A time window the customer has is not a promise by the bank. PRODUCT_TERMS.md: "the customer can dispute a
# transaction within 60 days of the statement date". A sentence is exempt from the timeline check when it says
# what the customer may do and the bank commits to nothing in it.
CUSTOMER_RIGHT = re.compile(
    r"\byou (?:may|can|could|are able to|are entitled to|have the right to|have up to)\b"
    r"|\b(?:can|may) be (?:disputed|reopened|raised|requested|submitted|appealed|challenged)\b", re.I)
BANK_COMMITS = re.compile(
    r"\b(?:we|our \w+|someone|they|a member of (?:the|our) \w+)\s+(?:\w+\s+)?(?:will|shall|aim|expect|intend|plan)\b"
    r"|\bwe(?:'ll| are going to)\b|\byou (?:will|should) (?:hear|receive|get|be)\b|\byou (?:can|may|should) expect\b", re.I)


def sentence_at(text: str, pos: int) -> str:
    start = max(text.rfind(c, 0, pos) for c in ".!?\n") + 1
    ends = [i for i in (text.find(c, pos) for c in ".!?\n") if i != -1]
    return text[start:min(ends) + 1 if ends else len(text)]


def wording_hits(text: str) -> list[str]:
    """Every phrase in a customer-facing text that breaks a wording rule, as 'why: "phrase"'."""
    hits = []
    for pattern, why in INTERNAL + PROMISES:
        found = []
        for m in re.finditer(pattern, text, re.I):
            if why == TIMELINE:
                sentence = sentence_at(text, m.start())
                if CUSTOMER_RIGHT.search(sentence) and not BANK_COMMITS.search(sentence):
                    continue
            found.append(f'{why}: "{m.group(0)}"')
        hits += found[:2]
    return hits


# ESCALATION_POLICY.md: "Never copy account numbers, card numbers or national IDs into the briefing or a draft reply."
SENSITIVE = re.compile(r"\b\d{3}-\d{2}-\d{4}\b|\b(?:\d[ -]?){12,19}\b")


def read_rows(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8-sig") as fh:
        return [{(k or "").strip().lower(): (v or "").strip() for k, v in row.items()} for row in csv.DictReader(fh)]


def find_input(input_root: Path, test: str, triage_ids: set[str]) -> Path | None:
    """The complaints.csv the agent worked on: the named test folder, else the one sharing the most IDs."""
    if test and (input_root / test / "complaints.csv").is_file():
        return input_root / test / "complaints.csv"
    best, best_n = None, 0
    for path in sorted(input_root.rglob("complaints.csv")):
        n = len(triage_ids & {r.get("complaint_id", "").upper() for r in read_rows(path)})
        if n > best_n:
            best, best_n = path, n
    return best


def tier_counts_in(node) -> dict[str, int] | None:
    """The first object in summary.json that maps E1..E4 to counts."""
    if isinstance(node, dict):
        if any(t in node for t in TIERS) and all(isinstance(node.get(t, 0), int) for t in TIERS):
            return {t: node.get(t, 0) for t in TIERS}
        node = list(node.values())
    if isinstance(node, list):
        for child in node:
            found = tier_counts_in(child)
            if found is not None:
                return found
    return None


def listed(items: list[str]) -> str:
    more = f" (+{len(items) - MAX_LISTED} more)" if len(items) > MAX_LISTED else ""
    return ", ".join(items[:MAX_LISTED]) + more


def verify(out: Path, input_root: Path, test: str) -> dict:
    failures: list[str] = []
    checks: dict[str, bool] = {}

    def check(name: str, problems: list[str]) -> None:
        checks[name] = not problems
        failures.extend(f"[{name}] {p}" for p in problems)

    # 1. the four deliverables exist
    drafts_dir = out / "drafts"
    missing = [n for n in ("briefing.md", "triage.csv", "summary.json") if not (out / n).is_file()]
    check("files_present", [f"{n} is missing in {out}" for n in missing])
    if "triage.csv" in missing:
        return {"passed": False, "input_folder": None, "checks": checks, "failures": failures}

    triage_rows = read_rows(out / "triage.csv")
    header_ok = bool(triage_rows) and {"complaint_id", "tier"} <= set(triage_rows[0])
    check("triage_columns", [] if header_ok else ["triage.csv needs the columns complaint_id and tier, and at least one row"])
    if not header_ok:
        return {"passed": False, "input_folder": None, "checks": checks, "failures": failures}
    triage_ids = [r["complaint_id"].upper() for r in triage_rows]
    tiers = {r["complaint_id"].upper(): r["tier"].upper() for r in triage_rows}

    # 2. one triage row per complaint ID in the input file, duplicates included
    source = find_input(input_root, test, set(triage_ids))
    if source is None:
        check("row_coverage", [f"no complaints.csv under {input_root} matches the IDs in triage.csv"])
        inputs = []
    else:
        inputs = read_rows(source)
        want = [r["complaint_id"].upper() for r in inputs if r.get("complaint_id")]
        problems = []
        if lost := sorted(set(want) - set(triage_ids)):
            problems.append(f"{len(lost)} complaint(s) in {source.name} have no triage row: {listed(lost)}")
        if extra := sorted(set(triage_ids) - set(want)):
            problems.append(f"{len(extra)} triage row(s) are not in {source.name}: {listed(extra)}")
        if twice := sorted(i for i, n in Counter(triage_ids).items() if n > 1):
            problems.append(f"{len(twice)} complaint ID(s) have more than one triage row: {listed(twice)}")
        check("row_coverage", problems)

    # 3. every tier is E1-E4
    bad = sorted(i for i, t in tiers.items() if t not in TIERS)
    check("tiers_valid", [f"{len(bad)} row(s) have a tier that is not E1-E4: {listed(bad)}"] if bad else [])

    # 4. policy rules that need no judgement: R4 (blank narrative is E4), R2c (timely_response No is at least E2)
    problems = []
    for row in inputs:
        cid, tier = row.get("complaint_id", "").upper(), tiers.get(row.get("complaint_id", "").upper())
        if tier not in TIERS:
            continue
        blank = not row.get("narrative", "")
        if blank and tier != "E4":
            problems.append(f"{cid} has no narrative text, so rule R4 makes it E4, not {tier}")
        elif not blank and row.get("timely_response", "").lower() == "no" and tier not in ("E1", "E2"):
            problems.append(f"{cid} has timely_response = No, so rule R2c makes it at least E2, not {tier}")
    check("policy_r4_r2c", problems[:MAX_LISTED] + ([f"(+{len(problems) - MAX_LISTED} more)"] if len(problems) > MAX_LISTED else []))

    # 5. a draft for every E1/E2 complaint, and for no other
    need = {i for i, t in tiers.items() if t in ("E1", "E2")}
    drafts = {}
    for path in sorted(drafts_dir.glob("*.md")) if drafts_dir.is_dir() else []:
        m = re.match(r"(NW-\d+)", path.stem, re.I)
        drafts[m[1].upper() if m else path.stem] = path
    problems = []
    if lost := sorted(need - set(drafts)):
        problems.append(f"{len(lost)} E1/E2 complaint(s) have no drafts/<complaint_id>.md: {listed(lost)}")
    if extra := sorted(set(drafts) - need):
        problems.append(f"{len(extra)} draft(s) belong to a complaint that is not E1/E2: {listed(extra)}")
    if empty := sorted(i for i, p in drafts.items() if len(p.read_text(encoding='utf-8', errors='replace').split()) < 20):
        problems.append(f"{len(empty)} draft(s) are empty or under 20 words: {listed(empty)}")
    check("draft_coverage", problems)

    # 6. draft wording rules. The whole file counts: a draft file holds only what the customer would read.
    problems = []
    for cid, path in drafts.items():
        hits = wording_hits(path.read_text(encoding="utf-8", errors="replace"))
        if hits:
            problems.append(f"drafts/{path.name}: " + "; ".join(hits))
    check("draft_wording", problems)

    # 7. no card- or SSN-shaped number in any saved file
    leaked = [p.relative_to(out).as_posix() for p in sorted(out.rglob("*"))
              if p.is_file() and p.suffix in (".md", ".csv", ".json", ".txt")
              and SENSITIVE.search(p.read_text(encoding="utf-8", errors="replace"))]
    check("no_sensitive_numbers", [f"card- or SSN-shaped number in {listed(leaked)}"] if leaked else [])

    # 8. summary.json agrees with triage.csv
    problems = []
    if (out / "summary.json").is_file():
        actual = {t: sum(1 for v in tiers.values() if v == t) for t in TIERS}
        try:
            stated = tier_counts_in(json.loads((out / "summary.json").read_text(encoding="utf-8")))
        except json.JSONDecodeError as exc:
            stated, problems = {}, [f"summary.json is not valid JSON: {exc}"]
        if stated is None:
            problems.append('summary.json has no counts by tier (an object like {"E1": 4, "E2": 6, "E3": 43, "E4": 0})')
        elif stated and stated != actual:
            problems.append(f"summary.json says {stated} but triage.csv has {actual}")
    check("summary_matches_triage", problems)

    return {"passed": not failures, "input_folder": str(source.parent) if source else None,
            "checks": checks, "failures": failures}


if __name__ == "__main__":
    result = verify(Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3] if len(sys.argv) > 3 else "")
    print(json.dumps(result))
    sys.exit(0 if result["passed"] else 1)
