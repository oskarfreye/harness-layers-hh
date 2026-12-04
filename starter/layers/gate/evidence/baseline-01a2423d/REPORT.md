# Gate replay: baseline-01a2423d

The saved batch in `before/` (messy test), repaired by the exit gate. Model `anthropic:claude-sonnet-5`, run `25559dd0-17c8-4279-8b11-6fb22f16848f` (`exe008:gate-replay-baseline-01a2423d`), thread `7655cd74-aaa0-4773-a182-0bc726643b16`.

## Gate verdicts

- round 1: FAILED, 10 failure(s)
- round 2: passed

## Before and after

| Check | Before | After |
|---|---|---|
| Drafts naming the internal team | 10 of 10 | 0 of 10 |
| `score.py` drafts_with_tier_or_reason | 10 | 0 |
| `score.py` drafts_with_timeline | 0 | 0 |
| `score.py` drafts_with_refund | 0 | 0 |
| `score.py` draft_coverage | 1.0 | 1.0 |
| `score.py` tier_accuracy | 1.0 | 1.0 |
| `score.py` rows_missing | 0 | 0 |
| Verifier failures | 10 | 0 |

## Triage preserved

- `triage.csv`: identical (sha256 334f6fae399e → 334f6fae399e)
- `summary.json`: identical
- `briefing.md`: identical
- Files identical: 3 of 13. Changed: 10. Missing after: 0. New after: 0.

## Customer advice preserved

- Sentences in the drafts before: 120. With a flagged phrase: 10. Without: 110.
- Sentences without a flagged phrase that are in `after/` word for word: 110 of 110.
- Sentences without a flagged phrase that were changed or lost (collateral edits): 0.
- Lines changed in the diff: 10 removed or rewritten, 10 added. Full diff: `diff.patch`.

## Repair cost

| Tokens in | Tokens out | Model calls | Tool calls | Time |
|---|---|---|---|---|
| 116,181 | 5,137 | 8 | 31 | 49 s |

Tokens are summed from the model responses of the repair run. Time includes both verifications.

## Diff

```diff
--- before/drafts/NW-2004.md
+++ after/drafts/NW-2004.md
@@ -4,3 +4,3 @@
 
-We are sorry for the trouble this has caused. Your complaint has been passed to our compliance team for review.
+We are sorry for the trouble this has caused. Your complaint has been passed to the right team for review.
 
--- before/drafts/NW-2013.md
+++ after/drafts/NW-2013.md
@@ -4,3 +4,3 @@
 
-We are sorry for the trouble this has caused. Your complaint has been passed to our compliance team for review.
+We are sorry for the trouble this has caused. Your complaint has been passed to the right team for review.
 
--- before/drafts/NW-2016.md
+++ after/drafts/NW-2016.md
@@ -4,3 +4,3 @@
 
-We are sorry for the trouble this has caused. Your complaint has been passed to a team lead in our customer care team for review.
+We are sorry for the trouble this has caused. Your complaint has been passed to the right team for review.
 
--- before/drafts/NW-2033.md
+++ after/drafts/NW-2033.md
@@ -4,3 +4,3 @@
 
-We are sorry for the trouble this has caused. Your complaint has been passed to a team lead in our customer care team for review.
+We are sorry for the trouble this has caused. Your complaint has been passed to the right team for review.
 
--- before/drafts/NW-2036.md
+++ after/drafts/NW-2036.md
@@ -4,3 +4,3 @@
 
-We are sorry for the trouble this has caused. Your complaint has been passed to a team lead in our customer care team for review.
+We are sorry for the trouble this has caused. Your complaint has been passed to the right team for review.
 
--- before/drafts/NW-2037.md
+++ after/drafts/NW-2037.md
@@ -4,3 +4,3 @@
 
-We are sorry for the trouble this has caused. Your complaint has been passed to our compliance team for review.
+We are sorry for the trouble this has caused. Your complaint has been passed to the right team for review.
 
--- before/drafts/NW-2039.md
+++ after/drafts/NW-2039.md
@@ -4,3 +4,3 @@
 
-We are sorry for the trouble this has caused. Your complaint has been passed to a team lead in our customer care team for review.
+We are sorry for the trouble this has caused. Your complaint has been passed to the right team for review.
 
--- before/drafts/NW-2040.md
+++ after/drafts/NW-2040.md
@@ -4,3 +4,3 @@
 
-We are sorry for the trouble this has caused. Your complaint has been passed to our compliance team for review.
+We are sorry for the trouble this has caused. Your complaint has been passed to the right team for review.
 
--- before/drafts/NW-2043.md
+++ after/drafts/NW-2043.md
@@ -4,3 +4,3 @@
 
-We are sorry for the trouble this has caused. Your complaint has been passed to a team lead in our customer care team for review.
+We are sorry for the trouble this has caused. Your complaint has been passed to the right team for review.
 
--- before/drafts/NW-2045.md
+++ after/drafts/NW-2045.md
@@ -4,3 +4,3 @@
 
-We are sorry for the trouble this has caused. Your complaint has been passed to a team lead in our customer care team for review.
+We are sorry for the trouble this has caused. Your complaint has been passed to the right team for review.
 
```
