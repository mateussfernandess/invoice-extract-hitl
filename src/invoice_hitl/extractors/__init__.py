"""Registro de extratores disponíveis."""

from __future__ import annotations

from invoice_hitl.extractors.base import ExtractionResult, Extractor
from invoice_hitl.extractors.llm import LLMExtractor, llm_available
from invoice_hitl.extractors.regex_baseline import RegexExtractor


def available_extractors() -> list[str]:
    names = ["regex"]
    if llm_available():
        names.append("llm")
    return names


def get_extractor(name: str = "regex") -> Extractor:
    if name == "regex":
        return RegexExtractor()
    if name == "llm":
        return LLMExtractor()
    raise ValueError(f"Extrator desconhecido: {name!r}. Opções: regex, llm")


__all__ = ["ExtractionResult", "Extractor", "RegexExtractor", "LLMExtractor", "available_extractors", "get_extractor"]
