"""fieldsure-core entry point. Routes are stubs until M1; shapes follow docs/api.md."""
from fastapi import FastAPI, HTTPException

app = FastAPI(title="fieldsure-core")


@app.get("/healthz")
def healthz() -> dict:
    return {"ok": True, "service": "core"}


def _todo(name: str):
    raise HTTPException(status_code=501, detail=f"{name} not implemented yet")


@app.get("/v1/jobs")
def list_jobs():
    _todo("list_jobs")


@app.get("/v1/jobs/{wo}")
def get_job(wo: str):
    _todo("get_job")


@app.get("/v1/drafts/{draft_id}")
def get_draft(draft_id: str):
    _todo("get_draft")


@app.post("/v1/drafts/{draft_id}/approve")
def approve(draft_id: str):
    _todo("approve")


@app.post("/v1/drafts/{draft_id}/confirm")
def confirm(draft_id: str):
    _todo("confirm")


@app.get("/v1/receipts/{operation_id}")
def receipt(operation_id: str):
    _todo("receipt")


@app.get("/v1/events")
def events():
    _todo("events")
