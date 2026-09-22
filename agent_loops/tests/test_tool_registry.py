from domain.playbook_data import PLAYBOOK, PAST_CONTRACTS
from tools.base import ToolRegistry
from tools.contract_tools import GetPlaybookClauseTool, SearchSimilarContractsTool, DraftRedlineTool


def _registry() -> ToolRegistry:
    return ToolRegistry([
        GetPlaybookClauseTool(PLAYBOOK),
        SearchSimilarContractsTool(PAST_CONTRACTS),
        DraftRedlineTool(),
    ])


def test_schemas_include_all_registered_tools():
    names = {s["name"] for s in _registry().schemas()}
    assert names == {"get_playbook_clause", "search_similar_contracts", "draft_redline"}


def test_execute_dispatches_to_the_right_tool():
    result = _registry().execute("get_playbook_clause", {"clause_type": "liability_cap"})
    assert result["found"] is True
    assert "standard_text" in result


def test_execute_unknown_tool_returns_error_not_exception():
    result = _registry().execute("delete_everything", {})
    assert "error" in result
