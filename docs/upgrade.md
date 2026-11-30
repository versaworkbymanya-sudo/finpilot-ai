# FinPilot AI upgrade audit and verification log

Baseline commit `3fe75b69e32836b351d5463cf48cfd3e08030c65`. Work on `upgrade/agentic-finpilot`. The existing public site uses dist/ and browser storage. The Python edition uses Streamlit, SQLite and LangGraph with a persisted human interrupt.

## Phase 1 architecture review

| Area | Existing evidence | Gap or risk |
|---|---|---|
| Document intake | PDF.js and Tesseract.js in the browser. Python uses PyMuPDF, Tesseract, Pillow, pandas and xlrd. Grouped spreadsheet records and source references exist. | Layout-dependent line recognition. Repeated conflicting PDF fields silently keep the first. No calibrated field confidence. |
| Validation and duplication | Required fields, dates, amounts, line arithmetic, fingerprints, normalized identities and similar-number checks. | Duplicate decision records only the first match. Spreadsheet row identity includes a positional index. |
| PO and GST | Vendor, unit price, quantities, available receipts, configured rates, GSTIN format and tax split. | Exact descriptions. Receipt quantities can be reused across invoices. Some missing receipt data can still yield a match. Reference policies absent. |
| Accounting and reporting | Minor-unit balancing, account map, equipment keywords, reviewer-only approval, CSV journal and four report formats. | One classification for an entire invoice. No evidence-based model-assisted classification or natural-language record queries. |
| Workflow and audit | Seven processing nodes, conditional skip of accounting, checkpointed human review, correction and retention purge. | No supervisor or dedicated investigation. Correction discards unchanged field provenance and conflicts. Process-level lock and separate checkpoint/business commits limit crash and multi-process guarantees. |
| Access and uploads | Python roles, parameterized SQL, spreadsheet export escaping, 20 MB upload limit, 30-page PDF limit, timed OCR. | Unconfigured Streamlit grants administrator. Shared role passwords lack user attribution. Workbook expansion and image decode require resource bounds. |
| Interface | Static dashboard, upload, register, reviews, activity, drafts, reports, settings, architecture and evaluation pages. Streamlit exposes a similar local workflow. | No authenticated backend connection in public demo, knowledge or policy administration, per-tool inspection, supervisor or dedicated audit views. |
| Operations | Fixtures, labelled synthetic data and README installation instructions exist. | No hosted backend, CI workflow at baseline, evaluated real-world corpus or live model evidence in existing tests. |

### Change map and phase gates

1. Record baseline here. Existing tests only. Node passed 7/7. Python passed 12/12 in 7.60 s, including real English OCR of the synthetic fixtures, checkpoint restart, correction to 29500, role checks and Streamlit screen rendering. The tests assert 110 synthetic cases (28 development and 82 evaluation), 20 duplicate flags and 50 balanced drafts. These observations apply to this checkout.
2. Extend python/workflow.py with supervisor routing, failure handling and recovery tests. Retain existing node names for interrupted reviews.
3. Extend python/documents.py and test structured grounded model suggestions, rejection and unavailability. Verify a running model separately.
4. Reuse workflow functions in typed finance tools. Extend PO, accounting, analysis and evidence tests rather than cloning the rules.
5. Add a policy ingestion/retrieval module and administrator interface. Test source anchors, isolation and irrelevant queries.
6. Extend Workspace with additive database migrations, correction history, policy-backed investigations and audit views. Exercise old databases.
7. Add an authenticated ASGI API and an optional backend mode in dist/, preserving the browser-only demo. Test the actual HTTP workflow.
8. Bound file processing, credentials, RPC permissions, retention and request volume. Test denial paths.
9. Extend tests and evaluation documentation with the synthetic benchmarks and explicit denominators.
10. Update README, diagrams, configuration, database/API/deployment documentation and a reproducible demo. Verify installation and a deployment smoke test.

Keep python/requirements.txt, python/.env.example, python/app.py, python/workflow.py, python/documents.py and dist/app.mjs as integration points. Add narrow modules and tests for tools, retrieval, migrations and API when needed. Baseline dependencies are listed in python/requirements.txt, plus Node and system English Tesseract. Later phases require a supported local model runtime, embedding/vector search and an ASGI API server with multipart support. The original dataset, vendor assets and walkthrough remain available.

## Phase 2 supervisor

The supervisor selects the next pending financial check, skips draft accounting when findings block it and routes failed extraction or exhausted transient retries to human review. Each monitored step records attempts, typed errors and elapsed time. Failed attempts discard partial mutations. The human interrupt and node name are retained for existing approval checkpoints. The suite passed 15 tests including injected transient failures, retry exhaustion and blocked accounting. Changed python/workflow.py and added python/test_supervisor.py.

## Phase 3 model assistance

python/documents.py now constrains Ollama generation to a schema of requested missing fields. The validator accepts a value with its verbatim enclosing passage, discards conflicting answers, and leaves deterministic fields untouched for human review. python/test_model.py covers unsupported values, conflicting candidates and unauthorized action keys. All 16 Python tests passed. A live CPU run of Ollama 0.40.19 and qwen2.5:0.5b returned FP-728 and its exact source passage while the stored number remained null. This single smoke test establishes connectivity and output handling only.

## Phase 4 finance tools

python/finance_tools.py provides typed, scoped register lookup, optional model selection from an explicit candidate list and approved supplier expenditure in paise. Workflow nodes record lookup results and reject a complete PO match when receipt evidence is absent. Semantic PO suggestions require reviewer verification. Streamlit reports include exception counts. The full suite passed 17 tests and the focused permissions and missing-receipt regression passed again after a field rename. Cumulative receipt consumption remains outside the existing single-invoice matching calculation.

## Phase 5 policy knowledge base

python/knowledge.py uses overlapping chunks, deterministic 512-dimensional hashed term embeddings and sqlite-vec cosine search. Results include exact normalized passages, file, page and chunk. This lightweight index depends on vocabulary overlap and has no remote model dependency. Administrators can replace or remove documents. python/app.py adds ingestion and search and python/requirements.txt pins sqlite-vec. python/test_knowledge.py exercised ranking, citations, isolation, replacement, removal and unrelated queries. All 18 Python tests passed.

## Phase 6 investigation and audit

The supervisor now selects a dedicated investigation node for blocked records. Its case file includes failed checks, recommended follow-up, candidate duplicate and policy citations retrieved for that workspace. An additive invoice_audit table records the original extraction, detailed corrections, evidence and decisions in the same transaction as the invoice write. Existing records acquire history prospectively. Corrections preserve unchanged evidence and unrelated spreadsheet conflicts. Streamlit adds specialist runs, routes, case files, journals and audit views. Changed python/workflow.py and python/app.py, and added python/test_audit.py. All 19 Python tests passed.

## Phase 7 authenticated backend

python/api.py serves role- and workspace-scoped uploads, register, review, correction, audit, analytics and exports using the existing Workspace. python/reports.py shares serializers with Streamlit. dist/backend.html and dist/backend.mjs provide a same-origin token-authenticated interface linked from the project page. Tokens live in page memory. tests/backend-browser.cjs and python/test_api.py cover local integration. The full Python suite passed 20 tests. Actual Chromium with a running Uvicorn server processed a PDF and PNG batch, corrected DEMO-1002 to INR 29,500, approved, downloaded the journal and all four reports, reauthenticated after reload and found the persisted approval. The existing Sites deployment was not modified.

## Phase 8 access and reliability

Streamlit local administrator mode now requires explicit opt-in. API middleware authenticates before multipart parsing, requires bounded write requests, limits each client to 90 requests per minute, and disables caching of API responses. python/intake_limits.py bounds Excel expansion, dimensions and worksheet counts, and validates legacy workbook signatures. Image decode has a pixel cap. Shared document blobs use content hashes; old SQLite source rows remain readable. The next review or correction reconciles a checkpointed decision after a failed invoice write. Updated app, API, extraction, workflow and tests. python/test_security.py exercised unauthorized admission, rate and file limits and an injected write failure. All 22 Python tests and the Chromium workflow passed. Deploy one API worker and configure a trusted reverse proxy for transport and external body/time limits.

## Phase 9 measured evaluation

python/evaluate.py replays the original dataset in order, measuring only the 82 evaluation records. docs/synthetic-evaluation.json records 82 correct routes, 15 true duplicate flags and zero false positives or negatives, 37 balanced journals, and 492/492 correct structured fields across six columns. Separate controlled tests yielded 4/4 PO, 4/4 GST, 3/3 top-one policy citations and one correct abstention. Execution times include local node work; they exclude queueing. python/calibrate_ocr.py measures exact invoice ID recognition on 32 generated line images. docs/ocr-calibration.json reports the development-selected minimum word score and held-out counts. Tesseract scores are heuristics. Only invoice numbers use this threshold. Missing IDs still trigger mandatory-field review. This small, single-font instrument cannot establish real-world accuracy. The evaluation centre displays the recorded evidence. Source conflicts across PDF pages now require review. python/test_evaluation.py, existing tests and Chromium passed (23 Python, 7 JS and the browser trial).

## Phase 10 delivery

README.md links installation, architecture and evaluation. docs/operations.md contains deployment, database and API documentation, diagrams, limitations and the interview walkthrough. python/.env.example documents both local demo opt-in and individual API identities. Validate a clean checkout, Python and JavaScript suites and the Chromium demo before publishing the branch. No public Python deployment is configured in the repository.
