#!/usr/bin/env bash
# One entry point for the whole project.
#   ./run.sh setup | validate | pytest | suite | baseline | flakiness
#   ./run.sh compare <base-run> <new-run>
#   ./run.sh shorter-prompt | smaller-model | planted-bug
#   ./run.sh promptfoo | web
set -euo pipefail
cd "$(dirname "$0")"

if [ -d .venv ]; then
  if [ -f .venv/Scripts/activate ]; then
    # shellcheck disable=SC1091
    source .venv/Scripts/activate
  else
    # shellcheck disable=SC1091
    source .venv/bin/activate
  fi
fi

PY="${PYTHON:-python}"
cmd="${1:-help}"
shift || true

case "$cmd" in
  setup)
    "$PY" -m venv .venv
    if [ -f .venv/Scripts/python.exe ]; then VENV_PY=.venv/Scripts/python.exe; else VENV_PY=.venv/bin/python; fi
    "$VENV_PY" -m pip install --upgrade pip
    "$VENV_PY" -m pip install -r requirements.txt
    [ -f .env ] || cp .env.example .env
    echo "setup done. Add your GEMINI_API_KEY to .env"
    ;;
  validate)  "$PY" scripts/validate_cases.py "$@" ;;
  pytest)    "$PY" -m pytest "$@" ;;
  suite)     "$PY" scripts/run_suite.py "$@" ;;
  baseline)  "$PY" scripts/run_suite.py --baseline --label baseline "$@" ;;
  flakiness)
    "$PY" scripts/run_suite.py --attempts 5 --label flakiness "$@"
    "$PY" scripts/flakiness.py --run latest --write
    ;;
  compare)
    if [ $# -lt 2 ]; then
      echo "usage: ./run.sh compare <base-run-id|baseline> <new-run-id|latest>"
      exit 2
    fi
    "$PY" scripts/compare.py --base "$1" --new "$2"
    ;;
  shorter-prompt) TRIP_PROMPT=short "$PY" scripts/run_suite.py --label "shorter prompt" "$@" ;;
  smaller-model)  TRIP_MODEL="${TRIP_SMALL_MODEL:-gemini-3.5-flash-lite}" "$PY" scripts/run_suite.py --label "smaller model" "$@" ;;
  planted-bug)    TRIP_PROMPT=no_weather "$PY" scripts/run_suite.py --label "planted bug: no weather check" "$@" ;;
  promptfoo)
    "$PY" scripts/export_promptfoo.py
    npx promptfoo@latest eval -c promptfoo/promptfooconfig.yaml
    ;;
  web)       "$PY" web/server.py ;;
  *)
    sed -n '2,8p' run.sh
    ;;
esac
