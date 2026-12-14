# Panduan Menyambungkan & Menyempurnakan `hotel-mcp` di Antigravity CLI (`agy`)

Dokumen ini khusus untuk menyambungkan **Hotel Management MCP (`hotel-mcp`)** ke **Antigravity CLI (`agy`)** atau aplikasi Antigravity agar kamu bisa langsung mengetes dan menyempurnakan tools-nya secara iteratif.

---

## 1. Pasang `hotel-mcp` ke Antigravity (`~/.gemini/config/mcp_config.json`)

Edit (atau buat jika belum ada) file `~/.gemini/config/mcp_config.json` dengan **path absolut lengkap** ke virtual environment proyek ini:

```json
{
  "mcpServers": {
    "hotel-mcp": {
      "command": "/ABSOLUTE/PATH/TO/Project-buat-MCP/.venv/bin/hotel-mcp",
      "args": ["--db-path", "/ABSOLUTE/PATH/TO/Project-buat-MCP/data/hotel.db"]
    }
  }
}
```

> **Windows:** Gunakan double backslash `\\`, misalnya:
> `"command": "C:\\Users\\nama\\Project-buat-MCP\\.venv\\Scripts\\hotel-mcp.exe"`
> `"args": ["--db-path", "C:\\Users\\nama\\Project-buat-MCP\\data\\hotel.db"]`

Setelah menyimpan config:
1. Jalankan ulang `agy` (atau restart penuh aplikasi Antigravity).
2. Ketik `/mcp` di Antigravity CLI untuk memastikan `hotel-mcp` berstatus aktif dan **45 tools + 11 resources** (termasuk modul **PowerFO** + pengaturan database) terdeteksi.

Semua tool tulis dinonaktifkan secara default. Aktifkan hanya tool yang diperlukan melalui allowlist server; status kamar FO juga memakai allowlist kamar dan kode status. Lihat bagian pengaturan database di `README.md`.

---

## 2. Jalankan Konsol Pengaturan Database (`hotel-web`)

Jalankan konsol web **tanpa login** untuk mengelola database FO / POS / BO / custom dan memindai skemanya:

```bash
.venv/bin/hotel-web --port 8850
```

Buka `http://localhost:8850` di browser — daftar database + status, tambah/ubah/hapus database custom, **pindai skema** (tabel, view, stored procedure, trigger, index, generator), describe tabel, dan query baca-saja. Lewat MCP di Antigravity CLI, fitur yang sama tersedia sebagai tool `list_databases`, `scan_database_schema`, `query_database`, dll.

---

## 3. Contoh Prompt Tes PowerFO di Antigravity CLI

Coba langsung ketik perintah natural berikut di `agy`:
- *"Cek kamar kosong tanggal 2026-12-24 sampai 2026-12-26 untuk 2 tamu."*
- *"Tampilkan PowerFO Room Rack (`VC`/`VD`/`OC`/`OD`/`OO`) dan 7-day density chart hari ini."*
- *"Simpan profil tamu VIP: Budi Santoso, HP 08123456789, tier gold, preferensi kamar non-smoking."*
- *"Buatkan booking Walk-In kamar 201 atas nama Budi untuk 2 malam mulai hari ini."* *(Pastikan AI memanggil preview dulu, baru confirm setelah kamu setujui!)*
- *"Perpanjang stay HTL-1001 1 malam lagi, tambahkan charge sarapan 2x Rp 100.000, catat DP Rp 500.000 via QRIS, lalu tampilkan invoice-nya."*
- *"Catat guest request kamar 201: minta extra pillow (prioritas high), lalu tampilkan antrian runner yang masih open."*
- *"Jalankan Night Audit hari ini untuk melihat ADR, RevPAR, dan memajukan Business Date hotel."*

---

## 4. Arsitektur Fitur PowerFO yang Sudah Tereplikasi

Seluruh workflow inti **PowerFO (Power Pro Front Office)** kini tersedia lewat MCP Tools/Resources & Web PMS:
1. **Room Rack (`VC`/`VD`/`OC`/`OD`/`OO`) & Visual Density Chart 7 Hari** (`get_room_rack`, `hotel://room-rack`).
2. **Reservations & Walk-In Registration** (`source`: `walk_in`/`direct`/`ota`/`corporate`, `guarantee_type`: `guaranteed`/`tentative`, `extend_stay`, `mark_no_show`).
3. **FO Cashier / Guest Folio** (`add_charge`, `record_payment`, `generate_invoice` dengan PPN 11% & Weekend Surcharge +20%, `hotel://invoice/{booking_code}`).
4. **Housekeeping & Runner Requests** (`create_guest_request`, `update_guest_request`, `list_guest_requests`).
5. **Guest CRM** (`upsert_guest_profile`, `get_guest_history`).
6. **Night Audit / End of Day** (`run_night_audit`, `hotel://night-audits` — hitung Occupancy %, Room Revenue, ADR, RevPAR, No-Show sweep, dan rollover `business_date` +1 hari).
