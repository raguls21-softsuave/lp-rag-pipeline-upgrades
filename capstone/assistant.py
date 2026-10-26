"""
ContractAssistant -- the one entry point every caller goes through (CLI, the
web app, the eval suite, the drill tools). One call = one request = one trace:

  question in
    invoke_agent (root span)
      chat openai/gpt-oss-120b          (LLM span per turn: tokens, cached, cost, latency)
      execute_tool resolve_amendment_chain   (client span; its id rides in the MCP _meta traceparent)
        execute_tool resolve_amendment_chain (server span, written by the MCP server, same trace id)
      ...
      guard                             (refusal path, enforced in code)
  answer out, citations expanded by code, one log line written

The request log line (observability/store.py) carries everything the support
drill slices on, the retrieved context ids, the cost split by stage, and --
schema v2 -- the citation_status of every clause the answer cites.
"""

from __future__ import annotations
import re
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

import src  # noqa: F401  (puts agent_loops on sys.path)
from week9.mcp_tool_registry import MCPToolRegistry

from capstone import guard
from capstone.agent import ContractQAAgent, TracedGroqClient, cited_numbers, normalize_citations
from capstone.fixed_path import FixedRAGPath
from capstone.knowledge import Knowledge
from capstone.prompts import PROMPTS, prompt_id
from capstone.text import fold
from observability import store
from observability.classify import input_type
from observability.pricing import PRICES
from observability.redact import redact
from observability.tracing import Trace
from src.core.config import settings

HERE = Path(__file__).resolve().parent
CLIENT_CONFIGS = {"counsel": HERE / "mcp_client_counsel.json", "sales": HERE / "mcp_client_sales.json"}
DOC_URL = "/capstone/doc/{file}#page={page}"

_registries = {}
_reg_lock = threading.Lock()
_knowledge = None


def registry(role):
    """One MCP session per role (its token decides what the server will return)."""
    with _reg_lock:
        if role not in _registries:
            from capstone.runtime import ensure_mcp_server
            ensure_mcp_server()
            _registries[role] = MCPToolRegistry(CLIENT_CONFIGS[role], timeout=90)
        return _registries[role]


def knowledge():
    global _knowledge
    if _knowledge is None:
        _knowledge = Knowledge()
    return _knowledge


def close_all():
    for reg in _registries.values():
        reg.close()
    _registries.clear()


class ContractAssistant:
    def __init__(self, prompt_version="v1", retrieval_version="r3", model=None, log_schema_version=store.LOG_SCHEMA_VERSION,
                 path=None):
        # path: "agent" (Week 7 loop + MCP tools), "fixed" (Week 3-4 RAG pipeline), or "auto" (route_path below);
        # f-prompts imply fixed
        self.path = path or ("fixed" if prompt_version.startswith("f") else "agent")
        self.fixed_prompt = "f4"
        self.prompt_version = prompt_version
        self.retrieval_version = retrieval_version
        self.model = model or settings.MODEL_NAME
        self.log_schema_version = log_schema_version

    def ask(self, question, user="counsel.demo", role="counsel", trace_id=None, session=None, write_log=True, tags=None):
        if self.path == "auto":
            chosen = route_path(question)
            sub = ContractAssistant(prompt_version=self.fixed_prompt if chosen == "fixed" else self.prompt_version,
                                    retrieval_version=self.retrieval_version, model=self.model,
                                    log_schema_version=self.log_schema_version, path=chosen)
            return sub.ask(question, user=user, role=role, trace_id=trace_id, session=session, write_log=write_log,
                           tags=(tags or []) + [f"routed:{chosen}"])
        started_wall = time.time()
        trace = Trace(trace_id)
        llm = TracedGroqClient(self.model)
        with trace.span("invoke_agent contract-assistant", "agent", **{"gen_ai.operation.name": "invoke_agent",
                        "prompt.version": prompt_id(self.prompt_version), "retrieval.version": self.retrieval_version,
                        "user": user, "role": role, "path": self.path}) as root:
            if self.path == "fixed":
                runner = FixedRAGPath(llm, registry(role), PROMPTS[self.prompt_version], trace, knowledge(),
                                      retrieval_version=self.retrieval_version)
            else:
                runner = ContractQAAgent(llm, registry(role), PROMPTS[self.prompt_version], trace,
                                         retrieval_version=self.retrieval_version)
            run = runner.run(question)
            with trace.span("guard", "guard") as gspan:
                raw = fold(normalize_citations(run["final"] or ""))
                answer, fired, referred = guard.apply(question, raw)
                gspan.set(**{"guard.fired": fired, "guard.referred": referred})
        evidence = run["evidence"]
        cited, invalid = cited_numbers(answer, len(evidence.items))
        citations = [self._citation(n, evidence.items[n - 1]) for n in cited]
        account = self._account(evidence, run["tool_calls"])
        usage = {"input_tokens": sum(t["input_tokens"] for t in run["turns"]),
                 "output_tokens": sum(t["output_tokens"] for t in run["turns"]),
                 "cached_tokens": sum(t["cached_tokens"] for t in run["turns"])}
        stages = cost_by_stage(run["turns"], self.model, trace.span_dicts())
        # "refused" = it declined to answer; "uncited" = it answered without a verifiable [S#] tag.
        # Conflating the two (drill 1 found this) logged a real, wrong, uncited answer as a refusal.
        uncited = bool(answer.strip()) and not cited
        refused = not run["final"] or (uncited and bool(_DECLINE.search(answer)))
        record = {
            "trace_id": trace.trace_id, "ts": round(started_wall, 3),
            "ts_iso": datetime.fromtimestamp(started_wall, timezone.utc).isoformat(timespec="seconds"),
            "weekday": datetime.fromtimestamp(started_wall).strftime("%a"),
            "user": user, "role": role, "session": session, "tags": tags or [], "path": self.path,
            "prompt_version": prompt_id(self.prompt_version), "retrieval_version": self.retrieval_version,
            "input_type": input_type(question), "account": account,
            "counterparty": knowledge().accounts.get(account, {}).get("counterparty") if account else None,
            "model": self.model, **usage, "cost_usd": round(run["cost_usd"], 8), "latency_ms": root.duration_ms,
            "refused": refused, "uncited": uncited, "referred_to_counsel": referred, "guard_fired": fired,
            "n_tool_calls": len(run["tool_calls"]), "stopped_reason": run["stopped_reason"],
            "question": redact(question), "answer": redact(answer), "invalid_citations": invalid,
            "cited": [{k: c[k] for k in ("n", "doc_title", "doc_type", "clause", "effective_date", "page", "file", "status")} for c in citations],
            "context_ids": [r.get("chunk_id") or f"{r.get('file')}#{r.get('clause')}" for r in evidence.items],
            "tool_sequence": [c["name"] for c in run["tool_calls"]],
            "tool_calls": [{k: c[k] for k in ("name", "input", "error", "result_chars")} for c in run["tool_calls"]],
            "turns": [{k: t[k] for k in ("step", "input_tokens", "output_tokens", "cached_tokens", "cost_usd", "latency_ms")} for t in run["turns"]],
            "cost_by_stage": stages, "schema_version": self.log_schema_version, "spans": trace.span_dicts(),
        }
        if self.log_schema_version >= 2:
            record["citation_status"] = citation_status(account, citations, started_wall, answer)
        if write_log:
            store.write_request(record)
        return {
            "trace_id": trace.trace_id, "answer": answer, "citations": citations, "invalid_citations": invalid,
            "refused": refused, "uncited": uncited, "referred_to_counsel": referred, "guard_fired": fired, "account": account,
            "counterparty": record["counterparty"], "prompt_version": record["prompt_version"],
            "retrieval_version": self.retrieval_version, "path": self.path, "input_type": record["input_type"], "usage": usage,
            "cost_usd": record["cost_usd"], "cost_by_stage": stages, "latency_ms": root.duration_ms,
            "tool_sequence": record["tool_sequence"], "tool_calls": run["tool_calls"], "stopped_reason": run["stopped_reason"],
            "steps": [_step(s) for s in run["steps"]], "evidence": evidence.items, "context_ids": record["context_ids"],
            "citation_status": record.get("citation_status"), "raw_answer": raw,
        }

    # -----------------------------------------------------------------------------------------
    @staticmethod
    def _citation(n, ref):
        label = ", ".join(x for x in [
            f"clause {ref['clause']}" if ref.get("clause") else None, ref.get("doc_title"),
            ref.get("counterparty"), f"effective {ref['effective_date']}" if ref.get("effective_date") else None,
            f"p.{ref.get('page')}" if ref.get("file") else None] if x)
        return {"n": n, "label": label, "doc_title": ref.get("doc_title"), "doc_type": ref.get("doc_type"),
                "clause": ref.get("clause"), "effective_date": ref.get("effective_date"), "page": ref.get("page"),
                "file": ref.get("file"), "counterparty": ref.get("counterparty"), "status": ref.get("status"),
                "verify_original": ref.get("verify_original", False),
                "link": DOC_URL.format(file=ref["file"], page=ref.get("page") or 1) if ref.get("file") else None}

    @staticmethod
    def _account(evidence, tool_calls):
        for ref in evidence.items:
            if ref.get("counterparty"):
                acct, _ = knowledge().find_account(ref["counterparty"])
                if acct:
                    return acct["account"]
        for call in tool_calls:
            name = call["input"].get("name") or call["input"].get("counterparty")
            if name:
                acct, _ = knowledge().find_account(name)
                if acct:
                    return acct["account"]
        return None


_DECLINE = re.compile(r"(could not|couldn't|cannot|can't|unable to) (find|locate|identify)|do(?:es)? not (contain|specify|state)"
                      r"|not (stated|specified|covered) in|which one do you mean|more than one possible", re.I)
_TEXT_REF = re.compile(r"(?<![A-Za-z])clause\s+(\d{1,2}\.\d{1,2})(?!\d)", re.I)


def route_path(question):
    """The Week 11 cost improvement, as a rule (no model call): questions whose right behaviour is enforced in
    CODE go to the fixed path -- a judgement request (the counsel-referral guard runs on every path) and a
    question that does not name exactly one counterparty (the fixed path stops and asks, with no model call).
    Everything that needs the amendment chain or a defined term goes to the agent."""
    if len(knowledge().accounts_named_in(question)) != 1 or input_type(question) == "advice_request":
        return "fixed"
    return "agent"


def citation_status(account, citations, when, answer=None):
    """Log schema v2: was each clause the answer relies on the operative text for this account
    when the request ran? Decided from the amendment chain at write time, so the drill can filter on it.

    Two sources: the [S#] citations, AND clause numbers named in the answer text. Drill 1 showed
    why the second is needed: the bad answer said "clause 13.2 of the MSA" in prose with no [S#]
    tag, so a status computed from citations alone was empty for exactly the answer we wanted."""
    if not account:
        return []
    replaced = knowledge().superseded_clauses(account)
    today = datetime.fromtimestamp(when).date().isoformat()
    out = []
    cited_clauses = {c.get("clause") for c in citations}
    for m in _TEXT_REF.finditer(answer or ""):
        clause = m.group(1)
        if clause in cited_clauses:
            continue
        cited_clauses.add(clause)
        live = clause in replaced and replaced[clause][1] <= today
        names_amendment = live and replaced[clause][0].lower() in (answer or "").lower()
        out.append({"n": None, "clause": clause, "doc_title": "(named in answer text)", "source": "answer_text",
                    "status": "superseded" if live and not names_amendment else "in_force",
                    "superseded_by": replaced[clause][0] if live and not names_amendment else None})
    lowered = (answer or "").lower()
    for c in citations:
        status = "in_force"
        if c["doc_type"] == "MSA" and c.get("clause") in replaced and replaced[c["clause"]][1] <= today:
            title = replaced[c["clause"]][0]
            disclosed = any(x.get("doc_title") == title for x in citations) or title.lower() in lowered
            # citing the replaced text NEXT TO the amendment that replaced it is the right answer (v2 asks
            # for the whole chain); only relying on it alone is the failure the drill hunts for
            status = "superseded_disclosed" if disclosed else "superseded"
        elif c["doc_type"] not in ("MSA", "AMENDMENT", "SOW"):
            status = "reference"
        out.append({"n": c["n"], "clause": c.get("clause"), "doc_title": c["doc_title"], "status": status,
                    "superseded_by": replaced[c["clause"]][0] if status.startswith("superseded") else None})
    return out


def cost_by_stage(turns, model, spans):
    """Split one request's cost into retrieval / generation / tools.

    Each LLM call's input tokens are attributed to where those tokens came from, in
    proportion to characters: the system prompt + tool schemas, the question and the
    model's own earlier turns are GENERATION; search_clauses results are RETRIEVAL;
    every other tool result (chain, defined terms, counterparty record) is TOOLS.
    Output tokens are all generation. Cached tokens are priced at the cache rate.
    Local work (embedding, Qdrant, MCP server) costs no tokens; its latency is reported.
    """
    p_in, p_cached, p_out = PRICES.get(model, PRICES["openai/gpt-oss-120b"])
    out = {s: {"input_tokens": 0.0, "output_tokens": 0, "cost_usd": 0.0} for s in ("generation", "retrieval", "tools")}
    for t in turns:
        comp = t["composition_chars"] if "composition_chars" in t else None
        if not comp:
            continue
        total = sum(comp.values()) or 1
        blended = ((t["input_tokens"] - t["cached_tokens"]) * p_in + t["cached_tokens"] * p_cached) / max(t["input_tokens"], 1)
        for origin, chars in comp.items():
            stage = origin if origin in ("retrieval", "tools") else "generation"
            share = t["input_tokens"] * chars / total
            out[stage]["input_tokens"] += share
            out[stage]["cost_usd"] += share * blended / 1e6
        out["generation"]["output_tokens"] += t["output_tokens"]
        out["generation"]["cost_usd"] += t["output_tokens"] * p_out / 1e6
    latency = {"llm_ms": sum(s["duration_ms"] or 0 for s in spans if s["kind"] == "llm"),
               "retrieval_ms": sum(s["duration_ms"] or 0 for s in spans if s["kind"] == "tool" and s["attrs"].get("gen_ai.tool.name") == "search_clauses"),
               "tools_ms": sum(s["duration_ms"] or 0 for s in spans if s["kind"] == "tool" and s["attrs"].get("gen_ai.tool.name") != "search_clauses")}
    for stage in out.values():
        stage["input_tokens"] = round(stage["input_tokens"])
        stage["cost_usd"] = round(stage["cost_usd"], 8)
    out["latency"] = latency
    return out


def _step(s):
    return {"step": s.step, "kind": s.kind, "tool_name": s.tool_name, "tool_input": s.tool_input, "thought": s.thought,
            "detail": s.detail if s.kind != "tool_call" else None,
            "observation": (s.observation or {}).get("rendered") if s.kind == "tool_call" else None,
            "error": (s.observation or {}).get("error") if s.observation else None}
