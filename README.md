# Power Pro Hotel System — MCP Server + Web Dashboard

Project ini adalah **Hotel PMS (Property Management System)** berbasis **MCP (Model Context Protocol)** yang dibangun dengan **Python + Official MCP SDK (`mcp`)**. Ada 2 sisi:

- **MCP Server** (`src/hotel_mcp/server.py`) — 33 tools + 8 resources, bisa dipanggil AI client (Claude Desktop, Cursor, dll.) lewat stdio / HTTP.
- **Web Dashboard** (`src/hotel_mcp/web.py`) — Starlette + Uvicorn, halaman Login, Dashboard, Front Desk, dan Cashiering yang frontend-nya memanggil API REST langsung.

100% gratis, tanpa API key berbayar, SQLite bawaan sebagai database.  
Login default: user `ADMIN` / password `pps88`. Server stabil di port `8850`.

---

## 0. Workflow Singkat — Dari Depan ke Belakang

Berikut alur data dari layar pengguna (frontend) hingga database (backend), **dari depan kebelakang**:

```text
[Pengguna / AI Client]
        │
        ▼
┌───────────────┐      HTTP / JSON        ┌─────────────────────┐
│   Web UI      │ ◄─────────────────────► │   Starlette Web     │
│ (Login,       │      (API REST)         │   hotel_mcp.web     │
│  Dashboard,   │                           │  - /api/login       │
│  Cashiering,  │                           │  - /api/fo/query    │
│  Front Desk,  │                           │  - /api/invoice     │
│  AI Chat)     │                           │  - /api/charges     │
│  (port 8850)  │                           │  - /api/payments    │
└───────────────┘                           │  - /api/agent       │
        │                                   │  - /api/erp/execute │
        │                                   └──────────┬────────┘
        │                                              │
        ▼                                              ▼
┌───────────────┐      MCP (stdio/HTTP)   ┌─────────────────────┐
│   AI Host     │ ◄─────────────────────► │  MCP Server         │
│ (Claude,      │      JSON-RPC 2.0       │  hotel_mcp.server   │
│  Cursor, dll) │                           │  - 33 tools         │
└───────────────┘                           │  - 8 resources      │
                                            └──────────┬────────┘
                                                       │
                                                       ▼
                                            ┌─────────────────────┐
                                            │   SQLite (hotel.db) │
                                            │  HotelStorage PMS   │
                                            └─────────────────────┘
```

Langkah kerja dari depan ke belakang:

| Tahap | Apa yang terjadi | File / Komponen |
|-------|------------------|-----------------|
| **1. Frontend** | Pengguna buka browser, login, pilih halaman (Dashboard / Cashiering / Front Desk), atau AI ketik perintah | `web.py` (`LOGIN_HTML`, `DASHBOARD_HTML`, `FRONTDESK_HTML`, `CASHIERING_HTML`) |
| **2. Web API** | Frontend memanggil endpoint REST (`/api/fo/query`, `/api/invoice/{code}`, `/api/charges`, `/api/payments`, `/api/agent`) | `web.py` (rute Starlette + session cookie) |
| **3. MCP Server** | Web / AI client memanggil MCP tool melalui JSON-RPC (2-step confirmation untuk aksi destruktif) | `server.py` (`create_server`, 33 tools, 8 resources) |
| **4. Storage** | Semua query / mutasi diteruskan ke HotelStorage SQLite PMS (booking, invoice, charge, payment, housekeeping, AR/AP/GL, POS, inventory, engineering, IT, ERP) | `db.py` (`HotelStorage`) |
| **5. Database** | Data disimpan di `hotel.db` (SQLite) — satu file, tanpa server database terpisah | `hotel.db` (dibuat otomatis saat pertama kali dijalankan) |

---

## 1. Apa yang Ada di Project Ini

| Komponen | Isi |
|----------|-----|
| **MCP Server** | 33 tools mencakup 10 departemen PowerFO (FO, HK, AR, AP, GL, POS, Inventory, Engineering, IT, ERP) + Glossary, Troubleshoot, Analyze, ERP Execute |
| **MCP Resources** | 8 resource read-only via URI (rooms, policies, booking, invoice, room rack, night audits, glossary, audit logs) |
| **Web Dashboard** | Login (match desain referensi), Dashboard, Front Desk, Cashiering (guest folio + extra charge + pembayaran), side panel AI Chat |
| **Agent AI** | `run_agent_turn` dengan dataset routing, guardrails, dan 2-step confirmation untuk aksi write |
| **Database** | SQLite PMS (`db.py`, `HotelStorage`) — semua metode query baru sudah ada |
| **Dataset** | `src/hotel_mcp/datasets/hotel_mcp_dataset_1100.jsonl` (1100 record) |
| **Tests** | 18 tes (`pytest`) — semua lolos |
| **Runner Windows** | `run.bat` — tanpa venv, install langsung ke system Python, port 8850 |

---

## 2. Struktur Proyek

```text
Project-buat-MCP/
├── README.md               # Panduan ini (workflow depan ke belakang)
├── LICENSE                 # MIT
├── .gitignore
├── pyproject.toml          # Packaging + entry point (hotel-mcp, hotel-web)
├── run.bat                 # Windows: jalankan web server di port 8850 (system Python, no venv)
├── UI.zip                  # Referensi screenshot UI asli PowerFO
├── hotel_mcp_ai_dataset_1100.zip
├── src/hotel_mcp/
│   ├── __init__.py
│   ├── server.py           # MCP server: 33 tools + 8 resources
│   ├── web.py              # Starlette web app: login, dashboard, frontdesk, cashiering, API REST
│   ├── db.py               # HotelStorage SQLite PMS (semua metode query/mutasi)
│   ├── agent.py            # run_agent_turn, dataset routing, guardrails, 2-step confirm
│   ├── dataset_loader.py   # Loader dataset JSONL
│   ├── powerpro_erp.py     # Modul ERP eksekusi
│   └── datasets/
│       └── hotel_mcp_dataset_1100.jsonl
├── scripts/
│   ├── test_client.py          # Demo MCP client end-to-end (stdio)
│   ├── interactive_sandbox.py  # Sandbox CLI interaktif (tanpa Node.js)
│   └── local_llm_client.py     # Bridge ke LLM lokal (Ollama / llama.cpp)
├── tests/
│   ├── test_hotel_mcp.py       # Test MCP server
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
4. Jalankan uvicorn di `http://0.0.0.0:8850`
5. Tampilkan info login default: `ADMIN` / `pps88`

### Atau jalan manual (macOS / Linux / terminal)

```bash
# Buat venv (opsional tapi disarankan)
python3 -m venv .venv
.venv/bin/pip install --upgrade pip
.venv/bin/pip install starlette uvicorn "mcp>=2.0.0" pydantic
.venv/bin/pip install --no-deps -e .

# Jalankan web dashboard
PYTHONPATH=src .venv/bin/python -m uvicorn hotel_mcp.web:create_web_app --factory --host 0.0.0.0 --port 8850

# Atau jalankan MCP server langsung (stdio)
.venv/bin/hotel-mcp
```

Buka browser: `http://localhost:8850` → login dengan `ADMIN` / `pps88`.

---

## 4. Workflow Pengguna — Dari Depan ke Belakang

### 4.1 Login
Buka `http://localhost:8850/login`. Masukkan:
- **User ID:** `ADMIN`
- **Password:** `pps88`

Sesi disimpan dalam cookie (`session_id`, HttpOnly). Setelah login, redirect ke `/dashboard`.

### 4.2 Dashboard (`/dashboard`)
Ringkasan sekejap hotel: occupancy hari ini, estimasi ADR, RevPAR, arrivals/departures. Data dari endpoint `/api/powerfo` yang ambil dari `HotelStorage` + rack kamar.

### 4.3 Cashiering (`/cashiering`) — FO Cashier / Guest Folio
Halaman untuk kasir Front Office:
1. **Pilih booking** dari dropdown → buka Guest Folio (subtotal kamar, extra charge, PPN 11%, grand total, sudah dibayar, sisa tagihan).
2. **Post Extra Charge** — tambah charge ke folio (kategori: breakfast, extra bed, laundry, minibar, late checkout, lainnya) via `/api/charges`.
3. **Terima Pembayaran / DP** — catat pembayaran (metode: QRIS, transfer, cash, EDC/Card) via `/api/payments`.
4. **Cetak Folio** — `window.print()`.
5. **Side panel AI Chat** — ketik perintah bebas atau pilih chip (Analisis Occ%, Glosarium, Buat Tiket IT) yang menghubungi `/api/agent` (MCP).

### 4.4 Front Desk (`/frontdesk`)
Manajemen reservasi, check-in/check-out, status kamar, housekeeping, dan guest request.

### 4.5 AI Chat (via MCP)
Di setiap halaman ada tombol **AI Chat**. Ketik perintah dalam bahasa Indonesia, contoh:
- *"Buatkan reservation atas nama Rifaldi kamar 101 check-in 2026-12-08 check-out 2026-12-09"*
- *"Analisis tren occupancy untuk periode yang dipilih"*
- *"Apa itu Room Blocking?"* (glossary)
- *"Tolong buat tiket bantuan IT"*

Agent akan route ke tool yang sesuai, kalau aksi mengubah data akan minta konfirmasi 2 langkah dulu.

---

## 5. 33 MCP Tools — Dari Depan ke Belakang

Dikelompokkan per departemen PowerFO (10 departemen) + utilitas umum.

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

Total: **33 tools**.

---

## 6. 8 MCP Resources (Read-Only via URI)

Semua resource hanya untuk membaca konteks, diakses via URI:

| URI | Isi |
|-----|-----|
| `rooms://index` | Daftar kamar |
| `policies://index` | Kebijakan hotel |
| `booking://{kode}` | Detail booking |
| `invoice://{kode}` | Detail invoice |
| `room-rack://index` | Snapshot rack kamar |
| `night-audits://index` | Riwayat night audit |
| `glossary://index` | Istilah glosarium |
| `audit-logs://index` | Log audit sistem |

---

## 7. API Endpoint Web (REST)

Semua endpoint butuh sesi login (`ADMIN`/`pps88`) kecuali `/api/login`.

| Endpoint | Method | Fungsi |
|----------|--------|--------|
| `/api/login` | POST | Login, dapatkan session cookie |
| `/api/logout` | POST | Keluar / hapus sesi |
| `/api/powerfo` | GET | Ringkasan dashboard (occupancy, ADR, RevPAR, arrivals, departures) |
| `/api/bookings` | POST | Buat booking baru |
| `/api/invoice/{kode}` | GET | Lihat invoice & folio booking |
| `/api/charges` | POST | Tambah extra charge |
| `/api/payments` | POST | Catat pembayaran |
| `/api/requests` | POST | Buat guest request |
| `/api/request-status` | ... | Update status request |
| `/api/guests` | ... | Data tamu |
| `/api/night-audit` | POST | Jalankan night audit |
| `/api/agent` | POST | Kirim pesan ke AI agent (MCP) |
| `/api/action` | POST | Eksekusi aksi agent |
| `/api/fo/query` | POST | Query Front Office |
| `/api/hk/query` | POST | Query Housekeeping |
| `/api/ar/query` | POST | Query AR |
| `/api/ap/query` | POST | Query AP |
| `/api/gl/query` | POST | Query GL / Keuangan |
| `/api/pos/query` | POST | Query POS |
| `/api/inventory/query` | POST | Query Inventory |
| `/api/engineering/query` | POST | Query Engineering |
| `/api/it/query` | POST | Query IT |
| `/api/glossary` | POST | Cari glosarium |
| `/api/troubleshoot` | POST | Diagnostik masalah |
| `/api/analyze` | POST | Analisis metrik |
| `/api/erp/execute` | POST | Eksekusi ERP |

Halaman HTML:
| Route | Fungsi |
|-------|--------|
| `/login` | Halaman login |
| `/dashboard` | Dashboard |
| `/frontdesk` | Front Desk |
| `/cashiering` | Cashiering / Guest Folio |

---

## 8. Testing

Semua tes menggunakan `pytest`:

```bash
.venv/bin/pytest -q
```

Hasil: **18 passed**.  
Tes mencakup MCP server, protocol, dataset 1100, dan agent 100 prompt.

---

## 9. Hubungkan ke AI Client (Claude Desktop, Cursor, dll.)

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
- **Cursor**: `~/.cursor/mcp.json` atau `.cursor/mcf.json` di root project
- **Antigravity CLI (`agy`)**: `~/.gemini/config/mcp_config.json`

Lalu restart penuh aplikasi client agar konfigurasi terbaca.

---

## 9b. Pakai Google Gemini API sebagai LLM Agen (tanpa LLM lain)

Kalau kamu **ga mau pakai LLM/OpenAI-compatible wrapper** dan mau pakai **Gemini API langsung** sebagai otak agen MCP, atur environment variable ini sebelum menjalankan server:

| Env Var | Contoh | Keterangan |
|---------|--------|------------|
| `GEMINI_API_KEY` | `AIzaSyXXXX...` | API key dari Google AI Studio (wajib) |
| `GEMINI_MODEL` | `gemini-1.5-flash` | Model Gemini (default: `gemini-1.5-flash`) |

Contoh di Linux/macOS:

```bash
export GEMINI_API_KEY="AIzaSyXXXXXXXXXXXXXXXXXXXXXXX"
export GEMINI_MODEL="gemini-1.5-flash"
PYTHONPATH=src .venv/bin/python -m uvicorn hotel_mcp.web:create_web_app --factory --host 0.0.0.0 --port 8850
```

Contoh di Windows (PowerShell):

```powershell
$env:GEMINI_API_KEY="AIzaSyXXXXXXXXXXXXXXXXXXXXXXX"
$env:GEMINI_MODEL="gemini-1.5-flash"
```

Agen MCP (`src/hotel_mcp/agent.py`) akan otomatis deteksi `GEMINI_API_KEY`. Kalau ada, Gemini API akan digunakan sebagai LLM utama untuk function calling terhadap 33 MCP tools. Kalau tidak ada, agen akan fallback ke OpenAI-compatible LLM (`HOTEL_LLM_BASE_URL`) atau built-in agent (tanpa LLM).

Buat file `.env` di root project (opsional):

```
GEMINI_API_KEY=AIzaSyXXXXXXXXXXXXXXXXXXXXXXX
GEMINI_MODEL=gemini-1.5-flash
```

---

## 11. Firebird GDB Database Support

Hotel-mcp sekarang mendukung database Firebird (file `.gdb` / `.fb`) sebagai sumber data tambahan. Fitur ini memungkinkan MCP untuk **mempelajari skema database Firebird** dan menebak API/MCP tool apa saja yang dibutuhkan, sehingga bisa dikembangkan ke hotel-mcp.

### 11a. Install driver Firebird

Driver `fdb` adalah opsional. Instal jika ingin menggunakan fitur Firebird:

```bash
.venv/bin/pip install fdb
```

### 11b. MCP Tools untuk Firebird

| Tool | Fungsi |
|------|--------|
| `firebird_discover` | Pindai skema file `.gdb` / `.fb` (tabel, kolom, tipe, estimasi baris) |
| `firebird_query` | Jalankan query SQL (SELECT only) terhadap file GDB |
| `firebird_infer_tools` | Analisis skema dan kembalikan daftar saran MCP tool yang diperlukan |

Contoh pemanggilan via MCP client:

```json
{
  "name": "firebird_discover",
  "arguments": { "gdb_path": "./data/hotel.gdb" }
}
```

### 11c. Web Endpoint untuk Firebird

Semua endpoint butuh sesi login (`ADMIN` / `pps88`):

| Endpoint | Method | Fungsi |
|----------|--------|--------|
| `/api/firebird/discover` | POST | Pindai skema GDB |
| `/api/firebird/query` | POST | Jalankan query SQL terhadap GDB |
| `/api/firebird/infer-tools` | POST | Inferensi MCP tool dari skema GDB |

Halaman UI: `/firebird` — tersedia di sidebar navigasi setelah login.

### 11d. "Mempelajari API yang dibutuhkan oleh GDB"

Fitur inti dari dukungan Firebird adalah **inferensi tool**:

1. `firebird_discover` membaca `RDB$RELATIONS` dan `RDB$RELATION_FIELDS` dari file GDB untuk mengetahui tabel dan kolom apa saja yang ada.
2. `infer_mcp_tools_from_schema()` mencocokkan nama tabel dengan konsep hotel (ROOM → kamar, GUEST → tamu, BOOKING → reservasi, INVOICE → tagihan, PAYMENT → pembayaran, dll.).
3. Untuk setiap tabel yang cocok, sistem menyarankan MCP tool read + write yang sesuai (misalnya `fo_query_room`, `hk_query_housekeeping`, `ar_query_ar`).
4. Hasilnya (`discovered_tools`) bisa digunakan sebagai acuan saat mengembangkan fitur baru ke hotel-mcp, sehingga tidak perlu menebak — struktur database Firebird yang memberi tahu tool apa yang harus dibuat.

Contoh output `firebird_infer_tools`:

```json
{
  "ok": true,
  "total_tables": 12,
  "total_columns": 89,
  "discovered_tools": [
    { "table": "ROOM", "label": "Kamar", "suggested_tool": "fo_query_room", "tool_group": "fo_query", "read_only": false },
    { "table": "GUEST", "label": "Tam", "suggested_tool": "fo_query_guest", "tool_group": "fo_query", "read_only": false },
    { "table": "INVOICE", "label": "Tagihan / Invoice", "suggested_tool": "fo_query_invoice", "tool_group": "fo_query", "read_only": false }
  ]
}
```

---

## 10. Credential Default & Catatan

| Item | Nilai |
|------|-------|
| User ID | `ADMIN` |
| Password | `pps88` |
| Port web | `8850` |
| Database | `hotel.db` (SQLite, otomatis dibuat) |
| Dataset | `hotel_mcp_dataset_1100.jsonl` (1100 record) |

**Catatan penting:**
- Aksi yang mengubah data (create booking, cancel, charge, payment, ERP execute) melalui agent memakai **2-step confirmation** — agent akan minta konfirmasi sebelum dieksekusi.
- Semua endpoint web terlindungi sesi login. Jika sesi habis (401), frontend otomatis redirect ke `/login`.
- Repo PowerFO asli (`https://github.com/Aldi451/PowerFO.git`) private (403), tidak bisa di-clone — referensi utama adalah `server.py` lokal.

---

## 11. Lisensi

MIT — lihat `LICENSE`.

Dibangun oleh Aldi451. Gas! 🚀