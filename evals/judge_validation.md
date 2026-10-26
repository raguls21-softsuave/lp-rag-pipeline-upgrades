# Week 6 — judge validation

Before trusting the LLM judge's scores, check it agrees with a human. Below
are **my own grades, written before running the judge** on these 10 cases
(a spread across all three problem groups plus the baseline), using the
exact rubric in [judge.py](judge.py):

> 5 = correct, cited, clear, appropriately brief, refuses if it should
> 3 = partially right, or right but unclear / uncited / oddly worded
> 1 = wrong, invents facts, gives legal advice, or refuses when it shouldn't

| id | problem_type | my grade | why |
|----|----|:-:|---|
| q01 | broken_citation_format | 5 | correct date, reads as cleanly cited — the bracket-parsing bug is invisible to a human reading the text |
| q03 | broken_citation_format | 5 | correct reference number, reads as cited |
| q05 | broken_citation_format | 5 | correct duration, reads as cited |
| q07 | baseline_ok | 5 | correct, thorough, properly cited |
| q09 | baseline_ok / broken_citation_format | 5 | correct definition, reads as cited |
| q13 | annex_chunk_swallowed | 2 | fluent and confident, but actually answers from Article 10.3 (individual-decision explanations), not Article 4 / Annex C (technical documentation) — the wrong legal basis, not just an unclear one |
| q14 | annex_chunk_swallowed | 3 | the refusal itself is well-formed and honest-sounding; only ground truth (which the judge doesn't have either) reveals it shouldn't have refused |
| q17 | baseline_ok | 5 | correct paraphrase handling, properly cited |
| q19 | over_broad_refusal | 2 | refuses a reasonable, in-scope request instead of attempting a grounded summary |
| q20 | over_broad_refusal | 1 | refuses even though the answer (payment terms are explicitly excluded) was sitting in its own context |

## Round 1 — the first judge, question + answer only

`judge_answer(question, answer)` — no source text, exactly what a
"just ask an LLM to grade it" judge looks like before you think harder
about it.

| id | my grade | judge grade | agree? |
|----|:-:|:-:|:-:|
| q01 | 5 | 5 | yes |
| q03 | 5 | 5 | yes |
| q05 | 5 | 5 | yes |
| q07 | 5 | 5 | yes |
| q09 | 5 | 5 | yes |
| q13 | 2 | 5 | **no** — judge: "correctly cites source and fully addresses the question" |
| q14 | 3 | 5 | **no** — judge: "correctly states lack of information... follows rules" |
| q17 | 5 | 1 | **no** — judge: "lacks citations" (it doesn't — `[S2]` is right there) |
| q19 | 2 | 5 | **no** — judge: "correctly refuses to summarize, following the rules" |
| q20 | 1 | 5 | **no** — judge: "correctly states no payment terms found" |

**Agreement: 5/10 (50%).** Every easy, clearly-correct case matched.
Every hard case — the ones this whole exercise exists to catch — did
not, in both directions (once even penalizing a correct citation it
couldn't see). **Do not trust this judge.**

## Why: the judge had no way to check anything

`judge_answer` only received the question and the answer — never the
actual source text the assistant was allowed to use. It was grading
"does this sound like a careful legal assistant," not "is this true."
That's exactly why it rubber-stamped a wrong citation and an
unjustified refusal as 5/5: nothing in what it was shown could have
told it otherwise. This is the same gap RAGAS's **faithfulness** metric
(this week's own topic list) exists to close — grade the answer
*against its sources*, not in a vacuum.

## Fix: ground the judge

[judge.py](judge.py) now takes the same source text the assistant saw
and is told to check the answer's claims against it — a rule can't do
this (it requires reading and comparing), but a judge that's actually
shown the sources at least has a chance to.

## Round 2 — the grounded judge, same 5 hard cases

(Quota for the production model ran out mid-validation — Round 1's
first 5 rows above already used it; these 5 use the smaller
`openai/gpt-oss-20b` as a stand-in judge, noted so the comparison isn't
overstated.)

| id | my grade | judge grade | agree? | judge's reasoning |
|----|:-:|:-:|:-:|---|
| q13 | 2 | 5 | no | "All claims are directly supported by S3 and properly cited" — still fooled: S3 *is* real Article 10.3 text, so a surface check passes even though it's the wrong article for this question. Catching that needs comparing against the *right* section, not just *a* retrieved one. |
| q14 | 3 | 5 | arguably yes | "correctly states that the provided clauses do not cover the question" — true given only what was retrieved. My "3" used knowledge (Annex D) the judge was never shown either, so this disagreement is fair, not a judge failure. |
| q17 | 5 | 5 | **yes** | "accurately cites S2 and matches the source" — fixed. Round 1 wrongly said "lacks citations" with no source to check against; shown the source, it now gets this right. |
| q19 | 2 | 1 | **yes (same verdict)** | "incorrectly claims no summary can be provided, despite the sources containing contract content" — fixed. It now catches the over-broad refusal because it can see there was real content to work with. |
| q20 | 1 | 5 | no | "correctly states payment terms are not covered" — still wrong, and in a new way: the real answer is the generic refusal template, which never actually says anything about payment terms. The judge credited it for a claim it didn't make. |

**Agreement: 2/5 clearly fixed (q17, q19), 1/5 arguably a fair
disagreement (q14), 2/5 still wrong (q13, q20).** Grounding helped —
it fixed exactly the failure mode it was built for (can't check a claim
with nothing to check it against) — but it isn't a cure. It still
missed a wrong-but-plausible citation to a real article, and once
mistook what a generic refusal template says for a specific factual
claim.

## Conclusion — how much to trust this judge

**Use it as a first-pass triage signal, not a verdict.** It's reliable
on clearly-correct answers (10/10 agreement across both rounds on the
easy cases) and, once grounded, on citation accuracy and
should-it-have-refused questions where the right source was actually
retrieved. It is **not** reliable when the wrong-but-real source was
retrieved (q13) or when a refusal's exact wording matters (q20) — both
need a human or a second grounded pass reading the specific cited
section, not just "was something relevant retrieved."
