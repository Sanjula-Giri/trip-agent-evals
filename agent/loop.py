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
    from anthropic import Anthropic

    if not os.environ.get("ANTHROPIC_API_KEY"):
        raise RuntimeError(
            "ANTHROPIC_API_KEY is not set. Copy .env.example to .env and add your key."
        )
    return Anthropic()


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
    messages: list[dict] = [{"role": "user", "content": request}]

    for turn in range(1, max_turns + 1):
        trace.turns = turn
        response = client.messages.create(
            model=model,
            max_tokens=config.MAX_TOKENS,
            system=prompts.render(prompt_name, today),
            tools=TOOL_SPECS,
            messages=messages,
        )
        usage = getattr(response, "usage", None)
        if usage is not None:
            for key in ("input_tokens", "output_tokens"):
                trace.usage[key] = trace.usage.get(key, 0) + getattr(usage, key, 0)

        blocks = list(response.content)
        tool_uses = [block for block in blocks if getattr(block, "type", "") == "tool_use"]
        text = "".join(
            getattr(block, "text", "") for block in blocks if getattr(block, "type", "") == "text"
        ).strip()

        messages.append({"role": "assistant", "content": blocks})

        if response.stop_reason != "tool_use" or not tool_uses:
            trace.answer = text
            return trace

        results = []
        for block in tool_uses:
            started = time.perf_counter()
            call = ToolCall(name=block.name, args=dict(block.input or {}))
            try:
                call.result = dispatch(call.name, call.args)
                content = json.dumps(call.result)
                is_error = False
            except ToolError as exc:
                call.error = str(exc)
                content = f"Tool error: {exc}"
                is_error = True
            call.duration_ms = int((time.perf_counter() - started) * 1000)
            trace.tool_calls.append(call)
            results.append({
                "type": "tool_result",
                "tool_use_id": block.id,
                "content": content,
                "is_error": is_error,
            })

        messages.append({"role": "user", "content": results})

    trace.error = f"no final answer after {max_turns} turns"
    trace.answer = text if "text" in locals() else ""
    return trace
