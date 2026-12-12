"""Extrator baseline por regex/heurística: roda offline, sem chave de API.

A confiança por campo é heurística:
- 0.9  rótulo principal encontrado e valor válido
- 0.6  achado por padrão genérico (sem rótulo)
- +/-  ajustes por checagens cruzadas (subtotal + taxas = total,
       check-out - check-in = diárias)
- 0.0  campo não encontrado
"""

from __future__ import annotations

import re
from datetime import date

from invoice_hitl.extractors.base import ExtractionResult
from invoice_hitl.schema import FIELD_NAMES, InvoiceFields

DATE_RE = r"(\d{2}/\d{2}/\d{4}|\d{4}-\d{2}-\d{2})"
MONEY_RE = r"(\d{1,3}(?:[.,]\d{3})*[.,]\d{2})"

PATTERNS: dict[str, list[str]] = {
    "invoice_number": [r"N[oº]\.? da fatura:\s*(\S+)", r"Invoice No\.?\s*(\S+)"],
    "issue_date": [rf"Emiss[aã]o:\s*{DATE_RE}", rf"Issued on\s*{DATE_RE}"],
    "hotel_name": [r"Hotel:\s*(.+)", r"Property:\s*(.+)"],
    "guest_name": [r"H[oó]spede:\s*(.+)", r"Guest name:\s*(.+)"],
    "check_in": [rf"Check-in:\s*{DATE_RE}", rf"Arrival:\s*{DATE_RE}", rf"Entrada\s*{DATE_RE}"],
    "check_out": [rf"Check-out:\s*{DATE_RE}", rf"Departure:\s*{DATE_RE}", rf"Sa[ií]da\s*{DATE_RE}"],
    "nights": [r"Di[aá]rias:\s*(\d+)", r"Nights:\s*(\d+)", r"\((\d+) noites\)"],
    "subtotal": [rf"Subtotal:?\s*(?:R\$|USD)?\s*{MONEY_RE}"],
    "taxes": [rf"Impostos e taxas:\s*R\$\s*{MONEY_RE}", rf"Taxes\s*USD\s*{MONEY_RE}"],
    "total": [rf"(?<![a-z])TOTAL:\s*R\$\s*{MONEY_RE}", rf"Amount due\s*USD\s*{MONEY_RE}"],
}

FALLBACKS: dict[str, str] = {
    "invoice_number": r"\b([A-Z]{2,5}-\d{4}-\d{3,})\b",
}


def parse_money(s: str) -> float:
    s = s.strip()
    if s.rfind(",") > s.rfind("."):  # formato BR: 1.234,56
        s = s.replace(".", "").replace(",", ".")
    else:  # formato US: 1,234.56
        s = s.replace(",", "")
    return round(float(s), 2)


def parse_date(s: str) -> str:
    if "/" in s:
        d, m, y = s.split("/")
        return date(int(y), int(m), int(d)).isoformat()
    return date.fromisoformat(s).isoformat()


def _convert(field: str, raw: str):
    if field in ("issue_date", "check_in", "check_out"):
        return parse_date(raw)
    if field in ("subtotal", "taxes", "total"):
        return parse_money(raw)
    if field == "nights":
        return int(raw)
    return raw.strip()


def _detect_currency(text: str) -> tuple[str | None, float]:
    if "R$" in text or "BRL" in text:
        return "BRL", 0.9
    if "USD" in text:
        return "USD", 0.9
    return None, 0.0


class RegexExtractor:
    name = "regex-baseline"

    def extract(self, text: str) -> ExtractionResult:
        values: dict = {}
        conf: dict[str, float] = {f: 0.0 for f in FIELD_NAMES}
        notes: list[str] = []

        for field, patterns in PATTERNS.items():
            for pat in patterns:
                m = re.search(pat, text, flags=re.IGNORECASE)
                if not m:
                    continue
                try:
                    values[field] = _convert(field, m.group(1))
                    conf[field] = 0.9
                    break
                except ValueError:
                    notes.append(f"{field}: valor inválido '{m.group(1)}'")
            if field not in values and field in FALLBACKS:
                m = re.search(FALLBACKS[field], text)
                if m:
                    values[field] = m.group(1)
                    conf[field] = 0.6

        values["currency"], conf["currency"] = _detect_currency(text)

        # Checagens cruzadas ajustam a confiança.
        st, tx, tt = values.get("subtotal"), values.get("taxes"), values.get("total")
        if None not in (st, tx, tt):
            if abs(st + tx - tt) < 0.011:
                for f in ("subtotal", "taxes", "total"):
                    conf[f] = max(conf[f], 0.97)
            else:
                notes.append("subtotal + impostos != total")
                for f in ("subtotal", "taxes", "total"):
                    conf[f] = min(conf[f], 0.5)

        ci, co, n = values.get("check_in"), values.get("check_out"), values.get("nights")
        if None not in (ci, co, n):
            delta = (date.fromisoformat(co) - date.fromisoformat(ci)).days
            if delta == n:
                for f in ("check_in", "check_out", "nights"):
                    conf[f] = max(conf[f], 0.95)
            else:
                notes.append("check-out - check-in != diárias")
                for f in ("check_in", "check_out", "nights"):
                    conf[f] = min(conf[f], 0.5)

        return ExtractionResult(InvoiceFields(**values), conf, self.name, notes)
