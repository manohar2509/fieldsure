"""Where a job stands, in one plain sentence, and the limit on spoken read-backs.

Pure functions: no database, no clock. The technician screen shows the same sentence in its own
copy (`apps/web/src/core/copy.ts`), and the resume turn tells the agent to say it, so the screen
and the voice agree. The read-back limit is spec section 4: after two read-backs of one draft
version the agent stops asking by voice and points to the Confirm button.
"""
from __future__ import annotations

from services.core.domain.state.phase import Phase

MAX_READBACK_PROMPTS = 2

_LINES: dict[str, dict[str, str]] = {
    "en": {
        "IDLE": "No draft yet.",
        "DRAFTING": "Drafting, version {v}.",
        "AWAITING_APPROVAL": "Waiting for the manager, version {v}.",
        "APPROVED": "Manager approved version {v}. Ready to read back.",
        "READING_BACK": "Read-back ready, version {v}.",
        "AWAITING_CONFIRMATION": "Waiting for your confirmation, version {v}.",
        "COMMITTED": "Saved, version {v}.",
        "CLOSED": "This draft is closed.",
    },
    "hi-en": {
        "IDLE": "Abhi koi draft nahi hai.",
        "DRAFTING": "Draft ban raha hai, version {v}.",
        "AWAITING_APPROVAL": "Manager ka intezaar hai, version {v}.",
        "APPROVED": "Manager ne version {v} approve kiya. Read-back ke liye ready.",
        "READING_BACK": "Read-back ready hai, version {v}.",
        "AWAITING_CONFIRMATION": "Aapke confirm ka intezaar hai, version {v}.",
        "COMMITTED": "Save ho gaya, version {v}.",
        "CLOSED": "Yeh draft band hai.",
    },
    "te-en": {
        "IDLE": "Ippudu draft ledu.",
        "DRAFTING": "Draft avutondi, version {v}.",
        "AWAITING_APPROVAL": "Manager kosam wait chestunnam, version {v}.",
        "APPROVED": "Manager version {v} approve chesaru. Read-back ki ready.",
        "READING_BACK": "Read-back ready, version {v}.",
        "AWAITING_CONFIRMATION": "Mee confirm kosam wait chestunnam, version {v}.",
        "COMMITTED": "Save ayindi, version {v}.",
        "CLOSED": "Ee draft closed.",
    },
}

_TAP_LINES = {
    "en": "I have read it twice. Please tap Confirm.",
    "hi-en": "Do baar padh diya. Confirm button dabaiye.",
    "te-en": "Rendu sarlu chadivanu. Confirm button nokkandi.",
}


def _lang(language: str | None) -> str:
    return language if language in _LINES else "en"


def where_am_i(phase: Phase | str, version: int | None, language: str | None = None) -> str:
    """The one-line status for a phase. Unknown phases read as the closed line, never a guess."""
    key = phase.value if isinstance(phase, Phase) else str(phase)
    table = _LINES[_lang(language)]
    return table.get(key, table["CLOSED"]).format(v=version if version is not None else "")


def tap_only_line(language: str | None = None) -> str:
    """Spoken once the draft version has been read back MAX_READBACK_PROMPTS times."""
    return _TAP_LINES[_lang(language)]


def readback_budget_spent(prompts_so_far: int) -> bool:
    return prompts_so_far >= MAX_READBACK_PROMPTS
