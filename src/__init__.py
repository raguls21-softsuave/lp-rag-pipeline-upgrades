"""
src/ reuses agent_loops' building blocks (the Groq client + retry policy,
Tool/ToolRegistry, StepAndCostBudget). agent_loops imports its own modules
as top-level packages (`llm`, `tools`, `domain`, ...), so this is the one
place outside agent_loops that puts it on sys.path -- and src/ imports those
modules by the same top-level names, so each is loaded exactly once.
"""

import sys
from pathlib import Path

_AGENT_LOOPS_ROOT = Path(__file__).resolve().parents[1] / "agent_loops"
if str(_AGENT_LOOPS_ROOT) not in sys.path:
    sys.path.insert(0, str(_AGENT_LOOPS_ROOT))
