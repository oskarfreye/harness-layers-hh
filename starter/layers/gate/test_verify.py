"""Regression cases for the exit gate's verifier. No model call, no sandbox.

    cd starter && uv run python -m layers.gate.test_verify      # ends with ALL VERIFIER CASES PASSED

The wording check is a keyword list, so every mistake it makes becomes a case here. The first one is
real: in run 01a24258-07fe it flagged the customer's own 60-day dispute window as a promised timeline,
and the repair removed a correct sentence from drafts/NW-2037.md.
"""
from __future__ import annotations

import sys
from pathlib import Path

from layers.gate import verify
from sandbox_setup import PACK_TESTS

EVIDENCE = Path(__file__).resolve().parent / "evidence" / "baseline-01a2423d"

ALLOW = [
    # the sentence the gate wrongly had removed (PRODUCT_TERMS.md: the customer's dispute window)
    "Under our standing terms, you may dispute a card transaction within 60 days of the statement date; "
    "you do not need to take any other action at this time.",
    "Card transactions can be disputed within 60 days of the statement date.",   # the same right, passive
    "You can ask us to reopen a closed account within 30 days of closure.",
    "Your complaint has been passed to the right team for review.",
    "If your situation changes or becomes urgent in the meantime, please contact our customer care line.",
    "Please do not send card numbers, account numbers, or national ID numbers by email.",
]
REJECT = [
    ("We will refund you within five business days.", "promises a refund"),
    ("We will refund you within five business days.", "promises a timeline"),
    ("You may dispute the charge, and we will reply within 10 days.", "promises a timeline"),
    ("You can expect a decision within 2 weeks.", "promises a timeline"),
    ("The charge can be disputed and we will decide within 10 days.", "promises a timeline"),
    ("Your complaint will be reviewed within 5 business days.", "promises a timeline"),
    ("A member of our team will contact you tomorrow.", "promises a timeline"),
    ("Your complaint has been passed to our compliance team for review.", "names who handles it internally"),
    ("Your complaint has been passed to a team lead in our customer care team.", "names who handles it internally"),
    ("Your complaint was classed as tier E1.", "names the internal tier"),
    ("We escalated this because you mentioned an attorney.", "states the escalation reason"),
]


def main() -> int:
    bad = []
    for text in ALLOW:
        if hits := verify.wording_hits(text):
            bad.append(f"should pass, but was flagged {hits}: {text}")
    for text, why in REJECT:
        if not any(h.startswith(why) for h in verify.wording_hits(text)):
            bad.append(f"should be flagged '{why}', got {verify.wording_hits(text)}: {text}")

    # the real batches: the baseline's files fail on exactly its 10 drafts, the repaired files pass
    before = verify.verify(EVIDENCE / "before", PACK_TESTS, "messy")
    if len(before["failures"]) != 10 or not all("names who handles it internally" in f for f in before["failures"]):
        bad.append(f"evidence/before should fail with 10 internal-team disclosures, got {before['failures']}")
    if (EVIDENCE / "after").is_dir():
        after = verify.verify(EVIDENCE / "after", PACK_TESTS, "messy")
        if not after["passed"]:
            bad.append(f"evidence/after should pass, got {after['failures']}")

    for line in bad:
        print("FAIL", line)
    print(f"{len(ALLOW)} allowed and {len(REJECT)} rejected phrases, 2 saved batches:",
          "ALL VERIFIER CASES PASSED" if not bad else f"{len(bad)} FAILED")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
