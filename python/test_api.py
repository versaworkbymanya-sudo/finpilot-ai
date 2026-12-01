import hashlib
import json
from pathlib import Path
from fastapi.testclient import TestClient
from api import create_api

SAMPLES = Path(__file__).resolve().parents[1]/"dist/samples"


def test_http_workflow(tmp_path):
    users = [("one","a","accountant"),("one","b","reviewer"),("two","c","administrator")]
    ids = [dict(workspace=w,user=k,role=r,sha256=hashlib.sha256(k.encode()).hexdigest()) for w,k,r in users]
    with TestClient(create_api(str(tmp_path/"db"),ids)) as c:
        assert c.get("/api/session").status_code == 401
        def auth(key):
            return {"Authorization": "Bearer "+key}
        assert c.get("/backend.html").status_code == 200
        name = "total-mismatch.pdf"
        res = c.post("/api/invoices",files={"files":(name,(SAMPLES/name).read_bytes())},headers=auth("a"))
        assert res.status_code == 201, res.text
        r = res.json()[0]
        base = "/api/invoices/"+r["id"]
        assert c.get(base+"/audit",headers=auth("c")).status_code == 404
        change = dict(expected_revision=r["updated"], fields={**r["fields"],"total":29500},items=r["items"],reason="Checked original")
        corrected = c.post(base+"/correction",json=change,headers=auth("a")).json()
        assert corrected["status"] == "Draft ready"
        body = {"action":"approve","note":"Verified","expected_revision":r["updated"]}
        assert c.post(base+"/decision",json=body,headers=auth("b")).status_code == 409
        body["expected_revision"] = corrected["updated"]
        assert c.post(base+"/decision",json=body,headers=auth("a")).status_code == 403
        assert c.post(base+"/decision",json=body,headers=auth("b")).json()["status"] == "Approved"
        assert c.get(base+"/journal.csv",headers=auth("b")).content
        for ext in ("csv","xlsx","pdf","json"):
            out = c.get("/api/reports/"+ext,headers=auth("a"))
            assert out.status_code == 200 and out.content
        assert c.get(base+"/audit",headers=auth("b")).json()[-1]["actor"] == "b"
