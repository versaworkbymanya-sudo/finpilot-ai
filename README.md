# FinPilot AI

FinPilot AI is Manya Shah’s accounts payable portfolio project. It takes a batch of invoices from document extraction through invoice validation, duplicate checks, purchase order and receipt matching, configured GST checks, draft accounting and reporting. A reviewer approves a balanced draft before the journal can be exported.

## Agentic upgrade branch

The original Sites demo runs JavaScript in browser storage. This branch adds a connected Python workspace, available at `/backend.html` **when served by the authenticated FastAPI service**. Raw GitHub files and a static-only host do not run Python. The existing public demo is a separate deployment.

See the [final independent review and outstanding limits](docs/final-review.md). Start with [installation, deployment and the demo](docs/operations.md), [the baseline audit and phase log](docs/upgrade.md), and [the measured synthetic evaluation](docs/synthetic-evaluation.json). The supervisor runs deterministic financial checks, uses a dedicated investigation step for blocked cases and pauses for a human reviewer. Optional local model calls supply quoted suggestions. Public-model or payment-service credentials are unnecessary.

## Public Sites edition

The files in `dist/` form the deployable web app. It runs in the visitor’s browser using JavaScript, PDF.js, Tesseract OCR, and spreadsheet readers. Vendor, purchase order, chart-of-accounts and tax examples are fictional. Invoice data stays in the same browser. The original upload preview is available for the current visit and the extracted record persists in browser storage. The browser uses simulated reviewer actions. Each browser has its own workspace.

- Open the app and run the sample batch, or download and upload multiple PDF, scanned PDF, JPG, PNG, XLSX, XLS and CSV documents at once.
- Open any invoice to inspect its fields, check evidence and review findings. To recover from a bad extraction or total mismatch, correct its fields, run checks again, then approve and export.
- Download portfolio evidence from **About the project**. Invoice reports export in CSV, Excel, JSON and PDF.
- Documents are handled as one invoice per PDF or image. Multi-page PDFs can have repeating headers but should describe one invoice. A spreadsheet can contain multiple invoices and line items grouped by vendor and invoice number. The supplied workbook and CSV show the expected columns.

For local development, from this directory run `python -m http.server 8000 --directory dist` and visit `http://localhost:8000`. The app uses browser features that require HTTPS or localhost.

## Local Python edition

`python/` implements the blueprint’s Python, Pydantic, LangGraph, SQLite and Streamlit stack. The supervisor selects existing specialist nodes and invokes exception investigation when checks fail. LangGraph interrupts for approval and uses a SQLite checkpointer so a review can resume after restart. Roles can be configured through environment variables using `python/.env.example`. Use a distinct password for each role if enabling role-based access. Administrator, accountant and reviewer share a local organization record set under the rules enforced by the application. The public link runs independently.

Prerequisites are Python 3.11+, a current browser, and Tesseract with the English model installed and available on PATH for scanned documents. Run from this directory:

```sh
python -m venv .venv
# macOS/Linux
. .venv/bin/activate
# Windows PowerShell uses .venv\Scripts\Activate.ps1
python -m pip install -r python/requirements.txt
# For a local fictional-data session only (PowerShell: $env:FINPILOT_LOCAL_DEMO="1")
export FINPILOT_LOCAL_DEMO=1
python -m streamlit run python/app.py --server.address 127.0.0.1
```

For optional language-model suggestions, install and run Ollama locally, pull a model, and set `FINPILOT_OLLAMA_MODEL` to its name in your shell. The app only displays suggestions that intersect missing fields and source text for manual verification. This optional integration requires a separately installed model. Core development and testing use no LLM calls or model API key.

## Tests and evidence

```sh
node --test tests/engine.test.mjs
python -m pytest -q python
```

The checked-in fixtures cover supported upload types, OCR, corrections, approval gating, persisted graph resume, accounting balance, duplicate checks and output serialization. Run `python tests/make_samples.py` and `node tests/make_legacy.cjs` to regenerate them. The fixture generator uses DejaVu Sans from the system font directory. See `dist/evaluation.html` for observed results and `dist/architecture.html` for workflow diagrams. The narrated-by-captions demo is in `dist/walkthrough.html`.

## Scope and known limits

OCR output depends on scan quality, fonts and English document layout. The parser works best with labelled headers, recognizable line-item rows and the supplied spreadsheet template. A page-level confidence value accompanies OCR fields and is not a calibrated field accuracy score. Configure demo GST rates and the PO/vendor registers for the scenarios you want to show. GST validation covers configured sample checks and cannot establish legal compliance, eligibility or supplier registration. The Python edition checks remaining receipts at matching and approval and records cumulative consumption per workspace. The standalone browser demo checks individual invoice quantities. The demo generates exports only. The local app is intended to run on the local machine with fictional data.

The labelled dataset is synthetic and tests the supplied forms and rules. Real-world extraction performance, company adoption, a production deployment of Python, and business savings have not been measured.
