"""Unit & End-to-End MCP Protocol Tests for hotel-mcp."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest
from mcp import ClientSession, StdioServerParameters, stdio_client

from hotel_mcp.db import Booking, BookingPreview, HotelStorage


def test_half_open_double_booking_and_same_day_turnover(tmp_path: Path) -> None:
    db = HotelStorage(db_path=tmp_path / "hotel.db")

    # Step 1 preview does not persist (Thu Dec 10 + Fri Dec 11 = 1 weekday + 1 weekend night)
    preview = db.create_booking(
        room_number="101",
        guest_name="Budi Santoso",
        check_in="2026-12-10",
        check_out="2026-12-12",
        guests=2,
        confirm=False,
    )
    assert isinstance(preview, BookingPreview)
    assert preview.weekday_nights == 1
    assert preview.weekend_nights == 1
    assert preview.weekend_surcharge == 90_000
    assert preview.estimated_total == 990_000
    assert db.list_bookings() == []

    # Pure weekday stay (Mon Dec 7 - Wed Dec 9) has 0 surcharge
    weekday_avail = db.check_availability("2026-12-07", "2026-12-09", guests=2, room_type="Standard")
    assert weekday_avail[0].weekend_surcharge == 0
    assert weekday_avail[0].estimated_total == 900_000

    # Step 2 commit persists booking
    booking = db.create_booking(
        room_number="101",
        guest_name="Budi Santoso",
        check_in="2026-12-10",
        check_out="2026-12-12",
        guests=2,
        confirm=True,
    )
    assert isinstance(booking, Booking)
    assert booking.booking_code == "HTL-1001"

    # Overlapping range must be rejected
    with pytest.raises(ValueError, match="already booked"):
        db.create_booking(
            room_number="101",
            guest_name="Siti",
            check_in="2026-12-11",
            check_out="2026-12-13",
            confirm=True,
        )

    # Same-day check-out (12th) -> check-in (12th) MUST be allowed
    next_booking = db.create_booking(
        room_number="101",
        guest_name="Siti Aminah",
        check_in="2026-12-12",
        check_out="2026-12-14",
        confirm=True,
    )
    assert isinstance(next_booking, Booking)
    assert next_booking.booking_code == "HTL-1002"


def test_checkin_checkout_and_housekeeping_guard(tmp_path: Path) -> None:
    db = HotelStorage(db_path=tmp_path / "hotel.db")
    b1 = db.create_booking("201", "Andi", "2026-12-10", "2026-12-12", confirm=True)
    b2 = db.create_booking("201", "Dewi", "2026-12-12", "2026-12-13", confirm=True)
    assert isinstance(b1, Booking) and isinstance(b2, Booking)

    checked_in = db.update_stay_status(b1.booking_code, "check_in")
    assert checked_in.status == "checked_in"

    checked_out = db.update_stay_status(b1.booking_code, "check_out")
    assert checked_out.status == "checked_out"

    # Room 201 is now dirty -> Dewi cannot check in until cleaned
    with pytest.raises(ValueError, match="dirty"):
        db.update_stay_status(b2.booking_code, "check_in")

    db.update_room_housekeeping("201", "clean")
    dewi_in = db.update_stay_status(b2.booking_code, "check_in")
    assert dewi_in.status == "checked_in"


def test_two_step_cancel_and_occupancy_report(tmp_path: Path) -> None:
    db = HotelStorage(db_path=tmp_path / "hotel.db")
    b = db.create_booking("301", "Raka", "2026-12-20", "2026-12-22", confirm=True)
    assert isinstance(b, Booking)

    report = db.occupancy_report("2026-12-20")
    assert report.total_rooms == 6
    assert report.occupied_or_reserved_rooms == 1
    assert len(report.arrivals_today) == 1

    preview = db.cancel_booking(b.booking_code, confirm=False)
    assert preview["requires_confirmation"] is True
    assert db.get_booking(b.booking_code).status == "confirmed"

    done = db.cancel_booking(b.booking_code, confirm=True)
    assert done["status"] == "cancelled"
    assert db.occupancy_report("2026-12-20").occupied_or_reserved_rooms == 0


def test_charges_and_invoice_calculation(tmp_path: Path) -> None:
    db = HotelStorage(db_path=tmp_path / "hotel.db")
    # Mon Dec 7 - Wed Dec 9 (2 weekday nights @ 750_000 = 1_500_000)
    b = db.create_booking("201", "Nina", "2026-12-07", "2026-12-09", confirm=True)
    assert isinstance(b, Booking)

    c1 = db.add_charge(b.booking_code, "Breakfast Buffet", unit_price=100_000, quantity=2, category="breakfast")
    c2 = db.add_charge(b.booking_code, "Extra Bed", unit_price=200_000, quantity=1, category="extra_bed")
    assert c1.subtotal == 200_000
    assert c2.subtotal == 200_000

    inv = db.generate_invoice(b.booking_code)
    assert inv.room_subtotal == 1_500_000
    assert inv.charges_subtotal == 400_000
    assert inv.tax_amount == round(1_900_000 * 0.11)
    assert inv.grand_total == 1_900_000 + inv.tax_amount
    assert inv.payment_status == "unpaid"
    assert inv.balance_due == inv.grand_total

    # Partial DP then full settlement
    db.record_payment(b.booking_code, amount=500_000, method="qris", note="DP 500k")
    partial = db.generate_invoice(b.booking_code)
    assert partial.payment_status == "partial"
    assert partial.paid_total == 500_000
    assert partial.balance_due == inv.grand_total - 500_000

    db.record_payment(b.booking_code, amount=partial.balance_due, method="transfer", note="Pelunasan")
    settled = db.generate_invoice(b.booking_code)
    assert settled.payment_status == "paid"
    assert settled.balance_due == 0


def test_guest_crm_and_web_dashboard(tmp_path: Path) -> None:
    from starlette.testclient import TestClient
    from hotel_mcp.web import create_web_app

    db_file = tmp_path / "hotel_web.db"
    db = HotelStorage(db_path=db_file)
    db.upsert_guest_profile("Tari Putri", "08123456789", tier="gold", preferences="High floor, quiet")
    b = db.create_booking("301", "Tari Putri", "2026-12-07", "2026-12-09", guest_phone="08123456789", confirm=True)
    assert isinstance(b, Booking)

    history = db.get_guest_history("08123456789")
    assert len(history.profiles) == 1
    assert history.profiles[0].tier == "gold"
    assert history.total_bookings == 1

    client = TestClient(create_web_app(db_path=db_file))

    # Login sebagai ADMIN / pps88 (dashboard & API kini dilindungi sesi)
    client.post("/api/login", json={"userid": "ADMIN", "password": "pps88"})

    assert client.get("/").status_code == 200
    dash = client.get("/api/dashboard").json()
    assert len(dash["rooms"]) == 6
    assert dash["bookings"][0]["booking_code"] == b.booking_code

    res = client.post("/api/action", json={"action": "check_in", "booking_code": b.booking_code})
    assert res.status_code == 200
    assert db.get_booking(b.booking_code).status == "checked_in"


@pytest.mark.anyio
async def test_hotel_mcp_stdio_end_to_end(tmp_path: Path) -> None:
    db_file = tmp_path / "hotel_e2e.db"
    server_params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "hotel_mcp.server", "--db-path", str(db_file)],
    )

    async with stdio_client(server_params) as (read_stream, write_stream):
        async with ClientSession(read_stream, write_stream) as session:
            init = await session.initialize()
            assert init.server_info.name == "hotel-mcp"

            tools = {t.name for t in (await session.list_tools()).tools}
            assert {
                "check_availability",
                "create_booking",
                "get_booking",
                "list_bookings",
                "cancel_booking",
                "update_stay_status",
                "update_room_housekeeping",
                "occupancy_report",
                "add_charge",
                "generate_invoice",
                "record_payment",
                "upsert_guest_profile",
                "get_guest_history",
                "get_room_rack",
                "extend_stay",
                "mark_no_show",
                "create_guest_request",
                "update_guest_request",
                "list_guest_requests",
                "run_night_audit",
            }.issubset(tools)

            avail = await session.call_tool(
                "check_availability",
                {"check_in": "2026-12-24", "check_out": "2026-12-26", "guests": 2},
            )
            assert not avail.is_error
            avail_rooms = [json.loads(block.text) for block in avail.content]
            assert len(avail_rooms) == 6
            assert avail_rooms[0]["room_number"] == "101"

            booked = await session.call_tool(
                "create_booking",
                {
                    "room_number": "301",
                    "guest_name": "Tari Putri",
                    "check_in": "2026-12-24",
                    "check_out": "2026-12-26",
                    "guests": 2,
                    "confirm": True,
                },
            )
            booking_payload = json.loads(booked.content[0].text)
            code = booking_payload["booking_code"]
            assert code == "HTL-1001"

            # Resources
            rooms_res = await session.read_resource("hotel://rooms")
            assert len(json.loads(rooms_res.contents[0].text)) == 6

            policies_res = await session.read_resource("hotel://policies")
            assert "Anti Double-Booking" in policies_res.contents[0].text

            booking_res = await session.read_resource(f"hotel://booking/{code}")
            assert json.loads(booking_res.contents[0].text)["guest_name"] == "Tari Putri"

            # Add charge & read invoice tool + resource
            await session.call_tool(
                "add_charge",
                {
                    "booking_code": code,
                    "description": "Airport Pickup",
                    "unit_price": 250_000,
                    "quantity": 1,
                    "category": "other",
                },
            )
            inv_res = await session.call_tool("generate_invoice", {"booking_code": code})
            inv_payload = json.loads(inv_res.content[0].text)
            assert inv_payload["charges_subtotal"] == 250_000

            await session.call_tool(
                "record_payment",
                {"booking_code": code, "amount": 1_000_000, "method": "qris", "note": "DP"},
            )
            await session.call_tool(
                "upsert_guest_profile",
                {"name": "Tari Putri", "phone": "0812000111", "tier": "silver", "preferences": "Extra pillow"},
            )
            hist_res = await session.call_tool("get_guest_history", {"query": "Tari"})
            assert json.loads(hist_res.content[0].text)["profiles"][0]["tier"] == "silver"

            inv_md = await session.read_resource(f"hotel://invoice/{code}")
            assert "Airport Pickup" in inv_md.contents[0].text
            assert "Grand Total" in inv_md.contents[0].text
            assert "Sudah Dibayar: Rp 1,000,000" in inv_md.contents[0].text

            # Prompt
            brief = await session.get_prompt(
                "front_desk_briefing", arguments={"target_date": "2026-12-24"}
            )
            assert "Tari Putri" in brief.messages[0].content.text

            # Check-in HTL-1001 then inspect PowerFO Room Rack & resources
            await session.call_tool(
                "update_stay_status", {"booking_code": code, "action": "check_in"}
            )
            rack_res = await session.call_tool("get_room_rack", {"target_date": "2026-12-24", "days": 7})
            rack_payload = json.loads(rack_res.content[0].text)
            assert rack_payload["counts"]["OC"] == 1
            assert len(rack_payload["density_chart"]) == 6

            req_res = await session.call_tool(
                "create_guest_request",
                {
                    "room_number": "301",
                    "description": "Extra bath towel",
                    "request_type": "housekeeping",
                    "priority": "high",
                    "booking_code": code,
                },
            )
            req_id = json.loads(req_res.content[0].text)["id"]
            await session.call_tool("update_guest_request", {"request_id": req_id, "status": "done"})

            rack_mcp_res = await session.read_resource("hotel://room-rack")
            assert "density_chart" in rack_mcp_res.contents[0].text

            audit_mcp_res = await session.read_resource("hotel://night-audits")
            assert "business_date" in audit_mcp_res.contents[0].text


def test_powerfo_operations_and_night_audit(tmp_path: Path) -> None:
    storage = HotelStorage(db_path=tmp_path / "powerfo.db")
    bdate = storage.get_business_date()

    # Create a walk-in checked-in booking & a confirmed pending arrival
    walkin = storage.create_booking(
        room_number="101",
        guest_name="Andi WalkIn",
        check_in=bdate,
        check_out="2026-12-31" if bdate < "2026-12-30" else "2027-01-05",
        source="walk_in",
        confirm=True,
    )
    # Use clean 2-night checkout relative to business date
    from datetime import date, timedelta
    d0 = date.fromisoformat(bdate)
    d2 = (d0 + timedelta(days=2)).isoformat()
    d3 = (d0 + timedelta(days=3)).isoformat()
    storage.cancel_booking(walkin.booking_code, confirm=True)

    b1 = storage.create_booking(
        room_number="101",
        guest_name="Andi WalkIn",
        check_in=bdate,
        check_out=d2,
        source="walk_in",
        confirm=True,
    )
    storage.update_stay_status(b1.booking_code, "check_in")

    # Extend stay +1 night
    extended = storage.extend_stay(b1.booking_code, d3)
    assert extended.check_out == d3
    assert extended.total_price > b1.total_price

    # Create a second booking on 102 and check conflict prevention
    b2 = storage.create_booking(
        room_number="102",
        guest_name="Sari Pending",
        check_in=bdate,
        check_out=d2,
        source="ota",
        guarantee_type="tentative",
        confirm=True,
    )
    storage.update_room_housekeeping("201", "maintenance")

    rack = storage.get_room_rack(target_date=bdate, days=7)
    assert rack.counts["OC"] == 1
    assert rack.counts["OO"] == 1
    assert rack.counts["VC"] == 4

    # Guest request / Runner workflow
    req = storage.create_guest_request("101", "AC kurang dingin", "maintenance", "high", b1.booking_code)
    assert req.status == "open"
    req_done = storage.update_guest_request(req.id, "done")
    assert req_done.status == "done"

    # Run Night Audit & verify business_date advances +1 day & pending arrival marked no_show
    audit = storage.run_night_audit(mark_pending_arrivals_no_show=True, notes="Shift 3 closed")
    assert audit.audit_date == bdate
    assert audit.no_shows_marked == 1
    assert audit.adr > 0
    assert audit.revpar > 0
    assert storage.get_business_date() == (d0 + timedelta(days=1)).isoformat()
    assert storage.get_booking(b2.booking_code).status == "no_show"


def test_powerfo_web_api(tmp_path: Path) -> None:
    from starlette.testclient import TestClient
    from hotel_mcp.web import create_web_app

    app = create_web_app(db_path=tmp_path / "web_powerfo.db")
    client = TestClient(app)

    # Login sebagai ADMIN / pps88 (end-point API kini dilindungi sesi)
    client.post("/api/login", json={"userid": "ADMIN", "password": "pps88"})

    res = client.get("/api/powerfo")
    assert res.status_code == 200
    payload = res.json()
    assert len(payload["rack"]["rooms"]) == 6
    bdate = payload["business_date"]

    from datetime import date, timedelta
    d2 = (date.fromisoformat(bdate) + timedelta(days=2)).isoformat()

    created = client.post(
        "/api/bookings",
        json={
            "room_number": "201",
            "guest_name": "Web Guest",
            "check_in": bdate,
            "check_out": d2,
            "source": "walk_in",
            "confirm": True,
        },
    )
    assert created.status_code == 200
    code = created.json()["booking_code"]

    req = client.post(
        "/api/requests",
        json={"room_number": "201", "description": "Extra pillow", "request_type": "guest_request"},
    )
    assert req.status_code == 200

    audit = client.post("/api/night-audit", json={"mark_pending_arrivals_no_show": False, "notes": "OK"})
    assert audit.status_code == 200
    assert audit.json()["audit_date"] == bdate


def test_agent_chat_reservation_with_confirmation(tmp_path: Path) -> None:
    from starlette.testclient import TestClient
    from hotel_mcp.web import create_web_app

    db_file = tmp_path / "agent_powerfo.db"
    app = create_web_app(db_path=db_file)
    client = TestClient(app)

    # Login sebagai ADMIN / pps88 (end-point agen dilindungi sesi)
    client.post("/api/login", json={"userid": "ADMIN", "password": "pps88"})

    # Step 1: Natural language request -> MCP agent returns 2-step preview + confirmation card
    step1 = client.post(
        "/api/agent",
        json={
            "message": (
                "buatkan 1 reservation atas nama Rifaldi Hidayat untuk 1 malam "
                "di kamar deluxe harga kamar 350k sudah include breakfast"
            )
        },
    )
    assert step1.status_code == 200
    d1 = step1.json()
    assert d1["pending_action"] is not None
    assert d1["pending_action"]["kind"] == "create_booking"
    summary = d1["pending_action"]["summary"]
    assert summary["guest_name"] == "Rifaldi Hidayat"
    assert summary["room_type"] == "Deluxe"
    assert summary["nights"] == 1
    assert summary["estimated_total"] == 350_000
    assert [t["tool"] for t in d1["trace"]] == ["check_availability", "create_booking"]

    # Step 2: User confirms -> MCP agent commits booking + breakfast included folio item
    step2 = client.post(
        "/api/agent",
        json={
            "message": "ya, konfirmasi",
            "pending_action": d1["pending_action"],
            "confirm_pending": True,
        },
    )
    assert step2.status_code == 200
    d2 = step2.json()
    assert d2["pending_action"] is None
    assert d2["refresh_dashboard"] is True
    assert "HTL-1001" in d2["reply"]
    assert [t["tool"] for t in d2["trace"]] == ["create_booking", "add_charge"]

    inv = client.get("/api/invoice/HTL-1001").json()
    assert inv["guest_name"] == "Rifaldi Hidayat"
    assert inv["room_subtotal"] == 350_000
    assert inv["charges"][0]["description"] == "Breakfast (Included in Room Rate)"
    assert inv["charges"][0]["subtotal"] == 0


