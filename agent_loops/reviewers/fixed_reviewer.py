"""
The fixed-sequence version of the same task (Week 7 race). No tool
selection happens here -- the checklist is a plain list injected in, and
every clause type is checked, in the same order, every run, regardless of
what's actually in the contract. That's the deliberate contrast with
AgentReviewer: same ContractReviewer interface, same LLM, different
control flow.
"""

from __future__ import annotations
import logging
import time

from domain.models import RunResult, StepLog
from llm.base import LLMClient
from reviewers.base import ContractReviewer
from tools.contract_tools import GetPlaybookClauseTool, DraftRedlineTool

_logger = logging.getLogger(__name__)

CHECK_PROMPT_TEMPLATE = """You are checking ONE clause type in a contract.

Clause type to check: {clause_type}
Standard/approved language for this clause type: {standard_text}

Full contract text:
---
{contract_text}
---

Does the contract contain a clause of this type? If yes, does it match the
standard language above (in substance, not exact wording)?

Respond with exactly one line in this format:
STATUS: <NOT_PRESENT | STANDARD | NON_STANDARD> | CLAUSE_TEXT: <the clause text if present, else "">
"""


class FixedReviewer(ContractReviewer):
    """Always runs the same N checks in the same order -- step count is
    constant regardless of input, unlike AgentReviewer."""

    def __init__(
        self,
        llm: LLMClient,
        checklist: list[str],
        playbook_lookup: GetPlaybookClauseTool,
        redline_drafter: DraftRedlineTool,
    ):
        self._llm = llm
        self._checklist = checklist
        self._playbook_lookup = playbook_lookup
        self._redline_drafter = redline_drafter

    def run(self, contract_id: str, contract_text: str, verbose: bool = False) -> RunResult:
        result = RunResult(contract_id=contract_id)
        start = time.time()
        step_level = logging.INFO if verbose else logging.DEBUG

        for clause_type in self._checklist:
            standard = self._playbook_lookup.execute(clause_type=clause_type)
            prompt = CHECK_PROMPT_TEMPLATE.format(
                clause_type=clause_type,
                standard_text=standard["standard_text"],
                contract_text=contract_text,
            )
            response = self._llm.send(messages=[{"role": "user", "content": prompt}], max_tokens=300)
            result.total_input_tokens += response.usage.input_tokens
            result.total_output_tokens += response.usage.output_tokens
            result.total_cost_usd += self._llm.cost_usd(
                response.usage.input_tokens, response.usage.output_tokens
            )
            result.steps.append(StepLog(len(result.steps) + 1, "check", response.text, tool_name="get_playbook_clause"))
            _logger.log(step_level, "[%s] CHECK %s: %s", contract_id, clause_type, response.text)

            if "NON_STANDARD" in response.text:
                clause_text = (
                    response.text.split("CLAUSE_TEXT:", 1)[-1].strip()
                    if "CLAUSE_TEXT:" in response.text else clause_type
                )
                redline = self._redline_drafter.execute(
                    original_clause=clause_text, standard_reference=standard["standard_text"]
                )
                result.redlines.append(redline["suggestion"])

        result.elapsed_seconds = time.time() - start
        return result
