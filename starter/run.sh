#!/usr/bin/env bash
# One measured run: the baseline request on one test, with the given layers, then its score.
#
#   ./run.sh baseline messy       the unchanged starter
#   ./run.sh gate messy           HARNESS=gate
#   ./run.sh redact,gate messy    several layers
#
# LABEL=<name> overrides the run's label (the trace is named <team>:<label>:turn1).
# Prints the thread ID, the files, and score.py's numbers (tiers, drafts, time, tokens, steps).
# Costs about 1 M tokens and 4-6 minutes per run.
set -euo pipefail
cd "$(dirname "$0")"

layers="${1:?usage: ./run.sh <layers|baseline> [test]}"
test="${2:-messy}"
if [ "$layers" = baseline ]; then export HARNESS=""; else export HARNESS="$layers"; fi

log="$(mktemp)"
uv run python agent.py --inputs-test "$test" --label "${LABEL:-${layers//,/+}-$test}" --task-file BASELINE_TASK.md </dev/null | tee "$log"
thread="$(grep -Eo 'thread [0-9a-f-]{36}' "$log" | head -1 | cut -d' ' -f2)"
[ -n "$thread" ] || { echo "run.sh: no thread ID in the output" >&2; exit 1; }

sleep 8 # let the trace reach LangSmith
echo
echo "=== score: layers=$layers test=$test thread=$thread ==="
uv run python score.py "$thread" "$test" --trace --show
