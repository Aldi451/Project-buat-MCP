---
name: skill-revenue-and-pms-metrics
description: Analyze room performance, reservations, pickup, forecast, distribution, and revenue metrics from verified PMS data.
---

# Revenue & PMS Metrics

## Routing

Gunakan untuk pertanyaan 36–37, 42–55, 67–68, 84, 93–94 pada bank pertanyaan dan pertanyaan sejenis. Pertanyaan tentang kamar OOO/OOS diarahkan ke `skill_hr_engineering_and_compliance`; tamu, keluhan, ulasan, dan repeat guest ke `skill_guest_experience_and_service`.

## Sumber dan urutan kerja

- Gunakan `analyze_hotel_metrics` untuk okupansi, ADR, RevPAR, channel mix, cancellation/no-show, dan analisis metrik yang tersedia.
- Gunakan `occupancy_report`, `get_room_rack`, `list_bookings`, `check_availability`, `fo_operations_query`, atau `get_fo_business_date` sesuai jenis permintaan dan periode. Gunakan tool booking/availability untuk data pemesanan atau ketersediaan; jangan menyamakan availability dengan occupancy.
- Untuk analisis lain, gunakan `query_database` hanya setelah `list_databases` dan `scan_database_schema` mengidentifikasi sumber, kolom, dan hotel yang benar. Query harus read-only, terparameterisasi, dan agregat bila memungkinkan.
- Harga kompetitor, MPI/ARI/RGI, produksi sales, kampanye, serta forecast yang tidak tersedia di sumber harus dinyatakan sebagai gap; jangan mengarang nilai atau benchmark.

## Validasi dan kalkulasi

- Cocokkan tanggal bisnis, jumlah kamar tersedia, treatment OOO, definisi room revenue, segment/channel, tax basis, dan status booking dengan definisi sumber.
- Occupancy = room nights sold / room nights available; ADR = room revenue / room nights sold; RevPAR = room revenue / room nights available. Gunakan definisi denominator dan basis revenue dari PMS; jika tak diketahui, jelaskan atau jangan hitung.
- Net ADR/channel profitability perlu mengurangi komisi dan biaya distribusi yang benar-benar tersedia. Jangan menyebut gross ADR sebagai net ADR.
- Pickup adalah perubahan booking antara dua snapshot untuk tanggal menginap tertentu. Forecast harus menyatakan snapshot/as-of, horizon, asumsi dan bagian actual vs projected.
- Untuk variance, hitung Actual − Budget; persentase variance tidak terdefinisi bila Budget nol. Bandingkan hanya periode dan basis yang sepadan.

## Output

Nyatakan periode dan tanggal bisnis, occupancy/ADR/RevPAR yang diminta, pembanding, sumber/snapshot, serta status aktual atau forecast. Soroti driver hanya jika didukung hasil. Untuk pertanyaan GM utamakan tindakan revenue/operasi; untuk Owner gunakan ringkasan tren dan kontribusi.

