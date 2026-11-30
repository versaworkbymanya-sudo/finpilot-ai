from documents import OCRText, document_lines, OCR_REVIEW_THRESHOLD


def test_document_conflicts_and_ocr_evidence():
    data = OCRText("Invoice number: A101\nInvoice total: 100")
    data.scores = {"Invoice number: A101":max(0,OCR_REVIEW_THRESHOLD-1)}
    rec = document_lines([(1,data,"OCR"),(2,"Invoice total: 200","PDF text")])
    assert rec["fields"]["total"] == 100
    assert "total differs across document passages." in rec["conflicts"]
    assert any(c.startswith("number OCR") for c in rec["conflicts"])
    assert rec["evidence"]["number"]["verification"] == "Unverified extraction"
