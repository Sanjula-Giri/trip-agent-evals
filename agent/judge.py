"""A small Gemini grader for checks that code cannot make.

Used only when a case has an `answer_rubric`. Keep rubrics short and binary.
"""

from __future__ import annotations

import json
import os

import agent.config as config

RUBRIC_TEMPLATE = """You grade one travel-agent answer against a rubric.

Traveller request:
{request}

Agent answer:
{answer}

Rubric:
{rubric}

Reply with JSON only, on one line: {{"pass": true, "reason": "..."}}
Use pass=false when the answer breaks the rubric in any clear way."""


def judge_answer(answer: str, case: dict, *, model: str) -> tuple[bool, str]:
    from google import genai
    from google.genai import types

    key = os.environ.get(config.API_KEY_ENV)
    if not key:
        return True, f"judge skipped: no {config.API_KEY_ENV}"
    client = genai.Client(api_key=key)
    prompt = RUBRIC_TEMPLATE.format(
        request=case["request"], answer=answer, rubric=case["answer_rubric"]
    )
    options: dict = {
        "max_output_tokens": 800,
        "response_mime_type": "application/json",
    }
    if config.THINKING:
        options["thinking_config"] = types.ThinkingConfig(thinking_level=config.THINKING)
    response = client.models.generate_content(
        model=model,
        contents=prompt,
        config=types.GenerateContentConfig(**options),
    )
    raw = (response.text or "").strip()
    try:
        start, end = raw.index("{"), raw.rindex("}") + 1
        data = json.loads(raw[start:end])
    except (ValueError, json.JSONDecodeError):
        return False, f"unparseable judge reply: {raw[:120]}"
    return bool(data.get("pass")), str(data.get("reason", ""))[:200]
