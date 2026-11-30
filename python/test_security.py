import hashlib
import io
from fastapi.testclient import TestClient
from PIL import Image
from api import create_api
from documents import load_inputs


def test_admission_and_file_limits(tmp_path):
    ident = dict(user="u", workspace="w", role="administrator",sha256=hashlib.sha256(b"example").hexdigest())
    with TestClient(create_api(str(tmp_path/"db"), [ident])) as client:
        h = {"Authorization":"Bearer example","Content-Length":str(30*1024*1024)}
        assert client.post("/api/invoices",headers=h).status_code == 413
        assert client.post("/api/invoices").status_code == 401
        for _ in range(88):
            client.get("/api/session")
        assert client.get("/api/session").status_code == 429
    buffer = io.BytesIO()
    Image.new("RGB",(10,10)).save(buffer,"GIF")
    assert "error" in load_inputs("test.png",buffer.getvalue())[0]
    assert "error" in load_inputs("test.xls",b"invalid")[0]
    assert "error" in load_inputs("test.csv",b"Vendor,Invoice Number\n"+b"Test,1\n"*2501)[0]


def test_recover_after_checkpoint_before_business_commit(tmp_path, monkeypatch):
    import pytest
    from workflow import Workspace
    from test_workflow import read_sample
    path = str(tmp_path/"recovery.db")
    ws = Workspace(database=path)
    r = ws.process(read_sample("clean-invoice.pdf")[0])
    def fail(*args, **kwargs):
        raise OSError("Injected failure")
    monkeypatch.setattr(ws, "_save", fail)
    with pytest.raises(OSError):
        ws.decide(r["id"], "reviewer", "approve", "Original review")
    ws.close()
    resumed = Workspace(database=path)
    with pytest.raises(ValueError):
        resumed.decide(r["id"], "reviewer", "reject", "Second submission")
    assert resumed.get(r["id"])["status"] == "Approved"
    assert resumed.audit(r["id"])[-1]["recovered"]
    resumed.close()
