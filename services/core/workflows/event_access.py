"""Fresh per-event authorization for browser event streams."""
from sqlalchemy import Connection

from services.core.db.repo import store
from services.core.domain.vocab import READ_ALL_ROLES


def can_receive(conn: Connection, actor_id: str, payload: dict) -> bool:
    """Use current roles and assignment, never a cached subscription-time job list."""
    user = store.get_user(conn, actor_id)
    if user is None:
        return False
    if payload.get("event") == "resync":
        return True  # Queue overflow contains no job or business data.
    if user.role in READ_ALL_ROLES:
        return True
    work_order_id = payload.get("work_order_id")
    if not isinstance(work_order_id, str):
        return False
    return store.can_access(user, store.get_work_order(conn, work_order_id))
