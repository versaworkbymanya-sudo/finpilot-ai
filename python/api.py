"""Authenticated, same-origin API for the LangGraph edition."""
from contextlib import asynccontextmanager
import hashlib
import hmac
import json
import os
from pathlib import Path
from typing import Literal

from fastapi import Depends, FastAPI, File, Request, UploadFile
from fastapi.responses import JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, SecretStr
import pandas as pd
from http_limits import ApiLimits
from reports import display_row, csv_bytes, pdf_report, excel_report
from documents import Fields, Line, load_inputs
from workflow import StaleInvoice, Workspace, EDIT_ROLE, export_journal
from finance_tools import finance_summary


class Identity(BaseModel):
    model_config = ConfigDict(extra="forbid")
    user: str = Field(min_length=1, max_length=100)
    workspace: str = Field(min_length=1, max_length=100)
    role: Literal["administrator", "reviewer", "accountant"]
    sha256: SecretStr


class Revision(BaseModel):
    expected_revision: str = Field(min_length=1, max_length=64)


class Decision(Revision):
    action: Literal["approve", "reject", "correct"]
    note: str = Field(default="", max_length=1000)


class Correction(Revision):
    fields: Fields
    items: list[Line] = Field(max_length=500)
    reason: str = Field(min_length=1, max_length=1000)


def create_api(database=None, identities=None):
    @asynccontextmanager
    async def lifespan(app):
        raw = identities if identities is not None else json.loads(os.getenv("FINPILOT_IDENTITIES", "[]"))
        users = [Identity.model_validate(i) for i in raw]
        digests = [u.sha256.get_secret_value() for u in users]
        if not users or len(set(digests)) != len(users) or any(len(d) != 64 or
                any(c not in "0123456789abcdef" for c in d) for d in digests):
            raise ValueError("Configure unique SHA-256 digests for authorized identities")
        app.state.users = users
        yield

    app = FastAPI(title="FinPilot AI", version="1.0", lifespan=lifespan)

    def authenticate(authorization):
        scheme, _, token = authorization.partition(" ")
        digest = hashlib.sha256(token.encode()).hexdigest()
        user = next((u for u in app.state.users if hmac.compare_digest(u.sha256.get_secret_value(), digest)), None)
        return user if scheme.lower() == "bearer" and token else None

    app.add_middleware(ApiLimits, authenticate=authenticate)

    def identity(request: Request):
        return request.state.identity

    def workspace(user=Depends(identity)):
        ws = Workspace(owner=user.workspace, database=database)
        ws.actor = user.user
        try:
            yield ws
        finally:
            ws.close()

    @app.exception_handler(LookupError)
    async def missing(request, exc):
        return JSONResponse({"detail": "Invoice unavailable"}, status_code=404)

    @app.exception_handler(PermissionError)
    async def denied(request, exc):
        return JSONResponse({"detail": str(exc)}, status_code=403)

    @app.exception_handler(StaleInvoice)
    async def stale(request, exc):
        return JSONResponse({"detail": str(exc)}, status_code=409)

    @app.exception_handler(ValueError)
    async def invalid(request, exc):
        return JSONResponse({"detail": str(exc)[:240]}, status_code=422)

    @app.get("/api/session")
    def session(user=Depends(identity)):
        return user.model_dump(exclude={"sha256"})

    @app.get("/api/invoices")
    def register(ws=Depends(workspace)):
        return ws.records()

    @app.post("/api/invoices", status_code=201)
    def upload(files: list[UploadFile] = File(...), user=Depends(identity), ws=Depends(workspace)):
        if user.role not in EDIT_ROLE:
            raise PermissionError("Accountant or administrator access required")
        if not 1 <= len(files) <= 10:
            raise ValueError("Upload between one and ten files")
        batch = []
        for upload in files:
            data = upload.file.read(20*1024*1024+1)
            name = Path(upload.filename or "invoice").name
            for source in load_inputs(name, data):
                batch.append(ws.process(source, content=data if len(data)<=20*1024*1024 else None))
        return batch

    @app.post("/api/invoices/{rid}/decision")
    def decide(rid: str, decision: Decision, ws=Depends(workspace), user=Depends(identity)):
        return ws.decide(rid, user.role, decision.action, decision.note, decision.expected_revision)

    @app.post("/api/invoices/{rid}/correction")
    def correct(rid: str, change: Correction, ws=Depends(workspace), user=Depends(identity)):
        return ws.correct(rid, user.role, change.fields.model_dump(),
                          [i.model_dump() for i in change.items], change.reason, change.expected_revision)

    @app.get("/api/invoices/{rid}/audit")
    def audit(rid: str, ws=Depends(workspace)):
        return ws.audit(rid)

    @app.get("/api/invoices/{rid}/journal.csv")
    def journal(rid: str, ws=Depends(workspace), user=Depends(identity)):
        rows = export_journal(ws.get(rid), user.role)
        return Response(csv_bytes(pd.DataFrame(rows)), media_type="text/csv")

    @app.get("/api/analytics")
    def summary(ws=Depends(workspace)):
        return finance_summary(ws.records())

    @app.get("/api/reports/{kind}")
    def report(kind: Literal["csv","xlsx","pdf","json"], ws=Depends(workspace)):
        records = ws.records()
        frame = pd.DataFrame(map(display_row, records))
        if kind == "json":
            return records
        if kind == "pdf":
            return Response(pdf_report(records), media_type="application/pdf")
        if kind == "csv":
            return Response(csv_bytes(frame), media_type="text/csv")
        return Response(excel_report(frame), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")

    app.mount("/", StaticFiles(directory=Path(__file__).resolve().parents[1]/"dist", html=True), name="site")
    return app


app = create_api()
