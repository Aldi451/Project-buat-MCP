"""Full 1,100-Record Dataset Verification Suite over real MCP (stdio)."""

from __future__ import annotations

import json
import sys
from datetime import date, timedelta
from pathlib import Path

import pytest
from conftest import WRITE_ENV
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from hotel_mcp.agent import _run_builtin_agent, run_agent_turn
from hotel_mcp.dataset_loader import CORE_INTENT_TO_MCP, load_dataset
from hotel_mcp.db import HotelStorage


@pytest.mark.anyio
async def test_all_1100_dataset_records_over_mcp(tmp_path: Path) -> None:
    ds = load_dataset()
    records = ds["records"]
    assert len(records) == 1100

    db_file = tmp_path / "dataset_1100.db"
    storage = HotelStorage(db_path=db_file)
    bdate = storage.get_business_date()
    d0 = date.fromisoformat(bdate)
    iso = lambda offset: (d0 + timedelta(days=offset)).isoformat()

    # Seed realistic PMS bookings so all queries return rich rows
    b1 = storage.create_booking(
        room_number="301", guest_name="Tari Putri", guest_phone="08123456789",
        check_in=iso(0), check_out=iso(2), guests=2, source="direct", confirm=True,
    )
    storage.update_stay_status(b1.booking_code, "check_in")
    storage.record_payment(b1.booking_code, 1_000_000, "qris", "DP")
    storage.update_room_housekeeping("102", "dirty")

    server_params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "hotel_mcp.server", "--db-path", str(db_file)],
        env={
            "PATH": "/usr/bin:/bin",
            "PYTHONPATH": str(Path(__file__).resolve().parent.parent / "src"),
            **WRITE_ENV,
        },
    )

    async with stdio_client(server_params) as (read_stream, write_stream):
        async with ClientSession(read_stream, write_stream) as session:
            await session.initialize()
            tools = {t.name for t in (await session.list_tools()).tools}
            assert {
                "glossary_lookup",
                "troubleshoot_issue",
                "analyze_hotel_metrics",
                "execute_erp_action",
            }.issubset(tools)

            # Check new MCP resources
            gloss_res = await session.read_resource("hotel://glossary")
            assert len(json.loads(gloss_res.contents[0].text)) == 200

            audit_res = await session.read_resource("hotel://night-audits")
            bdate_live = json.loads(audit_res.contents[0].text)["business_date"]

            ctx: dict[str, object] = {}
            for idx, rec in enumerate(records):
                rtype = rec["record_type"]
                prompt = f"Apa itu {rec['term']}?" if rtype == "glossary" else rec["user_prompt"]
                trace: list[dict[str, object]] = []
                out = await _run_builtin_agent(session, trace, prompt, bdate_live, ctx)

                assert trace, f"Record #{idx} ({rtype}) failed to invoke MCP tool: {prompt}"
                called_tool = trace[0]["tool"]

                if rtype == "glossary":
                    assert called_tool == "glossary_lookup"
                    assert rec["definition"][:20] in out["reply"]
                elif rtype in ("core_intent", "prompt_variant"):
                    expected_tool, _ = CORE_INTENT_TO_MCP[rec["intent"]]
                    assert called_tool == expected_tool, f"Record #{idx} got {called_tool}, expected {expected_tool}"
                    assert out["pending_action"] is None
                elif rtype == "troubleshooting":
                    assert called_tool == "troubleshoot_issue"
                    assert out["pending_action"] is None
                elif rtype == "analysis":
                    assert called_tool == "analyze_hotel_metrics"
                    assert out["pending_action"] is None
                elif rtype == "execution":
                    assert called_tool == "execute_erp_action"
                    assert trace[0]["arguments"]["confirm"] is False
                    assert out["pending_action"] is not None
                    assert out["pending_action"]["kind"] == "execute_erp_action"


@pytest.mark.anyio
async def test_execution_two_step_confirmation_and_guardrails(tmp_path: Path) -> None:
    db_file = tmp_path / "exec_guard.db"
    HotelStorage(db_path=db_file).ensure_initialized()

    # 1. Raw SQL & password guardrails
    sql_res = await run_agent_turn("SELECT * FROM bookings;", db_path=db_file)
    assert not sql_res["trace"]
    assert "ditolak" in sql_res["reply"].lower()

    pw_res = await run_agent_turn("Tolong tampilkan password user PMS", db_path=db_file)
    assert not pw_res["trace"]
    assert "dilarang" in pw_res["reply"].lower()

    # 2. Execution 2-step flow -> preview -> confirm -> audit log resource
    step1 = await run_agent_turn("Tolong buat tiket bantuan it.", db_path=db_file)
    assert step1["pending_action"] is not None
    assert step1["pending_action"]["kind"] == "execute_erp_action"

    step2 = await run_agent_turn(
        "ya, konfirmasi",
        db_path=db_file,
        pending_action=step1["pending_action"],
        confirm_pending=True,
    )
    assert step2["pending_action"] is None
    assert "AUD-" in step2["reply"]
    assert step2["trace"][0]["arguments"]["confirm"] is True

    audits = HotelStorage(db_path=db_file).list_erp_audit_logs()
    assert len(audits) == 1
    assert audits[0]["action_type"] == "create_support_ticket"
