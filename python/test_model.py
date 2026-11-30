import json
import pytest
from pydantic import ValidationError
from documents import grounded_suggestions


def test_model_evidence_boundary():
    source = "Supplier North Shop. Trade name South Shop. Total 100"
    def item(field, value, passage):
        return dict(field=field, value=value, passage=passage)
    rows = [item("vendor", "North Shop", "Supplier North Shop"),
            item("vendor", "South Shop", "Trade name South Shop"),
            item("total", "100", "Total 100"),
            item("igst", "32", "Tax 32"),
            item("approve", "100", "Total 100")]
    out = grounded_suggestions(json.dumps({"suggestions": rows}), ["total", "igst", "vendor"], source)
    assert list(out) == ["total"]
    assert out["total"]["passage"] == "Total 100"
    assert "human" in out["total"]["verification"]
    with pytest.raises(ValidationError):
        grounded_suggestions('{"suggestions":[],"action":"approve"}', [], source)
