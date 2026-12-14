"""The allowlist of installed tools. Only code that is registered here runs, and only in an order its requirements allow."""
from __future__ import annotations

from collections.abc import Iterable
import hashlib
import json

from ..errors import AppError
from .base import Tool


class Registry:
    def __init__(self, tools: Iterable[Tool]):
        self.tools: dict[str, Tool] = {}
        for tool in tools:
            if tool.metadata.id in self.tools:
                raise ValueError(f"Two tools are called {tool.metadata.id}")
            self.tools[tool.metadata.id] = tool
        for tool in self.tools.values():
            self.order(tool.metadata.id)  # an unknown requirement or a cycle stops the app at start

    def get(self, tool_id: str) -> Tool:
        if tool_id not in self.tools:
            raise AppError("TOOL_NOT_FOUND", 404, "No such analysis tool is installed")
        return self.tools[tool_id]

    def order(self, tool_id: str) -> list[str]:
        """The tool after everything it needs, each once."""
        done: list[str] = []

        def visit(name: str, path: tuple[str, ...]) -> None:
            if name in path:
                raise ValueError("Tools require each other in a circle: " + " > ".join((*path, name)))
            if name not in self.tools:
                raise ValueError(f"{path[-1] if path else name} requires {name}, which is not installed")
            for need in self.tools[name].metadata.requires:
                visit(need, (*path, name))
            if name not in done:
                done.append(name)
        visit(tool_id, ())
        return done

    def key(self, tool_id: str, inputs: dict, settings: dict) -> str:
        """Changes with the version and settings of the tool and of everything it needs, and with its inputs."""
        versions = {name: [self.tools[name].metadata.version, self.tools[name].metadata.settings] for name in self.order(tool_id)}
        text = json.dumps(dict(tool=tool_id, versions=versions, inputs=inputs, settings=settings), sort_keys=True, default=str)
        return hashlib.sha256(text.encode()).hexdigest()
