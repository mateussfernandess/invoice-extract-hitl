# 🧾 invoice-extract-hitl

Extração de campos de **faturas de hotel** com IA e **revisão humana (human-in-the-loop)**: o sistema extrai, atribui uma confiança a cada campo, e uma pessoa confere, corrige e aprova numa fila de revisão, com trilha de auditoria e métricas de acurácia contra um gabarito.

> ⚠️ **Todos os dados são fictícios.** As faturas são geradas por script (`generator.py`): hotéis e hóspedes têm nomes inventados, cada PDF traz a marca *"DOCUMENTO FICTICIO"* e nenhum dado real é usado.

---

## ✨ O que o projeto faz

- 🏭 **Gerador de faturas fictícias** em PDF (reportlab), em 3 layouts (PT clássico, EN moderno e um PT "compacto" mais difícil), cada uma com **gabarito JSON**.
- 📄 **Extração de texto** do PDF com `pypdf`.
- 🔌 **Extratores plugáveis** (mesma interface `extract(text) -> ExtractionResult`):
  - **Baseline regex/heurística**: roda offline, sem chave.
  - **LLM (API da Anthropic)**: saída estruturada validada com **pydantic** (`client.messages.parse`). Só fica habilitado se `ANTHROPIC_API_KEY` existir no ambiente. Modelo default `claude-sonnet-5-5`, configurável por `INVOICE_LLM_MODEL`.
- 🎯 **Confiança por campo**: no baseline, vem de heurísticas e de checagens cruzadas (subtotal + impostos = total; check-out − check-in = diárias). No LLM, o próprio modelo informa a confiança, limitada a 0..1, e campo nulo recebe zero.
- 👀 **Fila de revisão (Streamlit)**: PDF/texto ao lado dos campos, com ⚠️ nos campos de baixa confiança, para corrigir e aprovar ou rejeitar.
- 📜 **Auditoria**: quem aprovou, quando, e o que mudou (`{campo: {from, to}}`) em SQLite.
- 📊 **Métricas**: acurácia por campo e por documento (automática vs. pós-revisão) e calibração da confiança.

## 🏗️ Arquitetura

```mermaid
flowchart LR
    G[generator.py<br/>faturas fictícias] -->|PDF| P[pdf_text.py<br/>pypdf]
    G -->|gabarito JSON| M
    P -->|texto| E{Extrator}
    E -->|sem chave| R[RegexExtractor<br/>baseline]
    E -->|ANTHROPIC_API_KEY| L[LLMExtractor<br/>Anthropic + pydantic]
    R --> C[ExtractionResult<br/>campos + confiança]
    L --> C
    C --> Q[(SQLite<br/>fila de revisão)]
    Q --> UI[Streamlit<br/>revisão humana]
    UI -->|aprovar / corrigir / rejeitar| Q
    UI --> A[(audit_log)]
    Q --> M[metrics.py<br/>acurácia vs gabarito]
```

## 🚀 Como rodar (passo a passo)

Pré-requisito: Python 3.10+.

```bash
# 1. Clonar e entrar na pasta
git clone https://github.com/mateussfernandess/invoice-extract-hitl.git
cd invoice-extract-hitl

# 2. Ambiente virtual
python -m venv .venv
# Windows:
.venv\Scripts\activate
# Linux/macOS:
source .venv/bin/activate

# 3. Dependências (modo editável)
pip install -e ".[dev]"

# 4. Gerar 12 faturas fictícias + gabaritos em data/invoices/
python -m invoice_hitl.cli generate --n 12

# 5. Extrair campos e popular a fila de revisão (baseline, sem chave)
python -m invoice_hitl.cli extract --extractor regex

# 6. Abrir a fila de revisão
streamlit run app.py

# 7. Ver métricas (antes e depois da revisão humana)
python -m invoice_hitl.cli metrics
```

### 🤖 Usando o extrator LLM (opcional)

Copie `.env.example` e defina a variável no **ambiente** (o código nunca guarda a chave):

```bash
# Linux/macOS
export ANTHROPIC_API_KEY="..."
# Windows PowerShell
$env:ANTHROPIC_API_KEY = "..."

# opcional: trocar o modelo
export INVOICE_LLM_MODEL=claude-sonnet-5-5

python -m invoice_hitl.cli extract --extractor llm
```

Se o modelo recusar (`stop_reason == "refusal"`) ou a resposta vier truncada, o extrator lança um erro explícito em vez de gravar dados parciais.

### 🧪 Testes

```bash
pytest -q
```

Os testes usam o baseline e um **cliente LLM mockado**, então não fazem nenhuma chamada de rede. Eles cobrem o gerador, a extração de texto, o baseline (layouts fáceis 100% corretos e layout difícil indo para revisão), o extrator LLM (modelo configurável, normalização, confiança limitada, recusa, desabilitado sem chave), o fluxo de aprovação com auditoria e as métricas.

## 📈 Resultado de exemplo (baseline, 12 faturas, seed 42)

| Métrica | Valor |
|---|---|
| Acurácia por campo (automática) | 75,8% |
| Acurácia por documento (automática) | 66,7% |
| Precisão dos campos com confiança ≥ 0,8 | 100% |
| Taxa de erro dos campos com confiança < 0,8 | 88,9% |

A confiança separa bem acertos de erros: o que passa do limiar está certo, e quase tudo o que vai para a revisão de fato precisava de correção. Depois da revisão humana, a acurácia dos documentos aprovados chega a 100%.

## 🗂️ Estrutura de pastas

```
invoice-extract-hitl/
├── app.py                      # UI Streamlit: fila de revisão, auditoria, métricas
├── src/invoice_hitl/
│   ├── schema.py               # InvoiceFields (pydantic) + normalização
│   ├── generator.py            # faturas fictícias em PDF + gabarito JSON
│   ├── pdf_text.py             # extração de texto (pypdf)
│   ├── extractors/
│   │   ├── base.py             # interface Extractor + ExtractionResult
│   │   ├── regex_baseline.py   # baseline offline com confiança heurística
│   │   └── llm.py              # extrator Anthropic com saída estruturada
│   ├── store.py                # fila de revisão + audit_log (SQLite)
│   ├── metrics.py              # acurácia e calibração vs gabarito
│   └── cli.py                  # generate | extract | metrics
├── tests/                      # pytest (sem rede)
├── .env.example
├── pyproject.toml
└── LICENSE
```

`data/` (PDFs gerados e banco SQLite) é criado em tempo de execução e fica fora do git.

## 🧭 Próximos passos

- [ ] OCR (ex.: Tesseract) para PDFs escaneados, sem camada de texto
- [ ] Enviar o PDF como `document` para o LLM (layout visual, não só o texto)
- [ ] Destacar no PDF a origem de cada campo (bounding boxes)
- [ ] Roteamento automático: aprovar sem revisão quando todos os campos passam do limiar
- [ ] Autenticação de revisores e papéis (revisor e aprovador)
- [ ] Usar as correções humanas como conjunto de avaliação para comparar extratores e prompts
- [ ] API FastAPI e fila com Postgres para uso multiusuário

## ⚖️ Licença

[MIT](LICENSE) © 2026 Mateus Fernandes
