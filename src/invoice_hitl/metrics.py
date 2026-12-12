"""Métricas de acurácia por campo contra o gabarito JSON."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from invoice_hitl.schema import FIELD_NAMES, normalize_value


def load_truth(pdf_path: str | Path) -> dict[str, Any] | None:
    gt = Path(pdf_path).with_suffix(".json")
    if not gt.exists():
        return None
    return json.loads(gt.read_text(encoding="utf-8"))["fields"]


def field_matches(field: str, predicted: Any, truth: Any) -> bool:
    try:
        p, t = normalize_value(field, predicted), normalize_value(field, truth)
    except (TypeError, ValueError):
        return False
    if isinstance(p, str) and isinstance(t, str):
        return p.casefold() == t.casefold()
    return p == t


def accuracy(pairs: list[tuple[dict[str, Any], dict[str, Any]]]) -> dict[str, Any]:
    """pairs = [(previsto, gabarito), ...] -> acurácia por campo e geral."""
    per_field = {f: 0 for f in FIELD_NAMES}
    docs_all_correct = 0
    for pred, truth in pairs:
        ok_all = True
        for f in FIELD_NAMES:
            if field_matches(f, pred.get(f), truth.get(f)):
                per_field[f] += 1
            else:
                ok_all = False
        docs_all_correct += ok_all
    n = len(pairs)
    if n == 0:
        return {"documents": 0, "per_field": {}, "field_accuracy": 0.0, "document_accuracy": 0.0}
    return {
        "documents": n,
        "per_field": {f: round(c / n, 3) for f, c in per_field.items()},
        "field_accuracy": round(sum(per_field.values()) / (n * len(FIELD_NAMES)), 3),
        "document_accuracy": round(docs_all_correct / n, 3),
    }


def confidence_calibration(rows: list[dict[str, Any]], threshold: float = 0.8) -> dict[str, Any]:
    """Quão bem a confiança separa acertos de erros (rows = docs do store)."""
    hi_ok = hi_total = lo_err = lo_total = 0
    for doc in rows:
        truth = load_truth(doc["pdf_path"])
        if truth is None:
            continue
        for f in FIELD_NAMES:
            ok = field_matches(f, doc["extracted"].get(f), truth.get(f))
            if doc["confidence"].get(f, 0.0) >= threshold:
                hi_total += 1
                hi_ok += ok
            else:
                lo_total += 1
                lo_err += not ok
    return {
        "threshold": threshold,
        "high_conf_fields": hi_total,
        "high_conf_precision": round(hi_ok / hi_total, 3) if hi_total else None,
        "low_conf_fields": lo_total,
        "low_conf_error_rate": round(lo_err / lo_total, 3) if lo_total else None,
    }


def store_report(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Acurácia da extração automática e (se houver) dos documentos aprovados."""
    auto, approved = [], []
    for doc in rows:
        truth = load_truth(doc["pdf_path"])
        if truth is None:
            continue
        auto.append((doc["extracted"], truth))
        if doc["status"] == "approved" and doc["final"]:
            approved.append((doc["final"], truth))
    return {
        "automatic": accuracy(auto),
        "after_review": accuracy(approved),
        "calibration": confidence_calibration(rows),
    }
