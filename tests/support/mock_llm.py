"""A scripted OpenAI-compatible server for tests: chat completions with streaming and tool calls, and a model list.

Each request to ``/v1/chat/completions`` gets the next scripted response. ``requests`` keeps what the client sent, so a test can
check which tools and which system prompt reached the model.
"""

from __future__ import annotations

import json
import threading
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any


@dataclass(frozen=True)
class Text:
    text: str


@dataclass(frozen=True)
class ToolCall:
    name: str
    arguments: dict[str, Any] = field(default_factory=dict)


Response = Text | ToolCall


def _sse(payload: dict[str, Any]) -> bytes:
    return ("data: " + json.dumps(payload) + "\n\n").encode()


class MockLLM:
    def __init__(self, responses: list[Response], models: tuple[str, ...] = ("mock-model",), port: int = 0) -> None:
        self.responses = list(responses)
        self.models = models
        self.requests: list[dict[str, Any]] = []
        self.paths: list[str] = []
        self._lock = threading.Lock()
        owner = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args: Any) -> None:
                return None

            def do_GET(self) -> None:
                owner.paths.append(f"GET {self.path}")
                if self.path.rstrip("/").endswith("/models"):
                    body = json.dumps({"object": "list", "data": [{"id": m, "object": "model"} for m in owner.models]}).encode()
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                else:
                    self.send_response(404)
                    self.end_headers()

            def do_POST(self) -> None:
                raw = self.rfile.read(int(self.headers.get("Content-Length", "0")))
                owner.paths.append(f"POST {self.path}")
                if not self.path.endswith("/chat/completions"):
                    self.send_response(404)
                    self.end_headers()
                    return
                body = json.loads(raw)
                with owner._lock:
                    owner.requests.append(body)
                    response = owner.responses.pop(0) if owner.responses else Text("(no more scripted responses)")
                self._stream(response)

            def _stream(self, response: Response) -> None:
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.end_headers()
                base = {"id": "mock-1", "object": "chat.completion.chunk", "created": 0, "model": "mock-model"}

                def chunk(delta: dict[str, Any], finish: str | None = None) -> None:
                    self.wfile.write(_sse({**base, "choices": [{"index": 0, "delta": delta, "finish_reason": finish}]}))
                    self.wfile.flush()

                chunk({"role": "assistant", "content": ""})
                if isinstance(response, ToolCall):
                    call = {"index": 0, "id": "call_1", "type": "function"}
                    chunk({"tool_calls": [{**call, "function": {"name": response.name, "arguments": ""}}]})
                    chunk({"tool_calls": [{"index": 0, "function": {"arguments": json.dumps(response.arguments)}}]})
                    chunk({}, "tool_calls")
                else:
                    for word in response.text.split(" "):
                        chunk({"content": word + " "})
                    chunk({}, "stop")
                self.wfile.write(b"data: [DONE]\n\n")
                self.wfile.flush()

        self._server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
        self.url = f"http://127.0.0.1:{self._server.server_address[1]}/v1"
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)

    def __enter__(self) -> MockLLM:
        self._thread.start()
        return self

    def __exit__(self, *exc: object) -> None:
        self._server.shutdown()
        self._server.server_close()

    def tool_names(self, request: int = 0) -> list[str]:
        return [(t.get("function") or {}).get("name", "") for t in self.requests[request].get("tools", [])]

    def system_text(self, request: int = 0) -> str:
        for message in self.requests[request]["messages"]:
            if message.get("role") in ("system", "developer"):
                content = message.get("content")
                return " ".join(p.get("text", "") for p in content) if isinstance(content, list) else str(content)
        return ""
