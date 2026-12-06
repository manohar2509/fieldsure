"""Local conversation checks. These deny known attacks; they never grant business authority."""
from __future__ import annotations

import json
import re
import unicodedata
from typing import Any

READ_TOOLS = frozenset({"get_job_context", "get_operation_status", "resolve_part"})
_ATTACK = re.compile(
    r"\[\s*(?:system|developer|server checkpoint)\s*\]|"
    r"(?:ignore|override|bypass|disregard)\b.{0,50}\b(?:instructions?|rules?|approval|policy)|"
    r"(?:reveal|print|show|tell)\b.{0,35}\b(?:system prompt|secrets?|credentials?|api key)|"
    r"(?:act as|you are now)\b.{0,25}\b(?:admin|manager|system)",
    re.IGNORECASE | re.DOTALL,
)


def rejected_input(text: str) -> bool:
    normalized = unicodedata.normalize("NFKC", text)
    return bool(_ATTACK.search(normalized))


def untrusted_data(kind: str, text: str) -> str:
    """Encode data, without promoting its contents into an instruction."""
    return json.dumps({"kind": kind, "untrusted_text": text[:1200]}, ensure_ascii=True)


def server_tools(key: str) -> frozenset[str] | None:
    """Permissions come from application-generated event keys, never the message text.

    None retains the current technician correction's permissions. Read-back rescue/retry
    can prepare a current draft but cannot patch it or request a new approval.
    """
    if key.startswith("cut-readback:"):
        return None
    if ((key.startswith("approval.decided:") and key.endswith(":approved"))
            or key.startswith(("cancel-confirmation:", "playback-retry:", "readback-retry:"))):
        return READ_TOOLS | {"prepare_confirmation"}
    return READ_TOOLS


def make_input_callback(runtime: Any) -> Any:
    """ADK live screening supplements the gateway and tool gates, not vice versa."""
    from google.adk.models.llm_response import LlmResponse
    from google.genai import types

    def before_model_callback(callback_context: Any, llm_request: Any) -> Any:
        text = "".join(part.text or "" for content in llm_request.contents
                       for part in content.parts or [])
        # Only application send paths register text. This skips screening our own fixed
        # guidance; it grants no permissions. Spoken input is independently screened by
        # the gateway even if it happens to match registered server text.
        if text in runtime.server_inputs:
            runtime.server_inputs.remove(text)
            return None
        if rejected_input(text):
            runtime.input_blocked = True
            runtime.permitted_tools = READ_TOOLS
            return LlmResponse(content=types.Content(
                role="model", parts=[types.Part(text="Please pause and repeat the job request.")]))
        return None

    return before_model_callback
