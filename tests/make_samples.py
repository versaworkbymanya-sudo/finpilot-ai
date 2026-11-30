import csv
import json
from pathlib import Path
from datetime import date, timedelta

from openpyxl import Workbook
from PIL import Image, ImageDraw, ImageFont
from reportlab.pdfgen import canvas

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "dist" / "samples"
OUT.mkdir(parents=True, exist_ok=True)
HEADERS = ["Vendor", "Supplier GSTIN", "Buyer", "Buyer GSTIN", "Invoice Number",
           "Invoice Date", "PO Number", "Place of supply", "Currency", "Taxable Amount",
           "GST Rate", "CGST", "SGST", "IGST", "Invoice Total", "Item Description",
           "Quantity", "Unit Price", "Line Amount", "Item Tax Rate"]
VENDORS = [
    ("Meridian Office Supply", "23AAAAA1000A1Z1", "PO-2401", "Desk organizers", 10, 1200),
    ("Indigo Cloud Services", "27BBBBB2000B1Z2", "PO-2402", "Cloud subscription", 1, 25000),
    ("Kaveri Printworks", "23CCCCC3000C1Z3", "PO-2403", "Printed brochures", 20, 500),
]


def row(number, vendor=0, *, total_error=0, po=None):
    name, gst, order, item, quantity, price = VENDORS[vendor]
    subtotal = quantity * price
    gst_share = subtotal * 0.09 if vendor != 1 else 0
    interstate = subtotal * 0.18 if vendor == 1 else 0
    return [name, gst, "Bluebird Retail Studio", "23DDDDD4000D1Z4",
            number, "2026-11-27", po or order, "23", "INR", subtotal, 18,
            gst_share, gst_share, interstate, subtotal + gst_share * 2 + interstate + total_error,
            item, quantity, price, subtotal, 18]


def text_lines(data):
    lines = [f"{key}: {value}" for key, value in zip(HEADERS[:15], data[:15]) if value != ""]
    lines += ["", "Description   Qty   Unit price   Line amount   GST"]
    lines += [f"{data[15]}   {data[16]}   {data[17]}   {data[18]}   {data[19]}%"]
    return lines


def pdf(path, data):
    invoice = canvas.Canvas(str(path), pagesize=(595, 842), invariant=True)
    invoice.setFillColorRGB(.11, .16, .29)
    invoice.setFont("Helvetica-Bold", 26)
    invoice.drawString(48, 780, "TAX INVOICE")
    invoice.setFont("Helvetica", 13)
    for index, line in enumerate(text_lines(data)):
        invoice.drawString(48, 739 - index * 24, line)
    invoice.save()


def raster(path, data):
    image = Image.new("RGB", (1300, 1500), "white")
    draw = ImageDraw.Draw(image)
    regular = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 33)
    bold = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 59)
    draw.text((74, 57), "TAX INVOICE", font=bold, fill="#152540")
    for index, line in enumerate(text_lines(data)):
        draw.text((74, 165 + index * 63), line, font=regular, fill="#101923")
    image.save(path, dpi=(150, 150), quality=94)


def image_pdf(path, source):
    invoice = canvas.Canvas(str(path), pagesize=(660, 760), invariant=True)
    invoice.drawImage(str(source), 0, 0, width=660, height=760)
    invoice.save()


def generate():
    pdf(OUT / "clean-invoice.pdf", row("DEMO-1001"))
    pdf(OUT / "total-mismatch.pdf", row("DEMO-1002", 1, total_error=600))
    raster(OUT / "invoice-scan.png", row("DEMO-1003", 2))
    raster(OUT / "invoice-photo.jpg", row("DEMO-1004", 1))
    scan = OUT / "temp-scan.png"
    raster(scan, row("DEMO-1010", 2))
    image_pdf(OUT / "scanned-invoice.pdf", scan)
    scan.unlink()
    with (OUT / "invoice-template.csv").open("w", newline="", encoding="utf-8-sig") as handle:
        csv.writer(handle).writerows([HEADERS, row("DEMO-1005", 0), row("DEMO-1006", 2, po="PO-9999")])
    workbook = Workbook()
    workbook.active.title = "Invoices"
    for record in [HEADERS, row("DEMO-1007", 1), row("DEMO-1008", 2)]:
        workbook.active.append(record)
    workbook.save(OUT / "invoice-template.xlsx")

    cases = []
    for kind, count in {"normal": 50, "missing": 20, "calculation": 20, "duplicate": 20}.items():
        for index in range(count):
            number = f"EVAL-{kind.upper()}-{index+1:03d}" if kind != "duplicate" else f"EVAL-NORMAL-{index+1:03d}"
            data = row(number, index % 3, total_error=500 if kind == "calculation" else 0)
            data[5] = (date(2026, 9, 1) + timedelta(days=index)).isoformat()
            if kind == "missing":
                data[5] = ""
            cases.append({"label": kind, "split": "development" if index % 4 == 0 else "evaluation",
                          "expects": "Draft ready" if kind == "normal" else "Needs review",
                          "values": dict(zip(HEADERS, data))})
    (OUT / "labelled-invoice-cases.json").write_text(json.dumps(cases, indent=2) + "\n", encoding="utf-8")
    (OUT / "reference-registers.json").write_text(json.dumps({
        "vendors": [{"name": f"Example Vendor {i+1:02d}", "account": "6000"} for i in range(20)],
        "purchaseOrders": [{"number": f"EVAL-PO-{i+1:03d}", "vendor": f"Example Vendor {i%20+1:02d}",
                            "description": "Office supplies", "unitPriceINR": 200 + 10*i, "quantity": 4 + i % 6,
                            "received": 4 + i % 6} for i in range(50)],
        "chartOfAccounts": ["1500 Equipment", "6000 Operating expenses", "1310 Input CGST", "1320 Input SGST", "1330 Input IGST", "2100 Accounts payable"],
        "taxRules": {"version": "DEMO-INR-1", "effectiveDate": "2026-01-01", "rates": [0, 5, 12, 18, 28], "source": "Synthetic demo configuration"}
    }, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    generate()
