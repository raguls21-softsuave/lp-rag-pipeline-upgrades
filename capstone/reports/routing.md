# Routing -- the measured cost-per-request improvement

Replayed on the SAME 39 suite cases from real runs (`after_fixed` for the fixed path, `after_agent_v1`
for the agent), so quality is measured by the suite, not estimated. No new model calls.

| Policy | Routed to fixed | Cases passed | Mean cost / question | Mean tokens / question | Saving |
|---|---|---|---|---|---|
| All agent (baseline) | 0 | 33/39 | $0.000628 | 3662 | 0% |
| A. termination + governing law to fixed -- REJECTED | 7 | 31/39 | $0.000551 | 3159 | 12% |
| B. code router `route_path` -- SHIPPED as path=auto | 5 | 33/39 | $0.000579 | 3357 | 8% |

- **A was rejected:** it saves money but loses cases (the fixed path misses the 13.3 cure-period framing and the
  venue half of a governing-law question). A saving that costs correctness is not a saving.
- **B is a rule, not a model:** a judgement request goes to the fixed path (the counsel-referral guard is code and runs
  on every path), and so does a question that does not name exactly one counterparty (the fixed path stops and asks
  in code, at $0, where the agent silently picked one of six 'Kilnsey' accounts). Everything needing the amendment
  chain or a defined term stays on the agent.
- Honest caveat: B was designed after seeing these per-category results; it needs a held-out set before it is trusted
  beyond this suite. Its justification is structural (code-enforced behaviours), not the fit.

