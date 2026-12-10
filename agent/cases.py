"""Load and validate the YAML cases."""

from __future__ import annotations

from pathlib import Path

import yaml

import agent.config as config

REQUIRED_KEYS = ("id", "request", "expect_tools", "answer_must")
ALLOWED_TYPES = {"search_flights", "search_hotels", "get_weather"}


def load_cases(directory: Path | None = None) -> list[dict]:
    folder = Path(directory) if directory else config.CASES_DIR
    cases: list[dict] = []
    for path in sorted(folder.glob("*.yaml")):
        with path.open(encoding="utf-8") as handle:
            data = yaml.safe_load(handle) or {}
        group = data.get("group", path.stem.replace("_", " "))
        for case in data.get("cases", []):
            case.setdefault("group", group)
            case["_source"] = path.name
            cases.append(case)
    return cases


def validate_cases(cases: list[dict]) -> list[str]:
    problems: list[str] = []
    seen: set[str] = set()
    for case in cases:
        case_id = case.get("id", "<missing id>")
        for key in REQUIRED_KEYS:
            if key not in case:
                problems.append(f"{case_id}: missing {key!r}")
        if case.get("id") in seen:
            problems.append(f"{case_id}: duplicate id")
        seen.add(case.get("id"))
        for call in case.get("expect_tools") or []:
            if call.get("name") not in ALLOWED_TYPES:
                problems.append(f"{case_id}: unknown tool {call.get('name')!r}")
            if "args" not in call:
                problems.append(f"{case_id}: tool call without args")
        if not isinstance(case.get("answer_must"), list):
            problems.append(f"{case_id}: answer_must must be a list")
        if "answer_must_any" in case and not isinstance(case["answer_must_any"], list):
            problems.append(f"{case_id}: answer_must_any must be a list")
    return problems


def count_groups(cases: list[dict]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for case in cases:
        counts[case["group"]] = counts.get(case["group"], 0) + 1
    return counts
