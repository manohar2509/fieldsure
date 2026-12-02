"""fieldsure-worker entry point (Cloud Tasks and Scheduler only). Stubs until M2."""
from fastapi import FastAPI, HTTPException

app = FastAPI(title="fieldsure-worker")


@app.get("/healthz")
def healthz() -> dict:
    return {"ok": True, "service": "worker"}


@app.post("/tasks/sync")
def sync():
    raise HTTPException(status_code=501, detail="sync not implemented yet")


@app.post("/tasks/report")
def report():
    raise HTTPException(status_code=501, detail="report not implemented yet")


@app.post("/tasks/reconcile")
def reconcile():
    raise HTTPException(status_code=501, detail="reconcile not implemented yet")
