# Week 11 -- what breaks first at 10x

**The rate limit breaks first: Groq's daily token cap.** 10x today's ~106 questions a day, on the agent path at 3,969 tokens a question, is **4.2M tokens/day against a 200,000 TPD cap, 21x over**. The same traffic costs only **$0.59/day** (1,058 x $0.000554), and the 1,000 requests/day cap (about 3.3 calls a question, so 3,500/day) and the 8,000 TPM cap (peak 24/hour x10 = 4/min x 3,969 = 15.9k TPM) break too.

Where the numbers come from:

- **Traffic:** about 106 questions per business day and a peak of 24 per hour. Both come from the request log's modelled traffic for the four lawyers and two paralegals (`observability/traffic.py`), so they are an assumption about usage, not a measurement of it.
- **Token load and cost:** measured on the 39-case agent suite run (`capstone/evals/results/before_agent.json`).
- **Limits:** this key's own limits, read from Groq's response headers on 2026-10-09 (`x-ratelimit-limit-tokens: 8000`, `x-ratelimit-limit-requests: 1000`), plus the 200K TPD on Groq's rate-limits page.

The uncomfortable part: the daily cap already binds at **1x**. 200,000 / 3,969 is about **50 agent questions/day**, below today's ~106, so the free tier cannot carry the team as it is. Today's eval runs alone hit it; the judge check spent its time in Groq's daily-limit waits.

The plan, cheapest first:

1. Route clause lookups to the fixed path (916 tokens, 4.3x fewer).
2. Trim the 955-token tool-schema and prompt overhead re-sent on every turn.
3. Move to a paid tier. At these volumes the cost is a rounding error; the limit is the constraint.
