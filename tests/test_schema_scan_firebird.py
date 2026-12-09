"""Test pindai skema Firebird dengan driver tiruan (tanpa server Firebird).

Menguji dua hal:
1. Regresi: query exception harus memakai kolom `RDB$MESSAGE` (bukan
   `RDB$EXCEPTION_MESSAGE` yang pernah bikin scan gagal total, SQLCODE -206).
2. Ketahanan: kegagalan satu bagian metadata (mis. exceptions) tidak
   mematikan seluruh scan — bagian lain tetap terisi + ada `warnings`.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

from hotel_mcp.schema_scan import _scan_firebird

# ---------------------------------------------------------------------------
# Driver fdb tiruan
# ---------------------------------------------------------------------------

_RELATIONS = [
    ("ROOM", 0, None),
    ("V_ROOM_STATS", 1, "View laporan"),
]
_COLUMNS = [
    ("ROOM_NO", 37, 32, None, None, 0, None, None),
    ("RATE", 7, 8, None, 0, 0, "0", None),
]
_PROCEDURES = [("SP_SYNC_ROOM", 1, "Sinkron kamar", "BEGIN\n  SUSPEND;\nEND")]
_PROC_PARAMS = [("P_ROOM", 0, 37), ("P_STATUS", 1, 7)]
_TRIGGERS = [("TRG_ROOM_AI", "ROOM", 2, 0, None, "BEGIN\n  NULL;\nEND")]
_INDEXES = [("IDX_ROOM_NO", "ROOM", 1, 0, "ROOM_NO")]
_GENERATORS = [("GEN_ROOM", 0)]
_EXCEPTIONS = [("E_NO_STOCK", "Stok tidak cukup")]
_DOMAINS = [("ADDR_TYPE", 37, 31, None, None)]


class _FakeCursor:
    def __init__(self, fail_on: str | None = None) -> None:
        self.log: list[str] = []
        self._result: list[tuple] = []
        self._fail_on = fail_on

    def execute(self, sql: str, params: tuple | None = None) -> None:  # noqa: ARG002
        self.log.append(sql)
        key = " ".join(sql.lower().split())

        # Guard regresi: nama kolom yang salah ini tidak boleh muncul lagi.
        assert "rdb$exception_message" not in key, (
            "Kolom RDB$EXCEPTION_MESSAGE tidak ada di Firebird — pakai RDB$MESSAGE"
        )

        if self._fail_on and self._fail_on in key:
            raise RuntimeError(f"simulated failure on {self._fail_on}")

        if "count(*)" in key:
            self._result = [(5,)]
        elif "rdb$relation_fields" in key:
            # Hanya ROOM yang punya kolom; view lain kosong agar total = 2.
            rel = (params or ("",))[0]
            self._result = list(_COLUMNS) if rel == "ROOM" else []
        elif "rdb$relations" in key:
            self._result = list(_RELATIONS)
        elif "rdb$procedure_parameters" in key:
            self._result = list(_PROC_PARAMS)
        elif "rdb$procedures" in key:
            self._result = list(_PROCEDURES)
        elif "rdb$triggers" in key:
            self._result = list(_TRIGGERS)
        elif "rdb$indices" in key:
            self._result = list(_INDEXES)
        elif "rdb$generators" in key:
            self._result = list(_GENERATORS)
        elif "rdb$exceptions" in key:
            self._result = list(_EXCEPTIONS)
        elif "rdb$fields" in key:
            self._result = list(_DOMAINS)
        else:
            raise AssertionError(f"SQL tak dikenal di skema tiruan: {sql}")

    def fetchall(self) -> list[tuple]:
        return list(self._result)

    def fetchone(self) -> tuple | None:
        return self._result[0] if self._result else None


class _FakeConn:
    def __init__(self, cursor: _FakeCursor) -> None:
        self._cursor = cursor

    def cursor(self) -> _FakeCursor:
        return self._cursor

    def close(self) -> None:
        pass


def _install_fake_fdb(monkeypatch: pytest.MonkeyPatch, fail_on: str | None = None) -> _FakeCursor:
    cursor = _FakeCursor(fail_on=fail_on)
    fake = type(sys)("fdb")
    fake.connect = lambda **kwargs: _FakeConn(cursor)  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "fdb", fake)
    return cursor


def _entry(tmp_path: Path) -> dict:
    gdb = tmp_path / "hotel.gdb"
    gdb.write_bytes(b"FAKE")
    return {
        "name": "fo",
        "label": "Database FO",
        "type": "firebird",
        "path": str(gdb),
        "user": "",
        "password": "",
    }


# ---------------------------------------------------------------------------
# Test
# ---------------------------------------------------------------------------


def test_firebird_scan_full_success_with_correct_exception_column(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cursor = _install_fake_fdb(monkeypatch)
    result = _scan_firebird(_entry(tmp_path), include_sources=True)

    assert result["ok"] is True, result.get("error")
    assert result.get("warnings") == []

    t = result["totals"]
    assert t["tables"] == 1
    assert t["views"] == 1
    assert t["columns"] == 2
    assert t["procedures"] == 1
    assert t["triggers"] == 1
    assert t["indexes"] == 1
    assert t["generators"] == 1
    assert t["exceptions"] == 1
    assert t["domains"] == 1

    # Detail per objek
    assert result["tables"][0]["name"] == "ROOM"
    assert result["tables"][0]["row_count"] == 5
    assert {c["name"] for c in result["tables"][0]["columns"]} == {"ROOM_NO", "RATE"}
    assert result["views"][0]["name"] == "V_ROOM_STATS"
    proc = result["procedures"][0]
    assert proc["kind"] == "selectable"
    assert [p["direction"] for p in proc["parameters"]] == ["input", "output"]
    assert "SUSPEND" in proc["source"]
    trg = result["triggers"][0]
    assert trg["timing"] == "AFTER INSERT"
    assert trg["table"] == "ROOM"
    assert result["indexes"][0]["columns"] == ["ROOM_NO"]
    assert result["exceptions"][0] == {"name": "E_NO_STOCK", "message": "Stok tidak cukup"}
    assert result["discovered_tools"]

    # Query exception benar-benar memakai RDB$MESSAGE
    exc_sql = next(s for s in cursor.log if "rdb$exceptions" in s.lower())
    assert "rdb$message" in exc_sql.lower()


def test_firebird_scan_survives_single_section_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Kegagalan pada satu bagian (exceptions) tidak mematikan scan lainnya."""
    _install_fake_fdb(monkeypatch, fail_on="rdb$exceptions")
    result = _scan_firebird(_entry(tmp_path), include_sources=False)

    assert result["ok"] is True, result.get("error")

    # Bagian yang gagal dicatat, bukan menggagalkan scan
    assert len(result["warnings"]) == 1
    assert "Exceptions" in result["warnings"][0]
    assert result["exceptions"] == []

    # Bagian lain tetap terisi penuh
    t = result["totals"]
    assert t["tables"] == 1
    assert t["views"] == 1
    assert t["procedures"] == 1
    assert t["triggers"] == 1
    assert t["indexes"] == 1
    assert t["generators"] == 1
    assert t["domains"] == 1
    assert result["tables"][0]["name"] == "ROOM"


def test_firebird_scan_survives_procedure_parameter_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Kegagalan query parameter SP: SP tetap muncul tanpa parameter."""
    _install_fake_fdb(monkeypatch, fail_on="rdb$procedure_parameters")
    result = _scan_firebird(_entry(tmp_path), include_sources=False)

    assert result["ok"] is True, result.get("error")
    assert result["procedures"][0]["name"] == "SP_SYNC_ROOM"
    assert result["procedures"][0]["parameters"] == []
    assert any("SP_SYNC_ROOM" in w for w in result["warnings"])
    assert result["totals"]["tables"] == 1
