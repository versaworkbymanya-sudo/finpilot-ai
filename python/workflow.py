"""Seven LangGraph nodes, a persisted human interrupt, and an invoice repository."""

from copy import deepcopy
from contextlib import closing, contextmanager
import receipts
import hashlib
import json
import os
import re
import sqlite3
import time
import uuid
from datetime import date, datetime, timedelta, timezone
from decimal import ROUND_HALF_UP, Decimal
from difflib import SequenceMatcher
from pathlib import Path
from threading import RLock, local
from typing import Any, TypedDict

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph
from langgraph.runtime import Runtime
from langgraph.types import Command, interrupt

from documents import normal
from knowledge import Knowledge
from finance_tools import Lookup, lookup, suggest_choice

DEFAULTS = json.loads(Path(__file__).with_name("defaults.json").read_text())
GSTIN = re.compile(r"[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][0-9A-Z]Z[0-9A-Z]")
EXPORT_ROLE = {"reviewer", "accountant", "administrator"}
EDIT_ROLE = {"accountant", "administrator"}
REVIEW_ROLE = {"reviewer", "administrator"}


class State(TypedDict, total=False):
    source: dict[str, Any]
    config: dict[str, Any]
    record: dict[str, Any]
    completed: list[str]
    next_step: str


class RunContext(TypedDict):
    history: list[dict[str, Any]]
    policies: Knowledge
    db: sqlite3.Connection
    owner: str


def now():
    return datetime.now(timezone.utc).isoformat()


def minor(value):
    return int((Decimal(str(value or 0)) * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def blocked(record):
    return any(check["outcome"] in {"fail", "review"} for check in record["checks"])


def check(record, agent, name, outcome, reason):
    record["checks"].append({"agent": agent, "name": name, "outcome": outcome, "reason": reason})


def activity(record, agent, status, message):
    record["activity"].append({"time": now(), "agent": agent, "status": status, "message": message})


def log_checks(record, agent, index):
    findings = record["checks"][index:]
    activity(record, agent, "Review" if any(row["outcome"] in {"fail", "review"} for row in findings) else "Completed",
             " ".join(row["reason"] for row in findings))


def document(state):
    source, config = state["source"], state["config"]
    record = {**source, "status": "Processing", "checks": [], "journal": [], "decision": None,
              "po_status": "Pending", "duplicate": None, "rule_version": config["ruleVersion"],
              "activity": list(source.get("activity", [])), "updated": now()}
    parsed = any(value is not None and value != "" for value in source["fields"].values())
    error = source.get("error") or (None if parsed else "No invoice fields could be extracted.")
    if error:
        record["status"] = "Failed"
        check(record, "Document intelligence", "Extraction", "fail", error)
    else:
        check(record, "Document intelligence", "Extraction", "pass", "Extracted structured data and source references.")
        for conflict in sorted(set(source.get("conflicts", []))):
            check(record, "Document intelligence", "Source consistency", "review", conflict)
    log_checks(record, "Document intelligence", 0)
    if source.get("model_trace"):
        activity(record, "Document intelligence", "Completed", source["model_trace"])
    return {"record": record}


def validation(state):
    r, cfg = state["record"], state["config"]
    f, index = r["fields"], len(r["checks"])
    agent, tolerance = "Invoice validation", minor(cfg["tolerance"])
    missing = [key for key in ("vendor", "number", "date", "taxable", "total") if f.get(key) in (None, "")]
    check(r, agent, "Required fields", "fail" if missing else "pass",
          "Missing " + ", ".join(missing) if missing else "Required fields are present.")
    try:
        issued = date.fromisoformat(f.get("date") or "")
        dates = not f.get("due_date") or date.fromisoformat(f["due_date"]) >= issued
    except ValueError:
        dates = False
    check(r, agent, "Dates", "pass" if dates else "fail", "Invoice and due dates are consistent." if dates else "Confirm invoice and due dates.")
    if f.get("currency") != "INR":
        check(r, agent, "Currency", "review", "Confirm the invoice currency is INR.")
    if any(f.get(key) is not None and not 0 <= f[key] <= 1e10 for key in ("taxable", "total", "cgst", "sgst", "igst")):
        check(r, agent, "Amounts", "fail", "Amounts must be positive and within the supported range.")
    expected = sum(minor(f.get(key)) for key in ("taxable", "cgst", "sgst", "igst", "charges"))
    r["expected_paise"] = expected
    total_ok = f.get("total") is not None and abs(minor(f["total"]) - expected) <= tolerance
    check(r, agent, "Invoice total", "pass" if total_ok else "fail", f"Calculated INR {expected/100:.2f}. Invoice INR {minor(f.get('total'))/100:.2f}.")
    lines = r["items"]
    item_ok = all(line["quantity"] > 0 and line["unit_price"] >= 0 and
                  abs(minor(Decimal(str(line["quantity"])) * Decimal(str(line["unit_price"]))) - minor(line["taxable"])) <= tolerance
                  for line in lines) and abs(sum(minor(line["taxable"]) for line in lines) - minor(f.get("taxable"))) <= tolerance
    check(r, agent, "Line items", ("pass" if item_ok else "fail") if lines else "review",
          "Line items reconcile." if lines and item_ok else "Confirm the source line items and taxable amount.")
    log_checks(r, agent, index)
    return {"record": r}


def likely_variant(left, right):
    a, b = normal(left)[:100], normal(right)[:100]
    score = SequenceMatcher(None, a, b).ratio()
    if score < 0.72:
        return 0
    digits_a, digits_b = re.sub(r"\D", "", a), re.sub(r"\D", "", b)
    if digits_a and digits_a == digits_b:
        return score
    if len(a) != len(b):
        return 0
    changes = [i for i, (first, second) in enumerate(zip(a, b)) if first != second]
    if len(changes) == 2:
        i, j = changes
        if j == i + 1 and a[i] == b[j] and a[j] == b[i]:
            return score
    if len(changes) == 1:
        i, = changes
        if any(a[i] in group and b[i] in group for group in ("0o", "1il", "2z", "5s", "8b")):
            return score
    return 0


def duplicates(state, runtime: Runtime[RunContext]):
    r, index, agent = state["record"], len(state["record"]["checks"]), "Duplicate detection"
    f = r["fields"]
    for other in runtime.context["history"]:
        if other["id"] == r["id"] or other["status"] in {"Rejected", "Failed"}:
            continue
        o = other["fields"]
        same_file = bool(r.get("fingerprint") and r["fingerprint"] == other.get("fingerprint"))
        same_vendor = bool(f.get("vendor") and normal(f["vendor"]) == normal(o.get("vendor"))) or bool(f.get("vendor_gstin") and f["vendor_gstin"] == o.get("vendor_gstin"))
        exact = bool(f.get("number") and normal(f["number"]) == normal(o.get("number")))
        score = likely_variant(f.get("number"), o.get("number"))
        probable = f.get("total") is not None and o.get("total") is not None and minor(f["total"]) == minor(o["total"]) and f.get("date") and f.get("date") == o.get("date") and score >= 0.72
        if same_file or (same_vendor and (exact or probable)):
            reason = "Identical file fingerprint" if same_file else "Vendor and invoice number match" if exact else "Same date and amount with a similar invoice number"
            r["duplicate"] = {"id": other["id"], "number": o.get("number"), "score": 100 if same_file or exact else round(score * 100), "reason": reason}
            break
    check(r, agent, "Duplicate scan", "review" if r["duplicate"] else "pass",
          r["duplicate"]["reason"] if r["duplicate"] else "No duplicate match in the register.")
    log_checks(r, agent, index)
    return {"record": r}


def purchase_order(state, runtime: Runtime[RunContext]):
    r, cfg = state["record"], state["config"]
    index, agent, f = len(r["checks"]), "PO matching", r["fields"]
    orders = lookup(r, cfg, agent, Lookup(registry="orders", key=f["po"])).matches if f.get("po") else []
    if not f.get("po"):
        r["po_status"] = "Unavailable"
        check(r, agent, "Purchase order", "n/a", "No order number. The demo allows non-PO invoices.")
    elif not orders:
        r["po_status"] = "Unmatched"
        check(r, agent, "Purchase order", "review", "Order is absent from the register.")
    else:
        po = orders[0]
        problems = [] if normal(po["vendor"]) == normal(f["vendor"]) else ["vendor differs"]
        available = list(po["items"])
        suggestion_attempted = False
        for line in r["items"]:
            match = next((x for x in available if normal(x["description"]) == normal(line["description"])), None)
            if not match:
                candidate = None
                if not suggestion_attempted:
                    candidate = suggest_choice("Find a possible PO description", line["description"],
                                               [entry["description"] for entry in available])
                    suggestion_attempted = True
                if candidate:
                    problems.append(f"verify proposed PO item {candidate} against invoice {line['description']}")
                problems.append(f"unmatched item {line['description']}")
                continue
            available.remove(match)
            receipt = match.get("received")
            if receipt is None:
                problems.append(f"receipt quantity unavailable for {line['description']}")
            if line["quantity"] > match["quantity"] or (receipt is not None and line["quantity"] > receipt):
                problems.append(f"quantity discrepancy for {line['description']}")
            if abs(minor(line["unit_price"]) - minor(match["unitPrice"])) > minor(cfg["poTolerance"]):
                problems.append(f"price discrepancy for {line['description']}")
        if not problems:
            try:
                receipts.check_capacity(runtime.context["db"], runtime.context["owner"], r, cfg)
            except ValueError as exc:
                problems.append(str(exc))
        if not r["items"]:
            problems.append("invoice lines unavailable")
        r["po_status"] = "Partially matched" if problems else "Matched"
        check(r, agent, "Purchase order", "review" if problems else "pass",
              ", ".join(problems) if problems else "Order, invoice lines and available receipts match.")
    log_checks(r, agent, index)
    return {"record": r}


def gst(state):
    r, cfg = state["record"], state["config"]
    index, agent, f = len(r["checks"]), "GST checks", r["fields"]
    rates = [line.get("rate") for line in r["items"]]
    line_rates = rates and all(rate is not None for rate in rates)
    rates = rates if line_rates else [f.get("rate")]
    if not all(rate in cfg["rates"] for rate in rates):
        check(r, agent, "Configured GST rates", "review", "Confirm rate under the configured demo rules.")
    vendor_gstin, buyer_gstin = f.get("vendor_gstin"), f.get("buyer_gstin")
    present_taxes = [minor(f.get(key)) for key in ("cgst", "sgst", "igst")]
    if any(value and not GSTIN.fullmatch(value) for value in (vendor_gstin, buyer_gstin)):
        check(r, agent, "GSTIN format", "fail", "A GSTIN does not match the demonstration format.")
    if sum(present_taxes) and (not vendor_gstin or not buyer_gstin or not re.fullmatch(r"\d{2}", f.get("place") or "")):
        check(r, agent, "Supply information", "review", "Confirm supplier and buyer GSTIN and place of supply.")
    vendors = lookup(r, cfg, agent, Lookup(registry="vendors", key=f["vendor"])).matches if f.get("vendor") else []
    vendor = next(iter(vendors), None)
    if vendor and vendor_gstin and vendor.get("gstin") and vendor["gstin"] != vendor_gstin:
        check(r, agent, "Vendor GSTIN", "review", "Supplier GSTIN differs from the vendor master.")
    if f.get("date") and f["date"] < cfg["effectiveDate"]:
        check(r, agent, "Rule effective date", "review", "The invoice predates the configured rule set.")
    out_of_state = f.get("place") and vendor_gstin and f["place"] != vendor_gstin[:2]
    cgst, sgst, igst = present_taxes
    tolerance = minor(cfg["tolerance"])
    split = not (cgst or sgst) if out_of_state else not igst and abs(cgst - sgst) <= tolerance
    def tax(value, rate):
        return minor(Decimal(str(value or 0)) * Decimal(str(rate or 0)) / 100)
    expected = sum(tax(line["taxable"], line["rate"]) for line in r["items"]) if line_rates else tax(f.get("taxable"), f.get("rate"))
    ok = split and abs(sum(present_taxes) - expected) <= tolerance
    check(r, agent, "GST calculation", "pass" if ok else "review",
          f"Configured calculation INR {expected/100:.2f}. Invoice GST INR {sum(present_taxes)/100:.2f}.")
    log_checks(r, agent, index)
    return {"record": r}


def accounting(state):
    r, cfg = state["record"], state["config"]
    index, agent, f = len(r["checks"]), "Accounting", r["fields"]
    accounts = cfg["accounts"]
    vendor = next(iter(lookup(r, cfg, agent, Lookup(registry="vendors", key=f["vendor"])).matches), {})
    asset = any(re.search(r"\b(laptop|machinery|equipment|server)\b", item["description"], re.I) for item in r["items"])
    default_key = "asset" if asset else "expense"
    default_account = lookup(r, cfg, agent, Lookup(registry="accounts", key=default_key)).matches[0]["account"]
    if not asset and not vendor:
        choice = suggest_choice("Suggest an expense or asset account", str([i["description"] for i in r["items"]]),
                                [accounts["asset"], accounts["expense"]])
        if choice:
            r["suggested_account"] = {"account": choice, "verification": "Reviewer must verify classification"}
    base = minor(f.get("taxable")) + minor(f.get("charges"))
    lines = [(default_account if asset else vendor.get("account", default_account), base, 0)]
    for key in ("cgst", "sgst", "igst"):
        if f.get(key):
            lines.append((accounts[key], minor(f[key]), 0))
    rounding = minor(f["total"]) - r["expected_paise"]
    if rounding:
        lines.append(("6990 · Invoice rounding", max(rounding, 0), max(-rounding, 0)))
    lines.append((accounts["payable"] + " / " + f["vendor"], 0, minor(f["total"])))
    valid = base >= 0 and sum(debit - credit for _, debit, credit in lines) == 0
    check(r, agent, "Journal balance", "pass" if valid else "fail", "Debits and credits balance." if valid else "The journal cannot be balanced.")
    if valid:
        r["journal"] = [{"account": account, "debit": debit / 100, "credit": credit / 100} for account, debit, credit in lines]
        r["classification"] = "Equipment keyword match" if asset else "Vendor master account" if vendor else "Default operating expense"
    log_checks(r, agent, index)
    return {"record": r}


def investigate(state, runtime: Runtime[RunContext]):
    record = state["record"]
    actions = {"Invoice validation": "Compare the cited source amounts, dates and invoice lines.",
               "Duplicate detection": "Compare both original invoices before accepting or rejecting.",
               "PO matching": "Obtain the order and receipt and reconcile the cited line.",
               "GST checks": "Verify supply information and the configured tax calculation.",
               "Document intelligence": "Review the original document and conflicting or unreadable fields."}
    findings = []
    for row in record["checks"]:
        if row["outcome"] not in {"review", "fail"}:
            continue
        query = row["agent"] + " " + row["name"]
        references = runtime.context["policies"].search(query)
        findings.append({"issue": row["name"], "cause": row["reason"],
                         "action": actions.get(row["agent"], "Inspect the failed step and supporting evidence."),
                         "policy_references": references, "related_invoice": record.get("duplicate"),
                         "requires_human": True})
    record["investigation"] = findings
    activity(record, "Exception investigation", "Escalated", f"{len(findings)} finding(s) require human review.")
    return {"record": record}


def reporting(state):
    r = state["record"]
    if r["status"] != "Failed":
        r["status"] = "Draft ready" if r["journal"] and not blocked(r) else "Needs review"
    if blocked(r):
        activity(r, "Accounting", "Paused", "Journal preparation requires resolved findings.")
    activity(r, "Reporting & exceptions", "Routed", r["status"])
    r["updated"] = now()
    return {"record": r}


def human(state):
    r = state["record"]
    decision = interrupt({"invoice": r["fields"].get("number"), "status": r["status"]})
    role, action, note = decision["role"], decision["action"], decision["note"]
    enforce_review(r, role, action, note)
    r["status"] = {"approve": "Approved", "reject": "Rejected", "correct": "Correction requested"}[action]
    r["decision"] = {"role": role, "action": action, "note": note, "actor": decision.get("actor", role), "time": now()}
    r["updated"] = now()
    activity(r, role, r["status"], note or "Balanced journal approved for export.")
    return {"record": r}


def enforce_review(record, role, action, note):
    if role not in REVIEW_ROLE:
        raise PermissionError("This role cannot approve or reject invoices.")
    if action not in {"approve", "reject", "correct"}:
        raise ValueError("Unknown review action.")
    if record["status"] in {"Approved", "Rejected"}:
        raise ValueError("This invoice already has a final decision.")
    if action == "approve" and (record["status"] != "Draft ready" or blocked(record) or not record["journal"] or
                               sum(minor(line["debit"]) - minor(line["credit"]) for line in record["journal"])):
        raise ValueError("Only a balanced draft with resolved checks can be approved.")
    if action != "approve" and not note.strip():
        raise ValueError("Add a reason for rejection or correction.")


def supervise(state):
    record = state["record"]
    done = state.get("completed", [])
    if "investigation" in done:
        target, reason = "reporting", "Investigation complete. Request human review."
    elif record["status"] == "Failed":
        target, reason = "investigation", "Processing failed. Escalate for human review."
    else:
        target = next((step for step in ("validation", "duplicates", "purchase_order", "gst")
                       if step not in done), None)
        if target:
            reason = f"Document available. Required check {target} is pending."
        elif blocked(record):
            target, reason = "investigation", "Unresolved checks require human review."
        elif "accounting" not in done:
            target, reason = "accounting", "Checks resolved. Prepare a balanced draft."
        else:
            target, reason = "reporting", "Draft calculation complete. Request human review."
    record.setdefault("routes", []).append({"time": now(), "target": target, "reason": reason})
    return {"record": record, "next_step": target}


def monitored(name, function):
    def run(state, runtime: Runtime[RunContext]):
        attempts = []
        for attempt in range(1, 4):
            start = time.monotonic()
            # Discard partial mutations when an attempt fails.
            working = dict(state, record=deepcopy(state.get("record", {})))
            try:
                result = function(working, runtime) if name in {"duplicates", "purchase_order", "investigation"} else function(working)
                record = result["record"]
                error = None
            except (TimeoutError, ConnectionError) as exc:
                record = None
                error = type(exc).__name__
            attempts.append({"step": name, "attempt": attempt, "error": error,
                             "duration_ms": round(1000 * (time.monotonic() - start)), "time": now()})
            if error is None:
                break
        if error:
            record = deepcopy(state["record"]) if "record" in state else {
                **state["source"], "checks": [], "activity": [], "decision": None, "duplicate": None,
                "po_status": "Pending", "rule_version": state["config"]["ruleVersion"], "updated": now()}
            record.update(status="Failed", journal=[])
            check(record, name, "Tool unavailable", "fail", f"{name} failed after three attempts.")
        record.setdefault("execution", []).extend(attempts)
        return {"record": record, "completed": [*state.get("completed", []), name]}
    return run


def make_workflow(checkpointer):
    graph = StateGraph(State, context_schema=RunContext)
    nodes = {"document": document, "validation": validation, "duplicates": duplicates,
             "purchase_order": purchase_order, "gst": gst, "accounting": accounting, "investigation": investigate}
    for name, node in nodes.items():
        graph.add_node(name, monitored(name, node))
        graph.add_edge(name, "supervisor")
    graph.add_node("supervisor", supervise)
    graph.add_node("reporting", reporting)
    graph.add_node("human", human)
    graph.add_edge(START, "document")
    graph.add_conditional_edges("supervisor", lambda state: state["next_step"],
                                [*list(nodes)[1:], "reporting"])
    graph.add_edge("reporting", "human")
    graph.add_edge("human", END)
    return graph.compile(checkpointer=checkpointer)


class StaleInvoice(ValueError):
    pass


def verify_revision(record, expected):
    if expected is not None and record["updated"] != expected:
        raise StaleInvoice("Invoice changed. Refresh and review the latest revision.")


class Workspace:
    def __init__(self, owner="local-demo", database=None):
        self.owner = owner
        self.path = database or os.environ.get("FINPILOT_DB", "finpilot.sqlite3")
        self.connection = sqlite3.connect(self.path, check_same_thread=False)
        self.connection.execute("PRAGMA journal_mode=WAL")
        self.connection.execute("CREATE TABLE IF NOT EXISTS invoices (id TEXT PRIMARY KEY, owner TEXT, data TEXT)")
        self.connection.execute("CREATE TABLE IF NOT EXISTS config (owner TEXT PRIMARY KEY, data TEXT)")
        self.connection.execute("CREATE TABLE IF NOT EXISTS source_documents (invoice_id TEXT PRIMARY KEY, data BLOB)")
        self.connection.execute("CREATE TABLE IF NOT EXISTS invoice_files (digest TEXT PRIMARY KEY, data BLOB NOT NULL)")
        self.connection.execute("CREATE TABLE IF NOT EXISTS file_refs (invoice_id TEXT PRIMARY KEY, digest TEXT NOT NULL)")
        self.connection.execute("""CREATE TABLE IF NOT EXISTS invoice_audit
            (seq INTEGER PRIMARY KEY, owner TEXT, invoice_id TEXT, time TEXT, event TEXT, payload TEXT)""")
        self.connection.execute("CREATE INDEX IF NOT EXISTS audit_by_invoice ON invoice_audit(owner,invoice_id,seq)")
        self.connection.commit()
        self._lock = RLock()
        tenant_key = hashlib.sha256(self.owner.encode()).hexdigest()
        self._writer_path = str(Path(self.path).resolve()) + "." + tenant_key + ".writer"
        self._guard_state = local()
        self.connection.execute("CREATE TABLE IF NOT EXISTS pending_review(owner TEXT, invoice TEXT, PRIMARY KEY(owner,invoice))")
        self.connection.execute("CREATE TABLE IF NOT EXISTS migrations(name TEXT PRIMARY KEY)")
        self.policies = Knowledge(self.path, self.owner)
        self.checkpoint = SqliteSaver(self.connection)
        self.graph = make_workflow(self.checkpoint)
        migration = "receipt-use-v1/" + self.owner
        if not self.connection.execute("SELECT 1 FROM migrations WHERE name=?", (migration,)).fetchone():
            with self.write_guard():
                receipts.initialize(self.connection, self.owner, migration, self.graph)

    @contextmanager
    def write_guard(self):
        # SqliteSaver commits independently. Use a separate on-disk SQLite lock
        # across the checkpoint and business transactions, shared by all clients.
        if getattr(self._guard_state, "active", False):
            yield
            return
        with self._lock, closing(sqlite3.connect(self._writer_path, timeout=30)) as gate:
            gate.execute("BEGIN IMMEDIATE")
            self._guard_state.active = True
            try:
                yield
            finally:
                self._guard_state.active = False

    def close(self):
        self.connection.close()

    def config(self):
        row = self.connection.execute("SELECT data FROM config WHERE owner=?", (self.owner,)).fetchone()
        return json.loads(row[0]) if row else json.loads(json.dumps(DEFAULTS))

    def save_config(self, role, config):
        if role != "administrator":
            raise PermissionError("Only administrators can edit configuration.")
        with self.write_guard(), self.connection:
            receipts.validate_register_change(self.connection, self.owner, self.config(), config)
            self.connection.execute("INSERT OR REPLACE INTO config VALUES (?,?)", (self.owner, json.dumps(config)))

    def reconcile_pending(self, invoice=None):
        sql = "SELECT i.data FROM pending_review p JOIN invoices i ON i.id=p.invoice AND i.owner=p.owner WHERE p.owner=?"
        params = [self.owner]
        if invoice is not None:
            sql += " AND p.invoice=?"
            params.append(invoice)
        if self.connection.execute(sql, params).fetchone():
            with self.write_guard():
                for (data,) in self.connection.execute(sql, params).fetchall():
                    self._recover_decision(json.loads(data))

    def records(self):
        self.reconcile_pending()
        cutoff = (datetime.now(timezone.utc) - timedelta(days=self.config()["retention"])).isoformat()
        return [record for (data,) in self.connection.execute("SELECT data FROM invoices WHERE owner=? ORDER BY rowid", (self.owner,))
                if (record := json.loads(data))["updated"] >= cutoff]

    def get(self, record_id):
        self.reconcile_pending(record_id)
        row = self.connection.execute("SELECT data FROM invoices WHERE owner=? AND id=?", (self.owner, record_id)).fetchone()
        if row:
            record = json.loads(row[0])
            cutoff = (datetime.now(timezone.utc) - timedelta(days=self.config()["retention"])).isoformat()
            if record["updated"] >= cutoff:
                return record
        raise LookupError("Invoice is unavailable.")

    def original(self, record_id):
        self.get(record_id)
        row = self.connection.execute("SELECT data FROM source_documents WHERE invoice_id=?", (record_id,)).fetchone()
        if row:
            return row[0]
        row = self.connection.execute("SELECT data FROM invoice_files JOIN file_refs USING(digest) WHERE invoice_id=?",
                                      (record_id,)).fetchone()
        return row[0] if row else None

    def audit(self, record_id):
        self.get(record_id)
        return [{"time": t, "event": event, **json.loads(payload)} for t, event, payload in
                self.connection.execute("SELECT time,event,payload FROM invoice_audit WHERE owner=? AND invoice_id=? ORDER BY seq",
                                        (self.owner, record_id))]

    def _save(self, record, content=None, event="processed", details=None):
        with self.connection:
            cursor = self.connection.execute("INSERT INTO invoices VALUES (?,?,?) ON CONFLICT(id) DO UPDATE SET data=excluded.data WHERE invoices.owner=excluded.owner",
                                    (record["id"], self.owner, json.dumps(record)))
            self.connection.execute("DELETE FROM pending_review WHERE owner=? AND invoice=?", (self.owner, record["id"]))
            if cursor.rowcount != 1:
                raise LookupError("Invoice is unavailable")
            if record["status"] == "Approved":
                receipts.write_usage(self.connection, self.owner, record)
            else:
                self.connection.execute("DELETE FROM receipt_use WHERE owner=? AND invoice=?", (self.owner, record["id"]))
            self.connection.execute("INSERT INTO invoice_audit(owner,invoice_id,time,event,payload) VALUES(?,?,?,?,?)",
                                    (self.owner, record["id"], now(), event, json.dumps({"actor": getattr(self, "actor", self.owner), **(details or {})})))
            if content is not None:
                digest = hashlib.sha256(content).hexdigest()
                self.connection.execute("INSERT OR IGNORE INTO invoice_files VALUES(?,?)", (digest, content))
                self.connection.execute("INSERT OR REPLACE INTO file_refs VALUES(?,?)", (record["id"], digest))

    @staticmethod
    def _opts(record):
        return {"configurable": {"thread_id": record["thread"]}}

    def process(self, source, content=None):
        with self.write_guard():
            return self._process(source, content=content)

    def _process(self, source, old=None, content=None, audit_details=None):
        source = {**source, "id": old["id"] if old else uuid.uuid4().hex, "thread": uuid.uuid4().hex}
        source["threads"] = [*(old.get("threads", []) if old else []), source["thread"]]
        start = time.monotonic()
        history = [{key: record[key] for key in ("id", "fields", "status", "fingerprint") if key in record}
                   for record in self.records()]
        result = self.graph.invoke({"source": source, "config": self.config()}, self._opts(source), context={"history": history, "policies": self.policies, "db": self.connection, "owner": self.owner})
        record = result["record"]
        record["duration"] = source.get("read_ms", 0) + round((time.monotonic() - start) * 1000)
        self._save(record, content, "corrected" if old else "extracted", audit_details or {"fields": record["fields"], "items": record["items"], "evidence": record["evidence"]})
        return record

    def _recover_decision(self, record):
        snapshot = self.graph.get_state(self._opts(record))
        saved = snapshot.values.get("record", {}) if snapshot.values else {}
        if saved and (saved.get("id") != record["id"] or saved.get("thread") != record["thread"]):
            raise ValueError("Checkpoint identity mismatch. Operator reconciliation required")
        decision = saved.get("decision")
        if not decision or decision == record.get("decision") or saved["updated"] < record["updated"]:
            return record
        if decision["action"] == "correct" and not snapshot.next:
            self.graph.update_state(self._opts(record), {"record": saved}, as_node="reporting")
        recovered = {**saved, "duration": record["duration"]}
        self._save(recovered, event=decision["action"], details={**decision, "recovered": True})
        return recovered

    def decide(self, record_id, role, action, note, expected_revision=None):
        if role not in REVIEW_ROLE:
            raise PermissionError("Reviewer access required")
        with self.write_guard():
            r = self._recover_decision(self.get(record_id))
            verify_revision(r, expected_revision)
            enforce_review(r, role, action, note)
            with self.connection:
                if action == "approve":
                    receipts.check_capacity(self.connection, self.owner, r, self.config())
                    receipts.write_usage(self.connection, self.owner, r)
                self.connection.execute("INSERT OR IGNORE INTO pending_review VALUES(?,?)", (self.owner, record_id))
            options = self._opts(r)
            result = self.graph.invoke(Command(resume={"role": role, "action": action, "note": note, "actor": getattr(self, "actor", role)}), options)
            updated = {**result["record"], "duration": r["duration"]}
            if action == "correct":
                self.graph.update_state(options, {"record": updated}, as_node="reporting")
            self._save(updated, event=action, details=updated["decision"])
            return updated

    def correct(self, record_id, role, fields, items, reason="Manual invoice review", expected_revision=None):
        if role not in EDIT_ROLE:
            raise PermissionError("This role cannot correct invoice fields.")
        with self.write_guard():
            old = self._recover_decision(self.get(record_id))
            verify_revision(old, expected_revision)
            if old["status"] in {"Approved", "Rejected"}:
                raise ValueError("The invoice has reached a final decision.")
            source = {key: old.get(key) for key in ("filename", "format", "fingerprint", "text")}
            changed = {key: {"before": old["fields"].get(key), "after": fields.get(key)}
                       for key in old["fields"].keys() | fields.keys() if old["fields"].get(key) != fields.get(key)}
            evidence = dict(old.get("evidence", {}))
            for key in changed:
                evidence[key] = {"source": "Manual review", "method": "Corrected", "text": str(fields.get(key))}
            conflicts = [issue for issue in old.get("conflicts", [])
                         if not any(issue.startswith((key + " differs", key + " OCR score")) for key in changed)
                         and not (items != old["items"] and issue.startswith("Line item at "))]
            source.update(fields=fields, items=items, evidence=evidence, conflicts=conflicts,
                          activity=list(old["activity"]))
            activity(source, role, "Completed", "Updated invoice fields and restarted checks.")
            details = {"role": role, "reason": reason, "changes": changed,
                       "previous_items": old["items"], "corrected_items": items,
                       "previous_evidence": old.get("evidence", {})}
            return self._process(source, old, audit_details=details)

    def purge_expired(self):
        cutoff = (datetime.now(timezone.utc) - timedelta(days=self.config()["retention"])).isoformat()
        with self.write_guard():
            expired = [(record_id, json.loads(data)) for record_id, data in
                       self.connection.execute("SELECT id,data FROM invoices WHERE owner=?", (self.owner,))]
            for record_id, record in expired:
                if self.connection.execute("SELECT 1 FROM pending_review WHERE owner=? AND invoice=?", (self.owner, record_id)).fetchone():
                    continue
                if record["updated"] >= cutoff:
                    continue
                for thread in record.get("threads", [record["thread"]]):
                    self.checkpoint.delete_thread(thread)
                with self.connection:
                    self.connection.execute("DELETE FROM file_refs WHERE invoice_id=?", (record_id,))
                    self.connection.execute("DELETE FROM invoice_files WHERE NOT EXISTS (SELECT 1 FROM file_refs WHERE file_refs.digest=invoice_files.digest)")
                    self.connection.execute("DELETE FROM source_documents WHERE invoice_id=?", (record_id,))
                    self.connection.execute("DELETE FROM invoice_audit WHERE owner=? AND invoice_id=?", (self.owner, record_id))
                    self.connection.execute("DELETE FROM invoices WHERE id=?", (record_id,))


def export_journal(record, role):
    if role not in EXPORT_ROLE:
        raise PermissionError("This role cannot export journal entries.")
    if record["status"] != "Approved" or not record["journal"]:
        raise ValueError("Only approved journal entries can be exported.")
    return record["journal"]
