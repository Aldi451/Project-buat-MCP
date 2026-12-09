# Power Pro Hotel System — MCP Server + Konsol Pengaturan Database

Project ini adalah **Hotel PMS (Property Management System)** berbasis **MCP (Model Context Protocol)** yang dibangun dengan **Python + Official MCP SDK (`mcp`)**. Ada 2 sisi:

- **MCP Server** (`src/hotel_mcp/server.py`) — **42 tools + 10 resources**, bisa dipanggil AI client (Claude Desktop, Cursor, Gemini CLI, Ollama, ChatGPT connectors, dll.) lewat stdio / HTTP.
- **Konsol Web** (`src/hotel_mcp/web.py`) — halaman **pengaturan database tanpa login**: daftar/tambah/hapus database (FO, POS, BO + custom), pindai skema, describe tabel, dan query baca-saja.

> **Fitur login sudah dihapus** — tidak ada lagi halaman login, sesi, dashboard, frontdesk, atau cashiering. Yang tersisa: **fitur MCP** dan **membaca database**.

100% gratis, tanpa API key untuk MCP itu sendiri — server MCP berjalan di atas protokol standar sehingga **bisa dijalankan di AI model apa saja** yang mendukung MCP. SQLite bawaan sebagai database PMS. Konsol web stabil di port `8850`.

---

## Daftar Isi

1. [Apa itu MCP & Cara Kerja Protokol](#1-apa-itu-mcp--cara-kerja-protokol)
2. [Workflow Lengkap — Dari Depan ke Belakang](#2-workflow-lengkap--dari-depan-ke-belakang)
3. [Cara Kerja Tiap Komponen](#3-cara-kerja-tiap-komponen)
4. [Contoh Alur Nyata End-to-End](#4-contoh-alur-nyata-end-to-end)
5. [Apa yang Ada di Project Ini](#5-apa-yang-ada-di-project-ini)
6. [Struktur Proyek](#6-struktur-proyek)
7. [Cara Install & Jalankan](#7-cara-install--jalankan)
8. [Workflow Pengguna](#8-workflow-pengguna)
9. [42 MCP Tools](#9-42-mcp-tools)
10. [10 MCP Resources](#10-10-mcp-resources)
11. [API Endpoint Konsol Web](#11-api-endpoint-konsol-web)
12. [Pengaturan Database (FO, POS, BO + Custom)](#12-pengaturan-database-fo-pos-bo--custom)
13. [Testing](#13-testing)
14. [Hubungkan ke AI Client](#14-hubungkan-ke-ai-client)
15. [Firebird GDB Support](#15-firebird-gdb-support)
16. [Catatan Penting](#16-catan-penting)
17. [Lisensi](#17-lisensi)

---

## 1. Apa itu MCP & Cara Kerja Protokol

**MCP (Model Context Protocol)** adalah protokol terbuka (JSON-RPC 2.0) yang menghubungkan **AI client/model** dengan **server yang punya tools, resources, dan prompts**. Server ini murni "pelayan" — ia **tidak memakai LLM apa pun**, sehingga AI model apa saja (Claude, Gemini, GPT, Llama, Qwen, dll.) bisa jadi otaknya.

### 1.1 Tiga kemampuan yang diekspos server

| Kemampuan | Fungsi | Di MCP server ini |
|-----------|--------|-------------------|
| **Tools** | Fungsi yang bisa dipanggil model (dengan input schema) | 42 tools (PMS, database, Firebird) |
| **Resources** | Data read-only yang bisa dibaca via URI | 10 resources (`hotel://…`, `db://…`) |
| **Prompts** | Template prompt siap pakai | 1 prompt (`front_desk_briefing`) |

### 1.2 Lifecycle koneksi (stdio)

```text
1. AI Client menjalankan proses:  .venv/bin/hotel-mcp --transport stdio
        │  (stdin/stdout jadi saluran JSON-RPC 2.0)
        ▼
2. Handshake  →  initialize / initialized
        │         client kirim: protocolVersion, capabilities
        │         server balas: nama server, versi, capabilities
        ▼
3. Discovery  →  tools/list, resources/list, prompts/list
        │         client menerima 42 tools + 10 resources + 1 prompt
        │         (besar input schema masing-masing tool)
        ▼
4. Percakapan →  model memilih tool → tools/call {name, arguments}
        │         server validasi argumen (Pydantic), eksekusi, balas hasil
        ▼
5. Iterasi    →  model membaca hasil, memanggil tool lagi bila perlu,
                  lalu merangkum jawaban untuk pengguna
        │
        ▼
6. Tutup      →  client menghentikan proses saat sesi selesai
```

Transport alternatif: `--transport streamable-http` — server berjalan sebagai endpoint HTTP, dipakai client yang tidak mendukung stdio.

### 1.3 Prinsip keamanan bawaan

- **Aksi tulis berlapis 2 (2-step confirmation)**: `create_booking`, `cancel_booking`, `execute_erp_action` mengembalikan *preview* dulu (`confirm=false`), baru dieksekusi setelah `confirm=true`.
- **SQL baca-saja**: `query_database` hanya menerima `SELECT / WITH / PRAGMA / EXPLAIN`, maksimal 1 perintah per panggilan — perintah tulis (`INSERT/UPDATE/DELETE/DROP`) ditolak server sebelum menyentuh database.
- **Tanpa API key**: MCP server tidak butuh LLM/API key; API key hanya relevan untuk *agent internal opsional* (lihat §14).

---

## 2. Workflow Lengkap — Dari Depan ke Belakang

Berikut alur data dari AI client hingga database (backend), **dari depan kebelakang**:

```text
[Pengguna / AI Client — model apa saja]
        │  (Claude, Cursor, Gemini CLI, Ollama, ChatGPT, ...)
        ▼
┌───────────────┐      MCP (stdio/HTTP)     ┌─────────────────────┐
│   AI Host     │ ◄───────────────────────► │  MCP Server         │
│ (JSON-RPC 2.0)│      42 tools             │  hotel_mcp.server   │
└───────────────┘                           │  - PMS tools (33)   │
                                            │  - Database (6)     │
        │                                   │  - Firebird (3)     │
        │  Buka http://localhost:8850       │  - 10 resources     │
        ▼                                   └──────────┬──────────┘
┌───────────────┐   REST (tanpa login)                 │
│  Konsol Web   │ ◄──────────────────────┐             ▼
│  / (settings) │                        │   ┌─────────────────────┐
└───────────────┘                        │   │ db_registry +       │
                                         └──►│ schema_scan         │
                                             │ (FO/POS/BO/custom)  │
                                             └──────────┬──────────┘
                                                        ▼
                                     ┌──────────────────────────────────┐
                                     │  SQLite (hotel.db) — PMS bawaan  │
                                     │  + database FO / POS / BO /      │
                                     │    custom (sqlite / firebird)    │
                                     └──────────────────────────────────┘
```

### 2.1 Urutan langkah (front to back)

| Tahap | Apa yang terjadi | File / Komponen |
|-------|------------------|-----------------|
| **1. AI Client** | Model AI apa saja memanggil MCP tool via JSON-RPC (stdio / streamable-http) | `server.py` (`create_server`, 42 tools, 10 resources, 1 prompt) |
| **2. Routing tool** | Server menerima `tools/call`, validasi argumen (Pydantic), jalankan fungsi tool | `server.py` + `mcp` SDK |
| **3. Pengaturan DB** | Daftar/tambah/hapus database FO, POS, BO, atau custom | `db_registry.py` → `data/databases.json` |
| **4. Pindai Skema** | Baca tabel, kolom, view, stored procedure, trigger, index, generator, dll. | `schema_scan.py` |
| **5. Query Baca-Saja** | SQL SELECT terhadap database terdaftar (penulisan ditolak) | `schema_scan.run_read_query` |
| **6. Konsol Web** | UI tanpa login untuk langkah 3–5 di browser (jalur REST paralel, modul sama) | `web.py` (Starlette, port 8850) |
| **7. Storage PMS** | Booking, invoice, charge, payment, housekeeping, AR/AP/GL, POS, inventory, ERP | `db.py` (`HotelStorage`) |
| **8. Database** | `hotel.db` (SQLite PMS) dibuat otomatis; database external menunggu path diatur user | `./data/` |

### 2.2 Dua jalur masuk, satu modul

```text
        Jalur A (AI)                          Jalur B (Browser)
   AI client → MCP tools/call            Konsol web → REST /api/...
        │                                      │
        └──────────────┬───────────────────────┘
                       ▼
        Modul yang sama, tanpa login:
   ┌────────────────────────────────────────────────┐
   │  db_registry.py   — daftar/tambah/hapus DB     │
   │  schema_scan.py   — pindai skema / describe /  │
   │                     query baca-saja            │
   │  db.py            — storage PMS (booking,      │
   │                     invoice, laporan, ...)     │
   └────────────────────────────────────────────────┘
```

Karena kedua jalur memanggil modul yang sama, data yang dilihat AI dan yang dilihat di browser selalu konsisten.

---

## 3. Cara Kerja Tiap Komponen

### 3.1 MCP Server — `src/hotel_mcp/server.py`

- `create_server()` mendaftarkan semua tool/resource/prompt ke instance `MCPServer` (SDK resmi `mcp`).
- Setiap tool punya **input schema** (dari anotasi tipe Python) dan **`ToolAnnotations`** (`read_only_hint`, `destructive_hint`, `idempotent_hint`) supaya client tahu apakah tool aman dipanggil berulang atau tidak.
- Tool PMS menerima/mengembalikan **Pydantic model** (`Booking`, `Invoice`, `OccupancyReport`, ...) sehingga struktur data selalu valid dan konsisten.
- Dijalankan dengan:
  - `hotel-mcp` → stdio (default; untuk Claude Desktop, Cursor, Gemini CLI, dll.)
  - `hotel-mcp --transport streamable-http` → endpoint HTTP
  - `hotel-mcp --db-path ./data/hotel.db` → path SQLite PMS (atau env `HOTEL_MCP_DB_PATH`)

### 3.2 Registry Database — `src/hotel_mcp/db_registry.py`

- Menyimpan daftar database yang **boleh dibaca** MCP di `./data/databases.json` (override: env `HOTEL_MCP_DB_CONFIG`).
- Saat file belum ada, otomatis dibuat dengan 3 default: **`fo`**, **`pos`**, **`bo`**.
- Fungsi: `load_databases`, `list_databases` (+ status), `add_database` (validasi nama/tipe/path, bisa overwrite), `remove_database`, `get_database`, `database_status` (file ada? driver siap? ukuran?).
- Tipe didukung: **`sqlite`** (bawaan Python) dan **`firebird`** (driver `fdb`, opsional).

### 3.3 Pindai Skema — `src/hotel_mcp/schema_scan.py`

`scan_database_schema(name)` membuka koneksi **read-only** ke database terdaftar lalu membaca:

| Objek | SQLite (via) | Firebird (via) |
|-------|--------------|----------------|
| Tabel + kolom (tipe, null, default, PK) | `sqlite_master` + `PRAGMA table_info` | `RDB$RELATIONS` + `RDB$RELATION_FIELDS` |
| View | `sqlite_master` (type=view) | `RDB$RELATIONS` (`view_blr` terisi) |
| Stored procedure + parameter | tidak ada (SQLite) | `RDB$PROCEDURES` + `RDB$PROCEDURE_PARAMETERS` |
| Trigger (+ timing, source) | `sqlite_master` (type=trigger) | `RDB$TRIGGERS` |
| Index (+ kolom, unique) | `sqlite_master` + `PRAGMA index_info` | `RDB$INDICES` + `RDB$INDEX_SEGMENTS` |
| Generator / sequence | tidak ada | `RDB$GENERATORS` |
| Exception, domain | tidak ada | `RDB$EXCEPTIONS`, `RDB$FIELDS` |
| Foreign key | `PRAGMA foreign_key_list` | `RDB$REF_CONSTRAINTS` |
| Estimasi jumlah baris | `COUNT(*)` | `COUNT(*)` (best effort) |

Hasilnya juga memuat **`discovered_tools`** — saran nama tool MCP per objek (mis. tabel `BOOKING` → `fo_query_booking`) supaya bisa dikembangkan jadi tool baru, dan **`analytics_hints`** — klasifikasi kolom uang (`money_columns`), tanggal (`date_columns`), dan status (`status_columns`) plus tips agregasi, supaya model AI bisa langsung merangkum data (revenue, transaksi, kamar terjual, statistik tamu) dengan SQL `SUM`/`COUNT`/`GROUP BY` tanpa membaca satu per satu setiap tabel. `include_sources=true` menambahkan source/DDL prosedur & trigger.

### 3.4 Query Baca-Saja — `schema_scan.run_read_query`

```text
SQL masuk
  → strip komentar, cek keyword pertama (harus SELECT/WITH/PRAGMA/EXPLAIN)
  → tolak bila ada ';' kedua (hanya 1 perintah)
  → buka koneksi read-only (sqlite: file:...?mode=ro)
  → eksekusi dengan params JSON array
  → potong hasil ke max_rows (default 200, maks 1000)
  → kembalikan {columns, row_count, truncated, data}
```

### 3.5 Storage PMS — `src/hotel_mcp/db.py` (+ `powerpro_erp.py`)

- `HotelStorage` = semua operasi PMS atas SQLite `./data/hotel.db` (dibuat + di-seed otomatis saat pertama kali dipanggil: 6 kamar contoh, business date, dst.).
- Mencakup: ketersediaan & booking (anti double-booking atomic), check-in/out, housekeeping, folio/invoice (PPN 11%, weekend surcharge 20%), pembayaran, guest CRM, night audit, room rack, plus query 10 departemen (FO/HK/AR/AP/GL/POS/Inventory/Engineering/IT), troubleshooting, analitik KPI, dan eksekusi ERP dengan **audit log `AUD-xxxx`**.

### 3.6 Konsol Web — `src/hotel_mcp/web.py`

- Starlette + uvicorn, **tanpa autentikasi sama sekali** (sesi/login sudah dihapus).
- Satu halaman HTML (`/`) memanggil REST `/api/databases…` — modul yang sama dengan MCP (`db_registry` + `schema_scan`).
- Endpoint-nya juga aman: hanya method yang terdaftar (GET/POST/DELETE) yang ada; tidak ada endpoint lama yang tersisa.

### 3.7 Agent Internal (opsional) — `src/hotel_mcp/agent.py`

- `run_agent_turn()` = agen siap pakai yang **membuka sesi MCP stdio sendiri** ke `hotel-mcp`, lalu merutekan bahasa Indonesia ke tool yang tepat (dataset 1100 record + guardrails).
- Untuk aksi tulis: menghasilkan **preview + permintaan konfirmasi 2 langkah**, baru commit setelah "ya, konfirmasi".
- **Opsional** — tidak diperlukan untuk memakai MCP server; MCP server tetap jalan tanpa LLM.

---

## 4. Contoh Alur Nyata End-to-End

### 4.1 Tanya ketersediaan kamar (baca)

```text
Pengguna : "Kamar kosong 24-26 Des untuk 2 tamu?"
   │
   ▼ AI client (model apa saja)
tools/call → check_availability {check_in: "2026-12-24", check_out: "2026-12-26", guests: 2}
   │
   ▼ server.py → HotelStorage.check_availability()
   │              (baca tabel rooms + bookings, hitung harga + weekend surcharge)
   ▼ SQLite ./data/hotel.db
   │
   ▼ balasan JSON: 6 kamar tersedia (tipe, harga/malam, total estimasi)
   │
   ▼ AI merangkum: "Tersedia 6 kamar, mulai Rp 450.000/malam ..."
```

### 4.2 Buat reservasi (tulis — 2 step)

```text
Pengguna : "Buatkan booking kamar 301 a.n. Tari Putri 24-26 Des"
   │
   ▼ Step 1 — create_booking { ..., confirm: false }
   │          server validasi kamar, kapasitas, bentrok → PREVIEW saja, DB tidak berubah
   ▼ AI menampilkan preview + estimasi harga, menunggu konfirmasi
Pengguna : "Ya, konfirmasi"
   │
   ▼ Step 2 — create_booking { ..., confirm: true }
   │          server commit atomik → { booking_code: "HTL-1001" }
   ▼ AI: "Booking HTL-1001 berhasil ..."
```

### 4.3 Pindai skema database POS (baca skema)

```text
Pengguna : "Pindai skema database POS, tampilkan SP dan trigger-nya"
   │
   ▼ tools/call → list_databases          → [fo, pos, bo, ...] + status
   ▼ tools/call → scan_database_schema {database: "pos", include_sources: true}
   │              server → db_registry.get_database("pos")
   │                    → schema_scan (koneksi read-only ke ./data/POS.gdb)
   │                    → baca RDB$RELATIONS, RDB$PROCEDURES, RDB$TRIGGERS, ...
   ▼ balasan JSON: totals {tables, views, procedures, triggers, indexes, ...}
   │               + detail tiap objek + discovered_tools
   ▼ AI menjelaskan: "Database POS punya 12 tabel, 3 stored procedure, 5 trigger ..."
```

### 4.4 Query data (baca-saja)

```text
Pengguna : "Tampilkan 5 transaksi POS terakhir"
   │
   ▼ tools/call → query_database {database: "pos", sql: "SELECT * FROM transaksi ...", max_rows: 5}
   │              server: keyword check → SELECT ✓, 1 perintah ✓, koneksi mode=ro ✓
   ▼ balasan JSON: {columns, row_count: 5, data: [...]}
   ▼ AI menyajikan tabel hasilnya

Pengguna : "Hapus semua transaksi kemarin"
   ▼ query_database {sql: "DELETE FROM transaksi ..."}
   ▼ server MENOLAK: "Hanya SQL baca-saja yang diizinkan ..."  ← aman
```

### 4.5 Lewat konsol web (tanpa AI)

```text
Buka http://localhost:8850
  → Daftar database (FO/POS/BO + custom) + status file/driver
  → Tambah database custom (nama, tipe, path) → POST /api/databases
  → "Pindai Sekarang" → POST /api/databases/{name}/scan → tabel/SP/trigger tampil
  → Kotak SQL → POST /api/databases/{name}/query → hasil tabel di browser
```

---

## 5. Apa yang Ada di Project Ini

| Komponen | Isi |
|----------|-----|
| **MCP Server** | 42 tools: 33 tools PMS (10 departemen PowerFO) + 6 tools pengaturan/pindai database + 3 tools Firebird |
| **MCP Resources** | 10 resource read-only via URI (rooms, policies, booking, invoice, room rack, night audits, glossary, audit logs, `db://list`, `db://{name}/schema`) |
| **Pengaturan Database** | Default **FO, POS, BO**; user bisa tambah **custom** (sqlite/firebird), ubah, hapus — via web atau MCP tool |
| **Pindai Skema** | Membaca tabel, kolom, view, **stored procedure (+ parameter)**, **trigger**, index, generator, exception, domain, foreign key, estimasi baris |
| **Konsol Web** | Halaman `/` tanpa login: kelola database, pindai skema, describe tabel, query baca-saja |
| **Agent AI** | `run_agent_turn` dengan dataset routing, guardrails, dan 2-step confirmation untuk aksi write (opsional, tidak wajib untuk MCP) |
| **Database PMS** | SQLite PMS (`db.py`, `HotelStorage`) — semua metode query/mutasi |
| **Dataset** | `src/hotel_mcp/datasets/hotel_mcp_dataset_1100.jsonl` (1100 record) |
| **Tests** | 14 tes (`pytest`) — semua lolos |
| **Runner Windows** | `run.bat` — tanpa venv, install langsung ke system Python, port 8850 |

---

## 6. Struktur Proyek

```text
Project-buat-MCP/
├── README.md               # Panduan ini (workflow & cara kerja MCP)
├── LICENSE                 # MIT
├── .gitignore
├── .env.example            # Env OPSIONAL (agent internal saja — MCP server tanpa API key)
├── pyproject.toml          # Packaging + entry point (hotel-mcp, hotel-web)
├── run.bat                 # Windows: jalankan konsol web di port 8850 (system Python, no venv)
├── src/hotel_mcp/
│   ├── __init__.py
│   ├── server.py           # MCP server: 42 tools + 10 resources + 1 prompt
│   ├── web.py              # Konsol pengaturan database (TANPA login)
│   ├── db_registry.py      # Pengaturan database: FO/POS/BO + custom (data/databases.json)
│   ├── schema_scan.py      # Pindai skema: tabel, SP, trigger, index, generator, ...
│   ├── db.py               # HotelStorage SQLite PMS (semua metode query/mutasi)
│   ├── agent.py            # run_agent_turn, dataset routing, guardrails, 2-step confirm
│   ├── dataset_loader.py   # Loader dataset JSONL
│   ├── firebird_db.py      # Modul Firebird (.gdb/.fb)
│   ├── powerpro_erp.py     # Modul ERP eksekusi
│   └── datasets/
│       ├── README.txt
│       └── hotel_mcp_dataset_1100.jsonl
├── tests/
│   ├── test_hotel_mcp.py       # Test MCP server + konsol web + API database
│   ├── test_database_tools.py  # Test tool database & pindai skema via MCP (stdio e2e)
│   ├── test_dataset_1100.py    # Test dataset
│   └── test_agent_100_prompts.py # Test agent 100 prompt
└── docs/
    └── ANTIGRAVITY_CLI_GUIDE.md  # Panduan menyambungkan ke Antigravity CLI (agy)
```

---

## 7. Cara Install & Jalankan (Windows / Lokal)

Pakai `run.bat` (termudah, tanpa venv, install langsung ke system Python):

```bash
# Clone repo
git clone https://github.com/Aldi451/Project-buat-MCP.git
cd Project-buat-MCP

# Jalankan di Windows
run.bat
```

`run.bat` akan:
1. Cek Python ada di PATH (`python` atau `python3`)
2. Install `starlette`, `uvicorn`, `mcp>=2.0.0`, `pydantic` ke system Python
3. Install package secara editable (`pip install -e .`)
4. Jalankan uvicorn di `http://0.0.0.0:8850` (konsol pengaturan database — **tanpa login**)

### Atau jalan manual (macOS / Linux / terminal)

```bash
# Buat venv (opsional tapi disarankan)
python3 -m venv .venv
.venv/bin/pip install --upgrade pip
.venv/bin/pip install starlette uvicorn "mcp>=2.0.0" pydantic
.venv/bin/pip install --no-deps -e .

# Jalankan konsol web (pengaturan database, tanpa login)
PYTHONPATH=src .venv/bin/python -m uvicorn hotel_mcp.web:create_web_app --factory --host 0.0.0.0 --port 8850

# Atau jalankan MCP server langsung (stdio — untuk AI client)
.venv/bin/hotel-mcp
```

Buka browser: `http://localhost:8850` → langsung konsol pengaturan database.

> Untuk fitur Firebird (.gdb/.fb): `.venv/bin/pip install fdb`

---

## 8. Workflow Pengguna

### 8.1 Konsol Pengaturan Database (`/`)

Buka `http://localhost:8850` — tanpa login. Tersedia:

1. **Database Terdaftar** — default `fo`, `pos`, `bo` (Firebird, path `./data/FO.gdb` dll. — silakan ubah path-nya sesuai mesin Anda). Status tiap entry: file ada/tidak, driver siap/tidak, ukuran file.
2. **Tambah / Ubah Database** — isi nama (id unik), label, tipe (`sqlite` / `firebird`), path file, dan kredensial firebird (opsional) → **Simpan**. Bisa juga **Ubah** entry yang sudah ada atau **Hapus** (file database tidak ikut terhapus).
3. **Pindai Skema** — pilih database → hasilnya: jumlah tabel/view/kolom/procedure/trigger/index/generator/exception/domain, detail tiap objek (kolom, parameter SP, timing trigger, source DDL bila dicentang), plus saran MCP tool (`discovered_tools`).
4. **Describe 1 Tabel** — kolom lengkap + index + trigger terkait satu tabel.
5. **Query Baca-Saja** — hanya `SELECT / WITH / PRAGMA / EXPLAIN`, maksimal 1 perintah, hasil dibatasi 1000 baris.

### 8.2 Lewat MCP (AI model apa saja)

Hubungkan MCP client ke `hotel-mcp` (lihat §14). Lewat MCP, AI Anda memakai tool:

| Tool MCP | Fungsi |
|----------|--------|
| `list_databases` | Daftar database terdaftar + status koneksi |
| `add_database` | Tambah / update database custom (nama, tipe, path, kredensial) |
| `remove_database` | Hapus pengaturan database (file tidak dihapus) |
| `scan_database_schema` | Pindai skema penuh: tabel, kolom, view, **SP + parameter**, **trigger**, index, generator, exception, domain, FK, estimasi baris |
| `describe_database_table` | Detail satu tabel/view (kolom, index, trigger, jumlah baris) |
| `query_database` | SQL baca-saja (SELECT/WITH/PRAGMA/EXPLAIN) dengan parameter JSON & batas baris |

Serta resource:

| URI | Isi |
|-----|-----|
| `db://list` | JSON daftar database + status |
| `db://{name}/schema` | Skema lengkap database terdaftar |

Alur yang disarankan untuk AI: `list_databases` → `scan_database_schema` → `describe_database_table` → `query_database`. Untuk pertanyaan ringkasan/statistik (revenue, jumlah kamar terjual, tamu unik, okupansi), model memakai `analytics_hints` dari hasil scan sebagai peta kolom lalu menyusun SQL agregat (`SUM`/`COUNT`/`GROUP BY` periode) di `query_database`.

### 8.3 Contoh prompt ke AI

- *"Daftar database yang terdaftar di MCP."*
- *"Pindai skema database POS, tampilkan semua stored procedure dan trigger-nya."*
- *"Berapa kamar available 2026-12-24 s/d 2026-12-26?"* (tool PMS)
- *"Buatkan reservation atas nama Rifaldi kamar 101 check-in 2026-12-08 check-out 2026-12-09"* (2-step confirmation)

---

## 9. 42 MCP Tools — Dari Depan ke Belakang

Dikelompokkan per departemen PowerFO (10 departemen) + utilitas umum + database.

### Front Office & OTA (Q01–Q35)
| Tool | Fungsi |
|------|--------|
| `check_availability` | Cek ketersediaan kamar untuk tanggal tamu |
| `create_booking` | Buat reservasi baru |
| `get_booking` | Lihat detail booking berdasarkan kode |
| `list_bookings` | Daftar semua booking |
| `cancel_booking` | Batalkan booking (butuh `confirm=true`) |
| `update_stay_status` | Ubah status inap (check-in, check-out, dll.) |
| `extend_stay` | Perpanjang tanggal check-out |
| `mark_no_show` | Tandai tamu tidak datang |
| `upsert_guest_profile` | Simpan / update profil tamu |
| `get_guest_history` | Riwayat tamu berdasarkan query |
| `generate_invoice` | Buat invoice dari booking |
| `add_charge` | Tambah extra charge ke folio |
| `record_payment` | Catat pembayaran |
| `run_night_audit` | Jalankan night audit harian |
| `occupancy_report` | Laporan occupancy untuk tanggal tertentu |
| `get_room_rack` | Snapshot rack kamar (7 hari default) |

### Housekeeping (Q16–Q25)
| Tool | Fungsi |
|------|--------|
| `update_room_housekeeping` | Update status kebersihan kamar (clean, dirty, inspected, dll.) |

### Accounting AR (Q36–Q45)
| Tool | Fungsi |
|------|--------|
| `ar_query` | Query piutang / account receivable |

### Accounting AP (Q46–Q53)
| Tool | Fungsi |
|------|--------|
| `ap_query` | Query utang / account payable |

### General Ledger & Finance (Q54–Q65)
| Tool | Fungsi |
|------|--------|
| `gl_finance_query` | Query buku besar / keuangan |

### POS & F&B (Q66–Q75)
| Tool | Fungsi |
|------|--------|
| `pos_query` | Query transaksi POS / F&B |

### Inventory & Purchasing (Q76–Q83)
| Tool | Fungsi |
|------|--------|
| `inventory_query` | Query stok barang & pembelian |

### Engineering & Maintenance (Q84–Q89)
| Tool | Fungsi |
|------|--------|
| `engineering_query` | Query engineering & maintenance |

### IT Support & SysAdmin (Q90–Q100)
| Tool | Fungsi |
|------|--------|
| `it_admin_query` | Query IT support & administrasi sistem |

### Utilitas Umum
| Tool | Fungsi |
|------|--------|
| `glossary_lookup` | Cari istilah di glosarium (200 istilah) |
| `troubleshoot_issue` | Diagnostik masalah |
| `analyze_hotel_metrics` | Analisis metrik & KPI hotel |
| `execute_erp_action` | Eksekusi aksi ERP (2-step confirmation + audit) |

### Pengaturan Database & Pindai Skema
| Tool | Fungsi |
|------|--------|
| `list_databases` | Daftar database terdaftar (FO/POS/BO/custom) + status |
| `add_database` | Tambah / update database custom |
| `remove_database` | Hapus pengaturan database |
| `scan_database_schema` | Pindai skema penuh (tabel, SP, trigger, index, generator, ...) |
| `describe_database_table` | Detail satu tabel/view |
| `query_database` | Query SQL baca-saja (SELECT only) |

### Firebird GDB (path bebas, di luar registry)
| Tool | Fungsi |
|------|--------|
| `firebird_discover` | Pindai skema file `.gdb` / `.fb` langsung |
| `firebird_query` | Jalankan query SELECT terhadap file GDB |
| `firebird_infer_tools` | Analisis skema → saran MCP tool |

Total: **42 tools**.

---

## 10. 10 MCP Resources (Read-Only via URI)

| URI | Isi |
|-----|-----|
| `hotel://rooms` | Daftar kamar |
| `hotel://policies` | Kebijakan hotel |
| `hotel://booking://{kode}` | Detail booking (template) |
| `hotel://invoice://{kode}` | Detail invoice (template) |
| `hotel://room-rack` | Snapshot rack kamar |
| `hotel://night-audits` | Riwayat night audit |
| `hotel://glossary` | Istilah glosarium |
| `hotel://audit-logs` | Log audit ERP |
| `db://list` | Daftar database terdaftar + status |
| `db://{name}/schema` | Skema lengkap database (template) |

---

## 11. API Endpoint Konsol Web (REST, tanpa login)

| Endpoint | Method | Fungsi |
|----------|--------|--------|
| `/` | GET | Konsol pengaturan database (HTML) |
| `/api/databases` | GET | Daftar database + status |
| `/api/databases` | POST | Tambah / update database (`overwrite: true` untuk update) |
| `/api/databases/{name}` | DELETE | Hapus pengaturan database |
| `/api/databases/{name}/status` | GET | Status satu database (file, driver, ukuran) |
| `/api/databases/{name}/scan` | POST | Pindai skema (`{"include_sources": true/false}`) |
| `/api/databases/{name}/describe` | POST | Detail satu tabel (`{"table": "..."}`) |
| `/api/databases/{name}/query` | POST | Query baca-saja (`{"sql": "...", "params": [...], "max_rows": 200}`) |

---

## 12. Pengaturan Database (FO, POS, BO + Custom)

File konfigurasi: `./data/databases.json` (override dengan env `HOTEL_MCP_DB_CONFIG`).

Format:

```json
{
  "databases": [
    {"name": "fo",  "label": "Database FO (Front Office)", "type": "firebird", "path": "./data/FO.gdb",  "user": "", "password": ""},
    {"name": "pos", "label": "Database POS",               "type": "firebird", "path": "./data/POS.gdb", "user": "", "password": ""},
    {"name": "bo",  "label": "Database BO (Back Office)",  "type": "firebird", "path": "./data/BO.gdb",  "user": "", "password": ""},
    {"name": "hr",  "label": "Database HR (custom)",       "type": "sqlite",   "path": "./data/hr.db",   "user": "", "password": ""}
  ]
}
```

- File belum ada → otomatis dibuat dengan default FO / POS / BO.
- Tipe yang didukung: **sqlite** (bawaan Python) dan **firebird** (butuh `pip install fdb`).
- Kredensial disimpan di file config ini (lokal) — jangan di-commit (sudah masuk `.gitignore` via `data/`).

---

## 13. Testing

Semua tes menggunakan `pytest`:

```bash
.venv/bin/pytest -q
```

Hasil: **14 passed**.  
Tes mencakup MCP server (stdio end-to-end), konsol web + API database, tool database & pindai skema via MCP, dataset 1100, dan agent 100 prompt.

---

## 14. Hubungkan ke AI Client (Claude Desktop, Cursor, Gemini CLI, Ollama, dll.)

**Server MCP ini tidak terikat LLM tertentu** — ia hanya protokol MCP standar (stdio / streamable-http), sehingga bisa dijalankan di AI model apa saja yang mendukung MCP.

Config MCP client (path harus **absolut**):

```json
{
  "mcpServers": {
    "hotel-mcp": {
      "command": "/ABSOLUTE/PATH/TO/Project-buat-MCP/.venv/bin/hotel-mcp",
      "args": []
    }
  }
}
```

Lokasi config:
- **Claude Desktop**: `Settings → Developer → Edit Config`
- **Cursor**: `~/.cursor/mcp.json` atau `.cursor/mcp.json` di root project
- **Antigravity CLI (`agy`)**: `~/.gemini/config/mcp_config.json`
- **Gemini CLI**: `~/.gemini/settings.json` (bagian `mcpServers`)
- **Ollama / LM Studio**: pakai MCP client gateway apa pun yang mendukung stdio

Lalu restart penuh aplikasi client agar konfigurasi terbaca.

Transport alternatif (HTTP):

```bash
.venv/bin/hotel-mcp --transport streamable-http
```

### (Opsional) Agent AI bawaan dengan LLM

`src/hotel_mcp/agent.py` menyediakan agent internal (`run_agent_turn`) yang bisa memakai Gemini API atau OpenAI-compatible LLM — ini **opsional** dan tidak diperlukan untuk memakai MCP server. MCP server sendiri berjalan tanpa API key.

| Env Var | Contoh | Keterangan |
|---------|--------|------------|
| `GEMINI_API_KEY` | `AIzaSyXXXX...` | API key Google AI Studio (opsional, hanya untuk agent internal) |
| `GEMINI_MODEL` | `gemini-1.5-flash` | Model Gemini (default: `gemini-1.5-flash`) |
| `HOTEL_LLM_BASE_URL` | `http://localhost:11434/v1` | Alternatif: OpenAI-compatible (Ollama, llama.cpp) |
| `HOTEL_LLM_MODEL` | `qwen2.5:7b-instruct` | Model OpenAI-compatible |
| `HOTEL_LLM_API_KEY` | `local-no-key` | API key untuk endpoint tersebut |

Tanpa env apa pun, agent jatuh ke built-in agent gratis (tanpa LLM).

---

## 15. Firebird GDB Database Support

Selain registry (§12), ada 3 tool yang bekerja langsung dengan path file `.gdb` / `.fb`:

| Tool | Fungsi |
|------|--------|
| `firebird_discover` | Pindai skema file GDB (tabel, kolom, tipe, estimasi baris, saran tool) |
| `firebird_query` | Jalankan query SQL (SELECT only) terhadap file GDB |
| `firebird_infer_tools` | Analisis skema → daftar saran MCP tool |

Install driver (opsional):

```bash
.venv/bin/pip install fdb
```

> Untuk pemakaian rutin, daftarkan GDB lewat `add_database` / konsol web agar bisa di-scan lengkap (termasuk **stored procedure & trigger**) via `scan_database_schema`.

---

## 16. Catatan Penting

- Aksi yang mengubah data (create booking, cancel, charge, payment, ERP execute) melalui agent memakai **2-step confirmation** — agent akan minta konfirmasi sebelum dieksekusi.
- `query_database` / endpoint `/query` **hanya SQL baca-saja** (SELECT/WITH/PRAGMA/EXPLAIN); perintah tulis ditolak.
- Tidak ada lagi sesi login — konsol web terbuka di jaringan lokal. Jangan exposer port 8850 ke internet publik tanpa proteksi tambahan.
- Repo PowerFO asli (`https://github.com/Aldi451/PowerFO.git`) private (403), tidak bisa di-clone — referensi utama adalah `server.py` lokal.

---

## 17. Lisensi

MIT — lihat `LICENSE`.

Dibangun oleh Aldi451. Gas! 🚀
