"""
Contract Review Assistant -- the single entry point (Week 12 capstone).

One command runs the whole integrated system end to end:

    python contract_assistant.py

  1. builds the corpus and the index if they are missing (OCR included, ~3 min once)
  2. starts the contract-review MCP server (Streamable HTTP, 127.0.0.1:8790/mcp)
  3. serves the web app on http://127.0.0.1:8000 (chat + every week's tab)

Everything else is a subcommand of the same file:

    python contract_assistant.py ask "What is the liability cap with Corrivale Energy?"
    python contract_assistant.py ask "..." --path fixed --prompt f1 --retrieval r1     (the Week 3-4 pipeline, baseline)
    python contract_assistant.py eval --label mine --prompt v1 --retrieval r3          (the suite, against this system)
    python contract_assistant.py find --text "terminat*" --day Thu                     (the support drill)
    python contract_assistant.py trace <trace id>                                      (one request, every hop)
    python contract_assistant.py check                                                 (offline resolver check, no model)
    python contract_assistant.py setup [--rebuild]
    python contract_assistant.py mcp                                                   (only the MCP server, foreground)

Needs: Python 3.11+, `pip install -r requirements.txt`, Tesseract OCR on PATH (or in
C:\\Program Files\\Tesseract-OCR), and GROQ_API_KEY in .env.
"""

from __future__ import annotations
import argparse
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))


def _ready():
    return (ROOT / "data_capstone" / "manifest.json").exists() and (ROOT / "capstone" / "index" / "documents.jsonl").exists() \
        and (ROOT / ".qdrant_capstone").exists()


def setup(rebuild=False):
    from capstone.runtime import port_open
    if _ready() and not rebuild:
        print("corpus and index present")
        return
    if port_open():
        raise SystemExit("The MCP server is running and holds the index open; stop it before rebuilding.")
    tesseract = shutil.which("tesseract") or Path(r"C:\Program Files\Tesseract-OCR\tesseract.exe")
    if not Path(str(tesseract)).exists():
        raise SystemExit("Tesseract OCR is needed for the scanned contracts: https://github.com/UB-Mannheim/tesseract/wiki")
    from capstone.corpus import build_corpus
    from capstone import ingest
    build_corpus.main()
    ingest.main()


def ask(args):
    from capstone.assistant import ContractAssistant, close_all
    assistant = ContractAssistant(prompt_version=args.prompt or ("f4" if args.path == "fixed" else "v1"),
                                  retrieval_version=args.retrieval, path=args.path)
    try:
        r = assistant.ask(args.question, user=args.user, role=args.role)
    finally:
        close_all()
    print(f"\n{r['answer']}\n")
    for c in r["citations"]:
        flag = " (scanned: verify the original)" if c["verify_original"] else ""
        print(f"  [S{c['n']}] {c['label']}{flag}")
    print(f"\ntrace {r['trace_id']}  path {r['path']}  prompt {r['prompt_version']}  retrieval {r['retrieval_version']}")
    print(f"tools {r['tool_sequence']}")
    print(f"tokens {r['usage']}  cost ${r['cost_usd']:.6f}  latency {r['latency_ms']:.0f} ms")


def serve(port):
    import uvicorn
    from capstone.runtime import ensure_mcp_server
    print("contract-review MCP server:", ensure_mcp_server())
    print(f"web app: http://127.0.0.1:{port}")
    uvicorn.run("app:app", host="127.0.0.1", port=port)


def main():
    p = argparse.ArgumentParser(description="Contract Review Assistant -- single entry point")
    sub = p.add_subparsers(dest="cmd")
    a = sub.add_parser("ask")
    a.add_argument("question")
    a.add_argument("--path", choices=["agent", "fixed"], default="agent")
    a.add_argument("--prompt", default=None, help="v1 / v2 (agent), f1 .. f4 (fixed)")
    a.add_argument("--retrieval", default="r3")
    a.add_argument("--role", choices=["counsel", "sales"], default="counsel")
    a.add_argument("--user", default="counsel.cli")
    s = sub.add_parser("setup")
    s.add_argument("--rebuild", action="store_true")
    sub.add_parser("check")
    sub.add_parser("mcp")
    t = sub.add_parser("trace")
    t.add_argument("trace_id")
    sub.add_parser("eval", help="the eval suite (own options: eval --help)")
    sub.add_parser("find", help="the support-drill finder over the request log (own options: find --help)")
    up = sub.add_parser("up", help="the default: setup if needed, MCP server, web app")
    up.add_argument("--port", type=int, default=8000)
    known, rest = p.parse_known_args()

    if known.cmd in (None, "up"):
        setup()
        serve(getattr(known, "port", 8000))
    elif known.cmd == "setup":
        setup(known.rebuild)
    elif known.cmd == "ask":
        setup()
        ask(known)
    elif known.cmd == "check":
        from capstone import resolver_check
        resolver_check.main()
    elif known.cmd == "mcp":
        from capstone import mcp_server
        mcp_server.main()
    elif known.cmd == "trace":
        from observability.find import trace_summary
        from observability.store import get_trace
        record = get_trace(known.trace_id)
        print(json.dumps(trace_summary(record), indent=1) if record else f"no trace {known.trace_id}")


if __name__ == "__main__" and len(sys.argv) > 1 and sys.argv[1] in ("eval", "find"):
    # pass-through subcommands keep their own full argument parsers
    cmd = sys.argv.pop(1)
    if cmd == "eval":
        from capstone.evals.run_suite import main as run
    else:
        from observability.find import main as run
    raise SystemExit(run())
elif __name__ == "__main__":
    main()
