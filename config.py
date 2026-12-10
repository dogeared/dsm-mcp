"""Configuration from environment variables for dsm-mcp."""
from __future__ import annotations

import os
from typing import Optional

from dsm_client import DSM


def _bool(name: str, default: bool) -> bool:
    v = os.getenv(name)
    if v is None or v.strip() == "":
        return default
    return v.strip().lower() in ("1", "true", "yes", "on")


def _build() -> Optional[DSM]:
    url = os.getenv("DSM_URL", "").strip()
    account = os.getenv("DSM_ACCOUNT", "").strip()
    password = os.getenv("DSM_PASSWORD", "").strip()
    if not (url and account and password):
        return None
    return DSM(
        base_url=url,
        account=account,
        password=password,
        otp_code=os.getenv("DSM_OTP_CODE", "").strip(),
        device_id=os.getenv("DSM_DEVICE_ID", "").strip(),
        verify_ssl=_bool("DSM_VERIFY_SSL", True),
    )


DSM_CLIENT = _build()

MCP_AUTH_TOKEN = os.getenv("MCP_AUTH_TOKEN", "").strip()
# Escape hatch for local development ONLY: serve with no bearer token. Without
# this, an empty MCP_AUTH_TOKEN makes the server refuse to start (fail closed).
MCP_ALLOW_UNAUTHENTICATED = _bool("MCP_ALLOW_UNAUTHENTICATED", False)

# dsm_raw_call can invoke ANY DSM API method, including destructive ones. It is
# only registered as a tool when this is explicitly enabled.
DSM_ENABLE_RAW_CALL = _bool("DSM_ENABLE_RAW_CALL", False)
HOST = os.getenv("HOST", "0.0.0.0")
PORT = int(os.getenv("PORT", "8788"))
