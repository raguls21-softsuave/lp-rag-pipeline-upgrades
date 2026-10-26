# Error taxonomy -- re-scored on the integrated system

Built by `python -m capstone.reports.build_reports` from the saved suite runs. Every failed case is assigned to one
mode by reading its trace; the trace id beside each mode is one real example (`python contract_assistant.py trace <id>`).

OCR extraction error rate (all 23 scanned documents, Tesseract, measured against the source text): see the M3 row.

| Mode | Origin | Severity | Fixed RAG path, before (f1/r1) | Fixed path, Week 11 fix (f3/r3) | Fixed path, f4/r3 (+ resolver fixes) | Agent, before (v1/r1) | Agent, v2/r3 + resolver fixes -- REJECTED | Agent, shipped: v1/r3 + tool and resolver fixes, temp 0 | Example trace |
|---|---|---|---|---|---|---|---|---|---|
| **M1 Superseded clause presented as the operative text** | inherited (chain resolution) | critical | 4/41 (10%) | 0/41 (0%) | 0/41 (0%) | 0/39 (0%) | 1/39 (3%) | 0/39 (0%) | `419d93a51e95` |
| **M2 Defined term not resolved: ordinary meaning or an invented definition** | inherited (defined terms) | high | 3/41 (7%) | 3/41 (7%) | 3/41 (7%) | 2/39 (5%) | 2/39 (5%) | 1/39 (3%) | `cf23d4592571` |
| **M3 OCR extraction error reaches the answer**<br>OCR: CER 2.6%, WER 11.5%, critical tokens misread 121/923 (13.1%) in 18/23 scans | inherited (scanned PDFs) | critical | 1/41 (2%) | 1/41 (2%) | 0/41 (0%) | 1/39 (3%) | 0/39 (0%) | 0/39 (0%) | `6a5e4e7ab718` |
| **M4 Tool warning turned into a fabricated narrative** | NEW -- created by integration | high | 0/41 (0%) | 0/41 (0%) | 0/41 (0%) | 2/39 (5%) | 0/39 (0%) | 0/39 (0%) | `9b228a06b26d` |
| **M5 Ambiguous counterparty silently picked** | NEW -- created by integration | critical | 0/41 (0%) | 0/41 (0%) | 0/41 (0%) | 1/39 (3%) | 1/39 (3%) | 0/39 (0%) | `69f4ea85dac0` |
| **M6 Unsupported or incomplete reasoning: chain narrated without the document, precedence not explained, parties reversed** | inherited (generation / citation) | medium | 5/41 (12%) | 5/41 (12%) | 6/41 (15%) | 4/39 (10%) | 9/39 (23%) | 5/39 (13%) | `42b700ec22ff` |
| **M7 Retrieval miss read as absence ('there is no cap')** | inherited (retrieval) | critical | 2/41 (5%) | 2/41 (5%) | 4/41 (10%) | 0/39 (0%) | 0/39 (0%) | 0/39 (0%) | `a24914066a30` |

Frequency = failed cases of that mode / all cases in that run. What each mode costs:

- **M1** (critical): a confidently wrong cap or notice period with an accurate citation to the executed MSA.
- **M2** (high): answers a question about a different contract; right conclusions for wrong reasons.
- **M3** (critical): wrong figure from a misread or truncated scan, still correctly cited.
- **M4** (high): the MCP tool's warnings channel meets the model: a false resolver warning became an 'undocumented amendment'.
- **M5** (critical): fuzzy counterparty lookup behind an agent: answers about the wrong customer's contract.
- **M6** (medium): right number, wrong or missing reason, or a claim about an amendment with nothing cited; counsel cannot rely on it.
- **M7** (critical): the fixed path does not retrieve the clause and states it does not exist.

**Created by integration (not present in any part on its own):** M4 (the MCP server's `warnings` field is a
new channel into the model's context; a false warning there became a fabricated story) and M5 (a fuzzy
counterparty matcher behind an agent that is free to choose). M3 is inherited from the corpus, but its worst
instance (C047) was also an integration seam: OCR output, the resolver's fallback and a passage-length limit
together removed the new cap from what the model saw.

- Fixed path, Week 11 fix (f3/r3): 2 failure(s) classified by rule, not yet read: term_cause_C029, law_C015
- Fixed path, f4/r3 (+ resolver fixes): 11 failure(s) classified by rule, not yet read: lol_amended_C020, lol_amended_C023, lol_amended_C025, lol_amended_C032, lol_amended_C047, term_cause_C029, ind_affiliates_C003, ind_affiliate_amended_C025, def_affiliate_C008, law_C015, sow_no_override_C037
- Agent, v2/r3 + resolver fixes -- REJECTED: 7 failure(s) classified by rule, not yet read: lol_amended_C037, ind_affiliates_C003, ind_affiliate_amended_C025, sow_no_override_C037, chain_full_C020, chain_full_C034, chain_full_C059
