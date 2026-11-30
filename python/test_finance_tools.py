import pytest
from finance_tools import Lookup, lookup, finance_summary
from test_workflow import read_sample, workspace


def test_tool_scope_and_receipts(workspace):
    with pytest.raises(PermissionError):
        lookup({}, {}, "Document intelligence", Lookup(registry="accounts", key="asset"))
    source = read_sample("clean-invoice.pdf")[0]
    cfg = workspace.config()
    order = next(x for x in cfg["orders"] if x["number"] == source["fields"]["po"])
    order["items"][0].pop("received")
    workspace.save_config("administrator", cfg)
    r = workspace.process(source)
    assert r["po_status"] == "Partially matched" and not r["journal"]
    assert any(t["tool"] == "orders" for t in r["tool_calls"])
    assert finance_summary([r])["approved_supplier_paise"] == {}
