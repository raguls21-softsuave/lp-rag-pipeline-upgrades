"""
Week 9 Task Set F, requirement 1 & 3: run the REAL, UNMODIFIED AgentReviewer
against a real MCP server (or two), proving tool discovery is real (no
hardcoded tool list) and reporting the tool count before/after adding
server two.

    python -m week9.run_with_mcp --config mcp_config_server1.json --list-only
    python -m week9.run_with_mcp --config mcp_config_server1_and_2.json --list-only
    python -m week9.run_with_mcp --config mcp_config_server1_and_2.json --query "..."
"""

from __future__ import annotations
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from dotenv import load_dotenv
load_dotenv(Path(__file__).resolve().parents[2] / ".env")

from week9.mcp_tool_registry import MCPToolRegistry


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", required=True)
    parser.add_argument("--list-only", action="store_true")
    parser.add_argument("--query", default=None)
    args = parser.parse_args()

    config_path = Path(__file__).parent / args.config
    registry = MCPToolRegistry(config_path)
    try:
        names = registry.names()
        print(f"Discovered {len(names)} tools via tools/list (real discovery, no hardcoding):")
        for n in names:
            print(f"  - {n}  (server: {registry.server_of(n)})")

        if args.list_only:
            return 0

        from llm.groq_client import GroqLLMClient
        from policies.budget import StepAndCostBudget
        from reviewers.agent_reviewer import AgentReviewer, SYSTEM_PROMPT

        query = args.query or (
            "For contract MSA-2021-0142, what is the effective date, and does it "
            "have any amendments? Also check whether its liability_cap clause "
            "language would be considered standard under our playbook (assume "
            "the clause reads: 'Each party's total liability shall not exceed "
            "the total fees paid in the preceding 12 months.')."
        )

        agent = AgentReviewer(
            llm=GroqLLMClient(),
            tools=registry,  # <-- the ONLY change: a real MCP-backed registry instead of tools.base.ToolRegistry
            budget=StepAndCostBudget(max_steps=10, max_cost_usd=0.20),
            system_prompt=SYSTEM_PROMPT,  # unmodified for this run; week9/docstring_rewrite/ shows the edited version separately
        )
        result = agent.run("mcp_demo", query, verbose=True)

        print("\n=== RESULT ===")
        print("tool_call_sequence (proves which server each call actually hit):")
        for t in result.tool_call_sequence:
            print(f"  - {t}  (server: {registry.server_of(t)})")
        print(f"final_answer: {result.final_answer}")
        print(f"stopped_reason: {result.stopped_reason}")
        print(f"cost_usd: {result.total_cost_usd}")
    finally:
        registry.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
