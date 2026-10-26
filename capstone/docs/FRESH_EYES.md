# Fresh-eyes note

## Run 1 -- 2026-10-09, dry run before the real one

- **Who:** a fresh Claude subagent with no context of the build. It followed `README_CAPSTONE.md` only, and wrote **its own** MCP client (its scratchpad, not this repo) against our server with the `fresh-eyes-reviewer` token.
- **Not the graded run.** The brief's fresh-eyes reviewer is a person from another squad on Thursday; that run goes in the table at the bottom. It was told not to call the paid model (quota exhausted that day), so it did not test `ask` or `eval`.

### What worked first time

- Offline checks: the resolver check on 60 accounts, 26 + 48 tests, all as the README said.
- Its own client connected on the first attempt: initialize and tools/list in about 5 ms, four tools discovered, calls in 70-175 ms.
- The amendment chain for C020 clause 11.3: Amendment No. 2 in force, the MSA text marked superseded.
- The Affiliate definition for C025: the amended definition in force, the Annex 1-A entities listed.
- The **privileged playbook did not come back** to the external token.
- **Personal data was masked** in every result: [NAME], [EMAIL], [PHONE], [IBAN].
- Its own **traceparent was honoured**: a server span under its trace id, with its own span as the parent, `received_traceparent: true`, token `fresh-eyes-reviewer`.

### Where it stumbled, and what we changed

| Stumble (its words, shortened) | Change |
|---|---|
| `check` prints counts but no verdict; is 57/60 a regression? | `check` now prints a header and a `VERDICT`; the README says what to expect and why 57/60 |
| `trace <my trace id>` said "No trace" -- it only reads the assistant's log | `trace` now falls back to the MCP server's spans and shows them as `path: external MCP client` |
| "filtered" and "doesn't exist" look the same from outside | `search_clauses` returns `searched`, which names what the token could see and that the playbook is excluded |
| `governing_law.msa_clause_14_1` was null for Harrowdene (its MSA is a scan) | OCR-tolerant pattern: 59 of 60 now parse; the one left is OCR damage, and the law table still answers |
| The Affiliate definition lost its opening quote mark | quote handling fixed (strip one wrapping pair only) |
| SDK 2.x snake_case fields and "results are JSON text" not documented | README section 3 now gives the argument names, the result format and the field names |
| `find` shows a `!` with no legend; it searches answers too and the README did not say so | `find` prints a legend; README updated |
| `--help` did not list `find`, `eval`, `up`; prompt versions not explained | added to `--help`; README explains version ids |
| The corpus template ties New York-law contracts to the Bank of England base rate | accepted: a template realism flaw in generated data, noted here |

## Run 2 -- the real fresh-eyes reviewer (to fill in on the day)

| Reviewer | Squad | Client they used | Where they stumbled | What we changed |
|---|---|---|---|---|
| | | | | |
