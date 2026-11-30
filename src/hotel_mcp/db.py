"""SQLite persistence & core hotel business logic for hotel-mcp.

Key design guarantees:
- Zero external database required (built-in Python sqlite3).
- Atomic double-booking prevention using `BEGIN IMMEDIATE` transactions.
- Half-open interval overlap check: [check_in, check_out)
  so a guest checking out on 2026-12-05 does not block a new guest
  checking in on 2026-12-05.
"""

from __future__ import annotations

import os
import sqlite3
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel

from hotel_mcp.powerpro_erp import (
    ensure_erp_schema_and_seed,
    execute_erp_write,
    list_erp_audit_logs,
    query_analysis,
    query_ap,
    query_ar,
    query_engineering,
    query_fo_operations,
    query_gl_finance,
    query_hk_operations,
    query_inventory,
    query_it_admin,
    query_pos,
    query_troubleshooting,
)

DEFAULT_DB_PATH = Path.cwd() / "data" / "hotel.db"
WEEKEND_SURCHARGE_RATE = 0.20  # +20% for Friday (4) and Saturday (5) nights
TAX_RATE = 0.11  # 11% VAT / PPN

RoomType = Literal["Standard", "Deluxe", "Suite"]
HousekeepingStatus = Literal["clean", "dirty", "maintenance"]
RoomRackCode = Literal["VC", "VD", "OC", "OD", "OO"]
BookingStatus = Literal["confirmed", "checked_in", "checked_out", "cancelled", "no_show"]
BookingSource = Literal["walk_in", "direct", "ota", "corporate"]
GuaranteeType = Literal["tentative", "guaranteed"]
ChargeCategory = Literal["extra_bed", "breakfast", "laundry", "minibar", "late_checkout", "other"]
PaymentMethod = Literal["cash", "transfer", "qris", "card"]
PaymentStatus = Literal["unpaid", "partial", "paid", "overpaid"]
GuestTier = Literal["regular", "silver", "gold"]
RequestType = Literal["housekeeping", "maintenance", "guest_request", "lost_found"]
RequestPriority = Literal["low", "medium", "high"]
RequestStatus = Literal["open", "in_progress", "done"]


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def parse_iso_date(value: str) -> date:
    try:
        return date.fromisoformat(value.strip())
    except ValueError as exc:
        raise ValueError(f"Invalid date '{value}'. Expected YYYY-MM-DD.") from exc


def validate_date_range(check_in: str, check_out: str) -> tuple[date, date, int]:
    d_in = parse_iso_date(check_in)
    d_out = parse_iso_date(check_out)
    nights = (d_out - d_in).days
    if nights <= 0:
        raise ValueError("check_out must be strictly after check_in (at least 1 night).")
    return d_in, d_out, nights


def calculate_stay_pricing(rate_per_night: int, d_in: date, d_out: date) -> dict[str, int]:
    """Calculate room stay total with +20% surcharge on Friday & Saturday nights."""
    nights = (d_out - d_in).days
    weekend_nights = 0
    for offset in range(nights):
        night_date = d_in + timedelta(days=offset)
        if night_date.weekday() in (4, 5):  # Friday=4, Saturday=5
            weekend_nights += 1
    weekday_nights = nights - weekend_nights
    base_room_total = rate_per_night * nights
    weekend_surcharge = round(rate_per_night * WEEKEND_SURCHARGE_RATE) * weekend_nights
    return {
        "nights": nights,
        "weekday_nights": weekday_nights,
        "weekend_nights": weekend_nights,
        "base_room_total": base_room_total,
        "weekend_surcharge": weekend_surcharge,
        "room_total": base_room_total + weekend_surcharge,
    }


class Room(BaseModel):
    room_number: str
    room_type: RoomType
    capacity: int
    rate_per_night: int
    housekeeping_status: HousekeepingStatus


class AvailableRoom(Room):
    nights: int
    weekday_nights: int
    weekend_nights: int
    weekend_surcharge: int
    estimated_total: int


class Booking(BaseModel):
    booking_code: str
    room_number: str
    guest_name: str
    guest_phone: str
    check_in: str
    check_out: str
    guests_count: int
    total_price: int
    status: BookingStatus
    source: BookingSource = "direct"
    guarantee_type: GuaranteeType = "guaranteed"
    notes: str
    created_at: str


class BookingPreview(BaseModel):
    requires_confirmation: bool = True
    room_number: str
    room_type: RoomType
    guest_name: str
    check_in: str
    check_out: str
    nights: int
    weekday_nights: int
    weekend_nights: int
    guests_count: int
    rate_per_night: int
    weekend_surcharge: int
    estimated_total: int
    source: BookingSource = "direct"
    guarantee_type: GuaranteeType = "guaranteed"
    message: str


class ChargeItem(BaseModel):
    id: int
    booking_code: str
    category: ChargeCategory
    description: str
    quantity: int
    unit_price: int
    subtotal: int
    created_at: str


class PaymentRecord(BaseModel):
    id: int
    booking_code: str
    amount: int
    method: PaymentMethod
    note: str
    paid_at: str


class GuestProfile(BaseModel):
    id: int
    name: str
    phone: str
    tier: GuestTier
    preferences: str
    created_at: str


class GuestHistory(BaseModel):
    query: str
    profiles: list[GuestProfile]
    bookings: list[Booking]
    total_bookings: int
    total_room_spend: int


class Invoice(BaseModel):
    booking_code: str
    guest_name: str
    room_number: str
    room_type: RoomType
    check_in: str
    check_out: str
    nights: int
    status: BookingStatus
    room_subtotal: int
    charges: list[ChargeItem]
    charges_subtotal: int
    tax_rate: float
    tax_amount: int
    grand_total: int
    payments: list[PaymentRecord]
    paid_total: int
    balance_due: int
    payment_status: PaymentStatus


class OccupancyReport(BaseModel):
    date: str
    total_rooms: int
    occupied_or_reserved_rooms: int
    available_rooms: int
    clean_rooms: int
    dirty_rooms: int
    maintenance_rooms: int
    arrivals_today: list[Booking]
    departures_today: list[Booking]
    active_stays: list[Booking]


class RoomRackItem(Room):
    rack_code: RoomRackCode
    occupied: bool
    active_booking_code: str | None = None
    active_guest_name: str | None = None
    active_check_out: str | None = None
    active_status: BookingStatus | None = None


class DensityCell(BaseModel):
    date: str
    booking_code: str | None = None
    guest_name: str | None = None
    status: BookingStatus | None = None


class RoomDensityRow(BaseModel):
    room_number: str
    room_type: RoomType
    rack_code: RoomRackCode
    cells: list[DensityCell]


class RoomRackSnapshot(BaseModel):
    business_date: str
    dates: list[str]
    counts: dict[str, int]
    rooms: list[RoomRackItem]
    density_chart: list[RoomDensityRow]


class GuestRequest(BaseModel):
    id: int
    room_number: str
    booking_code: str
    request_type: RequestType
    description: str
    priority: RequestPriority
    status: RequestStatus
    created_at: str
    resolved_at: str


class NightAuditRecord(BaseModel):
    id: int
    audit_date: str
    total_rooms: int
    occupied_rooms: int
    occupancy_pct: float
    room_revenue: int
    charges_revenue: int
    payments_collected: int
    adr: int
    revpar: int
    no_shows_marked: int
    notes: str
    closed_at: str


SEED_ROOMS: list[tuple[str, str, int, int, str]] = [
    ("101", "Standard", 2, 450_000, "clean"),
    ("102", "Standard", 2, 450_000, "clean"),
    ("201", "Deluxe", 3, 750_000, "clean"),
    ("202", "Deluxe", 3, 750_000, "clean"),
    ("301", "Suite", 4, 1_350_000, "clean"),
    ("302", "Suite", 4, 1_350_000, "clean"),
]


class HotelStorage:
    """Thread-safe / process-safe SQLite storage for hotel PMS."""

    def __init__(self, db_path: str | Path | None = None) -> None:
        env_db = os.environ.get("HOTEL_MCP_DB_PATH")
        self.db_path = Path(db_path or env_db or DEFAULT_DB_PATH).expanduser().resolve()
        self._initialized = False

    def _connect(self) -> sqlite3.Connection:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(self.db_path, timeout=10.0, isolation_level=None)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        return conn

    def ensure_initialized(self) -> None:
        if self._initialized and self.db_path.exists():
            return
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS rooms (
                    room_number TEXT PRIMARY KEY,
                    room_type TEXT NOT NULL,
                    capacity INTEGER NOT NULL,
                    rate_per_night INTEGER NOT NULL,
                    housekeeping_status TEXT NOT NULL DEFAULT 'clean'
                );
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS bookings (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    booking_code TEXT UNIQUE NOT NULL,
                    room_number TEXT NOT NULL REFERENCES rooms(room_number),
                    guest_name TEXT NOT NULL,
                    guest_phone TEXT NOT NULL DEFAULT '',
                    check_in TEXT NOT NULL,
                    check_out TEXT NOT NULL,
                    guests_count INTEGER NOT NULL,
                    total_price INTEGER NOT NULL,
                    status TEXT NOT NULL,
                    source TEXT NOT NULL DEFAULT 'direct',
                    guarantee_type TEXT NOT NULL DEFAULT 'guaranteed',
                    notes TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL
                );
                """
            )
            # Migrate existing DBs if missing new PowerFO columns
            booking_cols = {
                r["name"] for r in conn.execute("PRAGMA table_info(bookings)").fetchall()
            }
            if "source" not in booking_cols:
                conn.execute(
                    "ALTER TABLE bookings ADD COLUMN source TEXT NOT NULL DEFAULT 'direct';"
                )
            if "guarantee_type" not in booking_cols:
                conn.execute(
                    "ALTER TABLE bookings ADD COLUMN guarantee_type TEXT NOT NULL DEFAULT 'guaranteed';"
                )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS hotel_settings (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );
                """
            )
            conn.execute(
                """
                INSERT OR IGNORE INTO hotel_settings (key, value)
                VALUES ('business_date', ?)
                """,
                (date.today().isoformat(),),
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS guest_requests (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    room_number TEXT NOT NULL REFERENCES rooms(room_number),
                    booking_code TEXT NOT NULL DEFAULT '',
                    request_type TEXT NOT NULL DEFAULT 'guest_request',
                    description TEXT NOT NULL,
                    priority TEXT NOT NULL DEFAULT 'medium',
                    status TEXT NOT NULL DEFAULT 'open',
                    created_at TEXT NOT NULL,
                    resolved_at TEXT NOT NULL DEFAULT ''
                );
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS night_audits (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    audit_date TEXT UNIQUE NOT NULL,
                    total_rooms INTEGER NOT NULL,
                    occupied_rooms INTEGER NOT NULL,
                    occupancy_pct REAL NOT NULL,
                    room_revenue INTEGER NOT NULL,
                    charges_revenue INTEGER NOT NULL,
                    payments_collected INTEGER NOT NULL,
                    adr INTEGER NOT NULL,
                    revpar INTEGER NOT NULL,
                    no_shows_marked INTEGER NOT NULL DEFAULT 0,
                    notes TEXT NOT NULL DEFAULT '',
                    closed_at TEXT NOT NULL
                );
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS charges (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    booking_code TEXT NOT NULL REFERENCES bookings(booking_code),
                    category TEXT NOT NULL DEFAULT 'other',
                    description TEXT NOT NULL,
                    quantity INTEGER NOT NULL,
                    unit_price INTEGER NOT NULL,
                    subtotal INTEGER NOT NULL,
                    created_at TEXT NOT NULL
                );
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS payments (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    booking_code TEXT NOT NULL REFERENCES bookings(booking_code),
                    amount INTEGER NOT NULL,
                    method TEXT NOT NULL DEFAULT 'transfer',
                    note TEXT NOT NULL DEFAULT '',
                    paid_at TEXT NOT NULL
                );
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS guests (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL,
                    phone TEXT UNIQUE NOT NULL,
                    tier TEXT NOT NULL DEFAULT 'regular',
                    preferences TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL
                );
                """
            )
            count = conn.execute("SELECT COUNT(*) FROM rooms").fetchone()[0]
            if count == 0:
                conn.executemany(
                    """
                    INSERT INTO rooms (room_number, room_type, capacity, rate_per_night, housekeeping_status)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    SEED_ROOMS,
                )
            bdate_row = conn.execute(
                "SELECT value FROM hotel_settings WHERE key = 'business_date'"
            ).fetchone()
            bdate_val = bdate_row["value"] if bdate_row else date.today().isoformat()
            ensure_erp_schema_and_seed(conn, bdate_val)
        self._initialized = True

    @staticmethod
    def _row_to_room(row: sqlite3.Row) -> Room:
        return Room(
            room_number=row["room_number"],
            room_type=row["room_type"],
            capacity=row["capacity"],
            rate_per_night=row["rate_per_night"],
            housekeeping_status=row["housekeeping_status"],
        )

    @staticmethod
    def _row_to_booking(row: sqlite3.Row) -> Booking:
        return Booking(
            booking_code=row["booking_code"],
            room_number=row["room_number"],
            guest_name=row["guest_name"],
            guest_phone=row["guest_phone"],
            check_in=row["check_in"],
            check_out=row["check_out"],
            guests_count=row["guests_count"],
            total_price=row["total_price"],
            status=row["status"],
            source=row["source"] if "source" in row.keys() else "direct",
            guarantee_type=row["guarantee_type"] if "guarantee_type" in row.keys() else "guaranteed",
            notes=row["notes"],
            created_at=row["created_at"],
        )

    # ------------------------------------------------------------------
    # Rooms & Availability
    # ------------------------------------------------------------------
    def list_rooms(self) -> list[Room]:
        self.ensure_initialized()
        with self._connect() as conn:
            rows = conn.execute("SELECT * FROM rooms ORDER BY room_number").fetchall()
            return [self._row_to_room(r) for r in rows]

    def check_availability(
        self,
        check_in: str,
        check_out: str,
        guests: int = 1,
        room_type: RoomType | None = None,
    ) -> list[AvailableRoom]:
        if guests < 1:
            raise ValueError("guests must be at least 1.")
        d_in, d_out, nights = validate_date_range(check_in, check_out)
        self.ensure_initialized()

        query = """
            SELECT r.*
            FROM rooms r
            WHERE r.capacity >= ?
              AND r.housekeeping_status != 'maintenance'
              AND NOT EXISTS (
                  SELECT 1 FROM bookings b
                  WHERE b.room_number = r.room_number
                    AND b.status IN ('confirmed', 'checked_in')
                    AND b.check_in < ?
                    AND b.check_out > ?
              )
        """
        params: list[object] = [guests, d_out.isoformat(), d_in.isoformat()]
        if room_type is not None:
            query += " AND r.room_type = ?"
            params.append(room_type)
        query += " ORDER BY r.rate_per_night ASC, r.room_number ASC"

        with self._connect() as conn:
            rows = conn.execute(query, params).fetchall()
            results: list[AvailableRoom] = []
            for r in rows:
                pricing = calculate_stay_pricing(r["rate_per_night"], d_in, d_out)
                results.append(
                    AvailableRoom(
                        **self._row_to_room(r).model_dump(),
                        nights=pricing["nights"],
                        weekday_nights=pricing["weekday_nights"],
                        weekend_nights=pricing["weekend_nights"],
                        weekend_surcharge=pricing["weekend_surcharge"],
                        estimated_total=pricing["room_total"],
                    )
                )
            return results

    def update_room_housekeeping(
        self, room_number: str, housekeeping_status: HousekeepingStatus
    ) -> Room:
        self.ensure_initialized()
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute(
                "SELECT * FROM rooms WHERE room_number = ?", (room_number.strip(),)
            ).fetchone()
            if row is None:
                conn.execute("ROLLBACK")
                raise FileNotFoundError(f"Room '{room_number}' not found.")
            conn.execute(
                "UPDATE rooms SET housekeeping_status = ? WHERE room_number = ?",
                (housekeeping_status, room_number.strip()),
            )
            conn.execute(
                """
                INSERT INTO room_status_logs (room_number, old_status, new_status, changed_by, reason, changed_at)
                VALUES (?, ?, ?, 'FrontDesk/HK', 'Status updated', ?)
                """,
                (room_number.strip(), row["housekeeping_status"], housekeeping_status, utc_now_iso()),
            )
            updated = conn.execute(
                "SELECT * FROM rooms WHERE room_number = ?", (room_number.strip(),)
            ).fetchone()
            conn.execute("COMMIT")
            return self._row_to_room(updated)

    # ------------------------------------------------------------------
    # Bookings (2-Step Safe Creation & Cancellation + Atomic Locking)
    # ------------------------------------------------------------------
    def create_booking(
        self,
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
        clean_room = room_number.strip()
        clean_name = guest_name.strip()
        if not clean_name:
            raise ValueError("guest_name cannot be empty.")
        if guests < 1:
            raise ValueError("guests must be at least 1.")
        if custom_rate_per_night is not None and custom_rate_per_night <= 0:
            raise ValueError("custom_rate_per_night must be positive.")
        d_in, d_out, nights = validate_date_range(check_in, check_out)
        self.ensure_initialized()

        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            try:
                room_row = conn.execute(
                    "SELECT * FROM rooms WHERE room_number = ?", (clean_room,)
                ).fetchone()
                if room_row is None:
                    raise FileNotFoundError(f"Room '{clean_room}' not found.")
                room = self._row_to_room(room_row)

                if room.housekeeping_status == "maintenance":
                    raise ValueError(f"Room {clean_room} is under maintenance.")
                if guests > room.capacity:
                    raise ValueError(
                        f"Room {clean_room} ({room.room_type}) max capacity is {room.capacity} guests."
                    )

                overlap = conn.execute(
                    """
                    SELECT booking_code, check_in, check_out
                    FROM bookings
                    WHERE room_number = ?
                      AND status IN ('confirmed', 'checked_in')
                      AND check_in < ?
                      AND check_out > ?
                    LIMIT 1
                    """,
                    (clean_room, d_out.isoformat(), d_in.isoformat()),
                ).fetchone()
                if overlap is not None:
                    raise ValueError(
                        f"Room {clean_room} is already booked ({overlap['booking_code']}: "
                        f"{overlap['check_in']} to {overlap['check_out']})."
                    )

                if custom_rate_per_night is not None:
                    effective_rate = custom_rate_per_night
                    pricing = {
                        "nights": nights,
                        "weekday_nights": nights,
                        "weekend_nights": 0,
                        "base_subtotal": effective_rate * nights,
                        "weekend_surcharge": 0,
                        "room_total": effective_rate * nights,
                    }
                else:
                    effective_rate = room.rate_per_night
                    pricing = calculate_stay_pricing(effective_rate, d_in, d_out)
                total_price = pricing["room_total"]
                if not confirm:
                    conn.execute("ROLLBACK")
                    return BookingPreview(
                        room_number=room.room_number,
                        room_type=room.room_type,
                        guest_name=clean_name,
                        check_in=d_in.isoformat(),
                        check_out=d_out.isoformat(),
                        nights=pricing["nights"],
                        weekday_nights=pricing["weekday_nights"],
                        weekend_nights=pricing["weekend_nights"],
                        guests_count=guests,
                        rate_per_night=effective_rate,
                        weekend_surcharge=pricing["weekend_surcharge"],
                        estimated_total=total_price,
                        source=source,
                        guarantee_type=guarantee_type,
                        message=(
                            f"Preview ready: Room {room.room_number} ({room.room_type}) for "
                            f"{clean_name}, {pricing['nights']} night(s) "
                            f"(weekend surcharge Rp {pricing['weekend_surcharge']:,}), "
                            f"total Rp {total_price:,}. "
                            "Ask user to confirm, then call create_booking again with confirm=True."
                        ),
                    )

                next_num = (
                    conn.execute("SELECT COALESCE(MAX(id), 0) + 1001 FROM bookings").fetchone()[0]
                )
                booking_code = f"HTL-{next_num}"
                now_iso = utc_now_iso()
                conn.execute(
                    """
                    INSERT INTO bookings (
                        booking_code, room_number, guest_name, guest_phone,
                        check_in, check_out, guests_count, total_price,
                        status, source, guarantee_type, notes, created_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'confirmed', ?, ?, ?, ?)
                    """,
                    (
                        booking_code,
                        clean_room,
                        clean_name,
                        guest_phone.strip(),
                        d_in.isoformat(),
                        d_out.isoformat(),
                        guests,
                        total_price,
                        source,
                        guarantee_type,
                        notes.strip(),
                        now_iso,
                    ),
                )
                created = conn.execute(
                    "SELECT * FROM bookings WHERE booking_code = ?", (booking_code,)
                ).fetchone()
                conn.execute("COMMIT")
                return self._row_to_booking(created)
            except Exception:
                if conn.in_transaction:
                    conn.execute("ROLLBACK")
                raise

    def get_booking(self, booking_code: str) -> Booking:
        self.ensure_initialized()
        code = booking_code.strip().upper()
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM bookings WHERE booking_code = ?", (code,)
            ).fetchone()
            if row is None:
                raise FileNotFoundError(f"Booking '{code}' not found.")
            return self._row_to_booking(row)

    def list_bookings(
        self,
        status: Literal["all", "confirmed", "checked_in", "checked_out", "cancelled", "no_show"] = "all",
        active_on_date: str | None = None,
    ) -> list[Booking]:
        self.ensure_initialized()
        query = "SELECT * FROM bookings WHERE 1=1"
        params: list[object] = []

        if status != "all":
            query += " AND status = ?"
            params.append(status)
        if active_on_date is not None:
            d = parse_iso_date(active_on_date).isoformat()
            query += " AND check_in <= ? AND check_out > ?"
            params.extend([d, d])

        query += " ORDER BY check_in ASC, id ASC"
        with self._connect() as conn:
            rows = conn.execute(query, params).fetchall()
            return [self._row_to_booking(r) for r in rows]

    def cancel_booking(self, booking_code: str, confirm: bool = False) -> dict[str, object]:
        self.ensure_initialized()
        code = booking_code.strip().upper()
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute(
                "SELECT * FROM bookings WHERE booking_code = ?", (code,)
            ).fetchone()
            if row is None:
                conn.execute("ROLLBACK")
                raise FileNotFoundError(f"Booking '{code}' not found.")
            booking = self._row_to_booking(row)

            if booking.status in ("cancelled", "checked_out"):
                conn.execute("ROLLBACK")
                raise ValueError(f"Booking {code} is already '{booking.status}'.")

            if not confirm:
                conn.execute("ROLLBACK")
                return {
                    "requires_confirmation": True,
                    "booking_code": booking.booking_code,
                    "guest_name": booking.guest_name,
                    "room_number": booking.room_number,
                    "check_in": booking.check_in,
                    "check_out": booking.check_out,
                    "message": (
                        f"Confirm cancellation for {booking.booking_code} "
                        f"(Room {booking.room_number}, {booking.guest_name}) by calling cancel_booking with confirm=True."
                    ),
                }

            conn.execute(
                "UPDATE bookings SET status = 'cancelled' WHERE booking_code = ?", (code,)
            )
            conn.execute("COMMIT")
            return {
                "requires_confirmation": False,
                "booking_code": booking.booking_code,
                "status": "cancelled",
                "room_number": booking.room_number,
            }

    def update_stay_status(
        self, booking_code: str, action: Literal["check_in", "check_out"]
    ) -> Booking:
        self.ensure_initialized()
        code = booking_code.strip().upper()
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            try:
                row = conn.execute(
                    "SELECT * FROM bookings WHERE booking_code = ?", (code,)
                ).fetchone()
                if row is None:
                    raise FileNotFoundError(f"Booking '{code}' not found.")
                booking = self._row_to_booking(row)

                if action == "check_in":
                    if booking.status != "confirmed":
                        raise ValueError(
                            f"Cannot check in booking {code} with status '{booking.status}'."
                        )
                    room_row = conn.execute(
                        "SELECT housekeeping_status FROM rooms WHERE room_number = ?",
                        (booking.room_number,),
                    ).fetchone()
                    if room_row and room_row["housekeeping_status"] != "clean":
                        raise ValueError(
                            f"Room {booking.room_number} is '{room_row['housekeeping_status']}'. "
                            "Mark room clean before check-in."
                        )
                    conn.execute(
                        "UPDATE bookings SET status = 'checked_in' WHERE booking_code = ?",
                        (code,),
                    )
                else:
                    if booking.status != "checked_in":
                        raise ValueError(
                            f"Cannot check out booking {code} with status '{booking.status}'."
                        )
                    conn.execute(
                        "UPDATE bookings SET status = 'checked_out' WHERE booking_code = ?",
                        (code,),
                    )
                    conn.execute(
                        "UPDATE rooms SET housekeeping_status = 'dirty' WHERE room_number = ?",
                        (booking.room_number,),
                    )

                updated = conn.execute(
                    "SELECT * FROM bookings WHERE booking_code = ?", (code,)
                ).fetchone()
                conn.execute("COMMIT")
                return self._row_to_booking(updated)
            except Exception:
                if conn.in_transaction:
                    conn.execute("ROLLBACK")
                raise

    def occupancy_report(self, target_date: str | None = None) -> OccupancyReport:
        self.ensure_initialized()
        day = (
            parse_iso_date(target_date).isoformat()
            if target_date
            else date.today().isoformat()
        )
        rooms = self.list_rooms()
        with self._connect() as conn:
            arrivals = [
                self._row_to_booking(r)
                for r in conn.execute(
                    """
                    SELECT * FROM bookings
                    WHERE check_in = ? AND status IN ('confirmed', 'checked_in')
                    ORDER BY room_number
                    """,
                    (day,),
                ).fetchall()
            ]
            departures = [
                self._row_to_booking(r)
                for r in conn.execute(
                    """
                    SELECT * FROM bookings
                    WHERE check_out = ? AND status IN ('checked_in', 'checked_out')
                    ORDER BY room_number
                    """,
                    (day,),
                ).fetchall()
            ]
            active = [
                self._row_to_booking(r)
                for r in conn.execute(
                    """
                    SELECT * FROM bookings
                    WHERE check_in <= ? AND check_out > ?
                      AND status IN ('confirmed', 'checked_in')
                    ORDER BY room_number
                    """,
                    (day, day),
                ).fetchall()
            ]

        occupied_rooms = {b.room_number for b in active}
        return OccupancyReport(
            date=day,
            total_rooms=len(rooms),
            occupied_or_reserved_rooms=len(occupied_rooms),
            available_rooms=len(rooms) - len(occupied_rooms),
            clean_rooms=sum(1 for r in rooms if r.housekeeping_status == "clean"),
            dirty_rooms=sum(1 for r in rooms if r.housekeeping_status == "dirty"),
            maintenance_rooms=sum(1 for r in rooms if r.housekeeping_status == "maintenance"),
            arrivals_today=arrivals,
            departures_today=departures,
            active_stays=active,
        )

    # ------------------------------------------------------------------
    # Billing & Extra Charges
    # ------------------------------------------------------------------
    def add_charge(
        self,
        booking_code: str,
        description: str,
        unit_price: int,
        quantity: int = 1,
        category: ChargeCategory = "other",
    ) -> ChargeItem:
        clean_desc = description.strip()
        if not clean_desc:
            raise ValueError("description cannot be empty.")
        if quantity < 1:
            raise ValueError("quantity must be at least 1.")
        if unit_price < 0:
            raise ValueError("unit_price cannot be negative.")

        self.ensure_initialized()
        code = booking_code.strip().upper()
        subtotal = unit_price * quantity
        now_iso = utc_now_iso()

        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            try:
                row = conn.execute(
                    "SELECT status FROM bookings WHERE booking_code = ?", (code,)
                ).fetchone()
                if row is None:
                    raise FileNotFoundError(f"Booking '{code}' not found.")
                if row["status"] not in ("confirmed", "checked_in"):
                    raise ValueError(
                        f"Cannot add charge to booking {code} with status '{row['status']}'."
                    )

                cur = conn.execute(
                    """
                    INSERT INTO charges (
                        booking_code, category, description, quantity, unit_price, subtotal, created_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (code, category, clean_desc, quantity, unit_price, subtotal, now_iso),
                )
                charge_id = cur.lastrowid
                created = conn.execute(
                    "SELECT * FROM charges WHERE id = ?", (charge_id,)
                ).fetchone()
                conn.execute("COMMIT")
                return ChargeItem(
                    id=created["id"],
                    booking_code=created["booking_code"],
                    category=created["category"],
                    description=created["description"],
                    quantity=created["quantity"],
                    unit_price=created["unit_price"],
                    subtotal=created["subtotal"],
                    created_at=created["created_at"],
                )
            except Exception:
                if conn.in_transaction:
                    conn.execute("ROLLBACK")
                raise

    def generate_invoice(self, booking_code: str) -> Invoice:
        self.ensure_initialized()
        code = booking_code.strip().upper()
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT b.*, r.room_type
                FROM bookings b
                JOIN rooms r ON r.room_number = b.room_number
                WHERE b.booking_code = ?
                """,
                (code,),
            ).fetchone()
            if row is None:
                raise FileNotFoundError(f"Booking '{code}' not found.")

            charge_rows = conn.execute(
                "SELECT * FROM charges WHERE booking_code = ? ORDER BY id ASC",
                (code,),
            ).fetchall()
            payment_rows = conn.execute(
                "SELECT * FROM payments WHERE booking_code = ? ORDER BY id ASC",
                (code,),
            ).fetchall()

        charges = [
            ChargeItem(
                id=c["id"],
                booking_code=c["booking_code"],
                category=c["category"],
                description=c["description"],
                quantity=c["quantity"],
                unit_price=c["unit_price"],
                subtotal=c["subtotal"],
                created_at=c["created_at"],
            )
            for c in charge_rows
        ]
        payments = [
            PaymentRecord(
                id=p["id"],
                booking_code=p["booking_code"],
                amount=p["amount"],
                method=p["method"],
                note=p["note"],
                paid_at=p["paid_at"],
            )
            for p in payment_rows
        ]
        d_in, d_out, nights = validate_date_range(row["check_in"], row["check_out"])
        _ = (d_in, d_out)
        room_subtotal = row["total_price"]
        charges_subtotal = sum(c.subtotal for c in charges)
        pre_tax = room_subtotal + charges_subtotal
        tax_amount = round(pre_tax * TAX_RATE)
        grand_total = pre_tax + tax_amount
        paid_total = sum(p.amount for p in payments)
        balance_due = max(grand_total - paid_total, 0)
        if paid_total <= 0:
            payment_status: PaymentStatus = "unpaid"
        elif paid_total < grand_total:
            payment_status = "partial"
        elif paid_total == grand_total:
            payment_status = "paid"
        else:
            payment_status = "overpaid"

        return Invoice(
            booking_code=row["booking_code"],
            guest_name=row["guest_name"],
            room_number=row["room_number"],
            room_type=row["room_type"],
            check_in=row["check_in"],
            check_out=row["check_out"],
            nights=nights,
            status=row["status"],
            room_subtotal=room_subtotal,
            charges=charges,
            charges_subtotal=charges_subtotal,
            tax_rate=TAX_RATE,
            tax_amount=tax_amount,
            grand_total=grand_total,
            payments=payments,
            paid_total=paid_total,
            balance_due=balance_due,
            payment_status=payment_status,
        )

    # ------------------------------------------------------------------
    # Payments & Guest CRM
    # ------------------------------------------------------------------
    def record_payment(
        self,
        booking_code: str,
        amount: int,
        method: PaymentMethod = "transfer",
        note: str = "",
    ) -> PaymentRecord:
        if amount <= 0:
            raise ValueError("amount must be positive.")
        self.ensure_initialized()
        code = booking_code.strip().upper()
        now_iso = utc_now_iso()

        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            try:
                row = conn.execute(
                    "SELECT status FROM bookings WHERE booking_code = ?", (code,)
                ).fetchone()
                if row is None:
                    raise FileNotFoundError(f"Booking '{code}' not found.")
                if row["status"] == "cancelled":
                    raise ValueError(f"Cannot record payment for cancelled booking {code}.")

                cur = conn.execute(
                    """
                    INSERT INTO payments (booking_code, amount, method, note, paid_at)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (code, amount, method, note.strip(), now_iso),
                )
                created = conn.execute(
                    "SELECT * FROM payments WHERE id = ?", (cur.lastrowid,)
                ).fetchone()
                conn.execute("COMMIT")
                return PaymentRecord(
                    id=created["id"],
                    booking_code=created["booking_code"],
                    amount=created["amount"],
                    method=created["method"],
                    note=created["note"],
                    paid_at=created["paid_at"],
                )
            except Exception:
                if conn.in_transaction:
                    conn.execute("ROLLBACK")
                raise

    def upsert_guest_profile(
        self,
        name: str,
        phone: str,
        tier: GuestTier = "regular",
        preferences: str = "",
    ) -> GuestProfile:
        clean_name = name.strip()
        clean_phone = phone.strip()
        if not clean_name:
            raise ValueError("name cannot be empty.")
        if not clean_phone:
            raise ValueError("phone cannot be empty.")

        self.ensure_initialized()
        now_iso = utc_now_iso()
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute(
                """
                INSERT INTO guests (name, phone, tier, preferences, created_at)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(phone) DO UPDATE SET
                    name = excluded.name,
                    tier = excluded.tier,
                    preferences = CASE
                        WHEN excluded.preferences != '' THEN excluded.preferences
                        ELSE guests.preferences
                    END
                """,
                (clean_name, clean_phone, tier, preferences.strip(), now_iso),
            )
            row = conn.execute(
                "SELECT * FROM guests WHERE phone = ?", (clean_phone,)
            ).fetchone()
            conn.execute("COMMIT")
            return GuestProfile(
                id=row["id"],
                name=row["name"],
                phone=row["phone"],
                tier=row["tier"],
                preferences=row["preferences"],
                created_at=row["created_at"],
            )

    def get_guest_history(self, query: str) -> GuestHistory:
        needle = query.strip()
        if not needle:
            raise ValueError("query cannot be empty.")
        self.ensure_initialized()
        like = f"%{needle.lower()}%"

        with self._connect() as conn:
            guest_rows = conn.execute(
                """
                SELECT * FROM guests
                WHERE LOWER(name) LIKE ? OR LOWER(phone) LIKE ?
                ORDER BY name ASC
                """,
                (like, like),
            ).fetchall()
            booking_rows = conn.execute(
                """
                SELECT * FROM bookings
                WHERE LOWER(guest_name) LIKE ? OR LOWER(guest_phone) LIKE ?
                ORDER BY check_in DESC, id DESC
                """,
                (like, like),
            ).fetchall()

        profiles = [
            GuestProfile(
                id=r["id"],
                name=r["name"],
                phone=r["phone"],
                tier=r["tier"],
                preferences=r["preferences"],
                created_at=r["created_at"],
            )
            for r in guest_rows
        ]
        bookings = [self._row_to_booking(r) for r in booking_rows]
        spend = sum(b.total_price for b in bookings if b.status != "cancelled")
        return GuestHistory(
            query=needle,
            profiles=profiles,
            bookings=bookings,
            total_bookings=len(bookings),
            total_room_spend=spend,
        )

    # ------------------------------------------------------------------
    # PowerFO Extensions: Business Date, Room Rack & Density, Extend Stay,
    # No-Show, Guest Requests (Runner), and Night Audit (End of Day)
    # ------------------------------------------------------------------
    def get_business_date(self) -> str:
        self.ensure_initialized()
        with self._connect() as conn:
            row = conn.execute(
                "SELECT value FROM hotel_settings WHERE key = 'business_date'"
            ).fetchone()
            return row["value"] if row else date.today().isoformat()

    def get_room_rack(self, target_date: str | None = None, days: int = 7) -> RoomRackSnapshot:
        self.ensure_initialized()
        bdate_str = parse_iso_date(target_date).isoformat() if target_date else self.get_business_date()
        bdate = parse_iso_date(bdate_str)
        dates = [(bdate + timedelta(days=i)).isoformat() for i in range(max(1, min(days, 14)))]
        end_window = (bdate + timedelta(days=len(dates))).isoformat()

        rooms = self.list_rooms()
        with self._connect() as conn:
            bookings = [
                self._row_to_booking(r)
                for r in conn.execute(
                    """
                    SELECT * FROM bookings
                    WHERE status IN ('confirmed', 'checked_in')
                      AND check_in < ?
                      AND check_out > ?
                    ORDER BY check_in ASC
                    """,
                    (end_window, bdate_str),
                ).fetchall()
            ]

        rack_items: list[RoomRackItem] = []
        density_rows: list[RoomDensityRow] = []
        counts = {"VC": 0, "VD": 0, "OC": 0, "OD": 0, "OO": 0}

        for r in rooms:
            active_today = next(
                (
                    b
                    for b in bookings
                    if b.room_number == r.room_number
                    and b.check_in <= bdate_str < b.check_out
                    and b.status == "checked_in"
                ),
                None,
            )
            reserved_today = next(
                (
                    b
                    for b in bookings
                    if b.room_number == r.room_number
                    and b.check_in <= bdate_str < b.check_out
                    and b.status == "confirmed"
                ),
                None,
            )
            current = active_today or reserved_today
            occupied = active_today is not None

            if r.housekeeping_status == "maintenance":
                rack_code: RoomRackCode = "OO"
            elif occupied:
                rack_code = "OC" if r.housekeeping_status == "clean" else "OD"
            else:
                rack_code = "VC" if r.housekeeping_status == "clean" else "VD"

            counts[rack_code] += 1
            rack_items.append(
                RoomRackItem(
                    **r.model_dump(),
                    rack_code=rack_code,
                    occupied=occupied,
                    active_booking_code=current.booking_code if current else None,
                    active_guest_name=current.guest_name if current else None,
                    active_check_out=current.check_out if current else None,
                    active_status=current.status if current else None,
                )
            )

            cells: list[DensityCell] = []
            for d_str in dates:
                match = next(
                    (
                        b
                        for b in bookings
                        if b.room_number == r.room_number and b.check_in <= d_str < b.check_out
                    ),
                    None,
                )
                cells.append(
                    DensityCell(
                        date=d_str,
                        booking_code=match.booking_code if match else None,
                        guest_name=match.guest_name if match else None,
                        status=match.status if match else None,
                    )
                )
            density_rows.append(
                RoomDensityRow(
                    room_number=r.room_number,
                    room_type=r.room_type,
                    rack_code=rack_code,
                    cells=cells,
                )
            )

        return RoomRackSnapshot(
            business_date=bdate_str,
            dates=dates,
            counts=counts,
            rooms=rack_items,
            density_chart=density_rows,
        )

    def extend_stay(self, booking_code: str, new_check_out: str) -> Booking:
        self.ensure_initialized()
        code = booking_code.strip().upper()
        d_new_out = parse_iso_date(new_check_out)

        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            try:
                row = conn.execute(
                    """
                    SELECT b.*, r.rate_per_night
                    FROM bookings b
                    JOIN rooms r ON r.room_number = b.room_number
                    WHERE b.booking_code = ?
                    """,
                    (code,),
                ).fetchone()
                if row is None:
                    raise FileNotFoundError(f"Booking '{code}' not found.")
                if row["status"] not in ("confirmed", "checked_in"):
                    raise ValueError(
                        f"Cannot extend stay for booking {code} with status '{row['status']}'."
                    )

                d_in = parse_iso_date(row["check_in"])
                d_old_out = parse_iso_date(row["check_out"])
                if d_new_out <= d_old_out:
                    raise ValueError(
                        f"new_check_out ({d_new_out}) must be after current check_out ({d_old_out})."
                    )

                overlap = conn.execute(
                    """
                    SELECT booking_code, check_in, check_out
                    FROM bookings
                    WHERE room_number = ?
                      AND booking_code != ?
                      AND status IN ('confirmed', 'checked_in')
                      AND check_in < ?
                      AND check_out > ?
                    LIMIT 1
                    """,
                    (row["room_number"], code, d_new_out.isoformat(), d_old_out.isoformat()),
                ).fetchone()
                if overlap is not None:
                    raise ValueError(
                        f"Cannot extend: Room {row['room_number']} is booked by "
                        f"{overlap['booking_code']} ({overlap['check_in']} to {overlap['check_out']})."
                    )

                pricing = calculate_stay_pricing(row["rate_per_night"], d_in, d_new_out)
                conn.execute(
                    "UPDATE bookings SET check_out = ?, total_price = ? WHERE booking_code = ?",
                    (d_new_out.isoformat(), pricing["room_total"], code),
                )
                updated = conn.execute(
                    "SELECT * FROM bookings WHERE booking_code = ?", (code,)
                ).fetchone()
                conn.execute("COMMIT")
                return self._row_to_booking(updated)
            except Exception:
                if conn.in_transaction:
                    conn.execute("ROLLBACK")
                raise

    def mark_no_show(self, booking_code: str) -> Booking:
        self.ensure_initialized()
        code = booking_code.strip().upper()
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute(
                "SELECT * FROM bookings WHERE booking_code = ?", (code,)
            ).fetchone()
            if row is None:
                conn.execute("ROLLBACK")
                raise FileNotFoundError(f"Booking '{code}' not found.")
            if row["status"] != "confirmed":
                conn.execute("ROLLBACK")
                raise ValueError(
                    f"Only 'confirmed' reservations can be marked no_show (got '{row['status']}')."
                )
            conn.execute(
                "UPDATE bookings SET status = 'no_show' WHERE booking_code = ?", (code,)
            )
            updated = conn.execute(
                "SELECT * FROM bookings WHERE booking_code = ?", (code,)
            ).fetchone()
            conn.execute("COMMIT")
            return self._row_to_booking(updated)

    def create_guest_request(
        self,
        room_number: str,
        description: str,
        request_type: RequestType = "guest_request",
        priority: RequestPriority = "medium",
        booking_code: str = "",
    ) -> GuestRequest:
        clean_room = room_number.strip()
        clean_desc = description.strip()
        if not clean_desc:
            raise ValueError("description cannot be empty.")
        self.ensure_initialized()
        now_iso = utc_now_iso()

        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            try:
                if not conn.execute(
                    "SELECT 1 FROM rooms WHERE room_number = ?", (clean_room,)
                ).fetchone():
                    raise FileNotFoundError(f"Room '{clean_room}' not found.")

                cur = conn.execute(
                    """
                    INSERT INTO guest_requests (
                        room_number, booking_code, request_type, description,
                        priority, status, created_at, resolved_at
                    )
                    VALUES (?, ?, ?, ?, ?, 'open', ?, '')
                    """,
                    (clean_room, booking_code.strip().upper(), request_type, clean_desc, priority, now_iso),
                )
                row = conn.execute(
                    "SELECT * FROM guest_requests WHERE id = ?", (cur.lastrowid,)
                ).fetchone()
                conn.execute("COMMIT")
                return GuestRequest(**dict(row))
            except Exception:
                if conn.in_transaction:
                    conn.execute("ROLLBACK")
                raise

    def update_guest_request(self, request_id: int, status: RequestStatus) -> GuestRequest:
        self.ensure_initialized()
        resolved_at = utc_now_iso() if status == "done" else ""
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute(
                "SELECT * FROM guest_requests WHERE id = ?", (request_id,)
            ).fetchone()
            if row is None:
                conn.execute("ROLLBACK")
                raise FileNotFoundError(f"Guest request #{request_id} not found.")
            conn.execute(
                "UPDATE guest_requests SET status = ?, resolved_at = ? WHERE id = ?",
                (status, resolved_at, request_id),
            )
            updated = conn.execute(
                "SELECT * FROM guest_requests WHERE id = ?", (request_id,)
            ).fetchone()
            conn.execute("COMMIT")
            return GuestRequest(**dict(updated))

    def list_guest_requests(
        self, status: Literal["all", "open", "in_progress", "done"] = "all"
    ) -> list[GuestRequest]:
        self.ensure_initialized()
        query = "SELECT * FROM guest_requests"
        params: list[object] = []
        if status != "all":
            query += " WHERE status = ?"
            params.append(status)
        query += " ORDER BY id DESC"
        with self._connect() as conn:
            rows = conn.execute(query, params).fetchall()
            return [GuestRequest(**dict(r)) for r in rows]

    def run_night_audit(
        self,
        mark_pending_arrivals_no_show: bool = False,
        notes: str = "",
    ) -> NightAuditRecord:
        self.ensure_initialized()
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            try:
                bdate_str = conn.execute(
                    "SELECT value FROM hotel_settings WHERE key = 'business_date'"
                ).fetchone()["value"]
                bdate = parse_iso_date(bdate_str)

                already = conn.execute(
                    "SELECT 1 FROM night_audits WHERE audit_date = ?", (bdate_str,)
                ).fetchone()
                if already:
                    raise ValueError(f"Night audit for {bdate_str} has already been closed.")

                no_shows_marked = 0
                if mark_pending_arrivals_no_show:
                    cur = conn.execute(
                        """
                        UPDATE bookings
                        SET status = 'no_show'
                        WHERE check_in = ? AND status = 'confirmed'
                        """,
                        (bdate_str,),
                    )
                    no_shows_marked = cur.rowcount

                total_rooms = conn.execute("SELECT COUNT(*) FROM rooms").fetchone()[0]
                active_rows = conn.execute(
                    """
                    SELECT b.room_number, r.rate_per_night
                    FROM bookings b
                    JOIN rooms r ON r.room_number = b.room_number
                    WHERE b.check_in <= ? AND b.check_out > ?
                      AND b.status IN ('checked_in', 'confirmed')
                    """,
                    (bdate_str, bdate_str),
                ).fetchall()

                occupied_rooms = len({r["room_number"] for r in active_rows})
                is_weekend = bdate.weekday() in (4, 5)
                room_revenue = 0
                for r in active_rows:
                    nightly = r["rate_per_night"]
                    if is_weekend:
                        nightly += round(nightly * WEEKEND_SURCHARGE_RATE)
                    room_revenue += nightly

                charges_revenue = conn.execute(
                    "SELECT COALESCE(SUM(subtotal), 0) FROM charges WHERE substr(created_at, 1, 10) = ?",
                    (bdate_str,),
                ).fetchone()[0]
                payments_collected = conn.execute(
                    "SELECT COALESCE(SUM(amount), 0) FROM payments WHERE substr(paid_at, 1, 10) = ?",
                    (bdate_str,),
                ).fetchone()[0]

                occupancy_pct = round((occupied_rooms / total_rooms) * 100, 1) if total_rooms else 0.0
                adr = round(room_revenue / occupied_rooms) if occupied_rooms else 0
                revpar = round(room_revenue / total_rooms) if total_rooms else 0
                closed_at = utc_now_iso()

                cur = conn.execute(
                    """
                    INSERT INTO night_audits (
                        audit_date, total_rooms, occupied_rooms, occupancy_pct,
                        room_revenue, charges_revenue, payments_collected,
                        adr, revpar, no_shows_marked, notes, closed_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        bdate_str,
                        total_rooms,
                        occupied_rooms,
                        occupancy_pct,
                        room_revenue,
                        charges_revenue,
                        payments_collected,
                        adr,
                        revpar,
                        no_shows_marked,
                        notes.strip(),
                        closed_at,
                    ),
                )
                next_bdate = (bdate + timedelta(days=1)).isoformat()
                conn.execute(
                    "UPDATE hotel_settings SET value = ? WHERE key = 'business_date'",
                    (next_bdate,),
                )
                row = conn.execute(
                    "SELECT * FROM night_audits WHERE id = ?", (cur.lastrowid,)
                ).fetchone()
                conn.execute("COMMIT")
                return NightAuditRecord(**dict(row))
            except Exception:
                if conn.in_transaction:
                    conn.execute("ROLLBACK")
                raise

    def list_night_audits(self) -> list[NightAuditRecord]:
        self.ensure_initialized()
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM night_audits ORDER BY audit_date DESC, id DESC"
            ).fetchall()
            return [NightAuditRecord(**dict(r)) for r in rows]

    # ------------------------------------------------------------------
    # PowerPro ERP Cross-Department Query Methods (Q01–Q100)
    # ------------------------------------------------------------------
    def fo_operations_query(self, query_type: str, query: str = "") -> dict[str, Any]:
        bdate = self.get_business_date()
        with self._connect() as conn:
            return query_fo_operations(conn, bdate, query_type, query)

    def hk_operations_query(self, query_type: str) -> dict[str, Any]:
        bdate = self.get_business_date()
        with self._connect() as conn:
            return query_hk_operations(conn, bdate, query_type)

    def ar_query(self, query_type: str, company: str = "") -> dict[str, Any]:
        bdate = self.get_business_date()
        with self._connect() as conn:
            return query_ar(conn, bdate, query_type, company)

    def ap_query(self, query_type: str, supplier: str = "") -> dict[str, Any]:
        bdate = self.get_business_date()
        with self._connect() as conn:
            return query_ap(conn, bdate, query_type, supplier)

    def gl_finance_query(
        self, query_type: str, voucher_no: str = "", account_code: str = ""
    ) -> dict[str, Any]:
        bdate = self.get_business_date()
        with self._connect() as conn:
            return query_gl_finance(conn, bdate, query_type, voucher_no, account_code)

    def pos_query(
        self, query_type: str, bill_no: str = "", outlet: str = ""
    ) -> dict[str, Any]:
        bdate = self.get_business_date()
        with self._connect() as conn:
            return query_pos(conn, bdate, query_type, bill_no, outlet)

    def inventory_query(self, query_type: str, item_name: str = "") -> dict[str, Any]:
        bdate = self.get_business_date()
        with self._connect() as conn:
            return query_inventory(conn, bdate, query_type, item_name)

    def engineering_query(self, query_type: str, room_number: str = "") -> dict[str, Any]:
        bdate = self.get_business_date()
        with self._connect() as conn:
            return query_engineering(conn, bdate, query_type, room_number)

    def it_admin_query(
        self, query_type: str, folio_number: str = "", username: str = ""
    ) -> dict[str, Any]:
        bdate = self.get_business_date()
        with self._connect() as conn:
            return query_it_admin(conn, bdate, query_type, folio_number, username)

    def troubleshoot_issue(self, scenario: str, target_id: str = "") -> dict[str, Any]:
        bdate = self.get_business_date()
        with self._connect() as conn:
            return query_troubleshooting(conn, bdate, scenario, target_id)

    def analyze_hotel_metrics(
        self, metric: str, start_date: str = "", end_date: str = ""
    ) -> dict[str, Any]:
        bdate = self.get_business_date()
        with self._connect() as conn:
            return query_analysis(conn, bdate, metric, start_date, end_date)

    def execute_erp_action(
        self,
        action_type: str,
        entity_reference: str = "",
        details: str = "",
        amount: int = 0,
        quantity: int = 1,
        priority: str = "medium",
        requesting_user: str = "frontdesk",
        confirm: bool = False,
    ) -> dict[str, Any]:
        bdate = self.get_business_date()
        with self._connect() as conn:
            return execute_erp_write(
                conn,
                bdate,
                action_type=action_type,
                entity_reference=entity_reference,
                details=details,
                amount=amount,
                quantity=quantity,
                priority=priority,
                requesting_user=requesting_user,
                confirm=confirm,
            )

    def list_erp_audit_logs(self) -> list[dict[str, Any]]:
        self.ensure_initialized()
        with self._connect() as conn:
            return list_erp_audit_logs(conn)
