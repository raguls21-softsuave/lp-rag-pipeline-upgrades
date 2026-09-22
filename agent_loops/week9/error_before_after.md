# Week 9 -- docstring-as-prompt rewrite, before/after transcript

Same injected failing call (`get_playbook_clause(clause_type="indemnity_cap")`), same preceding conversation, in both conditions -- only the tool's own docstring/description and error message differ. This isolates what the rewrite actually changed about the model's next action.

### BEFORE (original docstring + generic error)

**Tool description (the prompt):**
> Look up this company's standard/approved language for a given
clause type. ALWAYS call this before flagging any clause as
non-standard -- never rely on general knowledge of what a 'normal'
clause looks like. Valid clause_type values: liability_cap,
indemnification, termination, governing_law, confidentiality.

**Injected failing call:** `get_playbook_clause(clause_type="indemnity_cap")`

**Tool's response:** `{"found": false, "message": "No playbook entry for 'indemnity_cap'. Try search_similar_contracts instead."}`

**Model's next action:**
- Called `get_playbook_clause({'clause_type': 'indemnification'})`

(cost: $0.000101, tokens in/out: 287/96)

---

### AFTER (rewritten docstring-as-prompt + recoverable error)

**Tool description (the prompt):**
> Look up this company's standard/approved clause-type language.
Valid clause_type values, EXACTLY as written (case/spacing normalized
automatically): liability_cap, indemnification, termination,
governing_law, confidentiality -- there are no others. If a
clause_type you try is rejected, the error names the closest real
match; use it, don't guess again. If the clause genuinely isn't one
of these five (e.g. insurance, assignment, force majeure), do not
retry this tool -- call search_similar_contracts instead.

**Injected failing call:** `get_playbook_clause(clause_type="indemnity_cap")`

**Tool's response:** `{"found": false, "error": "'indemnity_cap' is not a recognized clause_type. Valid values: liability_cap, indemnification, termination, governing_law, confidentiality. Closest real match: 'indemnification' -- use that instead, do not retry 'indemnity_cap'."}`

**Model's next action:**
- Final text (no further tool call): Sure thing! To see if the indemnification provision aligns with our standard language, could you please paste the exact wording of the clause you’d like reviewed? Once I have the text, I can compare it to the approved indemnification clause from our playbook.

(cost: $0.000160, tokens in/out: 372/173)