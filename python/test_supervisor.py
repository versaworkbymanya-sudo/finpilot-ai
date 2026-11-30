import pytest
import workflow
from test_workflow import read_sample, workspace


@pytest.mark.parametrize("failures,expected", [(1, "Draft ready"), (3, "Failed")])
def test_transient_tool_failure(monkeypatch, tmp_path, failures, expected):
    real = workflow.validation
    calls = []

    def flaky(state):
        calls.append(True)
        if len(calls) <= failures:
            state["record"]["checks"].append({"partial": True})
            raise TimeoutError()
        return real(state)

    monkeypatch.setattr(workflow, "validation", flaky)
    ws = workflow.Workspace(database=str(tmp_path / "db"))
    try:
        record = ws.process(read_sample("clean-invoice.pdf")[0])
        assert record["status"] == expected
        assert not any("partial" in row for row in record["checks"])
        runs = [r for r in record["execution"] if r["step"] == "validation"]
        assert len(runs) == min(failures + 1, 3)
        assert sum(bool(r["error"]) for r in runs) == failures
        assert record["routes"][-1]["target"] == "reporting"
        assert len({r["target"] for r in record["routes"]}) == len(record["routes"])
        if failures == 3:
            assert not record["journal"]
    finally:
        ws.close()


def test_supervisor_blocks_accounting(workspace):
    rec = workspace.process(read_sample("total-mismatch.pdf")[0])
    assert "accounting" not in [r["target"] for r in rec["routes"]]
    assert "human review" in rec["routes"][-1]["reason"]
