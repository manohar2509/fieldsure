"""The service report (change request 40): notes, photos, customer sign-off, customer link.

Only the technician assigned to the job writes notes and photos and records the sign-off. The
sign-off never changes the work order status, its version or its drafts. Ops creates and revokes
customer links. The customer link shows `domain.service_report.customer_view` and nothing else.
"""
from __future__ import annotations

import hashlib
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import Connection

from services.core.db.repo import audit, store
from services.core.db.repo import service_reports as repo
from services.core.db.repo import timeline as timeline_repo
from services.core.db.repo.reports import build_service_report
from services.core.domain import service_report as sr
from services.core.domain import timeline as tl
from services.core.domain.contracts import ErrorCode, ToolError
from services.core.domain.vocab import Role, WorkOrderStatus
from services.core.platform.photos import PhotoStorageError, PhotoStore

WRITABLE = (WorkOrderStatus.AUTHORISED, WorkOrderStatus.COMPLETION_REVIEW,
            WorkOrderStatus.COMPLETED)


def _err(code: ErrorCode, message: str, **extra: Any) -> ToolError:
    return ToolError(code=code, message=message, **extra)


def _now() -> datetime:
    return datetime.now(UTC)


def _read_access(conn: Connection, actor_id: str, work_order_id: str) -> ToolError | None:
    actor = store.get_user(conn, actor_id)
    if not store.can_access(actor, store.get_work_order(conn, work_order_id)):
        return _err(ErrorCode.NOT_ASSIGNED, "This job is not assigned to you")
    return None


def _technician_lock(conn: Connection, actor_id: str, work_order_id: str):
    """The locked work order for the assigned technician, or the error to return."""
    actor = store.get_user(conn, actor_id)
    wo = store.lock_work_order(conn, work_order_id)
    if actor is None or wo is None or (
            actor.role == Role.TECHNICIAN and wo.assigned_to != actor.id):
        return _err(ErrorCode.NOT_ASSIGNED, "This job is not assigned to you")
    if actor.role != Role.TECHNICIAN:
        return _err(ErrorCode.FORBIDDEN, "Only the assigned technician can change the report")
    if wo.status not in WRITABLE:
        return _err(ErrorCode.ILLEGAL_STATE, "The report opens once the visit is authorised")
    return wo


def _signed(row: dict[str, Any] | None) -> bool:
    return bool(row and row["signed_at"])


def _signoff(row: dict[str, Any] | None) -> dict[str, Any] | None:
    if not _signed(row):
        return None
    assert row is not None
    return {"name": row["signed_name"], "kind": row["signature_kind"],
            "data": row["signature_data"], "at": row["signed_at"].isoformat()}


def _photo_view(store_: PhotoStore | None, p: dict[str, Any]) -> dict[str, Any]:
    url = None
    if store_ is not None:
        try:
            url = store_.signed_url(p["storage_key"], sr.PHOTO_URL_SECONDS)
        except PhotoStorageError:
            url = None
    return {"id": p["id"], "kind": p["kind"], "size_bytes": p["size_bytes"],
            "created_at": p["created_at"].isoformat(), "url": url}


def _with_service_data(conn: Connection, report: dict[str, Any],
                       store_: PhotoStore | None) -> dict[str, Any]:
    row = repo.get(conn, report["work_order_id"])
    report["notes"] = row["notes"] if row else ""
    report["report_version"] = row["version"] if row else 0
    report["signoff"] = _signoff(row)
    report["photos"] = [_photo_view(store_, p) for p in repo.photos(conn, report["work_order_id"])]
    report["photo_limits"] = {"per_kind": sr.MAX_PHOTOS_PER_KIND, "max_bytes": sr.MAX_PHOTO_BYTES}
    return report


def read_report(conn: Connection, actor_id: str, work_order_id: str,
                store_: PhotoStore | None) -> dict[str, Any] | ToolError:
    if (denied := _read_access(conn, actor_id, work_order_id)) is not None:
        return denied
    report = build_service_report(conn, work_order_id)
    if report is None:
        return _err(ErrorCode.NOT_ASSIGNED, "This job is not assigned to you")
    return _with_service_data(conn, report, store_)


def save_notes(conn: Connection, actor_id: str, work_order_id: str, expected_version: int,
               notes: str) -> dict[str, Any] | ToolError:
    wo = _technician_lock(conn, actor_id, work_order_id)
    if isinstance(wo, ToolError):
        return wo
    if len(notes) > sr.MAX_NOTES:
        return _err(ErrorCode.ILLEGAL_STATE, f"Notes can be at most {sr.MAX_NOTES} characters")
    row = repo.get(conn, work_order_id, lock=True)
    current = row["version"] if row else 0
    if expected_version != current:
        return _err(ErrorCode.STALE_VERSION, "The report changed. Read it again",
                    current_version=current)
    if _signed(row):
        return _err(ErrorCode.ILLEGAL_STATE, "The customer has signed. The report is closed")
    repo.ensure(conn, work_order_id)
    version = repo.bump(conn, work_order_id, actor_id, _now(), notes=notes.strip())
    audit.record(conn, work_order_id, actor_id, "service_report.notes", {"length": len(notes)})
    return {"ok": True, "report_version": version}


def add_photo(conn: Connection, store_: PhotoStore | None, actor_id: str, work_order_id: str,
              kind: str, data: bytes, retention_months: int,
              now: datetime | None = None) -> dict[str, Any] | ToolError:
    if store_ is None:
        return _err(ErrorCode.ILLEGAL_STATE, "Photo storage is not set up")
    wo = _technician_lock(conn, actor_id, work_order_id)
    if isinstance(wo, ToolError):
        return wo
    if kind not in set(sr.PhotoKind):
        return _err(ErrorCode.ILLEGAL_STATE, "A photo is a before or an after photo")
    if not data or len(data) > sr.MAX_PHOTO_BYTES:
        return _err(ErrorCode.ILLEGAL_STATE,
                    f"A photo must be 1 byte to {sr.MAX_PHOTO_BYTES // (1024 * 1024)} MB")
    content_type = sr.sniff_image(data)
    if content_type is None:
        return _err(ErrorCode.ILLEGAL_STATE, "Photos must be JPEG, PNG or WebP images")
    row = repo.ensure(conn, work_order_id)
    if _signed(row):
        return _err(ErrorCode.ILLEGAL_STATE, "The customer has signed. The report is closed")
    if sum(p["kind"] == kind for p in repo.photos(conn, work_order_id)) >= sr.MAX_PHOTOS_PER_KIND:
        return _err(ErrorCode.ILLEGAL_STATE,
                    f"At most {sr.MAX_PHOTOS_PER_KIND} {kind} photos per job")
    now = now or _now()
    photo_id = uuid.uuid4().hex
    key = f"reports/{work_order_id}/{photo_id}"
    try:
        store_.put(key, data, content_type)
    except PhotoStorageError:
        return _err(ErrorCode.ILLEGAL_STATE, "The photo could not be saved. Try again")
    repo.add_photo(conn, id=photo_id, work_order_id=work_order_id, kind=kind,
                   content_type=content_type, size_bytes=len(data),
                   sha256=hashlib.sha256(data).hexdigest(), storage_key=key,
                   uploaded_by=actor_id, created_at=now,
                   retain_until=sr.add_months(now, retention_months))
    version = repo.bump(conn, work_order_id, actor_id, now)
    audit.record(conn, work_order_id, actor_id, "service_report.photo",
                 {"kind": kind, "bytes": len(data)})
    return {"ok": True, "report_version": version, "photo_id": photo_id}


def sign_off(conn: Connection, actor_id: str, work_order_id: str, expected_version: int,
             name: str, kind: str, data: str) -> dict[str, Any] | ToolError:
    """The customer's sign-off, recorded by the technician. The job's status is not touched."""
    wo = _technician_lock(conn, actor_id, work_order_id)
    if isinstance(wo, ToolError):
        return wo
    tidy = sr.clean_name(name)
    if tidy is None or kind not in set(sr.SignatureKind) or not sr.valid_signature(
            sr.SignatureKind(kind), data, tidy):
        return _err(ErrorCode.ILLEGAL_STATE,
                    "Enter the customer's name and a drawn or typed signature")
    row = repo.get(conn, work_order_id, lock=True)
    if _signed(row):
        assert row is not None
        if (row["signed_name"], row["signature_kind"], row["signature_data"]) == (tidy, kind, data):
            return {"ok": True, "replayed": True, "report_version": row["version"]}
        return _err(ErrorCode.ILLEGAL_STATE, "The customer has already signed")
    current = row["version"] if row else 0
    if expected_version != current:
        return _err(ErrorCode.STALE_VERSION, "The report changed. Read it again",
                    current_version=current)
    repo.ensure(conn, work_order_id)
    now = _now()
    version = repo.bump(conn, work_order_id, actor_id, now, signed_name=tidy,
                        signature_kind=kind, signature_data=data, signed_at=now,
                        signed_recorded_by=actor_id)
    audit.record(conn, work_order_id, actor_id, "service_report.signed", {"kind": kind})
    return {"ok": True, "replayed": False, "report_version": version}


# ---- customer link ----------------------------------------------------------------------------


def _ops(conn: Connection, actor_id: str, work_order_id: str) -> ToolError | None:
    actor = store.get_user(conn, actor_id)
    if actor is None or actor.role != Role.OPS:
        return _err(ErrorCode.FORBIDDEN, "Only the office manages customer links")
    if store.get_work_order(conn, work_order_id) is None:
        return _err(ErrorCode.NOT_ASSIGNED, "No such job")
    return None


def create_link(conn: Connection, actor_id: str, work_order_id: str,
                hours: int) -> dict[str, Any] | ToolError:
    if (denied := _ops(conn, actor_id, work_order_id)) is not None:
        return denied
    if not 1 <= hours <= sr.MAX_LINK_HOURS:
        return _err(ErrorCode.ILLEGAL_STATE, f"A link lasts 1 to {sr.MAX_LINK_HOURS} hours")
    now = _now()
    token, link_id = sr.new_token(), uuid.uuid4().hex
    repo.add_link(conn, id=link_id, work_order_id=work_order_id, token_hash=sr.hash_token(token),
                  created_by=actor_id, created_at=now, expires_at=now + timedelta(hours=hours))
    audit.record(conn, work_order_id, actor_id, "service_report.link_created",
                 {"link_id": link_id, "hours": hours})
    return {"ok": True, "link_id": link_id, "token": token,
            "expires_at": (now + timedelta(hours=hours)).isoformat()}


def list_links(conn: Connection, actor_id: str,
               work_order_id: str) -> dict[str, Any] | ToolError:
    if (denied := _ops(conn, actor_id, work_order_id)) is not None:
        return denied
    now = _now()
    items = [{"link_id": r["id"], "created_at": r["created_at"].isoformat(),
              "expires_at": r["expires_at"].isoformat(),
              "revoked_at": r["revoked_at"].isoformat() if r["revoked_at"] else None,
              "active": r["revoked_at"] is None and r["expires_at"] > now}
             for r in repo.links(conn, work_order_id)]
    return {"ok": True, "links": items}


def revoke_link(conn: Connection, actor_id: str, work_order_id: str,
                link_id: str) -> dict[str, Any] | ToolError:
    if (denied := _ops(conn, actor_id, work_order_id)) is not None:
        return denied
    if not repo.link_exists(conn, link_id, work_order_id):
        return _err(ErrorCode.NOT_ASSIGNED, "No such link")
    done = repo.revoke_link(conn, link_id, work_order_id, actor_id, _now())
    if done:
        audit.record(conn, work_order_id, actor_id, "service_report.link_revoked",
                     {"link_id": link_id})
    return {"ok": True, "replayed": not done}


def public_report(conn: Connection, store_: PhotoStore | None, token: str,
                  now: datetime | None = None) -> dict[str, Any] | ToolError:
    """The customer view for a token.

    Unknown token: NOT_ASSIGNED. Expired or revoked: ILLEGAL_STATE.
    """
    link = repo.link_by_hash(conn, sr.hash_token(token))
    if link is None:
        return _err(ErrorCode.NOT_ASSIGNED, "This link is not valid")
    if link["revoked_at"] is not None or link["expires_at"] <= (now or _now()):
        return _err(ErrorCode.ILLEGAL_STATE, "This link has expired or was withdrawn")
    wo_id = link["work_order_id"]
    report = build_service_report(conn, wo_id)
    raw = timeline_repo.load(conn, wo_id)
    if report is None or raw is None:
        return _err(ErrorCode.NOT_ASSIGNED, "This link is not valid")
    report = _with_service_data(conn, report, store_)
    entries = tl.order(tl.build_entries(raw))
    return sr.customer_view(report, entries, report["photos"], link["expires_at"])


def purge_expired(conn: Connection, store_: PhotoStore, now: datetime | None = None) -> int:
    """Delete photos past their retention date, object first and then mark the row.

    Not scheduled: the owner runs it (docs/runbook.md, "Service report"). Returns the count.
    """
    now = now or _now()
    count = 0
    for p in repo.expired_photos(conn, now):
        store_.delete(p["storage_key"])
        repo.mark_purged(conn, p["id"], now)
        audit.record(conn, p["work_order_id"], "system", "service_report.photo_purged",
                     {"photo_id": p["id"]})
        count += 1
    return count
