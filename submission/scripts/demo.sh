#!/usr/bin/env bash
# Interactive demo: you play the interviewer (copilot) or the candidate (ai_only) in the terminal.
# Usage: scripts/demo.sh [candidate] [copilot|ai_only]    candidate: candidate_01..06, or an extra one like candidate_08
set -e
HERE="$(cd "$(dirname "$0")/.." && pwd)"
KIT="${KIT:-$HERE/../AI-interviewer-starter-kit/starter-kit}"
CAND="${1:-candidate_01}"; MODE="${2:-copilot}"
if [ -d "$KIT/candidates/$CAND" ]; then CPATH="candidates/$CAND"; else CPATH="$HERE/candidates_extra/$CAND"; fi
WIN="$(cd "$HERE" && (pwd -W 2>/dev/null || pwd))"
cd "$KIT"
PYTHONPATH="$WIN" python -m harness run --cmd "python \"$WIN/main.py\"" --candidate "$CPATH" --mode "$MODE" --out "$WIN/runs/demo-$CAND-$MODE-$(date +%s)"