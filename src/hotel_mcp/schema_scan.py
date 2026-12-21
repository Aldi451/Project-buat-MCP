"""hotel_mcp.schema_scan — Pindai skema database menyeluruh untuk MCP.

Membaca struktur database yang terdaftar di `db_registry` (FO / POS / BO /
custom) dan menghasilkan ringkasan lengkap yang diekspos ke MCP sebagai tool
`scan_database_schema` + resources `db://{name}/schema` and
`db://{hotel}/{name}/schema`:

    tables, columns, views, stored procedures (+ parameter), triggers,
    indexes, generators/sequences, exceptions, domains, constraints,
    row-count estimasi, saran MCP tool (discovered_tools), dan
    analytics_hints (kolom uang/tanggal/status untuk merangkum data).

Dukungan tipe database:
    * firebird — via driver `fdb` (opsional; pesan jelas bila belum terinstall)
    * sqlite   — via modul bawaan Python `sqlite3`
"""

from __future__ import annotations

import re
import sqlite3
from datetime import date, datetime
from pathlib import Path
from typing import Any

from hotel_mcp.db_registry import database_status, get_database, is_remote_firebird_dsn
from hotel_mcp.sql_readonly import validate_select_sql

# ---------------------------------------------------------------------------
# Util JSON-safe
# ---------------------------------------------------------------------------


def _json_safe(value: Any) -> Any:
    if isinstance(value, (bytes, bytearray, memoryview)):
        import base64

        return base64.b64encode(bytes(value)).decode("ascii")
    if isinstance(value, dict):
        return {k: _json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(v) for v in value]
    return value


_LOSS_FOUND_STATUS_LABELS = {
    "O": "Open",
    "X": "Cancel",
    "D": "Delivered",
}


def _add_loss_found_status_labels(
    result: dict[str, Any],
    sql: str,
) -> dict[str, Any]:
    if (
        not result.get("ok")
        or not re.search(r"(?<![\w$])FOLOSSFOUND(?![\w$])", sql, re.IGNORECASE)
    ):
        return result

    columns = result.get("columns", [])
    status_column = next((name for name in columns if str(name).upper() == "STATUS"), None)
    if status_column is None or any(str(name).upper() == "STATUS_LABEL" for name in columns):
        return result

    columns.append("STATUS_LABEL")
    for row in result.get("data", []):
        status = row.get(status_column)
        code = str(status).strip().upper() if status is not None else ""
        row["STATUS_LABEL"] = _LOSS_FOUND_STATUS_LABELS.get(
            code, f"Unknown ({code})" if code else "Unknown"
        )
    return result


def _fb_type_name(code: int) -> str:
    from hotel_mcp.firebird_db import _FIREBIRD_TYPE_MAP

    return _FIREBIRD_TYPE_MAP.get(code, (f"UNKNOWN({code})", "string"))[0]


# ---------------------------------------------------------------------------
# Suggestion: cocokkan objek skema dengan konsep hotel (untuk discovered_tools)
# ---------------------------------------------------------------------------

_OBJECT_HINTS: dict[str, tuple[str, str]] = {
    "ROOM": ("Kamar", "fo_query"),
    "GUEST": ("Tam", "fo_query"),
    "CUSTOMER": ("Tam", "fo_query"),
    "BOOKING": ("Reservasi", "fo_query"),
    "RESERVATION": ("Reservasi", "fo_query"),
    "INVOICE": ("Tagihan / Invoice", "fo_query"),
    "PAYMENT": ("Pembayaran", "fo_query"),
    "CHARGE": ("Extra Charge", "fo_query"),
    "HOUSEKEEPING": ("Housekeeping", "hk_query"),
    "HK": ("Housekeeping", "hk_query"),
    "AR": ("Account Receivable", "ar_query"),
    "AP": ("Account Payable", "ap_query"),
    "GL": ("General Ledger", "gl_query"),
    "POS": ("POS / F&B", "pos_query"),
    "INVENTORY": ("Inventory / Stok", "inventory_query"),
    "ENGINEERING": ("Engineering / Maintenance", "engineering_query"),
    "IT": ("IT Support", "it_query"),
}


def _suggest_tools(objects: list[dict[str, Any]]) -> list[dict[str, Any]]:
    suggestions: list[dict[str, Any]] = []
    for obj in objects:
        name = str(obj.get("name", ""))
        upper = name.upper()
        matched = next(
            ((label, group) for hint, (label, group) in _OBJECT_HINTS.items() if hint in upper),
            None,
        )
        if matched:
            label, group = matched
            suggestions.append(
                {
                    "object": name,
                    "object_type": obj.get("type", "table"),
                    "label": label,
                    "suggested_tool": f"{group}_{name.lower()}",
                    "tool_group": group,
                    "read_only": True,
                    "reason": f"Objek {label} — disarankan tool query baca ({group}).",
                }
            )
        else:
            suggestions.append(
                {
                    "object": name,
                    "object_type": obj.get("type", "table"),
                    "label": f"Data {name}",
                    "suggested_tool": f"{name.lower()}_query",
                    "tool_group": "generic",
                    "read_only": True,
                    "reason": "Objek generik — disarankan tool query baca saja.",
                }
            )
    return suggestions


# ---------------------------------------------------------------------------
# Analytics hints: petakan kolom uang/tanggal/status supaya model AI bisa
# langsung merangkum data (revenue, transaksi, kamar terjual, statistik tamu)
# tanpa membaca satu per satu setiap tabel.
# ---------------------------------------------------------------------------

_MONEY_HINTS = (
    "amount",
    "total",
    "price",
    "rate",
    "balance",
    "deposit",
    "tax",
    "charge",
    "payment",
    "revenue",
    "fee",
    "discount",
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
_GROUP_HINTS = {"type", "category", "source", "method"}
_HINT_CAP = 40


def _build_analytics_hints(objs: list[dict[str, Any]]) -> dict[str, Any]:
    """Klasifikasi kolom objek (tabel/view) menjadi uang, tanggal, dan status."""
    money: list[dict[str, str]] = []
    dates: list[dict[str, str]] = []
    statuses: list[dict[str, str]] = []
    for obj in objs:
        table = str(obj.get("name", ""))
        for col in obj.get("columns") or []:
            cname = str(col.get("name", ""))
            if not cname:
                continue
            lower = cname.lower()
            ref = {"table": table, "column": cname}
            is_date = (
                "date" in lower
                or lower.endswith("_at")
                or "_time" in lower
                or lower in _DATE_EXACT
            )
            is_status = (
                "status" in lower
                or "state" in lower
                or lower.endswith(("_type", "_method", "_category", "_source"))
                or lower in _GROUP_HINTS
            )
            # Rantai eksklusif: tanggal > status/kategori > uang.
            # (paid_at jangan di-SUM; payment_status juga bukan angka.)
            if is_date:
                dates.append(ref)
            elif is_status:
                statuses.append(ref)
            elif any(hint in lower for hint in _MONEY_HINTS):
                money.append(ref)
    return {
        "money_columns": money[:_HINT_CAP],
        "date_columns": dates[:_HINT_CAP],
        "status_columns": statuses[:_HINT_CAP],
        "tips": (
            "Cara merangkum: SUM(<money_columns>) untuk revenue/total, "
            "COUNT(*) atau COUNT(DISTINCT ...) untuk jumlah transaksi/tamu/kamar terjual, "
            "lalu GROUP BY <date_columns> (per hari/bulan) dan filter rentang tanggal via "
            "WHERE + `params` JSON array di query_database. Contoh SQL agregat ada di "
            "docstring query_database."
        ),
    }


# ---------------------------------------------------------------------------
# Firebird scanner
# ---------------------------------------------------------------------------


def _scan_firebird(entry: dict[str, Any], include_sources: bool) -> dict[str, Any]:
    try:
        import fdb  # type: ignore
    except Exception:
        return {
            "ok": False,
            "database": entry.get("name"),
            "type": "firebird",
            "error": "Driver Firebird (`fdb`) belum terinstall. Jalankan: pip install fdb",
        }

    raw_path = str(entry.get("path", "")).strip()
    remote = is_remote_firebird_dsn(raw_path)
    path = Path(raw_path).expanduser()
    if not remote and not path.exists():
        return {
            "ok": False,
            "database": entry.get("name"),
            "type": "firebird",
            "error": f"File database tidak ditemukan: {path}",
        }

    conn = None
    try:
        kwargs: dict[str, Any] = {
            "dsn": raw_path if remote else str(path.resolve()),
            "charset": "UTF-8",
        }
        if entry.get("user"):
            kwargs["user"] = entry["user"]
        if entry.get("password"):
            kwargs["password"] = entry["password"]
        conn = fdb.connect(**kwargs)
        cur = conn.cursor()

        def rows(sql: str, params: tuple = ()) -> list[tuple]:
            cur.execute(sql, params)
            return cur.fetchall()

        # --- Tabel + view ------------------------------------------------
        rel_rows = rows(
            """
            SELECT r.rdb$relation_name,
                   CASE WHEN r.rdb$view_blr IS NOT NULL THEN 1 ELSE 0 END AS is_view,
                   r.rdb$description
            FROM rdb$relations r
            WHERE COALESCE(r.rdb$system_flag, 0) = 0
              AND r.rdb$relation_name NOT LIKE 'RDB$%'
            ORDER BY r.rdb$relation_name
            """
        )

        tables: list[dict[str, Any]] = []
        views: list[dict[str, Any]] = []
        total_columns = 0

        for rel_name, is_view, description in rel_rows:
            name = (rel_name or "").strip()
            if not name:
                continue
            col_rows = rows(
                """
                SELECT rf.rdb$field_name,
                       f.rdb$field_type,
                       f.rdb$field_length,
                       f.rdb$field_precision,
                       f.rdb$field_scale,
                       rf.rdb$null_flag,
                       f.rdb$default_value,
                       rf.rdb$description
                FROM rdb$relation_fields rf
                JOIN rdb$fields f ON rf.rdb$field_source = f.rdb$field_name
                WHERE rf.rdb$relation_name = ?
                ORDER BY rf.rdb$field_position
                """,
                (rel_name,),
            )
            columns = []
            for (
                col_name,
                type_code,
                length,
                precision,
                scale,
                null_flag,
                default_val,
                col_desc,
            ) in col_rows:
                columns.append(
                    {
                        "name": (col_name or "").strip(),
                        "type": _fb_type_name(type_code or 0),
                        "type_code": type_code,
                        "size": length,
                        "precision": precision,
                        "scale": scale,
                        "nullable": null_flag in (None, 0),
                        "default": (default_val.strip() if isinstance(default_val, str) else None),
                        "description": (
                            col_desc.strip() if isinstance(col_desc, str) else None
                        ),
                    }
                )
            total_columns += len(columns)

            row_count: int | None = None
            try:
                cur.execute(f'SELECT COUNT(*) FROM "{name}"')
                row_count = cur.fetchone()[0]
            except Exception:
                row_count = None

            payload = {
                "name": name,
                "description": (description.strip() if isinstance(description, str) else None),
                "columns": columns,
                "column_count": len(columns),
                "row_count": row_count,
            }
            (views if is_view else tables).append(payload)

        # Tiap bagian metadata dijaga terpisah: bila satu query gagal (mis.
        # versi Firebird berbeda), scan tetap lanjut dan kegagalannya dicatat
        # di `warnings` alih-alih mematikan seluruh hasil.
        warnings: list[str] = []

        # --- Stored procedures (+ parameter) ------------------------------
        procedures: list[dict[str, Any]] = []
        try:
            proc_rows = rows(
                """
                SELECT p.rdb$procedure_name,
                       p.rdb$procedure_type,
                       p.rdb$description,
                       p.rdb$procedure_source
                FROM rdb$procedures p
                WHERE COALESCE(p.rdb$system_flag, 0) = 0
                ORDER BY p.rdb$procedure_name
                """
            )
            for proc_name, proc_type, description, source in proc_rows:
                pname = (proc_name or "").strip()
                if not pname:
                    continue
                try:
                    param_rows = rows(
                        """
                        SELECT pp.rdb$parameter_name,
                               pp.rdb$parameter_type,
                               f.rdb$field_type
                        FROM rdb$procedure_parameters pp
                        JOIN rdb$fields f ON pp.rdb$field_source = f.rdb$field_name
                        WHERE pp.rdb$procedure_name = ?
                        ORDER BY pp.rdb$parameter_number
                        """,
                        (proc_name,),
                    )
                except Exception as exc:
                    warnings.append(f"Parameter prosedur {pname}: {exc}")
                    param_rows = []
                parameters = [
                    {
                        "name": (pn or "").strip(),
                        "direction": "output" if ptype == 1 else "input",
                        "type": _fb_type_name(ft or 0),
                    }
                    for pn, ptype, ft in param_rows
                ]
                procedures.append(
                    {
                        "name": pname,
                        # 0/NULL = legacy, 1 = selectable, 2 = executable
                        "kind": "selectable" if proc_type == 1 else "executable",
                        "description": (description.strip() if isinstance(description, str) else None),
                        "parameters": parameters,
                        "source": (source if include_sources else None),
                    }
                )
        except Exception as exc:
            warnings.append(f"Stored procedures: {exc}")

        # --- Triggers -----------------------------------------------------
        triggers: list[dict[str, Any]] = []
        try:
            trig_rows = rows(
                """
                SELECT t.rdb$trigger_name,
                       t.rdb$relation_name,
                       t.rdb$trigger_type,
                       t.rdb$trigger_inactive,
                       t.rdb$description,
                       t.rdb$trigger_source
                FROM rdb$triggers t
                WHERE COALESCE(t.rdb$system_flag, 0) = 0
                ORDER BY t.rdb$trigger_name
                """
            )
            _TRIGGER_TYPES = {
                1: "BEFORE INSERT",
                2: "AFTER INSERT",
                3: "BEFORE UPDATE",
                4: "AFTER UPDATE",
                5: "BEFORE DELETE",
                6: "AFTER DELETE",
                17: "ON CONNECT",
                18: "ON DISCONNECT",
                19: "ON TRANSACTION START",
                20: "ON TRANSACTION COMMIT",
                21: "ON TRANSACTION ROLLBACK",
                8192: "BEFORE OR AFTER STATEMENT",
                16384: "BEFORE OR AFTER ROW",
            }
            for tname, trel, ttype, inactive, description, source in trig_rows:
                name = (tname or "").strip()
                if not name:
                    continue
                triggers.append(
                    {
                        "name": name,
                        "table": (trel or "").strip(),
                        "timing": _TRIGGER_TYPES.get(ttype or 0, f"TYPE({ttype})"),
                        "active": not inactive,
                        "description": (description.strip() if isinstance(description, str) else None),
                        "source": (source if include_sources else None),
                    }
                )
        except Exception as exc:
            warnings.append(f"Triggers: {exc}")

        # --- Indexes -------------------------------------------------------
        idx_map: dict[str, dict[str, Any]] = {}
        try:
            idx_rows = rows(
                """
                SELECT i.rdb$index_name,
                       i.rdb$relation_name,
                       i.rdb$unique_flag,
                       i.rdb$index_type,
                       s.rdb$field_name
                FROM rdb$indices i
                LEFT JOIN rdb$index_segments s ON s.rdb$index_name = i.rdb$index_name
                WHERE COALESCE(i.rdb$system_flag, 0) = 0
                  AND i.rdb$index_name NOT LIKE 'RDB$%'
                ORDER BY i.rdb$index_name, s.rdb$field_position
                """
            )
            for iname, irel, unique_flag, itype, seg_field in idx_rows:
                name = (iname or "").strip()
                if not name:
                    continue
                item = idx_map.setdefault(
                    name,
                    {
                        "name": name,
                        "table": (irel or "").strip(),
                        "unique": bool(unique_flag),
                        "descending": bool(itype),
                        "columns": [],
                    },
                )
                if seg_field:
                    item["columns"].append((seg_field or "").strip())
        except Exception as exc:
            warnings.append(f"Indexes: {exc}")

        # --- Generators / sequences ---------------------------------------
        generators: list[dict[str, Any]] = []
        try:
            gen_rows = rows(
                """
                SELECT g.rdb$generator_name, g.rdb$initial_value
                FROM rdb$generators g
                WHERE COALESCE(g.rdb$system_flag, 0) = 0
                  AND g.rdb$generator_name NOT LIKE 'RDB$%'
                ORDER BY g.rdb$generator_name
                """
            )
            generators = [
                {"name": (g or "").strip(), "initial_value": init}
                for g, init in gen_rows
                if (g or "").strip()
            ]
        except Exception as exc:
            warnings.append(f"Generators: {exc}")

        # --- Exceptions ----------------------------------------------------
        # Catatan: kolom pesan di RDB$EXCEPTIONS bernama RDB$MESSAGE
        # (bukan RDB$EXCEPTION_MESSAGE).
        exceptions: list[dict[str, Any]] = []
        try:
            exc_rows = rows(
                """
                SELECT e.rdb$exception_name, e.rdb$message
                FROM rdb$exceptions e
                WHERE COALESCE(e.rdb$system_flag, 0) = 0
                ORDER BY e.rdb$exception_name
                """
            )
            exceptions = [
                {"name": (n or "").strip(), "message": (m.strip() if isinstance(m, str) else None)}
                for n, m in exc_rows
                if (n or "").strip()
            ]
        except Exception as exc:
            warnings.append(f"Exceptions: {exc}")

        # --- Domains (user-defined) ---------------------------------------
        domains: list[dict[str, Any]] = []
        try:
            dom_rows = rows(
                """
                SELECT d.rdb$field_name, d.rdb$field_type, d.rdb$field_length,
                       d.rdb$null_flag, d.rdb$description
                FROM rdb$fields d
                WHERE COALESCE(d.rdb$system_flag, 0) = 0
                ORDER BY d.rdb$field_name
                """
            )
            domains = [
                {
                    "name": (n or "").strip(),
                    "type": _fb_type_name(t or 0),
                    "size": length,
                    "nullable": null_flag in (None, 0),
                    "description": (desc.strip() if isinstance(desc, str) else None),
                }
                for n, t, length, null_flag, desc in dom_rows
                if (n or "").strip()
            ]
        except Exception as exc:
            warnings.append(f"Domains: {exc}")

        all_objects = [
            {"name": t["name"], "type": "table"} for t in tables
        ] + [{"name": v["name"], "type": "view"} for v in views]

        return {
            "ok": True,
            "database": entry.get("name"),
            "label": entry.get("label"),
            "type": "firebird",
            "path": str(path),
            "engine": "Firebird",
            "totals": {
                "tables": len(tables),
                "views": len(views),
                "columns": total_columns,
                "procedures": len(procedures),
                "triggers": len(triggers),
                "indexes": len(idx_map),
                "generators": len(generators),
                "exceptions": len(exceptions),
                "domains": len(domains),
            },
            "tables": tables,
            "views": views,
            "procedures": procedures,
            "triggers": triggers,
            "indexes": list(idx_map.values()),
            "generators": generators,
            "exceptions": exceptions,
            "domains": domains,
            "warnings": warnings,
            "discovered_tools": _suggest_tools(all_objects),
        }
    except Exception as exc:  # pragma: no cover - tergantung environment
        return {
            "ok": False,
            "database": entry.get("name"),
            "type": "firebird",
            "error": f"Gagal memindai skema Firebird: {exc}",
        }
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:  # pragma: no cover
                pass


# ---------------------------------------------------------------------------
# SQLite scanner
# ---------------------------------------------------------------------------


def _scan_sqlite(entry: dict[str, Any], include_sources: bool) -> dict[str, Any]:
    path = Path(str(entry.get("path", ""))).expanduser()
    if not path.exists():
        return {
            "ok": False,
            "database": entry.get("name"),
            "type": "sqlite",
            "error": f"File database tidak ditemukan: {path}",
        }
    try:
        conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=10)
        conn.row_factory = sqlite3.Row
        cur = conn.cursor()

        obj_rows = cur.execute(
            """
            SELECT type, name, sql
            FROM sqlite_master
            WHERE name NOT LIKE 'sqlite_%'
            ORDER BY type, name
            """
        ).fetchall()

        tables: list[dict[str, Any]] = []
        views: list[dict[str, Any]] = []
        triggers: list[dict[str, Any]] = []
        indexes: list[dict[str, Any]] = []
        total_columns = 0

        for row in obj_rows:
            obj_type, name, sql = row["type"], row["name"], row["sql"]
            if obj_type == "table":
                col_rows = cur.execute(f'PRAGMA table_info("{name}")').fetchall()
                columns = [
                    {
                        "name": c["name"],
                        "type": c["type"],
                        "nullable": not c["notnull"],
                        "default": c["dflt_value"],
                        "primary_key": bool(c["pk"]),
                    }
                    for c in col_rows
                ]
                total_columns += len(columns)
                try:
                    row_count = cur.execute(f'SELECT COUNT(*) FROM "{name}"').fetchone()[0]
                except Exception:
                    row_count = None
                tables.append(
                    {
                        "name": name,
                        "columns": columns,
                        "column_count": len(columns),
                        "row_count": row_count,
                        "sql": sql if include_sources else None,
                    }
                )
            elif obj_type == "view":
                col_rows = cur.execute(f'PRAGMA table_info("{name}")').fetchall()
                columns = [
                    {"name": c["name"], "type": c["type"], "nullable": not c["notnull"]}
                    for c in col_rows
                ]
                total_columns += len(columns)
                views.append(
                    {
                        "name": name,
                        "columns": columns,
                        "column_count": len(columns),
                        "sql": sql if include_sources else None,
                    }
                )
            elif obj_type == "trigger":
                table_m = re.search(r"ON\s+([A-Za-z0-9_]+)", sql or "", re.IGNORECASE)
                timing_m = re.search(
                    r"\b(BEFORE|AFTER)\s+(INSERT|UPDATE|DELETE)\b",
                    sql or "",
                    re.IGNORECASE,
                )
                triggers.append(
                    {
                        "name": name,
                        "table": table_m.group(1) if table_m else None,
                        "timing": (
                            f"{timing_m.group(1).upper()} {timing_m.group(2).upper()}"
                            if timing_m
                            else None
                        ),
                        "active": True,  # SQLite tidak punya flag disable trigger
                        "source": sql if include_sources else None,
                    }
                )
            elif obj_type == "index":
                idx_info = cur.execute(f'PRAGMA index_info("{name}")').fetchall()
                unique = cur.execute(f'PRAGMA index_list("{name}")').fetchall()
                is_unique = any(r["unique"] for r in unique if r["name"] == name)
                indexes.append(
                    {
                        "name": name,
                        "table": None,
                        "unique": is_unique,
                        "columns": [r["name"] for r in idx_info],
                    }
                )

        # SQLite: foreign keys per tabel
        for t in tables:
            fk_rows = cur.execute(f'PRAGMA foreign_key_list("{t["name"]}")').fetchall()
            t["foreign_keys"] = [
                {
                    "columns": [r["from"]],
                    "references_table": r["table"],
                    "references_columns": [r["to"]],
                    "on_delete": r["on_delete"],
                    "on_update": r["on_update"],
                }
                for r in fk_rows
            ]

        conn.close()

        all_objects = [{"name": t["name"], "type": "table"} for t in tables] + [
            {"name": v["name"], "type": "view"} for v in views
        ]

        return {
            "ok": True,
            "database": entry.get("name"),
            "label": entry.get("label"),
            "type": "sqlite",
            "path": str(path),
            "engine": "SQLite",
            "totals": {
                "tables": len(tables),
                "views": len(views),
                "columns": total_columns,
                "procedures": 0,  # SQLite tidak mendukung stored procedure
                "triggers": len(triggers),
                "indexes": len(indexes),
                "generators": 0,
                "exceptions": 0,
                "domains": 0,
            },
            "tables": tables,
            "views": views,
            "procedures": [],
            "triggers": triggers,
            "indexes": indexes,
            "generators": [],
            "exceptions": [],
            "domains": [],
            "discovered_tools": _suggest_tools(all_objects),
            "note": "SQLite tidak memiliki stored procedure; lihat `triggers` untuk logika prosedural.",
        }
    except Exception as exc:  # pragma: no cover - tergantung environment
        return {
            "ok": False,
            "database": entry.get("name"),
            "type": "sqlite",
            "error": f"Gagal memindai skema SQLite: {exc}",
        }


# ---------------------------------------------------------------------------
# API publik
# ---------------------------------------------------------------------------


def scan_database_schema(
    database: str,
    include_sources: bool = False,
    hotel: str | None = None,
) -> dict[str, Any]:
    """Pindai skema database terdaftar (tabel, view, SP, trigger, index, ...).

    `include_sources=True` menyertakan DDL/source prosedur & trigger
    (Firebird: RDB$PROCEDURE_SOURCE / RDB$TRIGGER_SOURCE; SQLite: SQL asli).
    """
    entry = get_database(database, hotel)
    status = database_status(entry)
    if status["file_exists"] is False:
        return {
            "ok": False,
            "database": entry["name"],
            "hotel": entry.get("hotel", ""),
            "type": entry["type"],
            "error": status.get("driver_error") or f"File database tidak ditemukan: {entry['path']}",
        }
    if entry["type"] == "firebird":
        result = _scan_firebird(entry, include_sources=include_sources)
    else:
        result = _scan_sqlite(entry, include_sources=include_sources)
    result["database"] = entry["name"]
    result["hotel"] = entry.get("hotel", "")
    if result.get("ok"):
        result["status"] = status
        result["analytics_hints"] = _build_analytics_hints(
            list(result.get("tables", [])) + list(result.get("views", []))
        )
    return result


def describe_database_table(
    database: str,
    table: str,
    hotel: str | None = None,
) -> dict[str, Any]:
    """Detail satu tabel/view: kolom, indeks, foreign key, dan jumlah baris."""
    schema = scan_database_schema(database, include_sources=False, hotel=hotel)
    if not schema.get("ok"):
        return schema
    key = table.strip().lower()
    for obj in list(schema.get("tables", [])) + list(schema.get("views", [])):
        if obj["name"].lower() == key:
            related_indexes = [
                i for i in schema.get("indexes", []) if (i.get("table") or "").lower() == key
            ]
            related_triggers = [
                t for t in schema.get("triggers", []) if (t.get("table") or "").lower() == key
            ]
            return {
                "ok": True,
                "database": schema.get("database"),
                "hotel": schema.get("hotel", ""),
                "type": schema.get("type"),
                "object": obj,
                "indexes": related_indexes,
                "triggers": related_triggers,
            }
    available = [o["name"] for o in list(schema.get("tables", [])) + list(schema.get("views", []))]
    return {
        "ok": False,
        "database": schema.get("database"),
        "hotel": schema.get("hotel", ""),
        "error": f"Tabel/view '{table}' tidak ditemukan.",
        "available_objects": available[:100],
    }


def run_read_query(
    database: str,
    sql: str,
    params: tuple[Any, ...] | list[Any] | None = None,
    max_rows: int = 200,
    hotel: str | None = None,
) -> dict[str, Any]:
    """Run one SELECT statement against a registered database."""
    entry = get_database(database, hotel)
    status = database_status(entry)
    if status["file_exists"] is False:
        return {
            "ok": False,
            "database": entry["name"],
            "hotel": entry.get("hotel", ""),
            "error": status.get("driver_error") or f"File database tidak ditemukan: {entry['path']}",
        }

    try:
        stripped = validate_select_sql(sql)
    except ValueError as exc:
        return {
            "ok": False,
            "database": entry["name"],
            "hotel": entry.get("hotel", ""),
            "error": str(exc),
        }

    limit = max(1, min(int(max_rows or 200), 1000))
    p = tuple(params) if params else ()

    if entry["type"] == "sqlite":
        try:
            conn = sqlite3.connect(f"file:{Path(entry['path']).expanduser()}?mode=ro", uri=True, timeout=10)
            conn.row_factory = sqlite3.Row
            cur = conn.cursor()
            cur.execute(stripped, p)
            fetched = cur.fetchall() if cur.description else []
            columns = [d[0] for d in cur.description] if cur.description else []
            data = [dict(_json_safe(dict(r))) for r in fetched[:limit]]
            truncated = len(fetched) > limit
            conn.close()
            result = {
                "ok": True,
                "database": entry["name"],
                "hotel": entry.get("hotel", ""),
                "type": "sqlite",
                "sql": stripped,
                "columns": columns,
                "row_count": len(data),
                "truncated": truncated,
                "data": data,
            }
            return _add_loss_found_status_labels(result, stripped)
        except Exception as exc:
            return {
                "ok": False,
                "database": entry["name"],
                "hotel": entry.get("hotel", ""),
                "error": str(exc),
                "data": [],
            }

    # firebird
    from hotel_mcp.firebird_db import query_gdb

    result = query_gdb(
        entry["path"],
        stripped,
        p or None,
        user=entry.get("user") or None,
        password=entry.get("password") or None,
    )
    if result.get("ok"):
        data = result.get("data", [])
        result["truncated"] = len(data) > limit
        result["data"] = data[:limit]
        result["row_count"] = len(result["data"])
        result["database"] = entry["name"]
        result["hotel"] = entry.get("hotel", "")
        result["type"] = "firebird"
    else:
        result["database"] = entry["name"]
        result["hotel"] = entry.get("hotel", "")
    return _add_loss_found_status_labels(result, stripped)


def get_fo_business_date(database: str = "fo", hotel: str | None = None) -> dict[str, Any]:
    """Read the authoritative hotel business date from the selected FO database."""
    result = run_read_query(
        database, "SELECT FOSYSDATE FROM FOSYSPARAM", max_rows=1, hotel=hotel
    )
    selected_hotel = result.get("hotel", hotel or "")
    if not result.get("ok"):
        return {
            "ok": False,
            "database": database,
            "hotel": selected_hotel,
            "source": "FOSYSPARAM.FOSYSDATE",
            "error": result.get("error", "Gagal membaca FOSYSPARAM.FOSYSDATE."),
        }

    rows = result.get("data", [])
    if not rows:
        return {
            "ok": False,
            "database": database,
            "hotel": selected_hotel,
            "source": "FOSYSPARAM.FOSYSDATE",
            "error": "FOSYSPARAM tidak memiliki nilai FOSYSDATE.",
        }

    row = rows[0]
    date_value = next(
        (value for key, value in row.items() if str(key).upper() == "FOSYSDATE"),
        None,
    )
    if isinstance(date_value, datetime):
        business_date = date_value.date()
    elif isinstance(date_value, date):
        business_date = date_value
    elif isinstance(date_value, str):
        try:
            business_date = date.fromisoformat(date_value.strip()[:10])
        except ValueError:
            return {
                "ok": False,
                "database": database,
                "hotel": selected_hotel,
                "source": "FOSYSPARAM.FOSYSDATE",
                "error": f"Nilai FOSYSPARAM.FOSYSDATE tidak valid: {date_value!r}.",
            }
    else:
        return {
            "ok": False,
            "database": database,
            "hotel": selected_hotel,
            "source": "FOSYSPARAM.FOSYSDATE",
            "error": "FOSYSPARAM.FOSYSDATE kosong atau bukan nilai tanggal yang valid.",
        }

    return {
        "ok": True,
        "database": database,
        "hotel": selected_hotel,
        "source": "FOSYSPARAM.FOSYSDATE",
        "business_date": business_date.isoformat(),
    }


def get_fo_room_list(database: str = "fo", hotel: str | None = None) -> dict[str, Any]:
    """Read the live FO room catalog from the selected FO database's FOROOM."""
    result = run_read_query(
        database,
        """
        SELECT ROOM, STATUS_FO, STATUS_HK, STATUS_HKFO, ROOMTYPE, SECTION,
               MAXPAX, FLAG_OUT_OF_SERVICE
        FROM FOROOM
        ORDER BY ROOM
        """,
        max_rows=1000,
        hotel=hotel,
    )
    selected_hotel = result.get("hotel", hotel or "")
    if not result.get("ok"):
        return {
            "ok": False,
            "database": database,
            "hotel": selected_hotel,
            "source": "FOROOM",
            "error": result.get("error", "Gagal membaca daftar kamar dari FOROOM."),
        }

    rooms = []
    for row in result.get("data", []):
        room = dict(row)
        status_fo = str(room.get("STATUS_FO") or "").strip()
        status_hk = str(room.get("STATUS_HK") or "").strip()
        room["STATUS"] = f"{status_fo}{status_hk}"
        room["HK"] = room.get("STATUS_HKFO")
        rooms.append(room)

    return {
        "ok": True,
        "database": database,
        "hotel": selected_hotel,
        "source": "FOROOM",
        "row_count": len(rooms),
        "rooms": rooms,
    }
