"""
Traces and spans.

A Trace is one request: question in, answer out. Every step inside it is a
Span with a parent, a kind, start/end times and attributes. Attribute names
follow the OpenTelemetry GenAI semantic conventions where one exists:

    gen_ai.operation.name    chat | execute_tool | invoke_agent
    gen_ai.request.model     openai/gpt-oss-120b
    gen_ai.usage.input_tokens / gen_ai.usage.output_tokens
    gen_ai.usage.cached_tokens   (Groq prompt-cache hits, billed at half price)
    gen_ai.tool.name         resolve_amendment_chain

The trace id crosses process boundaries explicitly: the agent puts it in the
MCP request's _meta, and the contract-review server writes its own spans
against that same id (see capstone/mcp_server.py). One id, every hop.
"""

from __future__ import annotations
import threading
import time
import uuid
from contextlib import contextmanager


def new_id(length=16):
    return uuid.uuid4().hex[:length]


class Span:
    def __init__(self, trace_id, name, kind, parent_id=None, attrs=None, span_id=None):
        self.trace_id = trace_id
        self.span_id = span_id or new_id(16)
        self.parent_id = parent_id
        self.name = name
        self.kind = kind
        self.attrs = dict(attrs or {})
        self.start = time.time()
        self._t0 = time.perf_counter()
        self.duration_ms = None
        self.status = "ok"
        self.error = None

    def set(self, **attrs):
        self.attrs.update(attrs)
        return self

    def end(self, status="ok", error=None):
        if self.duration_ms is None:
            self.duration_ms = round((time.perf_counter() - self._t0) * 1000, 1)
        if error is not None:
            self.status, self.error = "error", str(error)[:500]
        elif status != "ok":
            self.status = status
        return self

    def to_dict(self):
        return {"trace_id": self.trace_id, "span_id": self.span_id, "parent_id": self.parent_id, "name": self.name,
                "kind": self.kind, "start": round(self.start, 4), "duration_ms": self.duration_ms,
                "status": self.status, "error": self.error, "attrs": self.attrs}


class Trace:
    """Collects the spans of one request. Thread-safe: MCP calls complete on
    the registry's event-loop thread."""

    def __init__(self, trace_id=None, **fields):
        self.trace_id = trace_id or new_id(32)
        self.fields = fields
        self.spans = []
        self._lock = threading.Lock()
        self._stack = []
        self.root = None

    def current_span_id(self):
        return self._stack[-1].span_id if self._stack else None

    def start_span(self, name, kind, parent_id=None, **attrs):
        span = Span(self.trace_id, name, kind, parent_id or self.current_span_id(), attrs)
        with self._lock:
            self.spans.append(span)
        return span

    @contextmanager
    def span(self, name, kind, **attrs):
        span = self.start_span(name, kind, **attrs)
        self._stack.append(span)
        try:
            yield span
        except Exception as error:
            span.end(error=error)
            raise
        finally:
            self._stack.pop()
            span.end()

    def span_dicts(self):
        with self._lock:
            return [s.to_dict() for s in self.spans]
