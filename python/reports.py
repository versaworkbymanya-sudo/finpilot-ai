"""Shared invoice report serializers for Streamlit and HTTP."""
import io
import pandas as pd
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer
from reportlab.lib.styles import getSampleStyleSheet
from xml.sax.saxutils import escape


def display_row(r):
    f = r["fields"]
    return {"Invoice number": f.get("number"), "Supplier": f.get("vendor"),
            "Invoice date": f.get("date"), "Currency": f.get("currency"), "Invoice total": f.get("total"),
            "Status": r["status"], "Purchase order": r["po_status"], "Processing (ms)": r["duration"],
            "Exception": " | ".join(c["name"] for c in r["checks"] if c["outcome"] in {"review", "fail"})}


def csv_bytes(frame):
    protect = lambda value: "'" + value if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")) else value
    return frame.map(protect).to_csv(index=False).encode("utf-8-sig")


def pdf_report(records):
    buf = io.BytesIO()
    styles = getSampleStyleSheet()
    story = [Paragraph("FinPilot AI – Accounts payable report", styles["Title"])]
    for record in records:
        row = display_row(record)
        heading = " | ".join(str(row[key] or "—") for key in ["Invoice number", "Supplier", "Status"])
        detail = f"Invoice total: {row['Invoice total']} {row['Currency'] or ''}  ·  PO: {row['Purchase order']}"
        story += [Paragraph(escape(heading), styles["Heading3"]), Paragraph(escape(detail), styles["BodyText"]),
                  Paragraph(escape(row["Exception"]), styles["BodyText"]), Spacer(1, 8)]
    SimpleDocTemplate(buf).build(story)
    return buf.getvalue()


def excel_report(frame):
    excel = io.BytesIO()
    with pd.ExcelWriter(excel, engine="openpyxl") as writer:
        frame.to_excel(writer, sheet_name="Invoices", index=False)
        for row in writer.sheets["Invoices"].iter_rows():
            for cell in row:
                if cell.data_type == "f":
                    cell.data_type = "s"
    return excel.getvalue()
