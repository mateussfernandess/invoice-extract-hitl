"""Extrator via API da Anthropic com saída estruturada validada por pydantic.

Habilitado apenas se ANTHROPIC_API_KEY existir no ambiente.
Modelo configurável por INVOICE_LLM_MODEL (default: claude-sonnet-5-5).
"""

from __future__ import annotations

import os
from typing import Any

from pydantic import BaseModel

from invoice_hitl.extractors.base import ExtractionResult
from invoice_hitl.schema import FIELD_NAMES, InvoiceFields

DEFAULT_MODEL = "claude-sonnet-5-5"

SYSTEM_PROMPT = """Você extrai campos de faturas de hotel a partir do texto do PDF.
Regras:
- Datas no formato ISO YYYY-MM-DD.
- Valores monetários como número decimal (ex.: 1234.56), sem símbolo de moeda.
- currency: código ISO 4217 (ex.: BRL, USD).
- Se um campo não aparece no texto, devolva null; não invente.
- Para cada campo, informe em `confidence` um número entre 0 e 1 indicando
  o quanto o valor está explícito e inequívoco no texto."""


class FieldConfidence(BaseModel):
    invoice_number: float
    issue_date: float
    hotel_name: float
    guest_name: float
    check_in: float
    check_out: float
    nights: float
    currency: float
    subtotal: float
    taxes: float
    total: float


class LLMInvoiceOutput(BaseModel):
    fields: InvoiceFields
    confidence: FieldConfidence


def llm_available() -> bool:
    return bool(os.environ.get("ANTHROPIC_API_KEY"))


class LLMExtractor:
    name = "llm-anthropic"

    def __init__(self, client: Any | None = None, model: str | None = None, max_tokens: int = 4096):
        if client is None:
            if not llm_available():
                raise RuntimeError("ANTHROPIC_API_KEY não definida: extrator LLM desabilitado.")
            import anthropic

            client = anthropic.Anthropic()  # lê a chave do ambiente
        self.client = client
        self.model = model or os.environ.get("INVOICE_LLM_MODEL", DEFAULT_MODEL)
        self.max_tokens = max_tokens

    def extract(self, text: str) -> ExtractionResult:
        response = self.client.messages.parse(
            model=self.model,
            max_tokens=self.max_tokens,
            system=SYSTEM_PROMPT,
            messages=[{"role": "user", "content": f"<fatura>\n{text}\n</fatura>"}],
            output_format=LLMInvoiceOutput,
        )
        if getattr(response, "stop_reason", None) == "refusal":
            raise RuntimeError("O modelo recusou a requisição (stop_reason=refusal).")
        if getattr(response, "stop_reason", None) == "max_tokens":
            raise RuntimeError("Resposta truncada (max_tokens); aumente max_tokens.")
        parsed: LLMInvoiceOutput = response.parsed_output
        # Revalida (garante normalização mesmo com clientes mockados) e limita 0..1.
        parsed = LLMInvoiceOutput.model_validate(parsed.model_dump())
        raw_conf = parsed.confidence.model_dump()
        conf = {f: min(1.0, max(0.0, float(raw_conf.get(f, 0.0)))) for f in FIELD_NAMES}
        for f in FIELD_NAMES:  # campo nulo nunca tem confiança alta
            if getattr(parsed.fields, f) is None:
                conf[f] = 0.0
        return ExtractionResult(parsed.fields, conf, f"{self.name}:{self.model}")
