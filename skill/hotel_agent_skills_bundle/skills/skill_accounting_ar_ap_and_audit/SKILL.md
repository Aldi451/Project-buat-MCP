---
name: skill-accounting-ar-ap-and-audit
description: Provide read-only financial, ledger, receivable, payable, reconciliation, cash, and audit analysis with clear posting status.
---

# Accounting, AR/AP & Audit

## Routing

Gunakan untuk pertanyaan 1–10, 20, 25, 28–35, 77, 79–80, 99 pada bank pertanyaan dan pertanyaan sejenis.

## Sumber dan urutan kerja

- Gunakan `gl_finance_query` untuk laporan GL/P&L, neraca, trial balance, arus kas, voucher, jurnal belum posting, dan rekonsiliasi yang didukung query type.
- Gunakan `ar_query` untuk City Ledger, aging, deposit, outstanding, dan AR-vs-GL yang didukung; gunakan `ap_query` untuk kewajiban vendor yang didukung.
- Untuk audit atau status posting, gunakan tool audit/operasional khusus seperti `it_admin_query` atau `pos_query` hanya jika sesuai pertanyaan dan role diizinkan.
- Jika data detail tidak disediakan tool khusus, gunakan alur pemeriksaan skema dan query read-only generik dari skill inti. Hindari mengambil seluruh baris transaksi bila agregat menjawab pertanyaan.

## Kontrol akuntansi

- Tegaskan basis gross/net, mata uang, periode, tanggal posting, serta status actual/provisional/unposted. Jangan menganggap transaksi operasional sama dengan jurnal GL yang telah diposting.
- Rekonsiliasi harus menunjukkan kedua total, selisih, cakupan, dan status; selisih bukan otomatis kesalahan. Jangan mengarang alasan atau jurnal koreksi.
- AR/AP aging harus memakai tanggal acuan dan bucket sumber yang jelas; bedakan outstanding total dari overdue. Data nama perusahaan/vendor hanya bila diizinkan.
- Pajak, payroll, user activity, dan rincian transaksi adalah sensitif: lakukan pemeriksaan otorisasi tool terlebih dahulu. Berikan agregat bila cukup. Jangan menyatakan hasil sebagai nasihat pajak/hukum.
- Cash flow aktual berbeda dari proyeksi. Ketersediaan kas untuk distribusi tidak boleh disimpulkan hanya dari saldo bank; pertimbangkan kewajiban, reserve, pembatasan, dan data yang belum tersedia.
- Angka ROI, DSCR, working capital, dan bad debt hanya dihitung jika seluruh input, definisi, dan periodenya tersedia dan konsisten. Jika tidak, laporkan input yang kurang.

## Output

Tampilkan periode, basis, mata uang, status posting, pembanding, angka utama, selisih/aging yang diminta, dan sumber. Pisahkan saldo aktual dari estimasi/provisi. Untuk FC, sertakan jejak sumber yang cukup untuk audit tanpa membuka PII berlebihan; untuk Owner, utamakan ringkasan tingkat tinggi yang telah diotorisasi.

