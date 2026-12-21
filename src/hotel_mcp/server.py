"""hotel_mcp.server — Open-source Hotel Management (PMS) MCP Server.

Designed to be modular and easy to extend/refine later via Antigravity CLI.

Core capabilities:
1. Tools     -> Availability and PMS lookups, occupancy report, department queries
                (FO/HK/AR/AP/GL/POS/Inventory/Engineering/IT), glossary, troubleshoot,
                and analysis; only read-only tools are published.
2. Database  -> Daftar database per hotel, pindai skema (tabel, view, stored procedure,
                trigger, index, generator, ...), describe tabel, dan query SELECT.
3. Resources -> hotel://rooms, hotel://policies, hotel://booking/{booking_code},
                db://list, db://{name}/schema, db://{hotel}/{name}/schema, dll.
4. Prompts   -> front_desk_briefing, financial_controller_report,
                general_manager_report, owner_report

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
from mcp.server.mcpserver import Context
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
from hotel_mcp.db_registry import DEFAULT_HOTELS
from hotel_mcp.db_registry import add_database as _registry_add_database
from hotel_mcp.db_registry import list_databases as _registry_list_databases
from hotel_mcp.db_registry import remove_database as _registry_remove_database
from hotel_mcp.firebird_db import (
    discover_gdb_schema,
    query_gdb,
)
from hotel_mcp.fo_rooms import FoHousekeepingCode
from hotel_mcp.fo_rooms import update_fo_room_status as _update_fo_room_status
from hotel_mcp.reporting import get_occupancy_report as _get_occupancy_report
from hotel_mcp.reporting import get_revenue_report as _get_revenue_report
from hotel_mcp.reporting import refresh_reports as _refresh_reports
from hotel_mcp.schema_scan import describe_database_table as _scan_describe_table
from hotel_mcp.schema_scan import get_fo_business_date as _get_fo_business_date
from hotel_mcp.schema_scan import get_fo_room_list as _get_fo_room_list
from hotel_mcp.schema_scan import run_read_query as _run_read_query
from hotel_mcp.schema_scan import scan_database_schema as _scan_database_schema
from hotel_mcp.write_guard import (
    mcp_writes_enabled,
    require_admin_authorization,
    require_mcp_write_allowed,
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    stream=sys.stderr,
)
logger = logging.getLogger("hotel-mcp")


def _require_mcp_tool_write_allowed(tool_name: str, ctx: Context) -> None:
    require_mcp_write_allowed(tool_name)
    if ctx.headers is not None:
        require_admin_authorization(ctx.headers.get("authorization"))


def create_server(db_path: str | Path | None = None) -> MCPServer:
    """Create and configure the Hotel Management MCPServer instance."""
    storage = HotelStorage(db_path=db_path)

    mcp = MCPServer(
        name="hotel-mcp",
        title="Hotel Management (PMS) MCP Server",
        description="Read-only multi-hotel PMS and database MCP server.",
        version="0.1.0",
        instructions=(
            "You are a hotel reporting assistant with read-only access to configured "
            "hotels and databases (FO / POS / BO / custom). Select a hotel with "
            "list_hotels, then use its database names and pass the selected `hotel` "
            "when the same database name exists in multiple hotels. Supply both "
            "`database` and `hotel` to get_fo_business_date and list_fo_rooms. Workflow for "
            "external databases: list_hotels -> list_databases -> scan_database_schema -> "
            "describe_database_table -> query_database (SELECT only). All SQL tools accept "
            "one SELECT statement; do not attempt writes. MCP tools cannot change hotel data "
            "or database settings. Configure hotel connections only in the authenticated "
            "web console. Analytics/"
            "summary questions (revenue, transactions, rooms sold, guest statistics, "
            "occupancy): treat scan_database_schema output as your data map — its "
            "tables/columns plus `analytics_hints` (money/date/status columns) show "
            "exactly where each figure lives; then compose aggregate SQL in "
            "query_database (COUNT/SUM/AVG, GROUP BY date periods, date ranges via "
            "`params`) and present the numbers with units and the period covered. "
            "For any question about the selected hotel's FO database that refers to "
            "'today' or a relative date, call get_fo_business_date with that database and use "
            "its business_date (from FOSYSPARAM.FOSYSDATE) in query_database; do "
            "not substitute the computer date or the demo PMS business date. "
            "For live FO room lists, use list_fo_rooms (source FOROOM). "
            "When querying FO.FOLOSSFOUND, preserve STATUS and use the automatically "
            "provided STATUS_LABEL (O=Open, X=Cancel, D=Delivered). "
            "Never infer missing figures; state source tables and date periods for reported values. "
            "Report/summary questions (revenue, occupancy, arrivals/departures): call "
            "`get_revenue_report` / `get_occupancy_report` FIRST — they return "
            "pre-aggregated daily rows (auto-refreshed); use `refresh_reports` if "
            "the numbers look stale; fall back to scan/query only for raw ad-hoc "
            "data the reports do not cover."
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
        ctx: Context,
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
        if confirm:
            _require_mcp_tool_write_allowed("create_booking", ctx)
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
    def cancel_booking(
        ctx: Context,
        booking_code: str,
        confirm: bool = False,
    ) -> dict[str, object]:
        """Cancel a confirmed or checked-in booking using 2-step confirmation.

        Call with confirm=False first to review booking details, then confirm=True after user approval.
        """
        if confirm:
            _require_mcp_tool_write_allowed("cancel_booking", ctx)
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
        ctx: Context,
        booking_code: str,
        action: Literal["check_in", "check_out"],
    ) -> Booking:
        """Process guest check-in or check-out for a booking.

        - 'check_in': requires booking status 'confirmed' and room housekeeping_status 'clean'.
        - 'check_out': marks booking 'checked_out' and automatically sets room to 'dirty'.
        """
        _require_mcp_tool_write_allowed("update_stay_status", ctx)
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
        ctx: Context,
        room_number: str,
        housekeeping_status: HousekeepingStatus,
    ) -> Room:
        """Update a room's housekeeping status ('clean', 'dirty', or 'maintenance')."""
        _require_mcp_tool_write_allowed("update_room_housekeeping", ctx)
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
        ctx: Context,
        booking_code: str,
        description: str,
        unit_price: int,
        quantity: int = 1,
        category: ChargeCategory = "other",
    ) -> ChargeItem:
        """Add an extra charge (extra_bed, breakfast, laundry, minibar, late_checkout, other) to an active booking."""
        _require_mcp_tool_write_allowed("add_charge", ctx)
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
        ctx: Context,
        booking_code: str,
        amount: int,
        method: PaymentMethod = "transfer",
        note: str = "",
    ) -> PaymentRecord:
        """Record a down payment (DP) or settlement payment ('cash', 'transfer', 'qris', 'card') for a booking."""
        _require_mcp_tool_write_allowed("record_payment", ctx)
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
        ctx: Context,
        name: str,
        phone: str,
        tier: GuestTier = "regular",
        preferences: str = "",
    ) -> GuestProfile:
        """Save or update a guest's VIP tier ('regular', 'silver', 'gold') and room preferences keyed by phone."""
        _require_mcp_tool_write_allowed("upsert_guest_profile", ctx)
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
    def extend_stay(ctx: Context, booking_code: str, new_check_out: str) -> Booking:
        """Extend an active reservation/stay to a later check-out date after verifying no room conflict."""
        _require_mcp_tool_write_allowed("extend_stay", ctx)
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
    def mark_no_show(ctx: Context, booking_code: str) -> Booking:
        """Mark a confirmed booking as 'no_show' when the guest did not arrive."""
        _require_mcp_tool_write_allowed("mark_no_show", ctx)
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
        ctx: Context,
        room_number: str,
        description: str,
        request_type: RequestType = "guest_request",
        priority: RequestPriority = "medium",
        booking_code: str = "",
    ) -> GuestRequest:
        """Log a PowerFO Runner / Housekeeping / Maintenance / Lost & Found request for a room."""
        _require_mcp_tool_write_allowed("create_guest_request", ctx)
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
    def update_guest_request(
        ctx: Context,
        request_id: int,
        status: RequestStatus,
    ) -> GuestRequest:
        """Update a guest request / work order status ('open', 'in_progress', or 'done')."""
        _require_mcp_tool_write_allowed("update_guest_request", ctx)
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
        ctx: Context,
        mark_pending_arrivals_no_show: bool = False,
        notes: str = "",
    ) -> NightAuditRecord:
        """Execute PowerFO Night Audit (End of Day): snapshot revenue/ADR/RevPAR and advance business_date +1 day."""
        _require_mcp_tool_write_allowed("run_night_audit", ctx)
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
        ctx: Context,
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
        if confirm:
            _require_mcp_tool_write_allowed("execute_erp_action", ctx)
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

        Tiap entri dapat dikelompokkan berdasarkan nama hotel (Hotel A/B/C, dll.).
        Setiap entri menyertakan status: file_exists, driver_ready, ukuran file.
        """
        dbs = _registry_list_databases()
        return {"ok": True, "count": len(dbs), "databases": dbs}

    @mcp.tool(
        annotations=ToolAnnotations(
            title="List Hotels and Their Databases",
            read_only_hint=True,
            destructive_hint=False,
            idempotent_hint=True,
            open_world_hint=False,
        )
    )
    def list_hotels() -> dict[str, Any]:
        """Daftar hotel yang dikonfigurasi beserta nama database dan status koneksinya."""
        groups: dict[str, list[dict[str, Any]]] = {hotel: [] for hotel in DEFAULT_HOTELS}
        for db in _registry_list_databases():
            hotel = str(db.get("hotel") or "Belum dikelompokkan")
            groups.setdefault(hotel, []).append(
                {
                    "name": db["name"],
                    "label": db["label"],
                    "type": db["type"],
                    "status": db["status"],
                }
            )
        return {
            "ok": True,
            "count": len(groups),
            "hotels": [
                {"hotel": hotel, "databases": databases}
                for hotel, databases in sorted(groups.items(), key=lambda item: item[0].casefold())
            ],
        }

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
        ctx: Context,
        name: str,
        path: str,
        db_type: str = "sqlite",
        label: str = "",
        user: str = "",
        password: str = "",
        overwrite: bool = False,
        hotel: str = "",
    ) -> dict[str, Any]:
        """Daftarkan database baru (custom) ke pengaturan MCP, atau update yang sudah ada.

        - `name`: id unik huruf kecil (contoh: "fo", "pos", "bo", "hr").
        - `db_type`: "sqlite" atau "firebird".
        - `path`: path file database (contoh: "./data/FO.gdb" atau "./data/hr.db").
        - `overwrite`: set true untuk mengubah entri yang sudah ada.
        For HTTP requests, the admin bearer token is required. An empty password on overwrite
        preserves the configured password; passwords are never returned by this tool.
        Setelah terdaftar, gunakan `scan_database_schema` lalu `query_database`.
        """
        _require_mcp_tool_write_allowed("add_database", ctx)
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
                hotel=hotel,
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
    def remove_database(
        ctx: Context, name: str, hotel: str | None = None
    ) -> dict[str, Any]:
        """Hapus satu database dari pengaturan MCP (file database TIDAK dihapus).

        For HTTP requests, the admin bearer token is required.
        """
        _require_mcp_tool_write_allowed("remove_database", ctx)
        return {"ok": True, **_registry_remove_database(name, hotel)}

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
        hotel: str | None = None,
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
        - `hotel`: pilih hotel bila nama database dipakai bersama antarhotel.
        - `include_sources`: true = sertakan source/DDL prosedur & trigger.
        """
        return _scan_database_schema(
            database, include_sources=include_sources, hotel=hotel
        )

    @mcp.tool(
        annotations=ToolAnnotations(
            title="Describe One Table / View",
            read_only_hint=True,
            destructive_hint=False,
            idempotent_hint=True,
            open_world_hint=False,
        )
    )
    def describe_database_table(
        database: str, table: str, hotel: str | None = None
    ) -> dict[str, Any]:
        """Detail satu tabel/view: kolom lengkap, index, trigger terkait, dan jumlah baris.

        Panggil ini sebelum menyusun WHERE / GROUP BY di `query_database` agar
        nama kolom dan tipe datanya tepat.
        """
        return _scan_describe_table(database, table, hotel=hotel)

    @mcp.tool(
        annotations=ToolAnnotations(
            title="Get FO Business Date",
            read_only_hint=True,
            destructive_hint=False,
            idempotent_hint=True,
            open_world_hint=False,
        )
    )
    def get_fo_business_date(
        database: str = "fo", hotel: str | None = None
    ) -> dict[str, Any]:
        """Read the 'today' date from the selected FO database's FOSYSPARAM.FOSYSDATE."""
        return _get_fo_business_date(database, hotel=hotel)

    @mcp.tool(
        annotations=ToolAnnotations(
            title="List FO Rooms",
            read_only_hint=True,
            destructive_hint=False,
            idempotent_hint=True,
            open_world_hint=False,
        )
    )
    def list_fo_rooms(database: str = "fo", hotel: str | None = None) -> dict[str, Any]:
        """List room status and metadata from the selected FO database's FOROOM table."""
        return _get_fo_room_list(database, hotel=hotel)

    @mcp.tool(
        annotations=ToolAnnotations(
            title="Update FO Room Housekeeping Status",
            read_only_hint=False,
            destructive_hint=False,
            idempotent_hint=True,
            open_world_hint=False,
        )
    )
    def update_fo_room_status(
        ctx: Context,
        room_number: str,
        status_code: FoHousekeepingCode,
        confirm: bool = False,
        hotel: str | None = None,
    ) -> dict[str, Any]:
        """Preview an FO room status change; committing requires confirm=true and server allowlists."""
        if confirm:
            _require_mcp_tool_write_allowed("update_fo_room_status", ctx)
        return _update_fo_room_status(
            room_number=room_number,
            status_code=status_code,
            confirm=confirm,
            hotel=hotel,
        )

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
        hotel: str | None = None,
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
        Untuk query database FO yang memakai tanggal relatif seperti "hari ini",
        panggil `get_fo_business_date` terlebih dahulu dan gunakan `business_date`.
        Jika query menyebut FO.FOLOSSFOUND dan mengambil kolom STATUS, hasil juga
        menyertakan STATUS_LABEL (O=Open, X=Cancel, D=Delivered); kode STATUS tetap ada.

        - `database`: nama dari `list_databases`.
        - `hotel`: pilih hotel bila nama database dipakai bersama antarhotel.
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
        return _run_read_query(
            database, sql, parsed_params, max_rows=max_rows, hotel=hotel
        )

    # ==================================================================
    # 5. TOOLS — Laporan Teragregasi (report database)
    # ==================================================================
    @mcp.tool(
        annotations=ToolAnnotations(
            title="Get Daily Occupancy & Guest Report",
            read_only_hint=True,
            destructive_hint=False,
            idempotent_hint=True,
            open_world_hint=False,
        )
    )
    def get_occupancy_report(
        date_from: str = "",
        date_to: str = "",
        source: str = "",
    ) -> dict[str, Any]:
        """Laporan okupansi & pergerakan tamu HARIAN (sudah dirangkum — pakai ini dulu
        untuk pertanyaan occupancy, kamar terisi, tamu tiba/berangkat/menginap).

        - `date_from` / `date_to`: YYYY-MM-DD (kosongkan = semua data report).
        - `source`: "pms" atau nama database terdaftar (kosong = semua sumber).
        Mengembalikan per hari: total_rooms, occupied, occupancy_pct, arrivals,
        departures, in_house + `generated_at` dan `warnings`. Data otomatis
        di-refresh bila lebih lama dari TTL (default 15 menit).
        """
        return _get_occupancy_report(
            date_from=date_from, date_to=date_to, source=source
        )

    @mcp.tool(
        annotations=ToolAnnotations(
            title="Get Revenue Report (daily/weekly/monthly)",
            read_only_hint=True,
            destructive_hint=False,
            idempotent_hint=True,
            open_world_hint=False,
        )
    )
    def get_revenue_report(
        period: str = "monthly",
        date_from: str = "",
        date_to: str = "",
        source: str = "",
    ) -> dict[str, Any]:
        """Laporan pendapatan teragregasi (room + extra revenue) — pakai ini untuk
        pertanyaan revenue/pendapatan/pemasukan per hari, minggu, atau bulan.

        - `period`: "daily" | "weekly" | "monthly" (default monthly).
        - `date_from` / `date_to`: YYYY-MM-DD (kosongkan = semua data report).
        - `source`: "pms" atau nama database terdaftar (kosong = semua sumber).
        Mengembalikan rows + totals (satuan mata uang database sumber).
        """
        return _get_revenue_report(
            period=period, date_from=date_from, date_to=date_to, source=source
        )

    @mcp.tool(
        annotations=ToolAnnotations(
            title="Refresh Report Database",
            read_only_hint=False,
            destructive_hint=False,
            idempotent_hint=True,
            open_world_hint=False,
        )
    )
    def refresh_reports(sources: str = "auto") -> dict[str, Any]:
        """Bangun ulang report database dari sumber data (PMS + database terdaftar).

        - `sources`: "auto" (pms + semua database terdaftar), "pms", atau daftar
          nama dipisah koma (contoh: "pms,fo,bo").
        Kegagalan satu sumber dicatat di `warnings` tanpa menggagalkan sumber
        lain. Panggil ini bila angka laporan terasa basi atau setelah data baru masuk.
        """
        return _refresh_reports(sources=sources)

    # ==================================================================
    # 2. RESOURCES — Read-only context via URIs
    # ==================================================================
    @mcp.resource(
        "hotel://rooms",
        name="hotel_rooms",
        title="Hotel Rooms Catalog",
        description="JSON list of demo PMS rooms, types, capacities, nightly rates, and housekeeping status.",
        mime_type="application/json",
    )
    def get_rooms_resource() -> str:
        rooms = [r.model_dump() for r in storage.list_rooms()]
        return json.dumps(rooms, indent=2, ensure_ascii=False)

    @mcp.resource(
        "hotel://fo-rooms",
        name="fo_rooms",
        title="PowerFO Rooms Catalog",
        description="Live room list from FO.FOROOM, including front-office and housekeeping status codes.",
        mime_type="application/json",
    )
    def get_fo_rooms_resource() -> str:
        return json.dumps(_get_fo_room_list(), indent=2, ensure_ascii=False)

    @mcp.resource(
        "hotel://{hotel}/fo-rooms",
        name="hotel_fo_rooms",
        title="Hotel FO Rooms Catalog",
        description="Live FOROOM room list scoped to a hotel.",
        mime_type="application/json",
    )
    def get_scoped_fo_rooms_resource(hotel: str) -> str:
        return json.dumps(_get_fo_room_list(hotel=hotel), indent=2, ensure_ascii=False)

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

    @mcp.resource(
        "db://{hotel}/{name}/schema",
        name="hotel_database_schema",
        title="Hotel Database Schema",
        description="Skema database terdaftar yang dipilih berdasarkan hotel dan nama.",
        mime_type="application/json",
    )
    def get_scoped_database_schema_resource(hotel: str, name: str) -> str:
        return json.dumps(_scan_database_schema(name, hotel=hotel), indent=2, ensure_ascii=False)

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

    @mcp.prompt(
        name="financial_controller_report",
        title="Financial Controller Report",
        description="Review hotel financial data from the Financial Controller perspective.",
    )
    def financial_controller_report(
        hotel: str,
        database: str,
        period: str,
        data: str = "",
    ) -> list[dict[str, str]]:
        return [
            {
                "role": "user",
                "content": (
                    f"Prepare a Financial Controller report for {hotel}, database {database}, "
                    f"period {period}.\n"
                    "If supplied data is empty, retrieve only relevant facts through "
                    "list_hotels, scan_database_schema, describe_database_table, and SELECT-only "
                    "query_database. Do not invent missing figures.\n"
                    "Analyze revenue and posting reconciliation, cost and budget variances, "
                    "AR/AP aging, cash/payment patterns, unusual balances, and control exceptions. "
                    "Show formulas, totals, period, source tables/columns, assumptions, and "
                    "items requiring reconciliation. Separate verified results from caveats.\n\n"
                    f"Supplied data:\n{data or '(none; retrieve using read-only tools)'}"
                ),
            }
        ]

    @mcp.prompt(
        name="general_manager_report",
        title="General Manager Report",
        description="Review hotel performance and operational priorities from the GM perspective.",
    )
    def general_manager_report(
        hotel: str,
        database: str,
        period: str,
        data: str = "",
    ) -> list[dict[str, str]]:
        return [
            {
                "role": "user",
                "content": (
                    f"Prepare a General Manager operating report for {hotel}, database {database}, "
                    f"period {period}.\n"
                    "If supplied data is empty, retrieve relevant facts through read-only hotel "
                    "tools and SELECT-only database queries. Do not invent missing figures.\n"
                    "Lead with occupancy, ADR/RevPAR where available, revenue trend, arrivals and "
                    "departures, housekeeping/service exceptions, maintenance or guest issues, and "
                    "cross-department risks. End with a short prioritized action list, owner, and "
                    "decision needed; distinguish fact from recommendation.\n\n"
                    f"Supplied data:\n{data or '(none; retrieve using read-only tools)'}"
                ),
            }
        ]

    @mcp.prompt(
        name="owner_report",
        title="Hotel Owner Report",
        description="Summarize hotel performance, returns, and material risks for an owner.",
    )
    def owner_report(
        hotel: str,
        database: str,
        period: str,
        data: str = "",
    ) -> list[dict[str, str]]:
        return [
            {
                "role": "user",
                "content": (
                    f"Prepare an owner-level performance report for {hotel}, database {database}, "
                    f"period {period}.\n"
                    "If supplied data is empty, retrieve only relevant facts with read-only tools "
                    "and SELECT-only queries. Do not invent missing figures.\n"
                    "Prioritize financial performance, cash/receivables exposure, occupancy, "
                    "ADR/RevPAR and trend, material operating risks, and decisions requiring "
                    "ownership. Keep operational detail brief, compare periods only when data "
                    "supports it, and label assumptions and missing data clearly.\n\n"
                    f"Supplied data:\n{data or '(none; retrieve using read-only tools)'}"
                ),
            }
        ]

    # Fail-closed: sembunyikan tool tulis dari MCP kecuali diaktifkan eksplisit
    # (HOTEL_MCP_WRITES_ENABLED=true + allowlist di HOTEL_MCP_ALLOWED_WRITE_TOOLS).
    if not mcp_writes_enabled():
        for tool_name in (
            "create_booking",
            "cancel_booking",
            "update_stay_status",
            "update_room_housekeeping",
            "add_charge",
            "record_payment",
            "upsert_guest_profile",
            "extend_stay",
            "mark_no_show",
            "create_guest_request",
            "update_guest_request",
            "run_night_audit",
            "execute_erp_action",
            "add_database",
            "remove_database",
            "update_fo_room_status",
        ):
            mcp.remove_tool(tool_name)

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
