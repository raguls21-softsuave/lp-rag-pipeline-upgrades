"""
The capstone agent: the Week 7 hand-built loop (think, act, observe; no
framework), reusing its pieces -- the LLMClient interface and Groq client,
StepAndCostBudget, StepLog -- now answering contract questions with tools it
DISCOVERS over MCP (tools/list on the contract-review server; nothing here
names a tool except the renderers, which only format what comes back).

Per turn it records one LLM span (model, input / cached / output tokens,
cost, latency) and one span per tool call; the tool span's id goes to the
MCP server inside a W3C traceparent, so the server's own span hangs under it.

Every passage a tool returns is numbered once ([S1], [S2] ...) in an
Evidence log, rendered to the model as one compact line with its document,
clause, effective date, page and in-force status, and kept with its full
citation ref so the final answer's [S#] tags can be verified and expanded
into real citations by code.
"""

from __future__ import annotations
import json
import re
import time

import src  # noqa: F401  (puts agent_loops on sys.path)
from domain.models import StepLog
from llm.groq_client import GroqLLMClient
from policies.budget import StepAndCostBudget

from observability.pricing import cost_usd

_LB, _RB, _DAGGER, _ZWSP = chr(0x3010), chr(0x3011), chr(0x2020), chr(0x200B)
# Accepts [S1], [ S1 ], [S1 - clause 11.3 ...], and gpt-oss native 'S1' with a dagger suffix in CJK brackets.
# The bracketed-with-trailing-text form was found by the capstone suite (it dropped a correct citation).
CITATION_RE = re.compile("[" + re.escape("[" + _LB) + "]" + r"\s*S(\d+)(?!\d)" + "[^" + re.escape("]" + _RB + "[" + _LB) + "]{0,120}?" + "[" + re.escape("]" + _RB) + "]")
STATUS_LABEL = {"in_force": "IN FORCE", "superseded": "SUPERSEDED", "not_affecting": "IN THE CHAIN, DOES NOT CHANGE THIS CLAUSE", "sow_override_scoped": "SOW OVERRIDE (this SOW's Services only)",
                "sow_conflict_not_effective": "SOW CONFLICT, NOT EFFECTIVE (clause 2.2: MSA prevails)"}


class TracedGroqClient(GroqLLMClient):
    """GroqLLMClient plus two things the Week 11 cost work needs: low reasoning effort
    (gpt-oss spends output tokens on hidden reasoning) and the raw usage, which carries
    prompt_tokens_details.cached_tokens -- Groq's automatic prompt-cache hits."""

    def __init__(self, model, reasoning_effort="low"):
        from src.core.config import settings
        super().__init__(model=model, api_key=settings.GROQ_API_KEY)
        self.model = model
        self._effort = reasoning_effort
        self.last_usage = None

    def _create(self, **kwargs):
        if self._effort:
            kwargs["reasoning_effort"] = self._effort
        # Pinned like the Week 3-4 LLMService. The first capstone runs left Groq's default (non-zero)
        # temperature, so the same case could flip between runs -- seam 21, disclosed in the eval report.
        kwargs.setdefault("temperature", 0.0)
        response = super()._create(**kwargs)
        self.last_usage = response.usage
        return response

    def cached_tokens(self):
        details = getattr(self.last_usage, "prompt_tokens_details", None)
        return int(getattr(details, "cached_tokens", 0) or 0) if details else 0

    def build_tool_results_message(self, results):
        # the rendered text goes to the model as-is (a JSON-escaped blob costs more tokens to read)
        return [{"role": "tool", "tool_call_id": call.id, "content": output["_rendered"] if "_rendered" in output else json.dumps(output)}
                for call, output in results]


class Evidence:
    def __init__(self):
        self.items = []
        self._keys = {}

    def add(self, ref):
        key = (ref.get("file"), ref.get("clause"), ref.get("chunk_id"), ref.get("status"), ref.get("text", "")[:80])
        if key not in self._keys:
            self.items.append(ref)
            self._keys[key] = len(self.items)
        return self._keys[key]

    def line(self, n, max_text=420):
        r = self.items[n - 1]
        status = STATUS_LABEL.get(r.get("status"), "")
        where = r["doc_title"] + (f", clause {r['clause']}" if r.get("clause") else "") + \
            (f", effective {r['effective_date']}" if r.get("effective_date") else "") + f", p.{r.get('page')}"
        ocr = f" [scanned; OCR confidence {r['ocr_confidence']}: verify the original]" if r.get("verify_original") else ""
        sup = f" (superseded by {r['superseded_by']})" if r.get("superseded_by") else ""
        text = r.get("text", "")
        text = text if len(text) <= max_text else text[:max_text] + " ..."
        return f"[S{n}] {status + ' - ' if status else ''}{where}{ocr}{sup}: \"{text}\""


def render(tool, output, evidence):
    """One discovered tool's result, as the compact text the model reads."""
    if output.get("error") and not output.get("found", False) and "chain" not in output:
        extra = {k: output[k] for k in ("match", "candidates", "closest", "closest_clauses", "hint", "defined_terms", "note") if k in output}
        return f"ERROR: {output['error']}" + (f" {json.dumps(extra)}" if extra else "")
    lines = []
    if "documents" in output and "governing_law" in output:  # a counterparty record
        record = {"doc_title": f"Contract record {output['account']}", "doc_type": "RECORD", "file": None, "clause": None,
                  "effective_date": output.get("msa_effective_date"), "page": "-", "status": None,
                  "text": f"{output['counterparty']}; MSA {output['msa_number']}; governing law {output['governing_law']}; documents: " +
                          "; ".join(f"{d['doc_title']} ({d['doc_type']}, effective {d['effective_date']}"
                                    + (f", scanned, OCR confidence {d['ocr_confidence']}" if d['extraction'] == 'ocr' else "") + ")"
                                    for d in output["documents"])}
        n = evidence.add(record)
        lines.append(evidence.line(n, max_text=900))
        lines.append(output.get("note", ""))
    for key in ("chain", "passages"):
        for ref in output.get(key, []):
            lines.append(evidence.line(evidence.add(ref)))
    aff = output.get("annex_1a_approved_affiliates")
    if aff:
        lines.append(evidence.line(evidence.add(aff["source"])))
    if output.get("clause"):
        lines.insert(0, f"Clause {output['clause']} ({output.get('clause_title')}) for {output.get('counterparty')}: "
                        f"in force = {json.dumps(output.get('in_force'))}")
    if output.get("precedence"):
        lines.append("Precedence: " + output["precedence"])
    if output.get("note") and "documents" not in output:
        lines.append(output["note"])
    for warning in output.get("warnings", []):
        lines.append("WARNING: " + warning)
    if output.get("found") is False and output.get("error"):
        lines.append("ERROR: " + output["error"])
    return "\n".join(line for line in lines if line) or json.dumps(output)[:1500]


class ContractQAAgent:
    def __init__(self, llm, registry, system_prompt, trace, retrieval_version="r1", budget=None, max_tokens=900):
        self.llm = llm
        self.registry = registry
        self.system_prompt = system_prompt
        self.trace = trace
        self.retrieval_version = retrieval_version
        self.budget = budget or StepAndCostBudget(max_steps=6, max_cost_usd=0.05)
        self.max_tokens = max_tokens

    def run(self, question):
        evidence = Evidence()
        messages = [{"role": "user", "content": question}]
        steps, turns, tool_calls = [], [], []
        total_cost, final, stopped = 0.0, "", "completed"
        nudged = False
        schemas = self.registry.schemas()
        step = 1
        while True:
            stop, reason = self.budget.should_stop(step, total_cost)
            if stop:
                stopped = reason
                steps.append(StepLog(step, "stopped_budget", f"{reason} exceeded"))
                break
            history_chars = _composition(self.system_prompt, schemas, messages)
            with self.trace.span(f"chat {self.llm.model}", "llm", **{"gen_ai.operation.name": "chat",
                                 "gen_ai.request.model": self.llm.model, "agent.step": step}) as span:
                response = self.llm.send(messages=messages, system=self.system_prompt, tools=schemas, max_tokens=self.max_tokens)
                cached = self.llm.cached_tokens()
                cost = cost_usd(self.llm.model, response.usage.input_tokens, response.usage.output_tokens, cached)
                span.set(**{"gen_ai.usage.input_tokens": response.usage.input_tokens,
                            "gen_ai.usage.output_tokens": response.usage.output_tokens,
                            "gen_ai.usage.cached_tokens": cached, "cost_usd": round(cost, 8),
                            "gen_ai.response.tool_calls": [c.name for c in response.tool_calls],
                            # Groq's own service time: the span duration also counts rate-limit sleeps (seam 26)
                            "groq.total_time_ms": round(1000 * float(getattr(self.llm.last_usage, "total_time", 0) or 0), 1),
                            "groq.queue_time_ms": round(1000 * float(getattr(self.llm.last_usage, "queue_time", 0) or 0), 1)})
            total_cost += cost
            turns.append({"step": step, "input_tokens": response.usage.input_tokens, "output_tokens": response.usage.output_tokens,
                          "cached_tokens": cached, "cost_usd": cost, "composition_chars": history_chars,
                          "latency_ms": span.duration_ms})
            thought = response.reasoning or response.text
            if response.stop_reason != "tool_use" and not (response.text or "").strip() and not nudged:
                # gpt-oss sometimes spends the whole turn on hidden reasoning and returns no text (suite case
                # ind_customer_C014). Ask once for the answer instead of returning an empty one (seam 28).
                nudged = True
                messages.append({"role": "user", "content": "Write your final answer now, from the tool results above, citing [S#] tags."})
                steps.append(StepLog(step, "check", "empty answer: asked once for the final answer"))
                step += 1
                continue
            if response.stop_reason != "tool_use":
                final = response.text
                steps.append(StepLog(step, "final_answer", response.text, thought=response.reasoning))
                break
            messages.append(self.llm.build_assistant_message(response))
            executed = []
            for i, call in enumerate(response.tool_calls):
                with self.trace.span(f"execute_tool {call.name}", "tool", **{"gen_ai.operation.name": "execute_tool",
                                     "gen_ai.tool.name": call.name, "gen_ai.tool.call.id": call.id,
                                     "mcp.server": self.registry.server_of(call.name)}) as tspan:
                    meta = {"traceparent": f"00-{self.trace.trace_id}-{tspan.span_id}-01",
                            "retrieval_version": self.retrieval_version}
                    output = self.registry.execute(call.name, call.input, meta=meta)
                    before = len(evidence.items)
                    rendered = render(call.name, output, evidence)
                    tspan.set(**{"tool.arguments": call.input, "tool.error": output.get("error"),
                                 "tool.new_sources": len(evidence.items) - before, "tool.result_chars": len(rendered)})
                tool_calls.append({"name": call.name, "input": call.input, "error": output.get("error"),
                                   "result_chars": len(rendered), "sources": list(range(before + 1, len(evidence.items) + 1))})
                steps.append(StepLog(step, "tool_call", rendered[:2000], tool_name=call.name, tool_input=call.input,
                                     thought=thought if i == 0 else "", observation={"rendered": rendered[:2000],
                                                                                    "error": output.get("error")}))
                executed.append((call, {"_rendered": rendered}))
            messages.extend(self.llm.build_tool_results_message(executed))
            step += 1
        return {"final": final, "evidence": evidence, "steps": steps, "turns": turns, "tool_calls": tool_calls,
                "cost_usd": total_cost, "stopped_reason": stopped}


def _composition(system, schemas, messages):
    """Characters in the next request by origin -- used to attribute each call's input tokens to
    generation (prompt, question, model turns) versus retrieval / tool results (cost by stage)."""
    out = {"prompt": len(system) + len(json.dumps(schemas)), "question": 0, "model": 0, "retrieval": 0, "tools": 0}
    pending = {}
    for m in messages:
        if m["role"] == "user":
            out["question"] += len(m["content"])
        elif m["role"] == "assistant":
            out["model"] += len(m.get("content") or "") + len(json.dumps(m.get("tool_calls") or []))
            for c in m.get("tool_calls") or []:
                pending[c["id"]] = c["function"]["name"]
        elif m["role"] == "tool":
            stage = "retrieval" if pending.get(m["tool_call_id"]) == "search_clauses" else "tools"
            out[stage] += len(m["content"])
    return out


def cited_numbers(text, n_sources):
    cited, invalid = [], []
    for tag in CITATION_RE.findall((text or "").replace(_ZWSP, "")):
        n = int(tag)
        if 1 <= n <= n_sources:
            if n not in cited:
                cited.append(n)
        else:
            invalid.append(f"[S{tag}]")
    return cited, invalid


def normalize_citations(text):
    return CITATION_RE.sub(lambda m: f"[S{m.group(1)}]", (text or "").replace(_ZWSP, ""))


def elapsed_ms(t0):
    return round((time.perf_counter() - t0) * 1000, 1)
