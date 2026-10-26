from domain.playbook_data import FIXED_CLAUSE_CHECKLIST, PLAYBOOK
from reviewers.fixed_reviewer import FixedReviewer
from tools.contract_tools import DraftRedlineTool, FlagMissingClauseTool, GetPlaybookClauseTool

from tests.fakes import FakeLLMClient, final_answer_response


def _reviewer(statuses: list[str]) -> tuple[FixedReviewer, FakeLLMClient]:
    llm = FakeLLMClient([final_answer_response(s) for s in statuses])
    reviewer = FixedReviewer(
        llm=llm,
        checklist=FIXED_CLAUSE_CHECKLIST,
        playbook_lookup=GetPlaybookClauseTool(PLAYBOOK),
        redline_drafter=DraftRedlineTool(),
        missing_flagger=FlagMissingClauseTool(),
    )
    return reviewer, llm


def test_runs_exactly_one_llm_check_per_checklist_entry_every_time():
    """Constant step count regardless of content -- the whole Week 7 contrast."""
    reviewer, llm = _reviewer(["STATUS: STANDARD | CLAUSE_TEXT: x"] * len(FIXED_CLAUSE_CHECKLIST))
    result = reviewer.run("clean", "irrelevant text -- the fixed reviewer doesn't branch on content")
    assert llm.call_count == len(FIXED_CLAUSE_CHECKLIST)
    assert result.tool_call_sequence == ["get_playbook_clause"] * len(FIXED_CLAUSE_CHECKLIST)


def test_non_standard_check_produces_a_recorded_redline():
    statuses = ["STATUS: STANDARD | CLAUSE_TEXT: x"] * len(FIXED_CLAUSE_CHECKLIST)
    statuses[0] = "STATUS: NON_STANDARD | CLAUSE_TEXT: liability is unlimited"  # liability_cap
    reviewer, _ = _reviewer(statuses)
    result = reviewer.run("bad_liability", "irrelevant text")

    assert len(result.redlines) == 1
    assert "liability is unlimited" in result.redlines[0]
    assert result.tool_call_sequence.count("draft_redline") == 1
    # verification before action holds by construction on the fixed path
    assert result.tool_call_sequence.index("get_playbook_clause") < result.tool_call_sequence.index("draft_redline")


def test_not_present_check_flags_a_missing_clause_and_summarises():
    statuses = ["STATUS: STANDARD | CLAUSE_TEXT: x"] * len(FIXED_CLAUSE_CHECKLIST)
    statuses[-1] = 'STATUS: NOT_PRESENT | CLAUSE_TEXT: ""'  # confidentiality
    reviewer, _ = _reviewer(statuses)
    result = reviewer.run("missing_conf", "irrelevant text")

    assert len(result.missing_clauses) == 1
    assert "confidentiality" in result.missing_clauses[0]
    assert "confidentiality" in result.final_answer and "Missing" in result.final_answer
