"""Durable decimal quantities charged to a workspace's purchase order receipts."""
from collections import defaultdict
from decimal import Decimal
import json

from documents import normal


def quantities(record):
    result = defaultdict(Decimal)
    for item in record["items"]:
        result[normal(item["description"])] += Decimal(str(item["quantity"]))
    return result


def write_usage(db, owner, record):
    po = normal(record["fields"].get("po"))
    if po:
        db.executemany("INSERT OR REPLACE INTO receipt_use VALUES(?,?,?,?,?)",
                       [(owner, record["id"], po, item, str(qty)) for item, qty in quantities(record).items()])


def initialize(db, owner, migration, graph):
    # Recover existing, retained approvals including a checkpoint that ran ahead
    # of its invoice write. The caller holds the cross-process writer guard.
    with db:
        db.execute("CREATE TABLE IF NOT EXISTS receipt_use(owner TEXT, invoice TEXT, po TEXT, item TEXT, qty TEXT, PRIMARY KEY(owner,invoice,po,item))")
        db.execute("CREATE INDEX IF NOT EXISTS receipt_order ON receipt_use(owner,po)")
    if db.execute("SELECT 1 FROM migrations WHERE name=?", (migration,)).fetchone():
        return
    approved, pending = [], []
    for (raw,) in db.execute("SELECT data FROM invoices WHERE owner=?", (owner,)):
        record = json.loads(raw)
        if record["status"] not in {"Approved", "Rejected"}:
            snapshot = graph.get_state({"configurable": {"thread_id": record["thread"]}})
            saved = (snapshot.values or {}).get("record", {})
            if saved.get("decision") and saved["updated"] >= record["updated"]:
                record = saved
                pending.append((owner, record["id"]))
        if record["status"] == "Approved":
            approved.append(record)
    with db:
        for record in approved:
            write_usage(db, owner, record)
        db.executemany("INSERT OR IGNORE INTO pending_review VALUES(?,?)", pending)
        db.execute("INSERT INTO migrations VALUES (?)", (migration,))


def check_capacity(db, owner, record, config):
    po = normal(record["fields"].get("po"))
    if not po:
        if record["fields"].get("po"):
            raise ValueError("Purchase order identifier needs manual reconciliation")
        return
    matches = [o for o in config["orders"] if normal(o["number"]) == po]
    if len(matches) != 1 or normal(matches[0]["vendor"]) != normal(record["fields"]["vendor"]):
        raise ValueError("Confirm the current purchase order and supplier before approval")
    order = matches[0]
    used = defaultdict(Decimal)
    for item, qty in db.execute("SELECT item,qty FROM receipt_use WHERE owner=? AND po=? AND invoice<>?",
                                (owner, po, record["id"])):
        used[item] += Decimal(qty)
    for item, needed in quantities(record).items():
        lines = [line for line in order["items"] if normal(line["description"]) == item]
        if not item or len(lines) != 1 or lines[0].get("received") is None:
            raise ValueError("A unique receipt line is required before approval")
        tolerance = Decimal(str(config["poTolerance"]))
        if any(abs(Decimal(str(row["unit_price"])) - Decimal(str(lines[0]["unitPrice"]))) > tolerance
               for row in record["items"] if normal(row["description"]) == item):
            raise ValueError("Purchase order price has changed; reconcile before approval")
        capacity = min(Decimal(str(lines[0][key])) for key in ("quantity", "received"))
        if needed <= 0 or needed + used[item] > capacity:
            raise ValueError("Insufficient remaining receipt quantity for " + item)


def validate_register_change(db, owner, previous, updated):
    """Protect receipt keys that already carry an approval or pending charge."""
    consumed = db.execute("SELECT DISTINCT po,item FROM receipt_use WHERE owner=?", (owner,))
    for po, item in consumed:
        old = [o for o in previous["orders"] if normal(o["number"]) == po]
        new = [o for o in updated["orders"] if normal(o["number"]) == po]
        if len(old) != 1 or len(new) != 1 or normal(old[0]["vendor"]) != normal(new[0]["vendor"]):
            raise ValueError("A consumed purchase order must retain its identifier and supplier")
        if sum(normal(x["description"]) == item for x in new[0]["items"]) != 1:
            raise ValueError("A consumed receipt line must retain its unique identifier")
