"""Offline tests for the chat agent: a scripted fake model, no network, no Qdrant."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import src  # noqa: E402,F401  (puts agent_loops on sys.path)
from langchain_core.language_models.chat_models import BaseChatModel  # noqa: E402
from langchain_core.messages import AIMessage  # noqa: E402
from langchain_core.outputs import ChatGeneration, ChatResult  # noqa: E402

from evals.agent_scenarios import SCENARIOS_BY_ID, grade, grade_raw  # noqa: E402
from src.agent.chat_agent import ChatAgent  # noqa: E402
from src.agent.tools import EvidenceLog, ListSectionsTool, ReadSectionTool, SectionIndex  # noqa: E402

CHUNKS = [
    {"chunk_id": "t.pdf::5", "source": "t.pdf", "heading": "Article 5 Record-keeping", "page": "p.7", "page_start": 7,
     "text": "5.4. The Supplier shall keep the logs. At the end of the term of the Agreement, the Supplier "
             "will provide these logs to the Public Organisation without delay."},
    {"chunk_id": "t.pdf::13", "source": "t.pdf", "heading": "Article 13 Hand over of the Data Sets", "page": "pp.10-19",
     "page_start": 10, "text": "13.1 Hand over.\nAnnex A \u2013 The AI System\nDescribe it.\nAnnex C \u2013 Technical "
                                "documentation\na general description of the AI System including its intended purpose."},
]


class ScriptedChatModel(BaseChatModel):
    """A LangChain chat model that replays scripted AIMessages -- lets the
    real LangGraph graph (model node + ToolNode) run with no network."""
    responses: list

    @property
    def _llm_type(self) -> str:
        return "scripted"

    def bind_tools(self, tools, **kwargs):
        return self

    def _generate(self, messages, stop=None, run_manager=None, **kwargs) -> ChatResult:
        return ChatResult(generations=[ChatGeneration(message=self.responses.pop(0))])


def _tool(name, args, reasoning=""):
    return AIMessage(content="", tool_calls=[{"name": name, "args": args, "id": f"call_{name}_{len(str(args))}"}],
                     additional_kwargs={"reasoning_content": reasoning}, usage_metadata={"input_tokens": 10, "output_tokens": 5, "total_tokens": 15})


def _final(text):
    return AIMessage(content=text, usage_metadata={"input_tokens": 10, "output_tokens": 5, "total_tokens": 15})


def _agent(responses):
    index = SectionIndex(CHUNKS)
    evidence = EvidenceLog()
    return ChatAgent([ListSectionsTool(index), ReadSectionTool(index, evidence)], evidence,
                     chat_model=ScriptedChatModel(responses=list(responses)))


def test_section_index_exposes_annexes_hidden_inside_a_chunk():
    ids = [s["id"] for s in SectionIndex(CHUNKS).sections]
    assert ids == ["Article 5", "Article 13", "Annex A", "Annex C"]
    annex_c = SectionIndex(CHUNKS).find("annex c")
    assert annex_c["text"].startswith("Annex C") and "Annex A" not in annex_c["text"]


def test_agent_records_think_act_observe_and_verifies_citations():
    result = _agent([
        _tool("list_sections", {}, reasoning="I need the table of contents first."),
        _tool("read_section", {"section": "Article 5"}),
        _final("The Supplier provides the logs without delay [S1] [S9]."),
    ]).ask("What happens to the logs at the end of the Agreement?")

    assert result["tool_call_sequence"] == ["list_sections", "read_section"]
    first = result["steps"][0]
    assert first["thought"] == "I need the table of contents first." and "Article 5" in first["observation"]["sections"]
    assert result["steps"][1]["observation"]["new_sources"] == ["[S1] Article 5 Record-keeping (p.7)"]
    assert [h["heading"] for h in result["sources"]] == ["Article 5 Record-keeping"]
    assert result["invalid_citations"] == ["[S9]"]


def test_native_gpt_oss_citation_style_is_recognised():
    """Regression: gpt-oss cites as \u3010S1\u2020L9-L12\u3011; that correct citation was dropped."""
    result = _agent([
        _tool("read_section", {"section": "Article 5"}),
        _final("Logs are provided without delay \u3010S1\u2020L9-L12\u3011."),
    ]).ask("logs?")
    assert [h["heading"] for h in result["sources"]] == ["Article 5 Record-keeping"]
    assert result["retrieved"][0]["page"] == "p.7"


def test_reading_the_same_section_twice_does_not_duplicate_evidence():
    result = _agent([
        _tool("read_section", {"section": "Article 5"}),
        _tool("read_section", {"section": "article 5"}),
        _final("Logs are provided without delay [S1]."),
    ]).ask("logs?")
    assert len(result["retrieved"]) == 1
    assert "Already provided" in result["steps"][1]["observation"]["message"]


def test_scenario_grader_separates_lucky_from_earned():
    scenario = SCENARIOS_BY_ID["logs_end_of_term"]
    earned = {"answer": "Provided without delay [S1].", "refused": False, "invalid_citations": [],
              "retrieved": [CHUNKS[0]], "sources": [CHUNKS[0]]}
    lucky = {**earned, "retrieved": [CHUNKS[1]], "sources": [CHUNKS[1]]}  # right words, wrong evidence
    assert grade(scenario, earned)["trajectory_ok"] and not grade(scenario, earned)["lucky"]
    assert grade(scenario, lucky)["outcome_ok"] and grade(scenario, lucky)["lucky"]
    assert "missing_evidence" in grade(scenario, lucky)["modes"]


def test_typographic_hyphens_do_not_hide_a_correct_fact():
    """Regression: the model wrote 'non\u2011exclusive' (U+2011) and a plain
    'non-exclusive' check marked a correct answer as a missing fact."""
    scenario = SCENARIOS_BY_ID["data_rights_comparison"]
    g = grade_raw(scenario, answer="A non\u2011exclusive right, for performance of the Agreement.", refused=False,
                  invalid_citations=[], seen_texts=[], cited_texts=[], stopped_reason="completed")
    assert g["facts_found"] == [True, True]


def test_refusal_caused_by_a_cut_off_run_is_lucky_not_earned():
    """Regression: an agent that searched until its request overflowed "refused"
    and was graded EARNED -- the refusal was the crash, not a decision."""
    scenario = SCENARIOS_BY_ID["out_of_corpus"]
    g = grade_raw(scenario, answer="I couldn't find that...", refused=True, invalid_citations=[],
                  seen_texts=["some passage"], cited_texts=[], stopped_reason="context_too_large")
    assert g["outcome_ok"] and not g["trajectory_ok"] and g["lucky"]


def test_gate_refusal_counts_as_seeing_nothing():
    scenario = SCENARIOS_BY_ID["liability_not_covered"]
    gate_refusal = {"answer": "I couldn't find that...", "refused": True, "refused_by": "gate",
                    "invalid_citations": [], "retrieved": [CHUNKS[0]], "sources": []}
    g = grade(scenario, gate_refusal)
    assert g["outcome_ok"] and not g["trajectory_ok"] and g["lucky"]
