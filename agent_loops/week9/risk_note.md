# Week 9 -- supply-chain risk note: contract-repository server

Who wrote it: the knowledge team, a different team than the one operating this agent -- code we did not author and cannot fully audit before Thursday's renewal review.
What it can reach: only the synthetic contract-id/effective-date/amendment data it holds in-process (in a real deployment: whatever backing store its own token authenticates against, which could plausibly include every executed contract, not just the ones this agent needs).
What it logs: unknown from our side -- MCP gives the client zero visibility into server-side logging; we only know what WE log about calling it (see handoffs.log pattern from Week 10 for the audit-line approach this argues for).
What a stolen token could do: read every contract this token has repository access to, including ones under NDA that have nothing to do with contract review, since MCP grants tool-level access, not row-level access, by default.
Ship or don't: ship, but scoped -- token limited to lookup/effective-date/amendment-chain only (no write tools exist here, but confirm that holds server-side too), and log every `tools/call` to this server with caller, tool, and contract_id before Thursday, not after.
