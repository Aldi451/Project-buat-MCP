"""hotel_mcp.reporting — Laporan agregat (report database) untuk MCP.

Menjawab pertanyaan ringkasan (revenue, okupansi, pergerakan tamu) dengan
satu kali pemanggilan tool, bukan query mentah berulang. Sumber data:

* **pms**  — SQLite bawaan `hotel.db` (reservasi, kamar, charge)
* **database terdaftar** — FO / POS / BO / custom (Firebird via `fdb` atau
  SQLite) yang dibaca best-effort dari skema yang terdeteksi (`scan_database_schema`)

Hasilnya ditulis ke SQLite report (default `./data/report.db`, override env
`HOTEL_MCP_REPORT_DB`):

* `report_occupancy_daily` — okupansi + arrivals/departures/in-house harian
* `report_revenue_daily`   — pendapatan harian (kamar + extra)
* `report_meta`            — generated_at, sumber, warnings

Kegagalan satu sumber TIDAK mematikan sumber lain — dicatat sebagai
`warnings` (konsisten dengan filosofi scan schema yang tahan banting).
"""

from __future__ import annotations

import json
import logging
import os
import sqlite3
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from hotel_mcp.db import DEFAULT_DB_PATH

logger = logging.getLogger("hotel-mcp.reporting")

ENV_REPORT_DB = "HOTEL_MCP_REPORT_DB"
ENV_REPORT_TTL = "HOTEL_MCP_REPORT_TTL"
DEFAULT_TTL_SECONDS = 900  # 15 menit
MAX_REPORT_DAYS = 366

# Cocok kolom uang/tanggal (selaras dengan analytics_hints di schema_scan)
_MONEY_HINTS = (
    "amount",
    "total",
    "price",
    "rate",
    "balance",
    "payment",
    "charge",
    "revenue",
    "paid",
    "cost",
    "nominal",
)
_DATE_EXACT = {
    "check_in",
    "check_out",
    "checkin",
    "checkout",
    "arrdate",
    "depdate",
    "arr_date",
    "dep_date",
    "business_date",
}
_CI_EXACT = {"check_in", "checkin", "arr_date", "arrival_date", "arrival", "date_in"}
_CO_EXACT = {"check_out", "checkout", "dep_date", "departure_date", "departure", "date_out"}
_CANCEL_EXACT = {"ns", "no show", "noshow", "no_show"}
_BOOKING_HINTS = ("BOOKING", "RESERVATION")
_ROOM_HINTS = ("ROOM",)
_REVENUE_TABLE_HINTS = ("INVOICE", "PAYMENT", "CHARGE", "REVENUE", "FOLIO", "BILL")


# ---------------------------------------------------------------------------
# Lokasi & koneksi report DB
# ---------------------------------------------------------------------------


def report_path() -> Path:
    override = os.getenv(ENV_REPORT_DB, "").strip()
    if override:
        return Path(override).expanduser()
    return Path.cwd() / "data" / "report.db"


def _report_conn() -> sqlite3.Connection:
    path = report_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=10.0)
    conn.row_factory = sqlite3.Row
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS report_occupancy_daily (
            source TEXT NOT NULL,
            day TEXT NOT NULL,
            total_rooms INTEGER NOT NULL DEFAULT 0,
            occupied INTEGER NOT NULL DEFAULT 0,
            occupancy_pct REAL NOT NULL DEFAULT 0,
            arrivals INTEGER NOT NULL DEFAULT 0,
            departures INTEGER NOT NULL DEFAULT 0,
            in_house INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY (source, day)
        );
        CREATE TABLE IF NOT EXISTS report_revenue_daily (
            source TEXT NOT NULL,
            day TEXT NOT NULL,
            room_revenue INTEGER NOT NULL DEFAULT 0,
            extra_revenue INTEGER NOT NULL DEFAULT 0,
            total_revenue INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY (source, day)
        );
        CREATE TABLE IF NOT EXISTS report_meta (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        );
        """
    )
    return conn


def _meta_get(conn: sqlite3.Connection, key: str) -> str | None:
    row = conn.execute("SELECT value FROM report_meta WHERE key = ?", (key,)).fetchone()
    return row["value"] if row else None


def _meta_set(conn: sqlite3.Connection, key: str, value: str) -> None:
    conn.execute(
        "INSERT OR REPLACE INTO report_meta (key, value) VALUES (?, ?)", (key, value)
    )


def _ttl_seconds() -> int:
    raw = os.getenv(ENV_REPORT_TTL, "").strip()
    try:
        return int(raw) if raw else DEFAULT_TTL_SECONDS
    except ValueError:
        return DEFAULT_TTL_SECONDS


def _is_fresh(conn: sqlite3.Connection) -> bool:
    generated = _meta_get(conn, "generated_at")
    if not generated:
        return False
    ttl = _ttl_seconds()
    if ttl <= 0:
        return False
    try:
        from datetime import datetime

        age = (datetime.fromisoformat(generated) - datetime.now()).total_seconds()
        return -age < ttl  # age < ttl (generated di masa lalu)
    except Exception:  # noqa: BLE001 - parse meta tidak boleh gagal keras
        return False


def ensure_reports() -> dict[str, Any]:
    """Refresh report bila sudah kedaluwarsa (dipanggil otomatis oleh reader)."""
    conn = _report_conn()
    try:
        fresh = _is_fresh(conn)
    finally:
        conn.close()
    if fresh:
        return {"refreshed": False}
    return {"refreshed": True, **refresh_reports("auto")}


# ---------------------------------------------------------------------------
# Utilitas agregasi
# ---------------------------------------------------------------------------


def _window(today: date | None = None) -> tuple[date, date]:
    t = today or date.today()
    return t - timedelta(days=MAX_REPORT_DAYS - 1), t + timedelta(days=30)


def _in_window(day: date, lo: date, hi: date) -> bool:
    return lo <= day <= hi


def _pct(occupied: int, total: int) -> float:
    return round(occupied * 100.0 / total, 2) if total else 0.0


def _day_of(value: Any) -> date | None:
    if value is None:
        return None
    if isinstance(value, str):
        s = value.strip()[:10]
        try:
            return date.fromisoformat(s)
        except ValueError:
            return None
    if isinstance(value, date):
        return value
    return None


def _to_int(value: Any) -> int:
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return 0


def _is_cancelled(status: Any) -> bool:
    if status is None:
        return False
    s = str(status).strip().lower()
    return "cancel" in s or s in _CANCEL_EXACT


def _write_rows(
    conn: sqlite3.Connection,
    source: str,
    occupancy: dict[date, dict[str, int]],
    revenue: dict[date, dict[str, int]],
    total_rooms: int,
) -> dict[str, int]:
    conn.execute("DELETE FROM report_occupancy_daily WHERE source = ?", (source,))
    conn.execute("DELETE FROM report_revenue_daily WHERE source = ?", (source,))
    for day, agg in sorted(occupancy.items()):
        d = day.isoformat()
        conn.execute(
            "INSERT OR REPLACE INTO report_occupancy_daily "
            "(source, day, total_rooms, occupied, occupancy_pct, arrivals, departures, in_house) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                source,
                d,
                total_rooms,
                agg["occupied"],
                _pct(agg["occupied"], total_rooms),
                agg["arrivals"],
                agg["departures"],
                agg["occupied"],
            ),
        )
    for day, agg in sorted(revenue.items()):
        d = day.isoformat()
        conn.execute(
            "INSERT OR REPLACE INTO report_revenue_daily "
            "(source, day, room_revenue, extra_revenue, total_revenue) VALUES (?, ?, ?, ?, ?)",
            (
                source,
                d,
                agg["room"],
                agg["extra"],
                agg["room"] + agg["extra"],
            ),
        )
    return {"occupancy_days": len(occupancy), "revenue_days": len(revenue)}


# ---------------------------------------------------------------------------
# ETL sumber 1: PMS SQLite (hotel.db)
# ---------------------------------------------------------------------------


def _pms_db_path() -> Path:
    return Path(os.getenv("HOTEL_MCP_DB_PATH") or DEFAULT_DB_PATH).expanduser()


def _etl_pms(conn: sqlite3.Connection) -> dict[str, Any]:
    db_path = _pms_db_path()
    if not db_path.exists():
        raise RuntimeError(f"Database PMS tidak ditemukan: {db_path}")

    src = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True, timeout=10.0)
    src.row_factory = sqlite3.Row
    try:
        total_rooms = int(src.execute("SELECT COUNT(*) FROM rooms").fetchone()[0])
        bookings = [
            (r["check_in"], r["check_out"], r["status"], int(r["total_price"]))
            for r in src.execute(
                "SELECT check_in, check_out, status, total_price FROM bookings"
            ).fetchall()
        ]
        charges = [
            (r["created_at"], int(r["subtotal"]))
            for r in src.execute("SELECT created_at, subtotal FROM charges").fetchall()
        ]
    finally:
        src.close()

    lo, hi = _window()
    occupancy: dict[date, dict[str, int]] = {}
    revenue: dict[date, dict[str, int]] = {}

    def day_slot(d: date) -> dict[str, int] | None:
        if not _in_window(d, lo, hi):
            return None
        return occupancy.setdefault(
            d, {"occupied": 0, "arrivals": 0, "departures": 0}
        )

    for check_in, check_out, status, total_price in bookings:
        d_in, d_out = _day_of(check_in), _day_of(check_out)
        if d_in is None or d_out is None or d_out <= d_in:
            continue
        if _is_cancelled(status):
            continue
        # Aturan sama dengan generic: arrival/departure = tanggal reservasi,
        # okupansi = tiap malam [check_in, check_out) — akurat untuk histori.
        slot_in = day_slot(d_in)
        if slot_in is not None:
            slot_in["arrivals"] += 1
        slot_out = day_slot(d_out)
        if slot_out is not None:
            slot_out["departures"] += 1
        # Pendapatan kamar: dibagi rata per malam, sisa di malam terakhir
        nights = (d_out - d_in).days
        base = total_price // nights
        remainder = total_price - base * nights
        day = d_in
        while day < d_out:
            if _in_window(day, lo, hi):
                slot = revenue.setdefault(day, {"room": 0, "extra": 0})
                slot["room"] += base + (remainder if day == d_out - timedelta(days=1) else 0)
                occ = day_slot(day)
                if occ is not None:
                    occ["occupied"] += 1
            day += timedelta(days=1)

    for created_at, subtotal in charges:
        d = _day_of(created_at)
        if d is not None and _in_window(d, lo, hi):
            revenue.setdefault(d, {"room": 0, "extra": 0})["extra"] += subtotal

    # Selalu ada baris hari ini agar pertanyaan "occupancy hari ini" terjawab
    today = date.today()
    day_slot(today)
    revenue.setdefault(today, {"room": 0, "extra": 0})

    stats = _write_rows(conn, "pms", occupancy, revenue, total_rooms)
    stats["source"] = "pms"
    stats["total_rooms"] = total_rooms
    stats["bookings"] = len(bookings)
    return stats


# ---------------------------------------------------------------------------
# ETL sumber 2: database terdaftar (Firebird / SQLite custom) — best effort
# ---------------------------------------------------------------------------


def _discover(db_name: str) -> dict[str, Any]:
    """Scan skema database terdaftar (di-patch oleh test)."""
    from hotel_mcp.schema_scan import scan_database_schema

    return scan_database_schema(db_name)


def _query(db_name: str, sql: str, max_rows: int = 1000) -> dict[str, Any]:
    """Query baca-saja ke database terdaftar (di-patch oleh test)."""
    from hotel_mcp.schema_scan import run_read_query

    return run_read_query(db_name, sql, max_rows=max_rows)


def _find_col(cols: list[str], exact: set[str], contains) -> str | None:
    for c in cols:
        if c.lower() in exact:
            return c
    for c in cols:
        if contains(c.lower()):
            return c
    return None


def _pick_booking_table(tables: list[dict[str, Any]]) -> tuple[dict, str, str, str | None] | None:
    best: tuple[int, dict, str, str, str | None] | None = None
    for t in tables:
        cols = [str(c.get("name", "")) for c in (t.get("columns") or [])]
        ci = _find_col(cols, _CI_EXACT, lambda s: "check_in" in s)
        co = _find_col(cols, _CO_EXACT, lambda s: "check_out" in s)
        if not ci or not co:
            continue
        st = _find_col(cols, {"status", "book_status", "res_status", "state"}, lambda s: "status" in s)
        name_u = str(t.get("name", "")).upper()
        score = 10 if any(h in name_u for h in _BOOKING_HINTS) else 0
        if best is None or score > best[0]:
            best = (score, t, ci, co, st)
    if best is None:
        return None
    _, t, ci, co, st = best
    return t, ci, co, st


def _pick_room_table(tables: list[dict[str, Any]]) -> dict[str, Any] | None:
    for t in tables:
        name_u = str(t.get("name", "")).upper()
        if any(h in name_u for h in _ROOM_HINTS) and not any(
            h in name_u for h in _BOOKING_HINTS
        ):
            return t
    return None


def _pick_revenue_table(
    tables: list[dict[str, Any]]
) -> tuple[dict[str, Any], str, str] | None:
    scored: list[tuple[int, dict, str, str]] = []
    for t in tables:
        cols = [str(c.get("name", "")) for c in (t.get("columns") or [])]
        money = _find_col(cols, set(), lambda s: any(h in s for h in _MONEY_HINTS))
        day_col = _find_col(
            cols,
            _DATE_EXACT,
            lambda s: "date" in s or s.endswith("_at") or "_time" in s,
        )
        if money and day_col:
            name_u = str(t.get("name", "")).upper()
            score = 10 if any(h in name_u for h in _REVENUE_TABLE_HINTS) else 0
            scored.append((score, t, money, day_col))
    if not scored:
        return None
    scored.sort(key=lambda x: -x[0])
    _, t, money, day_col = scored[0]
    return t, money, day_col


def _etl_database(conn: sqlite3.Connection, db_name: str) -> dict[str, Any]:
    warnings: list[str] = []
    schema = _discover(db_name)
    if not schema.get("ok"):
        raise RuntimeError(str(schema.get("error") or "scan skema gagal"))
    tables = list(schema.get("tables") or [])

    lo, hi = _window()
    occupancy: dict[date, dict[str, int]] = {}
    revenue: dict[date, dict[str, int]] = {}
    total_rooms = 0

    # --- kamar ---
    room_t = _pick_room_table(tables)
    if room_t is not None:
        res = _query(db_name, f'SELECT COUNT(*) FROM "{room_t["name"]}"')
        if res.get("ok") and res.get("data"):
            total_rooms = _to_int(next(iter(res["data"][0].values())))
        else:
            warnings.append(f"{db_name}: gagal menghitung jumlah kamar.")
    else:
        warnings.append(f"{db_name}: tabel kamar tidak ditemukan (total_rooms=0).")

    # --- reservasi (okupansi + pergerakan tamu) ---
    booking = _pick_booking_table(tables)
    if booking is None:
        warnings.append(f"{db_name}: tabel reservasi (check_in/check_out) tidak ditemukan.")
    else:
        t, ci, co, st = booking
        sel = f'SELECT "{ci}", "{co}"' + (f', "{st}"' if st else ", NULL")
        res = _query(db_name, f'{sel} FROM "{t["name"]}"', max_rows=1000)
        if not res.get("ok"):
            warnings.append(f"{db_name}: query reservasi gagal — {res.get('error')}")
        else:
            if res.get("truncated"):
                warnings.append(f"{db_name}: data reservasi terpotong (batas 1000 baris).")
            rows = res.get("data") or []
            for row in rows:
                values = list(row.values())
                d_in, d_out = _day_of(values[0]), _day_of(values[1])
                status = values[2] if len(values) > 2 else None
                if d_in is None or d_out is None or d_out <= d_in or _is_cancelled(status):
                    continue
                if _in_window(d_in, lo, hi):
                    occupancy.setdefault(
                        d_in, {"occupied": 0, "arrivals": 0, "departures": 0}
                    )["arrivals"] += 1
                if _in_window(d_out, lo, hi):
                    occupancy.setdefault(
                        d_out, {"occupied": 0, "arrivals": 0, "departures": 0}
                    )["departures"] += 1
                day = d_in
                while day < d_out:
                    if _in_window(day, lo, hi):
                        occupancy.setdefault(
                            day, {"occupied": 0, "arrivals": 0, "departures": 0}
                        )["occupied"] += 1
                    day += timedelta(days=1)

    # --- pendapatan ---
    rev = _pick_revenue_table(tables)
    if rev is None:
        warnings.append(f"{db_name}: tabel pendapatan (kolom uang + tanggal) tidak ditemukan.")
    else:
        t, money_col, day_col = rev
        res = _query(
            db_name, f'SELECT "{day_col}", "{money_col}" FROM "{t["name"]}"', max_rows=1000
        )
        if not res.get("ok"):
            warnings.append(f"{db_name}: query pendapatan gagal — {res.get('error')}")
        else:
            if res.get("truncated"):
                warnings.append(f"{db_name}: data pendapatan terpotong (batas 1000 baris).")
            for row in res.get("data") or []:
                values = list(row.values())
                d = _day_of(values[0])
                if d is not None and _in_window(d, lo, hi):
                    revenue.setdefault(d, {"room": 0, "extra": 0})["room"] += _to_int(
                        values[1]
                    )

    if not occupancy and not revenue:
        warnings.append(f"{db_name}: tidak ada baris laporan yang bisa dibangun.")

    today = date.today()
    if occupancy:
        occupancy.setdefault(today, {"occupied": 0, "arrivals": 0, "departures": 0})
    if revenue:
        revenue.setdefault(today, {"room": 0, "extra": 0})

    stats = _write_rows(conn, db_name, occupancy, revenue, total_rooms)
    stats["source"] = db_name
    stats["total_rooms"] = total_rooms
    stats["warnings"] = warnings
    return stats


# ---------------------------------------------------------------------------
# API publik
# ---------------------------------------------------------------------------


def _parse_sources(sources: str) -> list[str]:
    from hotel_mcp.db_registry import list_databases

    raw = (sources or "auto").strip().lower()
    names: list[str] = []
    if raw in ("", "auto"):
        names.append("pms")
        names.extend(str(d.get("name")) for d in list_databases())
    else:
        for part in raw.split(","):
            p = part.strip().lower()
            if p and p not in names:
                names.append(p)
    return names


def refresh_reports(sources: str = "auto") -> dict[str, Any]:
    """Bangun ulang report database dari sumber yang diminta.

    `sources`: "auto" (pms + semua database terdaftar), "pms", atau daftar
    nama dipisah koma (contoh: "pms,fo,bo"). Kegagalan satu sumber dicatat
    sebagai warning dan tidak menggagalkan sumber lain.
    """
    from hotel_mcp.db_registry import get_database, list_databases

    wanted = _parse_sources(sources)
    known = {str(d.get("name")) for d in list_databases()}
    results: dict[str, Any] = {}
    warnings: list[str] = []

    conn = _report_conn()
    try:
        for name in wanted:
            try:
                if name == "pms":
                    results[name] = _etl_pms(conn)
                elif name in known:
                    entry = get_database(name)
                    if entry.get("type") == "firebird":
                        # pastikan driver siap; error jelas bila belum
                        from hotel_mcp.db_registry import database_status

                        status = database_status(entry)
                        if not status.get("file_exists"):
                            raise RuntimeError(
                                status.get("driver_error")
                                or f"File database tidak ditemukan: {entry.get('path')}"
                            )
                        if not status.get("driver_ready", True):
                            raise RuntimeError(status.get("driver_error") or "Driver tidak siap.")
                    results[name] = _etl_database(conn, name)
                else:
                    warnings.append(f"Sumber '{name}' tidak dikenal — dilewati.")
            except Exception as exc:  # noqa: BLE001 - per-sumber resilience
                warnings.append(f"{name}: {exc}")
                logger.warning("refresh_reports source=%s failed: %s", name, exc)

        for name, stats in results.items():
            warnings.extend(stats.get("warnings") or [])

        from datetime import datetime

        generated_at = datetime.now().isoformat(timespec="seconds")
        _meta_set(conn, "generated_at", generated_at)
        _meta_set(conn, "warnings", json.dumps(warnings, ensure_ascii=False))
        _meta_set(
            conn,
            "sources",
            json.dumps(
                {
                    k: {kk: vv for kk, vv in v.items() if kk != "warnings"}
                    for k, v in results.items()
                },
                ensure_ascii=False,
            ),
        )
        conn.commit()
        return {
            "ok": bool(results),
            "generated_at": generated_at,
            "report_db": str(report_path()),
            "results": results,
            "warnings": warnings,
        }
    finally:
        conn.close()


def _read_meta_warnings(conn: sqlite3.Connection) -> list[str]:
    raw = _meta_get(conn, "warnings")
    if not raw:
        return []
    try:
        data = json.loads(raw)
        return list(data) if isinstance(data, list) else []
    except Exception:  # noqa: BLE001 - JSON rusak -> anggap kosong
        return []


def get_occupancy_report(
    date_from: str = "", date_to: str = "", source: str = ""
) -> dict[str, Any]:
    """Okupansi + pergerakan tamu harian dari report database (auto-refresh)."""
    ensure_reports()
    conn = _report_conn()
    try:
        rows = [
            dict(r)
            for r in conn.execute(
                """
                SELECT source, day, total_rooms, occupied, occupancy_pct,
                       arrivals, departures, in_house
                FROM report_occupancy_daily
                WHERE (?1 = '' OR day >= ?1)
                  AND (?2 = '' OR day <= ?2)
                  AND (?3 = '' OR source = ?3)
                ORDER BY day DESC, source
                LIMIT 400
                """,
                (date_from.strip(), date_to.strip(), source.strip()),
            ).fetchall()
        ]
        warnings = _read_meta_warnings(conn)
        generated = _meta_get(conn, "generated_at")
    finally:
        conn.close()

    payload: dict[str, Any] = {
        "ok": True,
        "generated_at": generated,
        "report_db": str(report_path()),
        "count": len(rows),
        "rows": rows,
        "date_from": date_from,
        "date_to": date_to,
        "source": source,
        "warnings": warnings,
    }
    if not rows:
        payload["hint"] = (
            "Belum ada baris laporan. Jalankan refresh_reports lalu coba lagi; "
            "pastikan database sumber terdaftar dan file-nya ada."
        )
    return payload


def get_revenue_report(
    period: str = "monthly",
    date_from: str = "",
    date_to: str = "",
    source: str = "",
) -> dict[str, Any]:
    """Pendapatan teragregasi (daily/weekly/monthly) dari report database."""
    period_l = (period or "monthly").strip().lower()
    if period_l not in ("daily", "weekly", "monthly"):
        return {
            "ok": False,
            "error": "period harus salah satu dari: daily, weekly, monthly.",
        }

    ensure_reports()
    conn = _report_conn()
    try:
        key_expr = {
            "daily": "day",
            "weekly": "strftime('%Y-W%W', day)",
            "monthly": "substr(day, 1, 7)",
        }[period_l]
        rows = [
            dict(r)
            for r in conn.execute(
                f"""
                SELECT source,
                       {key_expr} AS period,
                       SUM(room_revenue) AS room_revenue,
                       SUM(extra_revenue) AS extra_revenue,
                       SUM(total_revenue) AS total_revenue
                FROM report_revenue_daily
                WHERE (?1 = '' OR day >= ?1)
                  AND (?2 = '' OR day <= ?2)
                  AND (?3 = '' OR source = ?3)
                GROUP BY source, {key_expr}
                ORDER BY period DESC, source
                LIMIT 200
                """,
                (date_from.strip(), date_to.strip(), source.strip()),
            ).fetchall()
        ]
        warnings = _read_meta_warnings(conn)
        generated = _meta_get(conn, "generated_at")
    finally:
        conn.close()

    totals = {
        "room_revenue": sum(int(r["room_revenue"]) for r in rows),
        "extra_revenue": sum(int(r["extra_revenue"]) for r in rows),
        "total_revenue": sum(int(r["total_revenue"]) for r in rows),
    }
    payload: dict[str, Any] = {
        "ok": True,
        "generated_at": generated,
        "report_db": str(report_path()),
        "period": period_l,
        "count": len(rows),
        "rows": rows,
        "totals": totals,
        "currency_note": "Angka dalam satuan mata uang database sumber (mis. IDR).",
        "date_from": date_from,
        "date_to": date_to,
        "source": source,
        "warnings": warnings,
    }
    if not rows:
        payload["hint"] = (
            "Belum ada data pendapatan. Jalankan refresh_reports lalu coba lagi."
        )
    return payload
