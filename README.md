# Power Pro Hotel System — MCP Server + Konsol Pengaturan Database

Project ini adalah **Hotel PMS (Property Management System)** berbasis **MCP (Model Context Protocol)** yang dibangun dengan **Python + Official MCP SDK (`mcp`)**. Ada 2 sisi:

- **MCP Server** (`src/hotel_mcp/server.py`) — tools dan resources baca-saja, bisa dipanggil AI client (Claude Desktop, Cursor, Gemini CLI, Ollama, ChatGPT connectors, dll.) lewat stdio / HTTP.
- **Konsol Web** (`src/hotel_mcp/web.py`) — daftar database, pindai skema, describe tabel, dan query baca-saja; perubahan konfigurasi database memerlukan token admin.

> Fitur login pengguna (sesi, dashboard, frontdesk, cashiering) sudah dihapus. Konsol lokal dapat mengubah konfigurasi tanpa token; akses remote tetap memerlukan bearer token admin.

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
9. [MCP Tools (Read-Only)](#9-mcp-tools-read-only)
10. [MCP Resources](#10-mcp-resources)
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
| **Tools** | Fungsi yang bisa dipanggil model (dengan input schema) | Tool laporan, PMS read-only, dan database |
| **Resources** | Data read-only yang bisa dibaca via URI | Resources `hotel://…` dan `db://…` |
| **Prompts** | Template prompt siap pakai | Briefing Front Desk, Financial Controller, GM, dan Owner |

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
        │         client menerima tools, resources, dan prompts baca-saja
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

- **MCP read-only**: tool yang membuat/mengubah/menghapus data atau konfigurasi tidak dipublikasikan melalui MCP.
- **SQL SELECT saja**: query eksternal hanya menerima satu statement `SELECT`; `WITH`, `PRAGMA`, `EXPLAIN`, dan statement tulis ditolak.
- **Konfigurasi database terpisah**: hanya konsol web yang dapat menambah/mengubah/menghapus koneksi, dengan bearer token admin.
- **Definisi tool hanya di server**: MCP client dapat melihat dan memanggil tool, tetapi tidak dapat menambah atau mengubah implementasi tool; perubahan definisi memerlukan akses kode dan deployment server.
- **Database hotel**: koneksi dapat dikelompokkan untuk Hotel A, Hotel B, Hotel C, atau nama hotel lain.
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
│ (JSON-RPC 2.0)│   30 read-only tools      │  hotel_mcp.server   │
└───────────────┘                           │  - PMS tools (33)   │
                                            │  - Database (7)     │
        │                                   │  - Firebird (3)     │
        │  Buka http://localhost:8850       │  - 13 resources     │
        ▼                                   └──────────┬──────────┘
┌───────────────┐   REST (write: admin token)         │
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
| **1. AI Client** | Model AI apa saja memanggil MCP tool via JSON-RPC (stdio / streamable-http) | `server.py` (30 read-only tools, 13 resources, 4 prompts) |
| **2. Routing tool** | Server menerima `tools/call`, validasi argumen (Pydantic), jalankan fungsi tool | `server.py` + `mcp` SDK |
| **3. Pengaturan DB** | Daftar database per hotel; tambah/ubah/hapus lewat konsol web admin | `db_registry.py` → `data/databases.json` |
| **4. Pindai Skema** | Baca tabel, kolom, view, stored procedure, trigger, index, generator, dll. | `schema_scan.py` |
| **5. Query Baca-Saja** | SQL SELECT terhadap database terdaftar (penulisan ditolak) | `schema_scan.run_read_query` |
| **6. Konsol Web** | UI baca; perubahan database memerlukan token admin (jalur REST paralel, modul sama) | `web.py` (Starlette, port 8850) |
| **7. Storage PMS** | Booking, invoice, charge, payment, housekeeping, AR/AP/GL, POS, inventory, ERP | `db.py` (`HotelStorage`) |
| **8. Database** | `hotel.db` (SQLite PMS) dibuat otomatis; database external menunggu path diatur user | `./data/` |

### 2.2 Dua jalur masuk, satu modul

```text
        Jalur A (AI)                          Jalur B (Browser)
   AI client → MCP tools/call            Konsol web → REST /api/...
        │                                      │
        └──────────────┬───────────────────────┘
                       ▼
        Modul yang sama; perubahan perlu otorisasi:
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
- Saat file belum ada, otomatis dibuat dengan 3 default: **`fo`**, **`pos`**, **`bo`**. Setiap database dapat diberi nama hotel/grup.
- Fungsi: `load_databases`, `list_databases` (+ status), `add_database` / `remove_database` untuk konsol web admin, `get_database`, `database_status` (file/DSN dan driver siap?).
- Tipe didukung: **`sqlite`** (bawaan Python) dan **`firebird`** (driver `fdb`, opsional), termasuk Firebird DSN remote.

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
  → strip komentar, validasi satu statement SELECT
  → tolak statement selain SELECT dan query majemuk
  → buka koneksi read-only (sqlite: file:...?mode=ro)
  → eksekusi dengan params JSON array
  → potong hasil ke max_rows (default 200, maks 1000)
  → kembalikan {columns, row_count, truncated, data}
```

### 3.5 Storage PMS — `src/hotel_mcp/db.py` (+ `powerpro_erp.py`)

- `HotelStorage` = semua operasi PMS atas SQLite `./data/hotel.db` (dibuat + di-seed otomatis saat pertama kali dipanggil: 6 kamar contoh, business date, dst.).
- Mencakup: ketersediaan & booking (anti double-booking atomic), check-in/out, housekeeping, folio/invoice (PPN 11%, weekend surcharge 20%), pembayaran, guest CRM, night audit, room rack, plus query 10 departemen (FO/HK/AR/AP/GL/POS/Inventory/Engineering/IT), troubleshooting, analitik KPI, dan eksekusi ERP dengan **audit log `AUD-xxxx`**.

### 3.6 Konsol Web — `src/hotel_mcp/web.py`

- Starlette + uvicorn. Konsol mode lokal dapat mengubah database tanpa token hanya dari loopback; akses remote tetap dilindungi `HOTEL_MCP_ADMIN_TOKEN`.
- Satu halaman HTML (`/`) memanggil REST `/api/databases…` — modul yang sama dengan MCP (`db_registry` + `schema_scan`).
- Token dikirim di header `Authorization: Bearer ...` dan hanya disimpan sementara di memori halaman browser.

### 3.7 Agent Internal (opsional) — `src/hotel_mcp/agent.py`

- `run_agent_turn()` = agen siap pakai yang **membuka sesi MCP stdio sendiri** ke `hotel-mcp`, lalu merutekan bahasa Indonesia ke tool yang tepat (dataset 5000 record baca-saja + guardrails).
- Aksi tulis operasional tidak tersedia melalui MCP.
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

### 4.2 Buat laporan per peran

```text
Pengguna : "Buat laporan Owner Hotel A bulan ini"
   │
   ▼ pilih prompt owner_report + hotel, database, periode
   ▼ AI menggunakan scan_database_schema → describe_database_table → query_database
   │  (satu SELECT per query; sumber, asumsi, dan data yang tidak tersedia dicatat)
   ▼ AI menyajikan ringkasan strategis, risiko, dan keputusan yang diperlukan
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
   │              server: validasi satu statement SELECT ✓, koneksi mode=ro ✓
   ▼ balasan JSON: {columns, row_count: 5, data: [...]}
   ▼ AI menyajikan tabel hasilnya

Pengguna : "Hapus semua transaksi kemarin"
   ▼ query_database {sql: "DELETE FROM transaksi ..."}
   ▼ server MENOLAK: "Hanya perintah SELECT yang diizinkan."  ← aman
```

### 4.5 Lewat konsol web (tanpa AI)

```text
Buka http://localhost:8850
  → Daftar database (FO/POS/BO + custom) + status file/driver
  → Tambah koneksi hotel (hotel, nama database, tipe, path/DSN) → POST /api/databases
  → "Pindai Sekarang" → POST /api/databases/{name}/scan → tabel/SP/trigger tampil
  → Kotak SQL → POST /api/databases/{name}/query → hasil tabel di browser
```

---

## 5. Apa yang Ada di Project Ini

| Komponen | Isi |
|----------|-----|
| **MCP Server** | 30 tools read-only (PMS, laporan, database, Firebird) |
| **MCP Resources** | 13 resources read-only via URI, termasuk FO rooms dan skema database spesifik hotel |
| **Pengaturan Database** | Database dapat dikelompokkan per hotel; tambah/ubah/hapus (sqlite/firebird) melalui web admin |
| **Pindai Skema** | Membaca tabel, kolom, view, **stored procedure (+ parameter)**, **trigger**, index, generator, exception, domain, foreign key, estimasi baris |
| **Konsol Web** | Halaman `/`: baca/pindai; perubahan database perlu token admin |
| **Agent AI** | `run_agent_turn` (opsional); MCP server tidak menyediakan aksi tulis |
| **Database PMS** | SQLite PMS (`db.py`, `HotelStorage`) — semua metode query/mutasi |
| **Dataset** | `src/hotel_mcp/datasets/hotel_mcp_dataset_1100.jsonl` (5000 record, read-only) |
| **Tests** | 14 tes (`pytest`) — semua lolos |
| **Runner Windows** | `run.bat` — memakai `.venv`, menyiapkan web dependencies bila perlu, port 8850 |

---

## 6. Struktur Proyek

```text
Project-buat-MCP/
├── README.md               # Panduan ini (workflow & cara kerja MCP)
├── LICENSE                 # MIT
├── .gitignore
├── .env.example            # Env OPSIONAL (agent internal saja — MCP server tanpa API key)
├── pyproject.toml          # Packaging + entry point (hotel-mcp, hotel-web)
├── run.bat                 # Windows: jalankan konsol web di port 8850 (.venv)
├── src/hotel_mcp/
│   ├── __init__.py
│   ├── server.py           # MCP server: 30 read-only tools + 13 resources + 4 prompts
│   ├── web.py              # Konsol pengaturan database (perubahan admin-only)
│   ├── db_registry.py      # Pengaturan database: FO/POS/BO + custom (data/databases.json)
│   ├── schema_scan.py      # Pindai skema: tabel, SP, trigger, index, generator, ...
│   ├── db.py               # HotelStorage SQLite PMS (semua metode query/mutasi)
│   ├── agent.py            # run_agent_turn, dataset routing, read-only guardrails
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

Pakai `run.bat` (termudah; konsol dijalankan dari virtualenv project):

```bash
# Clone repo
git clone https://github.com/Aldi451/Project-buat-MCP.git
cd Project-buat-MCP

# Buat virtualenv satu kali
py -m venv .venv

# Jalankan di Windows
run.bat
```

`run.bat` akan:
1. Memakai Python dari `.venv\Scripts\python.exe`, bukan system Python
2. Menyiapkan package dan web dependencies (`pip install -e ".[web]"`) bila konsol belum dapat diimpor
3. Menjalankan konsol lokal di `http://127.0.0.1:8850`

### Atau jalan manual (macOS / Linux / terminal)

```bash
# Buat venv (opsional tapi disarankan)
python3 -m venv .venv
.venv/bin/pip install -e ".[web]"

# Jalankan konsol web lokal (tidak perlu token; loopback saja)
PYTHONPATH=src .venv/bin/python -m hotel_mcp.web --local-admin --host 127.0.0.1 --port 8850

# Atau jalankan MCP server langsung (stdio — untuk AI client)
.venv/bin/hotel-mcp
```

Buka browser: `http://127.0.0.1:8850` → konsol pengaturan database. Mode lokal dapat mengubah daftar tanpa token.

> Untuk fitur Firebird (.gdb/.fb): `.venv/bin/pip install fdb`

---

## 8. Workflow Pengguna

### 8.1 Konsol Pengaturan Database (`/`)

Buka `http://127.0.0.1:8850`. Jika server dijalankan dengan `--local-admin`, pengaturan database bisa diubah tanpa token dari komputer yang sama. Tersedia:

1. **Database Terdaftar** — koneksi dikelompokkan menurut Hotel A, Hotel B, Hotel C, atau nama hotel lain. Status tiap entry: file ada/tidak, driver siap/tidak, ukuran file; DSN remote ditandai terpisah.
2. **Tambah / Ubah Database** — isi nama hotel, nama database (unik per hotel), label, tipe (`sqlite` / `firebird`), path file atau Firebird DSN, dan kredensial (opsional) → **Simpan**. Nama database yang sama boleh dipakai di hotel berbeda. File database tidak ikut terhapus saat entry dilepas.
3. **Pindai Skema** — pilih database → hasilnya: jumlah tabel/view/kolom/procedure/trigger/index/generator/exception/domain, detail tiap objek (kolom, parameter SP, timing trigger, source DDL bila dicentang), plus saran MCP tool (`discovered_tools`).
4. **Describe 1 Tabel** — kolom lengkap + index + trigger terkait satu tabel.
5. **Query Baca-Saja** — hanya satu statement `SELECT`, hasil dibatasi 1000 baris.

### 8.2 Lewat MCP (AI model apa saja)

Hubungkan MCP client ke `hotel-mcp` (lihat §14). Lewat MCP, AI Anda memakai tool:

| Tool MCP | Fungsi |
|----------|--------|
| `list_databases` | Daftar database terdaftar + status koneksi |
| `list_hotels` | Daftar hotel yang dikonfigurasi beserta nama database |
| `scan_database_schema` | Pindai skema penuh; terima `hotel` untuk memilih database bernama sama |
| `describe_database_table` | Detail satu tabel/view; terima `hotel` bila diperlukan |
| `get_fo_business_date` | Baca tanggal hari operasional; pilih database dengan `database` + `hotel` |
| `list_fo_rooms` | Baca daftar kamar live; pilih database dengan `database` + `hotel` |
| `query_database` | SQL baca-saja (satu SELECT); terima `hotel` untuk memilih koneksi |

Tiga prompt laporan tersedia: `financial_controller_report`, `general_manager_report`, dan `owner_report`. Ketiganya memakai P&L inti dan sumber GL/BO yang sama agar angka konsisten, tetapi meminta data modul secara berbeda: FC menelusuri FO/POS ke GL, trial balance, AR/AP, dan kontrol; GM menghubungkan FO/reservasi, Housekeeping, POS, BO/GL, Inventory, Engineering, IT/OTA ke hasil operasional dan tindakan; Owner merangkum BO/GL, FO/POS, AR/AP, persediaan, aset/maintenance, dan risiko teknologi yang material. Tool departemen internal membaca PMS yang diatur lewat `--db-path` (default-nya data demo); laporan hotel eksternal harus memakai database hotel terpilih melalui tool database read-only, tidak mencampur sumber. Prompt meminta AI memisahkan fakta, asumsi, dan data yang belum tersedia.

Serta resource:

| URI | Isi |
|-----|-----|
| `db://list` | JSON daftar database + status |
| `db://{name}/schema` | Skema database jika nama tersebut hanya terdaftar sekali |
| `db://{hotel}/{name}/schema` | Skema database spesifik hotel |

Alur yang disarankan untuk AI: `list_hotels` → pilih hotel dan database → teruskan `hotel` beserta nama `database` ke `scan_database_schema`, `describe_database_table`, `get_fo_business_date`, `list_fo_rooms`, dan `query_database`. Bila nama database sama terdaftar di beberapa hotel, hotel wajib dipilih; lookup tanpa hotel akan melaporkan ambiguitas. Untuk tanggal FO relatif seperti "hari ini", panggil `get_fo_business_date` dengan identitas hotel dan database terpilih. Hasil query `FOLOSSFOUND` yang mencakup kolom `STATUS` juga berisi `STATUS_LABEL`: `O=Open`, `X=Cancel`, `D=Delivered`; kode aslinya tetap disertakan. Untuk pertanyaan ringkasan/statistik (revenue, jumlah kamar terjual, tamu unik, okupansi), model memakai `analytics_hints` dari hasil scan sebagai peta kolom lalu menyusun SQL agregat (`SUM`/`COUNT`/`GROUP BY` periode) di `query_database`. Untuk pertanyaan ringkasan (revenue, okupansi, pergerakan tamu), pakai tool laporan **`get_revenue_report` / `get_occupancy_report` dulu** (data teragregasi, auto-refresh); angka basi → `refresh_reports`; `query_database` untuk data mentah ad-hoc.

### 8.3 Contoh prompt ke AI

- *"Daftar database yang terdaftar di MCP."*
- *"Pindai skema database POS, tampilkan semua stored procedure dan trigger-nya."*
- *"Berapa kamar available 2026-12-24 s/d 2026-12-26?"* (tool PMS)
- *"Buat laporan Owner Hotel A bulan ini berdasarkan data FO dan BO, cantumkan sumber dan data yang belum tersedia."*

---

## 9. MCP Tools (Read-Only)

Dikelompokkan per departemen PowerFO + utilitas umum + database. Tool yang mengubah atau menghapus data tidak dipublikasikan.

### Front Office & OTA (Q01–Q35)
| Tool | Fungsi |
|------|--------|
| `check_availability` | Cek ketersediaan kamar untuk tanggal tamu |
| `get_booking` | Lihat detail booking berdasarkan kode |
| `list_bookings` | Daftar semua booking |
| `get_guest_history` | Riwayat tamu berdasarkan query |
| `generate_invoice` | Buat invoice dari booking |
| `occupancy_report` | Laporan occupancy untuk tanggal tertentu |
| `get_room_rack` | Snapshot rack kamar (7 hari default) |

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

### Pengaturan Database & Pindai Skema
| Tool | Fungsi |
|------|--------|
| `list_hotels` | Daftar grup hotel dan database terdaftar |
| `list_databases` | Daftar database terdaftar (FO/POS/BO/custom) + status |
| `scan_database_schema` | Pindai skema penuh (tabel, SP, trigger, index, generator, ...) |
| `describe_database_table` | Detail satu tabel/view |
| `get_fo_business_date` | Baca tanggal operasional FO dari `FOSYSPARAM.FOSYSDATE` |
| `list_fo_rooms` | Daftar kamar dan status live dari tabel `FOROOM` |
| `query_database` | Query SQL baca-saja (SELECT only) |

### Laporan Teragregasi (report database — `reporting.py`)
| Tool | Fungsi |
|------|--------|
| `get_occupancy_report` | Okupansi + arrivals/departures/in-house harian (auto-refresh, TTL 15 menit) |
| `get_revenue_report` | Pendapatan teragregasi daily/weekly/monthly (room + extra) |
| `refresh_reports` | Bangun ulang report dari sumber (pms + database terdaftar); gagal-satu-sumber = warning |

Sumber laporan: **PMS SQLite** (`hotel.db`) + **database terdaftar** (FO/POS/BO/custom, best-effort dari skema terdeteksi). Hasil di `data/report.db` (override: env `HOTEL_MCP_REPORT_DB`). Untuk pertanyaan ringkasan, model memakai tool laporan **dulu** — `query_database` hanya untuk data mentah ad-hoc.

### Firebird GDB (path bebas, di luar registry)
| Tool | Fungsi |
|------|--------|
| `firebird_discover` | Pindai skema file `.gdb` / `.fb` langsung |
| `firebird_query` | Jalankan query SELECT terhadap file GDB |
| `firebird_infer_tools` | Analisis skema → saran MCP tool |

Total: **30 read-only tools**.

---

## 10. MCP Resources (Read-Only via URI)

| URI | Isi |
|-----|-----|
| `hotel://rooms` | Daftar kamar |
| `hotel://fo-rooms` | Daftar kamar PowerFO live, bila hanya ada satu database FO yang cocok |
| `hotel://{hotel}/fo-rooms` | Daftar kamar PowerFO live untuk hotel tertentu |
| `hotel://policies` | Kebijakan hotel |
| `hotel://booking://{kode}` | Detail booking (template) |
| `hotel://invoice://{kode}` | Detail invoice (template) |
| `hotel://room-rack` | Snapshot rack kamar |
| `hotel://night-audits` | Riwayat night audit |
| `hotel://glossary` | Istilah glosarium |
| `hotel://audit-logs` | Log audit ERP |
| `db://list` | Daftar database terdaftar + status |
| `db://{name}/schema` | Skema database (template; ambigu jika nama dipakai beberapa kali) |
| `db://{hotel}/{name}/schema` | Skema database untuk hotel tertentu |

---

## 11. API Endpoint Konsol Web

| Endpoint | Method | Fungsi |
|----------|--------|--------|
| `/` | GET | Konsol pengaturan database (HTML) |
| `/api/databases` | GET | Daftar database + status (tanpa password) |
| `/api/databases` | POST | Tambah / update database (`overwrite: true` untuk update; wajib bearer token admin) |
| `/api/databases/{name}` | DELETE | Hapus pengaturan database (`?hotel=...` bila diperlukan; wajib bearer token admin) |
| `/api/databases/{name}/status` | GET | Status satu database (`?hotel=...` bila diperlukan) |
| `/api/databases/{name}/scan` | POST | Pindai skema (`{"hotel": "...", "include_sources": true/false}`) |
| `/api/databases/{name}/describe` | POST | Detail satu tabel (`{"hotel": "...", "table": "..."}`) |
| `/api/databases/{name}/query` | POST | Query baca-saja (`{"hotel": "...", "sql": "...", "params": [...], "max_rows": 200}`) |

---

## 12. Pengaturan Database per Hotel

File konfigurasi: `./data/databases.json` (override dengan env `HOTEL_MCP_DB_CONFIG`).

Format:

```json
{
  "databases": [
    {"name": "fo", "hotel": "Hotel A", "label": "FO", "type": "firebird", "path": "./data/hotel_a/FO.gdb", "user": "", "password": ""},
    {"name": "pos", "hotel": "Hotel A", "label": "POS", "type": "firebird", "path": "./data/hotel_a/POS.gdb", "user": "", "password": ""},
    {"name": "fo", "hotel": "Hotel B", "label": "FO", "type": "firebird", "path": "db-hotel-b/3050:D:\\Data\\FO.GDB", "user": "", "password": ""},
    {"name": "pos", "hotel": "Hotel B", "label": "POS", "type": "firebird", "path": "./data/hotel_b/POS.gdb", "user": "", "password": ""},
    {"name": "fo", "hotel": "Hotel C", "label": "FO", "type": "firebird", "path": "./data/hotel_c/FO.gdb", "user": "", "password": ""}
  ]
}
```

- File belum ada → otomatis dibuat dengan default FO / POS / BO.
- Tipe yang didukung: **sqlite** (bawaan Python) dan **firebird** (butuh `pip install fdb`).
- Kredensial disimpan di file config ini (lokal) — jangan di-commit (sudah masuk `.gitignore` via `data/`).
- Untuk mode lokal, jalankan `hotel-web --local-admin --host 127.0.0.1` (atau perintah Python di §7). Token tidak diperlukan dan bind ke loopback saja.
- Untuk akses remote, jangan gunakan `--local-admin`; jalankan dengan `--host 0.0.0.0`, atur `HOTEL_MCP_ADMIN_TOKEN` minimal 32 karakter, dan akses API perubahan konfigurasi dengan bearer token melalui jalur/proxy yang aman. Jangan expose konsol tanpa HTTPS dan firewall.
- MCP stdio tidak meminta bearer token dan mengandalkan kontrol akses akun/OS lokal. Batasi akses akun Windows yang dapat menjalankan server stdio atau mengubah environment konfigurasi.
- Contoh konfigurasi sesi PowerShell (atur di environment service/host yang menjalankan server untuk pemakaian permanen):
  ```powershell
  $env:HOTEL_MCP_ADMIN_TOKEN = (python -c "import secrets; print(secrets.token_urlsafe(32))")
  ```
- `list_databases` tidak menampilkan password database. Saat mengubah entri, password kosong mempertahankan password tersimpan.
- Untuk penggunaan online, jalankan konsol web dan MCP Streamable HTTP pada host yang sama atau storage konfigurasi yang sama. Pastikan host MCP dapat mengakses tiap database (path lokal/UNC, atau Firebird DSN remote); port publik harus berada di belakang HTTPS reverse proxy dan firewall. Jangan mengekspos HTTP tanpa proteksi. Penyediaan hosting/domain/sertifikat tidak dilakukan oleh repo ini.
- Nama database harus unik di dalam satu hotel, tetapi nama seperti `fo` atau `pos` boleh dipakai lagi di hotel lain. Koneksi dipilih menggunakan pasangan hotel + nama database. Hotel A/B/C ditampilkan sebagai grup awal, tetapi koneksi database aktual perlu ditambahkan admin; `list_hotels` menandai grup yang belum punya koneksi. Semua klien yang terhubung ke endpoint MCP saat ini dapat melihat semua hotel terdaftar, jadi jangan gunakan endpoint bersama untuk tenant yang harus terisolasi tanpa menambahkan autentikasi dan pembatasan akses per hotel.

---

## 13. Testing

Semua tes menggunakan `pytest`:

```bash
.venv/bin/pytest -q
```

Tes mencakup MCP server (stdio end-to-end), query SELECT-only, prompt laporan per peran, koneksi database per hotel, konsol web, dan scan skema.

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

### (Opsional) Bot Telegram Agent Hotel

Bot Telegram menjadi antarmuka percakapan untuk agent hotel. Bot memuat `SKILL.md`, `03_system_prompt_agent.txt`, serta skill domain dari `skill/hotel_agent_skills_bundle/`; jalur bundle dapat diubah dengan `HOTEL_AGENT_SKILLS_DIR`. Install optional dependencies:

```bash
pip install -e ".[telegram]"
```

Salin `.env.example` menjadi `.env`, lalu isi token BotFather. Bot dan konsol MCP memakai
`HOTEL_TELEGRAM_PROFILES_DB` yang sama sehingga registrasi pending dapat disetujui admin
langsung dari konsol MCP.

Jalankan bot dari root project:

```bash
hotel-telegram-bot
```

Di Telegram:

- `/id` menampilkan Telegram user ID yang tercantum pada registrasi pending.
- `/register` memilih hotel dari registry MCP, lalu mengisi nama, department, jabatan/peran, email opsional, dan zona waktu.
- `/me` melihat profil dan `/cancel` membatalkan proses registrasi.

User hanya dapat menggunakan chat pribadi dan harus menyelesaikan `/register` lalu
menunggu approval admin di konsol MCP. Registrasi pending tampil pada bagian
"Registrasi Telegram Pending"; admin dapat memilih **Approve** atau **Tolak**.
Setelah disetujui, bot membaca status tersebut langsung dari SQLite bersama dan
mengaktifkan akses hotel tanpa restart. Setiap giliran agent memakai registry MCP
sementara yang hanya berisi database hotel yang disetujui. Database SQLite PMS
bawaan juga dipisahkan per hotel di `HOTEL_TELEGRAM_DB_DIR` (default
`./data/telegram_hotels`); `HOTEL_MCP_DB_PATH` tetap untuk server MCP standalone.
Profil dipisahkan berdasarkan Telegram user ID dan disimpan pada SQLite lokal.
Jabatan/peran/department yang diisi user tetap konteks deklaratif, bukan RBAC;
batas database diterapkan pada level hotel, bukan department.

Registrasi dapat dipilih hanya dari hotel yang ada di registry MCP. Perubahan
registry memerlukan restart bot agar daftar hotel terbaru dimuat. Token disimpan
hanya di `.env` lokal dan jangan commit atau kirimkan ke chat. Semua permintaan
agent tetap bersifat baca-saja.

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

> Untuk pemakaian rutin, daftarkan GDB lewat konsol web agar bisa di-scan lengkap (termasuk **stored procedure & trigger**) via `scan_database_schema`.

---

## 16. Catatan Penting

- MCP hanya mengekspos operasi baca; perubahan data operasional tidak dapat dilakukan lewat MCP.
- `query_database` / endpoint `/query` hanya menerima satu statement `SELECT`; operasi tulis ditolak.
- Mode lokal konsol web (`--local-admin`) hanya mengizinkan perubahan dari loopback. Untuk akses jaringan, matikan mode tersebut dan gunakan bearer token admin; lindungi dengan HTTPS reverse proxy dan firewall.
- Repo PowerFO asli (`https://github.com/Aldi451/PowerFO.git`) private (403), tidak bisa di-clone — referensi utama adalah `server.py` lokal.

---

## 17. Lisensi

MIT — lihat `LICENSE`.

Dibangun oleh Aldi451. Gas! 🚀
