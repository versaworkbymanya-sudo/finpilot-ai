import json
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from documents import _spreadsheet, load_inputs
from workflow import Workspace, export_journal, minor

ROOT = Path(__file__).resolve().parents[1]
SAMPLES = ROOT / "dist/samples"


@pytest.fixture
def workspace(tmp_path):
    ws = Workspace(database=str(tmp_path / "test.sqlite3"))
    yield ws
    ws.close()


def read_sample(name):
    return load_inputs(name, (SAMPLES / name).read_bytes())


@pytest.mark.parametrize(
    ("name", "expected"),
    [("clean-invoice.pdf", ["DEMO-1001"]), ("scanned-invoice.pdf", ["DEMO-1010"]),
     ("invoice-scan.png", ["DEMO-1003"]), ("invoice-photo.jpg", ["DEMO-1004"]),
     ("invoice-template.csv", ["DEMO-1005", "DEMO-1006"]),
     ("invoice-template.xlsx", ["DEMO-1007", "DEMO-1008"]), ("invoice-legacy.xls", ["DEMO-1009"])],
)
def test_formats(workspace, name, expected):
    result = read_sample(name)
    assert [row["fields"].get("number") for row in result] == expected
    for row in result:
        record = workspace.process(row)
        assert record["status"] in {"Draft ready", "Needs review"}
        assert record["items"]
        assert record["evidence"]["number"]
        assert record["activity"][-1]["agent"] == "Reporting & exceptions"


def test_labelled_structured_cases(workspace):
    cases = json.loads((SAMPLES / "labelled-invoice-cases.json").read_text())
    assert len(cases) == 110
    counter = {"evaluation": 0, "development": 0, "duplicates": 0, "balanced": 0}
    for row in cases:
        result = workspace.process(_spreadsheet([list(row["values"]), list(row["values"].values())], "Ground truth")[0])
        assert result["status"] == row["expects"], (row["values"]["Invoice Number"], result["checks"])
        assert bool(result["duplicate"]) == (row["label"] == "duplicate")
        counter[row["split"]] += 1
        if result["duplicate"]:
            counter["duplicates"] += 1
        if result["journal"]:
            assert sum(minor(line["debit"]) - minor(line["credit"]) for line in result["journal"]) == 0
            counter["balanced"] += 1
    assert counter == {"evaluation": 82, "development": 28, "duplicates": 20, "balanced": 50}


def test_approval_and_checkpoint_after_restart(tmp_path):
    path = str(tmp_path / "resume.sqlite3")
    first = Workspace(database=path)
    ready = first.process(read_sample("clean-invoice.pdf")[0], content=b"sample document")
    assert ready["status"] == "Draft ready"
    with pytest.raises(ValueError):
        export_journal(ready, "accountant")
    first.close()
    second = Workspace(database=path)
    with pytest.raises(PermissionError):
        second.decide(ready["id"], "accountant", "approve", "")
    approved = second.decide(ready["id"], "reviewer", "approve", "Checked")
    assert approved["status"] == "Approved"
    assert approved["decision"]["note"] == "Checked"
    assert second.original(approved["id"]) == b"sample document"
    assert len(export_journal(approved, "accountant")) == 4
    with pytest.raises(ValueError):
        second.decide(approved["id"], "reviewer", "approve", "")
    assert len(second.records()) == 1
    second.close()


def test_exception_correction_and_resume(workspace):
    mismatch = workspace.process(read_sample("total-mismatch.pdf")[0])
    assert mismatch["status"] == "Needs review"
    with pytest.raises(ValueError):
        workspace.decide(mismatch["id"], "reviewer", "approve", "")
    requested = workspace.decide(mismatch["id"], "reviewer", "correct", "Please confirm the total.")
    assert requested["status"] == "Correction requested"
    corrected = workspace.correct(requested["id"], "accountant", {**requested["fields"], "total": 29500}, requested["items"])
    assert corrected["status"] == "Draft ready"
    assert corrected["id"] == requested["id"]
    assert len(corrected["activity"]) > len(requested["activity"])
    assert workspace.decide(corrected["id"], "reviewer", "approve", "")["status"] == "Approved"


def test_bad_file_does_not_block_next_file(workspace):
    broken = workspace.process(load_inputs("bad.pdf", b"not a pdf")[0])
    good = workspace.process(read_sample("clean-invoice.pdf")[0])
    assert (broken["status"], good["status"]) == ("Failed", "Draft ready")


def test_streamlit_screens(monkeypatch, tmp_path):
    monkeypatch.setenv("FINPILOT_LOCAL_DEMO", "1")
    monkeypatch.setenv("FINPILOT_DB", str(tmp_path / "ui.sqlite3"))
    for role in ("REVIEWER", "ACCOUNTANT", "ADMINISTRATOR"):
        monkeypatch.delenv("FINPILOT_" + role + "_PASSWORD", raising=False)
    ui = AppTest.from_file(str(ROOT / "python/app.py")).run()
    assert not ui.exception
    for page in ("Upload", "Invoice register", "Approval centre", "Activity", "Reports", "Configuration"):
        ui.sidebar.radio[0].set_value(page).run()
        assert not ui.exception, (page, ui.exception)
