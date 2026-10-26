"""Offline tests for the Week 11-12 code: no model, no MCP server. Needs the capstone index
(python contract_assistant.py setup) for the knowledge-layer tests."""

import json
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import src  # noqa: E402,F401
from capstone import guard  # noqa: E402
from capstone.agent import cited_numbers, normalize_citations  # noqa: E402
from capstone.evals import assertions  # noqa: E402
from observability.redact import redact  # noqa: E402

HAS_INDEX = (ROOT / "capstone" / "index" / "documents.jsonl").exists()
needs_index = pytest.mark.skipif(not HAS_INDEX, reason="run: python contract_assistant.py setup")

LB, RB, DAGGER = chr(0x3010), chr(0x3011), chr(0x2020)


# --- citations -----------------------------------------------------------------------------
def test_every_citation_style_the_model_writes_is_recognised():
    text = f"a [S1] b [ S2 - clause 11.3 of the MSA (effective 2021) ] c {LB}S3{DAGGER}L4{RB} d [S4][S5] e [S12]"
    cited, invalid = cited_numbers(text, 5)
    assert cited == [1, 2, 3, 4, 5] and invalid == ["[S12]"]
    assert "[S2]" in normalize_citations(text) and LB not in normalize_citations(text)


# --- the refusal path ----------------------------------------------------------------------
def test_guard_removes_characterisation_and_refers_to_counsel():
    answer, fired, referred = guard.apply("What is the notice period?",
                                          "Thirty days [S1]. That is the standard notice period for this template.")
    assert fired and referred and "standard" not in answer.lower().replace("characterising", "")
    assert "Thirty days [S1]." in answer


def test_an_advice_question_always_gets_the_referral_even_without_bad_wording():
    answer, fired, referred = guard.apply("Should we accept a 30 day notice period?", "Clause 13.2 says ninety days [S1].")
    assert not fired and referred and "counsel" in answer


def test_the_referral_itself_never_trips_the_assertion():
    assert not guard.CHARACTERISATION.search(guard.REFERRAL)
    assert not guard.CHARACTERISATION.search("The Supplier shall act with reasonable skill and care [S1].")


# --- assertions ----------------------------------------------------------------------------
def _resp(answer, citations, refused=False):
    return {"answer": answer, "citations": citations, "refused": refused, "referred_to_counsel": False,
            "tool_sequence": [], "tool_calls": []}


MSA_113 = {"doc_title": "MSA MSA-2022-1", "doc_type": "MSA", "clause": "11.3", "effective_date": "2022-01-01"}
AMD_113 = {"doc_title": "Amendment No. 2", "doc_type": "AMENDMENT", "clause": "11.3", "effective_date": "2023-01-01"}
CASE = {"expects": "answer", "assert": {"superseded_not_operative": ["11.3"], "expected_terms": ["5,000,000"]}}


def test_quoting_the_executed_msa_alone_is_the_superseded_failure():
    checks = assertions.run(_resp("The cap is 12 months of Fees [S1].", [MSA_113]), CASE)
    assert checks["superseded_not_operative"] is False
    assert assertions.superseded_quoted(_resp("x", [MSA_113]), CASE)


def test_citing_the_superseded_link_next_to_the_amendment_is_correct():
    resp = _resp("The cap is **USD 5,000,000** [S2]; the MSA wording was superseded [S1].", [MSA_113, AMD_113])
    checks = assertions.run(resp, CASE)
    assert checks["superseded_not_operative"] and checks["expected_terms"]  # markdown emphasis does not break wording


# --- PII line ------------------------------------------------------------------------------
def test_redaction_masks_contact_and_bank_details():
    text = "Customer notices: Maya Iyer, maya.iyer@x.example, telephone +44 20 7123 4567. IBAN GB12 HMBK 1234 5678 9012 34."
    out = redact(text)
    for leaked in ("Maya Iyer", "maya.iyer@", "7123 4567", "HMBK 1234"):
        assert leaked not in out


# --- knowledge layer (from the extracted corpus) ------------------------------------------
@needs_index
def test_chain_puts_amendment_2_in_force_for_an_amended_account():
    from capstone.knowledge import Knowledge
    k = Knowledge()
    chain = k.resolve_chain("C007", "liability cap")
    assert chain["clause"] == "11.3" and chain["in_force"]["doc_title"] == "Amendment No. 2"
    # every link is cited: Amendment No. 1 (payment terms) appears as not affecting 11.3
    assert [c["status"] for c in chain["chain"]] == ["superseded", "not_affecting", "in_force"]


@needs_index
def test_ocr_damaged_amendment_still_yields_the_new_cap():
    """C047: OCR read 'replaced' as 'seplaced'; the first resolver lost 'two times (2x)'."""
    from capstone.knowledge import Knowledge
    link = Knowledge().resolve_chain("C047", "11.3")["chain"][-1]
    assert link["status"] == "in_force" and "2x" in link["text"] and link["verify_original"]


@needs_index
def test_a_digital_definition_amendment_raises_no_unreadable_clause_warning():
    """C034: a false warning here became a fabricated 'undocumented amendment' in the answer."""
    from capstone.knowledge import Knowledge
    assert Knowledge().resolve_chain("C034", "11.3")["warnings"] == []


@needs_index
def test_affiliate_definition_follows_the_account_amendment():
    from capstone.knowledge import Knowledge
    term = Knowledge().resolve_term("Affiliate", "C025")
    assert term["chain"][-1]["doc_title"] == "Amendment No. 1" and "common Control" in term["chain"][-1]["text"]


@needs_index
def test_ambiguous_counterparty_is_never_guessed():
    from capstone.knowledge import Knowledge
    k = Knowledge()
    acct, candidates = k.find_account("Kilnsey")
    assert acct is None and len(candidates) == 6 and all(c.startswith("Kilnsey") for c in candidates)
    assert len(k.accounts_named_in("the Kilnsey contract")) > 1
    assert k.lookup_counterparty("Kilnsey")["match"] == "ambiguous"


@needs_index
def test_an_unknown_party_is_not_found_rather_than_ambiguous():
    """oos_unknown_party: the first version listed three unrelated companies as 'close matches'."""
    from capstone.knowledge import Knowledge
    out = Knowledge().lookup_counterparty("Brightline Widgets")
    assert out["match"] == "none" and "candidates" not in out


@needs_index
def test_router_sends_code_enforced_questions_to_the_fixed_path():
    from capstone.assistant import route_path
    assert route_path("Is the cap in the Saltmarsh Foods contract standard?") == "fixed"
    assert route_path("What is the termination notice in the Kilnsey contract?") == "fixed"
    assert route_path("What is the liability cap with Corrivale Energy?") == "agent"


@needs_index
def test_citation_status_flags_a_superseded_clause_named_only_in_prose():
    from capstone.assistant import citation_status
    bad = citation_status("C037", [], time.time(), "Ninety days under clause 13.2 of the MSA.")
    ok = citation_status("C037", [], time.time(), "Thirty days under clause 13.2 as replaced by Amendment No. 1.")
    assert bad[0]["status"] == "superseded" and ok[0]["status"] == "in_force"


# --- log index + finder --------------------------------------------------------------------
def test_finder_searches_answers_by_day_and_superseded_flag(tmp_path, monkeypatch):
    from observability import find, store
    monkeypatch.setattr(store, "LOG_DIR", tmp_path)
    monkeypatch.setattr(store, "REQUESTS", tmp_path / "requests.jsonl")
    monkeypatch.setattr(store, "SERVER_SPANS", tmp_path / "spans.jsonl")
    monkeypatch.setattr(store, "INDEX", tmp_path / "index.db")
    lo, _ = find._day_window("Thu")
    base = {"user": "counsel.amara", "role": "counsel", "prompt_version": "f1-x", "retrieval_version": "r1", "input_type": "other",
            "account": "C037", "counterparty": "X", "model": "m", "input_tokens": 1, "output_tokens": 1, "cached_tokens": 0,
            "cost_usd": 0.0001, "latency_ms": 1, "n_tool_calls": 1, "cited": [], "context_ids": [], "spans": [], "schema_version": 2}
    store.write_request({**base, "trace_id": "a" * 32, "ts": lo + 3600, "question": "notice?", "answer": "terminate on 90 days",
                         "citation_status": [{"status": "superseded"}]})
    store.write_request({**base, "trace_id": "b" * 32, "ts": lo + 7200, "question": "notice?", "answer": "terminate on 30 days",
                         "citation_status": [{"status": "in_force"}]})
    rows, total = find.search(text="terminat*", day="Thu")
    assert total == 2
    rows, total = find.search(text="terminat*", day="Thu", superseded=True)
    assert total == 1 and rows[0]["trace_id"] == "a" * 32


# --- MCP server access policy --------------------------------------------------------------
def test_external_token_cannot_reach_privileged_material():
    tokens = json.loads((ROOT / "capstone" / "mcp_tokens.json").read_text(encoding="utf-8"))["tokens"]
    assert tokens["fresh-eyes-reviewer"]["privileged"] is False and tokens["kestrel-sales-pilot"]["privileged"] is False
    assert tokens["kestrel-counsel-agent"]["privileged"] is True
