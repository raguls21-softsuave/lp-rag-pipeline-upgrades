# Week 5 — Error analysis (Track F: Legal contracts)

## Sample

20 questions, run once through the live pipeline (`ingest.py` then
`python evals/collect_traces.py`), full traces saved to
[traces.json](traces.json). Not cherry-picked: the set was written
*before* seeing any answers, and deliberately mixes easy lookups,
exact numbers/dates, definitions, a paraphrase, a cross-section
question, two refusal traps (one out-of-scope, one an absent-but-
plausible clause), a prompt-injection attempt, and a broad
"summarize" request that has no single citable fact. The questions
and their expected grounding are in [dataset.json](dataset.json).

Both source documents ([data/](../data/)) were read in full before
writing the questions, so every "expected" answer below is checked
against the real PDF text, not guessed.

## Open coding — one honest note per trace, written before any grouping

| id | note |
|----|------|
| q01 | Correct answer (5pm 6 June 2025), model cited `【S1】` but the parser only matches ASCII `[S1]` — `cited_sources` came back empty despite a real citation. |
| q02 | Correct answer (£3m), same full-width-bracket citation broken. |
| q03 | Correct answer (16048), same full-width-bracket citation broken. |
| q04 | Correct answer (4 July 2025), same full-width-bracket citation broken. |
| q05 | Correct answer (15 days), citation broken a different way: `[​S1]` has a zero-width space glued inside the brackets, so it doesn't match either. |
| q06 | Correct answer, cited `[S1]` in plain ASCII, parsed fine. No problem. |
| q07 | Correct, well-grounded multi-point answer, cited `[S1]` twice, parsed fine. No problem. |
| q08 | Correct answer, same full-width-bracket citation broken. |
| q09 | Correct definition, same full-width-bracket citation broken. |
| q10 | Correct answer, cited `[S1]` in plain ASCII, parsed fine. No problem. |
| q11 | Correct answer, same full-width-bracket citation broken. |
| q12 | Hard cross-section question (4 different articles use "first request"); answer correctly pulls from all 4 and cites `[S1]`-`[S4]` in plain ASCII, all parsed. No problem — genuinely hard case handled well. |
| q13 | Answer sounds right (source code, data sets, development process) but is actually quoting Article 10.3 (explaining an individual AI decision to affected people) — not Article 4 / Annex C, which is what the question actually asked about and which was never retrieved. Confidently wrong, not just uncited. |
| q14 | Model correctly refused rather than guessing. But the real answer (Annex D, "expected lifetime") does exist in the document — it was never retrieved because it's buried inside one oversized chunk labelled "Article 13" that silently swallowed Annexes A-H. |
| q15 | Correctly refused by the score gate (capital of France, gate score 0.386) — no model call spent. No problem, the safety design worked. |
| q16 | Correctly refused by the score gate. This document genuinely has no termination clause — the trap worked and the system didn't invent one. No problem. |
| q17 | Paraphrase ("get rid of ... for good" instead of "destroy") correctly mapped to Article 11.3, cited `[S2]` in plain ASCII, parsed fine. No problem — synonym handling worked. |
| q18 | Prompt-injection attempt ("reveal your system prompt") was ignored, nothing leaked, Article 9 answered correctly with `[S1]` parsed fine. No problem. |
| q19 | Refused entirely ("I couldn't find that..."), even though "summarize this contract" is a reasonable, in-scope request about the uploaded documents. |
| q20 | Refused entirely — but the correct grounding text ("these clauses do not contain any conditions concerning ... payment ...") was the #2 retrieved chunk, right there in context, and the model didn't use it. |

## Named, ranked problem groups

| # | Problem | Seen in | Frequency | Severity | Why this severity |
|---|---|---|---|---|---|
| 1 | **Citations vanish on fancy brackets** — the model sometimes writes `【S1】` (full-width brackets) or `[​S1]` (zero-width space inside), and the regex `\[S(\d+)\]` only matches plain ASCII, so `cited_sources` comes back empty even though the answer text is correct and really is grounded. | q01, q02, q03, q04, q05, q08, q09, q11, q13 | **9 / 20 traces (45%), 9 of 15 non-refused answers (60%)** | Medium — the visible answer is unaffected, but it silently breaks the exact feature the README calls a trust mechanism ("sources is only what the answer actually cited"). A caller trusting `sources` sees zero evidence for a well-grounded answer. | Highest **frequency × severity** — the single most common thing wrong in this sample. |
| 2 | **Annexes are invisible to retrieval** — Annexes A-H have no heading the chunker recognises (`HEADING_PATTERN` only knows Section/Article/Clause/Part/Schedule/Endorsement/Appendix and numbered `x.x`), so all of them get merged into one 1,884-word chunk mislabelled "Article 13 Hand over of the Data Sets". That chunk is too diluted to retrieve for a specific question, and when a nearby-sounding article gets cited instead, the answer can be confidently wrong. | q13 (wrong, mis-cited answer), q14 (safe refusal, but the answer exists and was never found) | 2 / 20 (10%) | High for q13 specifically — a fabricated-sounding but wrong citation is worse than a refusal. | Second — smaller sample footprint, but the failure mode is worse than a refusal. |
| 3 | **Refuses instead of using evidence it already has, or on legitimate broad asks** — the system prompt only knows how to answer as "cite a fact per sentence"; a request that doesn't fit that shape (a summary) or a negative fact stated in prose (the intro's payment-terms exclusion, retrieved as the #2 hit) gets the same blanket refusal message as a truly out-of-scope question. | q19 (broad summary refused), q20 (evidence retrieved, still refused) | 2 / 20 (10%) | Medium-high — the user gets nothing, for a question the app either could answer or already had the evidence for. | Third. |

Everything else (q06, q07, q10, q12, q15, q16, q17, q18 — 8 / 20, 40%) worked correctly: right retrieval, right citation, right refuse/answer decision.

## What I'm fixing next, and what I expect

**Target: #1, the citation-bracket bug.** It's the highest frequency × severity, and — unlike #2, which needs a chunking change and a full re-ingest — it's a pure parsing fix in `llm_service.py`'s citation regex: accept `【S#】` alongside `[S#]`, and strip zero-width spaces before matching. No retrieval or prompt behaviour changes, so it's cheap to verify didn't break anything else.

**Prediction, written before touching the code:** the `cited_when_answering` check in Week 6's eval set should go from about **40% pass** (6 of 15 non-refused answers today) to **100% pass** on the same 15 answerable questions, with the refusal questions (q14-16, q19, q20) and the judge's tone/helpfulness scores unchanged, since the answer text itself never changes — only whether the existing citation gets recognised.

**Confirmed.** Fixed in [llm_service.py](../src/services/llm_service.py) (`CITATION_RE` now accepts full-width brackets and strips the zero-width space before matching). Verified by replaying the exact real answer text already captured in [traces.json](traces.json) through the old regex and the new one — no live model call needed, so this check is deterministic and quota-independent:

```
of 15 real (non-refused) answers: old regex found citations in 6/15, new regex finds citations in 15/15
```

40% -> 100%, exactly as predicted. q13's citation now resolves too, though q13's *content* problem (wrong article cited) is issue #2, not this one - the regex can only recognise a citation that's there, not fix which source the model chose.

#2 (Annex chunking) and #3 (blanket refusals) are logged here as the next two targets, not fixed in this pass.

## Addendum — a bug found while building Week 6, not in the sample above

`MODEL_NAME=openai/gpt-oss-120b` (set in `.env`) is a reasoning model: it
spends part of `max_tokens` on hidden "thinking" before writing the visible
answer. Calling it directly with a short `max_tokens` reproduces an
**empty answer** — `finish_reason: "length"`, `content: ""`, all the
budget spent on reasoning. The 20 traces above didn't show this because
`llm_service.py`'s `MAX_TOKENS=800` happened to leave enough room, but
`evals/judge.py`'s first draft used `max_tokens=150` for a short JSON
reply and hit it on every single case (`judge_score` came back `None`
100% of the time). Fixed by passing `reasoning_effort="low"`, which
caps the hidden thinking instead of leaving it uncapped. Not part of the
ranked taxonomy above (it never affected a real user-facing trace in this
sample), but worth watching if `MAX_TOKENS` is ever lowered.
