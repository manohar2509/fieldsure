"""Resolve non-secret mail settings without dropping them on a later deploy.

Input is the existing Core service description on stdin; output merges into the
new env file. SMTP credentials are only Secret Manager references in deploy.sh.
"""
from __future__ import annotations

import json
import os
import sys
from urllib.parse import urlsplit


def resolve(existing: dict | list, settings: dict[str, str], default_url: str) -> dict[str, str]:
    if isinstance(existing, list):
        if len(existing) > 1:
            raise ValueError("Expected one Core service")
        existing = existing[0] if existing else {}
    containers = existing.get("spec", {}).get("template", {}).get("spec", {}).get("containers", [])
    previous = {
        item["name"]: item.get("value", "")
        for item in (containers[0].get("env", []) if containers else [])
        if item.get("name") in {"SMTP_HOST", "SMTP_PORT", "SMTP_FROM", "APP_PUBLIC_URL"}
    }
    result = {
        key: settings.get(key) or previous.get(key) or default
        for key, default in (("SMTP_HOST", ""), ("SMTP_PORT", "587"), ("SMTP_FROM", ""),
                             ("APP_PUBLIC_URL", default_url))
    }
    enabled = settings.get("SMTP_ENABLED", "")
    if enabled not in {"", "true", "false"}:
        raise ValueError("SMTP_ENABLED must be true or false")
    if enabled == "false":
        result["SMTP_HOST"] = ""
    if enabled == "true" and not result["SMTP_HOST"]:
        raise ValueError("SMTP_HOST is required when SMTP_ENABLED=true")
    url = urlsplit(result["APP_PUBLIC_URL"])
    _ = url.port  # Reject malformed and out-of-range ports before any cloud mutation.
    if (url.scheme != "https" or not url.hostname
            or url.hostname in {"localhost", "127.0.0.1", "::1"}
            or url.username or url.password
            or url.path not in {"", "/"} or url.query or url.fragment):
        raise ValueError("APP_PUBLIC_URL must be an HTTPS web origin")
    result["APP_PUBLIC_URL"] = result["APP_PUBLIC_URL"].rstrip("/")
    if result["SMTP_HOST"] and (
            not result["SMTP_PORT"].isdigit() or int(result["SMTP_PORT"]) not in {465, 587}
            or "@" not in result["SMTP_FROM"]
            or any(c in result["SMTP_FROM"] for c in "\r\n")):
        raise ValueError("SMTP needs port 465 or 587 and a valid SMTP_FROM address")
    return result


if __name__ == "__main__":
    try:
        values = resolve(json.load(sys.stdin), dict(os.environ), sys.argv[2])
        with open(sys.argv[1]) as stream:
            values = {**json.load(stream), **values}
        with open(sys.argv[1], "w") as stream:
            json.dump(values, stream)
    except (ValueError, KeyError, IndexError):
        # Never echo settings or raw service configuration on a validation failure.
        sys.exit("Invalid mail configuration: check SMTP settings and the HTTPS APP_PUBLIC_URL")
