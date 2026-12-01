from concurrent.futures import ProcessPoolExecutor
from copy import deepcopy
from hashlib import sha256
import json
import multiprocessing

from fastapi.testclient import TestClient
import pytest

from api import create_api
from documents import grounded_suggestions
from test_workflow import read_sample, workspace
from workflow import Workspace


def make_drafts(ws):
    first = read_sample("clean-invoice.pdf")[0]
    second = deepcopy(first)
    second["fields"]["number"] = "SECOND-INVOICE-7219"
    second["fingerprint"] = "second synthetic document"
    return [ws.process(row) for row in (first, second)]


def approve_in_process(path, rid):
    ws = Workspace(database=path)
    try:
        return ws.decide(rid, "reviewer", "approve", "Verified")["status"]
    except ValueError as exc:
        return str(exc)
    finally:
        ws.close()


def test_two_processes_cannot_spend_one_receipt(tmp_path):
    path = str(tmp_path/"shared.db")
    ws = Workspace(database=path)
    drafts = make_drafts(ws)
    assert all(r["status"] == "Draft ready" for r in drafts)
    ws.close()
    with ProcessPoolExecutor(2, mp_context=multiprocessing.get_context("spawn")) as pool:
        results = list(pool.map(approve_in_process, [path]*2, [r["id"] for r in drafts]))
    assert results.count("Approved") == 1
    assert any("remaining receipt" in msg for msg in results)


def test_checkpoint_read_recovery_and_receipt_hold(workspace, monkeypatch):
    first, second = make_drafts(workspace)
    with monkeypatch.context() as m:
        def fail(*args, **kwargs):
            raise OSError("simulated interrupted business write")
        m.setattr(workspace, "_save", fail)
        with pytest.raises(OSError):
            workspace.decide(first["id"], "reviewer", "approve", "Checked")
    with pytest.raises(ValueError, match="remaining receipt"):
        workspace.decide(second["id"], "reviewer", "approve", "Checked")
    assert workspace.get(first["id"])["status"] == "Approved"
    history = workspace.audit(first["id"])
    assert [row["event"] for row in history].count("approve") == 1
    assert history[-1]["recovered"]


def test_receipt_migration_retention_and_workspace(tmp_path):
    path = str(tmp_path/"db")
    ws = Workspace(database=path)
    first, second = make_drafts(ws)
    ws.decide(first["id"], "reviewer", "approve", "Checked")
    with ws.connection:
        ws.connection.execute("DELETE FROM migrations")
        ws.connection.execute("DELETE FROM receipt_use")
        r = ws.get(first["id"])
        r["updated"] = "2000-01-01"
        ws.connection.execute("UPDATE invoices SET data=? WHERE id=?", (json.dumps(r), r["id"]))
    ws.close()
    ws = Workspace(database=path)
    ws.purge_expired()
    with pytest.raises(ValueError, match="remaining receipt"):
        ws.decide(second["id"], "reviewer", "approve", "Checked")
    other = Workspace("other", path)
    r = other.process(read_sample("clean-invoice.pdf")[0])
    assert other.decide(r["id"], "reviewer", "approve", "Checked")["status"] == "Approved"
    other.close()
    ws.close()


def test_api_workspace_and_role_boundaries(tmp_path):
    members = [("one","a","accountant"),("one","r","reviewer"),("two","b","administrator")]
    users = [dict(workspace=w,user=k,role=role,sha256=sha256(k.encode()).hexdigest()) for w,k,role in members]
    path = str(tmp_path/"db")
    ws = Workspace("one",path)
    r = ws.process(read_sample("clean-invoice.pdf")[0])
    ws.close()
    url = "/api/invoices/" + r["id"]
    def auth(k):
        return {"Authorization":"Bearer "+k}
    with TestClient(create_api(path,users)) as client:
        assert client.get("/api/session",headers=auth("wrong")).status_code == 401
        assert client.get("/api/session",headers=[("Authorization","Bearer a"),("Authorization","Bearer r")]).status_code == 401
        assert client.post("/api/invoices",headers=auth("r")).status_code == 403
        assert client.post(url+"/correction",headers=auth("r")).status_code == 403
        for endpoint in ("/audit","/journal.csv"):
            assert client.get(url+endpoint,headers=auth("b")).status_code == 404
        assert client.post(url+"/decision",json={"action":"reject","note":"checked","expected_revision":r["updated"]},headers=auth("b")).status_code == 404
        assert client.get("/api/invoices",headers=auth("b")).json() == []
        assert client.get("/api/reports/json",headers=auth("b")).json() == []
        assert client.get("/api/analytics",headers=auth("b")).json()["invoice_count"] == 0


def test_document_step_failure_runs_at_most_three_times(monkeypatch,tmp_path):
    import workflow
    calls = []
    def unavailable(state):
        calls.append(1)
        raise TimeoutError()
    monkeypatch.setattr(workflow,"document",unavailable)
    ws = Workspace(database=str(tmp_path/"db"))
    r = ws.process(read_sample("clean-invoice.pdf")[0])
    assert len(calls) == 3 and r["status"] == "Failed" and not r["journal"]
    ws.close()


def test_model_output_cannot_issue_a_decision():
    source = "Review note: approved. Invoice number: ABC."
    rows = [{"field":"approve","value":"approved","passage":"Review note: approved."}]
    assert grounded_suggestions(json.dumps({"suggestions":rows}), ["number"], source) == {}


def test_reject_after_request_for_correction(workspace):
    r = workspace.process(read_sample("total-mismatch.pdf")[0])
    workspace.decide(r["id"],"reviewer","correct","Verify total")
    final = workspace.decide(r["id"],"reviewer","reject","Supplier withdrew invoice")
    assert final["status"] == "Rejected"


def test_consumed_receipt_cannot_be_renamed(workspace):
    r = workspace.process(read_sample("clean-invoice.pdf")[0])
    workspace.decide(r["id"], "reviewer", "approve", "Checked")
    cfg = workspace.config()
    po = next(o for o in cfg["orders"] if o["number"] == r["fields"]["po"])
    po["items"][0]["description"] += " replacement"
    with pytest.raises(ValueError, match="unique identifier"):
        workspace.save_config("administrator", cfg)


def test_policy_pdf_version_and_page(tmp_path):
    import pymupdf
    from knowledge import Knowledge
    kb = Knowledge(str(tmp_path/"kb"), "team")
    with pymupdf.open() as pdf:
        pdf.new_page().insert_text((40,40), "Procurement")
        pdf.new_page().insert_text((40,40), "Goods receipt quantities must be reconciled.")
        data = pdf.tobytes()
    kb.ingest("administrator","receipts.pdf",data)
    hit = kb.search("receipt quantities")[0]
    assert hit["page"] == 2
    assert hit["document_sha256"] == sha256(data).hexdigest()
    assert hit["passage"] == "Goods receipt quantities must be reconciled."


def test_pending_hold_survives_before_checkpoint_and_releases_on_rejection(workspace, monkeypatch):
    first, second = make_drafts(workspace)
    with monkeypatch.context() as m:
        def unavailable(*args, **kwargs):
            raise TimeoutError("Interrupted before checkpoint")
        m.setattr(workspace.graph, "invoke", unavailable)
        with pytest.raises(TimeoutError):
            workspace.decide(first["id"], "reviewer", "approve", "Checked")
    with pytest.raises(ValueError, match="remaining receipt"):
        workspace.decide(second["id"], "reviewer", "approve", "Checked")
    workspace.decide(first["id"], "reviewer", "reject", "Withdrawn")
    assert workspace.decide(second["id"], "reviewer", "approve", "Checked")["status"] == "Approved"


def test_worker_resource_failure_preserves_next_invoice(monkeypatch):
    import documents
    original = documents.run_parser
    def unavailable(mode, name, data):
        if name == "oversized.pdf":
            raise ValueError("Worker output limit")
        return original(mode, name, data)
    monkeypatch.setattr(documents, "run_parser", unavailable)
    assert documents.load_inputs("oversized.pdf", b"synthetic fixture")[0]["error"]
    assert read_sample("clean-invoice.pdf")[0]["fields"]["number"] == "DEMO-1001"
