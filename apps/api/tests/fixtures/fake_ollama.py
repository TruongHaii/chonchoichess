"""A stand-in for a local Ollama server: real HTTP on 127.0.0.1, streamed answers from a script, and a record of requests."""
from __future__ import annotations

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import threading
import time


class FakeOllama:
    def __init__(self, model: str = "test-model"):
        self.model, self.answers, self.requests, self.delay, self.stalled = model, [], [], 0.0, threading.Event()
        self.padding = 0  # blank chunks after the answer, as a model stuck in its JSON grammar writes them
        owner = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):  # quiet
                pass

            def do_GET(self):
                if self.path == "/api/tags":
                    body = json.dumps(dict(models=[dict(name=owner.model, model=owner.model)])).encode()
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                else:
                    self.send_error(404)

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                owner.requests.append(body)
                answer = owner.answers.pop(0) if owner.answers else "{}"
                text = answer if isinstance(answer, str) else json.dumps(answer, ensure_ascii=False)
                self.send_response(200)
                self.send_header("Content-Type", "application/x-ndjson")
                self.end_headers()
                try:
                    if owner.delay:
                        owner.stalled.set()
                        time.sleep(owner.delay)
                    for start in range(0, len(text), 40):
                        self.wfile.write((json.dumps(dict(message=dict(role="assistant", content=text[start:start + 40]), done=False)) + "\n").encode())
                        self.wfile.flush()
                    for _ in range(owner.padding):
                        self.wfile.write((json.dumps(dict(message=dict(role="assistant", content="\n        "), done=False)) + "\n").encode())
                        self.wfile.flush()
                        time.sleep(0.002)
                    reason = "length" if owner.padding else "stop"
                    self.wfile.write((json.dumps(dict(message=dict(role="assistant", content=""), done=True, done_reason=reason)) + "\n").encode())
                except (BrokenPipeError, ConnectionResetError):
                    pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *_):
        self.server.shutdown()
        self.server.server_close()
