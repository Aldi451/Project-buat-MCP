"""hotel_mcp.db_registry — Per-hotel settings for MCP database connections.

Registry ini menyimpan daftar database yang boleh dibaca oleh MCP server dan
web settings. Setiap koneksi dapat dikelompokkan menurut nama hotel; tiga
entry database FO/POS/BO tetap dibuat otomatis untuk kompatibilitas.

File konfigurasi (JSON):
    default : ./data/databases.json   (ikuti CWD, sama seperti hotel.db)
    override: env `HOTEL_MCP_DB_CONFIG`

Struktur satu entry (nama unik di dalam hotel, boleh berulang antarhotel):
    {"name": "fo", "hotel": "Hotel A", "label": "FO",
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
DEFAULT_HOTELS = ("Hotel A", "Hotel B", "Hotel C")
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
    hotel = str(entry.get("hotel", "") or "").strip()
    return {
        "name": name,
        "label": label,
        "hotel": hotel,
        "type": db_type,
        "path": path,
        "user": str(entry.get("user", "") or ""),
        "password": str(entry.get("password", "") or ""),
    }


def is_remote_firebird_dsn(raw_path: str) -> bool:
    """Return whether a Firebird path is a server DSN rather than a local path."""
    value = raw_path.strip()
    return bool(value and not re.match(r"^[A-Za-z]:[\\/]", value) and ":" in value)


def public_database(entry: dict[str, Any]) -> dict[str, Any]:
    """Entri yang aman ditampilkan tanpa kredensial database."""
    return {key: value for key, value in entry.items() if key != "password"}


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
    normalized = [_normalize(item) for item in items]
    _validate_unique_databases(normalized)
    return normalized


def _database_key(entry: dict[str, Any]) -> tuple[str, str]:
    return (
        str(entry.get("hotel", "")).strip().casefold(),
        str(entry.get("name", "")).strip().lower(),
    )


def _validate_unique_databases(dbs: list[dict[str, Any]]) -> None:
    seen: set[tuple[str, str]] = set()
    for db in dbs:
        key = _database_key(db)
        if key in seen:
            hotel = str(db.get("hotel") or "Belum dikelompokkan")
            raise ValueError(
                f"Database '{db['name']}' sudah terdaftar untuk {hotel}."
            )
        seen.add(key)


def save_databases(dbs: list[dict[str, Any]]) -> None:
    """Simpan seluruh daftar database ke file konfigurasi (atomic replace)."""
    path = config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    normalized = [_normalize(d) for d in dbs]
    _validate_unique_databases(normalized)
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
        item = public_database(db)
        item["status"] = database_status(db)
        out.append(item)
    return out


def get_database(name: str, hotel: str | None = None) -> dict[str, Any]:
    """Resolve a database by name and optional hotel; reject ambiguous names."""
    key = str(name).strip().lower()
    dbs = [db for db in load_databases() if db["name"] == key]
    if hotel is not None:
        hotel_key = str(hotel).strip().casefold()
        dbs = [
            db
            for db in dbs
            if str(db.get("hotel", "")).strip().casefold() == hotel_key
        ]
    if len(dbs) == 1:
        return dbs[0]
    if len(dbs) > 1:
        hotels = ", ".join(sorted({db.get("hotel") or "Belum dikelompokkan" for db in dbs}))
        raise ValueError(
            f"Database '{key}' ada di beberapa hotel ({hotels}); pilih hotel secara eksplisit."
        )
    hotel_label = f" di hotel '{hotel}'" if hotel is not None else ""
    raise ValueError(
        f"Database '{key}'{hotel_label} tidak ditemukan. Jalankan list_hotels untuk melihat daftar yang tersedia."
    )


def add_database(
    name: str,
    db_type: str = "sqlite",
    path: str = "",
    label: str = "",
    user: str = "",
    password: str = "",
    overwrite: bool = False,
    hotel: str = "",
    previous_name: str | None = None,
    previous_hotel: str | None = None,
) -> dict[str, Any]:
    """Tambah (atau timpa bila `overwrite=True`) satu database custom."""
    entry = _normalize(
        {
            "name": name,
            "type": db_type,
            "path": path,
            "label": label,
            "hotel": hotel,
            "user": user,
            "password": password,
        }
    )
    dbs = load_databases()
    entry_key = _database_key(entry)
    source_key = (
        _database_key({"name": previous_name, "hotel": previous_hotel})
        if previous_name is not None
        else None
    )
    existing_index = (
        next((i for i, d in enumerate(dbs) if _database_key(d) == source_key), None)
        if source_key is not None
        else None
    )
    target_index = next((i for i, d in enumerate(dbs) if _database_key(d) == entry_key), None)
    if existing_index is not None and target_index not in (None, existing_index):
        raise ValueError(
            f"Database '{entry['name']}' sudah ada untuk hotel "
            f"'{entry['hotel'] or 'Belum dikelompokkan'}'."
        )
    if existing_index is not None:
        existing = dbs[existing_index]
    else:
        existing = dbs[target_index] if target_index is not None else None
    if existing is not None and not overwrite:
        raise ValueError(
            f"Database '{entry['name']}' sudah ada untuk hotel "
            f"'{entry['hotel'] or 'Belum dikelompokkan'}'. Set overwrite=true untuk mengubahnya."
        )
    if existing is not None:
        if not entry["password"]:
            entry["password"] = existing["password"]
        if existing_index is not None and source_key != entry_key:
            dbs[existing_index] = entry
        else:
            existing.update(entry)
    else:
        dbs.append(entry)
    save_databases(dbs)
    return public_database(entry)


def remove_database(name: str, hotel: str | None = None) -> dict[str, Any]:
    """Hapus satu database dari pengaturan (tidak menghapus file database-nya)."""
    target = get_database(name, hotel)
    dbs = load_databases()
    target_key = _database_key(target)
    kept = [d for d in dbs if _database_key(d) != target_key]
    save_databases(kept)
    return {"removed": target["name"], "hotel": target.get("hotel", "")}


def database_status(entry: dict[str, Any]) -> dict[str, Any]:
    """Status koneksi: file ada/tidak, ukuran, dan driver tersedia/tidak."""
    raw_path = str(entry.get("path", ""))
    remote = entry.get("type") == "firebird" and is_remote_firebird_dsn(raw_path)
    p = Path(raw_path).expanduser()
    exists = None if remote else p.exists()
    status: dict[str, Any] = {
        "name": entry.get("name"),
        "file_exists": exists,
        "remote": remote,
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
    if exists is False:
        status["driver_error"] = status["driver_error"] or (
            f"File database belum ditemukan di {raw_path} — ubah path lewat pengaturan database."
        )
    return status
