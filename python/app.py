"""Streamlit interface for the local Python/LangGraph edition."""

import hmac
from pathlib import Path
import json
import os

import pandas as pd
import streamlit as st
from reports import display_row, csv_bytes, pdf_report, excel_report

from documents import Fields, Line, document_lines, load_inputs
from workflow import DEFAULTS, EDIT_ROLE, REVIEW_ROLE, Workspace, export_journal

st.set_page_config(page_title="FinPilot AI | Local Edition", page_icon="📄", layout="wide")


def access():
    roles = ["reviewer", "accountant", "administrator"]
    passwords = {role: os.environ.get("FINPILOT_" + role.upper() + "_PASSWORD") for role in roles}
    restricted = any(passwords.values())
    if not restricted and os.environ.get("FINPILOT_LOCAL_DEMO") != "1":
        st.error("Configure role passwords or explicitly enable FINPILOT_LOCAL_DEMO=1 for local fictional data.")
        st.stop()
    if not restricted:
        st.sidebar.caption("Local demo. Use fictional data.")
        return "administrator"
    if "role" not in st.session_state:
        st.title("Sign in to FinPilot AI")
        with st.form("signin"):
            selected = st.selectbox("Role", roles)
            password = st.text_input("Workspace password", type="password")
            if st.form_submit_button("Sign in"):
                expected = passwords.get(selected)
                if expected and hmac.compare_digest(expected.encode(), password.encode()):
                    st.session_state["role"] = selected
                    st.rerun()
                st.error("The role or password is incorrect.")
        st.stop()
    if st.sidebar.button("Sign out"):
        st.session_state.pop("role", None)
        st.rerun()
    return st.session_state["role"]


@st.cache_resource(scope="session", on_release=lambda ws: ws.close())
def database(path):
    return Workspace(owner="finance-workspace", database=path)


from finance_tools import finance_summary
from knowledge import Knowledge


def invoice_panel(workspace, invoice, role):
    fields = invoice["fields"]
    st.subheader(fields.get("number") or invoice["filename"])
    st.write(f"{invoice['status']} · {invoice['filename']} · {invoice['rule_version']}")
    a, b, c, d = st.tabs(["Extracted fields", "Checks & evidence", "Review & journal", "Audit trail"])
    with a:
        st.json(fields)
        if invoice["items"]:
            st.dataframe(pd.DataFrame(invoice["items"]), hide_index=True, width="stretch")
        source = workspace.original(invoice["id"])
        if source:
            st.download_button("Download original", source, file_name=invoice["filename"], mime="application/octet-stream")
        if invoice.get("text"):
            with st.expander("Extracted document text"):
                st.text(invoice["text"])
        if invoice.get("suggestions"):
            st.info("Local model suggestions for manual verification")
            st.json(invoice["suggestions"])
    with b:
        st.dataframe(pd.DataFrame(invoice["checks"]), hide_index=True, width="stretch")
        with st.expander("Field evidence"):
            st.json(invoice["evidence"])
    with c:
        if invoice["journal"]:
            st.dataframe(pd.DataFrame(invoice["journal"]), hide_index=True, width="stretch")
            st.caption(invoice.get("classification", ""))
        if invoice["status"] == "Approved":
            journal = pd.DataFrame(export_journal(invoice, role))
            journal.insert(0, "Invoice number", fields.get("number"))
            st.download_button("Export approved journal", csv_bytes(journal), "approved-journal.csv", "text/csv")
        if invoice["status"] not in {"Approved", "Rejected"} and role in REVIEW_ROLE:
            with st.form("decision_" + invoice["id"] + invoice["updated"]):
                note = st.text_area("Reviewer note")
                col1, col2, col3 = st.columns(3)
                approve = col1.form_submit_button("Approve journal", disabled=invoice["status"] != "Draft ready")
                correct = col2.form_submit_button("Request correction")
                reject = col3.form_submit_button("Reject invoice")
                if approve or correct or reject:
                    try:
                        workspace.decide(invoice["id"], role, "approve" if approve else "correct" if correct else "reject", note, expected_revision=invoice["updated"])
                        st.rerun()
                    except (ValueError, PermissionError) as exc:
                        st.error(str(exc))
        if invoice["status"] not in {"Approved", "Rejected"} and role in EDIT_ROLE:
            with st.expander("Correct fields and rerun checks"):
                with st.form("correct_" + invoice["id"] + invoice["updated"]):
                    field_text = st.text_area("Invoice fields (JSON)", json.dumps(fields, indent=2), height=290)
                    item_text = "\n".join(" | ".join(str(line.get(k) if line.get(k) is not None else "") for k in ("description", "quantity", "unit_price", "taxable", "rate")) for line in invoice["items"])
                    items = st.text_area("Line items: description | quantity | unit price | taxable amount | GST rate", item_text)
                    if st.form_submit_button("Save and recheck"):
                        try:
                            verified = Fields.model_validate_json(field_text).model_dump()
                            result = document_lines([(1, "\n".join("Item: " + line for line in items.splitlines() if line.strip()), "Manual review")])
                            if len(result["items"]) != len([line for line in items.splitlines() if line.strip()]):
                                raise ValueError("Check the line-item format.")
                            verified_items = [Line(**{**line, "source": "Manual review"}).model_dump() for line in result["items"]]
                            workspace.correct(invoice["id"], role, verified, verified_items, expected_revision=invoice["updated"])
                            st.rerun()
                        except (ValueError, PermissionError) as exc:
                            st.error(str(exc))
    with d:
        st.dataframe(pd.DataFrame(invoice["activity"]), hide_index=True, width="stretch")


def valid_config(raw):
    cfg = json.loads(raw)
    for key in DEFAULTS:
        if key not in cfg:
            raise ValueError(f"Missing configuration key {key}.")
    if not all(isinstance(cfg[k], (int, float)) and 0 <= cfg[k] for k in ("tolerance", "poTolerance")):
        raise ValueError("Tolerances must be nonnegative numbers.")
    if not isinstance(cfg["retention"], int) or cfg["retention"] < 1:
        raise ValueError("Retention must be at least one day.")
    if not cfg["rates"] or any(not isinstance(rate, (int, float)) or not 0 <= rate <= 100 for rate in cfg["rates"]):
        raise ValueError("Check the configured GST rates.")
    if not isinstance(cfg["vendors"], list) or any(not isinstance(v, dict) or not v.get("name") or not v.get("account") for v in cfg["vendors"]):
        raise ValueError("Check each vendor name and account.")
    if not isinstance(cfg["orders"], list) or any(not isinstance(po, dict) or not po.get("number") or not po.get("vendor") or not isinstance(po.get("items"), list) or any(not isinstance(item, dict) or not item.get("description") or not isinstance(item.get("quantity"), (int,float)) or not isinstance(item.get("unitPrice"), (int,float)) for item in po["items"]) for po in cfg["orders"]):
        raise ValueError("Check the PO and receipt registers.")
    if not isinstance(cfg["accounts"], dict) or any(not cfg["accounts"].get(key) for key in DEFAULTS["accounts"]):
        raise ValueError("Check the chart of accounts.")
    return cfg


def main():
    role = access()
    ws = database(os.environ.get("FINPILOT_DB", "finpilot.sqlite3"))
    st.sidebar.title("FinPilot AI")
    st.sidebar.caption("Local Python / LangGraph edition")
    page = st.sidebar.radio("Workspace", ["Overview", "Upload", "Invoice register", "Approval centre", "Activity", "Agent control", "Supervisor activity", "Exception investigation", "Accounting drafts", "Audit centre", "Reports", "Knowledge base", "Evaluation centre", "Configuration"])
    records = ws.records()
    st.title(page)
    if page == "Overview":
        cols = st.columns(4)
        cols[0].metric("Invoices", len(records))
        cols[1].metric("Invoice value", "₹" + f"{sum((r['fields'].get('total') or 0) for r in records if r['fields'].get('currency') == 'INR'):,.2f}")
        cols[2].metric("Awaiting review", sum(r["status"] in {"Needs review", "Draft ready", "Correction requested", "Failed"} for r in records))
        cols[3].metric("Approved", sum(r["status"] == "Approved" for r in records))
        st.dataframe(pd.DataFrame(map(display_row, records)), hide_index=True, width="stretch")
    elif page == "Upload":
        files = st.file_uploader("Invoice batch", type=["pdf", "png", "jpg", "jpeg", "csv", "xlsx", "xls"], accept_multiple_files=True)
        if st.button("Process batch", disabled=not files or role not in EDIT_ROLE):
            result = []
            for index, file in enumerate(files):
                with st.spinner(f"Reading {file.name}"):
                    content = file.getvalue()
                    for source in load_inputs(file.name, content):
                        result.append(display_row(ws.process(source, content=content if len(content)<=20*1024*1024 else None)))
                st.progress((index + 1) / len(files))
            st.dataframe(pd.DataFrame(result), hide_index=True, width="stretch")
    elif page in {"Invoice register", "Approval centre"}:
        eligible = records if page == "Invoice register" else [r for r in records if r["status"] not in {"Approved", "Rejected"}]
        by_id = {record["id"]: record for record in eligible}
        if by_id:
            selection = st.selectbox("Select invoice", list(reversed(list(by_id))),
                                     format_func=lambda rid: (by_id[rid]["fields"].get("number") or by_id[rid]["filename"]) +
                                     " · " + by_id[rid]["status"] + " · " + rid[:6])
            invoice_panel(ws, by_id[selection], role)
        else:
            st.info("There are no invoices in this view.")
    elif page in {"Agent control", "Supervisor activity", "Exception investigation", "Accounting drafts", "Audit centre"}:
        for r in reversed(records):
            with st.expander(r["fields"].get("number") or r["filename"]):
                if page == "Audit centre":
                    st.json(ws.audit(r["id"]))
                elif page == "Agent control":
                    st.json({"runs": r.get("execution", []), "tools": r.get("tool_calls", []),
                             "checks": r["checks"]})
                else:
                    key = {"Supervisor activity": "routes", "Exception investigation": "investigation",
                           "Accounting drafts": "journal"}[page]
                    st.json(r.get(key, []))
    elif page == "Activity":
        events = [{"Invoice": r["fields"].get("number") or r["filename"], **event} for r in records for event in r["activity"]]
        st.dataframe(pd.DataFrame(sorted(events, key=lambda row: row["time"], reverse=True)), hide_index=True, width="stretch")
    elif page == "Reports":
        summary = finance_summary(records)
        question = st.selectbox("Question about this workspace", ["How much approved spend does each supplier have?",
                               "Which exceptions recur most often?", "How many invoices were processed?"])
        if question.startswith("How much"):
            st.json({supplier: f"INR {value/100:,.2f}" for supplier, value in summary["approved_supplier_paise"].items()})
        elif question.startswith("Which"):
            st.json(summary["exception_counts"])
        else:
            st.metric("Processed invoices", summary["invoice_count"])
        frame = pd.DataFrame(map(display_row, records))
        st.dataframe(frame, hide_index=True, width="stretch")
        if not frame.empty:
            totals = frame[frame["Currency"] == "INR"].groupby("Supplier", dropna=True)["Invoice total"].sum()
            if len(totals):
                st.bar_chart(totals)
        downloads = st.columns(4)
        downloads[0].download_button("CSV report", csv_bytes(frame), "finpilot-report.csv", "text/csv")
        downloads[1].download_button("Excel report", excel_report(frame), "finpilot-report.xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        downloads[2].download_button("JSON report", json.dumps([{"summary": display_row(r), "checks": r["checks"]} for r in records]), "finpilot-report.json", "application/json")
        downloads[3].download_button("PDF report", pdf_report(records), "finpilot-report.pdf", "application/pdf")
    elif page == "Evaluation centre":
        docs = Path(__file__).resolve().parents[1] / "docs"
        st.caption("Synthetic fixture results from the recorded evaluation run.")
        for name in ("synthetic-evaluation.json", "ocr-calibration.json"):
            st.json(json.loads((docs / name).read_text()))
    elif page == "Knowledge base":
        policies = Knowledge(ws.path, ws.owner)
        if role == "administrator":
            policy = st.file_uploader("Policy or reference document", type=["pdf", "txt", "md"])
            if policy and st.button("Index policy"):
                try:
                    count = policies.ingest(role, policy.name, policy.getvalue())
                    st.success(f"Indexed {count} passages.")
                except (ValueError, RuntimeError) as exc:
                    st.error(str(exc))
        query = st.text_input("Search policy passages")
        if query:
            matches = policies.search(query)
            if not matches:
                st.info("No supporting passage found.")
            for hit in matches:
                st.caption(f"{hit['filename']} · page {hit['page']} · passage {hit['chunk']}")
                st.text(hit["passage"])
    elif page == "Configuration":
        if role != "administrator":
            st.info("Configuration is available to administrators.")
        else:
            with st.form("configuration"):
                raw = st.text_area("Vendor, PO, chart of accounts and demo GST rules (JSON)", json.dumps(ws.config(), indent=2), height=470)
                if st.form_submit_button("Save configuration"):
                    try:
                        ws.save_config(role, valid_config(raw))
                        st.success("Configuration saved.")
                    except (ValueError, TypeError) as exc:
                        st.error(str(exc))
            st.caption("Expired invoices are omitted from the workspace.")
            if st.button("Purge expired invoice records and source files"):
                ws.purge_expired()
                st.success("Expired records cleared.")


if __name__ == "__main__":
    main()
