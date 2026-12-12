import json
from types import SimpleNamespace

import pytest

from invoice_hitl.extractors import RegexExtractor, available_extractors, get_extractor
from invoice_hitl.extractors.llm import LLMExtractor, LLMInvoiceOutput
from invoice_hitl.extractors.regex_baseline import parse_money
from invoice_hitl.generator import FICTITIOUS_MARK
from invoice_hitl.metrics import accuracy, load_truth, store_report
from invoice_hitl.pdf_text import extract_text
from invoice_hitl.schema import FIELD_NAMES
from invoice_hitl.store import ReviewStore


# ---------- gerador ----------
def test_generator_creates_pdf_and_truth(invoices_dir):
    pdfs = sorted(invoices_dir.glob("*.pdf"))
    assert len(pdfs) == 9
    gt = json.loads(pdfs[0].with_suffix(".json").read_text(encoding="utf-8"))
    assert gt["fictitious"] is True
    assert set(gt["fields"]) == set(FIELD_NAMES)
    f = gt["fields"]
    assert round(f["subtotal"] + f["taxes"], 2) == f["total"]


def test_pdf_text_contains_fictitious_mark(invoices_dir):
    text = extract_text(next(invoices_dir.glob("*.pdf")))
    assert FICTITIOUS_MARK in text
    assert "Ficticio" in text


# ---------- baseline ----------
@pytest.mark.parametrize("raw,expected", [("1.234,56", 1234.56), ("1,234.56", 1234.56), ("99,90", 99.9)])
def test_parse_money(raw, expected):
    assert parse_money(raw) == expected


def test_regex_extracts_easy_templates_perfectly(invoices_dir):
    ex = RegexExtractor()
    for pdf in sorted(invoices_dir.glob("*.pdf")):
        gt = json.loads(pdf.with_suffix(".json").read_text(encoding="utf-8"))
        if gt["template"] == "pt_compact":
            continue
        res = ex.extract(extract_text(pdf))
        assert res.fields.model_dump() == gt["fields"], pdf.name
        assert all(c >= 0.8 for c in res.confidence.values())


def test_regex_flags_hard_template_with_low_confidence(invoices_dir):
    ex = RegexExtractor()
    for pdf in sorted(invoices_dir.glob("*.pdf")):
        gt = json.loads(pdf.with_suffix(".json").read_text(encoding="utf-8"))
        if gt["template"] != "pt_compact":
            continue
        res = ex.extract(extract_text(pdf))
        low = res.low_confidence(0.8)
        assert low, "layout difícil deveria gerar campos para revisão"
        # campos não encontrados têm confiança zero
        for f in FIELD_NAMES:
            if getattr(res.fields, f) is None:
                assert res.confidence[f] == 0.0


def test_cross_check_lowers_confidence_on_inconsistent_totals():
    text = "Subtotal: R$ 100,00\nImpostos e taxas: R$ 10,00\nTOTAL: R$ 999,00\nR$"
    res = RegexExtractor().extract(text)
    assert res.confidence["total"] <= 0.5
    assert any("total" in n for n in res.notes)


# ---------- LLM (mock, sem rede) ----------
class FakeMessages:
    def __init__(self, parsed, stop_reason="end_turn"):
        self.parsed, self.stop_reason, self.calls = parsed, stop_reason, []

    def parse(self, **kwargs):
        self.calls.append(kwargs)
        return SimpleNamespace(parsed_output=self.parsed, stop_reason=self.stop_reason)


def _fake_client(parsed, stop_reason="end_turn"):
    return SimpleNamespace(messages=FakeMessages(parsed, stop_reason))


def _llm_output(fields, conf=0.93):
    return LLMInvoiceOutput.model_validate({"fields": fields, "confidence": {f: conf for f in FIELD_NAMES}})


def test_llm_extractor_with_mock_client(invoices_dir, monkeypatch):
    monkeypatch.setenv("INVOICE_LLM_MODEL", "modelo-de-teste")
    pdf = sorted(invoices_dir.glob("*.pdf"))[2]
    truth = load_truth(pdf)
    client = _fake_client(_llm_output(truth))
    res = LLMExtractor(client=client).extract(extract_text(pdf))
    assert res.fields.model_dump() == truth
    assert res.extractor == "llm-anthropic:modelo-de-teste"
    call = client.messages.calls[0]
    assert call["model"] == "modelo-de-teste"
    assert call["output_format"] is LLMInvoiceOutput
    assert "Ficticio" in call["messages"][0]["content"]


def test_llm_null_fields_get_zero_confidence_and_clamped():
    fields = {f: None for f in FIELD_NAMES} | {"invoice_number": "FIC-2026-00001"}
    out = LLMInvoiceOutput.model_validate({"fields": fields, "confidence": {f: 1.7 for f in FIELD_NAMES}})
    res = LLMExtractor(client=_fake_client(out), model="m").extract("texto")
    assert res.confidence["invoice_number"] == 1.0
    assert res.confidence["total"] == 0.0


def test_llm_refusal_raises():
    out = _llm_output({f: None for f in FIELD_NAMES})
    with pytest.raises(RuntimeError, match="recusou"):
        LLMExtractor(client=_fake_client(out, stop_reason="refusal"), model="m").extract("x")


def test_llm_disabled_without_key(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    assert available_extractors() == ["regex"]
    with pytest.raises(RuntimeError):
        get_extractor("llm")


# ---------- fila de revisão, auditoria e métricas ----------
def test_review_flow_with_audit_and_metrics(invoices_dir):
    store = ReviewStore(":memory:")
    ex = RegexExtractor()
    for pdf in sorted(invoices_dir.glob("*.pdf")):
        store.add(pdf.as_posix(), extract_text(pdf), ex.extract(extract_text(pdf)))
    docs = store.list("pending")
    assert len(docs) == 9

    before = store_report(store.list())["automatic"]["field_accuracy"]
    assert 0.5 < before < 1.0  # baseline acerta muito, mas não tudo

    # revisor corrige cada documento usando o gabarito (simulando a pessoa)
    for doc in docs:
        truth = load_truth(doc["pdf_path"])
        store.approve(doc["id"], "revisora.teste", truth, comment="conferido")

    report = store_report(store.list())
    assert report["after_review"]["field_accuracy"] == 1.0
    assert report["after_review"]["documents"] == 9

    log = store.audit()
    assert len(log) == 9 and all(e["reviewer"] == "revisora.teste" for e in log)
    assert any(e["changes"] for e in log), "correções do layout difícil devem aparecer na auditoria"
    changed = next(e for e in log if e["changes"])
    some_field = next(iter(changed["changes"].values()))
    assert set(some_field) == {"from", "to"}


def test_approve_requires_reviewer_and_valid_values(invoices_dir):
    store = ReviewStore(":memory:")
    pdf = next(invoices_dir.glob("*.pdf"))
    doc_id = store.add(pdf.as_posix(), "t", RegexExtractor().extract(extract_text(pdf)))
    with pytest.raises(ValueError):
        store.approve(doc_id, "   ", {})
    with pytest.raises(ValueError):
        store.approve(doc_id, "ana", {"check_in": "31/02/2026"})
    store.reject(doc_id, "ana", "ilegível")
    assert store.get(doc_id)["status"] == "rejected"


def test_accuracy_helper():
    truth = {f: None for f in FIELD_NAMES} | {"total": 10.0, "guest_name": "Fulano Ficticio"}
    pred = dict(truth) | {"guest_name": "fulano ficticio", "total": "10.00"}
    r = accuracy([(pred, truth)])
    assert r["field_accuracy"] == 1.0 and r["document_accuracy"] == 1.0
