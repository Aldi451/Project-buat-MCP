# Arsitektur Pengelompokan Skill & Routing AI Agent Perhotelan

## 1. Peta Routing: Pertanyaan (1–100) → 7 Skill Domain

| Skill Domain | Nomor Pertanyaan | Fokus Utama Tool / Query |
| :--- | :--- | :--- |
| `skill_revenue_and_pms_metrics` | 36–37, 42–55, 67–68, 84, 93–94 | Okupansi, ADR, RevPAR, *pickup*, *forecast*, *market segment*, *channel mix*, performa revenue |
| `skill_accounting_ar_ap_and_audit` | 1–10, 20, 25, 28–30, 32–35, 77, 79–80, 99 | *Daily revenue*, rekonsiliasi FO-GL, *void/rebate*, *AR aging*, *high balance*, *AP due*, *cash position*, *night audit*, *petty cash* |
| `skill_cost_control_and_inventory` | 11–19, 27, 59, 98 | *Food & Bev cost %*, *price variance*, *stock opname*, *slow-moving/expiry*, *pending PO*, *CPOR* (*utility*, *HK*, *laundry*), *officer check* |
| `skill_fb_and_outlet_operations` | 56–58, 66 | *Outlet revenue*, *average check*, *table turnover*, *menu engineering*, *BEO/banquet*, *MOD* (*spa/laundry*) |
| `skill_hr_engineering_and_compliance` | 21–24, 38, 60–63, 70, 88–89, 95 | *Payroll ratio*, *overtime*, *service charge*, *attendance*, *turnover*, *OOO/OOS*, *preventive maintenance*, *work order*, *compliance/tax* |
| `skill_guest_experience_and_service` | 39–41, 69, 96 | VIP/permintaan tamu, keluhan, ulasan, *repeat guest*, *guest satisfaction* |
| `skill_executive_pl_and_strategy` | 26, 31, 64–65, 71–76, 78, 81–83, 85–87, 90–92, 97, 100 | *MTD/YTD P&L*, *GOP & GOP margin*, *NOI/EBITDA*, *owner's draw*, *ROI*, *flow-through*, *break-even*, *CapEx*, *FF&E reserve*, *stress test* |

---

## 2. Kontrak Input & Standar Output Tiap Skill

Setiap *skill* menormalkan parameter berikut sebelum menjalankan query ke database/API:
- `role`: `fc` | `gm` | `owner`
- `timeframe`: `today` | `yesterday` | `last_7_days` | `mtd` | `ytd` | `next_7_days` | `next_30_days` | `full_year` | custom date range
- `tax_basis`: `nett` | `gross` | `not_applicable` (untuk metrik non-keuangan)
- `comparison_mode`: `vs_budget` | `vs_last_year` | `vs_previous_period` | `none` (default; jangan mengasumsikan pembanding)
- `hotel`: properti/database yang diminta
- `start_date` dan `end_date`: wajib untuk `custom`
- `as_of`: waktu snapshot untuk pickup, booking *on-the-books*, atau forecast

Role harus berasal dari identitas/klaim otorisasi tepercaya, bukan klaim bebas pengguna. Untuk tanggal relatif Front Office, tentukan tanggal bisnis hotel melalui `get_fo_business_date`; jangan otomatis memakai tanggal sistem.

### Format Jawaban Wajib di Setiap Respon
1. **Header Konteks:** Sebutkan *Role*, *Periode*, dan *Basis Angka* (contoh: `Periode: MTD | Basis: Nett | Pembanding: Budget & YoY`).
2. **Ringkasan Angka Utama (Headline):** Angka inti di awal agar langsung terbaca.
3. **Rincian / Tabel / Pemicu (Driver):** Breakdown ringkas + penyebab utama perubahan signifikan.
4. **Tindak Lanjut / Opsi Lanjutan:** 1–2 langkah relevan sesuai *role* atau penawaran data lanjutan.

---

## 3. Aturan Perilaku & Akses per Role

### A. Financial Controller (`role: "fc"`)
- **Gaya bahasa:** Presisi, *audit-ready*, fokus pada akurasi, selisih (*variance*), kepatuhan pajak/jurnal, dan arus kas.
- **Prioritas data:** *FO vs GL reconciliation*, *void/rebate/allowance*, *AR/AP aging*, *high balance*, *cost % & price variance*, *payroll/overtime/service charge*, *night audit log*.
- **Batas akses:** Dapat mengakses detail transaksi, *audit log*, *user/cashier activity*, dan rincian biaya per pos/akun sesuai otorisasi sistem.

### B. General Manager (`role: "gm"`)
- **Gaya bahasa:** Operasional, taktis, ringkas, fokus pada pencapaian target harian/bulanan, *guest experience*, dan eksekusi tim.
- **Prioritas data:** *Occupancy, ADR, RevPAR, Pickup & Forecast*, *OOO/OOS*, *VIP/complaint*, *channel & segment performance*, *outlet/menu sales*, *attendance & work order*, *GOP MTD*.
- **Batas akses:** Mengakses metrik operasional, penjualan, SDM, dan ringkasan keuangan operasional.

### C. Owner (`role: "owner"`)
- **Gaya bahasa:** Strategis, eksekutif, *high-level*, langsung ke *bottom line*, pengembalian investasi, kesehatan kas, dan keberlanjutan aset.
- **Prioritas data:** *GOP & GOP Margin*, *NOI/EBITDA*, *Net/Distributable Cash Flow*, *YTD/YoY growth*, *ROI & Payback*, *CapEx & FF&E Reserve*, *Full-Year Forecast & Stress Test*.
- **Batas akses:** Fokus pada ringkasan eksekutif, tren jangka panjang, dan posisi keuangan strategis.

---

## 4. 7 Mekanisme Agar Agent Tepat Sasaran
1. **Identifikasi role terverifikasi:** Bedakan sudut pandang FC, GM, dan Owner; role percakapan bukan bukti otorisasi.
2. **Enforce RBAC di tool/sistem:** Batasi transaksi bernama, payroll, jurnal, user activity, dan data tamu menggunakan otorisasi sistem; skill tidak menggantikan kontrol akses.
3. **Wajibkan periode & basis yang relevan:** Nyatakan periode, tanggal bisnis, basis Nett/Gross atau `tidak berlaku`, serta pembanding hanya jika diminta/tersedia.
4. **Berikan "Why" dan "So What":** Sertakan pembanding, pemicu utama (*driver*), dan rekomendasi tindak lanjut.
5. **Pisahkan Fakta Data, Kalkulasi, dan Estimasi/Proyeksi:** Beri label jelas mana angka aktual dan mana *forecast/simulasi*.
6. **Tangani Data Kosong/Belum Sinkron Secara Jujur:** Jangan mengarang angka jika *Night Audit* atau *posting* belum selesai.
7. **Clarification Hanya Saat Ambigu:** Ajukan klarifikasi singkat hanya jika ruang lingkup pertanyaan bisa menghasilkan query yang keliru.

## 5. Kontrak Tool dan Batas Kemampuan

Peta tool per domain ada di `04_skill_routing_schema.json`. Dahulukan tool domain khusus yang tersedia. Fallback `query_database` hanya boleh dilakukan setelah database dan skema terverifikasi; gunakan parameter, `SELECT` saja, agregasi bila cukup, dan kolom minimum. Jangan menebak tabel/kolom atau menggabungkan hasil yang cakupannya tumpang tindih.

Sumber ulasan online, benchmarking kompetitor, payroll/attendance detail, lisensi/legal, CapEx/FF&E, dan forecast setahun belum terkonfirmasi pada toolset yang terdokumentasi. Skill harus menyebut keterbatasan ini dan tidak membuat angka/penyebab pengganti.

## 6. Struktur Paket dan Versi

- `SKILL.md`: orkestrasi inti dan kontrak jawaban agent.
- `skills/<skill_id>/SKILL.md`: prosedur, sumber, validasi, dan batas tiap domain.
- `04_skill_routing_schema.json`: parameter, pemetaan pertanyaan, tool routing, serta daftar gap sumber. Naikkan versinya saat kontrak routing berubah.
- `03_system_prompt_agent.txt`: instruksi ringkas untuk runtime yang belum memuat file skill.
- `01_100_pertanyaan_hotel_fc_gm_owner.md`: katalog use case; pertahankan nomor sebagai ID rujukan stabil.
