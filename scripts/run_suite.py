"""Run the suite and store one run in SQLite.

    python scripts/run_suite.py                    # one attempt
    python scripts/run_suite.py --attempts 5       # flakiness run
    python scripts/run_suite.py --baseline         # mark as the baseline
    TRIP_MODEL=gemini-3.5-flash-lite python scripts/run_suite.py --label smaller-model
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from agent import db  # noqa: E402
from agent.config import API_KEY_ENV, MODEL, PROMPT_NAME, TODAY  # noqa: E402
from agent.prompts import prompt_hash  # noqa: E402


def group_summary(run_id: str) -> None:
    rows = db.fetch_results(run_id)
    totals: dict[str, list[int]] = {}
    for row in rows:
        entry = totals.setdefault(row["group_name"] or "ungrouped", [0, 0])
        entry[0] += int(row["passed"])
        entry[1] += 1
    width = max((len(name) for name in totals), default=10)
    print(f"\n{'group':<{width}}  passed / attempts")
    for name, (passed, total) in sorted(totals.items()):
        print(f"{name:<{width}}  {passed:>3} / {total}")
    passed = sum(int(row['passed']) for row in rows)
    print(f"\ntotal: {passed} / {len(rows)} checks passed")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--attempts", type=int, default=1,
                        help="how many times to run each case (default 1)")
    parser.add_argument("--baseline", action="store_true",
                        help="mark this run as the baseline in the results DB")
    parser.add_argument("--label", default="", help="short note stored with the run")
    parser.add_argument("--model", default=MODEL)
    parser.add_argument("--prompt", default=PROMPT_NAME)
    args = parser.parse_args()

    if not os.environ.get(API_KEY_ENV):
        print(f"{API_KEY_ENV} is not set. Copy .env.example to .env and add your key.")
        return 2

    run_id = db.new_run_id()
    db.create_run(
        run_id,
        model=args.model,
        prompt_name=args.prompt,
        prompt_hash=prompt_hash(args.prompt),
        label=args.label,
        attempts=args.attempts,
    )
    print(f"run {run_id}  model={args.model}  prompt={args.prompt}  today={TODAY}")

    env = dict(os.environ)
    env.update({
        "TRIP_RUN_ID": run_id,
        "TRIP_MODEL": args.model,
        "TRIP_PROMPT": args.prompt,
    })

    exit_code = 1
    for attempt in range(1, args.attempts + 1):
        print(f"\n--- attempt {attempt} of {args.attempts} ---")
        env["TRIP_ATTEMPT"] = str(attempt)
        completed = subprocess.run(
            [sys.executable, "-m", "pytest", "tests/test_cases.py", "-q"],
            cwd=ROOT, env=env, check=False,
        )
        exit_code = completed.returncode
        if exit_code == 5:
            print("no API-backed tests ran")
            break

    db.finish_run(run_id, is_baseline=args.baseline)
    group_summary(run_id)
    print(f"\nrun id: {run_id}")
    if args.baseline:
        print("marked as the baseline")
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
