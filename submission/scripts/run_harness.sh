#!/usr/bin/env bash
# Usage: scripts/run_harness.sh [candidate_NN] [copilot|ai_only] [script.json]
# Runs the starter-kit harness against this system (plain python).
set -e
HERE="$(cd "$(dirname "$0")/.." && pwd)"
KIT="${KIT:-$HERE/../AI-interviewer-starter-kit/starter-kit}"
CAND="${1:-candidate_01}"; MODE="${2:-copilot}"; SCRIPT="${3:-$KIT/examples/scripts/demo_script.json}"
OUT="${OUT:-$HERE/runs/$CAND-$MODE-$(date +%s)}"
cd "$KIT"
WIN="$(cd "$HERE" && (pwd -W 2>/dev/null || pwd))"  # native path (Git Bash on Windows) or plain path
PYTHONPATH="$WIN" python -m harness run --cmd "python \"$WIN/main.py\"" \
    --candidate "candidates/$CAND" --mode "$MODE" --script "$SCRIPT" --out "$OUT"