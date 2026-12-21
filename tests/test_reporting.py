"""Test laporan teragregasi (report database): PMS + sumber terdaftar.

Menguji:
1. ETL PMS → okupansi/pendapatan harian sesuai definisi (arrival = tanggal
   check_in, okupansi = tiap malam [check_in, check_out), cancel dilewati).
2. ETL sumber terdaftar (pola Firebird) dengan helper di-patch + resilience
   (kegagalan sumber dicatat sebagai warning, tidak mematikan refresh).
3. Wiring tool MCP end-to-end via stdio (instructions + 3 tool baru).
"""

from __future__ import annotations

import json
import sqlite3
import sys
import types
from datetime import date, timedelta
from pathlib import Path

import pytest
from mcp import ClientSession, StdioServerParameters, stdio_client

from hotel_mcp import reporting
from hotel_mcp.db import HotelStorage


def _seed_pms(db_path: Path) -> date:
    storage = HotelStorage(db_path=db_path)
    storage.ensure_initialized()
    today = date.today()
    conn = sqlite3.connect(db_path)
    conn.executescript(
        f"""
        INSERT INTO bookings (booking_code, room_number, guest_name, check_in,
                             check_out, guests_count, total_price, status, created_at)
        VALUES
            ('HTL-9001', '101', 'Budi', '{today - timedelta(days=1)}',
             '{today + timedelta(days=2)}', 2, 1350000, 'checked_in', '{today}'),
            ('HTL-9002', '102', 'Siti', '{today}',
             '{today + timedelta(days=1)}', 1, 450000, 'confirmed', '{today}'),
            ('HTL-9003', '201', 'Andi', '{today - timedelta(days=2)}',
             '{today}', 2, 1500000, 'checked_out', '{today - timedelta(days=2)}'),
            ('HTL-9004', '202', 'Batal', '{today}',
             '{today + timedelta(days=2)}', 1, 900000, 'cancelled', '{today}');

        INSERT INTO charges (booking_code, category, description, quantity,
                             unit_price, subtotal, created_at)
        VALUES ('HTL-9001', 'food', 'Mini bar', 1, 100000, 100000, '{today}');
        """
    )
    conn.commit()
    conn.close()
    return today


@pytest.fixture()
def pms_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> date:
    pms = tmp_path / "hotel.db"
    report = tmp_path / "report.db"
    cfg = tmp_path / "databases.json"
    cfg.write_text(json.dumps({"databases": []}), encoding="utf-8")
    monkeypatch.setenv("HOTEL_MCP_DB_PATH", str(pms))
    monkeypatch.setenv("HOTEL_MCP_REPORT_DB", str(report))
    monkeypatch.setenv("HOTEL_MCP_DB_CONFIG", str(cfg))
    return _seed_pms(pms)


# ---------------------------------------------------------------------------
# 1. ETL PMS + reader
# ---------------------------------------------------------------------------


def test_pms_refresh_and_reports(pms_env: date) -> None:
    today = pms_env

    refresh = reporting.refresh_reports("auto")
    assert refresh["ok"] is True, refresh
    assert "pms" in refresh["results"]
    stats = refresh["results"]["pms"]
    assert stats["total_rooms"] == 6
    assert stats["bookings"] == 4

    # Okupansi hari ini: B1 (in yesterday, out +2) + B2 (in today) = 2 terisi,
    # B3 sudah check-out pagi hari (out = today → tidak dihitung), B4 cancelled.
    occ = reporting.get_occupancy_report(date_from=today.isoformat(), date_to=today.isoformat())
    assert occ["ok"] is True
    assert occ["count"] == 1
    row = occ["rows"][0]
    assert row["source"] == "pms"
    assert row["total_rooms"] == 6
    assert row["occupied"] == 2
    assert row["arrivals"] == 1  # B2 saja (B4 cancelled)
    assert row["departures"] == 1  # B3
    assert row["occupancy_pct"] == 33.33
    assert row["in_house"] == 2

    # Pendapatan bulanan: kamar 1.350.000 + 450.000 + 1.500.000, extra 100.000
    rev = reporting.get_revenue_report(period="monthly")
    assert rev["ok"] is True
    assert rev["totals"]["room_revenue"] == 3_300_000
    assert rev["totals"]["extra_revenue"] == 100_000
    assert rev["totals"]["total_revenue"] == 3_400_000

    # Harian hari ini: 450k (B1) + 450k (B2) + 100k extra
    rev_d = reporting.get_revenue_report(period="daily", date_from=today.isoformat())
    today_row = next(r for r in rev_d["rows"] if r["period"] == today.isoformat())
    assert today_row["room_revenue"] == 900_000
    assert today_row["extra_revenue"] == 100_000

    # Period tidak valid → error jelas
    bad = reporting.get_revenue_report(period="tahunan")
    assert bad["ok"] is False and "daily" in bad["error"]


# ---------------------------------------------------------------------------
# 2. ETL sumber terdaftar (pola Firebird) + resilience
# ---------------------------------------------------------------------------


def _register_fo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    cfg = tmp_path / "databases.json"
    gdb = tmp_path / "FO.gdb"
    gdb.write_bytes(b"FAKE")
    cfg.write_text(
        json.dumps(
            {
                "databases": [
                    {
                        "name": "fo",
                        "label": "FO",
                        "type": "firebird",
                        "path": str(gdb),
                        "user": "",
                        "password": "",
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setenv("HOTEL_MCP_DB_CONFIG", str(cfg))
    monkeypatch.setenv("HOTEL_MCP_REPORT_DB", str(tmp_path / "report.db"))
    # Driver fdb tiruan supaya status driver_ready=True di sandbox tanpa fdb
    monkeypatch.setitem(sys.modules, "fdb", types.ModuleType("fdb"))
    return cfg


def test_registered_source_etl(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _register_fo(tmp_path, monkeypatch)
    today = date.today()

    schema = {
        "ok": True,
        "tables": [
            {"name": "ROOMS", "columns": [{"name": "ROOM_NO"}, {"name": "RATE"}]},
            {
                "name": "BOOKINGS",
                "columns": [
                    {"name": "CHECK_IN"},
                    {"name": "CHECK_OUT"},
                    {"name": "STATUS"},
                ],
            },
            {
                "name": "INVOICES",
                "columns": [{"name": "INV_DATE"}, {"name": "TOTAL_AMOUNT"}],
            },
        ],
    }

    def fake_discover(db_name: str) -> dict:
        assert db_name == "fo"
        return schema

    def fake_query(db_name: str, sql: str, max_rows: int = 1000) -> dict:
        key = " ".join(sql.split()).upper()
        if "COUNT(*)" in key:
            return {"ok": True, "data": [{"C": 10}]}
        if "CHECK_IN" in key:
            return {
                "ok": True,
                "truncated": False,
                "data": [
                    {
                        "CHECK_IN": today.isoformat(),
                        "CHECK_OUT": (today + timedelta(days=2)).isoformat(),
                        "STATUS": "CONF",
                    },
                    {  # cancelled → harus dilewati
                        "CHECK_IN": (today - timedelta(days=1)).isoformat(),
                        "CHECK_OUT": (today + timedelta(days=1)).isoformat(),
                        "STATUS": "CANCELLED",
                    },
                ],
            }
        if "INV_DATE" in key:
            return {
                "ok": True,
                "truncated": False,
                "data": [{"INV_DATE": today.isoformat(), "TOTAL_AMOUNT": 500000}],
            }
        return {"ok": False, "error": f"unknown sql: {sql}"}

    monkeypatch.setattr(reporting, "_discover", fake_discover)
    monkeypatch.setattr(reporting, "_query", fake_query)

    refresh = reporting.refresh_reports("fo")
    assert refresh["ok"] is True, refresh
    stats = refresh["results"]["fo"]
    assert stats["total_rooms"] == 10
    assert stats["warnings"] == []

    occ = reporting.get_occupancy_report(source="fo", date_from=today.isoformat())
    row = next(r for r in occ["rows"] if r["day"] == today.isoformat())
    assert row["arrivals"] == 1  # booking cancelled tidak dihitung
    assert row["occupied"] == 1
    assert row["total_rooms"] == 10

    rev = reporting.get_revenue_report(period="daily", source="fo")
    assert rev["totals"]["total_revenue"] == 500_000


def test_registered_source_failure_is_warning(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _register_fo(tmp_path, monkeypatch)
    monkeypatch.setattr(
        reporting, "_discover", lambda db_name: {"ok": False, "error": "boom"}
    )

    refresh = reporting.refresh_reports("fo")
    assert refresh["ok"] is False
    assert any(w.startswith("fo:") and "boom" in w for w in refresh["warnings"])
    # Meta tetap ditulis supaya TTL berlaku (tidak retry tiap panggilan)
    conn = reporting._report_conn()
    try:
        assert reporting._meta_get(conn, "generated_at")
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# 3. Wiring MCP end-to-end (stdio)
# ---------------------------------------------------------------------------


@pytest.mark.anyio
async def test_report_tools_over_mcp(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pms = tmp_path / "hotel.db"
    today = _seed_pms(pms)
    cfg = tmp_path / "databases.json"
    cfg.write_text(json.dumps({"databases": []}), encoding="utf-8")

    server_params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "hotel_mcp.server", "--db-path", str(tmp_path / "hotel_mcp_main.db")],
        env={
            "PATH": "/usr/bin:/bin",
            "PYTHONPATH": str(Path(__file__).resolve().parent.parent / "src"),
            "HOTEL_MCP_DB_PATH": str(pms),
            "HOTEL_MCP_REPORT_DB": str(tmp_path / "report.db"),
            "HOTEL_MCP_DB_CONFIG": str(cfg),
        },
        cwd=str(tmp_path),
    )

    async with (
        stdio_client(server_params) as (read_stream, write_stream),
        ClientSession(read_stream, write_stream) as session,
    ):
            init = await session.initialize()
            assert init.instructions is not None
            assert "get_revenue_report" in init.instructions
            assert "get_occupancy_report" in init.instructions

            tools = {t.name for t in (await session.list_tools()).tools}
            assert {
                "get_occupancy_report",
                "get_revenue_report",
                "refresh_reports",
            } <= tools

            rres = await session.call_tool("refresh_reports", {"sources": "pms"})
            rp = json.loads(rres.content[0].text)
            assert rp["ok"] is True, rp

            ores = await session.call_tool(
                "get_occupancy_report",
                {"date_from": today.isoformat(), "date_to": today.isoformat()},
            )
            op = json.loads(ores.content[0].text)
            assert op["ok"] is True
            row = op["rows"][0]
            assert row["occupied"] == 2
            assert row["arrivals"] == 1

            vres = await session.call_tool(
                "get_revenue_report", {"period": "monthly"}
            )
            vp = json.loads(vres.content[0].text)
            assert vp["ok"] is True
            assert vp["totals"]["total_revenue"] == 3_400_000
