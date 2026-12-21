"""Narrow read/write operations for the configured PowerFO room table."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Literal

from hotel_mcp.db_registry import get_database
from hotel_mcp.write_guard import require_mcp_write_allowed

FoHousekeepingCode = Literal["C", "D", "R", "M"]
_FO_HOUSEKEEPING_CODES = {"C", "D", "R", "M"}


def _env_list(name: str) -> set[str]:
    return {value.strip().upper() for value in os.getenv(name, "").split(",") if value.strip()}


def _writes_enabled() -> bool:
    return os.getenv("HOTEL_MCP_FO_ROOM_STATUS_WRITES_ENABLED", "").strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }


def update_fo_room_status(
    room_number: str,
    status_code: FoHousekeepingCode,
    confirm: bool = False,
    hotel: str | None = None,
) -> dict[str, Any]:
    """Preview or allowlist-gated update of one FOROOM.STATUS_HK value."""
    room = room_number.strip()
    status = str(status_code).strip().upper()
    if not room:
        raise ValueError("Room number must not be empty.")
    if status not in _FO_HOUSEKEEPING_CODES:
        raise ValueError("FO housekeeping status must be one of C, D, R, or M.")

    writes_enabled = _writes_enabled()
    allowed_rooms = _env_list("HOTEL_MCP_FO_ROOM_STATUS_ALLOWED_ROOMS")
    allowed_codes = _env_list("HOTEL_MCP_FO_ROOM_STATUS_ALLOWED_CODES")
    if confirm:
        require_mcp_write_allowed("update_fo_room_status")
        if not writes_enabled:
            raise PermissionError(
                "FO room-status updates are disabled. Enable "
                "HOTEL_MCP_FO_ROOM_STATUS_WRITES_ENABLED to permit writes."
            )
        if room.upper() not in allowed_rooms:
            raise PermissionError(f"Room '{room}' is not in the FO room-status allowlist.")
        if status not in allowed_codes:
            raise PermissionError(f"Status '{status}' is not in the FO status-code allowlist.")

    entry = get_database("fo") if hotel is None else get_database("fo", hotel)
    if entry["type"] != "firebird":
        raise ValueError("The configured FO database must be Firebird to update FOROOM.")

    try:
        import fdb
    except ImportError as exc:
        raise RuntimeError("Firebird driver `fdb` is required to update FOROOM.") from exc

    connect_args: dict[str, Any] = {
        "dsn": str(Path(entry["path"]).expanduser().resolve()),
        "charset": "UTF-8",
    }
    if entry.get("user"):
        connect_args["user"] = entry["user"]
    if entry.get("password"):
        connect_args["password"] = entry["password"]

    connection = fdb.connect(**connect_args)
    try:
        cursor = connection.cursor()
        cursor.execute(
            """
            SELECT ROOM, STATUS_FO, STATUS_HK, STATUS_HKFO, FLAG_OUT_OF_SERVICE
            FROM FOROOM
            WHERE ROOM = ?
            """,
            (room,),
        )
        current = cursor.fetchone()
        if current is None:
            raise FileNotFoundError(f"Room '{room}' not found in FO.FOROOM.")

        old_status = str(current[2] or "").strip().upper()
        if status == "R" and current[4]:
            raise ValueError(f"Room '{room}' is flagged out of service and cannot be marked Ready.")

        if not confirm:
            return {
                "ok": True,
                "preview": True,
                "confirm_required": True,
                "writes_enabled": writes_enabled,
                "room_number": str(current[0]).strip(),
                "current_room_status": f"{str(current[1] or '').strip()}{old_status}",
                "current_hk_status": str(current[3] or "").strip(),
                "requested_status_hk": status,
                "would_change": old_status != status,
            }

        if old_status != status:
            cursor.execute(
                "UPDATE FOROOM SET STATUS_HK = ? WHERE ROOM = ?",
                (status, room),
            )
            cursor.execute(
                """
                SELECT ROOM, STATUS_FO, STATUS_HK, STATUS_HKFO
                FROM FOROOM
                WHERE ROOM = ?
                """,
                (room,),
            )
            updated = cursor.fetchone()
            if updated is None or str(updated[2] or "").strip().upper() != status:
                raise RuntimeError(f"FO.FOROOM did not retain status {status} for room '{room}'.")
            connection.commit()
        else:
            updated = current[:4]

        return {
            "ok": True,
            "database": "fo",
            "source": "FOROOM.STATUS_HK",
            "room_number": str(updated[0]).strip(),
            "old_status": old_status,
            "status_hk": str(updated[2] or "").strip().upper(),
            "room_status": (
                f"{str(updated[1] or '').strip()}{str(updated[2] or '').strip()}"
            ),
            "hk_status": str(updated[3] or "").strip(),
            "changed": old_status != status,
            "preview": False,
        }
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()
