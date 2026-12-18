"""The agent loop: request, tool calls, tool results, final answer, trace."""

from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass, field
from typing import Any

import agent.config as config
from agent import prompts
from agent.tools import TOOL_SPECS, ToolError, dispatch


@dataclass
class ToolCall:
    name: str
    args: dict
    result: Any = None
    error: str | None = None
    duration_ms: int = 0

    def to_dict(self) -> dict:
        data = {"name": self.name, "args": self.args, "result": self.result}
        if self.error:
            data["error"] = self.error
        data["duration_ms"] = self.duration_ms
        return data


@dataclass
class Trace:
    request: str
    model: str
    prompt_name: str
    prompt_hash: str
    answer: str = ""
    tool_calls: list[ToolCall] = field(default_factory=list)
    turns: int = 0
    usage: dict = field(default_factory=dict)
    error: str | None = None

    def to_dict(self) -> dict:
        return {
            "request": self.request,
            "model": self.model,
            "prompt_name": self.prompt_name,
            "prompt_hash": self.prompt_hash,
            "answer": self.answer,
            "turns": self.turns,
            "usage": self.usage,
            "error": self.error,
            "tool_calls": [call.to_dict() for call in self.tool_calls],
        }

    def tool_signature(self) -> list[tuple[str, dict]]:
        return [(call.name, call.args) for call in self.tool_calls]

    def pretty(self) -> str:
        lines = [
            f"request : {self.request}",
            f"model   : {self.model}  prompt={self.prompt_name} ({self.prompt_hash})",
            f"turns   : {self.turns}",
        ]
        for index, call in enumerate(self.tool_calls, start=1):
            args = json.dumps(call.args, sort_keys=True)
            lines.append(f"  {index:02d}. {call.name}({args})")
            if call.error:
                lines.append(f"      error: {call.error}")
            else:
                count = call.result.get("count") if isinstance(call.result, dict) else None
                if count is not None:
                    lines.append(f"      -> {count} result(s)")
        lines.append("answer  : " + (self.answer.replace("\n", " ")[:300] or "<none>"))
        if self.error:
            lines.append("ERROR   : " + self.error)
        return "\n".join(lines)


def _client():
    from google import genai

    key = os.environ.get(config.API_KEY_ENV)
    if not key:
        raise RuntimeError(
            f"{config.API_KEY_ENV} is not set. Copy .env.example to .env and add your key."
        )
    return genai.Client(api_key=key)


def gemini_tools() -> list[Any]:
    """The mock tool specs, in the shape the Gemini API expects."""
    from google.genai import types

    declarations = [
        types.FunctionDeclaration(
            name=spec["name"],
            description=spec["description"],
            parameters_json_schema=spec["parameters"],
        )
        for spec in TOOL_SPECS
    ]
    return [types.Tool(function_declarations=declarations)]


def run_agent(
    request: str,
    *,
    model: str | None = None,
    prompt_name: str | None = None,
    today: str | None = None,
    max_turns: int | None = None,
    client: Any = None,
) -> Trace:
    """Run one request to completion and return its trace."""
    from google.genai import types

    model = model or config.MODEL
    prompt_name = prompt_name or config.PROMPT_NAME
    today = today or config.TODAY
    max_turns = max_turns or config.MAX_TURNS

    trace = Trace(
        request=request,
        model=model,
        prompt_name=prompt_name,
        prompt_hash=prompts.prompt_hash(prompt_name),
    )
    client = client or _client()

    options: dict[str, Any] = {
        "system_instruction": prompts.render(prompt_name, today),
        "tools": gemini_tools(),
        "max_output_tokens": config.MAX_TOKENS,
        "automatic_function_calling": types.AutomaticFunctionCallingConfig(disable=True),
    }
    if config.THINKING:
        options["thinking_config"] = types.ThinkingConfig(thinking_level=config.THINKING)
    gen_config = types.GenerateContentConfig(**options)

    contents: list[Any] = [
        types.Content(role="user", parts=[types.Part.from_text(text=request)])
    ]

    for turn in range(1, max_turns + 1):
        trace.turns = turn
        response = client.models.generate_content(
            model=model, contents=contents, config=gen_config
        )
        usage = getattr(response, "usage_metadata", None)
        if usage is not None:
            trace.usage["input_tokens"] = trace.usage.get("input_tokens", 0) + int(
                getattr(usage, "prompt_token_count", 0) or 0
            )
            trace.usage["output_tokens"] = trace.usage.get("output_tokens", 0) + int(
                getattr(usage, "response_token_count", 0) or 0
            )

        candidates = getattr(response, "candidates", None) or []
        if not candidates:
            trace.error = "empty response from the model"
            return trace
        candidate = candidates[0]
        content = getattr(candidate, "content", None)
        if content is None:
            reason = getattr(candidate, "finish_reason", None)
            trace.error = f"model returned no content (finish_reason={reason})"
            return trace

        parts = list(getattr(content, "parts", None) or [])
        tool_calls = [
            part.function_call
            for part in parts
            if getattr(part, "function_call", None) is not None
        ]
        text = "".join(
            (getattr(part, "text", "") or "")
            for part in parts
            if not getattr(part, "thought", False)
            and getattr(part, "function_call", None) is None
        ).strip()

        # Keep the model turn as it came back, so thought signatures stay valid.
        contents.append(content)

        if not tool_calls:
            trace.answer = text
            reason = getattr(candidate, "finish_reason", None)
            reason_text = str(getattr(reason, "value", reason) or "").upper()
            if reason_text == "MAX_TOKENS":
                trace.error = "output limit reached before the answer finished"
            return trace

        reply_parts = []
        for function_call in tool_calls:
            started = time.perf_counter()
            call = ToolCall(name=function_call.name, args=dict(function_call.args or {}))
            try:
                call.result = dispatch(call.name, call.args)
                payload: dict[str, Any] = {"result": call.result}
            except ToolError as exc:
                call.error = str(exc)
                payload = {"error": str(exc)}
            call.duration_ms = int((time.perf_counter() - started) * 1000)
            trace.tool_calls.append(call)

            response_kwargs: dict[str, Any] = {
                "name": function_call.name,
                "response": payload,
            }
            call_id = getattr(function_call, "id", None)
            if call_id:
                response_kwargs["id"] = call_id
            reply_parts.append(types.Part.from_function_response(**response_kwargs))

        contents.append(types.Content(role="user", parts=reply_parts))

    trace.error = f"no final answer after {max_turns} turns"
    return trace
