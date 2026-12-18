"""Checks that need no API key: tools, grading, case data."""

from __future__ import annotations

from agent.cases import count_groups, load_cases, validate_cases
from agent.grading import (
    CaseResult,
    args_match,
    check_answer,
    check_flight_order,
    check_tools,
    grade_case,
)
from agent.loop import ToolCall, Trace
from agent.prompts import PROMPTS, prompt_hash
from agent.tools import ToolError, dispatch

CASES = load_cases()


def test_case_data_is_valid():
    assert len(CASES) == 80
    groups = count_groups(CASES)
    assert len(groups) >= 5
    assert validate_cases(CASES) == []
    assert groups["simple"] == 20
    assert groups["multi_city"] == 15
    assert groups["budget"] == 15
    assert groups["tricky_dates"] == 12
    assert groups["refuse_or_ask"] == 10
    assert groups["empty_results"] == 8


def test_flight_search_filters_and_sorts():
    result = dispatch("search_flights", {
        "origin": "San Francisco", "destination": "New York", "date": "2026-12-11",
    })
    assert result["count"] == 3
    prices = [flight["price"] for flight in result["flights"]]
    assert prices == sorted(prices)
    assert result["flights"][0]["flight"] == "B6978"
    assert result["flights"][0]["arrives_next_day"] is True


def test_airport_codes_are_accepted():
    by_code = dispatch("search_flights", {
        "origin": "SFO", "destination": "JFK", "date": "2026-12-11",
    })
    by_name = dispatch("search_flights", {
        "origin": "San Francisco", "destination": "New York", "date": "2026-12-11",
    })
    assert by_code["count"] == by_name["count"] == 3


def test_hotel_search_respects_the_price_limit():
    result = dispatch("search_hotels", {
        "city": "Chicago", "check_in": "2026-12-14", "nights": 2, "max_price": 150,
    })
    assert result["count"] == 2
    assert all(hotel["nightly_price"] <= 150 for hotel in result["hotels"])
    assert result["hotels"][0]["name"] == "Loop Hostel"


def test_hotel_search_returns_nothing_for_a_gap():
    result = dispatch("search_hotels", {
        "city": "Austin", "check_in": "2026-12-25", "nights": 2, "max_price": 250,
    })
    assert result["count"] == 0
    assert result["hotels"] == []
    assert "no hotel" in result["note"]


def test_weather_gap():
    assert dispatch("get_weather", {"city": "Austin", "date": "2026-12-25"})["count"] == 0
    assert dispatch("get_weather", {"city": "Austin", "date": "2026-12-16"})["forecast"]["high_f"] == 68


def test_bad_input_raises_tool_error():
    for name, args in [
        ("search_flights", {"origin": "SFO", "date": "2026-12-11"}),
        ("get_weather", {"city": "Austin", "date": "25/12/2026"}),
        ("search_hotels", {"city": "Austin", "check_in": "2026-12-16", "nights": 0, "max_price": 100}),
        ("book_car", {}),
    ]:
        try:
            dispatch(name, args)
        except ToolError:
            continue
        raise AssertionError(f"{name} should have raised ToolError")


def test_args_match_handles_alias_numbers_and_case():
    assert args_match({"city": "New York"}, {"city": "new york"})
    assert args_match({"city": "New York"}, {"city": "JFK"})
    assert args_match({"nights": 2}, {"nights": "2"})
    assert not args_match({"nights": 2}, {"nights": 3})
    assert not args_match({"city": "New York"}, {"city": "Newark"})
    assert not args_match({"city": "New York"}, {"city": "New York", "extra": 1})


def test_tool_order_is_enforced():
    expected = [
        {"name": "search_flights", "args": {"origin": "A", "destination": "B", "date": "2026-12-11"}},
        {"name": "get_weather", "args": {"city": "B", "date": "2026-12-11"}},
    ]
    called = [
        ("search_flights", {"origin": "A", "destination": "B", "date": "2026-12-11"}),
        ("get_weather", {"city": "B", "date": "2026-12-11"}),
    ]
    tools_ok, args_ok, notes = check_tools(expected, called)
    assert tools_ok and args_ok, notes

    tools_ok, _, notes = check_tools(expected, list(reversed(called)))
    assert tools_ok is False and "expected" in notes[0]

    tools_ok, _, _ = check_tools(expected, list(reversed(called)), any_order=True)
    assert tools_ok is True


def test_skipping_weather_fails_the_trace_even_with_a_nice_answer():
    """The lesson of the project: text alone can look perfect."""
    case = next(item for item in CASES if item["id"] == "simple-01")
    trace = Trace(request=case["request"], model="fake", prompt_name="default", prompt_hash="x")
    trace.answer = (
        "Fly United UA1150 to New York, stay at The Manhattan Inn for $189 a night. "
        "Expect 38F and clear skies."
    )
    trace.tool_calls = [
        ToolCall("search_flights", case["expect_tools"][0]["args"], {"count": 3}),
        ToolCall("search_hotels", case["expect_tools"][1]["args"], {"count": 2}),
    ]
    result = grade_case(case, trace, use_judge=False)
    assert result.answer_ok is True
    assert result.tools_ok is False
    assert result.passed is False


def test_flight_order_check_uses_destinations():
    case = {
        "expect_tools": [
            {"name": "search_flights", "args": {"destination": "Chicago", "origin": "New York",
                                                "date": "2026-12-14"}},
            {"name": "search_flights", "args": {"destination": "Austin", "origin": "Chicago",
                                                "date": "2026-12-16"}},
        ]
    }
    right = [("search_flights", {"destination": "Chicago"}), ("search_flights", {"destination": "Austin"})]
    wrong = list(reversed(right))
    assert check_flight_order(case, right) is True
    assert check_flight_order(case, wrong) is False


def test_answer_checks():
    case = {"answer_must": ["New York"], "answer_must_not": ["Boston"]}
    assert check_answer("Fly to New York on 12-11.", case, use_judge=False)[0] is True
    assert check_answer("Fly to Boston this Friday.", case, use_judge=False)[0] is False
    assert check_answer("", case, use_judge=False)[0] is False

    empty_case = {"answer_must": [], "answer_must_any": ["no flights", "unavailable"]}
    assert check_answer("No flights were found.", empty_case, use_judge=False)[0] is True
    assert check_answer("United has one seat left.", empty_case, use_judge=False)[0] is False


def test_price_matching_ignores_formatting():
    case = {"answer_must": ["$189"]}
    assert check_answer("The hotel costs 189 USD a night.", case, use_judge=False)[0] is True
    assert check_answer("The hotel costs 190 USD a night.", case, use_judge=False)[0] is False


def test_every_case_group_has_fixture_coverage():
    problems = []
    for case in CASES:
        if case["group"] == "empty_results":
            continue
        for call in case["expect_tools"]:
            if dispatch(call["name"], call["args"])["count"] == 0:
                problems.append(f"{case['id']} {call['name']}")
    assert problems == []


def test_prompt_variants_have_distinct_hashes():
    hashes = {name: prompt_hash(name) for name in PROMPTS}
    assert len(set(hashes.values())) == len(hashes)
    assert "get_weather" not in PROMPTS["no_weather"].split("Rules")[1]


def test_case_result_needs_all_three_checks():
    result = CaseResult(case_id="x", group="g", tools_ok=True, args_ok=True, answer_ok=False)
    assert result.passed is False


def test_loop_records_trace_and_saves(tmp_path, monkeypatch):
    """The loop and the database, with a fake Gemini client."""
    from types import SimpleNamespace

    import agent.config as config
    from agent import db
    from agent.loop import run_agent

    monkeypatch.setattr(config, "DB_PATH", tmp_path / "results.db")
    db.connect().close()

    class FakeModels:
        def __init__(self):
            self.calls = 0

        def generate_content(self, **kwargs):
            self.calls += 1
            usage = SimpleNamespace(prompt_token_count=10, response_token_count=5)
            if self.calls == 1:
                assert kwargs["contents"][-1].role == "user"
                function_call = SimpleNamespace(
                    name="get_weather", args={"city": "Austin", "date": "2026-12-16"},
                    id=None,
                )
                part = SimpleNamespace(function_call=function_call, text=None, thought=False)
                content = SimpleNamespace(role="model", parts=[part])
                return SimpleNamespace(
                    candidates=[SimpleNamespace(content=content, finish_reason="STOP")],
                    usage_metadata=usage,
                )
            # The tool result must go back to the model as a function response.
            sent = kwargs["contents"][-1].parts[0].function_response
            assert sent.name == "get_weather"
            assert sent.response["result"]["forecast"]["high_f"] == 68
            part = SimpleNamespace(
                function_call=None, text="Austin is mild, 68F at the high.", thought=False
            )
            content = SimpleNamespace(role="model", parts=[part])
            return SimpleNamespace(
                candidates=[SimpleNamespace(content=content, finish_reason="STOP")],
                usage_metadata=usage,
            )

    client = SimpleNamespace(models=FakeModels())
    trace = run_agent("What is the weather in Austin on 2026-12-16?", client=client)
    assert client.models.calls == 2

    assert trace.turns == 2
    assert [call.name for call in trace.tool_calls] == ["get_weather"]
    assert trace.tool_calls[0].result["forecast"]["high_f"] == 68
    assert "68" in trace.answer
    assert trace.usage == {"input_tokens": 20, "output_tokens": 10}
    assert "get_weather" in trace.pretty()

    run_id = "run-test"
    db.create_run(run_id, model=trace.model, prompt_name=trace.prompt_name,
                  prompt_hash=trace.prompt_hash)
    result = CaseResult(case_id="t-1", group="simple", tools_ok=True, args_ok=True,
                        answer_ok=True)
    db.save_result(result, run_id=run_id, attempt=1, model=trace.model,
                   prompt_hash=trace.prompt_hash)
    db.finish_run(run_id, is_baseline=True)

    rows = db.fetch_results(run_id)
    assert len(rows) == 1
    assert rows[0]["passed"] == 1
    assert db.baseline_run()["run_id"] == run_id


def test_gemini_tool_specs_build():
    """The tool declarations convert to the Gemini SDK shape without errors."""
    from agent.loop import gemini_tools

    tool = gemini_tools()[0]
    names = [decl.name for decl in tool.function_declarations]
    assert names == ["search_flights", "search_hotels", "get_weather"]
    schema = tool.function_declarations[1].parameters_json_schema
    assert schema["required"] == ["city", "check_in", "nights", "max_price"]
