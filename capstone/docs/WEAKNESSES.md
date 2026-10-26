# Top 3 known weaknesses -- written down before anyone asked

Dated **2026-10-09**, written after the baseline runs and before any demo or review. (The brief's schedule says Wednesday; this is the real date.)

## 1. A scanned contract can make the system wrong *with a correct-looking citation*

Tesseract misreads **13.1% of the legally critical tokens** (clause numbers, day counts, amounts, dates) across the 23 scanned documents, with a mean character error rate of 2.6%. In C047 an OCR typo broke the amendment parser, and the agent cited "clause 11.3 of Amendment No. 2" while stating the *MSA's* cap. The resolver fix closes that path, but the general risk stays. A misread amount inside a correctly located clause passes every structural check.

- **Mitigation in place:** passages from low-confidence scans (Tesseract < 88) carry "verify the original", and citations link to the page.
- **Not in place:** a second OCR engine or a human verification queue for scanned amendments.

## 2. Two of the agent's most important behaviours are prompt rules, not code

- **"Resolve defined terms through the tool."** In the baseline the agent invented the Affiliate definition (C003), with the right conclusion for the wrong reason.
- **"Never pick between similar counterparty names."** The agent silently picked one of six "Kilnsey" accounts.

Prompt v2 made both of them rules, and it was then **rejected**, because its rules broke seven other cases (see week11/fix.md, postscript). So in the shipped v1 neither is enforced at all. The one structural improvement that shipped is the tool: `lookup_counterparty` now says `match: ambiguous` or `match: none` explicitly. The counsel referral, by contrast, is enforced in code (the guard). The trajectory eval measures these two but does not prevent them. The code fix: refuse to return an answer that cites a capitalised Schedule 1 term without a `resolve_defined_term` call, and make `lookup_counterparty` ambiguity a hard stop.

## 3. The fixed RAG path misses clauses on paraphrase, and then says the clause does not exist

"How much can Harrowdene recover from us at most?" does not retrieve clause 11.3 (C020, C032). The fixed path answers that there is no cap and even computes a "maximum recoverable" figure. Retrieval misses on an amended clause become confident wrong answers, and the groundedness judge cannot see them (it scored C020 at 5/5; only the suite's `must_cite` assertion catches it).

The fixed path is 4.3x cheaper than the agent, so routing clause lookups to it saves money. This weakness is what that saving costs, and it is why routing is limited to the question types where the suite shows the fixed path holds up (`capstone/reports/routing.md`).

## Addendum, 2026-10-10 (after the after-runs, still before review)

**4. Single runs at an unpinned temperature cannot separate a 2-case change from noise.** Until the temperature-0 verification run completes, "f4 is worse than f3" and "v2 is worse than v1" rest on one run each. The v2 verdict is solid anyway, because its failures were read one by one and each traces to a specific new rule. The f4 verdict is not, so f3 stays shipped.

**5. The agent misses the clause 11.1 indemnity carve-out on `lol_unlimited_C024`, reproducibly.** At temperature 0 (`after_agent_v1`) it says the IP indemnity is subject to the USD 5,000,000 cap; clause 11.1 says it is not. The v1 baseline passed this case at the default temperature, so that pass was luck. This is the hostile question ("wrong about an indemnity") answered with our own trace. **Indemnity is 2/4 on the shipped agent.** The fix that worked on the fixed path (f3's "exclusions such as 11.1 still apply") was never ported to the agent, because v2 bundled it with rules that broke other cases.
