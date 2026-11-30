from test_workflow import read_sample, workspace


def test_correction_retains_provenance_and_history(workspace):
    workspace.policies.ingest("administrator", "totals.md", b"Invoice total validation requires original amounts.")
    source = read_sample("total-mismatch.pdf")[0]
    r = workspace.process(source)
    issue = next(row for row in r["investigation"] if row["issue"] == "Invoice total")
    assert issue["policy_references"][0]["filename"] == "totals.md"
    edited = workspace.correct(r["id"], "accountant", {**r["fields"], "total": 29500}, r["items"], "Checked signed copy")
    assert edited["evidence"]["vendor"] == r["evidence"]["vendor"]
    assert edited["status"] == "Draft ready"
    history = workspace.audit(r["id"])
    assert history[0]["fields"]["total"] == r["fields"]["total"]
    assert history[1]["changes"]["total"] == {"before": r["fields"]["total"], "after": 29500}
    assert history[1]["reason"] == "Checked signed copy"
