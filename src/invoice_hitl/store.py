"""Fila de revisão + trilha de auditoria em SQLite (stdlib, sem servidor)."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from invoice_hitl.extractors.base import ExtractionResult
from invoice_hitl.schema import FIELD_NAMES, InvoiceFields, normalize_value

SCHEMA = """
CREATE TABLE IF NOT EXISTS documents (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    pdf_path TEXT NOT NULL UNIQUE,
    text TEXT NOT NULL,
    extractor TEXT NOT NULL,
    extracted_json TEXT NOT NULL,
    confidence_json TEXT NOT NULL,
    notes_json TEXT NOT NULL DEFAULT '[]',
    final_json TEXT,
    status TEXT NOT NULL DEFAULT 'pending',   -- pending | approved | rejected
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS audit_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    document_id INTEGER NOT NULL REFERENCES documents(id),
    reviewer TEXT NOT NULL,
    action TEXT NOT NULL,                     -- approve | reject
    changes_json TEXT NOT NULL,               -- {campo: {"from": x, "to": y}}
    comment TEXT,
    at TEXT NOT NULL
);
"""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class ReviewStore:
    def __init__(self, db_path: str | Path = "data/review.db"):
        if str(db_path) != ":memory:":
            Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(str(db_path), check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(SCHEMA)

    # ---------- ingestão ----------
    def add(self, pdf_path: str, text: str, result: ExtractionResult) -> int:
        cur = self.conn.execute(
            """INSERT INTO documents (pdf_path, text, extractor, extracted_json, confidence_json, notes_json, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT(pdf_path) DO UPDATE SET
                 text=excluded.text, extractor=excluded.extractor, extracted_json=excluded.extracted_json,
                 confidence_json=excluded.confidence_json, notes_json=excluded.notes_json,
                 final_json=NULL, status='pending'""",
            (
                pdf_path,
                text,
                result.extractor,
                result.fields.model_dump_json(),
                json.dumps(result.confidence),
                json.dumps(result.notes, ensure_ascii=False),
                _now(),
            ),
        )
        self.conn.commit()
        row = self.conn.execute("SELECT id FROM documents WHERE pdf_path=?", (pdf_path,)).fetchone()
        return int(row["id"]) if row else int(cur.lastrowid)

    # ---------- leitura ----------
    @staticmethod
    def _row_to_dict(row: sqlite3.Row) -> dict[str, Any]:
        d = dict(row)
        d["extracted"] = json.loads(d.pop("extracted_json"))
        d["confidence"] = json.loads(d.pop("confidence_json"))
        d["notes"] = json.loads(d.pop("notes_json"))
        d["final"] = json.loads(d.pop("final_json")) if d.get("final_json") else None
        return d

    def list(self, status: str | None = None) -> list[dict[str, Any]]:
        if status:
            rows = self.conn.execute("SELECT * FROM documents WHERE status=? ORDER BY id", (status,)).fetchall()
        else:
            rows = self.conn.execute("SELECT * FROM documents ORDER BY id").fetchall()
        return [self._row_to_dict(r) for r in rows]

    def get(self, doc_id: int) -> dict[str, Any]:
        row = self.conn.execute("SELECT * FROM documents WHERE id=?", (doc_id,)).fetchone()
        if row is None:
            raise KeyError(doc_id)
        return self._row_to_dict(row)

    def audit(self, doc_id: int | None = None) -> list[dict[str, Any]]:
        q = "SELECT * FROM audit_log" + (" WHERE document_id=?" if doc_id else "") + " ORDER BY id"
        rows = self.conn.execute(q, (doc_id,) if doc_id else ()).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["changes"] = json.loads(d.pop("changes_json"))
            out.append(d)
        return out

    # ---------- decisão humana ----------
    def approve(self, doc_id: int, reviewer: str, corrected: dict[str, Any], comment: str | None = None) -> dict:
        if not reviewer.strip():
            raise ValueError("Informe quem está aprovando (reviewer).")
        doc = self.get(doc_id)
        extracted = doc["extracted"]
        final = {f: normalize_value(f, corrected.get(f, extracted.get(f))) for f in FIELD_NAMES}
        final = InvoiceFields(**final).model_dump()  # valida tipos/datas
        changes = {
            f: {"from": extracted.get(f), "to": final[f]}
            for f in FIELD_NAMES
            if normalize_value(f, extracted.get(f)) != final[f]
        }
        self.conn.execute(
            "UPDATE documents SET final_json=?, status='approved' WHERE id=?",
            (json.dumps(final, ensure_ascii=False), doc_id),
        )
        self._log(doc_id, reviewer, "approve", changes, comment)
        return changes

    def reject(self, doc_id: int, reviewer: str, comment: str) -> None:
        if not reviewer.strip():
            raise ValueError("Informe quem está rejeitando (reviewer).")
        self.get(doc_id)
        self.conn.execute("UPDATE documents SET status='rejected' WHERE id=?", (doc_id,))
        self._log(doc_id, reviewer, "reject", {}, comment)

    def _log(self, doc_id: int, reviewer: str, action: str, changes: dict, comment: str | None) -> None:
        self.conn.execute(
            "INSERT INTO audit_log (document_id, reviewer, action, changes_json, comment, at) VALUES (?, ?, ?, ?, ?, ?)",
            (doc_id, reviewer.strip(), action, json.dumps(changes, ensure_ascii=False, default=str), comment, _now()),
        )
        self.conn.commit()
