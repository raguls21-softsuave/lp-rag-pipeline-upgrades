# Week 11 -- support drill

Complaint, exactly as given to the finder: **"a lawyer said it cited the wrong clause on termination, maybe Thursday."**
No trace id, no contract id, no timestamp.

## Result

| Drill | Time to find | Slice that found it | Candidates after each step | Correct |
|---|---|---|---|---|
| 1 (log schema v1) | **00:44** | **time** (`--day Thu`) + answer text `terminat*`, then a resolver check per hit | 35, then 25 cite 13.2/13.3/nothing, then 1 | yes (sealed receipt) |
| 2 (log schema v2, bonus) | **00:21** | **time** (`--day Wed`) + answer text `terminat*` + **`--superseded`** | 1 | yes (sealed receipt) |

Both under 5 minutes. The field that closed the gap: **`citation_status` / `superseded_citation`** (log schema v2), see below.

Raw entries: `logs/drills.jsonl`. Found trace: [trace.json](trace.json).

## Who did what -- read this before quoting the times

- **Planter:** `observability/plant.py`, run by Claude. It copied a REAL bad answer, chosen at random (SystemRandom) from 7 real failures, re-stamped it to a random time on the target day and a random lawyer, and printed only a sealed receipt (sha256 of id + salt). Nobody saw the planted trace id until the finder submitted it.
- **Finder:** a fresh Claude subagent with no knowledge of what was planted, given only the complaint and the CLI's `--help`. It was forbidden to read `logs/`, results, receipts or the haystack manifest. It could only use the finder CLI and the resolver.
- **Timer:** `observability/drill.py`, a wall clock started by the finder's first command and stopped by its `found` command.
- **Haystack:** 2,224 logged requests over 20 business days. 2,113 are synthetic background traffic from `observability/traffic.py`: correct answers, with tokens, cost and latency sampled from real requests. They are listed as synthetic in `logs/haystack_manifest.json`, never in the records themselves, so the finder could not filter them out. Everything else is real.

**What these times are not.** They are not the graded drill. The brief wants a named squadmate planting and a human finding. A machine finder reads 35 rows in seconds; a person at 3am does not. Treat 00:44 and 00:21 as the floor the tooling allows. The human run uses the same tools:

```
# squadmate (planter):
python -m observability.plant --planter "<name>" --source <a real bad trace id> --day Thu
# you (finder), clock starts now:
python -m observability.drill start --finder "<you>" --timer "<squadmate>" --receipt logs/plant_receipt_3.json
python -m observability.find --text "terminat*" --day Thu --superseded
python -m observability.drill found <trace id> --slice "time + answer text + superseded"
```

| Human drill (to fill in) | Planter | Finder | Time | Slice | Correct |
|---|---|---|---|---|---|
| 3 | | | | | |

## Drill 1, step by step (schema v1: no citation_status)

1. `find --text 'terminat*' --day Thu`: **35** answers mentioned termination on Thursday. Text search over the **answer** is what got this far, because the complaint describes the output. A question-only index would have needed a guess at what the lawyer typed.
2. Every hit cited something that looked plausible. "Wrong" is not a word in the log; it is a fact about the amendment chain. So the finder had to resolve the chain for each of 25 hits by hand (`Knowledge().resolve_chain(account, clause)`).
3. 24 cited the in-force text. The one left had **no parsed citations at all**: it named "clause 13.2 of the MSA" in prose, with no `[S#]` tag. That is how it was found, by elimination.

**The missing log field, named honestly:** a per-answer record of *whether the clause the answer relies on was in force for that account at that time*. That is `citation_status`, computed at write time from the amendment chain. Drill 1 also showed two more problems:

- **A status built from `[S#]` citations alone would have missed this exact answer**, because its clause reference was in the prose. The v2 field reads clause numbers named in the answer text too.
- **`refused` was wrong on that record.** It said `true` because I had equated "uncited" with "refused". There are now two flags, `refused` and `uncited`.
- **A cheating tell:** the planted record's `ts_iso` had a different timezone format from the synthetic ones. Every writer now uses one UTC format.

## Drill 2 (bonus): wire it shut, then beat the time

- **Added:** log schema v2, `citation_status` per cited or named clause, plus `superseded_citation` (1 = relied on a clause a later amendment had replaced, *without* citing that amendment). It is indexed and filterable with `find --superseded`.
- **Backfilled:** every past request (`python -m observability.backfill`). 15 of 2,224 are flagged: the 2 planted answers plus 13 real failures from the eval and probe runs. There are **0** false positives among the 2,113 synthetic correct answers. A first version flagged 139, because it also counted correct answers that cite the replaced MSA text *next to* the amendment (which v2 asks for). That was fixed before drill 2.
- **Second plant** (Wednesday, another random real failure), **second blind finder:** one query, `--day Wed --text 'terminat*' --superseded`, left **1** candidate, confirmed with one resolver call. **00:44 became 00:21.** Without the flag, the same query leaves 34 candidates.

**The one field that closed the gap: `superseded_citation`** (from `citation_status`).
