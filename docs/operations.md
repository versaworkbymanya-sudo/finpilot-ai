# Run and demonstrate the upgrade

## Local installation

Use Python 3.11 or newer, English Tesseract in PATH and Node for JavaScript tests. A Python build that supports SQLite loadable extensions is required. The tested combination used Python 3.12, SQLite, English Tesseract, FastAPI, Uvicorn and a CPU-only Ollama smoke test. Install the existing requirements including the upgrade dependencies.

```sh
python -m venv .venv
. .venv/bin/activate
python -m pip install -r python/requirements.txt
python -m pytest -q python
node --test tests/engine.test.mjs
```

For a single-user offline demonstration run Streamlit as described in the README. In authenticated Streamlit mode supply distinct role passwords. Streamlit role passwords represent shared roles. Its workspace is finance-workspace. Use the API for individual attribution.

## Authenticated deployment

Use a persistent volume for SQLite and its WAL files. Restrict database directory access to the service account. Use a single Uvicorn worker. Configure HTTPS at the reverse proxy, a 25 MiB maximum request, upstream timeouts appropriate for OCR, and trusted proxy headers. Serve the backend and its static files from the same origin. A deployment can use a different URL from the original Sites demo. Supply secrets via the host's secret manager. Keep the database, raw bearer tokens and environment files outside dist/ and Git. Back up SQLite using the SQLite backup API before an upgrade and test restoration on a copy.

To try the API locally on a Unix-like shell, generate an ephemeral administrator identity in your own terminal. The last command opens the service on loopback. The printed token is for the connected workspace sign-in form.

```sh
export FINPILOT_DB="$PWD/finpilot.sqlite3"
export FINPILOT_TOKEN="$(python -c 'import secrets; print(secrets.token_urlsafe(32))')"
export FINPILOT_IDENTITIES="$(python -c 'import os,hashlib,json; print(json.dumps([dict(user="local-reviewer",workspace="finance-workspace",role="administrator",sha256=hashlib.sha256(os.environ["FINPILOT_TOKEN"].encode()).hexdigest())]))')"
python -c 'import os; print(os.environ["FINPILOT_TOKEN"])'
unset FINPILOT_TOKEN
python -m uvicorn api:app --app-dir python --host 127.0.0.1 --port 8000 --workers 1
```

Open http://127.0.0.1:8000/backend.html. For multiple people provision separate strong random tokens and corresponding digest records. A common workspace name shares invoices. Assign accountant for editing or reviewer for decisions. Remove or rotate a digest and restart to revoke it. The static demo needs no credentials. For optional model assistance run Ollama on loopback, pull a model and set FINPILOT_OLLAMA_MODEL before starting the backend.

## Architecture

```mermaid
flowchart TD
  Browser["Connected browser"] --> API["FastAPI authentication and limits"]
  API --> WS["Workspace"]
  Streamlit["Streamlit"] --> WS
  WS --> Reader["Document readers and OCR"]
  Reader --> Model["Optional local model"]
  WS --> Graph["LangGraph supervisor"]
  Graph --> DB["SQLite records and checkpoints"]
  Graph --> Policy["Workspace policy index"]
  WS --> Exports["Report serializers"]
```

## Agent workflow

```mermaid
flowchart TD
  Read["Extract and retain evidence"] --> S["Supervisor"]
  S --> Checks["Pending validation, duplicate, PO or GST check"]
  Checks --> S
  S --> Accounting["Prepare balanced draft"]
  Accounting --> S
  S --> Case["Investigate blocking findings"]
  Case --> S
  S --> Review["Report and interrupt for human decision"]
  Review --> Correct["Accountant corrects record"]
  Correct --> Read
  Review --> Final["Reviewer approves or rejects"]
```

Routes and attempts are machine-readable decisions and timings. The model has no approval, payment or posting tools.

## Database and retention

| Tables | Purpose |
|---|---|
| invoices, config | Workspace-specific invoice snapshots, vendors, PO lines, receipt quantities, account map and configured demonstration GST rules |
| LangGraph checkpoint tables | Thread state and interrupted decisions. Corrections create a new thread linked to the invoice |
| source_documents | Legacy originals, still readable and covered by purge |
| invoice_files, file_refs | Content-addressed originals with per-invoice references |
| invoice_audit | Ordered original extraction, corrections with before/after values, reviewer actions, actor and timestamps |
| policy_chunks | Per-workspace filename, page, chunk, quoted text and local vector |

Tables and indexes are created additively when opening a workspace. Earlier invoices have historical information in checkpoints and activity logs. The dedicated audit table starts recording at upgrade. Retention hides expired records and the administrator purge in Streamlit clears expired checkpoints, originals, audit events and invoices for its workspace. Policy replacements are atomic. The Knowledge.remove administrator operation deletes indexed passages. Source text in saved case evidence follows invoice retention. A pending-review marker lets register, audit and invoice reads reconcile a completed checkpoint. If the process stops before checkpoint completion, the receipt hold persists until an authorized decision or correction on that invoice. Interrupted in-flight uploads can leave orphan checkpoints and are not a durable upload queue.

## HTTP API

For a decision or correction, set expected_revision to the updated timestamp displayed by the last register read. On HTTP 409 refresh the invoice and review the new values.

Interactive schemas are at /docs and /openapi.json on the API host. Send Authorization with a Bearer token. Every /api request is authenticated. User and workspace come from the server-side identity mapping.

| Method and route | Result |
|---|---|
| GET /api/session | Current user, role and workspace |
| GET /api/invoices | Current workspace register and execution records |
| POST /api/invoices | Multipart files, up to ten, accountant or administrator |
| POST /api/invoices/{id}/correction | Full fields, items, reason and expected_revision; accountant or administrator |
| POST /api/invoices/{id}/decision | Action approve, reject or correct, note and expected_revision; reviewer or administrator |
| GET /api/invoices/{id}/journal.csv | Approved journal export |
| GET /api/invoices/{id}/audit | Ordered invoice history |
| GET /api/analytics | Approved spend in paise and exception counts |
| GET /api/reports/{kind} | CSV, XLSX, JSON or PDF |

## Interview demonstration

1. Start the API with an empty temporary database. Open backend.html and sign in.
2. Upload dist/samples/total-mismatch.pdf and invoice-scan.png as a batch. Inspect each result. Open DEMO-1002 and inspect its mismatch, investigation and skipped accounting route.
3. Correct the total to 29500 with a reason. Save and check the draft journal. Approve as an authorized reviewer, download the journal and generate the four reports.
4. Reload, sign in again and inspect the same decision. In Streamlit, choose the same database and workspace, then open Audit centre to compare the original and corrected values. Upload a relevant text policy before processing an exception to see a cited passage.
5. In Evaluation centre, distinguish the 82 structured evaluation records from the 16 held-out ID images. The original 110 labelled examples and browser fixtures remain available.

## Reproduce verification

Run the Python and Node commands above. Run python/evaluate.py for the held-out structured metrics and python/calibrate_ocr.py for the single-font synthetic threshold experiment. Smaller time values may round to zero milliseconds. For the browser test, install Playwright and Chromium, point FINPILOT_TEST_URL at a disposable running authenticated API, set FINPILOT_TEST_TOKEN to its administrator test token and run node tests/backend-browser.cjs. Set CHROMIUM_PATH only for a separately installed Chromium executable. The test writes two synthetic invoices and downloads five files.

The deployment smoke test was local. A public HTTPS backend, host-level backups, production identity provider, real invoice evaluation and multi-worker durability require separate verification. The Python workspace charges cumulative receipt quantities under a workspace-specific SQLite write guard. Keep the database and its adjacent writer files on a local filesystem supporting SQLite locks. Retained historical approvals are imported when first opening a workspace. Reconcile previously purged approvals against opening quantities before adopting the ledger. Knowledge retrieval uses hashed word features. It can miss paraphrases. The supported analytics questions are predefined. Policy lookup, corrections, arithmetic and approvals stay anchored to actual workspace records.
