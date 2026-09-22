from domain.playbook_data import FIXED_CLAUSE_CHECKLIST
from reviewers.fixed_reviewer import FixedReviewer
from tools.contract_tools import GetPlaybookClauseTool, DraftRedlineTool
from domain.playbook_data import PLAYBOOK

from tests.fakes import FakeLLMClient, final_answer_response


def test_runs_exactly_one_check_per_checklist_entry_every_time():
    """Step count for the fixed reviewer must be constant regardless of
    contract content -- that's the whole point of the Week 7 contrast
    with the agent."""
    responses = [final_answer_response("STATUS: STANDARD | CLAUSE_TEXT: ") for _ in FIXED_CLAUSE_CHECKLIST]
    llm = FakeLLMClient(responses)
    reviewer = FixedReviewer(
        llm=llm,
        checklist=FIXED_CLAUSE_CHECKLIST,
        playbook_lookup=GetPlaybookClauseTool(PLAYBOOK),
        redline_drafter=DraftRedlineTool(),
    )

    result_clean = reviewer.run("clean", "irrelevant text -- fixed reviewer doesn't branch on content")
    assert len(result_clean.steps) == len(FIXED_CLAUSE_CHECKLIST)
    assert llm.call_count == len(FIXED_CLAUSE_CHECKLIST)


def test_non_standard_check_produces_a_redline():
    responses = [final_answer_response("STATUS: STANDARD | CLAUSE_TEXT: ") for _ in FIXED_CLAUSE_CHECKLIST]
    # Make the first checklist entry (liability_cap) come back non-standard.
    responses[0] = final_answer_response(
        "STATUS: NON_STANDARD | CLAUSE_TEXT: liability is unlimited"
    )
    llm = FakeLLMClient(responses)
    reviewer = FixedReviewer(
        llm=llm,
        checklist=FIXED_CLAUSE_CHECKLIST,
        playbook_lookup=GetPlaybookClauseTool(PLAYBOOK),
        redline_drafter=DraftRedlineTool(),
    )

    # FakeLLMClient serves responses in order regardless of prompt content,
    # so the Nth call corresponds to the Nth checklist entry.
    result = reviewer.run("bad_liability", "irrelevant text")

    assert len(result.redlines) == 1
    assert "liability is unlimited" in result.redlines[0]
