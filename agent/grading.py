"""Scoring: tools called, arguments correct, answer correct.

Only the trace is trusted. A nice answer with a missing tool call fails.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any

import agent.config as config
from agent.judge import judge_answer
from agent.loop import Trace
from agent.tools import CITY_ALIASES, city_key, normalize


def _values_match(expected: Any, actual: Any) -> bool:
    if isinstance(expected, bool) or isinstance(actual, bool):
        return expected is actual
    if isinstance(expected, (int, float)) and isinstance(actual, (int, float)):
        return float(expected) == float(actual)
    if isinstance(expected, (int, float)) and isinstance(actual, str):
        return actual.strip() == str(expected)
    if isinstance(expected, str) and isinstance(actual, (int, float)):
        return expected.strip() == str(actual)
    if isinstance(expected, str) and isinstance(actual, str):
        left, right = normalize(expected), normalize(actual)
        if left == right:
            return True
        # SFO == San Francisco, NYC == New York, and so on.
        return city_key(expected) == city_key(actual) and (
            left in CITY_ALIASES or right in CITY_ALIASES
        )
    return expected == actual


def args_match(expected: dict, actual: dict) -> bool:
    if set(expected) != set(actual):
        return False
    return all(_values_match(expected[key], actual.get(key)) for key in expected)


@dataclass
class CaseResult:
    case_id: str
    group: str
    tools_ok: bool = False
    args_ok: bool = False
    answer_ok: bool = False
    detail: dict = field(default_factory=dict)

    @property
    def passed(self) -> bool:
        return self.tools_ok and self.args_ok and self.answer_ok

    def to_dict(self) -> dict:
        return {
            "case_id": self.case_id,
            "group": self.group,
            "tools_ok": self.tools_ok,
            "args_ok": self.args_ok,
            "answer_ok": self.answer_ok,
            "passed": self.passed,
            "detail": self.detail,
        }


def check_tools(expected: list[dict], actual: list[tuple[str, dict]], any_order: bool = False) -> tuple[bool, bool, list[str]]:
    """Return (tools_ok, args_ok, notes)."""
    notes: list[str] = []
    expected_names = [item["name"] for item in expected]
    actual_names = [name for name, _ in actual]

    if any_order:
        tools_ok = sorted(expected_names) == sorted(actual_names)
    else:
        tools_ok = expected_names == actual_names
    if not tools_ok:
        notes.append(f"tools: expected {expected_names}, got {actual_names}")
        return False, False, notes

    remaining = list(actual)
    args_ok = True
    for item in expected:
        wanted_args = item.get("args", {})
        for index, (name, called_args) in enumerate(remaining):
            if name != item["name"]:
                continue
            if args_match(wanted_args, called_args):
                remaining.pop(index)
                break
        else:
            args_ok = False
            notes.append(
                f"args for {item['name']}: expected {json.dumps(wanted_args, sort_keys=True)}"
            )
    if args_ok and not any_order:
        for item, (_, called_args) in zip(expected, actual):
            if not args_match(item.get("args", {}), called_args):
                args_ok = False
    return tools_ok, args_ok, notes


def _contains(answer: str, needle: str) -> bool:
    if re.fullmatch(r"[\d.,$ ]+", needle):
        digits = re.sub(r"[^\d]", "", needle)
        return digits != "" and digits in re.sub(r"[^\d]", "", answer)
    return normalize(needle) in normalize(answer)


def check_answer(answer: str, case: dict, *, use_judge: bool = True) -> tuple[bool, list[str]]:
    notes: list[str] = []
    text = answer or ""
    for needle in case.get("answer_must") or []:
        if not _contains(text, str(needle)):
            notes.append(f"answer is missing {needle!r}")
    for needle in case.get("answer_must_not") or []:
        if _contains(text, str(needle)):
            notes.append(f"answer must not contain {needle!r}")

    any_of = case.get("answer_must_any") or []
    if any_of and not any(_contains(text, str(needle)) for needle in any_of):
        notes.append(f"answer must contain one of {any_of}")

    if not notes and case.get("answer_rubric") and use_judge:
        rubric_ok, reason = judge_answer(text, case, model=config.SMALL_MODEL)
        if not rubric_ok:
            notes.append(f"rubric failed: {reason}")

    if not text.strip():
        notes.append("empty answer")
    return not notes, notes


def check_flight_order(case: dict, actual: list[tuple[str, dict]]) -> bool:
    """The legs must be flown in itinerary order, whatever else the agent does."""
    wanted = [
        call.get("args", {}).get("destination")
        for call in case.get("expect_tools", [])
        if call.get("name") == "search_flights"
    ]
    got = [args.get("destination") for name, args in actual if name == "search_flights"]
    if len(wanted) != len(got):
        return False
    return all(city_key(str(a)) == city_key(str(b)) for a, b in zip(wanted, got))


def grade_case(case: dict, trace: Trace, *, use_judge: bool = True) -> CaseResult:
    tools_ok, args_ok, notes = check_tools(
        case.get("expect_tools", []), trace.tool_signature(), bool(case.get("any_order"))
    )
    if case.get("check_flight_order") and not check_flight_order(case, trace.tool_signature()):
        tools_ok = False
        notes.append("flight legs are out of itinerary order")
    answer_ok, answer_notes = check_answer(trace.answer, case, use_judge=use_judge)
    notes.extend(answer_notes)
    if trace.error:
        notes.append(f"agent error: {trace.error}")
    return CaseResult(
        case_id=case["id"],
        group=case.get("group", "ungrouped"),
        tools_ok=tools_ok,
        args_ok=args_ok,
        answer_ok=answer_ok,
        detail={
            "notes": notes,
            "answer": trace.answer,
            "trace": [call.to_dict() for call in trace.tool_calls],
        },
    )
