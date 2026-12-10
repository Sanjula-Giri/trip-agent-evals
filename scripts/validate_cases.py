"""Check the case files without spending API tokens.

    python scripts/validate_cases.py

Fails when a case is malformed, when an id repeats, or when an expected tool
call has no fixture data (except in the empty_results group, where a gap is
the point).
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from agent.cases import count_groups, load_cases, validate_cases  # noqa: E402
from agent.tools import ToolError, dispatch  # noqa: E402

EXPECTED_TOTAL = 80
EXPECTED_GROUPS = 6


def main() -> int:
    cases = load_cases()
    problems = validate_cases(cases)
    groups = count_groups(cases)

    print(f"cases: {len(cases)}")
    for name, count in sorted(groups.items()):
        print(f"  {name:<16} {count:>3}")

    if len(cases) != EXPECTED_TOTAL:
        problems.append(f"expected {EXPECTED_TOTAL} cases, found {len(cases)}")
    if len(groups) < 5:
        problems.append(f"expected at least 5 groups, found {len(groups)}")

    fixtures_checked = 0
    missing = 0
    for case in cases:
        if case["group"] == "empty_results":
            continue
        for call in case.get("expect_tools") or []:
            try:
                result = dispatch(call["name"], call["args"])
            except ToolError as exc:
                problems.append(f"{case['id']}: bad args for {call['name']}: {exc}")
                continue
            fixtures_checked += 1
            if result.get("count", 0) == 0:
                missing += 1
                problems.append(
                    f"{case['id']}: {call['name']} expects data but fixtures return none"
                )

    print(f"fixture lookups checked: {fixtures_checked} (empty: {missing})")
    print(f"groups: {len(groups)}")

    if problems:
        print("\nPROBLEMS")
        for problem in problems:
            print(f"  - {problem}")
        return 1
    print("\nall cases valid")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
