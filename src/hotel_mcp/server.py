"""hotel_mcp.server — Open-source Hotel Management (PMS) MCP Server.

Designed to be modular and easy to extend/refine later via Antigravity CLI.

Core capabilities:
1. Tools     -> Availability check, 2-step safe booking & cancellation, check-in/out,
                housekeeping status, occupancy report, department queries (FO/HK/AR/AP/GL/
                POS/Inventory/Engineering/IT), glossary, troubleshoot, analyze, ERP execute.
2. Database  -> Pengaturan database FO/POS/BO/custom (list/add/remove), pindai skema
                (tabel, view, stored procedure, trigger, index, generator, ...), describe
                tabel, dan query SQL baca-saja.
3. Resources -> hotel://rooms, hotel://policies, hotel://booking/{booking_code},
                db://list, db://{name}/schema, dll.
4. Prompts   -> front_desk_briefing

Server ini berjalan di atas protokol MCP standar (stdio / streamable-http) sehingga
bisa terhubung ke AI model apa saja yang mendukung MCP (Claude, Cursor, Gemini CLI,
Ollama, ChatGPT connectors, dll.) tanpa dependensi LLM tertentu.
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path
from typing import Any, Literal

from mcp.server import MCPServer
from mcp.types import ToolAnnotations

from hotel_mcp.dataset_loader import load_dataset, lookup_glossary_terms
from hotel_mcp.db import (
    AvailableRoom,
    Booking,
    BookingPreview,
    BookingSource,
    ChargeCategory,
    ChargeItem,
    GuaranteeType,
    GuestHistory,
    GuestProfile,
    GuestRequest,
    GuestTier,
    HotelStorage,
    HousekeepingStatus,
    Invoice,
    NightAuditRecord,
    OccupancyReport,
    PaymentMethod,
    PaymentRecord,
    RequestPriority,
    RequestStatus,
    RequestType,
    Room,
    RoomRackSnapshot,
    RoomType,
)

from hotel_mcp.firebird_db import (
    discover_gdb_schema,
    query_gdb,
)
from hotel_mcp.db_registry import (
    add_database as _registry_add_database,
    list_databases as _registry_list_databases,
    remove_database as _registry_remove_database,
)
from hotel_mcp.schema_scan import (
    describe_database_table as _scan_describe_table,
    run_read_query as _run_read_query,
    scan_database_schema as _scan_database_schema,
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    stream=sys.stderr,
)
logger = logging.getLogger("hotel-mcp")


def create_server(db_path: str | Path | None = None) -> MCPServer:
    """Create and configure the Hotel Management MCPServer instance."""
    storage = HotelStorage(db_path=db_path)

    mcp = MCPServer(
        name="hotel-mcp",
        title="Hotel Management (PMS) MCP Server",
        description="Free, open-source SQLite-backed Hotel PMS MCP server.",
        version="0.1.0",
        instructions=(
            "You are a hotel front-desk assistant with read access to the hotel PMS "
            "and to any configured databases (FO / POS / BO / custom). Workflow for "
            "external databases: list_databases -> scan_database_schema -> "
            "describe_database_table -> query_database (SELECT only). Analytics/"
            "summary questions (revenue, transactions, rooms sold, guest statistics, "
            "occupancy): treat scan_database_schema output as your data map — its "
            "tables/columns plus `analytics_hints` (money/date/status columns) show "
            "exactly where each figure lives; then compose aggregate SQL in "
            "query_database (COUNT/SUM/AVG, GROUP BY date periods, date ranges via "
            "`params`) and present the numbers with units and the period covered. "
            "Always check availability first via `check_availability` before calling "
            "`create_booking`. Never pass confirm=True on `create_booking` or "
            "`cancel_booking` until the user explicitly confirms."
        ),
    )

    # ==================================================================
    # 1. TOOLS — Availability, Reservations, Front-Desk & Housekeeping
    # ==================================================================
    @mcp.tool(
        annotations=ToolAnnotations(
            title="Check Room Availability",
            read_only_hint=True,
            destructive_hint=False,
            idempotent_hint=True,
            open_world_hint=False,
        )
    )
    def check_availability(
        check_in: str,
        check_out: str,
        guests: int = 1,
        room_type: RoomType | None = None,
    ) -> list[AvailableRoom]:
        """Search available hotel rooms for a date range and guest count.

        Use this FIRST when a guest asks for open rooms or room prices.
        Dates must be YYYY-MM-DD, with check_out strictly after check_in.
        """
        return storage.check_availability(
            check_in=check_in,
            check_out=check_out,
            guests=guests,
            room_type=room_type,
        )

    @mcp.tool(
        annotations=ToolAnnotations(
            title="Create Booking (2-Step)",
            read_only_hint=False,
            destructive_hint=False,
            idempotent_hint=False,
            open_world_hint=False,
        )
    )
    def create_booking(
        room_number: str,
        guest_name: str,
        check_in: str,
        check_out: str,
        guests: int = 1,
        guest_phone: str = "",
        notes: str = "",
        source: BookingSource = "direct",
        guarantee_type: GuaranteeType = "guaranteed",
        custom_rate_per_night: int | None = None,
        confirm: bool = False,
    ) -> Booking | BookingPreview:
        """Create a hotel room reservation with 2-step confirmation safety.

        Step 1 (confirm=False, default): validates room, dates, capacity, and double-booking,
        then returns a price preview without writing to the database.
        Optionally pass `custom_rate_per_night` for special/negotiated room rates.
        Step 2 (confirm=True): only call after the user confirms the preview to atomically
        commit the booking and receive a `booking_code` (e.g. HTL-1001).
        """
        logger.info("create_booking room=%s confirm=%s", room_number, confirm)
        return storage.create_booking(
            room_number=room_number,
            guest_name=guest_name,
            check_in=check_in,
            check_out=check_out,
            guests=guests,
            guest_phone=guest_phone,
            notes=notes,
            source=source,
            guarantee_type=guarantee_type,
            custom_rate_per_night=custom_rate_per_night,
            confirm=confirm,
        )

    @mcp.tool(
        annotations=ToolAnnotations(
            title="Get Booking Details",
            read_only_hint=True,
            destructive_hint=False,
            idempotent_hint=True,
            open_world_hint=False,
        )
    )
    def get_booking(booking_code: str) -> Booking:
        """Look up a single reservation by its exact booking_code (e.g. 'HTL-1001')."""
        return storage.get_booking(booking_code=booking_code)

    @mcp.tool(
        annotations=ToolAnnotations(
            title="List Bookings",
            read_only_hint=True,
            destructive_hint=False,
            idempotent_hint=True,
            open_world_hint=False,
        )
    )
    def list_bookings(
        status: Literal["all", "confirmed", "checked_in", "checked_out", "cancelled", "no_show"] = "all",
        active_on_date: str | None = None,
    ) -> list[Booking]:
        """List reservations filtered by status and/or active date (YYYY-MM-DD)."""
        return storage.list_bookings(status=status, active_on_date=active_on_date)

    @mcp.tool(
        annotations=ToolAnnotations(
            title="Cancel Booking (2-Step)",
            read_only_hint=False,
            destructive_hint=True,
            idempotent_hint=False,
            open_world_hint=False,
        )
    )
    def cancel_booking(booking_code: str, confirm: bool = False) -> dict[str, object]:
        """Cancel a confirmed or checked-in booking using 2-step confirmation.

        Call with confirm=False first to review booking details, then confirm=True after user approval.
        """
        return storage.cancel_booking(booking_code=booking_code, confirm=confirm)

    @mcp.tool(
        annotations=ToolAnnotations(
            title="Check-In / Check-Out Guest",
            read_only_hint=False,
            destructive_hint=False,
            idempotent_hint=False,
            open_world_hint=False,
        )
    )
    def update_stay_status(
        booking_code: str,
        action: Literal["check_in", "check_out"],
    ) -> Booking:
        """Process guest check-in or check-out for a booking.

        - 'check_in': requires booking status 'confirmed' and room housekeeping_status 'clean'.
        - 'check_out': marks booking 'checked_out' and automatically sets room to 'dirty'.
        """
        return storage.update_stay_status(booking_code=booking_code, action=action)

    @mcp.tool(
        annotations=ToolAnnotations(
            title="Update Room Housekeeping",
            read_only_hint=False,
            destructive_hint=False,
            idempotent_hint=True,
            open_world_hint=False,
        )
    )
    def update_room_housekeeping(
        room_number: str,
        housekeeping_status: HousekeepingStatus,
    ) -> Room:
        """Update a room's housekeeping status ('clean', 'dirty', or 'maintenance')."""
        return storage.update_room_housekeeping(
            room_number=room_number,
            housekeeping_status=housekeeping_status,
        )

    @mcp.tool(
        annotations=ToolAnnotations(
            title="Daily Occupancy Report",
            read_only_hint=True,
            destructive_hint=False,
            idempotent_hint=True,
            open_world_hint=False,
        )
    )
    def occupancy_report(target_date: str | None = None) -> OccupancyReport:
        """Generate an occupancy, housekeeping, arrivals, and departures report for a date (default: today)."""
        return storage.occupancy_report(target_date=target_date)

    @mcp.tool(
        annotations=ToolAnnotations(
            title="Add Guest Charge",
            read_only_hint=False,
            destructive_hint=False,
            idempotent_hint=False,
            open_world_hint=False,
        )
    )
    def add_charge(
        booking_code: str,
        description: str,
        unit_price: int,
        quantity: int = 1,
        category: ChargeCategory = "other",
    ) -> ChargeItem:
        """Add an extra charge (extra_bed, breakfast, laundry, minibar, late_checkout, other) to an active booking."""
        return storage.add_charge(
            booking_code=booking_code,
            description=description,
            unit_price=unit_price,
            quantity=quantity,
            category=category,
        )

    @mcp.tool(
        annotations=ToolAnnotations(
            title="Generate Booking Invoice",
            read_only_hint=True,
            destructive_hint=False,
            idempotent_hint=True,
            open_world_hint=False,
        )
    )
    def generate_invoice(booking_code: str) -> Invoice:
        """Calculate deterministic itemized invoice (room subtotal + extra charges + 11% tax + payments) for a booking."""
        return storage.generate_invoice(booking_code=booking_code)

    @mcp.tool(
        annotations=ToolAnnotations(
            title="Record Guest Payment / DP",
            read_only_hint=False,
            destructive_hint=False,
            idempotent_hint=False,
            open_world_hint=False,
        )
    )
    def record_payment(
        booking_code: str,
        amount: int,
        method: PaymentMethod = "transfer",
        note: str = "",
    ) -> PaymentRecord:
        """Record a down payment (DP) or settlement payment ('cash', 'transfer', 'qris', 'card') for a booking."""
        return storage.record_payment(
            booking_code=booking_code,
            amount=amount,
            method=method,
            note=note,
        )

    @mcp.tool(
        annotations=ToolAnnotations(
            title="Upsert Guest CRM Profile",
            read_only_hint=False,
            destructive_hint=False,
            idempotent_hint=True,
            open_world_hint=False,
        )
    )
    def upsert_guest_profile(
        name: str,
        phone: str,
        tier: GuestTier = "regular",
        preferences: str = "",
    ) -> GuestProfile:
        """Save or update a guest's VIP tier ('regular', 'silver', 'gold') and room preferences keyed by phone."""
        return storage.upsert_guest_profile(
            name=name,
            phone=phone,
            tier=tier,
            preferences=preferences,
        )

    @mcp.tool(
        annotations=ToolAnnotations(
            title="Get Guest History",
            read_only_hint=True,
            destructive_hint=False,
            idempotent_hint=True,
            open_world_hint=False,
        )
    )
    def get_guest_history(query: str) -> GuestHistory:
        """Search a guest by name or phone to view CRM profile, preferences, past bookings, and total spend."""
        return storage.get_guest_history(query=query)

    @mcp.tool(
        annotations=ToolAnnotations(
            title="PowerFO Room Rack & 7-Day Density Chart",
            read_only_hint=True,
            destructive_hint=False,
            idempotent_hint=True,
            open_world_hint=False,
        )
    )
    def get_room_rack(target_date: str | None = None, days: int = 7) -> RoomRackSnapshot:
        """Get PowerFO Room Rack (VC/VD/OC/OD/OO codes) and multi-day Visual Room Density Chart."""
        return storage.get_room_rack(target_date=target_date, days=days)

    @mcp.tool(
        annotations=ToolAnnotations(
            title="Extend Guest Stay",
            read_only_hint=False,
            destructive_hint=False,
            idempotent_hint=False,
            open_world_hint=False,
        )
    )
    def extend_stay(booking_code: str, new_check_out: str) -> Booking:
        """Extend an active reservation/stay to a later check-out date after verifying no room conflict."""
        return storage.extend_stay(booking_code=booking_code, new_check_out=new_check_out)

    @mcp.tool(
        annotations=ToolAnnotations(
            title="Mark Reservation No-Show",
            read_only_hint=False,
            destructive_hint=True,
            idempotent_hint=True,
            open_world_hint=False,
        )
    )
    def mark_no_show(booking_code: str) -> Booking:
        """Mark a confirmed booking as 'no_show' when the guest did not arrive."""
        return storage.mark_no_show(booking_code=booking_code)

    @mcp.tool(
        annotations=ToolAnnotations(
            title="Create Guest Request / Work Order",
            read_only_hint=False,
            destructive_hint=False,
            idempotent_hint=False,
            open_world_hint=False,
        )
    )
    def create_guest_request(
        room_number: str,
        description: str,
        request_type: RequestType = "guest_request",
        priority: RequestPriority = "medium",
        booking_code: str = "",
    ) -> GuestRequest:
        """Log a PowerFO Runner / Housekeeping / Maintenance / Lost & Found request for a room."""
        return storage.create_guest_request(
            room_number=room_number,
            description=description,
            request_type=request_type,
            priority=priority,
            booking_code=booking_code,
        )

    @mcp.tool(
        annotations=ToolAnnotations(
            title="Update Guest Request Status",
            read_only_hint=False,
            destructive_hint=False,
            idempotent_hint=True,
            open_world_hint=False,
        )
    )
    def update_guest_request(request_id: int, status: RequestStatus) -> GuestRequest:
        """Update a guest request / work order status ('open', 'in_progress', or 'done')."""
        return storage.update_guest_request(request_id=request_id, status=status)

    @mcp.tool(
        annotations=ToolAnnotations(
            title="List Guest Requests",
            read_only_hint=True,
            destructive_hint=False,
            idempotent_hint=True,
            open_world_hint=False,
        )
    )
    def list_guest_requests(
        status: Literal["all", "open", "in_progress", "done"] = "all",
    ) -> list[GuestRequest]:
        """List PowerFO Runner / Housekeeping / Maintenance requests filtered by status."""
        return storage.list_guest_requests(status=status)

    @mcp.tool(
        annotations=ToolAnnotations(
            title="Run Night Audit (End of Day)",
            read_only_hint=False,
            destructive_hint=False,
            idempotent_hint=False,
            open_world_hint=False,
        )
    )
    def run_night_audit(
        mark_pending_arrivals_no_show: bool = False,
        notes: str = "",
    ) -> NightAuditRecord:
        """Execute PowerFO Night Audit (End of Day): snapshot revenue/ADR/RevPAR and advance business_date +1 day."""
        return storage.run_night_audit(
            mark_pending_arrivals_no_show=mark_pending_arrivals_no_show,
            notes=notes,
        )

    @mcp.tool(
        annotations=ToolAnnotations(
            title="PowerPro Front Office & OTA Query",
            read_only_hint=True,
            destructive_hint=False,
            idempotent_hint=True,
            open_world_hint=False,
        )
    )
    def fo_operations_query(
        query_type: Literal[
            "in_house",
            "arrivals_today",
            "departures_tomorrow",
            "search_guest",
            "search_code",
            "available_tonight",
            "vacant_rooms",
            "occupied_rooms",
            "unpaid_deposits",
            "vip_arrivals",
            "room_revenue_today",
            "unpaid_balances",
            "folio_lookup",
            "room_history",
            "pending_checkout",
            "bookings_created_today",
            "ota_summary",
            "ota_channel_list",
            "ota_unsynced",
            "ota_failed_sync",
            "double_bookings",
            "unassigned_rooms",
            "tentative_bookings",
            "ota_rate_parity",
        ],
        query: str = "",
    ) -> dict[str, Any]:
        """Run PowerPro Front Office, Reservation & OTA operational queries (Q01-Q15, Q26-Q35)."""
        return storage.fo_operations_query(query_type=query_type, query=query)

    @mcp.tool(
        annotations=ToolAnnotations(
            title="PowerPro Housekeeping Query",
            read_only_hint=True,
            destructive_hint=False,
            idempotent_hint=True,
            open_world_hint=False,
        )
    )
    def hk_operations_query(
        query_type: Literal[
            "all_status",
            "dirty_count",
            "clean_count",
            "uncleaned_rooms",
            "ooo_rooms",
            "inspection_needed",
            "hk_fo_discrepancy",
            "uninspected_rooms",
            "daily_recap",
            "status_history",
        ],
    ) -> dict[str, Any]:
        """Run PowerPro Housekeeping status, discrepancy, inspection & log queries (Q16-Q25)."""
        return storage.hk_operations_query(query_type=query_type)

    @mcp.tool(
        annotations=ToolAnnotations(
            title="PowerPro Accounting AR Query",
            read_only_hint=True,
            destructive_hint=False,
            idempotent_hint=True,
            open_world_hint=False,
        )
    )
    def ar_query(
        query_type: Literal[
            "city_ledger_outstanding",
            "total_ar",
            "overdue_invoices",
            "by_company",
            "payment_history",
            "customer_summary",
            "deposit_balances",
            "ar_vs_gl",
            "unposted_city_ledger",
            "aging_report",
        ],
        company: str = "",
    ) -> dict[str, Any]:
        """Run PowerPro Account Receivable (City Ledger) & AR aging queries (Q36-Q45)."""
        return storage.ar_query(query_type=query_type, company=company)

    @mcp.tool(
        annotations=ToolAnnotations(
            title="PowerPro Accounting AP Query",
            read_only_hint=True,
            destructive_hint=False,
            idempotent_hint=True,
            open_world_hint=False,
        )
    )
    def ap_query(
        query_type: Literal[
            "supplier_payables",
            "total_ap",
            "unpaid_invoices",
            "payment_history",
            "overdue_invoices",
            "monthly_payments",
            "duplicate_invoices",
            "summary_by_supplier",
            "supplier_purchase_history",
            "ap_by_period",
        ],
        supplier: str = "",
    ) -> dict[str, Any]:
        """Run PowerPro Account Payable (Supplier Invoices) & duplicate check queries (Q46-Q53)."""
        return storage.ap_query(query_type=query_type, supplier=supplier)

    @mcp.tool(
        annotations=ToolAnnotations(
            title="PowerPro GL & Finance Query",
            read_only_hint=True,
            destructive_hint=False,
            idempotent_hint=True,
            open_world_hint=False,
        )
    )
    def gl_finance_query(
        query_type: Literal[
            "profit_and_loss",
            "total_revenue_today",
            "balance_sheet",
            "trial_balance",
            "monthly_expenses",
            "cash_flow",
            "voucher_lookup",
            "unposted_journals",
            "tb_vs_gl",
            "account_transactions",
            "mom_comparison",
            "financial_summary",
        ],
        voucher_no: str = "",
        account_code: str = "",
    ) -> dict[str, Any]:
        """Run PowerPro General Ledger, P&L, Balance Sheet, Trial Balance & Cash Flow queries (Q54-Q65)."""
        return storage.gl_finance_query(
            query_type=query_type, voucher_no=voucher_no, account_code=account_code
        )

    @mcp.tool(
        annotations=ToolAnnotations(
            title="PowerPro POS & F&B Query",
            read_only_hint=True,
            destructive_hint=False,
            idempotent_hint=True,
            open_world_hint=False,
        )
    )
    def pos_query(
        query_type: Literal[
            "outlet_sales_today",
            "restaurant_revenue_today",
            "bill_lookup",
            "outlet_transactions",
            "unposted_to_gl",
            "void_today",
            "refund_history",
            "top_menu",
            "outlet_comparison",
            "pos_vs_finance",
        ],
        bill_no: str = "",
        outlet: str = "",
    ) -> dict[str, Any]:
        """Run PowerPro POS & F&B outlet sales, void, refund & GL reconciliation queries (Q66-Q75)."""
        return storage.pos_query(query_type=query_type, bill_no=bill_no, outlet=outlet)

    @mcp.tool(
        annotations=ToolAnnotations(
            title="PowerPro Inventory & Purchasing Query",
            read_only_hint=True,
            destructive_hint=False,
            idempotent_hint=True,
            open_world_hint=False,
        )
    )
    def inventory_query(
        query_type: Literal[
            "low_stock",
            "current_stock",
            "min_stock",
            "purchase_history",
            "open_pos",
            "unapproved_prs",
            "stock_movements",
            "inventory_valuation",
            "stock_variance_items",
            "active_suppliers",
        ],
        item_name: str = "",
    ) -> dict[str, Any]:
        """Run PowerPro Inventory, Purchase Order, Purchase Request & valuation queries (Q76-Q83)."""
        return storage.inventory_query(query_type=query_type, item_name=item_name)

    @mcp.tool(
        annotations=ToolAnnotations(
            title="PowerPro Engineering & Maintenance Query",
            read_only_hint=True,
            destructive_hint=False,
            idempotent_hint=True,
            open_world_hint=False,
        )
    )
    def engineering_query(
        query_type: Literal[
            "damaged_rooms",
            "open_work_orders",
            "ooo_count",
            "repair_history",
            "preventive_maintenance",
            "monthly_damage_report",
            "overdue_preventive_assets",
            "high_priority_work_orders",
            "repair_cost_by_asset",
            "utility_incidents",
        ],
        room_number: str = "",
    ) -> dict[str, Any]:
        """Run PowerPro Engineering work order, preventive maintenance & room repair queries (Q84-Q89)."""
        return storage.engineering_query(query_type=query_type, room_number=room_number)

    @mcp.tool(
        annotations=ToolAnnotations(
            title="PowerPro IT Support & SysAdmin Query",
            read_only_hint=True,
            destructive_hint=False,
            idempotent_hint=True,
            open_world_hint=False,
        )
    )
    def it_admin_query(
        query_type: Literal[
            "db_health",
            "powerpro_errors_today",
            "app_errors",
            "errors_by_folio",
            "failed_postings",
            "user_activity",
            "fo_vs_accounting",
            "ota_sync_status",
            "failed_logins",
            "open_tickets",
            "error_root_cause",
        ],
        folio_number: str = "",
        username: str = "",
    ) -> dict[str, Any]:
        """Run PowerPro IT Support, DB health, log audit, failed posting & ticket queries (Q90-Q100)."""
        return storage.it_admin_query(
            query_type=query_type, folio_number=folio_number, username=username
        )

    @mcp.tool(
        annotations=ToolAnnotations(
            title="Hotel Hospitality Glossary Lookup",
            read_only_hint=True,
            destructive_hint=False,
            idempotent_hint=True,
            open_world_hint=False,
        )
    )
    def glossary_lookup(query: str = "") -> dict[str, Any]:
        """Look up definitions across the 200+ hotel operations glossary terms."""
        return lookup_glossary_terms(query=query)

    @mcp.tool(
        annotations=ToolAnnotations(
            title="PowerPro Read-Only Troubleshooting Diagnostics",
            read_only_hint=True,
            destructive_hint=False,
            idempotent_hint=True,
            open_world_hint=False,
        )
    )
    def troubleshoot_issue(
        scenario: Literal[
            "check_ota_sync",
            "compare_rate_mapping",
            "detect_double_booking",
            "inspect_room_inventory",
            "compare_room_status",
            "inspect_folio_ledger",
            "reconcile_cashier",
            "compare_deposit_sources",
            "reconcile_ar_gl",
            "reconcile_room_revenue",
            "inspect_pos_posting",
            "detect_duplicate_transaction",
            "find_duplicate_invoice",
            "check_database_connection",
            "diagnose_login",
            "diagnose_printer",
            "inspect_backup_job",
            "diagnose_pms_performance",
            "diagnose_api_timeout",
            "analyze_firebird_error",
        ],
        target_id: str = "",
    ) -> dict[str, Any]:
        """Run read-only diagnostic checks across PMS, OTA, Folio, GL, POS, AP/AR, and IT systems."""
        return storage.troubleshoot_issue(scenario=scenario, target_id=target_id)

    @mcp.tool(
        annotations=ToolAnnotations(
            title="Hotel Management KPI & Trend Analysis",
            read_only_hint=True,
            destructive_hint=False,
            idempotent_hint=True,
            open_world_hint=False,
        )
    )
    def analyze_hotel_metrics(
        metric: Literal[
            "analyze_occupancy",
            "analyze_adr",
            "analyze_revpar",
            "analyze_channel_mix",
            "analyze_cancellation",
            "analyze_no_show",
            "analyze_deposit",
            "analyze_ar_aging",
            "analyze_ap_due",
            "analyze_budget_variance",
            "analyze_department_cost",
            "analyze_outlet_performance",
            "analyze_menu_profitability",
            "analyze_inventory_variance",
            "analyze_purchasing",
            "analyze_maintenance",
            "analyze_ooo_impact",
            "analyze_guest_complaints",
            "analyze_incidents",
            "analyze_posting_delay",
        ],
        start_date: str = "",
        end_date: str = "",
    ) -> dict[str, Any]:
        """Run read-only management analytics with formulas, data sources, and recommendations."""
        return storage.analyze_hotel_metrics(
            metric=metric, start_date=start_date, end_date=end_date
        )

    @mcp.tool(
        annotations=ToolAnnotations(
            title="PowerPro ERP Write Execution (2-Step Confirmation + Audit Log)",
            read_only_hint=False,
            destructive_hint=False,
            idempotent_hint=False,
            open_world_hint=False,
        )
    )
    def execute_erp_action(
        action_type: Literal[
            "create_support_ticket",
            "update_support_ticket",
            "assign_support_ticket",
            "create_it_change_request",
            "create_guest_request",
            "create_room_block",
            "add_reservation_note",
            "create_maintenance_work_order",
            "update_maintenance_work_order",
            "schedule_preventive_maintenance",
            "create_purchase_request",
            "submit_purchase_request",
            "create_purchase_order_draft",
            "create_inventory_transfer",
            "create_stock_adjustment_request",
            "create_journal_draft",
            "submit_journal_for_approval",
            "create_ar_invoice_draft",
            "create_ap_payment_proposal",
        ],
        entity_reference: str = "",
        details: str = "",
        amount: int = 0,
        quantity: int = 1,
        priority: Literal["low", "medium", "high"] = "medium",
        requesting_user: str = "frontdesk",
        confirm: bool = False,
    ) -> dict[str, Any]:
        """Execute a PowerPro ERP write/draft workflow with mandatory 2-step confirmation and audit logging.

        Step 1 (confirm=False): returns a preview + impact summary without writing to DB.
        Step 2 (confirm=True): commits the record and creates an `AUD-xxxx` audit log reference.
        """
        return storage.execute_erp_action(
            action_type=action_type,
            entity_reference=entity_reference,
            details=details,
            amount=amount,
            quantity=quantity,
            priority=priority,
            requesting_user=requesting_user,
            confirm=confirm,
        )

    # ==================================================================
    # 3. TOOLS — Firebird GDB Database Discovery & Query
    # ==================================================================
    @mcp.tool(
        annotations=ToolAnnotations(
            title="Firebird GDB — Discover Schema",
            read_only_hint=True,
            destructive_hint=False,
            idempotent_hint=True,
            open_world_hint=False,
        )
    )
    def firebird_discover(
        gdb_path: str,
    ) -> dict[str, Any]:
        """Pindai skema database Firebird (.gdb / .fb) dan menebak MCP tool apa saja yang dibutuhkan.

        Membaca struktur tabel, kolom, tipe data, dan estimasi baris dari file GDB.
        Hasil mencakup `discovered_tools` — daftar saran tool MCP yang bisa
        dikembangkan ke hotel-mcp berdasarkan skema yang ditemukan.
        """
        return discover_gdb_schema(gdb_path)

    @mcp.tool(
        annotations=ToolAnnotations(
            title="Firebird GDB — Run SQL Query",
            read_only_hint=True,
            destructive_hint=False,
            idempotent_hint=True,
            open_world_hint=False,
        )
    )
    def firebird_query(
        gdb_path: str,
        sql: str,
        params: str = "",
    ) -> dict[str, Any]:
        """Jalankan query SQL (hanya SELECT) terhadap file Firebird .gdb / .fb.

        Parameter `params` opsional sebagai JSON array untuk parameter query.
        Hanya diperbolehkan perintah SELECT untuk keamanan.
        """
        import json as _json

        parsed_params = None
        if params.strip():
            try:
                parsed_params = tuple(_json.loads(params))
            except Exception:
                return {
                    "ok": False,
                    "error": "Parameter `params` harus berupa JSON array (contoh: [\"101\", 2026-12-08]).",
                }

        return query_gdb(gdb_path, sql, parsed_params)

    @mcp.tool(
        annotations=ToolAnnotations(
            title="Firebird GDB — Infer MCP Tools",
            read_only_hint=True,
            destructive_hint=False,
            idempotent_hint=True,
            open_world_hint=False,
        )
    )
    def firebird_infer_tools(
        gdb_path: str,
    ) -> dict[str, Any]:
        """Analisis skema GDB dan kembalikan hanya daftar saran MCP tool yang diperlukan.

        Cocok digunakan untuk perencanaan pengembangan fitur baru ke hotel-mcp
        berdasarkan struktur database Firebird yang ada.
        """
        result = discover_gdb_schema(gdb_path)
        return {
            "ok": result.get("ok", False),
            "path": result.get("path"),
            "error": result.get("error"),
            "total_tables": result.get("total_tables", 0),
            "total_columns": result.get("total_columns", 0),
            "discovered_tools": result.get("discovered_tools", []),
        }

    # ==================================================================
    # 4. TOOLS — Pengaturan Database (FO / POS / BO / custom) + Pindai Skema
    # ==================================================================
    @mcp.tool(
        annotations=ToolAnnotations(
            title="List Configured Databases",
            read_only_hint=True,
            destructive_hint=False,
            idempotent_hint=True,
            open_world_hint=False,
        )
    )
    def list_databases() -> dict[str, Any]:
        """Daftar semua database yang terdaftar di pengaturan MCP.

        Default berisi database FO (Front Office), POS, dan BO (Back Office);
        user bisa menambah database custom lain via `add_database`.
        Setiap entri menyertakan status: file_exists, driver_ready, ukuran file.
        """
        dbs = _registry_list_databases()
        return {"ok": True, "count": len(dbs), "databases": dbs}

    @mcp.tool(
        annotations=ToolAnnotations(
            title="Add / Update Database Setting",
            read_only_hint=False,
            destructive_hint=False,
            idempotent_hint=True,
            open_world_hint=False,
        )
    )
    def add_database(
        name: str,
        path: str,
        db_type: str = "sqlite",
        label: str = "",
        user: str = "",
        password: str = "",
        overwrite: bool = False,
    ) -> dict[str, Any]:
        """Daftarkan database baru (custom) ke pengaturan MCP, atau update yang sudah ada.

        - `name`: id unik huruf kecil (contoh: "fo", "pos", "bo", "hr").
        - `db_type`: "sqlite" atau "firebird".
        - `path`: path file database (contoh: "./data/FO.gdb" atau "./data/hr.db").
        - `overwrite`: set true untuk mengubah entri yang sudah ada.
        Setelah terdaftar, gunakan `scan_database_schema` lalu `query_database`.
        """
        return {
            "ok": True,
            "database": _registry_add_database(
                name=name,
                db_type=db_type,
                path=path,
                label=label,
                user=user,
                password=password,
                overwrite=overwrite,
            ),
            "hint": "Gunakan scan_database_schema untuk membaca tabel, SP, trigger, dll.",
        }

    @mcp.tool(
        annotations=ToolAnnotations(
            title="Remove Database Setting",
            read_only_hint=False,
            destructive_hint=True,
            idempotent_hint=True,
            open_world_hint=False,
        )
    )
    def remove_database(name: str) -> dict[str, Any]:
        """Hapus satu database dari pengaturan MCP (file database TIDAK dihapus)."""
        return {"ok": True, **_registry_remove_database(name)}

    @mcp.tool(
        annotations=ToolAnnotations(
            title="Scan Database Schema (tables, SP, triggers, ...)",
            read_only_hint=True,
            destructive_hint=False,
            idempotent_hint=True,
            open_world_hint=False,
        )
    )
    def scan_database_schema(
        database: str,
        include_sources: bool = False,
    ) -> dict[str, Any]:
        """Pindai skema database terdaftar secara menyeluruh — peta data untuk model AI.

        Membaca: tabel, kolom (tipe/nullable/default), view, stored procedures
        (+ parameter), trigger, index, generator/sequence, exception, domain,
        foreign key, estimasi jumlah baris, plus `discovered_tools` (saran tool
        MCP untuk objek tersebut) dan `analytics_hints` (kolom uang/tanggal/status
        + tips agregasi).

        Gunakan hasil scan ini untuk BELAJAR merangkum data apa pun yang diminta
        user (revenue, transaksi, kamar terjual, statistik tamu, okupansi):
        cocokkan pertanyaan dengan tabel di `tables` + kolom di `analytics_hints`,
        lalu susun SQL agregat di `query_database`.

        - `database`: nama dari `list_databases` (mis. "fo", "pos", "bo").
        - `include_sources`: true = sertakan source/DDL prosedur & trigger.
        """
        return _scan_database_schema(database, include_sources=include_sources)

    @mcp.tool(
        annotations=ToolAnnotations(
            title="Describe One Table / View",
            read_only_hint=True,
            destructive_hint=False,
            idempotent_hint=True,
            open_world_hint=False,
        )
    )
    def describe_database_table(database: str, table: str) -> dict[str, Any]:
        """Detail satu tabel/view: kolom lengkap, index, trigger terkait, dan jumlah baris.

        Panggil ini sebelum menyusun WHERE / GROUP BY di `query_database` agar
        nama kolom dan tipe datanya tepat.
        """
        return _scan_describe_table(database, table)

    @mcp.tool(
        annotations=ToolAnnotations(
            title="Run Read-Only SQL Query on Database",
            read_only_hint=True,
            destructive_hint=False,
            idempotent_hint=True,
            open_world_hint=False,
        )
    )
    def query_database(
        database: str,
        sql: str,
        params: str = "",
        max_rows: int = 200,
    ) -> dict[str, Any]:
        """Jalankan SQL baca-saja (SELECT/WITH/PRAGMA/EXPLAIN) ke database terdaftar.

        Untuk merangkum data (revenue, transaksi, kamar terjual, statistik tamu),
        pakai agregasi — contoh:
          - Revenue bulanan:
            SELECT substr(paid_at, 1, 7) AS bulan, SUM(amount)
            FROM payments GROUP BY bulan ORDER BY bulan;
          - Jumlah kamar terjual per hari:
            SELECT check_in, COUNT(*) FROM bookings GROUP BY check_in;
          - Statistik tamu unik per status:
            SELECT status, COUNT(DISTINCT guest) FROM bookings GROUP BY status;
        Rentang tanggal: pakai WHERE + parameter `params` (JSON array),
        contoh: WHERE paid_at >= ? AND paid_at < ? dengan params
        ["2026-12-01", "2026-12-31"].

        - `database`: nama dari `list_databases`.
        - `sql`: satu perintah SELECT saja (menulis data ditolak).
        - `params`: opsional, JSON array untuk parameter query (contoh: ["101"]).
        - `max_rows`: batas baris hasil (maks 1000, default 200).
        """
        parsed_params: list[Any] | None = None
        if params.strip():
            try:
                parsed = json.loads(params)
                if not isinstance(parsed, list):
                    raise ValueError("params harus JSON array")
                parsed_params = parsed
            except Exception:
                return {
                    "ok": False,
                    "error": 'Parameter `params` harus berupa JSON array (contoh: ["101", 2026]).',
                }
        return _run_read_query(database, sql, parsed_params, max_rows=max_rows)

    # ==================================================================
    # 2. RESOURCES — Read-only context via URIs
    # ==================================================================
    @mcp.resource(
        "hotel://rooms",
        name="hotel_rooms",
        title="Hotel Rooms Catalog",
        description="JSON list of all hotel rooms, types, capacities, nightly rates, and housekeeping status.",
        mime_type="application/json",
    )
    def get_rooms_resource() -> str:
        rooms = [r.model_dump() for r in storage.list_rooms()]
        return json.dumps(rooms, indent=2, ensure_ascii=False)

    @mcp.resource(
        "hotel://policies",
        name="hotel_policies",
        title="Hotel Standard Policies",
        description="Check-in, check-out, cancellation, and housekeeping policies.",
        mime_type="text/markdown",
    )
    def get_policies_resource() -> str:
        return (
            "# Kebijakan Standar Hotel\n\n"
            "- **Check-in:** Mulai pukul 14:00 WIB (kamar harus berstatus `clean`).\n"
            "- **Check-out:** Maksimal pukul 12:00 WIB (otomatis menandai kamar `dirty`).\n"
            "- **Tarif Weekend:** Malam Jumat & Sabtu dikenakan surcharge +20% otomatis.\n"
            "- **Pajak Invoice:** PPN 11% dihitung dari total kamar + extra charges.\n"
            "- **Pembatalan:** Wajib konfirmasi tamu sebelum membatalkan kode booking.\n"
            "- **Anti Double-Booking:** Menggunakan interval `[check_in, check_out)` sehingga tamu baru boleh check-in di tanggal tamu sebelumnya check-out.\n"
        )

    @mcp.resource(
        "hotel://booking/{booking_code}",
        name="booking_detail",
        title="Single Booking Detail",
        description="Read JSON details for a specific booking_code.",
        mime_type="application/json",
    )
    def get_booking_resource(booking_code: str) -> str:
        booking = storage.get_booking(booking_code)
        return json.dumps(booking.model_dump(), indent=2, ensure_ascii=False)

    @mcp.resource(
        "hotel://invoice/{booking_code}",
        name="booking_invoice",
        title="Formatted Booking Invoice (Markdown)",
        description="Read a human-readable itemized invoice receipt for a booking_code.",
        mime_type="text/markdown",
    )
    def get_invoice_resource(booking_code: str) -> str:
        inv = storage.generate_invoice(booking_code)
        charge_lines = "\n".join(
            f"| {c.category} | {c.description} | {c.quantity} | Rp {c.unit_price:,} | Rp {c.subtotal:,} |"
            for c in inv.charges
        ) or "| - | Tidak ada biaya tambahan | - | - | Rp 0 |"
        return (
            f"# Invoice {inv.booking_code}\n\n"
            f"- **Tamu:** {inv.guest_name}\n"
            f"- **Kamar:** {inv.room_number} ({inv.room_type})\n"
            f"- **Menginap:** {inv.check_in} s/d {inv.check_out} ({inv.nights} malam)\n"
            f"- **Status:** {inv.status}\n\n"
            "## Rincian Tambahan\n"
            "| Kategori | Deskripsi | Qty | Harga Satuan | Subtotal |\n"
            "| --- | --- | --- | --- | --- |\n"
            f"{charge_lines}\n\n"
            "## Ringkasan Tagihan\n"
            f"- Subtotal Kamar: Rp {inv.room_subtotal:,}\n"
            f"- Subtotal Tambahan: Rp {inv.charges_subtotal:,}\n"
            f"- PPN ({int(inv.tax_rate * 100)}%): Rp {inv.tax_amount:,}\n"
            f"- **Grand Total: Rp {inv.grand_total:,}**\n"
            f"- Sudah Dibayar: Rp {inv.paid_total:,}\n"
            f"- **Sisa Tagihan ({inv.payment_status}): Rp {inv.balance_due:,}**\n"
        )

    @mcp.resource(
        "hotel://room-rack",
        name="hotel_room_rack",
        title="PowerFO Room Rack & 7-Day Density Chart",
        description="Live VC/VD/OC/OD/OO room rack status and 7-day occupancy chart.",
        mime_type="application/json",
    )
    def get_room_rack_resource() -> str:
        return json.dumps(storage.get_room_rack().model_dump(), indent=2, ensure_ascii=False)

    @mcp.resource(
        "hotel://night-audits",
        name="hotel_night_audits",
        title="PowerFO Night Audit History",
        description="Current business_date and historical Night Audit (End of Day) records.",
        mime_type="application/json",
    )
    def get_night_audits_resource() -> str:
        payload = {
            "business_date": storage.get_business_date(),
            "audits": [a.model_dump() for a in storage.list_night_audits()],
        }
        return json.dumps(payload, indent=2, ensure_ascii=False)

    @mcp.resource(
        "hotel://glossary",
        name="hotel_glossary",
        title="Hotel Operations Glossary (200 Terms)",
        description="Read-only hospitality glossary from hotel_mcp_dataset_1100.jsonl.",
        mime_type="application/json",
    )
    def get_glossary_resource() -> str:
        ds = load_dataset()
        return json.dumps(ds["glossary"], indent=2, ensure_ascii=False)

    @mcp.resource(
        "hotel://audit-logs",
        name="hotel_audit_logs",
        title="PowerPro ERP Write Audit Trail",
        description="Audit references (AUD-xxxx) recorded by confirmed ERP write actions.",
        mime_type="application/json",
    )
    def get_audit_logs_resource() -> str:
        return json.dumps(storage.list_erp_audit_logs(), indent=2, ensure_ascii=False)

    @mcp.resource(
        "db://list",
        name="database_list",
        title="Configured Databases (FO / POS / BO / custom)",
        description="JSON daftar database yang terdaftar di pengaturan MCP beserta status koneksi.",
        mime_type="application/json",
    )
    def get_database_list_resource() -> str:
        return json.dumps(_registry_list_databases(), indent=2, ensure_ascii=False)

    @mcp.resource(
        "db://{name}/schema",
        name="database_schema",
        title="Scanned Database Schema",
        description=(
            "Skema lengkap database terdaftar: tabel, kolom, view, stored procedure, "
            "trigger, index, generator, exception, domain."
        ),
        mime_type="application/json",
    )
    def get_database_schema_resource(name: str) -> str:
        return json.dumps(_scan_database_schema(name), indent=2, ensure_ascii=False)

    # ==================================================================
    # 3. PROMPTS — Reusable Front-Desk Prompt Template
    # ==================================================================
    @mcp.prompt(
        name="front_desk_briefing",
        title="Front Desk Shift Briefing",
        description="Generate a concise front-desk shift briefing from today's occupancy data.",
    )
    def front_desk_briefing(target_date: str | None = None) -> list[dict[str, str]]:
        report = storage.occupancy_report(target_date=target_date)
        return [
            {
                "role": "user",
                "content": (
                    f"Prepare a concise front-desk shift briefing for {report.date}.\n\n"
                    f"Occupancy: {report.occupied_or_reserved_rooms}/{report.total_rooms} rooms.\n"
                    f"Housekeeping: {report.clean_rooms} clean, {report.dirty_rooms} dirty, "
                    f"{report.maintenance_rooms} maintenance.\n"
                    f"Arrivals today: {len(report.arrivals_today)} | "
                    f"Departures today: {len(report.departures_today)}.\n\n"
                    f"Raw data:\n{json.dumps(report.model_dump(), indent=2, ensure_ascii=False)}\n\n"
                    "Summarize into: 1) Key Numbers, 2) Priority Check-ins/Outs, 3) Rooms Needing Housekeeping."
                ),
            }
        ]

    return mcp


# Module-level server instance for `mcp dev src/hotel_mcp/server.py`
mcp = create_server()


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the hotel-mcp server.")
    parser.add_argument(
        "--transport",
        choices=["stdio", "streamable-http"],
        default="stdio",
        help="MCP transport protocol (default: stdio)",
    )
    parser.add_argument(
        "--db-path",
        default=None,
        help="SQLite DB file path (default: ./data/hotel.db or HOTEL_MCP_DB_PATH)",
    )
    args = parser.parse_args()

    logger.info("Starting hotel-mcp server (transport=%s)", args.transport)
    server = create_server(db_path=args.db_path)
    server.run(transport=args.transport)


if __name__ == "__main__":
    main()
