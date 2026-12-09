"""Test analytics_hints: peta kolom uang/tanggal/status untuk merangkum data.

Tujuan: setelah pindai skema, model AI harus bisa BELAJAR merangkum data
(revenue, transaksi, kamar terjual, statistik tamu) tanpa membaca tiap tabel —
caranya lewat `analytics_hints` di hasil scan + instruksi/docstring server.
"""

from __future__ import annotations

import json
import sqlite3
import sys
from pathlib import Path

import pytest
from mcp import ClientSession, StdioServerParameters, stdio_client

from hotel_mcp.schema_scan import _build_analytics_hints


# ---------------------------------------------------------------------------
# Unit: klasifikasi kolom
# ---------------------------------------------------------------------------


def test_build_analytics_hints_classification() -> None:
    hints = _build_analytics_hints(
        [
            {
                "name": "bookings",
                "columns": [
                    {"name": "ID"},
                    {"name": "GUEST"},
                    {"name": "CHECK_IN"},       # tanggal (exact)
                    {"name": "TOTAL_AMOUNT"},   # uang
                    {"name": "STATUS"},         # status
                    {"name": "ROOM_TYPE"},      # status/kategori (endswith _type)
                    {"name": "PAYMENT_STATUS"}, # status — BUKAN uang
                ],
            },
            {
                "name": "payments",
                "columns": [
                    {"name": "AMOUNT"},         # uang
                    {"name": "PAID_AT"},        # tanggal — TIDAK boleh ikut uang
                    {"name": "METHOD"},         # kategori GROUP BY
                ],
            },
            {"name": "empty_view", "columns": []},
        ]
    )

    money = {(m["table"], m["column"]) for m in hints["money_columns"]}
    dates = {(d["table"], d["column"]) for d in hints["date_columns"]}
    statuses = {(s["table"], s["column"]) for s in hints["status_columns"]}

    assert ("bookings", "TOTAL_AMOUNT") in money
    assert ("payments", "AMOUNT") in money
    # Kolom tanggal tidak boleh di-SUM
    assert ("payments", "PAID_AT") not in money
    assert ("payments", "PAID_AT") in dates
    assert ("bookings", "CHECK_IN") in dates
    assert ("bookings", "STATUS") in statuses
    assert ("bookings", "ROOM_TYPE") in statuses
    assert ("payments", "METHOD") in statuses
    assert ("bookings", "PAYMENT_STATUS") in statuses
    assert ("bookings", "PAYMENT_STATUS") not in money
    # Kolom biasa tidak masuk apa pun
    assert ("bookings", "GUEST") not in money | dates | statuses
    assert "tips" in hints and "GROUP BY" in hints["tips"]


def test_build_analytics_hints_caps_list() -> None:
    cols = [{"name": f"AMOUNT_{i}"} for i in range(100)]
    hints = _build_analytics_hints([{"name": "big", "columns": cols}])
    assert len(hints["money_columns"]) == 40


# ---------------------------------------------------------------------------
# E2E via MCP stdio: scan menghasilkan hints + instruksi/docstring mengajarkan
# cara merangkum
# ---------------------------------------------------------------------------


def _make_analytics_db(path: Path) -> None:
    conn = sqlite3.connect(path)
    conn.executescript(
        """
        CREATE TABLE bookings (
            id INTEGER PRIMARY KEY,
            guest TEXT NOT NULL,
            check_in DATE NOT NULL,
            status TEXT NOT NULL DEFAULT 'confirmed',
            total_amount NUMERIC NOT NULL DEFAULT 0
        );
        CREATE TABLE payments (
            id INTEGER PRIMARY KEY,
            booking_id INTEGER NOT NULL,
            amount NUMERIC NOT NULL,
            paid_at TEXT NOT NULL,
            method TEXT NOT NULL DEFAULT 'cash',
            FOREIGN KEY (booking_id) REFERENCES bookings(id)
        );
        INSERT INTO bookings (guest, check_in, status, total_amount) VALUES
            ('Budi', '2026-12-01', 'checked_out', 1500000),
            ('Siti', '2026-12-01', 'confirmed', 900000),
            ('Andi', '2026-12-02', 'checked_out', 2100000);
        INSERT INTO payments (booking_id, amount, paid_at, method) VALUES
            (1, 1500000, '2026-12-01 14:00:00', 'card'),
            (2, 900000, '2026-12-01 16:30:00', 'cash'),
            (3, 2100000, '2026-12-02 11:00:00', 'transfer');
        """
    )
    conn.commit()
    conn.close()


@pytest.mark.anyio
async def test_analytics_over_mcp(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    cfg = tmp_path / "databases.json"
    db = tmp_path / "analytics.db"
    _make_analytics_db(db)
    cfg.write_text(
        json.dumps(
            {
                "databases": [
                    {"name": "analytics", "label": "Analytics Demo", "type": "sqlite", "path": str(db)},
                ]
            }
        ),
        encoding="utf-8",
    )

    server_params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "hotel_mcp.server", "--db-path", str(tmp_path / "hotel.db")],
        env={
            "PATH": "/usr/bin:/bin",
            "PYTHONPATH": str(Path(__file__).resolve().parent.parent / "src"),
            "HOTEL_MCP_DB_CONFIG": str(cfg),
        },
        cwd=str(tmp_path),
    )

    async with stdio_client(server_params) as (read_stream, write_stream):
        async with ClientSession(read_stream, write_stream) as session:
            init = await session.initialize()

            # Instruksi server mengajarkan alur analytics ke model AI
            assert init.instructions is not None
            assert "analytics_hints" in init.instructions
            assert "SUM" in init.instructions and "GROUP BY" in init.instructions

            # Docstring tool query_database mengajarkan SQL agregat
            tools = {t.name: t for t in (await session.list_tools()).tools}
            assert "GROUP BY" in (tools["query_database"].description or "")
            assert "BELAJAR merangkum" in (tools["scan_database_schema"].description or "")

            # Scan menghasilkan analytics_hints yang benar
            sres = await session.call_tool(
                "scan_database_schema", {"database": "analytics"}
            )
            payload = json.loads(sres.content[0].text)
            assert payload["ok"] is True
            hints = payload["analytics_hints"]
            money = {(m["table"], m["column"]) for m in hints["money_columns"]}
            dates = {(d["table"], d["column"]) for d in hints["date_columns"]}
            statuses = {(s["table"], s["column"]) for s in hints["status_columns"]}
            assert ("bookings", "total_amount") in money
            assert ("payments", "amount") in money
            assert ("payments", "paid_at") in dates
            assert ("bookings", "check_in") in dates
            assert ("bookings", "status") in statuses
            assert ("payments", "method") in statuses

            # Tips ikut terkirim sebagai panduan merangkum
            assert "GROUP BY" in hints["tips"]

            # Bonus: query agregat nyata jalan lewat query_database
            qres = await session.call_tool(
                "query_database",
                {
                    "database": "analytics",
                    "sql": "SELECT check_in, COUNT(*) AS sold, SUM(total_amount) AS revenue "
                    "FROM bookings GROUP BY check_in ORDER BY check_in",
                },
            )
            qp = json.loads(qres.content[0].text)
            assert qp["ok"] is True
            assert qp["row_count"] == 2
            assert qp["data"][0]["revenue"] == 2400000
