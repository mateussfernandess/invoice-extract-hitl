"""Fila de revisão human-in-the-loop (Streamlit).

    streamlit run app.py
"""

from __future__ import annotations

import base64
from pathlib import Path

import pandas as pd
import streamlit as st

from invoice_hitl.metrics import store_report
from invoice_hitl.schema import FIELD_LABELS, FIELD_NAMES
from invoice_hitl.store import ReviewStore

DB_PATH = Path("data/review.db")
THRESHOLD = 0.8

st.set_page_config(page_title="Invoice HITL - revisão", layout="wide")


@st.cache_resource
def get_store() -> ReviewStore:
    return ReviewStore(DB_PATH)


store = get_store()

st.sidebar.title("🧾 Invoice HITL")
st.sidebar.caption("Faturas 100% fictícias, geradas por script.")
reviewer = st.sidebar.text_input("Revisor(a)", placeholder="seu nome ou usuário")
view = st.sidebar.radio("Tela", ["Fila de revisão", "Auditoria", "Métricas"])
status_filter = st.sidebar.selectbox("Status", ["pending", "approved", "rejected", "todos"])

docs = store.list(None if status_filter == "todos" else status_filter)

if view == "Fila de revisão":
    if not docs:
        st.info("Nenhum documento neste status. Rode `python -m invoice_hitl.cli extract` para popular a fila.")
        st.stop()

    options = {f"#{d['id']} · {Path(d['pdf_path']).name} · {d['status']}": d["id"] for d in docs}
    doc = store.get(options[st.sidebar.selectbox("Documento", list(options))])

    left, right = st.columns([1, 1])
    with left:
        st.subheader("Documento")
        pdf = Path(doc["pdf_path"])
        tab_pdf, tab_txt = st.tabs(["PDF", "Texto extraído"])
        with tab_pdf:
            if pdf.exists():
                b64 = base64.b64encode(pdf.read_bytes()).decode()
                st.markdown(
                    f'<iframe src="data:application/pdf;base64,{b64}" width="100%" height="720"></iframe>',
                    unsafe_allow_html=True,
                )
                st.caption("Se o navegador bloquear o PDF embutido, use a aba Texto extraído.")
            else:
                st.warning("PDF não encontrado no disco.")
        with tab_txt:
            st.code(doc["text"], language=None)

    with right:
        st.subheader("Campos extraídos")
        st.caption(f"Extrator: `{doc['extractor']}` · campos com confiança < {THRESHOLD} marcados com ⚠️")
        for note in doc["notes"]:
            st.warning(note)
        current = doc["final"] or doc["extracted"]
        corrected = {}
        with st.form(f"review-{doc['id']}"):
            for f in FIELD_NAMES:
                conf = doc["confidence"].get(f, 0.0)
                flag = "⚠️ " if conf < THRESHOLD else "✅ "
                val = current.get(f)
                corrected[f] = st.text_input(
                    f"{flag}{FIELD_LABELS[f]} (confiança {conf:.2f})",
                    value="" if val is None else str(val),
                    key=f"{doc['id']}-{f}",
                )
            comment = st.text_input("Comentário (opcional)")
            c1, c2 = st.columns(2)
            approve = c1.form_submit_button("✅ Aprovar", type="primary")
            reject = c2.form_submit_button("❌ Rejeitar")
        if approve or reject:
            if not reviewer.strip():
                st.error("Informe o nome do(a) revisor(a) na barra lateral.")
            else:
                try:
                    if approve:
                        changes = store.approve(doc["id"], reviewer, corrected, comment or None)
                        st.success(f"Aprovado com {len(changes)} correção(ões).")
                    else:
                        store.reject(doc["id"], reviewer, comment or "rejeitado sem comentário")
                        st.success("Documento rejeitado.")
                except ValueError as exc:
                    st.error(f"Valor inválido: {exc}")

elif view == "Auditoria":
    st.subheader("📜 Trilha de auditoria")
    log = store.audit()
    if not log:
        st.info("Nenhuma decisão registrada ainda.")
    for entry in reversed(log):
        with st.expander(f"{entry['at']} · doc #{entry['document_id']} · {entry['action']} por {entry['reviewer']}"):
            if entry["comment"]:
                st.write(f"Comentário: {entry['comment']}")
            if entry["changes"]:
                st.table(pd.DataFrame(entry["changes"]).T.rename(columns={"from": "antes", "to": "depois"}).astype(str))
            else:
                st.write("Sem alterações nos campos.")

else:
    st.subheader("📊 Acurácia vs gabarito")
    report = store_report(store.list())
    a, b = report["automatic"], report["after_review"]
    c1, c2, c3 = st.columns(3)
    c1.metric("Acurácia por campo (automática)", f"{a['field_accuracy']:.1%}")
    c2.metric("Acurácia por campo (pós-revisão)", f"{b['field_accuracy']:.1%}" if b["documents"] else "-")
    c3.metric("Docs aprovados", b["documents"])
    if a["per_field"]:
        cols = {"automática": a["per_field"]}
        if b["per_field"]:
            cols["pós-revisão"] = b["per_field"]
        df = pd.DataFrame(cols)
        df.index = [FIELD_LABELS[i] for i in df.index]
        st.bar_chart(df)
    st.json(report["calibration"])
