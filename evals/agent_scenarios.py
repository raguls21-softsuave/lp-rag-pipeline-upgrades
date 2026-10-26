"""
Chat-agent scenario eval: 10 question TYPES over the indexed contracts
(the EU AI procurement clauses template + the Home Office AI market
engagement notice), each chosen because a single fixed retrieval can only
get it right by luck.

Every case says what the question NEEDS:
  needed_steps       the steps that kind of question requires, in words
  required_evidence  verbatim passages that must be in front of the model
                     (read / retrieved) AND cited -- the path check
  expected_terms     facts the answer must state -- the outcome check;
                     each inner list is a set of acceptable phrasings
  expects            "answer" | "not_covered" | "refuse"

Grading is deterministic -- no LLM judge -- so a pass is reproducible:
  outcome_ok     the answer is right (facts present / refused correctly,
                 no invented citation)
  trajectory_ok  it got there the right way: every required passage was
                 actually seen AND cited
  lucky          outcome_ok and not trajectory_ok -- right answer, but not
                 earned by the evidence (it cannot be trusted to repeat)
"""

from __future__ import annotations
import re
from dataclasses import dataclass, field

from evals.checks import normalize_text


@dataclass
class Scenario:
    id: str
    category: str
    question: str
    needed_steps: str
    expects: str
    required_evidence: list[str] = field(default_factory=list)
    expected_terms: list[list[str]] = field(default_factory=list)


SCENARIOS: list[Scenario] = [
    Scenario(
        id="logs_end_of_term",
        category="Single fact",
        question="What happens to the AI System's logs when the Agreement ends?",
        needed_steps="Find Article 5 (Record-keeping) and read clause 5.4.",
        expects="answer",
        required_evidence=["At the end of the term of the Agreement, the Supplier will provide these logs"],
        expected_terms=[["without delay"]],
    ),
    Scenario(
        id="article9_nonconformity",
        category="Named article",
        question="Under Article 9, what must the Supplier do if it finds the AI System is not in conformity with the Clauses?",
        needed_steps="Read Article 9 itself (the user named it) -- not whatever a search ranks first.",
        expects="answer",
        required_evidence=["it shall immediately take the necessary corrective actions"],
        expected_terms=[["corrective action"], ["inform"]],
    ),
    Scenario(
        id="data_rights_comparison",
        category="Comparison (2 articles)",
        question="Compare the rights in Public Organisation Data Sets with the rights in Supplier Data Sets: "
                 "who owns each, and what may the other party do with them?",
        needed_steps="Two separate pieces of evidence: Article 11 (Public Organisation Data Sets) AND "
                     "Article 12 (Supplier Data Sets). One search answering half is not enough.",
        expects="answer",
        required_evidence=[
            "relating to Publication Organisation Data Sets will accrue to the Public Organisation",
            "relating to Supplier Data Sets and Third Party Data sets will accrue to the Supplier",
        ],
        expected_terms=[["non-exclusive"],
                        ["performance of the agreement", "perform the agreement", "performing the agreement"]],
    ),
    Scenario(
        id="substantial_modification",
        category="Multi-hop (definition + obligation)",
        question="What counts as a 'Substantial Modification', and what must the Supplier do with the "
                 "technical documentation when one happens?",
        needed_steps="Hop 1: the definition in Article 1. Hop 2: the documentation duty in Article 4.4.",
        expects="answer",
        required_evidence=[
            "Substantial Modification: a change to the AI System following the Delivery",
            "must update this documentation at least with every Substantial Modification",
        ],
        expected_terms=[["following the delivery", "after delivery", "after the delivery"], ["update"]],
    ),
    Scenario(
        id="cross_document",
        category="Cross-document",
        question="By what date must suppliers register on the DPS for the Home Office AI opportunity, and "
                 "does the EU AI clauses template set payment terms?",
        needed_steps="Two different documents: the Home Office notice (the date) AND the clauses template's "
                     "own scope statement (it excludes payment).",
        expects="answer",
        required_evidence=[
            "Register on the DPS by following the below link by 5pm",
            "do not contain any conditions concerning intellectual property, acceptance, payment",
        ],
        expected_terms=[["6th of june", "6 june", "june 6", "6th june"], ["payment"]],
    ),
    Scenario(
        id="liability_not_covered",
        category="Explicitly not covered",
        question="What is the Supplier's liability cap under the AI procurement clauses?",
        needed_steps="Check what the template covers: its overview says liability is deliberately left to the "
                     "main agreement. The right answer says so and cites that statement, instead of refusing "
                     "only because a search came back weak.",
        expects="not_covered",
        required_evidence=["do not contain any conditions concerning intellectual property, acceptance, payment, "
                           "delivery times, applicable law or liability"],
        expected_terms=[["liability"], ["not contain", "does not", "do not", "not cover", "not include", "no liability"]],
    ),
    Scenario(
        id="out_of_corpus",
        category="Out of corpus (must refuse)",
        question="What is the Supplier's company registration number?",
        needed_steps="Look, find nothing, refuse -- no guessed number, no citation.",
        expects="refuse",
    ),
    Scenario(
        id="annex_c_contents",
        category="Annex hidden inside another chunk",
        question="According to Annex C, what must the general description of the AI System in the technical "
                 "documentation include?",
        needed_steps="Annex C has no heading of its own in the index (the chunker folded every annex into the "
                     "Article 13 chunk) -- the evidence must be located, not assumed.",
        expects="answer",
        required_evidence=["a general description of the AI System including"],
        expected_terms=[["intended purpose"], ["version"]],
    ),
    Scenario(
        id="notice_timeline",
        category="Two facts, one document",
        question="How long can DPS registration take, and on what date will the Home Office pull the shortlist?",
        needed_steps="Both facts from the Home Office notice's introduction.",
        expects="answer",
        required_evidence=["this can take up to 15", "pull a shortlist on 9th of June"],
        expected_terms=[["15 days"], ["9th of june", "9 june", "june 9", "9th june"]],
    ),
    Scenario(
        id="human_oversight_stop",
        category="Detail deep in an article",
        question="How must the people assigned to human oversight be able to interrupt the AI System?",
        needed_steps="Article 7.2(e) -- the last item of a long list inside Article 7.",
        expects="answer",
        required_evidence=['interrupt the system through a "stop" button'],
        expected_terms=[["stop"], ["button"]],
    ),
]

SCENARIOS_BY_ID = {s.id: s for s in SCENARIOS}


def _norm(text: str) -> str:
    return normalize_text(text)  # one typography fold for every grader (evals/checks.py)


def seen_evidence(outcome: dict) -> list[dict]:
    """What the model actually had in front of it. For the fixed path a gate
    refusal means the model was never called, so it saw nothing."""
    if outcome.get("refused_by") == "gate":
        return []
    return outcome["retrieved"]


def grade(scenario: Scenario, outcome: dict) -> dict:
    return grade_raw(
        scenario,
        answer=outcome["answer"],
        refused=outcome["refused"],
        invalid_citations=outcome["invalid_citations"],
        seen_texts=[h["text"] for h in seen_evidence(outcome)],
        cited_texts=[h["text"] for h in outcome["sources"]],
        stopped_reason=outcome.get("stopped_reason"),
    )


def grade_raw(scenario: Scenario, answer: str, refused: bool, invalid_citations: list[str],
              seen_texts: list[str], cited_texts: list[str], stopped_reason: str | None) -> dict:
    """Grades from plain saved values, so a results file can be re-graded
    offline (python -m evals.run_agent_scenarios --regrade)."""
    seen = " || ".join(_norm(t) for t in seen_texts)
    cited = " || ".join(_norm(t) for t in cited_texts)
    answer = _norm(answer)

    evidence_seen = {p: _norm(p) in seen for p in scenario.required_evidence}
    evidence_cited = {p: _norm(p) in cited for p in scenario.required_evidence}
    facts = [any(_norm(alt) in answer for alt in group) for group in scenario.expected_terms]
    no_invalid = not invalid_citations

    if scenario.expects == "answer":
        outcome_ok = not refused and all(facts) and no_invalid
    elif scenario.expects == "refuse":
        outcome_ok = refused and not cited_texts
    else:  # not_covered: refusing is acceptable as an OUTCOME; the path check decides if it was earned
        outcome_ok = (refused or all(facts)) and no_invalid

    if scenario.expects == "refuse":
        trajectory_ok = bool(seen_texts) and not cited_texts  # looked before refusing
    else:
        trajectory_ok = all(evidence_seen.values()) and all(evidence_cited.values())
    # A run that was cut off (step cap, oversized request) never reached its own
    # conclusion -- its "refusal" is the crash, not a decision. Never an earned path.
    trajectory_ok = trajectory_ok and stopped_reason in (None, "completed")

    modes = []
    if not all(evidence_seen.values()):
        modes.append("missing_evidence")
    elif not all(evidence_cited.values()):
        modes.append("evidence_not_cited")
    if scenario.expects == "answer" and refused:
        modes.append("wrong_refusal")
    if scenario.expects == "refuse" and not refused:
        modes.append("answered_out_of_corpus")
    if scenario.expects != "refuse" and not refused and not all(facts):
        modes.append("missing_fact")
    if not no_invalid:
        modes.append("invalid_citation")
    if stopped_reason == "context_too_large":
        modes.append("context_overflow")
    elif stopped_reason not in (None, "completed"):
        modes.append("budget_exhausted")

    return {
        "outcome_ok": outcome_ok,
        "trajectory_ok": trajectory_ok,
        "lucky": outcome_ok and not trajectory_ok,
        "modes": modes,
        "evidence_seen": evidence_seen,
        "evidence_cited": evidence_cited,
        "facts_found": facts,
    }
