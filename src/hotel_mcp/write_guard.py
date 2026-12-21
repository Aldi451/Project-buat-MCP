"""Fail-closed policy for state-changing MCP tools."""

from __future__ import annotations

import hmac
import os

ADMIN_TOKEN_ENV = "HOTEL_MCP_ADMIN_TOKEN"


def mcp_writes_enabled() -> bool:
    """True bila tool tulis MCP diaktifkan eksplisit lewat environment."""
    return os.getenv("HOTEL_MCP_WRITES_ENABLED", "").strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }


def require_mcp_write_allowed(tool_name: str) -> None:
    enabled = mcp_writes_enabled()
    if not enabled:
        raise PermissionError(
            "MCP writes are disabled. Set HOTEL_MCP_WRITES_ENABLED=true "
            "to enable explicitly allowlisted write tools."
        )

    allowed_tools = {
        name.strip().lower()
        for name in os.getenv("HOTEL_MCP_ALLOWED_WRITE_TOOLS", "").split(",")
        if name.strip()
    }
    if tool_name.strip().lower() not in allowed_tools:
        raise PermissionError(
            f"MCP write tool '{tool_name}' is not in HOTEL_MCP_ALLOWED_WRITE_TOOLS."
        )


def require_admin_authorization(authorization: str | None) -> None:
    """Require the configured bearer token for remote administrative changes."""
    expected_token = os.getenv(ADMIN_TOKEN_ENV, "")
    if len(expected_token) < 32:
        raise PermissionError(
            f"Administrative changes are disabled. Configure {ADMIN_TOKEN_ENV} "
            "with a token of at least 32 characters."
        )

    scheme, separator, supplied_token = (authorization or "").partition(" ")
    if not separator or scheme.lower() != "bearer" or not supplied_token:
        raise PermissionError("Admin bearer token is required.")
    if not hmac.compare_digest(supplied_token, expected_token):
        raise PermissionError("Invalid admin bearer token.")
