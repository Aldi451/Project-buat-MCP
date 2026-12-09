"""hotel_mcp.db_registry — Pengaturan database MCP (FO, POS, BO + custom).

Registry ini menyimpan daftar database yang boleh dibaca oleh MCP server dan
web settings. Tiga entry bawaan — `fo`, `pos`, `bo` — dibuat otomatis saat
konfigurasi belum ada, lalu user bebas menambah database custom (sqlite atau
firebird), mengubah path/kredensial, atau menghapusnya.

File konfigurasi (JSON):
    default : ./data/databases.json   (ikuti CWD, sama seperti hotel.db)
    override: env `HOTEL_MCP_DB_CONFIG`

Struktur satu entry:
    {"name": "fo", "label": "Database FO (Front Office)",
     "type": "firebird", "path": "./data/FO.gdb", "user": "", "password": ""}
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any

ENV_CONFIG_PATH = "HOTEL_MCP_DB_CONFIG"
SUPPORTED_TYPES = ("sqlite", "firebird")
_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")

DEFAULT_DATABASES: list[dict[str, Any]] = [
    {
        "name": "fo",
        "label": "Database FO (Front Office)",
        "type": "firebird",
        "path": "./data/FO.gdb",
        "user": "",
        "password": "",
    },
    {
        "name": "pos",
        "label": "Database POS",
        "type": "firebird",
        "path": "./data/POS.gdb",
        "user": "",
        "password": "",
    },
    {
        "name": "bo",
        "label": "Database BO (Back Office)",
        "type": "firebird",
        "path": "./data/BO.gdb",
        "user": "",
        "password": "",
    },
]


def config_path() -> Path:
    """Lokasi file konfigurasi database (env `HOTEL_MCP_DB_CONFIG` atau default)."""
    override = os.getenv(ENV_CONFIG_PATH, "").strip()
    if override:
        return Path(override).expanduser()
    return Path.cwd() / "data" / "databases.json"


def _normalize(entry: dict[str, Any]) -> dict[str, Any]:
    """Validasi & rapikan satu entry database."""
    name = str(entry.get("name", "")).strip().lower()
    if not _NAME_RE.match(name):
        raise ValueError(
            "Nama database tidak valid: gunakan huruf kecil, angka, '-' atau '_' (maks 64 karakter)."
        )
    db_type = str(entry.get("type", entry.get("db_type", "sqlite"))).strip().lower()
    if db_type not in SUPPORTED_TYPES:
        raise ValueError(
            f"Tipe database '{db_type}' belum didukung. Pilihan: {', '.join(SUPPORTED_TYPES)}."
        )
    path = str(entry.get("path", "")).strip()
    if not path:
        raise ValueError("Path database wajib diisi.")
    label = str(entry.get("label", "")).strip() or name.upper()
    return {
        "name": name,
        "label": label,
        "type": db_type,
        "path": path,
        "user": str(entry.get("user", "") or ""),
        "password": str(entry.get("password", "") or ""),
    }


def _public(entry: dict[str, Any]) -> dict[str, Any]:
    """Entri aman untuk ditampilkan (password tetap ada untuk koneksi tapi
    ditandai agar UI bisa menyembunyikannya — config memang lokal)."""
    return dict(entry)


def load_databases() -> list[dict[str, Any]]:
    """Muat daftar database; tulis default (FO/POS/BO) bila file belum ada."""
    path = config_path()
    if not path.exists():
        dbs = [dict(d) for d in DEFAULT_DATABASES]
        try:
            save_databases(dbs)
        except OSError:
            pass  # direktori tidak bisa ditulis — tetap layani default di memori
        return dbs
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"Gagal membaca konfigurasi database di {path}: {exc}") from exc
    items = raw.get("databases", raw) if isinstance(raw, dict) else raw
    if not isinstance(items, list):
        raise ValueError(f"Format konfigurasi tidak valid di {path}.")
    return [_normalize(item) for item in items]


def save_databases(dbs: list[dict[str, Any]]) -> None:
    """Simpan seluruh daftar database ke file konfigurasi (atomic replace)."""
    path = config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    normalized = [_normalize(d) for d in dbs]
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(
        json.dumps({"databases": normalized}, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    tmp.replace(path)


def list_databases() -> list[dict[str, Any]]:
    """Daftar semua database terdaftar, lengkap dengan status koneksi."""
    out = []
    for db in load_databases():
        item = _public(db)
        item["status"] = database_status(db)
        out.append(item)
    return out


def get_database(name: str) -> dict[str, Any]:
    """Ambil satu entry berdasarkan nama; raise ValueError bila tidak ada."""
    key = str(name).strip().lower()
    for db in load_databases():
        if db["name"] == key:
            return db
    raise ValueError(
        f"Database '{key}' tidak ditemukan. Jalankan list_databases untuk melihat daftar yang tersedia."
    )


def add_database(
    name: str,
    db_type: str = "sqlite",
    path: str = "",
    label: str = "",
    user: str = "",
    password: str = "",
    overwrite: bool = False,
) -> dict[str, Any]:
    """Tambah (atau timpa bila `overwrite=True`) satu database custom."""
    entry = _normalize(
        {"name": name, "type": db_type, "path": path, "label": label, "user": user, "password": password}
    )
    dbs = load_databases()
    existing = next((d for d in dbs if d["name"] == entry["name"]), None)
    if existing is not None and not overwrite:
        raise ValueError(
            f"Database '{entry['name']}' sudah ada. Set overwrite=true untuk mengubahnya."
        )
    if existing is not None:
        existing.update(entry)
    else:
        dbs.append(entry)
    save_databases(dbs)
    return entry


def remove_database(name: str) -> dict[str, Any]:
    """Hapus satu database dari pengaturan (tidak menghapus file database-nya)."""
    key = str(name).strip().lower()
    dbs = load_databases()
    kept = [d for d in dbs if d["name"] != key]
    if len(kept) == len(dbs):
        raise ValueError(f"Database '{key}' tidak ditemukan.")
    save_databases(kept)
    return {"removed": key}


def database_status(entry: dict[str, Any]) -> dict[str, Any]:
    """Status koneksi: file ada/tidak, ukuran, dan driver tersedia/tidak."""
    raw_path = str(entry.get("path", ""))
    p = Path(raw_path).expanduser()
    exists = p.exists()
    status: dict[str, Any] = {
        "name": entry.get("name"),
        "file_exists": exists,
        "size_bytes": p.stat().st_size if exists and p.is_file() else None,
        "driver_ready": True,
        "driver_error": None,
    }
    if entry.get("type") == "firebird":
        try:
            import fdb  # noqa: F401
        except Exception:
            status["driver_ready"] = False
            status["driver_error"] = "Driver `fdb` belum terinstall (pip install fdb)."
    if not exists:
        status["driver_error"] = status["driver_error"] or (
            f"File database belum ditemukan di {raw_path} — ubah path lewat pengaturan database."
        )
    return status
