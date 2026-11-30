"""Replay synthetic labels and independent controlled scenarios in temporary SQLite storage."""
import json
from collections import Counter, defaultdict
from copy import deepcopy
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory

from documents import _spreadsheet, load_inputs
from workflow import Workspace, minor

ROOT = Path(__file__).resolve().parents[1]
SAMPLES = ROOT/"dist/samples"


def evaluate():
    cases = json.loads((SAMPLES/"labelled-invoice-cases.json").read_text())
    count = Counter()
    timings = defaultdict(list)
    def measure(key, ok):
        count[key+"_correct"] += int(ok)
        count[key+"_count"] += 1
    with TemporaryDirectory() as folder:
        ws = Workspace(database=str(Path(folder)/"evaluation.db"))
        for case in cases:
            v = case["values"]
            source = _spreadsheet([list(v), list(v.values())],"Labelled")[0]
            r = ws.process(source)
            if case["split"] != "evaluation":
                continue
            expected = case["label"] == "duplicate"
            found = bool(r["duplicate"])
            count["duplicate_tp"] += int(expected and found)
            count["duplicate_fp"] += int(not expected and found)
            count["duplicate_fn"] += int(expected and not found)
            measure("routing", r["status"] == case["expects"])
            for key, col in [("number","Invoice Number"),("vendor","Vendor"),("total","Invoice Total"),
                             ("taxable","Taxable Amount"),("date","Invoice Date"),("po","PO Number")]:
                measure("structured_fields",r["fields"].get(key) == (v[col] or None))
            if r["journal"]:
                measure("journal",sum(minor(x["debit"])-minor(x["credit"]) for x in r["journal"])==0)
            for step in r["execution"]:
                timings[step["step"]].append(step["duration_ms"])
                count["attempts"] += 1
                count["retries"] += int(step["attempt"] > 1)
        ws.close()
        ws = Workspace(database=str(Path(folder)/"controlled.db"))
        raw = (SAMPLES/"clean-invoice.pdf").read_bytes()
        base = load_inputs("clean-invoice.pdf",raw)[0]
        for i in range(4):
            s = deepcopy(base)
            s["fingerprint"]=s["fields"]["number"]=f"CONTROL-{i}"
            if i & 1:
                s["items"][0]["unit_price"] += 100
            if i & 2:
                s["fields"]["igst"] = 300
            r = ws.process(s)
            measure("controlled_po", (r["po_status"] == "Matched") == (not i & 1))
            gst = next(row for row in r["checks"] if row["name"]=="GST calculation")
            measure("controlled_gst", (gst["outcome"]=="pass") == (not i & 2))
        policy_cases = [("tax.txt","GST supplier registration evidence","GST registration"),
                        ("po.txt","Goods receipt confirms delivered quantities","delivered quantities"),
                        ("assets.txt","Capitalize qualifying equipment purchases","qualifying equipment")]
        for name, body, query in policy_cases:
            ws.policies.ingest("administrator",name,body.encode())
        for name, body, query in policy_cases:
            result=ws.policies.search(query)
            measure("retrieval_top1",bool(result) and result[0]["filename"]==name)
        measure("retrieval_abstention",not ws.policies.search("astronomy"))
        ws.close()
    return {"scope":"Synthetic only. Structured-field score excludes OCR.",
            "counts":dict(count),"median_step_ms":{k:median(v) for k,v in timings.items()},
            "human_correction_rate":"Unmeasured in real use. The scripted browser trial corrects one of two uploads."}


if __name__ == "__main__":
    print(json.dumps(evaluate(), indent=2))
