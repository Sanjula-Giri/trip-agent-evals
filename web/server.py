"""A small chat page for the agent.

    python web/server.py    -> http://127.0.0.1:8000

The page shows the answer and the tool-call trace next to it, which is the
point of the project.
"""

from __future__ import annotations

import json
import sys
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from agent.config import MODEL, PROMPT_NAME  # noqa: E402
from agent.loop import run_agent  # noqa: E402

HOST = "127.0.0.1"
PORT = 8000


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(Path(__file__).resolve().parent), **kwargs)

    def log_message(self, fmt, *args):  # keep the console quiet
        return

    def _send(self, status: int, payload: dict) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self) -> None:  # noqa: N802
        if self.path != "/api/chat":
            self._send(404, {"error": "not found"})
            return
        length = int(self.headers.get("Content-Length") or 0)
        try:
            payload = json.loads(self.rfile.read(length) or b"{}")
        except json.JSONDecodeError:
            self._send(400, {"error": "body must be JSON"})
            return
        message = (payload.get("message") or "").strip()
        if not message:
            self._send(400, {"error": "message is empty"})
            return
        try:
            trace = run_agent(message)
        except Exception as exc:  # API errors go back to the page
            self._send(500, {"error": str(exc)})
            return
        self._send(200, {
            "answer": trace.answer,
            "model": trace.model,
            "prompt": trace.prompt_name,
            "turns": trace.turns,
            "tool_calls": [
                {
                    "name": call.name,
                    "args": call.args,
                    "count": (call.result or {}).get("count"),
                    "error": call.error,
                }
                for call in trace.tool_calls
            ],
        })


def main() -> None:
    print(f"trip agent on http://{HOST}:{PORT}  model={MODEL} prompt={PROMPT_NAME}")
    ThreadingHTTPServer((HOST, PORT), Handler).serve_forever()


if __name__ == "__main__":
    main()
