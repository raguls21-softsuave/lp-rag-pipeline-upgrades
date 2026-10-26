"""
contract-review -- the capstone's own MCP server (requirement 3: one MCP
server of your own exposing a genuine capability, called live by a client
that isn't yours).

Capabilities (discovered by clients with tools/list, never hard-coded):
  lookup_counterparty       counterparty name / account / MSA number to account + documents
  resolve_amendment_chain   one clause across MSA, SOW and amendments: in force vs superseded
  resolve_defined_term      the Schedule 1 definition in force for an account (not the ordinary meaning)
  search_clauses            counterparty-scoped hybrid clause search

Transport: Streamable HTTP on http://127.0.0.1:8790/mcp, so one server process
owns the index and serves several clients at once (our agent, and another
squad's client on Thursday). stdio would spawn a second copy per client, and
local Qdrant cannot be opened by two processes.

What leaves this process -- the PII/privilege line, decided per caller:
  - every passage is PII-masked (names in notice/signature lines, emails,
    phones, IBANs) before it is returned, whoever the caller is;
  - the fallback playbook is privileged legal advice: only a token with
    "privileged": true (internal counsel) can ever receive it;
  - an external token gets the four tools and nothing else, rate-limited,
    and every call it makes is audited with its token name.

Tracing: the caller puts a W3C traceparent in the request _meta; this server
writes its own span under that trace id, so one trace id covers the agent
hop and the MCP hop. A caller that sends none still gets a span, under a
fresh trace id, so an external client's calls are never invisible.

    python -m capstone.mcp_server            (the single entry point starts it for you)
"""

from __future__ import annotations
import json
import re
import sys
import threading
import time
from collections import deque
from pathlib import Path

RAG_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAG_ROOT))

from mcp.server.mcpserver import Context, MCPServer  # noqa: E402

from capstone.knowledge import Knowledge  # noqa: E402
from capstone.retrieval import ScopedRetriever  # noqa: E402
from observability.redact import redact  # noqa: E402
from observability.store import write_server_span  # noqa: E402
from observability.tracing import Span, new_id  # noqa: E402

from capstone.config import MCP_HOST as HOST, MCP_PATH as PATH, MCP_PORT as PORT  # noqa: E402
TOKENS = json.loads((RAG_ROOT / "capstone" / "mcp_tokens.json").read_text(encoding="utf-8"))["tokens"]
_TRACEPARENT = re.compile(r"^00-([0-9a-f]{32})-([0-9a-f]{16})-[0-9a-f]{2}$")

mcp = MCPServer(name="contract-review")
_knowledge = Knowledge()
_retriever = ScopedRetriever(_knowledge)
_calls = {}
_rate_lock = threading.Lock()


class Denied(Exception):
    pass


def _caller(ctx, tool):
    request = ctx.request_context.request
    header = request.headers.get("authorization", "") if request is not None else ""
    token = header.removeprefix("Bearer ").strip()
    policy = TOKENS.get(token)
    if policy is None:
        raise Denied("Unauthorized: send 'Authorization: Bearer <token>'. This is an access decision -- do not retry without a valid token.")
    if policy["tools"] != ["*"] and tool not in policy["tools"]:
        raise Denied(f"Access denied: token '{token}' may not call {tool}. Tools it may use: {policy['tools']}. Do not retry.")
    with _rate_lock:
        window = _calls.setdefault(token, deque())
        now = time.time()
        while window and now - window[0] > 60:
            window.popleft()
        if len(window) >= policy["max_calls_per_minute"]:
            raise Denied(f"Rate limit: {policy['max_calls_per_minute']} calls per minute for this token. Retry after {60 - (now - window[0]):.0f}s.")
        window.append(now)
    return token, policy


def _trace_context(ctx):
    meta = ctx.request_context.meta or {}
    match = _TRACEPARENT.match(str(meta.get("traceparent", "")))
    if match:
        return match.group(1), match.group(2), meta
    return new_id(32), None, meta


def _clean(value):
    """PII-mask every string in a tool result before it leaves the process."""
    if isinstance(value, str):
        return redact(value)
    if isinstance(value, list):
        return [_clean(v) for v in value]
    if isinstance(value, dict):
        return {k: _clean(v) for k, v in value.items()}
    return value


def _run(tool, ctx, args, fn):
    trace_id, parent, meta = _trace_context(ctx)
    span = Span(trace_id, f"execute_tool {tool}", "mcp_server", parent_id=parent,
                attrs={"gen_ai.operation.name": "execute_tool", "gen_ai.tool.name": tool, "mcp.server": "contract-review",
                       "mcp.transport": "streamable-http", "mcp.arguments": _clean(args)})
    try:
        token, policy = _caller(ctx, tool)
        span.set(**{"mcp.client": policy["client"], "mcp.token": token, "mcp.role": policy["role"]})
        result = _clean(fn(policy, meta))
        passages = sum(len(result.get(k, [])) for k in ("chain", "passages") if isinstance(result.get(k), list))
        span.set(**{"mcp.result.found": result.get("found", True), "mcp.result.passages": passages,
                    "mcp.result.chars": len(json.dumps(result))})
        span.end()
        return result
    except Denied as denial:
        span.set(**{"mcp.denied": True})
        span.end(status="denied")
        return {"found": False, "error": str(denial)}
    except Exception as error:  # a server bug must come back as a tool error, not kill the session
        span.end(error=error)
        return {"found": False, "error": f"contract-review server error: {error}"}
    finally:
        record = span.to_dict()
        record["received_traceparent"] = bool(parent)
        write_server_span(record)


@mcp.tool()
def lookup_counterparty(name: str, ctx: Context):
    """Find a counterparty's account and list every document in its contract chain (MSA, SOWs,
    amendments) in effective-date order, with its governing law. Accepts a counterparty name (fuzzy),
    an account id (e.g. 'C017') or an MSA number. Call this first for any question about a specific
    counterparty. If the name matches more than one account you get the closest names back -- ask or
    retry with one of them; never guess."""
    return _run("lookup_counterparty", ctx, {"name": name}, lambda policy, meta: _knowledge.lookup_counterparty(name))


@mcp.tool()
def resolve_amendment_chain(counterparty: str, clause: str, ctx: Context):
    """Resolve ONE clause for one counterparty across its whole chain -- executed MSA, every SOW and
    every amendment -- and say which text is IN FORCE and which is SUPERSEDED. `clause` is a clause
    number ('11.3') or a topic ('liability cap', 'termination for convenience'). Call this BEFORE
    quoting any clause: the executed MSA is often not the operative text (an Amendment No. 2 replaced
    clause 11.3 on twelve accounts). Every link comes back with its document, effective date and page
    so you can cite the whole chain. Read `warnings`: they report OCR doubts you must pass on."""
    return _run("resolve_amendment_chain", ctx, {"counterparty": counterparty, "clause": clause},
                lambda policy, meta: _knowledge.resolve_chain(counterparty, clause))


@mcp.tool()
def resolve_defined_term(term: str, counterparty: str = "", ctx: Context = None):
    """Return the definition of a capitalised defined term (e.g. 'Affiliate', 'Losses', 'Fees') from
    Schedule 1, as amended for this counterparty if an amendment replaced it, plus the Annex 1-A
    Approved Affiliates list when the term is Affiliate. Use this whenever an answer turns on a
    capitalised word: the defined meaning applies, NOT the ordinary meaning ('Affiliate' here excludes
    parent and sister companies unless an amendment says otherwise)."""
    return _run("resolve_defined_term", ctx, {"term": term, "counterparty": counterparty},
                lambda policy, meta: _knowledge.resolve_term(term, counterparty or None))


@mcp.tool()
def search_clauses(counterparty: str, query: str, top_k: int = 4, ctx: Context = None):
    """Search ONE counterparty's contract documents (plus Schedule 1 and the governing-law table) for
    passages about `query`. Results are numbered passages with document, clause, effective date and
    page. Scoped on purpose: an unscoped search over 60 near-identical MSAs returns another
    customer's clause. Use resolve_amendment_chain, not this, to decide which version of a clause is in
    force."""
    def run(policy, meta):
        acct, candidates = _knowledge.find_account(counterparty)
        if acct is None:
            return {"found": False, "error": f"No single counterparty matches '{counterparty}'.", "closest": candidates}
        version = str(meta.get("retrieval_version") or "r1")
        passages = _retriever.search(acct["account"], query, top_k=max(1, min(int(top_k), 8)),
                                     privileged=policy["privileged"], retrieval_version=version)
        scope = ("this account's documents, Schedule 1 and the governing-law table" +
                 ("" if policy["privileged"] else "; the privileged fallback playbook is EXCLUDED for this token"))
        return {"found": True, "account": acct["account"], "counterparty": acct["counterparty"],
                "retrieval_version": version, "searched": scope, "passages": passages}
    return _run("search_clauses", ctx, {"counterparty": counterparty, "query": query, "top_k": top_k}, run)


def main():
    print(f"contract-review MCP server on http://{HOST}:{PORT}{PATH}", flush=True)
    mcp.run("streamable-http", host=HOST, port=PORT, streamable_http_path=PATH)


if __name__ == "__main__":
    main()
