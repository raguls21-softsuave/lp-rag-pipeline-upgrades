import sqlite3
import os
import json
from datetime import datetime
from typing import List, Optional, Dict, Any

DB_PATH = os.path.join(os.getcwd(), "data", "metadata.db")

class MetadataStore:
    def __init__(self, db_path: Optional[str] = None):
        self.db_path = db_path or DB_PATH
        os.makedirs(os.path.dirname(self.db_path), exist_ok=True)
        self.conn = sqlite3.connect(self.db_path, check_same_thread=False)
        self._init_db()

    def _init_db(self):
        cur = self.conn.cursor()
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS documents (
                id TEXT PRIMARY KEY,
                filename TEXT,
                description TEXT,
                language TEXT,
                created_at TEXT,
                ocr_done INTEGER DEFAULT 0
            )
            """
        )
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS chunks (
                id TEXT PRIMARY KEY,
                doc_id TEXT,
                page_number INTEGER,
                text TEXT,
                snippet TEXT,
                ocr_flag INTEGER DEFAULT 0,
                entities TEXT,
                created_at TEXT,
                embedding_model TEXT,
                FOREIGN KEY(doc_id) REFERENCES documents(id)
            )
            """
        )
        self.conn.commit()

    def save_document(self, doc_id: str, filename: str, description: Optional[str] = None, language: Optional[str] = None, ocr_done: bool = False):
        cur = self.conn.cursor()
        cur.execute(
            "INSERT OR REPLACE INTO documents (id, filename, description, language, created_at, ocr_done) VALUES (?, ?, ?, ?, ?, ?)",
            (doc_id, filename, description or "", language or "", datetime.utcnow().isoformat(), 1 if ocr_done else 0),
        )
        self.conn.commit()

    def save_chunk(self, chunk_id: str, doc_id: str, page_number: int, text: str, ocr_flag: bool = False, entities: Optional[List[Dict[str, Any]]] = None, embedding_model: Optional[str] = None):
        cur = self.conn.cursor()
        snippet = text[:300]
        cur.execute(
            "INSERT OR REPLACE INTO chunks (id, doc_id, page_number, text, snippet, ocr_flag, entities, created_at, embedding_model) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                chunk_id,
                doc_id,
                page_number,
                text,
                snippet,
                1 if ocr_flag else 0,
                json.dumps(entities or []),
                datetime.utcnow().isoformat(),
                embedding_model or "",
            ),
        )
        self.conn.commit()

    def get_all_chunks(self):
        cur = self.conn.cursor()
        cur.execute("SELECT id, doc_id, page_number, text, snippet, ocr_flag, entities, created_at, embedding_model FROM chunks")
        rows = cur.fetchall()
        results = []
        for r in rows:
            results.append({
                "id": r[0],
                "doc_id": r[1],
                "page_number": r[2],
                "text": r[3],
                "snippet": r[4],
                "ocr_flag": bool(r[5]),
                "entities": json.loads(r[6]) if r[6] else [],
                "created_at": r[7],
                "embedding_model": r[8],
            })
        return results

    def get_chunks_texts(self) -> List[str]:
        cur = self.conn.cursor()
        cur.execute("SELECT text FROM chunks")
        return [r[0] for r in cur.fetchall()]

    def get_chunk_by_id(self, chunk_id: str):
        cur = self.conn.cursor()
        cur.execute("SELECT id, doc_id, page_number, text, snippet, ocr_flag, entities, created_at, embedding_model FROM chunks WHERE id = ?", (chunk_id,))
        r = cur.fetchone()
        if not r:
            return None
        return {
            "id": r[0],
            "doc_id": r[1],
            "page_number": r[2],
            "text": r[3],
            "snippet": r[4],
            "ocr_flag": bool(r[5]),
            "entities": json.loads(r[6]) if r[6] else [],
            "created_at": r[7],
            "embedding_model": r[8],
        }

    def close(self):
        self.conn.close()
