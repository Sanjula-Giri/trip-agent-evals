"""Report the flaky cases in a run, apply the pass rule, write the report.

    python scripts/flakiness.py --run latest --write
"""

from __future__ import annotations

import argparse
import sys
from datetime import datetime, timezone
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from agent import db  # noqa: E402
from agent.config import PASS_RULE_DENOMINATOR, PASS_RULE_NUMERATOR, TODAY  # noqa: E402


def load_quarantine() -> list[dict]:
    path = ROOT / "cases" / "quarantine.yaml"
    if not path.exists():
        return []
    with path.open(encoding="utf-8") as handle:
        data = yaml.safe_load(handle) or {}
    return data.get("quarantined") or []


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", default="latest", help="run id, 'latest' or 'baseline'")
    parser.add_argument("--write", action="store_true", help="write docs/flakiness-report.md")
    args = parser.parse_args()

    if args.run == "baseline":
        row = db.baseline_run()
        if row is None:
            raise SystemExit("no baseline run")
        run_id = row["run_id"]
    elif args.run == "latest":
        rows = db.list_runs(limit=1)
        if not rows:
            raise SystemExit("no runs in the database; run `make suite` first")
        run_id = rows[0]["run_id"]
    else:
        run_id = args.run

    connection = db.connect()
    run = connection.execute("SELECT * FROM runs WHERE run_id=?", (run_id,)).fetchone()
    if run is None:
        raise SystemExit(f"run {run_id} not found")
    if run["attempts"] < 2:
        raise SystemExit(f"run {run_id} has {run['attempts']} attempt(s); use --attempts 5")

    table: dict[str, dict] = {}
    for result in db.fetch_results(run_id):
        entry = table.setdefault(
            result["case_id"], {"group": result["group_name"], "passed": 0, "total": 0}
        )
        entry["passed"] += int(result["passed"])
        entry["total"] += 1

    attempts = max(entry["total"] for entry in table.values())
    flaky = [
        (case, entry) for case, entry in sorted(table.items())
        if 0 < entry["passed"] < entry["total"]
    ]
    always_red = [case for case, entry in sorted(table.items()) if entry["passed"] == 0]
    always_green = [case for case, entry in sorted(table.items()) if entry["passed"] == entry["total"]]
    quarantined = load_quarantine()
    quarantined_ids = {item["case_id"] for item in quarantined}
    needs_quarantine = [
        case for case, entry in flaky
        if entry["passed"] / entry["total"] < PASS_RULE_NUMERATOR / PASS_RULE_DENOMINATOR
        and case not in quarantined_ids
    ]

    lines = [
        "# Flakiness report",
        "",
        f"- Run: `{run_id}`",
        f"- Model: `{run['model']}`, prompt `{run['prompt_name']}` (`{run['prompt_hash']}`)",
        f"- Attempts per case: {attempts}",
        f"- Generated: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}"
        f" (suite date {TODAY})",
        "",
        f"Pass rule: a case passes when at least "
        f"{PASS_RULE_NUMERATOR} of {PASS_RULE_DENOMINATOR} attempts pass.",
        "",
        f"## Totals",
        "",
        f"- Always green: {len(always_green)}",
        f"- Always red: {len(always_red)}",
        f"- Flaky (some passes, some failures): {len(flaky)}",
        "",
        "## Flaky cases",
        "",
    ]
    if flaky:
        lines += ["| case | group | passes | decision |", "| --- | --- | --- | --- |"]
        for case, entry in flaky:
            rate = entry["passed"] / entry["total"]
            decision = "pass rule" if rate >= PASS_RULE_NUMERATOR / PASS_RULE_DENOMINATOR else "quarantine"
            lines.append(
                f"| {case} | {entry['group']} | {entry['passed']}/{entry['total']} | {decision} |"
            )
    else:
        lines.append("No flaky cases in this run.")

    lines += ["", "## Always red", ""]
    lines += [f"- {case}" for case in always_red] or ["None."]

    lines += ["", "## Quarantine list", "", "From `cases/quarantine.yaml`.", ""]
    if quarantined:
        lines += ["| case | reason |", "| --- | --- |"]
        lines += [f"| {item['case_id']} | {item['reason']} |" for item in quarantined]
    else:
        lines.append("Empty.")
    if needs_quarantine:
        lines += ["", "Still to decide: " + ", ".join(f"`{case}`" for case in needs_quarantine)]

    report = "\n".join(lines) + "\n"
    print(report)
    if args.write:
        target = ROOT / "docs" / "flakiness-report.md"
        target.write_text(report, encoding="utf-8")
        print(f"wrote {target.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
