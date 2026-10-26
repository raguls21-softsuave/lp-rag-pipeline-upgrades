"""
The contract knowledge layer behind the contract-review MCP server.

Four capabilities, each answering from the EXTRACTED document text (pypdf
or Tesseract), never from the generator's ground truth -- so an OCR misread
reaches these functions exactly as it would in production:

  lookup_counterparty(name)            which account, which documents, governing law
  resolve_chain(account, clause)       MSA, SOW and amendments for one clause, in force vs superseded
  resolve_term(term, account)          the defined-term definition in force (not the ordinary meaning)
  search(account, query)               counterparty-scoped hybrid retrieval (Week 3-4 pieces)

Every returned passage carries a citation ref: document, clause, effective
date, page, chunk id, and whether its text came from OCR (with Tesseract's
confidence), so the answer can cite "clause 11.3, Amendment No. 2, effective
2024-05-01" and the reader can open the page.
"""

from __future__ import annotations
import difflib
import json
import re
from pathlib import Path

RAG_ROOT = Path(__file__).resolve().parents[1]
INDEX_DIR = RAG_ROOT / "capstone" / "index"

LOW_OCR_CONFIDENCE = 88.0  # Tesseract mean word confidence below this: tell the reader to check the page image

_DIGITISH = str.maketrans({"l": "1", "I": "1", "|": "1", "i": "1", "O": "0", "o": "0", "S": "5", "B": "8"})
_REPLACE_RE = re.compile(
    r"cl\w{2,5}\s*([0-9lIiO|]{1,2})\s*[.,]?\s*([0-9lIiO|]{1,2})\s+of\s+the\s+Agreement\s+\w{1,3}\s+deleted"
    r".{0,80}?replaced\s+with\s+the\s+following\s*:?\s*(.+?)(?=Section\s+2\b|2[.,]\s?1\s+Effect|$)",
    re.I | re.S)
_HEADING_REPLACE_RE = re.compile(r"Replacement\s+of\s+cl\w{2,5}\s+([0-9lIiO|]{1,2})\s*[.,]\s*([0-9lIiO|]{1,2})", re.I)
_DEF_REPLACE_RE = re.compile(
    r"definition\s+of\W+([A-Z][\w ]+?)\W+in\s+Schedule\s+1\s+is\s+deleted\s+and\s+replaced\s+with\s+the\s+following\s*:?\s*"
    r"(.+?)(?=Section\s+2\b|2[.,]\s?1\s+Effect|$)", re.I | re.S)
_CLAUSE_LINE_RE = re.compile(r"^\s*([0-9lIiO|]{1,2})\s?[.,]\s?([0-9lIiO|]{1,2})\s+([A-Za-z][^\n]{2,60})$")

TOPIC_ALIASES = {
    "11.3": ["liability cap", "cap on liability", "limitation of liability", "cap", "aggregate liability", "liability limit"],
    "11.1": ["unlimited liability", "uncapped"],
    "11.2": ["indirect loss", "consequential loss", "loss of profit"],
    "12.1": ["ip indemnity", "intellectual property indemnity", "indemnify the customer", "infringement indemnity"],
    "12.2": ["customer data indemnity", "data indemnity"],
    "12.3": ["indemnity procedure", "notify a claim", "claim notification", "conduct of the claim"],
    "13.2": ["termination for convenience", "terminate for convenience", "termination notice", "notice to terminate",
             "notice period for termination", "convenience"],
    "13.3": ["termination for cause", "material breach", "insolvency", "terminate for breach"],
    "13.1": ["term", "renewal", "initial term"],
    "5.2": ["payment terms", "invoice", "payable", "days to pay"],
    "14.1": ["governing law", "applicable law"],
    "14.2": ["jurisdiction", "venue", "courts", "arbitration"],
    "2.2": ["precedence", "order of precedence", "conflict between sow"],
    "7.2": ["confidentiality duration"],
    "10.1": ["insurance"],
}


def _digits(a, b):
    return f"{a.translate(_DIGITISH)}.{b.translate(_DIGITISH)}"


def _unwrap(text):
    """Drop one pair of wrapping quotes, keep inner ones (a definition starts with \"Affiliate\" means)."""
    t = (text or "").strip()
    if t.endswith('"') and t.count('"') % 2 == 1:
        t = t[:-1].rstrip()
    if t.startswith('"') and t.count('"') % 2 == 1:
        t = t[1:].lstrip()
    return t


def _norm(text):
    return " ".join((text or "").split())


class Knowledge:
    def __init__(self, index_dir=INDEX_DIR):
        self.documents = [json.loads(line) for line in (index_dir / "documents.jsonl").open(encoding="utf-8")]
        self.chunks = [json.loads(line) for line in (index_dir / "chunks.jsonl").open(encoding="utf-8")]
        self.by_file = {d["file"]: d for d in self.documents}
        self.accounts = {}
        for d in self.documents:
            if d["account"]:
                acct = self.accounts.setdefault(d["account"], {"account": d["account"], "counterparty": d["counterparty"], "documents": []})
                acct["documents"].append(d)
        for acct in self.accounts.values():
            acct["documents"].sort(key=lambda d: (d["effective_date"] or "", d["doc_type"] != "MSA"))
        template = next(d for d in self.documents if d["doc_type"] == "TEMPLATE")
        self.clause_titles = {}
        for line in self._text(template).split("\n"):
            m = re.match(r"^(\d+\.\d+) (.+)$", line.strip())
            if m:
                self.clause_titles[m.group(1)] = m.group(2).strip()

    # ---------------------------------------------------------------------------------------
    @staticmethod
    def _text(doc):
        return "\n".join(p["text"] for p in doc["pages"])

    @staticmethod
    def _page_of(doc, needle):
        for page in doc["pages"]:
            if needle and needle[:40] in page["text"]:
                return page["page"]
        return doc["pages"][0]["page"] if doc["pages"] else 1

    def ref(self, doc, *, clause=None, text="", status=None, chunk_id=None, page=None, max_text=700):
        low_ocr = doc["extraction"] == "ocr" and (doc["ocr_confidence"] or 0) < LOW_OCR_CONFIDENCE
        return {
            "doc_title": doc["title"], "doc_type": doc["doc_type"], "file": doc["file"],
            "counterparty": doc["counterparty"], "effective_date": doc["effective_date"], "clause": clause,
            "page": page or self._page_of(doc, text), "chunk_id": chunk_id, "status": status,
            "extraction": doc["extraction"], "ocr_confidence": doc["ocr_confidence"],
            "verify_original": low_ocr, "text": _norm(text)[:max_text],
        }

    # ---------------------------------------------------------------------------------------
    def find_account(self, query):
        """Account id, MSA number or (fuzzy) counterparty name; returns (account | None, candidates)."""
        q = (query or "").strip()
        if not q:
            return None, []
        if q.upper() in self.accounts:
            return self.accounts[q.upper()], []
        for acct in self.accounts.values():
            msa = next((d for d in acct["documents"] if d["doc_type"] == "MSA"), None)
            if msa and msa["title"].split()[-1].lower() == q.lower():
                return acct, []
        qn = re.sub(r"\b(ltd|inc|llc|gmbh|pte|corp|group)\b\.?", "", q.lower()).strip(" .")
        scored = []
        for acct in self.accounts.values():
            name = re.sub(r"\b(ltd|inc|llc|gmbh|pte|corp|group)\b\.?", "", acct["counterparty"].lower()).strip(" .")
            scored.append((difflib.SequenceMatcher(None, qn, name).ratio(), acct))
        scored.sort(key=lambda s: s[0], reverse=True)
        best, runner = scored[0], scored[1]
        if best[0] >= 0.75 and best[0] - runner[0] >= 0.08:
            return best[1], []
        # Only PLAUSIBLE candidates: a close fuzzy match, or one sharing the query's first word ("Kilnsey").
        # The first version always returned the top 3, so an unknown party came back looking ambiguous and
        # the agent asked "which of these did you mean?" about three unrelated companies (oos_unknown_party).
        first = qn.split()[0] if qn.split() else ""
        plausible = [s[1]["counterparty"] for s in scored
                     if s[0] >= 0.6 or (first and s[1]["counterparty"].lower().split()[0] == first)]
        return None, plausible[:6]

    def accounts_named_in(self, text):
        """Accounts whose counterparty name (without the company suffix) appears in free text --
        the fixed path's only way to scope a question, since it has no model turn to ask a tool."""
        low = (text or "").lower()
        hits = []
        for acct in self.accounts.values():
            stem = re.sub(r"\s+(ltd|inc|llc|gmbh|pte|corp)\b.*$", "", acct["counterparty"], flags=re.I).strip().lower()
            if stem and stem in low:
                hits.append(acct)
        if not hits:
            first_words = {acct["counterparty"].split()[0].lower(): [] for acct in self.accounts.values()}
            for acct in self.accounts.values():
                first_words[acct["counterparty"].split()[0].lower()].append(acct)
            for word, accts in first_words.items():
                if re.search(rf"\b{re.escape(word)}\b", low):
                    hits.extend(accts)
        return hits

    def lookup_counterparty(self, name):
        acct, candidates = self.find_account(name)
        if acct is None and not candidates:
            return {"found": False, "match": "none",
                    "error": f"No counterparty named like '{name}' in Kestrel's executed contracts.",
                    "hint": "Say it was not found. Do not suggest unrelated counterparties."}
        if acct is None:
            return {"found": False, "match": "ambiguous", "error": f"'{name}' matches more than one counterparty.",
                    "candidates": candidates, "hint": "Ask which one is meant, listing these. Do not pick one."}
        msa = next((d for d in acct["documents"] if d["doc_type"] == "MSA"), None)
        law = self._governing_law(acct, msa)
        return {
            "found": True, "account": acct["account"], "counterparty": acct["counterparty"],
            "msa_number": msa["title"].split()[-1] if msa else None, "msa_effective_date": msa["effective_date"] if msa else None,
            "governing_law": law,
            "documents": [{"doc_title": d["title"], "doc_type": d["doc_type"], "effective_date": d["effective_date"],
                           "extraction": d["extraction"], "ocr_confidence": d["ocr_confidence"]} for d in acct["documents"]],
            "amendments_on_file": sum(1 for d in acct["documents"] if d["doc_type"] == "AMENDMENT"),
            "note": "Documents are in effective-date order. Resolve the amendment chain before quoting any clause.",
        }

    def _governing_law(self, acct, msa):
        out = {}
        if msa:
            m = re.search(r"gov\w{3,6}\s+by\s+th\w\s+law\w?\s+of\s+([A-Z][\w ]+?)\s*[.,;]", _norm(self._text(msa)))
            out["msa_clause_14_1"] = m.group(1) if m else None
        table = next(d for d in self.documents if d["doc_type"] == "TABLE")
        row = re.search(rf"{acct['account']} \| [^|]+\| ([^|]+)\| ([^\n]+)", self._text(table))
        if row:
            out["law_table"], out["venue_table"] = row.group(1).strip(), row.group(2).strip()
        if out.get("msa_clause_14_1") and out.get("law_table") and out["msa_clause_14_1"] != out["law_table"]:
            out["warning"] = "The executed MSA and the law table differ; the executed agreement prevails (table header)."
        return out

    # ---------------------------------------------------------------------------------------
    def clause_number(self, clause_or_topic):
        """'11.3', 'clause 13.2' or a topic ('termination for convenience'); returns (number | None, candidates)."""
        text = (clause_or_topic or "").strip().lower()
        m = re.search(r"(\d{1,2})\s*\.\s*(\d{1,2})", text)
        if m and f"{m.group(1)}.{m.group(2)}" in self.clause_titles:
            return f"{m.group(1)}.{m.group(2)}", []
        scores = []
        for number, title in self.clause_titles.items():
            names = [title.lower()] + TOPIC_ALIASES.get(number, [])
            score = max(difflib.SequenceMatcher(None, text, n).ratio() + (0.5 if n in text else 0) for n in names)
            scores.append((score, number))
        scores.sort(reverse=True)
        if scores and scores[0][0] >= 0.7 and scores[0][0] - scores[1][0] >= 0.1:
            return scores[0][1], []
        return None, [f"{n} {self.clause_titles[n]}" for _, n in scores[:4]]

    def _locate_clause(self, doc, number):
        """Find clause `number` in a document's extracted text by its heading line. An OCR'd number is
        often wrong ('13,2', '132') while the title survives, so the title is matched fuzzily too."""
        title = self.clause_titles.get(number, "")
        lines = self._text(doc).split("\n")
        start, how = None, None
        for i, line in enumerate(lines):
            m = _CLAUSE_LINE_RE.match(line.strip())
            if m and _digits(m.group(1), m.group(2)) == number:
                start, how = i, "number"
                break
        if start is None and title:
            for i, line in enumerate(lines):
                stripped = re.sub(r"^[\W\dlIiO|]+", "", line.strip())
                if len(line) < 70 and difflib.SequenceMatcher(None, stripped.lower(), title.lower()).ratio() > 0.82:
                    start, how = i, "title"
                    break
        if start is None:
            return None, None
        body = []
        for line in lines[start + 1:]:
            if _CLAUSE_LINE_RE.match(line.strip()) or re.match(r"^\s*C\w{4,6}\s+\d+\s+[A-Z]", line) or line.startswith("SIGNED"):
                break
            body.append(line)
        return " ".join(body).strip(), how

    def resolve_chain(self, counterparty, clause_or_topic):
        acct, candidates = self.find_account(counterparty)
        if acct is None:
            return {"found": False, "error": f"No single counterparty matches '{counterparty}'.", "closest": candidates}
        number, options = self.clause_number(clause_or_topic)
        if number is None:
            return {"found": False, "error": f"'{clause_or_topic}' does not identify one clause.", "closest_clauses": options,
                    "hint": "Call again with a clause number, e.g. '11.3'."}
        chain, warnings, in_force = [], [], None
        for doc in acct["documents"]:
            if doc["doc_type"] == "MSA":
                text, how = self._locate_clause(doc, number)
                if text is None:
                    warnings.append(f"Clause {number} could not be found in the extracted text of {doc['title']} "
                                    f"({doc['extraction']}, OCR confidence {doc['ocr_confidence']}). Check the original document.")
                    continue
                entry = self.ref(doc, clause=number, text=text, status="in_force")
                if how == "title":
                    warnings.append(f"Clause {number} in {doc['title']} was located by its title; its number did not survive OCR.")
                chain.append(entry)
                in_force = entry
            elif doc["doc_type"] == "AMENDMENT":
                full = _norm(self._text(doc))
                replaced = None
                for m in _REPLACE_RE.finditer(full):
                    if _digits(m.group(1), m.group(2)) == number:
                        replaced = m.group(3)
                head = _HEADING_REPLACE_RE.search(full)
                head_number = _digits(head.group(1), head.group(2)) if head else None
                if replaced is None and head_number == number:
                    # OCR-tolerant anchor ("seplaced wiih the followmg"): the first version fell back to the
                    # WHOLE document here, and the 700-char passage limit then cut the new cap off before
                    # "two times (2x)" -- the model never saw it (suite case lol_amended_C047).
                    tail = re.search(r"\w{0,3}placed\s+w\w{2,3}\s+th\w\s+fol\w{3,7}\W{0,4}(.+?)(?=Section\s*2\b|2[.,]\s?1\s+Effect|SIGNED|$)",
                                     full, re.I | re.S)
                    if tail is None:
                        tail = re.search(r"(Subject\s+to\s+clauses.+?)(?=Section\s*2\b|2[.,]\s?1\s+Effect|SIGNED|$)", full, re.I | re.S)
                    replaced = tail.group(1) if tail else full
                    warnings.append(f"{doc['title']} was matched to clause {number} by its heading only "
                                    f"(OCR confidence {doc['ocr_confidence']}); verify the original page.")
                # Only an OCR'd document can have an unreadable clause number, and a replaced DEFINITION is not a
                # replaced clause. The first version warned on any "deleted ... replaced" text, so a digital
                # Affiliate amendment produced a false warning the model turned into a story (chain_full_C034).
                if replaced is None and doc["extraction"] == "ocr" and re.search(r"deleted", full, re.I) \
                        and re.search(r"\w{0,3}placed", full, re.I) and not _DEF_REPLACE_RE.search(full) \
                        and not _REPLACE_RE.search(full) and head_number is None:
                    warnings.append(f"{doc['title']} replaces a clause whose number could not be read "
                                    f"(OCR confidence {doc['ocr_confidence']}). Treat clause {number} as possibly superseded.")
                if replaced is not None:
                    if in_force is not None:
                        in_force["status"] = "superseded"
                        in_force["superseded_by"] = f"{doc['title']} (effective {doc['effective_date']})"
                    entry = self.ref(doc, clause=number, text=_unwrap(replaced), status="in_force", max_text=1100)
                    chain.append(entry)
                    in_force = entry
                elif not any(w.startswith(doc["title"]) for w in warnings):
                    # Every link of the chain, not just the winners: an amendment that does NOT touch this clause is
                    # cited too, so "Amendment No. 1 did not change 11.3" is a sourced statement (chain_full_C034 was
                    # marked down for saying it with nothing to cite).
                    changes = sorted({_digits(m.group(1), m.group(2)) for m in _REPLACE_RE.finditer(full)} |
                                     ({head_number} if head_number else set()))
                    what = (f"changes clause {', '.join(changes)}" if changes else
                            "changes a definition" if _DEF_REPLACE_RE.search(full) else "does not replace a numbered clause")
                    chain.append(self.ref(doc, clause=number, status="not_affecting",
                                          text=f"{doc['title']} (effective {doc['effective_date']}) does not change clause {number}; it {what}."))
            elif doc["doc_type"] == "SOW":
                full = _norm(self._text(doc))
                override = re.search(rf"expressly\s+overrides\s+clause\s+{re.escape(number)}\b(.+?)(?=SIGNED|$)", full, re.I | re.S)
                if override:
                    chain.append(self.ref(doc, clause=number, text=override.group(0), status="sow_override_scoped",
                                          page=self._page_of(doc, "expressly overrides")))
                elif number == "11.3":
                    loose = re.search(r"(liability\s+for\s+the\s+Services\s+under\s+this\s+Statement.+?)(?=SIGNED|$)", full, re.I | re.S)
                    if loose:
                        chain.append(self.ref(doc, clause=number, text=loose.group(1), status="sow_conflict_not_effective",
                                              page=self._page_of(doc, "intend that liability")))
        if not chain:
            return {"found": False, "error": f"Clause {number} was not found in any document for {acct['counterparty']}.",
                    "warnings": warnings}
        return {
            "found": True, "account": acct["account"], "counterparty": acct["counterparty"], "clause": number,
            "clause_title": self.clause_titles.get(number), "chain": chain,
            "in_force": {k: in_force[k] for k in ("doc_title", "effective_date", "clause", "page")} if in_force else None,
            "precedence": "MSA clause 2.3: a later amendment prevails over the Agreement and earlier amendments from its "
                          "effective date. Clause 2.2: the MSA prevails over a SOW unless the SOW expressly overrides a "
                          "numbered clause, and then only for that SOW's Services.",
            "warnings": warnings,
        }

    # ---------------------------------------------------------------------------------------
    def resolve_term(self, term, counterparty=None):
        schedule = next(d for d in self.documents if d["doc_type"] == "SCHEDULE")
        text = self._text(schedule)
        wanted = (term or "").strip().strip('"').lower()
        defs = {}
        for m in re.finditer(r"Schedule 1\.\d+ Definition of ([^\n]+)\n(.+?)(?=\nSchedule 1\.\d+ |\Z)", text, re.S):
            defs[m.group(1).strip().lower()] = m.group(2)
        if wanted not in defs:
            close = difflib.get_close_matches(wanted, defs.keys(), n=3, cutoff=0.5)
            return {"found": False, "error": f"'{term}' is not a defined term in Schedule 1.",
                    "defined_terms": sorted(k.title() for k in defs), "closest": close,
                    "note": "A word that is not defined in Schedule 1 has its ordinary meaning."}
        chain = [self.ref(schedule, text=defs[wanted], status="in_force")]
        chain[0]["clause"] = f"Schedule 1 ({term.strip().title()})"
        extras, warnings = {}, []
        if counterparty:
            acct, candidates = self.find_account(counterparty)
            if acct is None:
                warnings.append(f"Counterparty '{counterparty}' not matched ({candidates}); showing the Schedule 1 definition only.")
            else:
                for doc in acct["documents"]:
                    if doc["doc_type"] == "AMENDMENT":
                        for m in _DEF_REPLACE_RE.finditer(_norm(self._text(doc))):
                            if m.group(1).strip().lower() == wanted:
                                chain[-1]["status"] = "superseded"
                                chain[-1]["superseded_by"] = f"{doc['title']} (effective {doc['effective_date']})"
                                entry = self.ref(doc, text=_unwrap(m.group(2)), status="in_force",
                                                 page=self._page_of(doc, "definition of"))
                                entry["clause"] = f"definition of {term.strip().title()}"
                                chain.append(entry)
                    if doc["doc_type"] == "SOW" and wanted == "affiliate":
                        listed = re.findall(r"^- (.+)$", self._text(doc), re.M)
                        if listed:
                            extras["annex_1a_approved_affiliates"] = {"entities": listed, "source": self.ref(
                                doc, clause="Annex 1-A", text="Approved Affiliates: " + "; ".join(listed), status="in_force",
                                page=self._page_of(doc, "Approved Affiliates"))}
        return {"found": True, "term": term.strip(), "chain": chain, **extras, "warnings": warnings,
                "note": "Apply this definition, not the ordinary meaning of the word."}

    # ---------------------------------------------------------------------------------------
    def superseded_clauses(self, account_id):
        """{clause number: (superseding document title, effective date)} for one account -- what the
        request log's citation_status and the retrieval-layer annotation both use."""
        out = {}
        acct = self.accounts.get(account_id)
        if not acct:
            return out
        for doc in acct["documents"]:
            if doc["doc_type"] != "AMENDMENT":
                continue
            full = _norm(self._text(doc))
            numbers = {_digits(m.group(1), m.group(2)) for m in _REPLACE_RE.finditer(full)}
            head = _HEADING_REPLACE_RE.search(full)
            if head:
                numbers.add(_digits(head.group(1), head.group(2)))
            for number in numbers:
                out[number] = (doc["title"], doc["effective_date"])
        return out
