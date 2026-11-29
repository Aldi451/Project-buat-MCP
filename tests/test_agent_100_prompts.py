"""100-Prompt Automated Evaluation Suite for PowerPro MCP AI Agent (Q01–Q100)."""

from __future__ import annotations

import json
import sys
from datetime import date, timedelta
from pathlib import Path

import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from hotel_mcp.agent import _run_builtin_agent, run_agent_turn
from hotel_mcp.db import HotelStorage

PROMPTS_100: list[tuple[int, str, str]] = [
    # 1. Front Office (FO) 01–15
    (1, "Tampilkan daftar tamu yang sedang menginap hari ini.", "fo_operations_query"),
    (2, "Siapa saja tamu yang dijadwalkan check-in hari ini?", "fo_operations_query"),
    (3, "Tampilkan daftar tamu yang akan check-out besok.", "fo_operations_query"),
    (4, "Cari reservasi berdasarkan nama tamu.", "fo_operations_query"),
    (5, "Cari reservasi berdasarkan nomor confirmation.", "fo_operations_query"),
    (6, "Berapa jumlah kamar yang masih tersedia untuk malam ini?", "fo_operations_query"),
    (7, "Tampilkan daftar kamar yang masih vacant.", "fo_operations_query"),
    (8, "Tampilkan kamar yang sudah occupied.", "fo_operations_query"),
    (9, "Apakah ada reservasi yang belum melakukan deposit?", "fo_operations_query"),
    (10, "Tampilkan daftar tamu VIP yang akan datang hari ini.", "fo_operations_query"),
    (11, "Berapa total room revenue hari ini?", "fo_operations_query"),
    (12, "Tampilkan daftar tamu yang belum menyelesaikan pembayaran.", "fo_operations_query"),
    (13, "Cari informasi folio berdasarkan nomor folio.", "fo_operations_query"),
    (14, "Tampilkan histori transaksi tamu berdasarkan nomor kamar.", "fo_operations_query"),
    (15, "Apakah ada tamu yang belum melakukan proses check-out?", "fo_operations_query"),
    # 2. Housekeeping (HK) 16–25
    (16, "Tampilkan status seluruh kamar saat ini.", "hk_operations_query"),
    (17, "Berapa kamar yang berstatus Dirty?", "hk_operations_query"),
    (18, "Berapa kamar yang sudah berstatus Clean?", "hk_operations_query"),
    (19, "Tampilkan daftar kamar yang belum selesai dibersihkan.", "hk_operations_query"),
    (20, "Kamar mana saja yang berstatus Out of Order?", "hk_operations_query"),
    (21, "Tampilkan daftar kamar yang membutuhkan pemeriksaan Housekeeping.", "hk_operations_query"),
    (22, "Apakah ada kamar yang status Housekeeping-nya berbeda dengan status Front Office?", "hk_operations_query"),
    (23, "Tampilkan daftar kamar yang belum diinspeksi.", "hk_operations_query"),
    (24, "Buatkan rekap pekerjaan Housekeeping hari ini.", "hk_operations_query"),
    (25, "Tampilkan histori perubahan status kamar.", "hk_operations_query"),
    # 3. Reservation & OTA 26–35
    (26, "Tampilkan seluruh reservasi yang masuk hari ini.", "fo_operations_query"),
    (27, "Berapa jumlah reservasi yang berasal dari Booking.com?", "fo_operations_query"),
    (28, "Berapa jumlah reservasi yang berasal dari Agoda?", "fo_operations_query"),
    (29, "Tampilkan daftar reservasi dari Traveloka.", "fo_operations_query"),
    (30, "Apakah ada reservasi OTA yang belum masuk ke sistem PMS?", "fo_operations_query"),
    (31, "Cari reservasi yang mengalami gagal sinkronisasi.", "fo_operations_query"),
    (32, "Tampilkan daftar reservasi yang mengalami double booking.", "fo_operations_query"),
    (33, "Apakah ada reservasi yang belum mendapatkan room assignment?", "fo_operations_query"),
    (34, "Tampilkan daftar reservasi yang statusnya masih Tentative.", "fo_operations_query"),
    (35, "Periksa apakah terdapat perbedaan harga kamar antara PMS dan OTA.", "fo_operations_query"),
    # 4. Accounting – AR 36–45
    (36, "Tampilkan daftar City Ledger yang masih memiliki outstanding balance.", "ar_query"),
    (37, "Berapa total piutang hotel saat ini?", "ar_query"),
    (38, "Tampilkan daftar invoice yang sudah melewati jatuh tempo.", "ar_query"),
    (39, "Cari transaksi AR berdasarkan nama perusahaan.", "ar_query"),
    (40, "Tampilkan histori pembayaran dari perusahaan tertentu.", "ar_query"),
    (41, "Berapa total outstanding berdasarkan masing-masing customer?", "ar_query"),
    (42, "Tampilkan daftar deposit yang masih memiliki saldo.", "ar_query"),
    (43, "Periksa apakah terdapat selisih antara AR dan General Ledger.", "ar_query"),
    (44, "Tampilkan transaksi City Ledger yang belum diposting.", "ar_query"),
    (45, "Buatkan rekap aging piutang berdasarkan periode.", "ar_query"),
    # 5. Accounting – AP 46–53
    (46, "Tampilkan daftar hutang hotel kepada supplier.", "ap_query"),
    (47, "Berapa total outstanding Account Payable?", "ap_query"),
    (48, "Tampilkan invoice supplier yang belum dibayar.", "ap_query"),
    (49, "Cari transaksi pembayaran berdasarkan nama supplier.", "ap_query"),
    (50, "Tampilkan daftar invoice yang sudah jatuh tempo.", "ap_query"),
    (51, "Berapa total pembayaran supplier bulan ini?", "ap_query"),
    (52, "Periksa apakah terdapat invoice yang tercatat dua kali.", "ap_query"),
    (53, "Buatkan rekap hutang berdasarkan supplier.", "ap_query"),
    # 6. General Ledger (GL) & Finance 54–65
    (54, "Tampilkan laporan Profit and Loss bulan ini.", "gl_finance_query"),
    (55, "Berapa total pendapatan hotel hari ini?", "gl_finance_query"),
    (56, "Tampilkan laporan Balance Sheet.", "gl_finance_query"),
    (57, "Tampilkan laporan Trial Balance.", "gl_finance_query"),
    (58, "Berapa total pengeluaran operasional bulan ini?", "gl_finance_query"),
    (59, "Tampilkan Cash Flow hotel.", "gl_finance_query"),
    (60, "Cari transaksi jurnal berdasarkan nomor voucher.", "gl_finance_query"),
    (61, "Tampilkan jurnal yang belum diposting.", "gl_finance_query"),
    (62, "Apakah terdapat selisih antara Trial Balance dan General Ledger?", "gl_finance_query"),
    (63, "Tampilkan transaksi berdasarkan kode account.", "gl_finance_query"),
    (64, "Bandingkan pendapatan bulan ini dengan bulan sebelumnya.", "gl_finance_query"),
    (65, "Buatkan ringkasan kondisi keuangan hotel berdasarkan laporan terbaru.", "gl_finance_query"),
    # 7. POS & F&B 66–75
    (66, "Tampilkan total penjualan seluruh outlet hari ini.", "pos_query"),
    (67, "Berapa omzet restoran hari ini?", "pos_query"),
    (68, "Tampilkan transaksi POS berdasarkan nomor bill.", "pos_query"),
    (69, "Cari transaksi berdasarkan nama outlet.", "pos_query"),
    (70, "Tampilkan daftar transaksi POS yang belum diposting ke GL.", "pos_query"),
    (71, "Berapa total transaksi void hari ini?", "pos_query"),
    (72, "Tampilkan histori refund transaksi POS.", "pos_query"),
    (73, "Tampilkan menu dengan penjualan tertinggi.", "pos_query"),
    (74, "Bandingkan penjualan antar-outlet bulan ini.", "pos_query"),
    (75, "Periksa apakah terdapat selisih antara laporan POS dan laporan Finance.", "pos_query"),
    # 8. Inventory & Purchasing 76–83
    (76, "Tampilkan daftar stok barang yang hampir habis.", "inventory_query"),
    (77, "Berapa jumlah stok barang saat ini?", "inventory_query"),
    (78, "Tampilkan daftar barang yang sudah mencapai minimum stock.", "inventory_query"),
    (79, "Cari histori pembelian berdasarkan nama barang.", "inventory_query"),
    (80, "Tampilkan daftar Purchase Order yang belum selesai.", "inventory_query"),
    (81, "Apakah ada Purchase Request yang belum disetujui?", "inventory_query"),
    (82, "Tampilkan histori mutasi barang berdasarkan periode.", "inventory_query"),
    (83, "Buatkan laporan nilai persediaan berdasarkan kategori barang.", "inventory_query"),
    # 9. Engineering & Maintenance 84–89
    (84, "Tampilkan daftar kamar yang sedang mengalami kerusakan.", "engineering_query"),
    (85, "Tampilkan daftar pekerjaan Engineering yang belum selesai.", "engineering_query"),
    (86, "Berapa jumlah kamar yang berstatus Out of Order?", "engineering_query"),
    (87, "Tampilkan histori perbaikan berdasarkan nomor kamar.", "engineering_query"),
    (88, "Buatkan daftar preventive maintenance yang harus dikerjakan.", "engineering_query"),
    (89, "Tampilkan laporan kerusakan fasilitas hotel bulan ini.", "engineering_query"),
    # 10. IT Support & System Administrator 90–100
    (90, "Periksa apakah koneksi database PMS berjalan normal.", "it_admin_query"),
    (91, "Apakah terdapat error pada sistem PowerPro hari ini?", "it_admin_query"),
    (92, "Tampilkan daftar error yang terjadi pada aplikasi.", "it_admin_query"),
    (93, "Cari log error berdasarkan nomor folio.", "it_admin_query"),
    (94, "Periksa apakah terdapat transaksi yang gagal diposting.", "it_admin_query"),
    (95, "Tampilkan histori aktivitas user berdasarkan username.", "it_admin_query"),
    (96, "Apakah terdapat perbedaan data antara Front Office dan Accounting?", "it_admin_query"),
    (97, "Periksa apakah proses sinkronisasi OTA berjalan normal.", "it_admin_query"),
    (98, "Tampilkan daftar user yang mengalami kegagalan login.", "it_admin_query"),
    (99, "Buatkan ringkasan tiket permasalahan IT yang belum selesai.", "it_admin_query"),
    (100, "Analisis penyebab error berdasarkan log sistem dan berikan rekomendasi penyelesaiannya.", "it_admin_query"),
]


@pytest.mark.anyio
async def test_all_100_powerpro_prompts_over_mcp(tmp_path: Path) -> None:
    assert len(PROMPTS_100) == 100

    db_file = tmp_path / "erp_100.db"
    storage = HotelStorage(db_path=db_file)
    bdate = storage.get_business_date()
    d0 = date.fromisoformat(bdate)
    iso = lambda offset: (d0 + timedelta(days=offset)).isoformat()

    # Seed realistic FO bookings + VIP guest
    storage.upsert_guest_profile("Tari Putri", "08123456789", "gold", "VIP suite")
    b1 = storage.create_booking(
        room_number="301",
        guest_name="Tari Putri",
        guest_phone="08123456789",
        check_in=iso(0),
        check_out=iso(2),
        guests=2,
        source="direct",
        confirm=True,
    )
    storage.update_stay_status(b1.booking_code, "check_in")
    storage.record_payment(b1.booking_code, 1_000_000, "qris", "DP")
    storage.create_booking(
        room_number="101",
        guest_name="Sari OTA",
        check_in=iso(0),
        check_out=iso(1),
        source="ota",
        guarantee_type="tentative",
        confirm=True,
    )
    storage.update_room_housekeeping("102", "dirty")

    server_params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "hotel_mcp.server", "--db-path", str(db_file)],
    )

    async with stdio_client(server_params) as (read_stream, write_stream):
        async with ClientSession(read_stream, write_stream) as session:
            await session.initialize()
            tools_resp = await session.list_tools()
            assert len(tools_resp.tools) >= 29

            audit_res = await session.read_resource("hotel://night-audits")
            bdate_live = json.loads(audit_res.contents[0].text)["business_date"]

            ctx: dict[str, object] = {}
            for qnum, prompt, expected_tool in PROMPTS_100:
                trace: list[dict[str, object]] = []
                out = await _run_builtin_agent(session, trace, prompt, bdate_live, ctx)
                assert trace, f"Q{qnum:02d} failed to invoke any MCP tool: {prompt}"
                assert trace[0]["tool"] == expected_tool, (
                    f"Q{qnum:02d} routed to {trace[0]['tool']} instead of {expected_tool}: {prompt}"
                )
                assert len(out["reply"]) > 15, f"Q{qnum:02d} returned empty reply"


@pytest.mark.anyio
async def test_multi_turn_agent_context_memory(tmp_path: Path) -> None:
    db_file = tmp_path / "ctx.db"
    storage = HotelStorage(db_path=db_file)
    bdate = storage.get_business_date()
    d2 = (date.fromisoformat(bdate) + timedelta(days=2)).isoformat()
    b1 = storage.create_booking(
        room_number="201", guest_name="Dimas Context", check_in=bdate, check_out=d2, confirm=True
    )

    # Turn 1: Ask invoice by booking code -> saves last_booking_code in context
    t1 = await run_agent_turn(f"invoice {b1.booking_code}", db_path=db_file)
    assert t1["context"]["last_booking_code"] == b1.booking_code

    # Turn 2: Follow-up payment without repeating booking code -> uses remembered context!
    t2 = await run_agent_turn(
        "catat bayar qris 250k", db_path=db_file, session_context=t1["context"]
    )
    assert t2["trace"][0]["tool"] == "record_payment"
    assert t2["trace"][0]["arguments"]["booking_code"] == b1.booking_code
