from domain.playbook_data import PLAYBOOK
from tools.contract_tools import (
    GetPlaybookClauseTool,
    DraftRedlineTool,
    ListRequiredClauseTypesTool,
    FlagMissingClauseTool,
)


def test_get_playbook_clause_found():
    tool = GetPlaybookClauseTool(PLAYBOOK)
    result = tool.execute(clause_type="liability_cap")
    assert result["found"] is True
    assert result["standard_text"] == PLAYBOOK["liability_cap"]["standard_text"]


def test_get_playbook_clause_not_found_suggests_fallback():
    tool = GetPlaybookClauseTool(PLAYBOOK)
    result = tool.execute(clause_type="force_majeure")
    assert result["found"] is False
    assert "search_similar_contracts" in result["message"]


def test_get_playbook_clause_normalizes_spacing_and_case():
    tool = GetPlaybookClauseTool(PLAYBOOK)
    result = tool.execute(clause_type="Liability Cap")
    assert result["found"] is True


def test_draft_redline_suggestion_is_marked_suggestion_only():
    tool = DraftRedlineTool()
    result = tool.execute(original_clause="bad text", standard_reference="good text")
    assert "suggestion only" in result["suggestion"].lower()
    assert "bad text" in result["suggestion"]
    assert "good text" in result["suggestion"]


def test_list_required_clause_types_covers_the_whole_playbook():
    tool = ListRequiredClauseTypesTool(PLAYBOOK)
    result = tool.execute()
    listed = {entry["clause_type"] for entry in result["required_clause_types"]}
    assert listed == set(PLAYBOOK.keys())


def test_list_required_clause_types_takes_no_arguments():
    tool = ListRequiredClauseTypesTool(PLAYBOOK)
    assert tool.schema["input_schema"]["properties"] == {}


def test_flag_missing_clause_names_the_clause_type_and_note():
    tool = FlagMissingClauseTool()
    result = tool.execute(clause_type="confidentiality", note="no NDA language anywhere")
    assert "confidentiality" in result["missing_clause_flagged"]
    assert "no NDA language anywhere" in result["missing_clause_flagged"]
    assert "ADDED" in result["missing_clause_flagged"]
