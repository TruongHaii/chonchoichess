"""Language model providers. Only a local Ollama server is supported; there is no remote provider and no API key.

The endpoint must be on this Mac (127.0.0.1, localhost or ::1) and is reached without redirects. A request has a time
limit, an output-token limit and a context limit, streams so that it can stop at once when cancelled, and never logs
the prompt or the answer.
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
import http.client
import json
import logging
import socket
import threading
import time
from urllib.parse import urlsplit

log = logging.getLogger("chess_lab.coach")
LOCAL = {"127.0.0.1", "localhost", "::1"}


STALL_CHARS = 200  # blank characters in a row that mean the model is stuck


def _closed(text: str) -> str | None:
    """The answer of a model that stalled after its last value: as written, or with its last brace added. Anything
    else is not an answer. What it says is still checked like every answer."""
    for candidate in (text, text + "}"):
        try:
            json.loads(candidate)
            return candidate
        except ValueError:
            pass
    return None


class ProviderFailed(Exception):
    def __init__(self, code: str, detail: str = ""):
        super().__init__(code)
        self.code, self.detail = code, detail


class ProviderCancelled(Exception):
    pass


@dataclass(frozen=True)
class Budget:
    seconds: float = 120.0
    tokens: int = 900
    context: int = 8192


def local(url: str) -> tuple[str, int]:
    """Host and port of an allowed endpoint, or ValueError."""
    parts = urlsplit(url)
    if parts.scheme != "http" or parts.hostname not in LOCAL or parts.path not in ("", "/") or parts.query or parts.username:
        raise ValueError("The coach endpoint must be http://127.0.0.1:<port>, http://localhost:<port> or http://[::1]:<port>")
    return parts.hostname, parts.port or 11434


class Ollama:
    name = "ollama"

    def __init__(self, url: str, model: str | None):
        self.url, self.model = url, model
        try:
            self._host, self._port = local(url)
            self._problem = None
        except ValueError:
            self._host, self._port, self._problem = "", 0, "ENDPOINT_NOT_LOCAL"

    def _connection(self, timeout: float) -> http.client.HTTPConnection:
        return http.client.HTTPConnection(self._host, self._port, timeout=timeout)

    def status(self) -> dict:
        """Whether the server answers and the configured model is installed. Two seconds at most."""
        base = dict(provider=self.name, model=self.model, endpoint=self.url, remote=False)
        if self._problem:
            return dict(base, available=False, reason=self._problem)
        if not self.model:
            return dict(base, available=False, reason="NO_MODEL")
        try:
            conn = self._connection(2.0)
            conn.request("GET", "/api/tags")
            reply = conn.getresponse()
            body = json.loads(reply.read() or b"{}") if reply.status == 200 else {}
            conn.close()
        except (OSError, http.client.HTTPException, ValueError):
            return dict(base, available=False, reason="NOT_RUNNING")
        names = {m.get("name") for m in body.get("models", [])} | {m.get("model") for m in body.get("models", [])}
        if self.model not in names and f"{self.model}:latest" not in names:
            return dict(base, available=False, reason="MODEL_NOT_INSTALLED")
        return dict(base, available=True, reason=None)

    def complete(self, system: str, messages: list[dict], schema: dict, budget: Budget, cancelled: Callable[[], bool] = lambda: False) -> str:
        if self._problem or not self.model:
            raise ProviderFailed(self._problem or "NO_MODEL")
        body = dict(model=self.model, stream=True, format=schema, think=False, keep_alive="10m",
                    options=dict(temperature=0.2, num_predict=budget.tokens, num_ctx=budget.context),
                    messages=[dict(role="system", content=system), *messages])
        begin = time.monotonic()
        conn = self._connection(budget.seconds + 5)
        parts: list[str] = []
        why: list[str] = []
        done = threading.Event()
        held: list[socket.socket] = []

        def watch() -> None:
            """Closes the connection when the question is cancelled or runs out of time, even before the first word."""
            while not done.wait(0.2):
                if cancelled() or time.monotonic() - begin > budget.seconds:
                    why.append("cancelled" if cancelled() else "timeout")
                    for sock in held:  # the response may own the socket by now, so keep our own reference
                        try:
                            sock.shutdown(socket.SHUT_RDWR)
                        except OSError:
                            pass
                    return

        watcher = threading.Thread(target=watch, name="coach-watch", daemon=True)
        watcher.start()
        try:
            conn.connect()
            held.append(conn.sock)
            conn.request("POST", "/api/chat", json.dumps(body), {"Content-Type": "application/json"})
            reply = conn.getresponse()
            blank, stalled = 0, False
            if reply.status != 200:
                raise ProviderFailed("PROVIDER_ERROR", f"HTTP {reply.status}")
            while True:
                line = reply.readline()
                if why or not line:
                    break
                chunk = json.loads(line)
                if chunk.get("error"):
                    raise ProviderFailed("PROVIDER_ERROR", str(chunk["error"])[:200])
                piece = (chunk.get("message") or {}).get("content", "")
                parts.append(piece)
                blank = blank + len(piece) if piece and not piece.strip() else 0 if piece else blank
                if blank >= STALL_CHARS:  # stuck in its JSON grammar, writing blank space until the limit
                    stalled = True
                    break
                if chunk.get("done"):
                    if chunk.get("done_reason") == "length":
                        raise ProviderFailed("TOO_LONG")
                    break
        except (OSError, http.client.HTTPException, ValueError) as error:
            if not why:
                raise ProviderFailed("TIMEOUT" if isinstance(error, TimeoutError) else "PROVIDER_ERROR", type(error).__name__) from None
        finally:
            done.set()
            conn.close()  # also stops generation on the server when we leave early
        if why:
            if why[0] == "cancelled":
                raise ProviderCancelled
            raise ProviderFailed("TIMEOUT")
        text = "".join(parts)
        if stalled:
            text = _closed(text.rstrip())
            if text is None:
                raise ProviderFailed("STALLED")
        log.info("coach model answered in %.1fs (%d chars)", time.monotonic() - begin, len(text))
        return text
