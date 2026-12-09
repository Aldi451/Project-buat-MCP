# Power Pro Hotel System — MCP Server + Konsol Pengaturan Database

Project ini adalah **Hotel PMS (Property Management System)** berbasis **MCP (Model Context Protocol)** yang dibangun dengan **Python + Official MCP SDK (`mcp`)**. Ada 2 sisi:

- **MCP Server** (`src/hotel_mcp/server.py`) — **42 tools + 10 resources**, bisa dipanggil AI client (Claude Desktop, Cursor, Gemini CLI, Ollama, ChatGPT connectors, dll.) lewat stdio / HTTP.
- **Konsol Web** (`src/hotel_mcp/web.py`) — halaman **pengaturan database tanpa login**: daftar/tambah/hapus database (FO, POS, BO + custom), pindai skema, describe tabel, dan query baca-saja.

> **Fitur login sudah dihapus** — tidak ada lagi halaman login, sesi, dashboard, frontdesk, atau cashiering. Yang tersisa: **fitur MCP** dan **membaca database**.

100% gratis, tanpa API key berwayar untuk MCP itu sendiri — server MCP berjalan di atas protokol standar sehingga **bisa dijalankan di AI model apa saja** yang mendukung MCP. SQLite bawaan sebagai database PMS. Server stabil di port `8850`.

---

## 0. Workflow Singkat — Dari Depan ke Belakang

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
                                         │   │ schema_scan         │
                                         └──►│ (FO/POS/BO/custom)  │
                                             └──────────┬──────────┘
                                                        ▼
                                     ┌──────────────────────────────────┐
                                     │  SQLite (hotel.db) — PMS bawaan  │
                                     │  + database FO / POS / BO /      │
                                     │    custom (sqlite / firebird)    │
                                     └──────────────────────────────────┘
```

Langkah kerja dari depan ke belakang:

| Tahap | Apa yang terjadi | File / Komponen |
|-------|------------------|-----------------|
| **1. AI Client** | Model AI apa saja memanggil MCP tool via JSON-RPC (stdio / streamable-http) | `server.py` (`create_server`, 42 tools, 10 resources) |
| **2. Pengaturan DB** | Daftar/tambah/hapus database FO, POS, BO, atau custom | `db_registry.py` (`data/databases.json`) |
| **3. Pindai Skema** | Baca tabel, kolom, view, stored procedure, trigger, index, generator, dll. | `schema_scan.py` |
| **4. Query Baca-Saja** | SQL SELECT terhadap database terdaftar (penulisan ditolak) | `schema_scan.run_read_query` |
| **5. Konsol Web** | UI tanpa login untuk langkah 2–4 di browser | `web.py` (Starlette, port 8850) |
| **6. Storage PMS** | Booking, invoice, charge, payment, housekeeping, AR/AP/GL, POS, inventory, ERP | `db.py` (`HotelStorage`) |
| **7. Database** | `hotel.db` (SQLite PMS) dibuat otomatis; database external menunggu path diatur user | `./data/` |

---

## 1. Apa yang Ada di Project Ini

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
| **Tests** | 19 tes (`pytest`) — semua lolos |
| **Runner Windows** | `run.bat` — tanpa venv, install langsung ke system Python, port 8850 |

---

## 2. Struktur Proyek

```text
Project-buat-MCP/
├── README.md               # Panduan ini (workflow depan ke belakang)
├── LICENSE                 # MIT
├── .gitignore
├── pyproject.toml          # Packaging + entry point (hotel-mcp, hotel-web)
├── run.bat                 # Windows: jalankan konsol web di port 8850 (system Python, no venv)
├── UI.zip                  # Referensi screenshot UI asli PowerFO
├── hotel_mcp_ai_dataset_1100.zip
├── src/hotel_mcp/
│   ├── __init__.py
│   ├── server.py           # MCP server: 42 tools + 10 resources
│   ├── web.py              # Konsol pengaturan database (TANPA login)
│   ├── db_registry.py      # Pengaturan database: FO/POS/BO + custom (data/databases.json)
│   ├── schema_scan.py      # Pindai skema: tabel, SP, trigger, index, generator, ...
│   ├── db.py               # HotelStorage SQLite PMS (semua metode query/mutasi)
│   ├── agent.py            # run_agent_turn, dataset routing, guardrails, 2-step confirm
│   ├── dataset_loader.py   # Loader dataset JSONL
│   ├── firebird_db.py      # Modul Firebird (.gdb/.fb)
│   ├── powerpro_erp.py     # Modul ERP eksekusi
│   └── datasets/
│       └── hotel_mcp_dataset_1100.jsonl
├── scripts/
│   ├── test_client.py          # Demo MCP client end-to-end (stdio)
│   ├── interactive_sandbox.py  # Sandbox CLI interaktif (tanpa Node.js)
│   └── local_llm_client.py     # Bridge ke LLM lokal (Ollama / llama.cpp)
├── tests/
│   ├── test_hotel_mcp.py       # Test MCP server + konsol web
│   ├── test_database_tools.py  # Test tool database & pindai skema via MCP
│   ├── test_mcp_server.py      # Test MCP protocol
│   ├── test_dataset_1100.py    # Test dataset
│   └── test_agent_100_prompts.py # Test agent 100 prompt
├── docs/
│   ├── replikasi-lokal-hotel-mcp.png
│   └── ANTIGRAVITY_CLI_GUIDE.md
└── ui_reference/             # 24 screenshot referensi UI (PNG)
```

---

## 3. Cara Install & Jalankan (Windows / Lokal)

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

# Atau jalankan MCP server langsung (stdio)
.venv/bin/hotel-mcp
```

Buka browser: `http://localhost:8850` → langsung konsol pengaturan database.

> Untuk fitur Firebird (.gdb/.fb): `.venv/bin/pip install fdb`

---

## 4. Workflow Pengguna

### 4.1 Konsol Pengaturan Database (`/`)

Buka `http://localhost:8850` — tanpa login. Tersedia:

1. **Database Terdaftar** — default `fo`, `pos`, `bo` (Firebird, path `./data/FO.gdb` dll. — silakan ubah path-nya sesuai mesin Anda). Status tiap entry: file ada/tidak, driver siap/tidak, ukuran file.
2. **Tambah / Ubah Database** — isi nama (id unik), label, tipe (`sqlite` / `firebird`), path file, dan kredensial firebird (opsional) → **Simpan**. Bisa juga **Ubah** entry yang sudah ada atau **Hapus** (file database tidak ikut terhapus).
3. **Pindai Skema** — pilih database → hasilnya: jumlah tabel/view/kolom/procedure/trigger/index/generator/exception/domain, detail tiap objek (kolom, parameter SP, timing trigger, source DDL bila dicentang), plus saran MCP tool (`discovered_tools`).
4. **Describe 1 Tabel** — kolom lengkap + index + trigger terkait satu tabel.
5. **Query Baca-Saja** — hanya `SELECT / WITH / PRAGMA / EXPLAIN`, maksimal 1 perintah, hasil dibatasi 1000 baris.

### 4.2 Lewat MCP (AI model apa saja)

Hubungkan MCP client ke `hotel-mcp` (lihat §6). Lewat MCP, AI Anda memakai tool:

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

Alur yang disarankan untuk AI: `list_databases` → `scan_database_schema` → `describe_database_table` → `query_database`.

### 4.3 Contoh prompt ke AI

- *"Daftar database yang terdaftar di MCP."*
- *"Pindai skema database POS, tampilkan semua stored procedure dan trigger-nya."*
- *"Berapa kamar available 2026-12-24 s/d 2026-12-26?"* (tool PMS)
- *"Buatkan reservation atas nama Rifaldi kamar 101 check-in 2026-12-08 check-out 2026-12-09"* (2-step confirmation)

---

## 5. 42 MCP Tools — Dari Depan ke Belakang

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

## 6. 10 MCP Resources (Read-Only via URI)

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

## 7. API Endpoint Konsol Web (REST, tanpa login)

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

## 8. Pengaturan Database (FO, POS, BO + Custom)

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

## 9. Testing

Semua tes menggunakan `pytest`:

```bash
.venv/bin/pytest -q
```

Hasil: **19 passed**.  
Tes mencakup MCP server, protocol, konsol web + API database, tool database & pindai skema via MCP, dataset 1100, dan agent 100 prompt.

---

## 10. Hubungkan ke AI Client (Claude Desktop, Cursor, Gemini CLI, Ollama, dll.)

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

## 11. Firebird GDB Database Support

Selain registry (§8), ada 3 tool yang bekerja langsung dengan path file `.gdb` / `.fb`:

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

## 12. Catatan Penting

- Aksi yang mengubah data (create booking, cancel, charge, payment, ERP execute) melalui agent memakai **2-step confirmation** — agent akan minta konfirmasi sebelum dieksekusi.
- `query_database` / endpoint `/query` **hanya SQL baca-saja** (SELECT/WITH/PRAGMA/EXPLAIN); perintah tulis ditolak.
- Tidak ada lagi sesi login — konsol web terbuka di jaringan lokal. Jangan exposer port 8850 ke internet publik tanpa proteksi tambahan.
- Repo PowerFO asli (`https://github.com/Aldi451/PowerFO.git`) private (403), tidak bisa di-clone — referensi utama adalah `server.py` lokal.

---

## 13. Lisensi

MIT — lihat `LICENSE`.

Dibangun oleh Aldi451. Gas! 🚀
