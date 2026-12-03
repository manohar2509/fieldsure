"""Stable operation identity: one authorisation per draft."""


def operation_id_for(draft_id: str) -> str:
    return f"OP-{draft_id}"
