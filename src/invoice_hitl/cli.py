"""CLI: gerar faturas, extrair para a fila de revisão e ver métricas.

Exemplos:
    python -m invoice_hitl.cli generate --n 12
    python -m invoice_hitl.cli extract --extractor regex
    python -m invoice_hitl.cli metrics
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from invoice_hitl.extractors import available_extractors, get_extractor
from invoice_hitl.generator import generate
from invoice_hitl.metrics import store_report
from invoice_hitl.pdf_text import extract_text
from invoice_hitl.store import ReviewStore

DEFAULT_INVOICES = Path("data/invoices")
DEFAULT_DB = Path("data/review.db")


def cmd_generate(args: argparse.Namespace) -> None:
    paths = generate(Path(args.out), n=args.n, seed=args.seed)
    print(f"{len(paths)} faturas fictícias geradas em {args.out}")


def cmd_extract(args: argparse.Namespace) -> None:
    extractor = get_extractor(args.extractor)
    store = ReviewStore(args.db)
    pdfs = sorted(Path(args.input).glob("*.pdf"))
    for pdf in pdfs:
        text = extract_text(pdf)
        result = extractor.extract(text)
        doc_id = store.add(str(pdf.as_posix()), text, result)
        low = result.low_confidence(args.threshold)
        print(f"[{doc_id:>3}] {pdf.name}: {len(low)} campo(s) com confiança < {args.threshold}")
    print(f"{len(pdfs)} documento(s) na fila ({extractor.name}). Extratores disponíveis: {available_extractors()}")


def cmd_metrics(args: argparse.Namespace) -> None:
    store = ReviewStore(args.db)
    print(json.dumps(store_report(store.list()), indent=2, ensure_ascii=False))


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(prog="invoice-hitl")
    sub = p.add_subparsers(dest="cmd", required=True)

    g = sub.add_parser("generate", help="gera PDFs fictícios + gabarito JSON")
    g.add_argument("--out", default=str(DEFAULT_INVOICES))
    g.add_argument("--n", type=int, default=12)
    g.add_argument("--seed", type=int, default=42)
    g.set_defaults(func=cmd_generate)

    e = sub.add_parser("extract", help="extrai campos e coloca na fila de revisão")
    e.add_argument("--input", default=str(DEFAULT_INVOICES))
    e.add_argument("--db", default=str(DEFAULT_DB))
    e.add_argument("--extractor", choices=["regex", "llm"], default="regex")
    e.add_argument("--threshold", type=float, default=0.8)
    e.set_defaults(func=cmd_extract)

    m = sub.add_parser("metrics", help="acurácia vs gabarito (automática e pós-revisão)")
    m.add_argument("--db", default=str(DEFAULT_DB))
    m.set_defaults(func=cmd_metrics)

    args = p.parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    main()
