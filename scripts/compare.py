"""Compare two runs and name the cases that got better or worse.

    python scripts/compare.py --base run-20261210-101500 --new run-20261210-113000
    python scripts/compare.py --base baseline --new latest
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from agent import db  # noqa: E402
from agent.config import PASS_RULE_DENOMINATOR, PASS_RULE_NUMERATOR  # noqa: E402


def resolve(run_id: str) -> str:
    if run_id == "baseline":
        row = db.baseline_run()
        if row is None:
            raise SystemExit("no baseline run in the database; run `make baseline` first")
        return row["run_id"]
    if run_id == "latest":
        rows = db.list_runs(limit=1)
        if not rows:
            raise SystemExit("no runs in the database")
        return rows[0]["run_id"]
    return run_id


def rates(run_id: str) -> dict[str, tuple[int, int]]:
    rows = db.fetch_results(run_id)
    if not rows:
        raise SystemExit(f"run {run_id} has no results")
    table: dict[str, list[int]] = {}
    for row in rows:
        entry = table.setdefault(row["case_id"], [0, 0])
        entry[0] += int(row["passed"])
        entry[1] += 1
    return {case: (passed, total) for case, (passed, total) in table.items()}


def threshold(total: int) -> float:
    if total >= PASS_RULE_DENOMINATOR:
        return PASS_RULE_NUMERATOR / PASS_RULE_DENOMINATOR
    return 1.0


def group_of(run_id: str) -> dict[str, str]:
    return {row["case_id"]: row["group_name"] or "ungrouped" for row in db.fetch_results(run_id)}


def describe(run: dict) -> str:
    return (
        f"{run['run_id']}  model={run['model']}  prompt={run['prompt_name']}"
        f" ({run['prompt_hash']})  attempts={run['attempts']}"
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", required=True, help="baseline run id, or 'baseline'")
    parser.add_argument("--new", required=True, help="new run id, or 'latest'")
    args = parser.parse_args()

    base_id, new_id = resolve(args.base), resolve(args.new)
    connection = db.connect()
    base_run = connection.execute("SELECT * FROM runs WHERE run_id=?", (base_id,)).fetchone()
    new_run = connection.execute("SELECT * FROM runs WHERE run_id=?", (new_id,)).fetchone()
    if base_run is None or new_run is None:
        raise SystemExit("one of the run ids is not in the database")

    base, new = rates(base_id), rates(new_id)
    groups = group_of(new_id) | group_of(base_id)
    shared = sorted(set(base) & set(new))

    regressed, fixed, same = [], [], []
    for case in shared:
        base_passed = base[case][0] / base[case][1] >= threshold(base[case][1])
        new_passed = new[case][0] / new[case][1] >= threshold(new[case][1])
        if base_passed and not new_passed:
            regressed.append(case)
        elif new_passed and not base_passed:
            fixed.append(case)
        else:
            same.append(case)

    print("Run comparison")
    print(f"  base: {describe(base_run)}")
    print(f"  new : {describe(new_run)}")
    print(f"  rule: a case passes at {PASS_RULE_NUMERATOR}/{PASS_RULE_DENOMINATOR} when a run"
          f" has {PASS_RULE_DENOMINATOR}+ attempts, otherwise every attempt")
    print(f"  cases compared: {len(shared)}\n")

    print(f"Regressed ({len(regressed)}):")
    for case in regressed:
        print(f"  {case:<12} {groups.get(case, '?'):<14} "
              f"{base[case][0]}/{base[case][1]} -> {new[case][0]}/{new[case][1]}")
    print(f"\nFixed ({len(fixed)}):")
    for case in fixed:
        print(f"  {case:<12} {groups.get(case, '?'):<14} "
              f"{base[case][0]}/{base[case][1]} -> {new[case][0]}/{new[case][1]}")

    print("\nTotals by group:")
    group_names = sorted({groups.get(case, "ungrouped") for case in shared})
    print(f"  {'group':<16} {'base':>8} {'new':>8} {'delta':>7}")
    for name in group_names:
        cases_in_group = [case for case in shared if groups.get(case) == name]
        base_ok = sum(base[case][0] for case in cases_in_group)
        base_all = sum(base[case][1] for case in cases_in_group)
        new_ok = sum(new[case][0] for case in cases_in_group)
        new_all = sum(new[case][1] for case in cases_in_group)
        base_pct = 100 * base_ok / base_all if base_all else 0
        new_pct = 100 * new_ok / new_all if new_all else 0
        print(f"  {name:<16} {base_pct:>7.1f}% {new_pct:>7.1f}% {new_pct - base_pct:>+6.1f}")

    base_ok = sum(base[case][0] for case in shared)
    base_all = sum(base[case][1] for case in shared)
    new_ok = sum(new[case][0] for case in shared)
    new_all = sum(new[case][1] for case in shared)
    print(f"  {'ALL':<16} {100 * base_ok / base_all:>7.1f}% {100 * new_ok / new_all:>7.1f}%"
          f" {100 * new_ok / new_all - 100 * base_ok / base_all:>+6.1f}")
    print(f"\nverdict: {len(regressed)} regressed, {len(fixed)} fixed, {len(same)} unchanged")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
