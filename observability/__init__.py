"""
Week 11 -- per-request observability for the integrated assistant.

One trace per request (trace_id), one span per step (agent turn, LLM call,
tool call, MCP client hop, MCP server handler), each with latency, tokens and
cost. Spans follow the OpenTelemetry GenAI naming (gen_ai.operation.name,
gen_ai.request.model, gen_ai.usage.input_tokens / output_tokens,
gen_ai.tool.name) so the records could be exported to an OTel collector,
Phoenix or LangSmith unchanged; here they go to a local JSONL log plus a
SQLite index that the support-drill tools search.
"""
