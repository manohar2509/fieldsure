"""REST side of the rehearsal: demo login, Ops, manager and technician reads."""
from __future__ import annotations

import uuid
from typing import Any

import httpx


class ApiError(Exception):
    def __init__(self, status: int, body: Any) -> None:
        super().__init__(f"HTTP {status}: {str(body)[:200]}")
        self.status, self.body = status, body

    @property
    def code(self) -> str | None:
        return self.body.get("code") if isinstance(self.body, dict) else None


class Api:
    """One demo-login session per user id. Tokens stay in memory."""

    def __init__(self, base: str, client: httpx.Client | None = None) -> None:
        self.base = base.rstrip("/")
        self.http = client or httpx.Client(timeout=30)
        self._tokens: dict[str, str] = {}

    @property
    def ws_url(self) -> str:
        return self.base.replace("https://", "wss://").replace("http://", "ws://") + "/v1/voice"

    def token(self, user_id: str) -> str:
        if user_id not in self._tokens:
            r = self.http.post(f"{self.base}/v1/auth/demo", json={"user_id": user_id})
            if r.status_code != 200:
                raise ApiError(r.status_code, r.text)
            self._tokens[user_id] = r.json()["access_token"]
        return self._tokens[user_id]

    def call(self, user_id: str, method: str, path: str, body: Any = None,
             *, ok_status: tuple[int, ...] = (200,)) -> dict[str, Any]:
        r = self.http.request(method, self.base + path, json=body,
                              headers={"authorization": f"Bearer {self.token(user_id)}"})
        data = r.json() if r.content else {}
        if r.status_code not in ok_status:
            raise ApiError(r.status_code, data)
        return data if isinstance(data, dict) else {"data": data}

    # ---- Ops
    def new_work_order(self, key: str | None = None) -> str:
        out = self.call("O-01", "POST", "/v1/admin/work-orders", {
            "client_id": "CL-01", "serial_no": "VRF-02", "assigned_to": "T-17",
            "notes": "demo rehearsal (synthetic)",
            "symptom": "Demo rehearsal fault call (synthetic)",
            "idempotency_key": key or uuid.uuid4().hex})
        return str(out.get("work_order_id") or out["id"])

    def stress(self, name: str) -> dict[str, Any]:
        return self.call("O-01", "POST", f"/v1/admin/stress/{name}")

    # ---- technician reads
    def job(self, wo: str) -> dict[str, Any]:
        return self.call("T-17", "GET", f"/v1/jobs/{wo}")

    def draft(self, draft_id: str) -> dict[str, Any]:
        return self.call("T-17", "GET", f"/v1/drafts/{draft_id}")

    def jobs(self) -> list[dict[str, Any]]:
        return list(self.call("T-17", "GET", "/v1/jobs").get("data", []))

    def receipt(self, user_id: str, operation_id: str) -> dict[str, Any]:
        return self.call(user_id, "GET", f"/v1/receipts/{operation_id}")

    # ---- manager
    def pending(self) -> list[dict[str, Any]]:
        return list(self.call("M-03", "GET", "/v1/approvals").get("items", []))

    def decide(self, draft_id: str, version: int, hash_: str, decision: str = "approved",
               note: str = "") -> dict[str, Any]:
        return self.call("M-03", "POST", f"/v1/drafts/{draft_id}/approve",
                         {"version": version, "hash": hash_, "decision": decision, "note": note},
                         ok_status=(200,))
