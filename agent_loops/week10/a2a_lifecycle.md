# Week 10 bonus -- AgentCard and the A2A task lifecycle

**AgentCard:** `agent_card.json` -- what this orchestrator would advertise at
`/.well-known/agent-card.json`: two skills (answer a contract question with citations,
resolve defined terms), text in / text or JSON out, streaming on, OAuth2 client-credentials
with `contracts:read` and `contracts:amendments:read` scopes.

**A2A task states:** submitted, working, input-required, auth-required, completed, canceled,
rejected, failed.

## The failed case mapped onto the lifecycle

Case `q07` (`failure_case.md`): the defined-terms worker returned HTTP 500 twice.

| Task | What happened | What the state should have been |
|---|---|---|
| defined-terms worker sub-task | 500, retried once, 500 again | **failed** -- an outage; nothing the user can supply fixes it |
| orchestrator task (what we did) | answered from clause evidence only, no disclosure | reported as completed, silently -- wrong |
| orchestrator task (correct) | answer + an explicit "definitions not checked" note | **completed** with a partial artifact that states the gap; or **failed** if the answer depends on the definition |

**Why not input-required here:** input-required is for an ambiguity the *requester* can resolve.
A 500 is not one. The contract-domain case that should pause at **input-required** is a
version question: "Is clause 12 of MSA-2021-0142 in force?" asked about a date before
2023-06-01. Clause 12 exists only through Amendment 2, so the agent should ask "which
date governs: before or after Amendment 2 (2023-06-01)?" instead of guessing.

## What A2A buys over a plain REST call to the worker

A REST call gives one synchronous request and a status code; A2A gives a discoverable contract
(the AgentCard: skills, modes, auth) plus a shared task lifecycle, so a long or ambiguous job can
stream progress, pause at input-required, and end in an explicit failed or completed state that
the caller can act on instead of guessing from an HTTP 500.
