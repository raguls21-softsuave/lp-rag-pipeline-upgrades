"""
Capstone ingest: data_capstone/*.pdf into the capstone index.

Reuses the Week 3-4 pipeline pieces unchanged -- pypdf extraction
(document_loader), heading chunking (chunk_service.create_chunks), bge-small
embeddings (EmbeddingService) and Qdrant (VectorStore) -- and adds the two
things the integrated corpus needs:

1. An OCR fallback. The Week 3-4 loader returns None for an image-only PDF
   (no text layer), so a scanned contract silently disappeared from the index.
   Here every page with no text layer goes through Tesseract, and the chunk
   records extraction="ocr" plus Tesseract's own mean word confidence.
2. Document metadata on every chunk (account, doc type, effective date,
   privileged), so search can be scoped to one counterparty and a citation can
   name the document and its effective date.

It also measures the OCR error rate against the source text the scans were
rendered from (capstone/corpus/source_text/) and writes
capstone/reports/ocr_report.json -- the number the taxonomy carries.

    python -m capstone.ingest
"""

from __future__ import annotations
import csv
import difflib
import io
import json
import re
import shutil
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

RAG_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAG_ROOT))

from pypdf import PdfReader  # noqa: E402

from src.services.chunk_service import create_chunks  # noqa: E402
from capstone.text import fold  # noqa: E402

DATA_DIR = RAG_ROOT / "data_capstone"
INDEX_DIR = RAG_ROOT / "capstone" / "index"
QDRANT_DIR = RAG_ROOT / ".qdrant_capstone"
COLLECTION = "contracts_capstone"
REPORTS = RAG_ROOT / "capstone" / "reports"
SOURCE_TEXT = RAG_ROOT / "capstone" / "corpus" / "source_text"
TESSERACT = shutil.which("tesseract") or r"C:\Program Files\Tesseract-OCR\tesseract.exe"

# Tesseract emits typographic quotes and dashes; fold them to ASCII so clause text
# matches the same way whether it came from a text layer or from OCR.
_FOLD = str.maketrans({chr(0x2018): "'", chr(0x2019): "'", chr(0x201A): "'", chr(0x201B): "'",
                       chr(0x201C): '"', chr(0x201D): '"', chr(0x201E): '"', chr(0x2013): "-", chr(0x2014): "-",
                       chr(0x2026): "...", chr(0x00A0): " ", chr(0xFB01): "fi", chr(0xFB02): "fl"})

# Tokens whose misreading changes a legal answer, not just its spelling.
CRITICAL_RE = re.compile(r"\b\d+\.\d+\b|\(\d+\)|USD [\d,]+|\b\d{1,2} [A-Z][a-z]+ \d{4}\b|\b\d+x\b")


def ocr_page(image_bytes):
    """Tesseract on one page image; returns (text, mean word confidence 0-100)."""
    with tempfile.TemporaryDirectory() as tmp:
        img = Path(tmp) / "page.jpg"
        img.write_bytes(image_bytes)
        text = subprocess.run([TESSERACT, str(img), "stdout"], capture_output=True, text=True,
                              encoding="utf-8").stdout
        tsv = subprocess.run([TESSERACT, str(img), "stdout", "tsv"], capture_output=True, text=True,
                             encoding="utf-8").stdout
    confs = [float(r["conf"]) for r in csv.DictReader(io.StringIO(tsv), delimiter="\t", quoting=csv.QUOTE_NONE)
             if r.get("conf") not in (None, "", "-1") and r.get("text", "").strip()]
    return fold(text), (sum(confs) / len(confs) if confs else 0.0)


def extract(path):
    """Text-layer pages via pypdf; any page without one goes to OCR."""
    reader = PdfReader(str(path))
    pages, confs, method = [], [], "text"
    for number, page in enumerate(reader.pages, start=1):
        text = (page.extract_text() or "").replace("\r\n", "\n").strip()
        if not text and page.images:
            method = "ocr"
            text, conf = ocr_page(page.images[0].data)
            text = text.strip()
            confs.append(conf)
        if text:
            pages.append({"page": number, "text": text})
    return pages, method, (round(sum(confs) / len(confs), 1) if confs else None)


def _norm(text):
    return " ".join(text.split())


def error_rates(truth, ocr):
    t, o = _norm(truth), _norm(ocr)
    sm = difflib.SequenceMatcher(None, t, o, autojunk=False)
    cer = 1 - sum(b.size for b in sm.get_matching_blocks()) / max(len(t), 1)
    tw, ow = t.split(), o.split()
    smw = difflib.SequenceMatcher(None, tw, ow, autojunk=False)
    wer = 1 - sum(b.size for b in smw.get_matching_blocks()) / max(len(tw), 1)
    want = CRITICAL_RE.findall(t)
    got = set(CRITICAL_RE.findall(o))
    missed = [tok for tok in want if tok not in got]
    return {"cer": round(cer, 4), "wer": round(wer, 4), "critical_tokens": len(want),
            "critical_misread": len(missed), "examples": sorted(set(missed))[:8]}


def main():
    started = time.time()
    manifest = json.loads((DATA_DIR / "manifest.json").read_text(encoding="utf-8"))
    docs = manifest["documents"]

    with ThreadPoolExecutor(max_workers=4) as pool:
        extracted = list(pool.map(lambda d: extract(DATA_DIR / d["file"]), docs))

    chunks, ocr_rows, documents = [], [], []
    for doc, (pages, method, conf) in zip(docs, extracted):
        if not pages:
            print(f"WARNING: no text from {doc['file']}")
            continue
        text = "\n".join(p["text"] for p in pages)
        # scan_quality is the generator's label, kept for the OCR report only -- the system never sees it
        documents.append({**{k: v for k, v in doc.items() if k != "scan_quality"}, "extraction": method,
                          "ocr_confidence": conf, "pages": pages})
        document = {"source": doc["file"], "title": doc["title"], "pages": pages, "text": text,
                    "word_count": len(text.split())}
        for chunk in create_chunks(document):
            heading = chunk["heading"]
            clause = re.match(r"^(\d+\.\d+)\b", heading)
            if doc["doc_type"] == "AMENDMENT":
                # An amendment's own numbering ("1.1 Replacement of ...") is not the clause it
                # changes. Seam found wiring Week 3-4 chunking to this corpus: amendment chunks
                # were tagged clause "1.1" or None, so a correct citation lost its clause number.
                replaced = re.search(r"cl\w{2,5}\s+(\d+)\s?[.,]\s?(\d+)", f"{heading} {chunk['text']}", re.I)
                clause = re.match(r"(.+)", f"{replaced.group(1)}.{replaced.group(2)}") if replaced else None
            chunk.update({
                "account": doc["account"], "counterparty": doc["counterparty"], "doc_type": doc["doc_type"],
                "doc_title": doc["title"], "effective_date": doc["effective_date"], "privileged": doc["privileged"],
                "extraction": method, "ocr_confidence": conf, "clause": clause.group(1) if clause else None,
            })
            chunks.append(chunk)
        if method == "ocr":
            truth_path = SOURCE_TEXT / (Path(doc["file"]).stem + ".txt")
            row = {"file": doc["file"], "doc_type": doc["doc_type"], "account": doc["account"],
                   "tesseract_confidence": conf, "scan_quality": doc.get("scan_quality")}
            if truth_path.exists():
                row.update(error_rates(truth_path.read_text(encoding="utf-8"), text))
            ocr_rows.append(row)

    INDEX_DIR.mkdir(parents=True, exist_ok=True)
    with (INDEX_DIR / "documents.jsonl").open("w", encoding="utf-8") as fh:
        for document in documents:
            fh.write(json.dumps(document) + "\n")
    with (INDEX_DIR / "chunks.jsonl").open("w", encoding="utf-8") as fh:
        for chunk in chunks:
            fh.write(json.dumps(chunk) + "\n")

    from qdrant_client import QdrantClient
    from src.services.vector_store import VectorStore

    client = QdrantClient(path=str(QDRANT_DIR))
    store = VectorStore(collection_name=COLLECTION, client=client)
    # The embedded text carries account, document and clause, so a search for
    # "termination notice" scoped to one account ranks that account's own clause.
    from src.services import chunk_service
    original = chunk_service.embed_text
    chunk_service.embed_text = lambda c: (f"{c.get('counterparty') or 'Kestrel reference'} | {c['doc_title']} | "
                                          f"{c['heading']}\n\n{c['text']}")
    try:
        count = store.rebuild_index(chunks)
    finally:
        chunk_service.embed_text = original
    client.close()

    REPORTS.mkdir(parents=True, exist_ok=True)
    total_chars = sum(r.get("critical_tokens", 0) for r in ocr_rows)
    summary = {
        "documents": len(docs), "chunks": count, "ocr_documents": len(ocr_rows),
        "mean_cer": round(sum(r["cer"] for r in ocr_rows) / len(ocr_rows), 4) if ocr_rows else None,
        "mean_wer": round(sum(r["wer"] for r in ocr_rows) / len(ocr_rows), 4) if ocr_rows else None,
        "critical_tokens": total_chars,
        "critical_misread": sum(r.get("critical_misread", 0) for r in ocr_rows),
        "critical_error_rate": round(sum(r.get("critical_misread", 0) for r in ocr_rows) / total_chars, 4) if total_chars else None,
        "documents_with_a_misread_critical_token": sum(1 for r in ocr_rows if r.get("critical_misread")),
        "seconds": round(time.time() - started, 1),
        "rows": ocr_rows,
    }
    (REPORTS / "ocr_report.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")
    print(f"{len(docs)} documents, {count} chunks indexed in {QDRANT_DIR.name}/{COLLECTION} "
          f"({summary['seconds']}s)")
    if ocr_rows:
        print(f"OCR: {len(ocr_rows)} scanned documents, mean CER {summary['mean_cer']:.2%}, WER {summary['mean_wer']:.2%}, "
              f"critical tokens misread {summary['critical_misread']}/{total_chars} "
              f"({summary['critical_error_rate']:.2%}) in {summary['documents_with_a_misread_critical_token']} documents")


if __name__ == "__main__":
    main()
