"""Gerador de faturas de hotel FICTÍCIAS em PDF + gabarito JSON.

Todos os nomes de hotéis e hóspedes são inventados a partir de listas
sintéticas e cada PDF traz a marca "DOCUMENTO FICTÍCIO".
"""

from __future__ import annotations

import json
import random
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

HOTEL_PREFIX = ["Pousada", "Hotel", "Residencial", "Grand Hotel", "Estalagem"]
HOTEL_NAME = [
    "Vento Azul", "Serra Imaginaria", "Mare Ficticia", "Lago de Cristal",
    "Colina Dourada", "Ipe Lunar", "Recanto Nebuloso", "Farol Inventado",
]
FIRST_NAMES = ["Alvira", "Brenor", "Cassiel", "Dalvina", "Eurico", "Floriza", "Gildo", "Heloar", "Isaura", "Jovelino"]
LAST_NAMES = ["Valtrino", "Albuquerna", "Montesquia", "Lunardes", "Pedravilha", "Quintarelo", "Sorvanha", "Tavorim"]
ITEMS = [
    ("Diaria apto standard", 280.0, 520.0),
    ("Diaria apto luxo", 540.0, 980.0),
]
EXTRAS = [("Frigobar", 20.0, 140.0), ("Lavanderia", 30.0, 90.0), ("Restaurante", 45.0, 320.0), ("Estacionamento", 25.0, 60.0)]

TEMPLATES = ("pt_classic", "en_modern", "pt_compact")
FICTITIOUS_MARK = "DOCUMENTO FICTICIO - gerado por script para demonstracao"


@dataclass
class Line:
    description: str
    qty: int
    unit: float

    @property
    def amount(self) -> float:
        return round(self.qty * self.unit, 2)


def fmt_brl(v: float) -> str:
    s = f"{v:,.2f}"  # 1,234.56
    return s.replace(",", "X").replace(".", ",").replace("X", ".")


def fmt_usd(v: float) -> str:
    return f"{v:,.2f}"


def make_invoice(rng: random.Random, idx: int) -> dict:
    template = TEMPLATES[idx % len(TEMPLATES)]
    currency = "USD" if template == "en_modern" else "BRL"
    check_in = date(2026, 1, 1) + timedelta(days=rng.randint(0, 300))
    nights = rng.randint(1, 7)
    check_out = check_in + timedelta(days=nights)
    issue = check_out
    desc, lo, hi = rng.choice(ITEMS)
    lines = [Line(desc, nights, round(rng.uniform(lo, hi), 2))]
    for d, elo, ehi in rng.sample(EXTRAS, rng.randint(0, 2)):
        lines.append(Line(d, 1, round(rng.uniform(elo, ehi), 2)))
    subtotal = round(sum(l.amount for l in lines), 2)
    taxes = round(subtotal * rng.choice([0.05, 0.10, 0.12]), 2)
    total = round(subtotal + taxes, 2)
    hotel = f"{rng.choice(HOTEL_PREFIX)} {rng.choice(HOTEL_NAME)} (Ficticio)"
    guest = f"{rng.choice(FIRST_NAMES)} {rng.choice(LAST_NAMES)}"
    number = f"FIC-{2026}-{idx + 1:05d}"
    truth = {
        "invoice_number": number,
        "issue_date": issue.isoformat(),
        "hotel_name": hotel,
        "guest_name": guest,
        "check_in": check_in.isoformat(),
        "check_out": check_out.isoformat(),
        "nights": nights,
        "currency": currency,
        "subtotal": subtotal,
        "taxes": taxes,
        "total": total,
    }
    return {"template": template, "truth": truth, "lines": lines}


def _draw_pt_classic(c: canvas.Canvas, inv: dict) -> None:
    t = inv["truth"]
    br = lambda iso: date.fromisoformat(iso).strftime("%d/%m/%Y")  # noqa: E731
    y = 800
    c.setFont("Helvetica-Bold", 16)
    c.drawString(50, y, "FATURA DE HOSPEDAGEM"); y -= 30
    c.setFont("Helvetica", 11)
    for txt in [
        f"Hotel: {t['hotel_name']}",
        f"No da fatura: {t['invoice_number']}",
        f"Emissao: {br(t['issue_date'])}",
        f"Hospede: {t['guest_name']}",
        f"Check-in: {br(t['check_in'])}",
        f"Check-out: {br(t['check_out'])}",
        f"Diarias: {t['nights']}",
    ]:
        c.drawString(50, y, txt); y -= 18
    y -= 10
    c.setFont("Helvetica-Bold", 11)
    c.drawString(50, y, "Descricao"); c.drawString(300, y, "Qtd"); c.drawString(360, y, "Unit."); c.drawString(450, y, "Valor"); y -= 18
    c.setFont("Helvetica", 11)
    for ln in inv["lines"]:
        c.drawString(50, y, ln.description); c.drawString(300, y, str(ln.qty))
        c.drawString(360, y, fmt_brl(ln.unit)); c.drawString(450, y, fmt_brl(ln.amount)); y -= 18
    y -= 10
    c.drawString(300, y, f"Subtotal: R$ {fmt_brl(t['subtotal'])}"); y -= 18
    c.drawString(300, y, f"Impostos e taxas: R$ {fmt_brl(t['taxes'])}"); y -= 18
    c.setFont("Helvetica-Bold", 12)
    c.drawString(300, y, f"TOTAL: R$ {fmt_brl(t['total'])}")


def _draw_en_modern(c: canvas.Canvas, inv: dict) -> None:
    t = inv["truth"]
    y = 800
    c.setFont("Helvetica-Bold", 18)
    c.drawString(50, y, "HOTEL INVOICE"); y -= 28
    c.setFont("Helvetica", 11)
    for txt in [
        f"Property: {t['hotel_name']}",
        f"Invoice No. {t['invoice_number']}",
        f"Issued on {t['issue_date']}",
        f"Guest name: {t['guest_name']}",
        f"Arrival: {t['check_in']}   Departure: {t['check_out']}",
        f"Nights: {t['nights']}",
    ]:
        c.drawString(50, y, txt); y -= 18
    y -= 10
    for ln in inv["lines"]:
        c.drawString(50, y, f"{ln.description} x{ln.qty}"); c.drawString(420, y, f"USD {fmt_usd(ln.amount)}"); y -= 18
    y -= 10
    c.drawString(300, y, f"Subtotal USD {fmt_usd(t['subtotal'])}"); y -= 18
    c.drawString(300, y, f"Taxes USD {fmt_usd(t['taxes'])}"); y -= 18
    c.setFont("Helvetica-Bold", 12)
    c.drawString(300, y, f"Amount due USD {fmt_usd(t['total'])}")


def _draw_pt_compact(c: canvas.Canvas, inv: dict) -> None:
    """Layout 'difícil': rótulos alternativos que o baseline nem sempre cobre."""
    t = inv["truth"]
    br = lambda iso: date.fromisoformat(iso).strftime("%d.%m.%Y")  # noqa: E731
    y = 800
    c.setFont("Helvetica-Bold", 14)
    c.drawString(50, y, f"{t['hotel_name']} - Nota de servicos de hospedagem"); y -= 26
    c.setFont("Helvetica", 10)
    for txt in [
        f"Documento {t['invoice_number']} | emitido em {br(t['issue_date'])}",
        f"Hospedado(a): {t['guest_name']}",
        f"Entrada {br(t['check_in'])} / Saida {br(t['check_out'])} ({t['nights']} noites)",
    ]:
        c.drawString(50, y, txt); y -= 16
    y -= 8
    for ln in inv["lines"]:
        c.drawString(50, y, f"{ln.qty} x {ln.description} .... {fmt_brl(ln.amount)}"); y -= 16
    y -= 8
    c.drawString(300, y, f"Servicos: {fmt_brl(t['subtotal'])}"); y -= 16
    c.drawString(300, y, f"ISS/Taxas: {fmt_brl(t['taxes'])}"); y -= 16
    c.setFont("Helvetica-Bold", 11)
    c.drawString(300, y, f"Total geral (BRL): {fmt_brl(t['total'])}")


DRAWERS = {"pt_classic": _draw_pt_classic, "en_modern": _draw_en_modern, "pt_compact": _draw_pt_compact}


def render_pdf(inv: dict, path: Path) -> None:
    c = canvas.Canvas(str(path), pagesize=A4)
    DRAWERS[inv["template"]](c, inv)
    c.setFont("Helvetica-Oblique", 8)
    c.drawString(50, 40, FICTITIOUS_MARK)
    c.save()


def generate(out_dir: Path, n: int = 12, seed: int = 42) -> list[Path]:
    """Gera `n` PDFs + `<nome>.json` com o gabarito em `out_dir`."""
    out_dir.mkdir(parents=True, exist_ok=True)
    rng = random.Random(seed)
    paths = []
    for i in range(n):
        inv = make_invoice(rng, i)
        pdf = out_dir / f"fatura_{i + 1:03d}.pdf"
        render_pdf(inv, pdf)
        gt = {"template": inv["template"], "fictitious": True, "fields": inv["truth"]}
        pdf.with_suffix(".json").write_text(json.dumps(gt, ensure_ascii=False, indent=2), encoding="utf-8")
        paths.append(pdf)
    return paths
