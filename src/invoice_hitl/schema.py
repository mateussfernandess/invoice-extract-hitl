"""Esquema canônico dos campos extraídos de uma fatura de hotel."""

from __future__ import annotations

from datetime import date
from typing import Any

from pydantic import BaseModel, field_validator

FIELD_NAMES: list[str] = [
    "invoice_number",
    "issue_date",
    "hotel_name",
    "guest_name",
    "check_in",
    "check_out",
    "nights",
    "currency",
    "subtotal",
    "taxes",
    "total",
]

FIELD_LABELS: dict[str, str] = {
    "invoice_number": "Nº da fatura",
    "issue_date": "Data de emissão",
    "hotel_name": "Hotel",
    "guest_name": "Hóspede",
    "check_in": "Check-in",
    "check_out": "Check-out",
    "nights": "Diárias",
    "currency": "Moeda",
    "subtotal": "Subtotal",
    "taxes": "Impostos/taxas",
    "total": "Total",
}

DATE_FIELDS = {"issue_date", "check_in", "check_out"}
MONEY_FIELDS = {"subtotal", "taxes", "total"}
INT_FIELDS = {"nights"}


class InvoiceFields(BaseModel):
    """Campos normalizados. Datas em ISO (YYYY-MM-DD), valores com 2 casas."""

    invoice_number: str | None = None
    issue_date: str | None = None
    hotel_name: str | None = None
    guest_name: str | None = None
    check_in: str | None = None
    check_out: str | None = None
    nights: int | None = None
    currency: str | None = None
    subtotal: float | None = None
    taxes: float | None = None
    total: float | None = None

    @field_validator("issue_date", "check_in", "check_out")
    @classmethod
    def _iso_date(cls, v: str | None) -> str | None:
        if v in (None, ""):
            return None
        date.fromisoformat(v)  # levanta ValueError se inválida
        return v

    @field_validator("subtotal", "taxes", "total")
    @classmethod
    def _round_money(cls, v: float | None) -> float | None:
        return None if v is None else round(float(v), 2)

    @field_validator("currency")
    @classmethod
    def _upper_currency(cls, v: str | None) -> str | None:
        return v.strip().upper() if v else None


def normalize_value(field: str, value: Any) -> Any:
    """Normaliza um valor isolado (usado em comparação e na edição manual)."""
    if value is None or (isinstance(value, str) and value.strip() == ""):
        return None
    if field in MONEY_FIELDS:
        return round(float(value), 2)
    if field in INT_FIELDS:
        return int(value)
    if field == "currency":
        return str(value).strip().upper()
    return str(value).strip()
