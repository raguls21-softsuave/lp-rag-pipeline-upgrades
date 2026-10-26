"""
Tool interface (Interface Segregation: three small members, nothing a
concrete tool doesn't need) + the registry that owns tool dispatch.

Any reviewer that wants tools depends on `ToolRegistry`, never on a
specific tool class -- adding a fourth tool means writing one new class
and registering it; agent_reviewer.py does not change (Open/Closed).
"""

from __future__ import annotations
from abc import ABC, abstractmethod


class Tool(ABC):
    """One capability the agent can invoke. Each tool is single-purpose
    (Single Responsibility) and knows nothing about the agent loop, the
    LLM client, or other tools."""

    @property
    @abstractmethod
    def name(self) -> str: ...

    @property
    @abstractmethod
    def schema(self) -> dict:
        """JSON-schema tool definition in this project's own tool-use format."""

    @abstractmethod
    def execute(self, **kwargs) -> dict: ...


class ToolRegistry:
    """Collects tools and exposes them uniformly to a reviewer. The
    reviewer only ever talks to this class -- it depends on the
    ToolRegistry abstraction, not on concrete tool implementations
    (Dependency Inversion)."""

    def __init__(self, tools: list[Tool]):
        self._tools: dict[str, Tool] = {t.name: t for t in tools}

    def schemas(self) -> list[dict]:
        return [t.schema for t in self._tools.values()]

    def execute(self, name: str, tool_input: dict) -> dict:
        if name not in self._tools:
            return {"error": f"Unknown tool '{name}'"}
        return self._tools[name].execute(**tool_input)

    def names(self) -> list[str]:
        return list(self._tools.keys())
