# FinPilot AI portfolio summary

Built FinPilot AI, an accounts payable prototype that processes batches of PDF, scanned PDF, JPG/PNG and spreadsheet invoices. The workflow extracts invoice data, validates totals, flags duplicates, matches purchase orders and receipts, applies configurable GST checks, and prepares balanced accounting drafts. Human approval unlocks journal export.

Implemented seven LangGraph workflow nodes with SQLite checkpointing for the local Python edition. Published a browser-based Sites demo with real OCR and per-visitor state. Verified 82 evaluation-labelled synthetic routing cases and used browser trials to check batch processing, exception resolution and exports.

For a live interview demo, load the sample batch. Open DEMO-1002 and compare the extracted INR 30,100 with the calculated INR 29,500. Correct it in the fictional record, rerun the checks, approve it and export the journal.
