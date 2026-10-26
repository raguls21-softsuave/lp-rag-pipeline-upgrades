"""
The Week 3-4 RAG pipeline behind the capstone's single entry point (capstone
requirement 1): code decides every step, the model only writes the answer.

  1. scope   find the counterparty named in the question (no model call); none
             or several = answer that it cannot scope the question
  2. search  ONE search_clauses call over MCP -- the same server, token and trace
             propagation as the agent's tools
  3. answer  ONE generation call over exactly those numbered sources

It returns the same run shape as ContractQAAgent.run(), so ContractAssistant
logs, guards and cites it identically and the eval suite scores it the same way.
"""

from __future__ import annotations

from capstone.agent import Evidence, render
from observability.pricing import cost_usd
from domain.models import StepLog

TOP_K = 5


class FixedRAGPath:
    def __init__(self, llm, registry, system_prompt, trace, knowledge, retrieval_version="r1", max_tokens=700):
        self.llm = llm
        self.registry = registry
        self.system_prompt = system_prompt
        self.trace = trace
        self.knowledge = knowledge
        self.retrieval_version = retrieval_version
        self.max_tokens = max_tokens

    def run(self, question):
        evidence = Evidence()
        steps, turns, tool_calls = [], [], []
        accounts = self.knowledge.accounts_named_in(question)
        if len(accounts) != 1:
            names = ", ".join(a["counterparty"] for a in accounts[:6])
            final = (f"The question names more than one possible counterparty ({names}). Which one do you mean?" if accounts
                     else "I could not find a counterparty named in the question among Kestrel's executed contracts. "
                          "Please give the counterparty's legal name, account id or MSA number.")
            steps.append(StepLog(1, "final_answer", final, thought="Fixed rule: scope to exactly one counterparty or stop."))
            return {"final": final, "evidence": evidence, "steps": steps, "turns": turns, "tool_calls": tool_calls,
                    "cost_usd": 0.0, "stopped_reason": "completed"}
        account = accounts[0]["account"]
        with self.trace.span("execute_tool search_clauses", "tool", **{"gen_ai.operation.name": "execute_tool",
                             "gen_ai.tool.name": "search_clauses", "mcp.server": self.registry.server_of("search_clauses")}) as tspan:
            args = {"counterparty": account, "query": question, "top_k": TOP_K}
            meta = {"traceparent": f"00-{self.trace.trace_id}-{tspan.span_id}-01", "retrieval_version": self.retrieval_version}
            output = self.registry.execute("search_clauses", args, meta=meta)
            rendered = render("search_clauses", output, evidence)
            tspan.set(**{"tool.arguments": args, "tool.error": output.get("error"), "tool.new_sources": len(evidence.items),
                         "tool.result_chars": len(rendered)})
        tool_calls.append({"name": "search_clauses", "input": args, "error": output.get("error"), "result_chars": len(rendered),
                           "sources": list(range(1, len(evidence.items) + 1))})
        steps.append(StepLog(1, "tool_call", rendered[:2000], tool_name="search_clauses", tool_input=args,
                             thought="Fixed rule: one scoped search for the question as asked.",
                             observation={"rendered": rendered[:2000], "error": output.get("error")}))
        prompt = f"SOURCES\n{rendered}\n\nQUESTION: {question}"
        messages = [{"role": "user", "content": prompt}]
        with self.trace.span(f"chat {self.llm.model}", "llm", **{"gen_ai.operation.name": "chat",
                             "gen_ai.request.model": self.llm.model, "agent.step": 2}) as span:
            response = self.llm.send(messages=messages, system=self.system_prompt, max_tokens=self.max_tokens)
            cached = self.llm.cached_tokens()
            cost = cost_usd(self.llm.model, response.usage.input_tokens, response.usage.output_tokens, cached)
            span.set(**{"gen_ai.usage.input_tokens": response.usage.input_tokens,
                        "gen_ai.usage.output_tokens": response.usage.output_tokens,
                        "gen_ai.usage.cached_tokens": cached, "cost_usd": round(cost, 8)})
        turns.append({"step": 2, "input_tokens": response.usage.input_tokens, "output_tokens": response.usage.output_tokens,
                      "cached_tokens": cached, "cost_usd": cost, "latency_ms": span.duration_ms,
                      "composition_chars": {"prompt": len(self.system_prompt), "question": len(question),
                                            "model": 0, "retrieval": len(rendered), "tools": 0}})
        steps.append(StepLog(2, "final_answer", response.text, thought="Fixed rule: one generation over exactly these sources."))
        return {"final": response.text, "evidence": evidence, "steps": steps, "turns": turns, "tool_calls": tool_calls,
                "cost_usd": cost, "stopped_reason": "completed"}
