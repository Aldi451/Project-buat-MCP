"""hotel_mcp.powerpro_erp — Enterprise PowerPro ERP Backend (10 Modules, Q01–Q100).

Extends the shared SQLite PMS database (`hotel.db`) with realistic, deterministic
tables and audit/reconciliation queries for:
1. Front Office (FO) & Reservations (01–15)
2. Housekeeping (HK) & Discrepancy Inspection (16–25)
3. Reservation & OTA Channel Sync / Rate Parity (26–35)
4. Accounting – Account Receivable / City Ledger (36–45)
5. Accounting – Account Payable / Suppliers (46–53)
6. General Ledger (GL) & Finance Statements (54–65)
7. Point of Sales (POS) & F&B Outlets (66–75)
8. Inventory & Purchasing (76–83)
9. Engineering & Maintenance (84–89)
10. IT Support & System Administrator (90–100)
"""

from __future__ import annotations

import sqlite3
from datetime import date, datetime, timedelta, timezone
from typing import Any


def ensure_erp_schema_and_seed(conn: sqlite3.Connection, business_date: str) -> None:
    """Create ERP module tables + columns and seed realistic sample records once."""
    # Safe column migrations on existing PMS tables
    room_cols = {r[1] for r in conn.execute("PRAGMA table_info(rooms)").fetchall()}
    if "inspected" not in room_cols:
        conn.execute("ALTER TABLE rooms ADD COLUMN inspected INTEGER NOT NULL DEFAULT 1")
    if "hk_assigned_to" not in room_cols:
        conn.execute("ALTER TABLE rooms ADD COLUMN hk_assigned_to TEXT NOT NULL DEFAULT 'Tim HK'")

    bk_cols = {r[1] for r in conn.execute("PRAGMA table_info(bookings)").fetchall()}
    migrations = [
        ("ota_channel", "TEXT NOT NULL DEFAULT 'Direct'"),
        ("ota_sync_status", "TEXT NOT NULL DEFAULT 'synced'"),
        ("ota_rate", "INTEGER"),
        ("folio_number", "TEXT NOT NULL DEFAULT ''"),
        ("room_assigned", "INTEGER NOT NULL DEFAULT 1"),
    ]
    for col, ddl in migrations:
        if col not in bk_cols:
            conn.execute(f"ALTER TABLE bookings ADD COLUMN {col} {ddl}")

    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS room_status_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            room_number TEXT NOT NULL,
            old_status TEXT NOT NULL,
            new_status TEXT NOT NULL,
            changed_by TEXT NOT NULL,
            reason TEXT NOT NULL DEFAULT '',
            changed_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS ar_invoices (
            invoice_no TEXT PRIMARY KEY,
            company_name TEXT NOT NULL,
            booking_code TEXT NOT NULL DEFAULT '',
            folio_number TEXT NOT NULL DEFAULT '',
            issue_date TEXT NOT NULL,
            due_date TEXT NOT NULL,
            amount INTEGER NOT NULL,
            paid_amount INTEGER NOT NULL DEFAULT 0,
            posted_to_gl INTEGER NOT NULL DEFAULT 1,
            status TEXT NOT NULL DEFAULT 'open'
        );

        CREATE TABLE IF NOT EXISTS ar_payments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            invoice_no TEXT NOT NULL,
            company_name TEXT NOT NULL,
            amount INTEGER NOT NULL,
            method TEXT NOT NULL,
            paid_date TEXT NOT NULL,
            reference TEXT NOT NULL DEFAULT ''
        );

        CREATE TABLE IF NOT EXISTS ap_invoices (
            invoice_no TEXT PRIMARY KEY,
            supplier_name TEXT NOT NULL,
            issue_date TEXT NOT NULL,
            due_date TEXT NOT NULL,
            amount INTEGER NOT NULL,
            paid_amount INTEGER NOT NULL DEFAULT 0,
            status TEXT NOT NULL DEFAULT 'unpaid',
            paid_date TEXT NOT NULL DEFAULT '',
            reference_doc TEXT NOT NULL DEFAULT ''
        );

        CREATE TABLE IF NOT EXISTS gl_accounts (
            account_code TEXT PRIMARY KEY,
            account_name TEXT NOT NULL,
            account_type TEXT NOT NULL,
            normal_balance TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS gl_journals (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            voucher_no TEXT NOT NULL,
            entry_date TEXT NOT NULL,
            account_code TEXT NOT NULL,
            description TEXT NOT NULL,
            debit INTEGER NOT NULL DEFAULT 0,
            credit INTEGER NOT NULL DEFAULT 0,
            source_module TEXT NOT NULL,
            posted INTEGER NOT NULL DEFAULT 1,
            folio_number TEXT NOT NULL DEFAULT ''
        );

        CREATE TABLE IF NOT EXISTS pos_orders (
            bill_no TEXT PRIMARY KEY,
            outlet_name TEXT NOT NULL,
            order_date TEXT NOT NULL,
            menu_item TEXT NOT NULL,
            quantity INTEGER NOT NULL,
            unit_price INTEGER NOT NULL,
            total_amount INTEGER NOT NULL,
            status TEXT NOT NULL DEFAULT 'paid',
            posted_to_gl INTEGER NOT NULL DEFAULT 1,
            folio_number TEXT NOT NULL DEFAULT ''
        );

        CREATE TABLE IF NOT EXISTS inventory_items (
            item_code TEXT PRIMARY KEY,
            item_name TEXT NOT NULL,
            category TEXT NOT NULL,
            unit TEXT NOT NULL,
            current_stock INTEGER NOT NULL,
            min_stock INTEGER NOT NULL,
            unit_cost INTEGER NOT NULL
        );

        CREATE TABLE IF NOT EXISTS purchase_requests (
            pr_no TEXT PRIMARY KEY,
            item_name TEXT NOT NULL,
            quantity INTEGER NOT NULL,
            requested_by TEXT NOT NULL,
            request_date TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'pending'
        );

        CREATE TABLE IF NOT EXISTS purchase_orders (
            po_no TEXT PRIMARY KEY,
            supplier_name TEXT NOT NULL,
            item_name TEXT NOT NULL,
            quantity INTEGER NOT NULL,
            total_cost INTEGER NOT NULL,
            order_date TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'open'
        );

        CREATE TABLE IF NOT EXISTS stock_movements (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            item_code TEXT NOT NULL,
            item_name TEXT NOT NULL,
            movement_type TEXT NOT NULL,
            quantity INTEGER NOT NULL,
            movement_date TEXT NOT NULL,
            note TEXT NOT NULL DEFAULT ''
        );

        CREATE TABLE IF NOT EXISTS engineering_work_orders (
            wo_no TEXT PRIMARY KEY,
            room_number TEXT NOT NULL DEFAULT '',
            facility TEXT NOT NULL,
            issue TEXT NOT NULL,
            wo_type TEXT NOT NULL DEFAULT 'corrective',
            priority TEXT NOT NULL DEFAULT 'medium',
            status TEXT NOT NULL DEFAULT 'open',
            reported_date TEXT NOT NULL,
            completed_date TEXT NOT NULL DEFAULT '',
            technician TEXT NOT NULL DEFAULT 'Tim Engineering'
        );

        CREATE TABLE IF NOT EXISTS system_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            log_time TEXT NOT NULL,
            level TEXT NOT NULL,
            module TEXT NOT NULL,
            username TEXT NOT NULL,
            folio_number TEXT NOT NULL DEFAULT '',
            action TEXT NOT NULL,
            message TEXT NOT NULL,
            resolved INTEGER NOT NULL DEFAULT 0
        );

        CREATE TABLE IF NOT EXISTS it_tickets (
            ticket_no TEXT PRIMARY KEY,
            title TEXT NOT NULL,
            module TEXT NOT NULL,
            priority TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'open',
            assigned_to TEXT NOT NULL,
            created_date TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS erp_audit_logs (
            audit_ref TEXT PRIMARY KEY,
            action_type TEXT NOT NULL,
            entity_reference TEXT NOT NULL,
            details TEXT NOT NULL,
            requesting_user TEXT NOT NULL,
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS room_blocks (
            block_no TEXT PRIMARY KEY,
            room_number TEXT NOT NULL,
            start_date TEXT NOT NULL,
            end_date TEXT NOT NULL,
            reason TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'active',
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS inventory_transfers (
            transfer_no TEXT PRIMARY KEY,
            item_name TEXT NOT NULL,
            quantity INTEGER NOT NULL,
            from_warehouse TEXT NOT NULL,
            to_warehouse TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'draft',
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS it_change_requests (
            cr_no TEXT PRIMARY KEY,
            title TEXT NOT NULL,
            module TEXT NOT NULL,
            impact TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'pending_approval',
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS ap_payment_proposals (
            proposal_no TEXT PRIMARY KEY,
            supplier_name TEXT NOT NULL,
            amount INTEGER NOT NULL,
            status TEXT NOT NULL DEFAULT 'draft',
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS stock_adjustments (
            adj_no TEXT PRIMARY KEY,
            item_name TEXT NOT NULL,
            quantity_delta INTEGER NOT NULL,
            reason TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'pending_approval',
            created_at TEXT NOT NULL
        );
        """
    )

    # Seed once if gl_accounts is empty
    has_gl = conn.execute("SELECT COUNT(*) FROM gl_accounts").fetchone()[0]
    if has_gl > 0:
        return

    bdate = date.fromisoformat(business_date)
    d = lambda offset: (bdate + timedelta(days=offset)).isoformat()
    month_prefix = bdate.strftime("%Y-%m")
    prev_month_date = (bdate.replace(day=1) - timedelta(days=5)).isoformat()

    conn.executemany(
        "INSERT INTO room_status_logs (room_number, old_status, new_status, changed_by, reason, changed_at) VALUES (?, ?, ?, ?, ?, ?)",
        [
            ("101", "dirty", "clean", "Siti (HK)", "Morning turnover", f"{d(0)}T08:30:00+00:00"),
            ("102", "clean", "dirty", "System C/O", "Guest checked out", f"{d(0)}T11:15:00+00:00"),
            ("301", "clean", "clean", "Supervisor HK", "VIP Inspection OK", f"{d(0)}T12:00:00+00:00"),
        ],
    )

    conn.executemany(
        "INSERT INTO ar_invoices (invoice_no, company_name, booking_code, folio_number, issue_date, due_date, amount, paid_amount, posted_to_gl, status) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        [
            ("AR-2026-001", "PT Nusantara Digital", "HTL-1002", "FOL-1002", d(-20), d(-5), 4_500_000, 1_500_000, 1, "overdue"),
            ("AR-2026-002", "PT Garuda Travelindo", "", "FOL-0988", d(-10), d(10), 6_200_000, 2_200_000, 1, "partial"),
            ("AR-2026-003", "CV Mandiri Sejahtera", "", "FOL-0991", d(-2), d(14), 3_100_000, 0, 0, "unposted"),
            ("AR-2026-004", "PT Sinar Jaya Corp", "", "FOL-0970", d(-30), d(-15), 5_000_000, 5_000_000, 1, "paid"),
        ],
    )
    conn.executemany(
        "INSERT INTO ar_payments (invoice_no, company_name, amount, method, paid_date, reference) VALUES (?, ?, ?, ?, ?, ?)",
        [
            ("AR-2026-001", "PT Nusantara Digital", 1_500_000, "transfer", d(-8), "TRF-BCA-8812"),
            ("AR-2026-002", "PT Garuda Travelindo", 2_200_000, "transfer", d(-3), "TRF-MDR-4401"),
            ("AR-2026-004", "PT Sinar Jaya Corp", 5_000_000, "transfer", d(-16), "TRF-BNI-7721"),
        ],
    )

    conn.executemany(
        "INSERT INTO ap_invoices (invoice_no, supplier_name, issue_date, due_date, amount, paid_amount, status, paid_date, reference_doc) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        [
            ("AP-SUP-101", "PT Boga Segar Jaya", d(-25), d(-3), 3_400_000, 0, "overdue", "", "DO-BSJ-881"),
            ("AP-SUP-102", "CV Linen Bersih", d(-12), d(8), 1_850_000, 0, "unpaid", "", "DO-LB-302"),
            ("AP-SUP-103", "PT Energi Listrik Mandiri", d(-15), d(-1), 4_200_000, 4_200_000, "paid", f"{month_prefix}-10", "PLN-INV-11"),
            ("AP-SUP-104", "PT Boga Segar Jaya", d(-5), d(15), 2_100_000, 2_100_000, "paid", f"{month_prefix}-18", "DO-BSJ-910"),
            # Duplicate reference_doc test for Q52!
            ("AP-SUP-105", "CV Linen Bersih", d(-12), d(8), 1_850_000, 0, "unpaid", "", "DO-LB-302"),
        ],
    )

    conn.executemany(
        "INSERT INTO gl_accounts (account_code, account_name, account_type, normal_balance) VALUES (?, ?, ?, ?)",
        [
            ("1101", "Cash & Bank", "Asset", "debit"),
            ("1102", "Account Receivable (City Ledger)", "Asset", "debit"),
            ("1103", "Inventory Asset", "Asset", "debit"),
            ("2101", "Account Payable (Suppliers)", "Liability", "credit"),
            ("2102", "Guest Deposit Liability", "Liability", "credit"),
            ("3101", "Retained Earnings", "Equity", "credit"),
            ("4101", "Room Revenue", "Revenue", "credit"),
            ("4102", "F&B Restaurant Revenue", "Revenue", "credit"),
            ("4103", "Spa & Other Outlet Revenue", "Revenue", "credit"),
            ("5101", "Cost of F&B & Supplies", "Expense", "debit"),
            ("5102", "Housekeeping & Laundry Expense", "Expense", "debit"),
            ("5103", "Utilities & Maintenance Expense", "Expense", "debit"),
        ],
    )

    conn.executemany(
        "INSERT INTO gl_journals (voucher_no, entry_date, account_code, description, debit, credit, source_module, posted, folio_number) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        [
            ("JV-2026-001", d(0), "1101", "Penerimaan QRIS & Cash FO", 2_500_000, 0, "FO", 1, "FOL-1001"),
            ("JV-2026-001", d(0), "4101", "Pendapatan Kamar Harian", 0, 2_500_000, "FO", 1, "FOL-1001"),
            ("JV-2026-002", d(0), "1101", "Setoran POS Restoran", 1_450_000, 0, "POS", 1, ""),
            ("JV-2026-002", d(0), "4102", "Pendapatan F&B Restoran", 0, 1_450_000, "POS", 1, ""),
            ("JV-2026-003", d(-5), "1102", "Piutang City Ledger", 10_700_000, 0, "AR", 1, "FOL-1002"),
            ("JV-2026-003", d(-5), "4101", "Room Revenue Corporate", 0, 10_700_000, "AR", 1, "FOL-1002"),
            ("JV-2026-004", d(-4), "5101", "Pemakaian Bahan F&B", 2_100_000, 0, "INV", 1, ""),
            ("JV-2026-004", d(-4), "1103", "Kredit Persediaan F&B", 0, 2_100_000, "INV", 1, ""),
            ("JV-2026-005", d(-2), "5103", "Biaya Listrik & Maintenance", 4_200_000, 0, "AP", 1, ""),
            ("JV-2026-005", d(-2), "2101", "Hutang Supplier Utilities", 0, 4_200_000, "AP", 1, ""),
            ("JV-2026-006", d(0), "5102", "Penyesuaian Biaya Laundry (Unposted)", 450_000, 0, "GL", 0, ""),
            ("JV-2026-006", d(0), "2101", "Hutang Laundry CV Linen (Unposted)", 0, 450_000, "GL", 0, ""),
            ("JV-2026-000", prev_month_date, "1101", "Pendapatan Bulan Lalu", 9_500_000, 0, "FO", 1, ""),
            ("JV-2026-000", prev_month_date, "4101", "Room Revenue Bulan Lalu", 0, 9_500_000, "FO", 1, ""),
        ],
    )

    conn.executemany(
        "INSERT INTO pos_orders (bill_no, outlet_name, order_date, menu_item, quantity, unit_price, total_amount, status, posted_to_gl, folio_number) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        [
            ("POS-1001", "Restoran Kemangi", d(0), "Nasi Goreng Kampung", 4, 95_000, 380_000, "paid", 1, "FOL-1001"),
            ("POS-1002", "Restoran Kemangi", d(0), "Sop Buntut Spesial", 3, 165_000, 495_000, "paid", 1, ""),
            ("POS-1003", "Sky Lounge Bar", d(0), "Signature Mocktail", 5, 75_000, 375_000, "paid", 1, ""),
            ("POS-1004", "Spa & Wellness", d(0), "Balinese Massage 60m", 1, 350_000, 350_000, "paid", 0, "FOL-1002"),
            ("POS-1005", "Restoran Kemangi", d(0), "Steak Sirloin", 1, 220_000, 220_000, "void", 1, ""),
            ("POS-1006", "Sky Lounge Bar", d(-1), "Artisan Coffee", 2, 55_000, 110_000, "refunded", 1, ""),
        ],
    )

    conn.executemany(
        "INSERT INTO inventory_items (item_code, item_name, category, unit, current_stock, min_stock, unit_cost) VALUES (?, ?, ?, ?, ?, ?, ?)",
        [
            ("INV-001", "Bath Towel Premium", "Linen & HK", "pcs", 18, 25, 85_000),
            ("INV-002", "Dental Kit Amenities", "Guest Amenities", "pcs", 45, 50, 4_500),
            ("INV-003", "Beras Pandan Wangi", "F&B Kitchen", "kg", 35, 20, 18_000),
            ("INV-004", "Kopi Arabika Gayo", "F&B Beverage", "kg", 4, 5, 195_000),
            ("INV-005", "Sabun & Shampoo Refill", "Guest Amenities", "liter", 22, 10, 45_000),
        ],
    )

    conn.executemany(
        "INSERT INTO purchase_requests (pr_no, item_name, quantity, requested_by, request_date, status) VALUES (?, ?, ?, ?, ?, ?)",
        [
            ("PR-2026-011", "Bath Towel Premium", 30, "Housekeeping", d(-1), "pending"),
            ("PR-2026-012", "Kopi Arabika Gayo", 10, "F&B Outlet", d(0), "pending"),
            ("PR-2026-010", "Dental Kit Amenities", 200, "Housekeeping", d(-4), "approved"),
        ],
    )

    conn.executemany(
        "INSERT INTO purchase_orders (po_no, supplier_name, item_name, quantity, total_cost, order_date, status) VALUES (?, ?, ?, ?, ?, ?, ?)",
        [
            ("PO-2026-021", "CV Linen Bersih", "Bath Towel Premium", 25, 2_125_000, d(-2), "open"),
            ("PO-2026-022", "PT Boga Segar Jaya", "Beras Pandan Wangi", 50, 900_000, d(-5), "received"),
        ],
    )

    conn.executemany(
        "INSERT INTO stock_movements (item_code, item_name, movement_type, quantity, movement_date, note) VALUES (?, ?, ?, ?, ?, ?)",
        [
            ("INV-003", "Beras Pandan Wangi", "in", 50, d(-5), "Penerimaan PO-2026-022"),
            ("INV-003", "Beras Pandan Wangi", "out", 15, d(-1), "Pemakaian Dapur Restoran"),
            ("INV-001", "Bath Towel Premium", "out", 7, d(0), "Penggantian linen rusak"),
        ],
    )

    conn.executemany(
        "INSERT INTO engineering_work_orders (wo_no, room_number, facility, issue, wo_type, priority, status, reported_date, completed_date, technician) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        [
            ("WO-2026-01", "102", "AC Split Kamar 102", "AC kurang dingin & filter kotor", "corrective", "high", "open", d(0), "", "Rudi (Eng)"),
            ("WO-2026-02", "301", "Smart Door Lock", "Baterai lemah, sudah diganti", "corrective", "medium", "done", d(-3), d(-2), "Rudi (Eng)"),
            ("WO-2026-03", "", "Chiller & Pompa Utama", "Preventive maintenance bulanan chiller", "preventive", "medium", "open", d(0), "", "Agus (Eng)"),
            ("WO-2026-04", "202", "Kran Shower Kamar Mandi", "Paking bocor halus", "corrective", "low", "in_progress", d(-1), "", "Agus (Eng)"),
        ],
    )

    conn.executemany(
        "INSERT INTO system_logs (log_time, level, module, username, folio_number, action, message, resolved) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        [
            (f"{d(0)}T07:12:00+00:00", "ERROR", "OTA_SYNC", "system_ota", "", "SYNC_RESERVATION", "Timeout koneksi ke Traveloka XML endpoint (retry berhasil 2 menit kemudian)", 1),
            (f"{d(0)}T09:40:00+00:00", "ERROR", "GL_POSTING", "kasir_fo1", "FOL-1002", "POST_CHARGE", "Gagal auto-posting charge Spa FOL-1002 ke GL: period lock check", 0),
            (f"{d(0)}T10:05:00+00:00", "WARN", "AUTH", "admin_hk", "", "LOGIN_FAILED", "3x percobaan password salah dari terminal HK-02", 0),
            (f"{d(0)}T11:20:00+00:00", "WARN", "AUTH", "kasir_pos2", "", "LOGIN_FAILED", "Akun terkunci sementara setelah 5x salah PIN", 0),
            (f"{d(0)}T11:45:00+00:00", "INFO", "FO", "resepsionis1", "FOL-1001", "CHECK_IN", "Check-in HTL-1001 Kamar 301 berhasil", 1),
        ],
    )

    conn.executemany(
        "INSERT INTO it_tickets (ticket_no, title, module, priority, status, assigned_to, created_date) VALUES (?, ?, ?, ?, ?, ?, ?)",
        [
            ("IT-101", "Auto-posting charge FOL-1002 gagal masuk GL", "GL_POSTING", "high", "open", "IT Support", d(0)),
            ("IT-102", "Reset akun kasir_pos2 terkunci", "AUTH", "medium", "open", "SysAdmin", d(0)),
            ("IT-103", "Printer thermal kasir restoran lambat", "POS", "low", "resolved", "IT Support", d(-2)),
        ],
    )


def _rows_to_dicts(rows: list[sqlite3.Row]) -> list[dict[str, Any]]:
    return [dict(r) for r in rows]


def _booking_balance(conn: sqlite3.Connection, row: sqlite3.Row) -> dict[str, Any]:
    code = row["booking_code"]
    charges_sum = conn.execute(
        "SELECT COALESCE(SUM(subtotal), 0) FROM charges WHERE booking_code = ?", (code,)
    ).fetchone()[0]
    paid_sum = conn.execute(
        "SELECT COALESCE(SUM(amount), 0) FROM payments WHERE booking_code = ?", (code,)
    ).fetchone()[0]
    tax = round((row["total_price"] + charges_sum) * 0.11)
    grand_total = row["total_price"] + charges_sum + tax
    balance = grand_total - paid_sum
    d = dict(row)
    d["folio_number"] = d.get("folio_number") or f"FOL-{code.replace('HTL-', '')}"
    d["charges_subtotal"] = charges_sum
    d["tax_amount"] = tax
    d["grand_total"] = grand_total
    d["paid_total"] = paid_sum
    d["balance_due"] = balance
    return d


def query_fo_operations(
    conn: sqlite3.Connection,
    business_date: str,
    query_type: str,
    query: str = "",
) -> dict[str, Any]:
    bdate = date.fromisoformat(business_date)
    tomorrow = (bdate + timedelta(days=1)).isoformat()
    q = query.strip()

    if query_type == "in_house":
        rows = conn.execute(
            "SELECT * FROM bookings WHERE status = 'checked_in' ORDER BY room_number"
        ).fetchall()
        return {"query_type": query_type, "business_date": business_date, "count": len(rows), "items": [_booking_balance(conn, r) for r in rows]}

    if query_type == "arrivals_today":
        rows = conn.execute(
            "SELECT * FROM bookings WHERE status = 'confirmed' AND check_in = ? ORDER BY booking_code",
            (business_date,),
        ).fetchall()
        return {"query_type": query_type, "business_date": business_date, "count": len(rows), "items": _rows_to_dicts(rows)}

    if query_type == "departures_tomorrow":
        rows = conn.execute(
            "SELECT * FROM bookings WHERE status IN ('confirmed', 'checked_in') AND check_out = ? ORDER BY room_number",
            (tomorrow,),
        ).fetchall()
        return {"query_type": query_type, "date": tomorrow, "count": len(rows), "items": _rows_to_dicts(rows)}

    if query_type == "search_guest":
        rows = conn.execute(
            "SELECT * FROM bookings WHERE LOWER(guest_name) LIKE ? ORDER BY id DESC",
            (f"%{q.lower()}%",),
        ).fetchall()
        return {"query_type": query_type, "query": q, "count": len(rows), "items": [_booking_balance(conn, r) for r in rows]}

    if query_type == "search_code":
        rows = conn.execute(
            "SELECT * FROM bookings WHERE UPPER(booking_code) LIKE ? ORDER BY id DESC",
            (f"%{q.upper()}%",),
        ).fetchall()
        return {"query_type": query_type, "query": q, "count": len(rows), "items": [_booking_balance(conn, r) for r in rows]}

    if query_type == "available_tonight":
        rows = conn.execute(
            """
            SELECT r.* FROM rooms r
            WHERE r.housekeeping_status != 'maintenance'
              AND NOT EXISTS (
                SELECT 1 FROM bookings b
                WHERE b.room_number = r.room_number
                  AND b.status IN ('confirmed', 'checked_in')
                  AND b.check_in < ? AND b.check_out > ?
              )
            ORDER BY r.room_number
            """,
            (tomorrow, business_date),
        ).fetchall()
        return {"query_type": query_type, "business_date": business_date, "available_count": len(rows), "rooms": _rows_to_dicts(rows)}

    if query_type == "vacant_rooms":
        rows = conn.execute(
            """
            SELECT r.* FROM rooms r
            WHERE NOT EXISTS (
                SELECT 1 FROM bookings b
                WHERE b.room_number = r.room_number AND b.status = 'checked_in'
                  AND b.check_in <= ? AND b.check_out > ?
            )
            ORDER BY r.room_number
            """,
            (business_date, business_date),
        ).fetchall()
        return {"query_type": query_type, "count": len(rows), "rooms": _rows_to_dicts(rows)}

    if query_type == "occupied_rooms":
        rows = conn.execute(
            """
            SELECT r.*, b.booking_code, b.guest_name, b.check_out
            FROM rooms r
            JOIN bookings b ON b.room_number = r.room_number
            WHERE b.status = 'checked_in' AND b.check_in <= ? AND b.check_out > ?
            ORDER BY r.room_number
            """,
            (business_date, business_date),
        ).fetchall()
        return {"query_type": query_type, "count": len(rows), "rooms": _rows_to_dicts(rows)}

    if query_type == "unpaid_deposits":
        rows = conn.execute(
            "SELECT * FROM bookings WHERE status IN ('confirmed', 'checked_in') ORDER BY check_in"
        ).fetchall()
        items = [b for b in (_booking_balance(conn, r) for r in rows) if b["paid_total"] == 0]
        return {"query_type": query_type, "count": len(items), "items": items}

    if query_type == "vip_arrivals":
        rows = conn.execute(
            """
            SELECT b.*, COALESCE(g.tier, 'regular') AS vip_tier, COALESCE(g.preferences, '') AS preferences
            FROM bookings b
            LEFT JOIN guests g ON g.phone = b.guest_phone AND b.guest_phone != ''
            WHERE b.status IN ('confirmed', 'checked_in')
              AND b.check_in = ?
              AND (COALESCE(g.tier, 'regular') IN ('silver', 'gold') OR LOWER(b.notes) LIKE '%vip%')
            ORDER BY b.booking_code
            """,
            (business_date,),
        ).fetchall()
        return {"query_type": query_type, "business_date": business_date, "count": len(rows), "items": _rows_to_dicts(rows)}

    if query_type == "room_revenue_today":
        rows = conn.execute(
            """
            SELECT b.booking_code, b.room_number, b.guest_name, b.check_in, b.check_out, b.total_price, r.rate_per_night
            FROM bookings b
            LEFT JOIN rooms r ON r.room_number = b.room_number
            WHERE b.status IN ('confirmed', 'checked_in') AND b.check_in <= ? AND b.check_out > ?
            """,
            (business_date, business_date),
        ).fetchall()
        nightly_total = 0
        items = []
        for r in rows:
            d_in = date.fromisoformat(r["check_in"])
            d_out = date.fromisoformat(r["check_out"])
            nights = max(1, (d_out - d_in).days)
            nightly = round(r["total_price"] / nights)
            nightly_total += nightly
            items.append({**dict(r), "nightly_revenue": nightly})
        return {"query_type": query_type, "business_date": business_date, "total_room_revenue_today": nightly_total, "active_rooms": len(items), "items": items}

    if query_type == "unpaid_balances":
        rows = conn.execute(
            "SELECT * FROM bookings WHERE status IN ('confirmed', 'checked_in', 'checked_out') ORDER BY id"
        ).fetchall()
        items = [b for b in (_booking_balance(conn, r) for r in rows) if b["balance_due"] > 0]
        return {"query_type": query_type, "count": len(items), "total_outstanding": sum(i["balance_due"] for i in items), "items": items}

    if query_type == "folio_lookup":
        norm = q.upper().replace("FOL-", "HTL-")
        rows = conn.execute(
            "SELECT * FROM bookings WHERE UPPER(folio_number) = ? OR UPPER(booking_code) = ? OR UPPER(booking_code) = ?",
            (q.upper(), q.upper(), norm),
        ).fetchall()
        if not rows and not q:
            rows = conn.execute("SELECT * FROM bookings ORDER BY id DESC LIMIT 5").fetchall()
        items = []
        for r in rows:
            bal = _booking_balance(conn, r)
            bal["charges"] = _rows_to_dicts(
                conn.execute("SELECT * FROM charges WHERE booking_code = ?", (r["booking_code"],)).fetchall()
            )
            bal["payments"] = _rows_to_dicts(
                conn.execute("SELECT * FROM payments WHERE booking_code = ?", (r["booking_code"],)).fetchall()
            )
            items.append(bal)
        return {"query_type": query_type, "query": q, "count": len(items), "items": items}

    if query_type == "room_history":
        rows = conn.execute(
            "SELECT * FROM bookings WHERE room_number = ? ORDER BY id DESC", (q,)
        ).fetchall()
        items = []
        for r in rows:
            bal = _booking_balance(conn, r)
            bal["charges"] = _rows_to_dicts(
                conn.execute("SELECT * FROM charges WHERE booking_code = ?", (r["booking_code"],)).fetchall()
            )
            bal["payments"] = _rows_to_dicts(
                conn.execute("SELECT * FROM payments WHERE booking_code = ?", (r["booking_code"],)).fetchall()
            )
            items.append(bal)
        return {"query_type": query_type, "room_number": q, "count": len(items), "items": items}

    if query_type == "pending_checkout":
        rows = conn.execute(
            "SELECT * FROM bookings WHERE status = 'checked_in' AND check_out <= ? ORDER BY check_out, room_number",
            (business_date,),
        ).fetchall()
        return {"query_type": query_type, "business_date": business_date, "count": len(rows), "items": [_booking_balance(conn, r) for r in rows]}

    if query_type == "bookings_created_today":
        rows = conn.execute(
            "SELECT * FROM bookings WHERE SUBSTR(created_at, 1, 10) = ? OR check_in = ? ORDER BY id DESC",
            (business_date, business_date),
        ).fetchall()
        return {"query_type": query_type, "business_date": business_date, "count": len(rows), "items": _rows_to_dicts(rows)}

    if query_type == "ota_summary":
        rows = conn.execute(
            "SELECT ota_channel, COUNT(*) AS total FROM bookings WHERE status != 'cancelled' GROUP BY ota_channel ORDER BY total DESC"
        ).fetchall()
        return {"query_type": query_type, "channels": _rows_to_dicts(rows)}

    if query_type == "ota_channel_list":
        rows = conn.execute(
            "SELECT * FROM bookings WHERE LOWER(ota_channel) LIKE ? ORDER BY check_in",
            (f"%{q.lower()}%",),
        ).fetchall()
        return {"query_type": query_type, "channel": q, "count": len(rows), "items": _rows_to_dicts(rows)}

    if query_type == "ota_unsynced":
        rows = conn.execute(
            "SELECT * FROM bookings WHERE ota_sync_status = 'pending' ORDER BY id DESC"
        ).fetchall()
        return {"query_type": query_type, "count": len(rows), "items": _rows_to_dicts(rows)}

    if query_type == "ota_failed_sync":
        rows = conn.execute(
            "SELECT * FROM bookings WHERE ota_sync_status = 'failed' ORDER BY id DESC"
        ).fetchall()
        return {"query_type": query_type, "count": len(rows), "items": _rows_to_dicts(rows)}

    if query_type == "double_bookings":
        rows = conn.execute(
            """
            SELECT a.booking_code AS booking_a, b.booking_code AS booking_b,
                   a.room_number, a.check_in, a.check_out
            FROM bookings a
            JOIN bookings b ON a.room_number = b.room_number AND a.id < b.id
            WHERE a.status IN ('confirmed', 'checked_in')
              AND b.status IN ('confirmed', 'checked_in')
              AND a.check_in < b.check_out AND a.check_out > b.check_in
            """
        ).fetchall()
        return {"query_type": query_type, "double_booking_count": len(rows), "conflicts": _rows_to_dicts(rows)}

    if query_type == "unassigned_rooms":
        rows = conn.execute(
            "SELECT * FROM bookings WHERE (room_assigned = 0 OR room_number = 'UNASSIGNED') AND status IN ('confirmed', 'checked_in')"
        ).fetchall()
        return {"query_type": query_type, "count": len(rows), "items": _rows_to_dicts(rows)}

    if query_type == "tentative_bookings":
        rows = conn.execute(
            "SELECT * FROM bookings WHERE guarantee_type = 'tentative' AND status = 'confirmed' ORDER BY check_in"
        ).fetchall()
        return {"query_type": query_type, "count": len(rows), "items": _rows_to_dicts(rows)}

    if query_type == "ota_rate_parity":
        rows = conn.execute(
            """
            SELECT b.booking_code, b.guest_name, b.ota_channel, b.room_number,
                   r.rate_per_night AS pms_rate, b.ota_rate,
                   (r.rate_per_night - b.ota_rate) AS difference
            FROM bookings b
            LEFT JOIN rooms r ON r.room_number = b.room_number
            WHERE b.ota_rate IS NOT NULL AND b.ota_rate != r.rate_per_night
            """
        ).fetchall()
        return {"query_type": query_type, "mismatch_count": len(rows), "items": _rows_to_dicts(rows)}

    raise ValueError(f"Unsupported fo_operations_query type: {query_type}")


def query_hk_operations(
    conn: sqlite3.Connection,
    business_date: str,
    query_type: str,
) -> dict[str, Any]:
    rooms = _rows_to_dicts(conn.execute("SELECT * FROM rooms ORDER BY room_number").fetchall())
    dirty = [r for r in rooms if r["housekeeping_status"] == "dirty"]
    clean = [r for r in rooms if r["housekeeping_status"] == "clean"]
    ooo = [r for r in rooms if r["housekeeping_status"] == "maintenance"]
    uninspected = [r for r in rooms if r["inspected"] == 0]

    if query_type == "all_status":
        return {"query_type": query_type, "total_rooms": len(rooms), "rooms": rooms}
    if query_type == "dirty_count":
        return {"query_type": query_type, "dirty_count": len(dirty), "rooms": dirty}
    if query_type == "clean_count":
        return {"query_type": query_type, "clean_count": len(clean), "rooms": clean}
    if query_type == "uncleaned_rooms":
        return {"query_type": query_type, "count": len(dirty), "rooms": dirty}
    if query_type == "ooo_rooms":
        return {"query_type": query_type, "count": len(ooo), "rooms": ooo}
    if query_type in ("inspection_needed", "uninspected_rooms"):
        need = [r for r in rooms if r["inspected"] == 0 or r["housekeeping_status"] == "dirty"]
        target = uninspected if query_type == "uninspected_rooms" else need
        return {"query_type": query_type, "count": len(target), "rooms": target}
    if query_type == "hk_fo_discrepancy":
        active_map = {
            r["room_number"]: r
            for r in conn.execute(
                "SELECT room_number, booking_code, guest_name, status FROM bookings WHERE status = 'checked_in' AND check_in <= ? AND check_out > ?",
                (business_date, business_date),
            ).fetchall()
        }
        discrepancies = []
        for r in rooms:
            fo_occ = r["room_number"] in active_map
            if fo_occ and r["housekeeping_status"] == "maintenance":
                discrepancies.append({**r, "issue": "FO Checked-In vs HK Maintenance (OO)"})
            elif fo_occ and r["housekeeping_status"] == "dirty":
                discrepancies.append({**r, "issue": "FO Occupied vs HK Dirty (OD) — butuh make-up room"})
        return {"query_type": query_type, "count": len(discrepancies), "discrepancies": discrepancies}
    if query_type == "daily_recap":
        reqs = _rows_to_dicts(
            conn.execute("SELECT * FROM guest_requests WHERE request_type = 'housekeeping' ORDER BY id DESC").fetchall()
        )
        return {
            "query_type": query_type,
            "business_date": business_date,
            "clean_rooms": len(clean),
            "dirty_rooms": len(dirty),
            "maintenance_rooms": len(ooo),
            "uninspected_rooms": len(uninspected),
            "hk_requests": reqs,
        }
    if query_type == "status_history":
        logs = _rows_to_dicts(
            conn.execute("SELECT * FROM room_status_logs ORDER BY id DESC LIMIT 25").fetchall()
        )
        return {"query_type": query_type, "count": len(logs), "logs": logs}
    raise ValueError(f"Unsupported hk_operations_query type: {query_type}")


def query_ar(
    conn: sqlite3.Connection,
    business_date: str,
    query_type: str,
    company: str = "",
) -> dict[str, Any]:
    rows = _rows_to_dicts(conn.execute("SELECT * FROM ar_invoices ORDER BY due_date").fetchall())
    for r in rows:
        r["outstanding"] = r["amount"] - r["paid_amount"]

    if query_type == "city_ledger_outstanding":
        items = [r for r in rows if r["outstanding"] > 0]
        return {"query_type": query_type, "count": len(items), "total_outstanding": sum(i["outstanding"] for i in items), "items": items}
    if query_type == "total_ar":
        return {"query_type": query_type, "total_ar": sum(r["outstanding"] for r in rows), "open_invoices": sum(1 for r in rows if r["outstanding"] > 0)}
    if query_type == "overdue_invoices":
        items = [r for r in rows if r["outstanding"] > 0 and r["due_date"] < business_date]
        return {"query_type": query_type, "business_date": business_date, "count": len(items), "items": items}
    if query_type == "by_company":
        items = [r for r in rows if company.lower() in r["company_name"].lower()]
        return {"query_type": query_type, "company": company, "count": len(items), "items": items}
    if query_type == "payment_history":
        pays = _rows_to_dicts(
            conn.execute(
                "SELECT * FROM ar_payments WHERE LOWER(company_name) LIKE ? ORDER BY paid_date DESC",
                (f"%{company.lower()}%",),
            ).fetchall()
        )
        return {"query_type": query_type, "company": company, "count": len(pays), "payments": pays}
    if query_type == "customer_summary":
        by_cust: dict[str, int] = {}
        for r in rows:
            by_cust[r["company_name"]] = by_cust.get(r["company_name"], 0) + r["outstanding"]
        return {"query_type": query_type, "customers": [{"company_name": k, "outstanding": v} for k, v in by_cust.items()]}
    if query_type == "deposit_balances":
        pays = _rows_to_dicts(
            conn.execute(
                """
                SELECT b.booking_code, b.guest_name, b.room_number, b.status,
                       COALESCE(SUM(p.amount), 0) AS deposit_balance
                FROM bookings b
                JOIN payments p ON p.booking_code = b.booking_code
                WHERE b.status IN ('confirmed', 'checked_in')
                GROUP BY b.booking_code
                HAVING deposit_balance > 0
                """
            ).fetchall()
        )
        return {"query_type": query_type, "count": len(pays), "total_deposit": sum(p["deposit_balance"] for p in pays), "items": pays}
    if query_type == "ar_vs_gl":
        ar_total = sum(r["outstanding"] for r in rows)
        gl_ar = conn.execute(
            "SELECT COALESCE(SUM(debit - credit), 0) FROM gl_journals WHERE account_code = '1102' AND posted = 1"
        ).fetchone()[0]
        return {"query_type": query_type, "ar_subledger": ar_total, "gl_account_1102": gl_ar, "difference": ar_total - gl_ar}
    if query_type == "unposted_city_ledger":
        items = [r for r in rows if r["posted_to_gl"] == 0]
        return {"query_type": query_type, "count": len(items), "items": items}
    if query_type == "aging_report":
        bdate = date.fromisoformat(business_date)
        buckets = {"current": 0, "1_30_days": 0, "over_30_days": 0}
        for r in rows:
            if r["outstanding"] <= 0:
                continue
            days_past = (bdate - date.fromisoformat(r["due_date"])).days
            if days_past <= 0:
                buckets["current"] += r["outstanding"]
            elif days_past <= 30:
                buckets["1_30_days"] += r["outstanding"]
            else:
                buckets["over_30_days"] += r["outstanding"]
        return {"query_type": query_type, "business_date": business_date, "aging_buckets": buckets}
    raise ValueError(f"Unsupported ar_query type: {query_type}")


def query_ap(
    conn: sqlite3.Connection,
    business_date: str,
    query_type: str,
    supplier: str = "",
) -> dict[str, Any]:
    rows = _rows_to_dicts(conn.execute("SELECT * FROM ap_invoices ORDER BY due_date").fetchall())
    for r in rows:
        r["outstanding"] = r["amount"] - r["paid_amount"]

    if query_type == "supplier_payables":
        items = [r for r in rows if r["outstanding"] > 0]
        return {"query_type": query_type, "count": len(items), "items": items}
    if query_type == "total_ap":
        return {"query_type": query_type, "total_ap": sum(r["outstanding"] for r in rows), "unpaid_count": sum(1 for r in rows if r["outstanding"] > 0)}
    if query_type == "unpaid_invoices":
        items = [r for r in rows if r["status"] in ("unpaid", "overdue")]
        return {"query_type": query_type, "count": len(items), "items": items}
    if query_type == "payment_history":
        items = [r for r in rows if r["paid_amount"] > 0 and supplier.lower() in r["supplier_name"].lower()]
        return {"query_type": query_type, "supplier": supplier, "count": len(items), "items": items}
    if query_type == "overdue_invoices":
        items = [r for r in rows if r["outstanding"] > 0 and r["due_date"] < business_date]
        return {"query_type": query_type, "count": len(items), "items": items}
    if query_type == "monthly_payments":
        month_prefix = business_date[:7]
        items = [r for r in rows if r["paid_date"].startswith(month_prefix)]
        return {"query_type": query_type, "month": month_prefix, "total_paid": sum(i["paid_amount"] for i in items), "items": items}
    if query_type == "duplicate_invoices":
        dups = _rows_to_dicts(
            conn.execute(
                """
                SELECT supplier_name, reference_doc, amount, COUNT(*) AS duplicate_count,
                       GROUP_CONCAT(invoice_no) AS invoice_nos
                FROM ap_invoices
                WHERE reference_doc != ''
                GROUP BY supplier_name, reference_doc, amount
                HAVING COUNT(*) > 1
                """
            ).fetchall()
        )
        return {"query_type": query_type, "duplicate_groups": len(dups), "items": dups}
    if query_type == "summary_by_supplier":
        summary: dict[str, int] = {}
        for r in rows:
            summary[r["supplier_name"]] = summary.get(r["supplier_name"], 0) + r["outstanding"]
        return {"query_type": query_type, "suppliers": [{"supplier_name": k, "outstanding": v} for k, v in summary.items()]}
    if query_type == "supplier_purchase_history":
        pos = _rows_to_dicts(
            conn.execute(
                "SELECT * FROM purchase_orders WHERE LOWER(supplier_name) LIKE ? ORDER BY order_date DESC",
                (f"%{supplier.lower()}%",),
            ).fetchall()
        )
        return {"query_type": query_type, "supplier": supplier, "count": len(pos), "orders": pos, "invoices": rows}
    if query_type == "ap_by_period":
        month_prefix = business_date[:7]
        items = [r for r in rows if r["issue_date"].startswith(month_prefix) or r["due_date"].startswith(month_prefix)]
        return {"query_type": query_type, "period": month_prefix, "count": len(items), "total_amount": sum(i["amount"] for i in items), "items": items}
    raise ValueError(f"Unsupported ap_query type: {query_type}")


def query_gl_finance(
    conn: sqlite3.Connection,
    business_date: str,
    query_type: str,
    voucher_no: str = "",
    account_code: str = "",
) -> dict[str, Any]:
    month_prefix = business_date[:7]
    prev_month = (date.fromisoformat(business_date).replace(day=1) - timedelta(days=1)).strftime("%Y-%m")

    if query_type == "profit_and_loss":
        rev = conn.execute(
            """
            SELECT COALESCE(SUM(j.credit - j.debit), 0)
            FROM gl_journals j JOIN gl_accounts a ON a.account_code = j.account_code
            WHERE a.account_type = 'Revenue' AND j.posted = 1 AND SUBSTR(j.entry_date, 1, 7) = ?
            """,
            (month_prefix,),
        ).fetchone()[0]
        exp = conn.execute(
            """
            SELECT COALESCE(SUM(j.debit - j.credit), 0)
            FROM gl_journals j JOIN gl_accounts a ON a.account_code = j.account_code
            WHERE a.account_type = 'Expense' AND j.posted = 1 AND SUBSTR(j.entry_date, 1, 7) = ?
            """,
            (month_prefix,),
        ).fetchone()[0]
        return {"query_type": query_type, "month": month_prefix, "revenue": rev, "expenses": exp, "net_profit": rev - exp}

    if query_type == "total_revenue_today":
        rev = conn.execute(
            """
            SELECT COALESCE(SUM(j.credit - j.debit), 0)
            FROM gl_journals j JOIN gl_accounts a ON a.account_code = j.account_code
            WHERE a.account_type = 'Revenue' AND j.posted = 1 AND j.entry_date = ?
            """,
            (business_date,),
        ).fetchone()[0]
        return {"query_type": query_type, "business_date": business_date, "total_revenue_today": rev}

    if query_type in ("balance_sheet", "trial_balance", "tb_vs_gl", "financial_summary"):
        tb_rows = _rows_to_dicts(
            conn.execute(
                """
                SELECT a.account_code, a.account_name, a.account_type,
                       COALESCE(SUM(j.debit), 0) AS total_debit,
                       COALESCE(SUM(j.credit), 0) AS total_credit
                FROM gl_accounts a
                LEFT JOIN gl_journals j ON j.account_code = a.account_code AND j.posted = 1
                GROUP BY a.account_code
                ORDER BY a.account_code
                """
            ).fetchall()
        )
        sum_dr = sum(r["total_debit"] for r in tb_rows)
        sum_cr = sum(r["total_credit"] for r in tb_rows)
        if query_type == "trial_balance":
            return {"query_type": query_type, "total_debit": sum_dr, "total_credit": sum_cr, "balanced": sum_dr == sum_cr, "accounts": tb_rows}
        if query_type == "tb_vs_gl":
            return {"query_type": query_type, "trial_balance_debit": sum_dr, "trial_balance_credit": sum_cr, "difference": sum_dr - sum_cr, "is_balanced": sum_dr == sum_cr}

        assets = sum(r["total_debit"] - r["total_credit"] for r in tb_rows if r["account_type"] == "Asset")
        liab = sum(r["total_credit"] - r["total_debit"] for r in tb_rows if r["account_type"] == "Liability")
        rev = sum(r["total_credit"] - r["total_debit"] for r in tb_rows if r["account_type"] == "Revenue")
        exp = sum(r["total_debit"] - r["total_credit"] for r in tb_rows if r["account_type"] == "Expense")
        equity = rev - exp
        if query_type == "balance_sheet":
            return {"query_type": query_type, "assets": assets, "liabilities": liab, "current_earnings_equity": equity}
        return {"query_type": query_type, "assets": assets, "liabilities": liab, "total_revenue": rev, "total_expenses": exp, "net_income": equity}

    if query_type == "monthly_expenses":
        rows = _rows_to_dicts(
            conn.execute(
                """
                SELECT j.*, a.account_name FROM gl_journals j
                JOIN gl_accounts a ON a.account_code = j.account_code
                WHERE a.account_type = 'Expense' AND j.posted = 1 AND SUBSTR(j.entry_date, 1, 7) = ?
                """,
                (month_prefix,),
            ).fetchall()
        )
        return {"query_type": query_type, "month": month_prefix, "total_expenses": sum(r["debit"] for r in rows), "items": rows}

    if query_type == "cash_flow":
        cash_in = conn.execute(
            "SELECT COALESCE(SUM(debit), 0) FROM gl_journals WHERE account_code = '1101' AND posted = 1"
        ).fetchone()[0]
        cash_out = conn.execute(
            "SELECT COALESCE(SUM(credit), 0) FROM gl_journals WHERE account_code = '1101' AND posted = 1"
        ).fetchone()[0]
        return {"query_type": query_type, "cash_inflow": cash_in, "cash_outflow": cash_out, "net_cash": cash_in - cash_out}

    if query_type == "voucher_lookup":
        rows = _rows_to_dicts(
            conn.execute(
                "SELECT * FROM gl_journals WHERE UPPER(voucher_no) LIKE ? ORDER BY id",
                (f"%{voucher_no.upper()}%",),
            ).fetchall()
        )
        return {"query_type": query_type, "voucher_no": voucher_no, "count": len(rows), "entries": rows}

    if query_type == "unposted_journals":
        rows = _rows_to_dicts(conn.execute("SELECT * FROM gl_journals WHERE posted = 0").fetchall())
        return {"query_type": query_type, "count": len(rows), "entries": rows}

    if query_type == "account_transactions":
        rows = _rows_to_dicts(
            conn.execute(
                "SELECT * FROM gl_journals WHERE account_code LIKE ? ORDER BY entry_date DESC",
                (f"%{account_code}%",),
            ).fetchall()
        )
        return {"query_type": query_type, "account_code": account_code, "count": len(rows), "entries": rows}

    if query_type == "mom_comparison":
        cur_rev = conn.execute(
            "SELECT COALESCE(SUM(j.credit - j.debit), 0) FROM gl_journals j JOIN gl_accounts a ON a.account_code = j.account_code WHERE a.account_type = 'Revenue' AND j.posted = 1 AND SUBSTR(j.entry_date, 1, 7) = ?",
            (month_prefix,),
        ).fetchone()[0]
        prev_rev = conn.execute(
            "SELECT COALESCE(SUM(j.credit - j.debit), 0) FROM gl_journals j JOIN gl_accounts a ON a.account_code = j.account_code WHERE a.account_type = 'Revenue' AND j.posted = 1 AND SUBSTR(j.entry_date, 1, 7) = ?",
            (prev_month,),
        ).fetchone()[0]
        return {"query_type": query_type, "current_month": month_prefix, "current_revenue": cur_rev, "previous_month": prev_month, "previous_revenue": prev_rev, "delta": cur_rev - prev_rev}

    raise ValueError(f"Unsupported gl_finance_query type: {query_type}")


def query_pos(
    conn: sqlite3.Connection,
    business_date: str,
    query_type: str,
    bill_no: str = "",
    outlet: str = "",
) -> dict[str, Any]:
    if query_type == "outlet_sales_today":
        rows = _rows_to_dicts(
            conn.execute(
                "SELECT outlet_name, COUNT(*) AS bills, COALESCE(SUM(total_amount), 0) AS total FROM pos_orders WHERE order_date = ? AND status = 'paid' GROUP BY outlet_name",
                (business_date,),
            ).fetchall()
        )
        return {"query_type": query_type, "business_date": business_date, "grand_total": sum(r["total"] for r in rows), "outlets": rows}
    if query_type == "restaurant_revenue_today":
        rows = _rows_to_dicts(
            conn.execute(
                "SELECT * FROM pos_orders WHERE order_date = ? AND LOWER(outlet_name) LIKE '%restoran%' AND status = 'paid'",
                (business_date,),
            ).fetchall()
        )
        return {"query_type": query_type, "business_date": business_date, "restaurant_revenue": sum(r["total_amount"] for r in rows), "bills": rows}
    if query_type == "bill_lookup":
        rows = _rows_to_dicts(
            conn.execute("SELECT * FROM pos_orders WHERE UPPER(bill_no) LIKE ?", (f"%{bill_no.upper()}%",)).fetchall()
        )
        return {"query_type": query_type, "bill_no": bill_no, "items": rows}
    if query_type == "outlet_transactions":
        rows = _rows_to_dicts(
            conn.execute("SELECT * FROM pos_orders WHERE LOWER(outlet_name) LIKE ? ORDER BY order_date DESC", (f"%{outlet.lower()}%",)).fetchall()
        )
        return {"query_type": query_type, "outlet": outlet, "count": len(rows), "items": rows}
    if query_type == "unposted_to_gl":
        rows = _rows_to_dicts(conn.execute("SELECT * FROM pos_orders WHERE posted_to_gl = 0").fetchall())
        return {"query_type": query_type, "count": len(rows), "items": rows}
    if query_type == "void_today":
        rows = _rows_to_dicts(
            conn.execute("SELECT * FROM pos_orders WHERE order_date = ? AND status = 'void'", (business_date,)).fetchall()
        )
        return {"query_type": query_type, "count": len(rows), "total_void": sum(r["total_amount"] for r in rows), "items": rows}
    if query_type == "refund_history":
        rows = _rows_to_dicts(conn.execute("SELECT * FROM pos_orders WHERE status = 'refunded' ORDER BY order_date DESC").fetchall())
        return {"query_type": query_type, "count": len(rows), "items": rows}
    if query_type == "top_menu":
        rows = _rows_to_dicts(
            conn.execute(
                "SELECT menu_item, outlet_name, SUM(quantity) AS total_qty, SUM(total_amount) AS total_sales FROM pos_orders WHERE status = 'paid' GROUP BY menu_item ORDER BY total_qty DESC LIMIT 5"
            ).fetchall()
        )
        return {"query_type": query_type, "top_items": rows}
    if query_type == "outlet_comparison":
        month_prefix = business_date[:7]
        rows = _rows_to_dicts(
            conn.execute(
                "SELECT outlet_name, COUNT(*) AS orders, SUM(total_amount) AS total_sales FROM pos_orders WHERE SUBSTR(order_date, 1, 7) = ? AND status = 'paid' GROUP BY outlet_name ORDER BY total_sales DESC",
                (month_prefix,),
            ).fetchall()
        )
        return {"query_type": query_type, "month": month_prefix, "outlets": rows}
    if query_type == "pos_vs_finance":
        pos_total = conn.execute(
            "SELECT COALESCE(SUM(total_amount), 0) FROM pos_orders WHERE order_date = ? AND status = 'paid'",
            (business_date,),
        ).fetchone()[0]
        gl_pos = conn.execute(
            "SELECT COALESCE(SUM(credit - debit), 0) FROM gl_journals WHERE source_module = 'POS' AND entry_date = ? AND posted = 1",
            (business_date,),
        ).fetchone()[0]
        return {"query_type": query_type, "pos_paid_total": pos_total, "gl_pos_revenue": gl_pos, "difference": pos_total - gl_pos}
    raise ValueError(f"Unsupported pos_query type: {query_type}")


def query_inventory(
    conn: sqlite3.Connection,
    business_date: str,
    query_type: str,
    item_name: str = "",
) -> dict[str, Any]:
    if query_type in ("low_stock", "min_stock"):
        rows = _rows_to_dicts(
            conn.execute("SELECT * FROM inventory_items WHERE current_stock <= min_stock ORDER BY current_stock ASC").fetchall()
        )
        return {"query_type": query_type, "count": len(rows), "items": rows}
    if query_type == "current_stock":
        rows = _rows_to_dicts(conn.execute("SELECT * FROM inventory_items ORDER BY category, item_name").fetchall())
        return {"query_type": query_type, "count": len(rows), "items": rows}
    if query_type == "purchase_history":
        rows = _rows_to_dicts(
            conn.execute("SELECT * FROM purchase_orders WHERE LOWER(item_name) LIKE ? ORDER BY order_date DESC", (f"%{item_name.lower()}%",)).fetchall()
        )
        return {"query_type": query_type, "item_name": item_name, "count": len(rows), "items": rows}
    if query_type == "open_pos":
        rows = _rows_to_dicts(conn.execute("SELECT * FROM purchase_orders WHERE status = 'open' ORDER BY order_date").fetchall())
        return {"query_type": query_type, "count": len(rows), "items": rows}
    if query_type == "unapproved_prs":
        rows = _rows_to_dicts(conn.execute("SELECT * FROM purchase_requests WHERE status = 'pending' ORDER BY request_date").fetchall())
        return {"query_type": query_type, "count": len(rows), "items": rows}
    if query_type == "stock_movements":
        rows = _rows_to_dicts(conn.execute("SELECT * FROM stock_movements ORDER BY movement_date DESC, id DESC").fetchall())
        return {"query_type": query_type, "count": len(rows), "items": rows}
    if query_type == "inventory_valuation":
        rows = _rows_to_dicts(
            conn.execute(
                "SELECT category, COUNT(*) AS sku_count, SUM(current_stock * unit_cost) AS total_value FROM inventory_items GROUP BY category ORDER BY total_value DESC"
            ).fetchall()
        )
        return {"query_type": query_type, "total_valuation": sum(r["total_value"] for r in rows), "categories": rows}
    if query_type == "stock_variance_items":
        items = _rows_to_dicts(
            conn.execute(
                """
                SELECT i.item_code, i.item_name, i.current_stock, i.min_stock,
                       COUNT(m.id) AS movement_events
                FROM inventory_items i
                LEFT JOIN stock_movements m ON m.item_code = i.item_code
                GROUP BY i.item_code
                ORDER BY movement_events DESC, i.current_stock ASC
                """
            ).fetchall()
        )
        return {"query_type": query_type, "count": len(items), "items": items}
    if query_type == "active_suppliers":
        suppliers = sorted(
            {r["supplier_name"] for r in conn.execute("SELECT supplier_name FROM ap_invoices").fetchall()}
            | {r["supplier_name"] for r in conn.execute("SELECT supplier_name FROM purchase_orders").fetchall()}
        )
        return {"query_type": query_type, "count": len(suppliers), "suppliers": suppliers}
    raise ValueError(f"Unsupported inventory_query type: {query_type}")


def query_engineering(
    conn: sqlite3.Connection,
    business_date: str,
    query_type: str,
    room_number: str = "",
) -> dict[str, Any]:
    if query_type == "damaged_rooms":
        rows = _rows_to_dicts(
            conn.execute(
                "SELECT * FROM engineering_work_orders WHERE room_number != '' AND status IN ('open', 'in_progress') ORDER BY room_number"
            ).fetchall()
        )
        return {"query_type": query_type, "count": len(rows), "items": rows}
    if query_type == "open_work_orders":
        rows = _rows_to_dicts(
            conn.execute("SELECT * FROM engineering_work_orders WHERE status IN ('open', 'in_progress') ORDER BY priority, reported_date").fetchall()
        )
        return {"query_type": query_type, "count": len(rows), "items": rows}
    if query_type == "ooo_count":
        rows = _rows_to_dicts(conn.execute("SELECT * FROM rooms WHERE housekeeping_status = 'maintenance'").fetchall())
        return {"query_type": query_type, "ooo_count": len(rows), "rooms": rows}
    if query_type == "repair_history":
        rows = _rows_to_dicts(
            conn.execute("SELECT * FROM engineering_work_orders WHERE room_number LIKE ? ORDER BY reported_date DESC", (f"%{room_number}%",)).fetchall()
        )
        return {"query_type": query_type, "room_number": room_number, "count": len(rows), "items": rows}
    if query_type == "preventive_maintenance":
        rows = _rows_to_dicts(
            conn.execute("SELECT * FROM engineering_work_orders WHERE wo_type = 'preventive' AND status != 'done'").fetchall()
        )
        return {"query_type": query_type, "count": len(rows), "items": rows}
    if query_type == "monthly_damage_report":
        month_prefix = business_date[:7]
        rows = _rows_to_dicts(
            conn.execute(
                "SELECT * FROM engineering_work_orders WHERE wo_type = 'corrective' AND SUBSTR(reported_date, 1, 7) = ?",
                (month_prefix,),
            ).fetchall()
        )
        return {"query_type": query_type, "month": month_prefix, "count": len(rows), "items": rows}
    if query_type == "overdue_preventive_assets":
        rows = _rows_to_dicts(
            conn.execute(
                "SELECT * FROM engineering_work_orders WHERE wo_type = 'preventive' AND status != 'done' AND reported_date <= ?",
                (business_date,),
            ).fetchall()
        )
        return {"query_type": query_type, "count": len(rows), "items": rows}
    if query_type == "high_priority_work_orders":
        rows = _rows_to_dicts(
            conn.execute(
                "SELECT * FROM engineering_work_orders WHERE priority = 'high' AND status != 'done' ORDER BY reported_date"
            ).fetchall()
        )
        return {"query_type": query_type, "count": len(rows), "items": rows}
    if query_type == "repair_cost_by_asset":
        rows = _rows_to_dicts(
            conn.execute(
                "SELECT facility, COUNT(*) AS work_orders, SUM(CASE WHEN priority='high' THEN 850000 WHEN priority='medium' THEN 350000 ELSE 150000 END) AS estimated_cost FROM engineering_work_orders GROUP BY facility ORDER BY estimated_cost DESC"
            ).fetchall()
        )
        return {"query_type": query_type, "count": len(rows), "assets": rows}
    if query_type == "utility_incidents":
        rows = _rows_to_dicts(
            conn.execute(
                "SELECT * FROM engineering_work_orders WHERE LOWER(facility || ' ' || issue) LIKE '%listrik%' OR LOWER(facility || ' ' || issue) LIKE '%air%' OR LOWER(facility || ' ' || issue) LIKE '%chiller%' OR LOWER(facility || ' ' || issue) LIKE '%bocor%'"
            ).fetchall()
        )
        return {"query_type": query_type, "count": len(rows), "items": rows}
    raise ValueError(f"Unsupported engineering_query type: {query_type}")


def query_it_admin(
    conn: sqlite3.Connection,
    business_date: str,
    query_type: str,
    folio_number: str = "",
    username: str = "",
) -> dict[str, Any]:
    if query_type == "db_health":
        integrity = conn.execute("PRAGMA integrity_check").fetchone()[0]
        tables = conn.execute("SELECT COUNT(*) FROM sqlite_master WHERE type='table'").fetchone()[0]
        return {"query_type": query_type, "status": "healthy" if integrity == "ok" else "error", "integrity_check": integrity, "table_count": tables}
    if query_type == "powerpro_errors_today":
        rows = _rows_to_dicts(
            conn.execute("SELECT * FROM system_logs WHERE level = 'ERROR' AND SUBSTR(log_time, 1, 10) = ?", (business_date,)).fetchall()
        )
        return {"query_type": query_type, "business_date": business_date, "error_count": len(rows), "logs": rows}
    if query_type == "app_errors":
        rows = _rows_to_dicts(conn.execute("SELECT * FROM system_logs WHERE level = 'ERROR' ORDER BY id DESC").fetchall())
        return {"query_type": query_type, "count": len(rows), "logs": rows}
    if query_type == "errors_by_folio":
        rows = _rows_to_dicts(
            conn.execute("SELECT * FROM system_logs WHERE UPPER(folio_number) LIKE ? ORDER BY id DESC", (f"%{folio_number.upper()}%",)).fetchall()
        )
        return {"query_type": query_type, "folio_number": folio_number, "count": len(rows), "logs": rows}
    if query_type == "failed_postings":
        unposted_gl = _rows_to_dicts(conn.execute("SELECT * FROM gl_journals WHERE posted = 0").fetchall())
        unposted_pos = _rows_to_dicts(conn.execute("SELECT * FROM pos_orders WHERE posted_to_gl = 0").fetchall())
        failed_logs = _rows_to_dicts(conn.execute("SELECT * FROM system_logs WHERE module = 'GL_POSTING' AND resolved = 0").fetchall())
        return {"query_type": query_type, "unposted_gl": unposted_gl, "unposted_pos": unposted_pos, "failed_posting_logs": failed_logs}
    if query_type == "user_activity":
        rows = _rows_to_dicts(
            conn.execute("SELECT * FROM system_logs WHERE LOWER(username) LIKE ? ORDER BY log_time DESC", (f"%{username.lower()}%",)).fetchall()
        )
        return {"query_type": query_type, "username": username, "count": len(rows), "logs": rows}
    if query_type == "fo_vs_accounting":
        fo_rev = conn.execute(
            "SELECT COALESCE(SUM(total_price), 0) FROM bookings WHERE status IN ('confirmed', 'checked_in', 'checked_out')"
        ).fetchone()[0]
        gl_room = conn.execute(
            "SELECT COALESCE(SUM(credit - debit), 0) FROM gl_journals WHERE account_code = '4101' AND posted = 1"
        ).fetchone()[0]
        return {"query_type": query_type, "fo_booked_room_total": fo_rev, "gl_room_revenue": gl_room, "difference": fo_rev - gl_room}
    if query_type == "ota_sync_status":
        pending_or_failed = _rows_to_dicts(
            conn.execute("SELECT booking_code, ota_channel, ota_sync_status FROM bookings WHERE ota_sync_status != 'synced'").fetchall()
        )
        ota_logs = _rows_to_dicts(conn.execute("SELECT * FROM system_logs WHERE module = 'OTA_SYNC' ORDER BY id DESC").fetchall())
        return {"query_type": query_type, "unsynced_bookings": pending_or_failed, "ota_logs": ota_logs}
    if query_type == "failed_logins":
        rows = _rows_to_dicts(
            conn.execute("SELECT * FROM system_logs WHERE action = 'LOGIN_FAILED' ORDER BY log_time DESC").fetchall()
        )
        return {"query_type": query_type, "count": len(rows), "logs": rows}
    if query_type == "open_tickets":
        rows = _rows_to_dicts(
            conn.execute("SELECT * FROM it_tickets WHERE status != 'resolved' ORDER BY priority, created_date").fetchall()
        )
        return {"query_type": query_type, "count": len(rows), "tickets": rows}
    if query_type == "error_root_cause":
        unresolved = _rows_to_dicts(
            conn.execute("SELECT * FROM system_logs WHERE level IN ('ERROR', 'WARN') AND resolved = 0 ORDER BY id DESC").fetchall()
        )
        recommendations = [
            "1) Modul GL_POSTING (FOL-1002): Buka period lock tanggal berjalan lalu jalankan ulang Auto-Post POS Spa -> GL.",
            "2) Modul AUTH (kasir_pos2 & admin_hk): Lakukan reset PIN/password user terkunci di User Management SysAdmin.",
            "3) Modul OTA_SYNC: Verifikasi endpoint XML Traveloka stabil dan aktifkan retry queue.",
        ]
        return {"query_type": query_type, "unresolved_count": len(unresolved), "unresolved_logs": unresolved, "recommendations": recommendations}
    raise ValueError(f"Unsupported it_admin_query type: {query_type}")


def query_troubleshooting(
    conn: sqlite3.Connection,
    business_date: str,
    scenario: str,
    target_id: str = "",
) -> dict[str, Any]:
    """Read-only diagnostics for all 20 troubleshooting scenarios in the dataset."""
    base = {
        "scenario": scenario,
        "execution_mode": "read_only",
        "business_date": business_date,
        "target_id": target_id,
    }
    if scenario == "check_ota_sync":
        evidence = query_fo_operations(conn, business_date, "ota_unsynced")
        failed = query_fo_operations(conn, business_date, "ota_failed_sync")
        logs = _rows_to_dicts(conn.execute("SELECT * FROM system_logs WHERE module='OTA_SYNC'").fetchall())
        return {
            **base,
            "evidence": {"unsynced": evidence["items"], "failed": failed["items"], "ota_logs": logs},
            "confidence": "high",
            "next_steps": [
                "Cocokkan confirmation ID OTA dengan log integrasi sebelum input manual agar tidak terjadi double booking.",
                "Retry antrian sinkronisasi channel manager untuk reservasi pending/failed.",
            ],
        }
    if scenario == "compare_rate_mapping":
        ev = query_fo_operations(conn, business_date, "ota_rate_parity")
        return {**base, "evidence": ev, "confidence": "high", "next_steps": ["Periksa rate plan mapping & weekend/tax inclusive rule antara PMS dan extranet OTA."]}
    if scenario == "detect_double_booking":
        ev = query_fo_operations(conn, business_date, "double_bookings")
        return {**base, "evidence": ev, "confidence": "high", "next_steps": ["Verifikasi locking BEGIN IMMEDIATE & lakukan room move jika ada konflik aktual."]}
    if scenario == "inspect_room_inventory":
        ev = query_fo_operations(conn, business_date, "available_tonight")
        blocks = _rows_to_dicts(conn.execute("SELECT * FROM room_blocks WHERE status='active'").fetchall())
        return {**base, "evidence": {"available_tonight": ev, "active_room_blocks": blocks}, "confidence": "high", "next_steps": ["Periksa allotment, status OO/Maintenance, dan room block aktif."]}
    if scenario == "compare_room_status":
        ev = query_hk_operations(conn, business_date, "hk_fo_discrepancy")
        return {**base, "evidence": ev, "confidence": "high", "next_steps": ["Lakukan room check fisik bersama Supervisor HK dan sinkronkan status kamar."]}
    if scenario == "inspect_folio_ledger":
        ev = query_fo_operations(conn, business_date, "folio_lookup", target_id)
        return {**base, "evidence": ev, "confidence": "high", "next_steps": ["Verifikasi posting kamar, extra charges, PPN 11%, dan total pembayaran di folio."]}
    if scenario == "reconcile_cashier":
        pays = _rows_to_dicts(conn.execute("SELECT method, COUNT(*) AS tx, SUM(amount) AS total FROM payments GROUP BY method").fetchall())
        logs = _rows_to_dicts(conn.execute("SELECT * FROM system_logs WHERE level IN ('ERROR','WARN')").fetchall())
        return {**base, "evidence": {"payments_by_method": pays, "logs": logs}, "confidence": "high", "next_steps": ["Cocokkan shift closing kasir per metode (Cash/QRIS/EDC/Transfer) dengan bukti struk."]}
    if scenario == "compare_deposit_sources":
        ev = query_ar(conn, business_date, "deposit_balances")
        return {**base, "evidence": ev, "confidence": "high", "next_steps": ["Bandingkan mutasi bank/QRIS manual dengan tabel payments & Guest Deposit Liability (2102)."]}
    if scenario == "reconcile_ar_gl":
        ev = query_ar(conn, business_date, "ar_vs_gl")
        unposted = query_ar(conn, business_date, "unposted_city_ledger")
        return {**base, "evidence": {"reconciliation": ev, "unposted_city_ledger": unposted}, "confidence": "high", "next_steps": ["Posting transaksi City Ledger yang masih berstatus unposted agar AR subledger sama dengan GL 1102."]}
    if scenario == "reconcile_room_revenue":
        ev = query_it_admin(conn, business_date, "fo_vs_accounting")
        return {**base, "evidence": ev, "confidence": "high", "next_steps": ["Periksa Night Audit revenue posting & jurnal akun 4101 yang belum diposting."]}
    if scenario == "inspect_pos_posting":
        ev = query_pos(conn, business_date, "unposted_to_gl")
        rec = query_pos(conn, business_date, "pos_vs_finance")
        return {**base, "evidence": {"unposted_pos": ev, "reconciliation": rec}, "confidence": "high", "next_steps": ["Buka period lock tanggal berjalan dan jalankan ulang batch posting POS -> GL."]}
    if scenario == "detect_duplicate_transaction":
        dup_charges = _rows_to_dicts(conn.execute("SELECT booking_code, description, subtotal, COUNT(*) AS cnt FROM charges GROUP BY booking_code, description, subtotal HAVING COUNT(*) > 1").fetchall())
        dup_pays = _rows_to_dicts(conn.execute("SELECT booking_code, amount, method, COUNT(*) AS cnt FROM payments GROUP BY booking_code, amount, method HAVING COUNT(*) > 1").fetchall())
        return {**base, "evidence": {"duplicate_charges": dup_charges, "duplicate_payments": dup_pays}, "confidence": "high", "next_steps": ["Validasi timestamp dan nomor referensi sebelum melakukan void/reversal ganda."]}
    if scenario == "find_duplicate_invoice":
        ev = query_ap(conn, business_date, "duplicate_invoices")
        return {**base, "evidence": ev, "confidence": "high", "next_steps": ["Tahan pembayaran invoice duplikat berdasarkan reference_doc dan konfirmasi ke Accounting AP."]}
    if scenario == "check_database_connection":
        ev = query_it_admin(conn, business_date, "db_health")
        return {**base, "evidence": ev, "confidence": "high", "next_steps": ["Koneksi SQLite PMS sehat (`integrity_check=ok`). Pastikan backup harian aktif."]}
    if scenario == "diagnose_login":
        ev = query_it_admin(conn, business_date, "failed_logins")
        return {**base, "evidence": ev, "confidence": "high", "next_steps": ["Reset akun yang terkunci (tanpa menampilkan/meminta password) melalui admin console."]}
    if scenario == "diagnose_printer":
        tickets = _rows_to_dicts(conn.execute("SELECT * FROM it_tickets WHERE module='POS'").fetchall())
        return {**base, "evidence": {"pos_tickets": tickets, "spooler_status": "queue_slow"}, "confidence": "medium", "next_steps": ["Cek koneksi kabel/LAN printer thermal kasir, clear print spooler, dan uji test page."]}
    if scenario == "inspect_backup_job":
        audits = _rows_to_dicts(conn.execute("SELECT * FROM night_audits ORDER BY id DESC LIMIT 5").fetchall())
        return {**base, "evidence": {"db_health": "ok", "recent_night_audits": audits, "backup_status": "verified_local_sqlite"}, "confidence": "high", "next_steps": ["Pastikan snapshot file hotel.db tersalin ke storage eksternal setelah Night Audit."]}
    if scenario == "diagnose_pms_performance":
        counts = {
            "bookings": conn.execute("SELECT COUNT(*) FROM bookings").fetchone()[0],
            "logs": conn.execute("SELECT COUNT(*) FROM system_logs").fetchone()[0],
            "journals": conn.execute("SELECT COUNT(*) FROM gl_journals").fetchone()[0],
        }
        return {**base, "evidence": {"table_row_counts": counts, "wal_mode": "recommended"}, "confidence": "high", "next_steps": ["Jalankan VACUUM/ANALYZE berkala dan periksa query log yang lambat."]}
    if scenario == "diagnose_api_timeout":
        logs = _rows_to_dicts(conn.execute("SELECT * FROM system_logs WHERE module IN ('OTA_SYNC','GL_POSTING')").fetchall())
        return {**base, "evidence": {"integration_logs": logs}, "confidence": "high", "next_steps": ["Cek latensi endpoint XML OTA dan aktifkan backoff retry tanpa membuat booking duplikat."]}
    if scenario == "analyze_firebird_error":
        logs = query_it_admin(conn, business_date, "app_errors")
        return {**base, "evidence": {"pms_engine": "SQLite3 (migrated from legacy Firebird)", "app_errors": logs}, "confidence": "high", "next_steps": ["Verifikasi integritas transaksi `BEGIN IMMEDIATE` dan bersihkan lock transaksi yang menggantung."]}

    raise ValueError(f"Unsupported troubleshooting scenario: {scenario}")


def query_analysis(
    conn: sqlite3.Connection,
    business_date: str,
    metric: str,
    start_date: str = "",
    end_date: str = "",
) -> dict[str, Any]:
    """Read-only analytical metrics with formula, data source & recommendations (20 tools)."""
    total_rooms = conn.execute("SELECT COUNT(*) FROM rooms").fetchone()[0] or 1
    ooo_rooms = conn.execute("SELECT COUNT(*) FROM rooms WHERE housekeeping_status='maintenance'").fetchone()[0]
    avail_rooms = max(1, total_rooms - ooo_rooms)
    sold_rows = conn.execute(
        "SELECT booking_code, room_number, check_in, check_out, total_price, status, ota_channel FROM bookings WHERE status IN ('confirmed','checked_in','checked_out')"
    ).fetchall()
    sold_tonight = conn.execute(
        "SELECT COUNT(*) FROM bookings WHERE status IN ('confirmed','checked_in') AND check_in <= ? AND check_out > ?",
        (business_date, business_date),
    ).fetchone()[0]
    room_rev_today = query_fo_operations(conn, business_date, "room_revenue_today")["total_room_revenue_today"]
    occ_pct = round((sold_tonight / avail_rooms) * 100, 1)
    adr = round(room_rev_today / sold_tonight) if sold_tonight else 0
    revpar = round(room_rev_today / avail_rooms)

    base = {
        "metric": metric,
        "period": f"{start_date or business_date} s/d {end_date or business_date}",
        "data_source": "hotel.db (SQLite PMS + ERP)",
    }

    if metric == "analyze_occupancy":
        return {**base, "formula": "Occupancy % = (Room Sold / Available Rooms) * 100", "values": {"total_rooms": total_rooms, "ooo_rooms": ooo_rooms, "available_rooms": avail_rooms, "room_sold": sold_tonight, "occupancy_pct": occ_pct}, "recommendation": "Dorong promo Walk-In / OTA last-minute bila occupancy < 65%."}
    if metric == "analyze_adr":
        return {**base, "formula": "ADR = Room Revenue / Room Sold", "values": {"room_revenue_today": room_rev_today, "room_sold": sold_tonight, "adr": adr}, "recommendation": "Pertahankan rate parity & upselling ke Deluxe/Suite untuk menaikkan ADR."}
    if metric == "analyze_revpar":
        return {**base, "formula": "RevPAR = Room Revenue / Total Available Rooms = Occupancy * ADR", "values": {"revpar": revpar, "occupancy_pct": occ_pct, "adr": adr}, "recommendation": "Optimalkan kombinasi volume occupancy & dynamic weekend surcharge +20%."}
    if metric == "analyze_channel_mix":
        mix = _rows_to_dicts(conn.execute("SELECT ota_channel AS channel, COUNT(*) AS bookings, COALESCE(SUM(total_price),0) AS revenue FROM bookings WHERE status != 'cancelled' GROUP BY ota_channel ORDER BY revenue DESC").fetchall())
        return {**base, "formula": "Channel Share = Bookings & Revenue grouped by ota_channel", "values": mix, "recommendation": "Tingkatkan Direct & Corporate booking untuk menekan komisi OTA."}
    if metric == "analyze_cancellation":
        cnt = conn.execute("SELECT COUNT(*) FROM bookings WHERE status='cancelled'").fetchone()[0]
        total_bk = conn.execute("SELECT COUNT(*) FROM bookings").fetchone()[0] or 1
        return {**base, "formula": "Cancellation Rate = Cancelled / Total Bookings * 100", "values": {"cancelled": cnt, "total_bookings": total_bk, "cancellation_rate_pct": round(cnt / total_bk * 100, 1)}, "recommendation": "Terapkan deposit/guarantee policy untuk reservasi peak season."}
    if metric == "analyze_no_show":
        cnt = conn.execute("SELECT COUNT(*) FROM bookings WHERE status='no_show'").fetchone()[0]
        tent = conn.execute("SELECT COUNT(*) FROM bookings WHERE guarantee_type='tentative' AND status='confirmed'").fetchone()[0]
        return {**base, "formula": "No-Show Count & Tentative Exposure", "values": {"no_shows": cnt, "tentative_pending": tent}, "recommendation": "Konfirmasi ulang tamu tentative sebelum cut-off pukul 18:00 WIB."}
    if metric == "analyze_deposit":
        dep = query_ar(conn, business_date, "deposit_balances")
        unpaid = query_fo_operations(conn, business_date, "unpaid_deposits")
        return {**base, "formula": "Deposit Coverage vs Unpaid Reservations", "values": {"total_deposit": dep["total_deposit"], "reservations_without_deposit": unpaid["count"]}, "recommendation": "Follow up pembayaran DP untuk reservasi yang belum berstatus guaranteed."}
    if metric == "analyze_ar_aging":
        aging = query_ar(conn, business_date, "aging_report")
        return {**base, "formula": "AR Aging grouped by Current / 1-30 Days / >30 Days", "values": aging["aging_buckets"], "recommendation": "Prioritaskan penagihan invoice corporate yang sudah jatuh tempo (>0 hari)."}
    if metric == "analyze_ap_due":
        od = query_ap(conn, business_date, "overdue_invoices")
        tot = query_ap(conn, business_date, "total_ap")
        return {**base, "formula": "AP Due = Overdue Supplier Invoices vs Total AP", "values": {"total_ap": tot["total_ap"], "overdue_count": od["count"], "overdue_items": od["items"]}, "recommendation": "Jadwalkan pembayaran prioritas untuk supplier bahan makanan & utilitas jatuh tempo."}
    if metric == "analyze_budget_variance":
        pnl = query_gl_finance(conn, business_date, "profit_and_loss")
        budget_rev = 20_000_000
        return {**base, "formula": "Variance = Actual Revenue - Budget Target", "values": {"actual_revenue": pnl["revenue"], "budget_revenue": budget_rev, "variance": pnl["revenue"] - budget_rev}, "recommendation": "Perkuat penjualan F&B & paket corporate untuk menutup selisih target bulanan."}
    if metric == "analyze_department_cost":
        exp = query_gl_finance(conn, business_date, "monthly_expenses")
        return {**base, "formula": "Department Cost = Sum of Posted Expense Accounts", "values": {"total_expenses": exp["total_expenses"], "entries": exp["items"]}, "recommendation": "Review pemakaian utilitas & biaya laundry eksternal per occupied room."}
    if metric == "analyze_outlet_performance":
        comp = query_pos(conn, business_date, "outlet_comparison")
        return {**base, "formula": "Outlet Revenue & Order Volume Comparison", "values": comp["outlets"], "recommendation": "Bundling promo sarapan/dinner untuk tamu in-house guna menaikkan capture rate outlet."}
    if metric == "analyze_menu_profitability":
        top = query_pos(conn, business_date, "top_menu")
        return {**base, "formula": "Menu Sales Ranking by Quantity & Gross Revenue", "values": top["top_items"], "recommendation": "Promosikan menu margin tinggi (Mocktail & Sop Buntut) di meja resepsionis & room directory."}
    if metric == "analyze_inventory_variance":
        var = query_inventory(conn, business_date, "stock_variance_items")
        low = query_inventory(conn, business_date, "low_stock")
        return {**base, "formula": "Stock Variance & Min-Stock Risk", "values": {"low_stock_count": low["count"], "items": var["items"]}, "recommendation": "Segera terbitkan Purchase Request untuk SKU di bawah minimum stock."}
    if metric == "analyze_purchasing":
        open_po = query_inventory(conn, business_date, "open_pos")
        unapp_pr = query_inventory(conn, business_date, "unapproved_prs")
        return {**base, "formula": "Open PO & Pending PR Pipeline", "values": {"open_pos": open_po["count"], "pending_prs": unapp_pr["count"]}, "recommendation": "Review dan setujui PR prioritas HK/F&B agar tidak terjadi stock-out."}
    if metric == "analyze_maintenance":
        open_wo = query_engineering(conn, business_date, "open_work_orders")
        cost = query_engineering(conn, business_date, "repair_cost_by_asset")
        return {**base, "formula": "Open Work Orders & Estimated Repair Cost", "values": {"open_work_orders": open_wo["count"], "assets": cost["assets"]}, "recommendation": "Selesaikan WO prioritas tinggi (AC Kamar 102) sebelum peak check-in."}
    if metric == "analyze_ooo_impact":
        lost_rev = sum(r["rate_per_night"] for r in conn.execute("SELECT rate_per_night FROM rooms WHERE housekeeping_status='maintenance'").fetchall())
        return {**base, "formula": "OOO Revenue Impact = Sum of OOO Room Nightly Rates", "values": {"ooo_rooms": ooo_rooms, "potential_daily_revenue_loss": lost_rev}, "recommendation": "Minimalkan durasi kamar Out of Order agar kapasitas jual maksimal."}
    if metric == "analyze_guest_complaints":
        reqs = _rows_to_dicts(conn.execute("SELECT request_type, priority, status, COUNT(*) AS total FROM guest_requests GROUP BY request_type, priority, status").fetchall())
        return {**base, "formula": "Guest Requests & Complaints Breakdown", "values": reqs, "recommendation": "Monitor SLA penyelesaian request prioritas high di bawah 15 menit."}
    if metric == "analyze_incidents":
        tickets = _rows_to_dicts(conn.execute("SELECT module, priority, status, COUNT(*) AS total FROM it_tickets GROUP BY module, priority, status").fetchall())
        return {**base, "formula": "IT Incidents & Open Tickets Summary", "values": tickets, "recommendation": "Tutup akar masalah GL posting lock & reset akun kasir yang terkunci."}
    if metric == "analyze_posting_delay":
        fp = query_it_admin(conn, business_date, "failed_postings")
        return {**base, "formula": "Unposted GL Journals + Unposted POS Bills", "values": {"unposted_gl_count": len(fp["unposted_gl"]), "unposted_pos_count": len(fp["unposted_pos"])}, "recommendation": "Jadwalkan verifikasi auto-posting sebelum Night Audit dijalankan."}

    raise ValueError(f"Unsupported analysis metric: {metric}")


def execute_erp_write(
    conn: sqlite3.Connection,
    business_date: str,
    action_type: str,
    entity_reference: str = "",
    details: str = "",
    amount: int = 0,
    quantity: int = 1,
    priority: str = "medium",
    requesting_user: str = "frontdesk",
    confirm: bool = False,
) -> dict[str, Any]:
    """Execute any of the 19 write_with_confirmation ERP actions with 2-step preview + audit log."""
    now_iso = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    ref = entity_reference.strip() or "GENERAL"
    desc = details.strip() or f"{action_type} via PowerPro AI Agent"

    impact_map = {
        "create_support_ticket": f"Membuat tiket IT baru di it_tickets (modul={ref}, prioritas={priority}).",
        "update_support_ticket": f"Mengubah status tiket IT '{ref}' menjadi 'resolved'.",
        "assign_support_ticket": f"Menugaskan tiket IT '{ref}' ke teknisi '{desc}'.",
        "create_it_change_request": f"Mencatat Change Request perubahan sistem '{ref}' berstatus pending_approval.",
        "create_guest_request": f"Mencatat permintaan tamu / amenity untuk kamar '{ref}'.",
        "create_room_block": f"Memblokir kamar '{ref}' pada tanggal {business_date} (room_blocks).",
        "add_reservation_note": f"Menambahkan catatan pada booking '{ref}'.",
        "create_maintenance_work_order": f"Membuat Work Order Engineering untuk kamar/fasilitas '{ref}'.",
        "update_maintenance_work_order": f"Memperbarui status Work Order '{ref}' menjadi 'done'.",
        "schedule_preventive_maintenance": f"Menjadwalkan preventive maintenance aset '{ref}'.",
        "create_purchase_request": f"Membuat Purchase Request barang '{ref}' sebanyak {quantity}.",
        "submit_purchase_request": f"Mengajukan PR '{ref}' untuk persetujuan manager.",
        "create_purchase_order_draft": f"Membuat draft Purchase Order '{ref}' senilai Rp {amount:,}.",
        "create_inventory_transfer": f"Membuat draft transfer barang '{ref}' sebanyak {quantity}.",
        "create_stock_adjustment_request": f"Mengajukan penyesuaian stok '{ref}' (delta={quantity}).",
        "create_journal_draft": f"Membuat draft jurnal akuntansi (unposted) untuk '{ref}' senilai Rp {amount:,}.",
        "submit_journal_for_approval": f"Mengajukan voucher jurnal '{ref}' untuk persetujuan posting.",
        "create_ar_invoice_draft": f"Membuat draft invoice City Ledger untuk '{ref}' senilai Rp {amount:,}.",
        "create_ap_payment_proposal": f"Menyiapkan proposal pembayaran supplier '{ref}' senilai Rp {amount:,}.",
    }
    if action_type not in impact_map:
        raise ValueError(f"Unsupported execution action_type: {action_type}")

    if not confirm:
        return {
            "status": "preview_ready",
            "execution_mode": "write_with_confirmation",
            "action_type": action_type,
            "entity_reference": ref,
            "details": desc,
            "amount": amount,
            "quantity": quantity,
            "priority": priority,
            "requesting_user": requesting_user,
            "impact": impact_map[action_type],
            "message": "Preview siap. Minta konfirmasi eksplisit user sebelum memanggil ulang dengan confirm=True.",
        }

    # Commit atomically + write audit reference
    audit_num = conn.execute("SELECT COUNT(*) + 1001 FROM erp_audit_logs").fetchone()[0]
    audit_ref = f"AUD-{audit_num}"
    created_id = ""

    if action_type == "create_support_ticket":
        num = conn.execute("SELECT COUNT(*) + 201 FROM it_tickets").fetchone()[0]
        created_id = f"IT-{num}"
        conn.execute(
            "INSERT INTO it_tickets (ticket_no, title, module, priority, status, assigned_to, created_date) VALUES (?, ?, ?, ?, 'open', 'IT Support', ?)",
            (created_id, desc, ref, priority, business_date),
        )
    elif action_type == "update_support_ticket":
        tno = ref if ref.startswith("IT-") else "IT-101"
        conn.execute("UPDATE it_tickets SET status='resolved' WHERE ticket_no=?", (tno,))
        created_id = tno
    elif action_type == "assign_support_ticket":
        tno = ref if ref.startswith("IT-") else "IT-101"
        conn.execute("UPDATE it_tickets SET assigned_to=?, status='in_progress' WHERE ticket_no=?", (desc, tno))
        created_id = tno
    elif action_type == "create_it_change_request":
        num = conn.execute("SELECT COUNT(*) + 101 FROM it_change_requests").fetchone()[0]
        created_id = f"CR-{num}"
        conn.execute(
            "INSERT INTO it_change_requests (cr_no, title, module, impact, status, created_at) VALUES (?, ?, ?, ?, 'pending_approval', ?)",
            (created_id, desc, ref, f"Requested by {requesting_user}", now_iso),
        )
    elif action_type == "create_guest_request":
        rm = ref if ref.isdigit() else "101"
        cur = conn.execute(
            "INSERT INTO guest_requests (room_number, booking_code, request_type, description, priority, status, created_at) VALUES (?, '', 'guest_request', ?, ?, 'open', ?)",
            (rm, desc, priority, now_iso),
        )
        created_id = f"REQ-{cur.lastrowid}"
    elif action_type == "create_room_block":
        num = conn.execute("SELECT COUNT(*) + 101 FROM room_blocks").fetchone()[0]
        created_id = f"BLK-{num}"
        rm = ref if ref.isdigit() else "101"
        end_d = (date.fromisoformat(business_date) + timedelta(days=max(1, quantity))).isoformat()
        conn.execute(
            "INSERT INTO room_blocks (block_no, room_number, start_date, end_date, reason, status, created_at) VALUES (?, ?, ?, ?, ?, 'active', ?)",
            (created_id, rm, business_date, end_d, desc, now_iso),
        )
    elif action_type == "add_reservation_note":
        code = ref if ref.upper().startswith("HTL-") else ""
        if code:
            conn.execute("UPDATE bookings SET notes = TRIM(notes || ' | ' || ?) WHERE booking_code = ?", (desc, code.upper()))
            created_id = code.upper()
        else:
            created_id = "NOTE-DRAFT"
    elif action_type in ("create_maintenance_work_order", "schedule_preventive_maintenance"):
        num = conn.execute("SELECT COUNT(*) + 101 FROM engineering_work_orders").fetchone()[0]
        created_id = f"WO-2026-{num}"
        wo_type = "preventive" if action_type == "schedule_preventive_maintenance" else "corrective"
        rm = ref if ref.isdigit() else ""
        conn.execute(
            "INSERT INTO engineering_work_orders (wo_no, room_number, facility, issue, wo_type, priority, status, reported_date, completed_date, technician) VALUES (?, ?, ?, ?, ?, ?, 'open', ?, '', 'Tim Engineering')",
            (created_id, rm, ref if not rm else f"Kamar {rm}", desc, wo_type, priority, business_date),
        )
    elif action_type == "update_maintenance_work_order":
        wo = ref if ref.startswith("WO-") else "WO-2026-01"
        conn.execute("UPDATE engineering_work_orders SET status='done', completed_date=? WHERE wo_no=?", (business_date, wo))
        created_id = wo
    elif action_type == "create_purchase_request":
        num = conn.execute("SELECT COUNT(*) + 101 FROM purchase_requests").fetchone()[0]
        created_id = f"PR-2026-{num}"
        conn.execute(
            "INSERT INTO purchase_requests (pr_no, item_name, quantity, requested_by, request_date, status) VALUES (?, ?, ?, ?, ?, 'pending')",
            (created_id, ref, max(1, quantity), requesting_user, business_date),
        )
    elif action_type == "submit_purchase_request":
        pr = ref if ref.startswith("PR-") else "PR-2026-011"
        conn.execute("UPDATE purchase_requests SET status='submitted_for_approval' WHERE pr_no=?", (pr,))
        created_id = pr
    elif action_type == "create_purchase_order_draft":
        num = conn.execute("SELECT COUNT(*) + 101 FROM purchase_orders").fetchone()[0]
        created_id = f"PO-2026-{num}"
        conn.execute(
            "INSERT INTO purchase_orders (po_no, supplier_name, item_name, quantity, total_cost, order_date, status) VALUES (?, ?, ?, ?, ?, ?, 'draft')",
            (created_id, ref, desc, max(1, quantity), max(0, amount), business_date),
        )
    elif action_type == "create_inventory_transfer":
        num = conn.execute("SELECT COUNT(*) + 101 FROM inventory_transfers").fetchone()[0]
        created_id = f"TRF-{num}"
        conn.execute(
            "INSERT INTO inventory_transfers (transfer_no, item_name, quantity, from_warehouse, to_warehouse, status, created_at) VALUES (?, ?, ?, 'Main Store', 'Outlet/HK', 'draft', ?)",
            (created_id, ref, max(1, quantity), now_iso),
        )
    elif action_type == "create_stock_adjustment_request":
        num = conn.execute("SELECT COUNT(*) + 101 FROM stock_adjustments").fetchone()[0]
        created_id = f"ADJ-{num}"
        conn.execute(
            "INSERT INTO stock_adjustments (adj_no, item_name, quantity_delta, reason, status, created_at) VALUES (?, ?, ?, ?, 'pending_approval', ?)",
            (created_id, ref, quantity, desc, now_iso),
        )
    elif action_type == "create_journal_draft":
        num = conn.execute("SELECT COUNT(*) + 101 FROM gl_journals").fetchone()[0]
        created_id = f"JV-DRAFT-{num}"
        amt = max(1, amount)
        conn.execute(
            "INSERT INTO gl_journals (voucher_no, entry_date, account_code, description, debit, credit, source_module, posted, folio_number) VALUES (?, ?, '5102', ?, ?, 0, 'GL', 0, '')",
            (created_id, business_date, desc, amt),
        )
        conn.execute(
            "INSERT INTO gl_journals (voucher_no, entry_date, account_code, description, debit, credit, source_module, posted, folio_number) VALUES (?, ?, '2101', ?, 0, ?, 'GL', 0, '')",
            (created_id, business_date, desc, amt),
        )
    elif action_type == "submit_journal_for_approval":
        vno = ref if ref.startswith("JV-") else "JV-2026-006"
        conn.execute("UPDATE gl_journals SET description = description || ' [Submitted for Approval]' WHERE voucher_no=?", (vno,))
        created_id = vno
    elif action_type == "create_ar_invoice_draft":
        num = conn.execute("SELECT COUNT(*) + 101 FROM ar_invoices").fetchone()[0]
        created_id = f"AR-DRAFT-{num}"
        due = (date.fromisoformat(business_date) + timedelta(days=14)).isoformat()
        conn.execute(
            "INSERT INTO ar_invoices (invoice_no, company_name, booking_code, folio_number, issue_date, due_date, amount, paid_amount, posted_to_gl, status) VALUES (?, ?, '', '', ?, ?, ?, 0, 0, 'draft')",
            (created_id, ref, business_date, due, max(0, amount)),
        )
    elif action_type == "create_ap_payment_proposal":
        num = conn.execute("SELECT COUNT(*) + 101 FROM ap_payment_proposals").fetchone()[0]
        created_id = f"PAYPROP-{num}"
        conn.execute(
            "INSERT INTO ap_payment_proposals (proposal_no, supplier_name, amount, status, created_at) VALUES (?, ?, ?, 'draft', ?)",
            (created_id, ref, max(0, amount), now_iso),
        )

    conn.execute(
        "INSERT INTO erp_audit_logs (audit_ref, action_type, entity_reference, details, requesting_user, created_at) VALUES (?, ?, ?, ?, ?, ?)",
        (audit_ref, action_type, created_id or ref, desc, requesting_user, now_iso),
    )
    conn.commit()
    return {
        "status": "executed",
        "audit_ref": audit_ref,
        "action_type": action_type,
        "record_id": created_id,
        "entity_reference": ref,
        "details": desc,
        "requesting_user": requesting_user,
        "created_at": now_iso,
    }


def list_erp_audit_logs(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    return _rows_to_dicts(conn.execute("SELECT * FROM erp_audit_logs ORDER BY created_at DESC LIMIT 50").fetchall())


