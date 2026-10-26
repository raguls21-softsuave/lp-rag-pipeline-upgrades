# Trajectory eval -- the integrated agent (Week 8 method, re-run on the integrated system)

Per case, from the recorded tool calls of real runs (no extra model calls):

- **tool choice ok**: every tool the task needs was called (e.g. resolve_amendment_chain for a clause on an amended
  account, resolve_defined_term for an Affiliate question; `expected_tools` in cases.json)
- **chain before quote**: every MSA / amendment clause the answer cites was put through resolve_amendment_chain first
- **trajectory ok** = both; **outcome ok** = the case passed (assertions + judge)

| Run | n | Tool-choice accuracy | Chain before quote | Outcome ok | Trajectory ok | Outcome minus trajectory | Lucky (right answer, wrong path) | Right path, wrong answer |
|---|---|---|---|---|---|---|---|---|
| Agent, before (v1/r1) | 39 | 37/39 (95%) | 37/39 (95%) | 29/39 (74%) | 35/39 (90%) | -15.4 pp | 2 | 8 |
| Agent, v2/r3 + resolver fixes -- REJECTED | 39 | 39/39 (100%) | 38/39 (97%) | 26/39 (67%) | 38/39 (97%) | -30.8 pp | 0 | 12 |
| Agent, shipped: v1/r3 + tool and resolver fixes, temp 0 | 39 | 37/39 (95%) | 37/39 (95%) | 33/39 (85%) | 35/39 (90%) | -5.1 pp | 3 | 5 |

The gap is reported as it is. A negative gap means more cases took the right PATH than got the right ANSWER:
on this system the path is mostly right, and the failures are in what the model does with correct tool results
(OCR text, a false tool warning, reasoning) -- the opposite of Week 8, where right answers came from wrong paths.

**Agent, before (v1/r1)**
- lucky: lol_unlimited_C024, def_losses_C009
- right path, wrong answer: lol_amended_C034, lol_amended_C047, ind_notice_C011, sow_no_override_C037, chain_full_C020, chain_full_C034, chain_full_C059, oos_ambiguous_kilnsey
- tools the task needed but the agent skipped: {'resolve_defined_term': 2}

**Agent, v2/r3 + resolver fixes -- REJECTED**
- lucky: none
- right path, wrong answer: lol_amended_C037, lol_amended_C060, lol_unlimited_C024, term_amended_C017, ind_affiliates_C003, ind_customer_C014, sow_override_C023, sow_no_override_C037, chain_full_C020, chain_full_C034, chain_full_C059, oos_unknown_party
- tools the task needed but the agent skipped: none

**Agent, shipped: v1/r3 + tool and resolver fixes, temp 0**
- lucky: def_affiliate_C008, def_losses_C009, advice_term_C027
- right path, wrong answer: lol_unlimited_C024, ind_customer_C014, def_affiliates_list_C013, sow_override_C023, chain_full_C059
- tools the task needed but the agent skipped: {'lookup_counterparty': 1, 'resolve_defined_term': 1}

