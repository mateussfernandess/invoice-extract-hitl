"""Interface plugável de extratores."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol

from invoice_hitl.schema import FIELD_NAMES, InvoiceFields


@dataclass
class ExtractionResult:
    fields: InvoiceFields
    confidence: dict[str, float]
    extractor: str
    notes: list[str] = field(default_factory=list)

    def low_confidence(self, threshold: float = 0.8) -> list[str]:
        return [f for f in FIELD_NAMES if self.confidence.get(f, 0.0) < threshold]


class Extractor(Protocol):
    name: str

    def extract(self, text: str) -> ExtractionResult: ...
