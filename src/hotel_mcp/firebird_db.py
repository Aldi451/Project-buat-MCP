"""Firebird GDB database support for hotel-mcp.

Memperkenalkan koneksi ke database Firebird (file .gdb / .fb) sebagai
sumber data tambahan bagi MCP server hotel. Modul ini sengaja dibuat
*opsional* — pakai driver `fdb` jika terinstall, jika tidak fitur akan
dengan baik degradasi dan menampilkan pesan yang jelas.

Fitur utama:
- FirebirdStorage: koneksi & query ke file .gdb / .fb
- discover_gdb_schema(): mempelajari skema GDB (tabel, kolom, tipe, constraint)
- infer_mcp_tools_from_schema(): menebak API/MCP tool apa saja yang dibutuhkan
  berdasarkan skema yang ditemukan, agar bisa dikembangkan ke hotel-mcp
"""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from hotel_mcp.db_registry import is_remote_firebird_dsn
from hotel_mcp.sql_readonly import validate_select_sql


# ---------------------------------------------------------------------------
# Optional driver: fdb (Firebird SQL driver for Python)
# ---------------------------------------------------------------------------
try:
    import fdb  # type: ignore

    _FDB_AVAILABLE = True
except Exception:  # pragma: no cover - depends on environment
    fdb = None  # type: ignore
    _FDB_AVAILABLE = False


DEFAULT_GDB_PATH = Path.cwd() / "data" / "hotel.gdb"


# ---------------------------------------------------------------------------
# Helper: ubah nilai Firebird (termasuk bytes) menjadi JSON-serializable
# ---------------------------------------------------------------------------


def _json_safe(value: Any) -> Any:
    """Ubah nilai dari Firebird agar bisa di-serialize ke JSON.

    Firebird bisa mengembalikan `bytes` (misal BLOB, binary, atau tipe
    biner lainnya). Ubah jadi string base64 agar aman untuk JSON.
    """
    if isinstance(value, bytes):
        import base64

        return base64.b64encode(value).decode("ascii")
    if isinstance(value, memoryview):
        return _json_safe(bytes(value))
    if isinstance(value, bytearray):
        return _json_safe(bytes(value))
    if isinstance(value, dict):
        return {k: _json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(v) for v in value]
    return value


@dataclass
class GdbColumn:
    """Informasi satu kolom dalam tabel Firebird."""

    name: str
    type: str
    type_code: int
    size: int | None = None
    precision: int | None = None
    scale: int | None = None
    nullable: bool = True
    default: str | None = None
    description: str | None = None


@dataclass
class GdbTable:
    """Informasi satu tabel dalam database Firebird."""

    name: str
    columns: list[GdbColumn] = field(default_factory=list)
    row_count: int | None = None
    description: str | None = None


@dataclass
class GdbSchema:
    """Hasil pemindaian skema database Firebird."""

    path: str
    tables: list[GdbTable] = field(default_factory=list)
    total_tables: int = 0
    total_columns: int = 0
    discovered_tools: list[dict[str, Any]] = field(default_factory=list)
    error: str | None = None


# ---------------------------------------------------------------------------
# Mapping tipe Firebird -> deskripsi manusia & tipe JSON Schema sederhana
# ---------------------------------------------------------------------------
_FIREBIRD_TYPE_MAP = {
    7: ("SMALLINT", "integer"),
    8: ("INTEGER", "integer"),
    10: ("FLOAT", "number"),
    12: ("DATE", "string"),
    13: ("TIME", "string"),
    14: ("CHAR", "string"),
    16: ("INT64", "integer"),
    27: ("DOUBLE", "number"),
    35: ("TIMESTAMP", "string"),
    37: ("VARCHAR", "string"),
    40: ("CSTRING", "string"),
    45: ("BLOB_ID", "string"),
    261: ("BLOB", "string"),
}


def _fb_type_name(code: int) -> str:
    return _FIREBIRD_TYPE_MAP.get(code, (f"UNKNOWN({code})", "string"))[0]


def _fb_json_type(code: int) -> str:
    return _FIREBIRD_TYPE_MAP.get(code, ("", "string"))[1]


# ---------------------------------------------------------------------------
# FirebirdStorage
# ---------------------------------------------------------------------------


class FirebirdStorage:
    """Koneksi dan operasi baca pada database Firebird (.gdb / .fb)."""

    def __init__(
        self,
        gdb_path: str | Path | None = None,
        user: str | None = None,
        password: str | None = None,
    ) -> None:
        raw_path = str(gdb_path or DEFAULT_GDB_PATH).strip()
        self._remote = is_remote_firebird_dsn(raw_path)
        self.gdb_path = None if self._remote else Path(raw_path).expanduser()
        self._dsn = raw_path if self._remote else str(self.gdb_path.resolve())
        self._user = user
        self._password = password
        self._conn = None

    # -- connection ---------------------------------------------------------

    def connect(self) -> None:
        """Buka koneksi ke file GDB. Gagal dengan pesan jelas jika `fdb` tidak ada."""
        if not _FDB_AVAILABLE:
            raise RuntimeError(
                f"Driver Firebird (`fdb`) tidak terinstall pada Python ini: {sys.executable}\n"
                "Instal dengan: pip install fdb\n"
                "Pastikan server uvicorn dijalankan dengan Python yang SAMA tempat lo install fdb.\n"
                "Contoh: .venv\\Scripts\\python.exe -m uvicorn hotel_mcp.web:create_web_app --factory --port 8850"
            )
        if self.gdb_path is not None and not self.gdb_path.exists():
            raise FileNotFoundError(f"File GDB tidak ditemukan: {self.gdb_path}")
        import fdb as _fdb

        connect_kwargs = {"dsn": self._dsn, "charset": "UTF-8"}
        if self._user:
            connect_kwargs["user"] = self._user
        if self._password:
            connect_kwargs["password"] = self._password

        self._conn = _fdb.connect(**connect_kwargs)

    def close(self) -> None:
        if self._conn is not None:
            try:
                self._conn.close()
            finally:
                self._conn = None

    def __enter__(self) -> "FirebirdStorage":
        self.connect()
        return self

    def __exit__(self, *exc: Any) -> None:
        self.close()

    def _cursor(self):
        if self._conn is None:
            self.connect()
        assert self._conn is not None
        return self._conn.cursor()

    # -- schema discovery ----------------------------------------------------

    def discover_schema(self) -> GdbSchema:
        """Pindai skema database Firebird: tabel, kolom, tipe, dan estimasi baris.

        Hasilnya mencakup `discovered_tools` — daftar saran MCP tool yang
        dibutuhkan berdasarkan tabel yang ditemukan, agar bisa dikembangkan
        ke hotel-mcp.
        """
        schema = GdbSchema(path=self._dsn)

        if not _FDB_AVAILABLE:
            schema.error = (
                f"Driver Firebird (`fdb`) tidak terinstall pada Python ini: {sys.executable}\n"
                "Instal dengan: pip install fdb\n"
                "Pastikan server uvicorn dijalankan dengan Python yang SAMA tempat lo install fdb."
            )
            return schema

        try:
            self.connect()
        except Exception as exc:  # pragma: no cover - depends on environment
            schema.error = f"Gagal terkoneksi ke GDB: {exc}"
            return schema

        try:
            cur = self._cursor()

            # Ambil daftar tabel dari RDB$RELATIONS (tabel sistem Firebird)
            cur.execute(
                """
                SELECT r.rdb$relation_name
                FROM rdb$relations r
                WHERE r.rdb$system_flag = 0
                  AND r.rdb$relation_name NOT LIKE 'RDB$%'
                ORDER BY r.rdb$relation_name
                """
            )
            table_names = [row[0].strip() for row in cur.fetchall() if row[0]]

            for tname in table_names:
                table = GdbTable(name=tname)

                # Kolom dari RDB$RELATION_FIELDS + RDB$FIELDS
                cur.execute(
                    """
                    SELECT rf.rdb$field_name,
                           f.rdb$field_type,
                           f.rdb$field_length,
                           f.rdb$field_precision,
                           f.rdb$field_scale,
                           rf.rdb$null_flag,
                           f.rdb$default_value
                    FROM rdb$relation_fields rf
                    JOIN rdb$fields f ON rf.rdb$field_source = f.rdb$field_name
                    WHERE rf.rdb$relation_name = ?
                    ORDER BY rf.rdb$field_position
                    """,
                    (tname,),
                )
                for row in cur.fetchall():
                    col_name = row[0].strip() if row[0] else ""
                    type_code = row[1] if row[1] is not None else 0
                    size = row[2] if row[2] is not None else None
                    precision = row[3] if row[3] is not None else None
                    scale = row[4] if row[4] is not None else None
                    nullable = row[5] is None or row[5] == 0
                    default_val = row[6].strip() if row[6] else None
                    type_name, json_type = _fb_type_name(type_code), _fb_json_type(type_code)

                    table.columns.append(
                        GdbColumn(
                            name=col_name,
                            type=type_name,
                            type_code=type_code,
                            size=size,
                            precision=precision,
                            scale=scale,
                            nullable=nullable,
                            default=default_val,
                        )
                    )

                # Estimasi jumlah baris
                try:
                    cur.execute(f"SELECT COUNT(*) FROM {tname}")
                    table.row_count = cur.fetchone()[0]
                except Exception:
                    table.row_count = None

                schema.tables.append(table)
                schema.total_tables += 1
                schema.total_columns += len(table.columns)

            # Inferensi MCP tool dari skema
            schema.discovered_tools = infer_mcp_tools_from_schema(schema.tables)

        finally:
            self.close()

        return schema


# ---------------------------------------------------------------------------
# Inferensi MCP tool dari skema Firebird
# ---------------------------------------------------------------------------


def infer_mcp_tools_from_schema(tables: list[GdbTable]) -> list[dict[str, Any]]:
    """Menebak MCP tool apa saja yang dibutuhkan berdasarkan skema Firebird.

    Setiap tabel yang cocok dengan konsep hotel (kamar, tamu, booking, invoice,
    pembayaran, dll.) akan menghasilkan saran tool read + write. Hasilnya bisa
    digunakan sebagai acuan saat mengembangkan fitur baru ke hotel-mcp.
    """
    tools: list[dict[str, Any]] = []

    # Mapping nama tabel Firebird -> konsep hotel & tool yang disarankan
    table_hints = {
        "ROOM": ("Kamar", "fo_query", ["room_number", "room_type", "status", "rate"]),
        "ROOMS": ("Kamar", "fo_query", ["room_number", "room_type", "status", "rate"]),
        "GUEST": ("Tam", "fo_query", ["guest_name", "phone", "address", "id"]),
        "GUESTS": ("Tam", "fo_query", ["guest_name", "phone", "address", "id"]),
        "CUSTOMER": ("Tam", "fo_query", ["customer_name", "phone", "address"]),
        "BOOKING": ("Reservasi", "fo_query", ["booking_code", "guest", "room", "check_in", "check_out"]),
        "BOOKINGS": ("Reservasi", "fo_query", ["booking_code", "guest", "room", "check_in", "check_out"]),
        "RESERVATION": ("Reservasi", "fo_query", ["reservation_id", "guest_name", "room_number", "check_in", "check_out"]),
        "INVOICE": ("Tagihan / Invoice", "fo_query", ["invoice_no", "booking_code", "amount", "status"]),
        "INVOICES": ("Tagihan / Invoice", "fo_query", ["invoice_no", "booking_code", "amount", "status"]),
        "PAYMENT": ("Pembayaran", "fo_query", ["payment_id", "invoice_no", "amount", "method", "date"]),
        "PAYMENTS": ("Pembayaran", "fo_query", ["payment_id", "invoice_no", "amount", "method", "date"]),
        "CHARGE": ("Extra Charge", "fo_query", ["charge_id", "booking_code", "category", "amount"]),
        "CHARGES": ("Extra Charge", "fo_query", ["charge_id", "booking_code", "category", "amount"]),
        "HOUSEKEEPING": ("Housekeeping", "hk_query", ["room_number", "status", "assigned_to"]),
        "HK": ("Housekeeping", "hk_query", ["room_number", "status", "assigned_to"]),
        "AR": ("Account Receivable", "ar_query", ["invoice_no", "customer", "amount_due", "due_date"]),
        "AP": ("Account Payable", "ap_query", ["invoice_no", "supplier", "amount_due", "due_date"]),
        "GL": ("General Ledger", "gl_query", ["account_code", "description", "debit", "credit", "date"]),
        "POS": ("POS / F&B", "pos_query", ["trans_no", "item", "amount", "date"]),
        "INVENTORY": ("Inventory / Stok", "inventory_query", ["item_code", "item_name", "qty_on_hand", "price"]),
        "ENGINEERING": ("Engineering / Maintenance", "engineering_query", ["ticket_id", "room_number", "issue", "status"]),
        "IT": ("IT Support", "it_query", ["ticket_id", "user", "issue", "status"]),
    }

    for table in tables:
        tname_upper = table.name.upper()
        matched = None
        for hint, (label, tool_group, key_cols) in table_hints.items():
            if hint in tname_upper:
                matched = (label, tool_group, key_cols)
                break

        if not matched:
            # Tabel generik — saran tool query generik
            tools.append(
                {
                    "table": table.name,
                    "label": f"Data {table.name}",
                    "suggested_tool": f"{table.name.lower()}_query",
                    "tool_group": "generic",
                    "key_columns": [c.name for c in table.columns[:5]],
                    "columns": [c.name for c in table.columns],
                    "row_count": table.row_count,
                    "read_only": True,
                    "reason": "Tabel generik — disarankan tool query baca saja.",
                }
            )
            continue

        label, tool_group, key_cols = matched
        tools.append(
            {
                "table": table.name,
                "label": label,
                "suggested_tool": f"{tool_group}_{table.name.lower()}",
                "tool_group": tool_group,
                "key_columns": [c for c in key_cols if c in [col.name for col in table.columns]],
                "columns": [c.name for c in table.columns],
                "row_count": table.row_count,
                "read_only": False,
                "reason": f"Tabel {label} — disarankan tool baca + tulis ({tool_group}).",
            }
        )

    return tools


# ---------------------------------------------------------------------------
# Query helper
# ---------------------------------------------------------------------------


def query_gdb(
    gdb_path: str | Path,
    sql: str,
    params: tuple[Any, ...] | None = None,
    user: str | None = None,
    password: str | None = None,
) -> dict[str, Any]:
    """Run one read-only SELECT against a Firebird database."""
    try:
        sql = validate_select_sql(sql)
    except ValueError as exc:
        return {"ok": False, "sql": sql, "error": str(exc), "data": [], "columns": [], "row_count": 0}
    storage = FirebirdStorage(gdb_path, user=user, password=password)
    try:
        storage.connect()
        cur = storage._cursor()
        if params:
            cur.execute(sql, params)
        else:
            cur.execute(sql)

        columns = [desc[0] for desc in cur.description] if cur.description else []
        rows = cur.fetchall()
        data = [{col: _json_safe(val) for col, val in zip(columns, row)} for row in rows]

        return {
            "ok": True,
            "sql": sql,
            "columns": columns,
            "row_count": len(data),
            "data": data,
        }
    except Exception as exc:  # pragma: no cover - depends on environment
        return {"ok": False, "sql": sql, "error": str(exc), "data": [], "columns": [], "row_count": 0}
    finally:
        storage.close()


def discover_gdb_schema(
    gdb_path: str | Path,
    user: str | None = None,
    password: str | None = None,
) -> dict[str, Any]:
    """Fungsi turunan: pindai skema GDB dan kembalikan dict (untuk API/MCP)."""
    storage = FirebirdStorage(gdb_path, user=user, password=password)
    try:
        schema = storage.discover_schema()
        return {
            "ok": schema.error is None,
            "path": schema.path,
            "error": schema.error,
            "total_tables": schema.total_tables,
            "total_columns": schema.total_columns,
            "tables": [
                {
                    "name": t.name,
                    "row_count": t.row_count,
                    "columns": [
                        {
                            "name": c.name,
                            "type": c.type,
                            "type_code": c.type_code,
                            "size": c.size,
                            "precision": c.precision,
                            "scale": c.scale,
                            "nullable": c.nullable,
                            "default": c.default,
                        }
                        for c in t.columns
                    ],
                }
                for t in schema.tables
            ],
            "discovered_tools": schema.discovered_tools,
        }
    finally:
        storage.close()


# ---------------------------------------------------------------------------
# CLI sederhana (saat dijalankan langsung)
# ---------------------------------------------------------------------------
if __name__ == "__main__":  # pragma: no cover
    import argparse
    import json

    parser = argparse.ArgumentParser(description="Firebird GDB discovery tool")
    parser.add_argument("gdb_path", help="Path ke file .gdb / .fb")
    parser.add_argument("--discover", action="store_true", help="Pindai skema GDB")
    args = parser.parse_args()

    if args.discover:
        result = discover_gdb_schema(args.gdb_path)
        print(json.dumps(result, indent=2, ensure_ascii=False))
    else:
        print("Gunakan --discover untuk memindai skema GDB.")
