"""End-to-end MCP tests untuk tool pengaturan database & pindai skema."""

from __future__ import annotations

import json
import sqlite3
import sys
from pathlib import Path

import pytest
from conftest import WRITE_ENV
from mcp import ClientSession, StdioServerParameters, stdio_client


def _make_sqlite(path: Path) -> None:
    conn = sqlite3.connect(path)
    conn.executescript(
        """
        CREATE TABLE rooms (room_no TEXT PRIMARY KEY, rate INTEGER NOT NULL DEFAULT 0);
        CREATE TABLE bookings (id INTEGER PRIMARY KEY, room_no TEXT, guest TEXT,
                               FOREIGN KEY (room_no) REFERENCES rooms(room_no));
        CREATE INDEX idx_bookings_guest ON bookings(guest);
        CREATE TRIGGER bookings_ai AFTER INSERT ON bookings BEGIN SELECT 1; END;
        INSERT INTO rooms (room_no, rate) VALUES ('101', 750000), ('102', 900000);
        """
    )
    conn.commit()
    conn.close()


@pytest.mark.anyio
async def test_database_tools_over_mcp(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    cfg = tmp_path / "databases.json"
    custom = tmp_path / "pos_lite.db"
    _make_sqlite(custom)

    # Konfigurasi default FO/POS/BO + database custom "poslite"
    cfg.write_text(
        json.dumps(
            {
                "databases": [
                    {"name": "fo", "label": "FO", "type": "sqlite", "path": str(tmp_path / "missing.db")},
                    {"name": "pos", "label": "POS", "type": "sqlite", "path": str(custom)},
                    {"name": "bo", "label": "BO", "type": "sqlite", "path": str(tmp_path / "missing2.db")},
                    {"name": "poslite", "label": "POS Lite", "type": "sqlite", "path": str(custom)},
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
            **WRITE_ENV,
        },
        cwd=str(tmp_path),
    )

    async with stdio_client(server_params) as (read_stream, write_stream):
        async with ClientSession(read_stream, write_stream) as session:
            await session.initialize()
            tools = {t.name for t in (await session.list_tools()).tools}
            assert {
                "list_databases",
                "add_database",
                "remove_database",
                "scan_database_schema",
                "describe_database_table",
                "query_database",
            }.issubset(tools)

            # list_databases -> FO / POS / BO + custom
            res = await session.call_tool("list_databases", {})
            dbs = json.loads(res.content[0].text)["databases"]
            names = {d["name"] for d in dbs}
            assert {"fo", "pos", "bo", "poslite"} <= names
            pos_entry = next(d for d in dbs if d["name"] == "pos")
            assert pos_entry["status"]["file_exists"] is True

            # scan_database_schema -> tabel, kolom, trigger, index
            scan = await session.call_tool(
                "scan_database_schema", {"database": "poslite", "include_sources": True}
            )
            schema = json.loads(scan.content[0].text)
            assert schema["ok"] is True
            assert schema["totals"]["tables"] == 2
            assert schema["totals"]["triggers"] == 1
            assert schema["totals"]["indexes"] >= 1
            assert {t["name"] for t in schema["tables"]} == {"rooms", "bookings"}
            assert any(t["name"] == "bookings_ai" for t in schema["triggers"])

            # describe_database_table
            desc = await session.call_tool(
                "describe_database_table", {"database": "poslite", "table": "rooms"}
            )
            d = json.loads(desc.content[0].text)
            assert d["ok"] is True
            assert {c["name"] for c in d["object"]["columns"]} == {"room_no", "rate"}

            # query_database: SELECT boleh, DELETE ditolak
            q = await session.call_tool(
                "query_database",
                {"database": "poslite", "sql": "SELECT room_no, rate FROM rooms ORDER BY room_no"},
            )
            qres = json.loads(q.content[0].text)
            assert qres["ok"] is True
            assert qres["row_count"] == 2
            assert qres["data"][0]["room_no"] == "101"

            bad = await session.call_tool(
                "query_database", {"database": "poslite", "sql": "DELETE FROM rooms"}
            )
            badres = json.loads(bad.content[0].text)
            assert badres["ok"] is False
            assert "Hanya perintah SELECT" in badres["error"]

            # add_database + remove_database lewat MCP
            added = await session.call_tool(
                "add_database",
                {"name": "hr", "db_type": "sqlite", "path": str(custom), "label": "HR"},
            )
            assert json.loads(added.content[0].text)["ok"] is True
            dbs2 = json.loads((await session.call_tool("list_databases", {})).content[0].text)["databases"]
            assert "hr" in {d["name"] for d in dbs2}

            removed = await session.call_tool("remove_database", {"name": "hr"})
            assert json.loads(removed.content[0].text)["ok"] is True
            dbs3 = json.loads((await session.call_tool("list_databases", {})).content[0].text)["databases"]
            assert "hr" not in {d["name"] for d in dbs3}

            # Resource db://list
            list_res = await session.read_resource("db://list")
            assert "poslite" in list_res.contents[0].text

            # Resource db://{name}/schema
            schema_res = await session.read_resource("db://pos/schema")
            payload = json.loads(schema_res.contents[0].text)
            assert payload["ok"] is True
            assert payload["totals"]["tables"] == 2
