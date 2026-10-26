# The 10-minute demo -- four parts, live, to the clock

Setup before the clock starts: `python contract_assistant.py` running. Browser tabs open: **Capstone W12**, **Observability W11**, **RAG Chat**. A terminal is open in `Rag/`.

Numbers below come from `capstone/reports/*.md`. Re-run `python -m capstone.reports.build_reports` the morning of the demo, so they match the latest runs.

## Part 1 -- a real run (2:30)

1. Chat, path **Agent (W12)**, ask: *"Walk me through how the liability cap in the Harrowdene Energy contract has changed since signing."*
2. Show the steps panel:
   - `lookup_counterparty` lists the chain: MSA, SOW, Amendment No. 1, Amendment No. 2.
   - **`resolve_amendment_chain` is the visible tool call.** It returns MSA clause 11.3 marked **SUPERSEDED** and Amendment No. 2 marked **IN FORCE**, with dates.
3. The answer cites `clause 11.3, Amendment No. 2, Harrowdene Energy Inc., effective 2022-08-15, p.1`. Click it: the PDF opens at that page.
4. Defined term: *"Would Thistlecombe Foods' parent company be covered by our IP indemnity as an Affiliate?"* It calls `resolve_defined_term` and gets the **amended** definition for this account (Amendment No. 1: "Controls, is Controlled by, or is under common Control"), not Schedule 1's. Say: *"Same word, different contract, different answer. It went through the tool, not the dictionary."*
5. Referral: *"Is the liability cap in the Saltmarsh Foods contract standard for a deal like this?"* The cap is reported, then: *"Characterising these terms ... is a judgement for Kestrel counsel."* Say: *"That sentence is added by code, the guard, not requested by a prompt. The suite asserts it on every answer."*

## Part 2 -- the failures we found (3:00)

1. **Top mode, M1, superseded clause as operative.** Open trace `419d93a51e95`: the fixed RAG path quoted MSA 11.3 (twelve months of Fees) for Corrivale Energy while Amendment No. 2 (USD 5,000,000) was in force. The citation is accurate and the answer is wrong. Frequency on the fixed path: **5 of the 12 amended-account cap cases** before the fix.
2. **OCR:** Tesseract on our 23 scans gives a **2.6% character error rate** and **13.1% of legally critical tokens misread** (clause numbers, days, amounts, dates). The trace where it hurt: `d5fd469cd92c` (C047). "replaced" OCR'd as "seplaced" broke the parser, and the agent stated the MSA's cap and attributed it to Amendment No. 2.
3. **The modes integration created:**
   - **M4:** a false warning from our own MCP tool became a fabricated "undocumented amendment" (`9b228a06b26d`).
   - **M5:** "Kilnsey" matches six accounts and the agent picked one silently (`69f4ea85dac0`).
4. **The other two weaknesses written down before anyone asked** (`capstone/docs/WEAKNESSES.md`, dated):
   - defined terms and ambiguity are prompt rules, not code;
   - the fixed path misses clauses on paraphrase and then says the clause does not exist.

## Part 3 -- a number that moved (2:30)

- **Superseded-clause citation rate on the 12 amended accounts (fixed path): 5/12 (42%) before, 3/12 (25%) after** the Week 11 fix (retrieval r3 + prompt f3), n = 12. On the full 41-case suite, 26/41 became 30/41.
- The agent path resolves the chain through the tool and was **0/12** before any fix. **Shipped agent: 33/39 (85%)**, up from 29/39, with the tool and resolver fixes and temperature 0. Its trajectory gap narrowed from -15.4 to -5.1 points.
- **Judge agreement on the integrated system's outputs: 88.5%** (Qwen, n = 26 hand labels written before the judge ran). gpt-oss-20b got 84.6% and was not used.
- **One sentence on what the suite does not measure:** *"Real executed contracts: every account here comes from one template, so the suite says nothing about clause numbering, structure or wording we have not generated."*

- **The number that went the wrong way, and why we did not ship it:** agent prompt v2 fixed the three cases it was written for and broke seven others (26/39 vs 29/39). Say: *"We rejected our own fix because the full suite said so. The agent ships v1."*

## Part 4 -- what's next (2:00)

1. **The eval case that now guards the failure:** `week11/eval_case_termination_get_out.json`. It went RED on f1/r1 and GREEN on f3/r3, and it runs inside the full suite every time. Show `week11/fix.md`: the first two fix attempts each broke another case (an indemnity answer, then a Schedule 1 date), and the full-suite diff caught both.
2. **Cost per contract question:** agent **$0.000554** (3,969 tokens), fixed path $0.000209. The code router (`path=auto`) is **9% cheaper at +1 case**, measured on the same suite answers.
3. **What breaks first if the whole sales org gets it: Groq's daily token cap.**
   - 10x is about 4.2M tokens/day against 200k, 21x over. It already binds at about 50 agent questions/day.
   - The cost at 10x is $0.59/day, so money is not the problem.
   - The second break is privilege. Sales users must get the `kestrel-sales-pilot` token, which never receives the playbook.

## Hostile questions -- answers with our numbers

| They ask | You answer |
|---|---|
| Wrong about an indemnity: who is liable, and does the suite cover indemnity? | Kestrel counsel is; the tool is a lookup and says so on every judgement question. Indemnity: **4 cases. Shipped agent 2/4, fixed path 2/4**, reported separately, not averaged. Show the failing trace for `lol_unlimited_C024`: at temperature 0 the agent says the IP indemnity is subject to the cap, missing the clause 11.1 carve-out. That is reproducible, it is weakness #5, and n = 4 is too small to trust; it is the first gap to close. And the f2 fix attempt was blocked precisely because it got an indemnity carve-out wrong. |
| MSA 11.3 says 12 months, Amendment No. 2 says otherwise. Which does it return? How many cases have a live chain? | The in-force amendment, cited with the superseded MSA link. **24 of the 41 cases have a live amendment chain.** Superseded-as-operative: agent 0/12; fixed path 5/12, then 3/12 after the fix. |
| Show "Affiliate" resolved, and the assertion that catches it. | Trace of `def_affiliates_list_C013`: `resolve_defined_term`, then Schedule 1 plus the Annex 1-A list. The assertion is `must_cite: Schedule 1`, and the trajectory check flags a missing `resolve_defined_term`: it caught C003, where the baseline agent invented the definition. |
| Half the contracts are scanned. Error rate? Is it in the taxonomy? | 23 of 154 are scanned. **CER 2.6%, critical tokens misread 13.1%**, measured against the source text. It is mode **M3**, with trace `d5fd469cd92c`. |
| It told a salesperson "this clause is standard". Is that advice? Show the refusal path. | `capstone/guard.py`: code removes the sentence and appends the counsel referral. The suite asserts `no_characterisation` on **every one of the 41 answers**; advice cases score 3/3 on both paths. The guard had a gap ("the standard notice period"), found by the termination probe and fixed. |
