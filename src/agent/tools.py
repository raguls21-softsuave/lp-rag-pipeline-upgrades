"""
The chat agent's tools. Each is deliberately small enough to explain in
one sentence:

  list_sections()          -> the table of contents of every indexed document
  read_section(section)    -> the full text of one article / annex / overview
  search_contracts(query)  -> semantic search when no section title matches

All three write what they return into one EvidenceLog, which numbers every
distinct passage [S1], [S2], ... for the whole conversation turn. That log
is also exactly "what the model actually saw" -- the evidence the scenario
eval grades the path against.
"""

from __future__ import annotations
import re
from pathlib import Path

from tools.base import Tool

from src.services.chunk_service import page_label
from src.services.retrieval_service import RetrievalService

_ARTICLE_RE = re.compile(r"^Article\s+(\d+)", re.IGNORECASE)
_ANNEX_RE = re.compile(r"Annex\s+([A-Z])\s+[\u2013\u2014-]\s+([^\n]+)")


class EvidenceLog:
    """Every passage any tool returned during one answer, numbered once."""

    def __init__(self):
        self.items: list[dict] = []
        self._numbers: dict[str, int] = {}

    def add(self, key: str, hit: dict) -> tuple[int, bool]:
        if key in self._numbers:
            return self._numbers[key], False
        self.items.append(hit)
        self._numbers[key] = len(self.items)
        return len(self.items), True

    def render(self, numbers: list[int]) -> str:
        return "\n\n".join(
            f"[S{n}] file: {self.items[n - 1]['source']} | section: {self.items[n - 1]['heading']} | "
            f"{self.items[n - 1]['page']}\n{self.items[n - 1]['text']}"
            for n in numbers
        )

    def label(self, n: int) -> str:
        hit = self.items[n - 1]
        return f"[S{n}] {hit['heading']} ({hit['page']})"


class SectionIndex:
    """Builds a table of contents from the indexed chunks: one entry per
    article / overview chunk, plus one per annex found inside a chunk (the
    heading-based chunker folds the annexes into the Article 13 chunk, so
    without this they would be invisible to anything but a lucky search)."""

    def __init__(self, chunks: list[dict]):
        self.sections: list[dict] = []
        for chunk in sorted(chunks, key=lambda c: (c.get("source", ""), c.get("index", 0))):
            # raw index payloads carry page_start/page_end, not the display label
            chunk = {**chunk, "page": page_label(chunk.get("page_start", 1), chunk.get("page_end", chunk.get("page_start", 1)))}
            heading = chunk.get("heading", "")
            article = _ARTICLE_RE.match(heading)
            section_id = f"Article {article.group(1)}" if article else f"{heading} ({Path(chunk['source']).stem})"
            self.sections.append({"id": section_id, "title": heading[:90], "chunk": chunk, "text": chunk["text"]})
            matches = list(_ANNEX_RE.finditer(chunk["text"]))
            for i, match in enumerate(matches):
                end = matches[i + 1].start() if i + 1 < len(matches) else len(chunk["text"])
                self.sections.append({
                    "id": f"Annex {match.group(1)}",
                    "title": f"Annex {match.group(1)} - {match.group(2).strip()[:80]}",
                    "chunk": chunk,
                    "text": chunk["text"][match.start():end].strip(),
                })

    def find(self, query: str) -> dict | None:
        wanted = re.sub(r"\s+", " ", query.strip().lower().replace("art.", "article"))
        for section in self.sections:
            if section["id"].lower() == wanted:
                return section
        for section in self.sections:
            if section["id"].lower().startswith(wanted) or wanted.startswith(section["id"].lower()):
                return section
        return None


class ListSectionsTool(Tool):
    def __init__(self, index: SectionIndex):
        self._index = index

    @property
    def name(self) -> str:
        return "list_sections"

    @property
    def schema(self) -> dict:
        return {
            "name": self.name,
            "description": "Return the table of contents of every indexed contract document: each "
                           "article, annex and overview with its id, title, file and pages. Call this "
                           "first to see which sections exist before reading or searching.",
            "input_schema": {"type": "object", "properties": {}},
        }

    def execute(self) -> dict:
        return {"sections": [
            {"id": s["id"], "title": s["title"], "file": s["chunk"]["source"], "pages": s["chunk"].get("page", "")}
            for s in self._index.sections
        ]}


class ReadSectionTool(Tool):
    def __init__(self, index: SectionIndex, evidence: EvidenceLog):
        self._index = index
        self._evidence = evidence

    @property
    def name(self) -> str:
        return "read_section"

    @property
    def schema(self) -> dict:
        return {
            "name": self.name,
            "description": "Read the full text of ONE section by the id shown in list_sections "
                           "(e.g. 'Article 5', 'Annex C'). Returns it as a numbered source [S#] to cite.",
            "input_schema": {
                "type": "object",
                "properties": {"section": {"type": "string", "description": "A section id from list_sections"}},
                "required": ["section"],
            },
        }

    def execute(self, section: str) -> dict:
        found = self._index.find(section)
        if found is None:
            return {"found": False, "message": f"No section '{section}'. Call list_sections for valid ids."}
        chunk = found["chunk"]
        hit = {**chunk, "text": found["text"], "page": chunk.get("page", "")}
        if found["id"].startswith("Annex"):
            hit["heading"] = found["title"]
        number, is_new = self._evidence.add(f"{chunk['chunk_id']}::{found['id']}", hit)
        if not is_new:
            return {"found": True, "message": f"Already provided as [S{number}] -- cite that."}
        return {"found": True, "source": self._evidence.render([number])}


SEARCH_DESCRIPTION = (
    "Search the legal contract library for passages relevant to a query. Returns numbered source "
    "snippets [S#] -- cite these exact numbers in your final answer. Safe to call a second time with "
    "a refined query if the first results don't fully answer the question."
)


class SearchContractsTool(Tool):
    def __init__(self, retriever: RetrievalService, evidence: EvidenceLog):
        self._retriever = retriever
        self._evidence = evidence

    @property
    def name(self) -> str:
        return "search_contracts"

    @property
    def schema(self) -> dict:
        return {
            "name": self.name,
            "description": SEARCH_DESCRIPTION,
            "input_schema": {
                "type": "object",
                "properties": {"query": {"type": "string"}},
                "required": ["query"],
            },
        }

    def execute(self, query: str) -> dict:
        """Each passage is sent to the model once; a repeat is reported by its
        [S#] number instead of being resent (resending everything on every
        search overflowed the 8k-token request cap -- the retired v1 agent)."""
        numbers, new = [], []
        for hit in self._retriever.retrieve(query)["hits"]:
            number, is_new = self._evidence.add(hit.get("chunk_id") or f"{hit['source']}::{hit['heading']}", hit)
            numbers.append(number)
            if is_new:
                new.append(number)
        return {
            "sources": self._evidence.render(new) if new else "(no new passages)",
            "already_seen": [f"S{n}" for n in sorted(set(numbers) - set(new))],
        }
