import pytest
from knowledge import Knowledge


def test_citations_isolation_and_replacement(tmp_path):
    path = str(tmp_path / "kb.db")
    kb = Knowledge(path, "one")
    with pytest.raises(PermissionError):
        kb.ingest("reviewer", "gst.txt", b"Tax")
    kb.ingest("administrator", "gst.txt", b"Retain the GST invoice and supplier registration evidence.")
    kb.ingest("administrator", "po.md", b"Obtain a goods receipt before approving purchase quantities.")
    assert kb.search("purchase receipt")[0]["filename"] == "po.md"
    result = kb.search("supplier registration")[0]
    assert result["filename"] == "gst.txt" and result["page"] == 1 and "registration" in result["passage"]
    assert kb.search("unicorn") == Knowledge(path, "two").search("purchase receipt") == []
    kb.ingest("administrator", "gst.txt", b"Updated archive procedure")
    assert not kb.search("registration")
    kb.remove("administrator", "po.md")
    assert not kb.search("receipt")
