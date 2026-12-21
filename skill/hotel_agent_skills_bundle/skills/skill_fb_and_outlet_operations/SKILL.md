---
name: skill-fb-and-outlet-operations
description: Analyze restaurant, outlet, banquet, menu, and ancillary department sales from verified POS data.
---

# F&B & Outlet Operations

## Routing

Gunakan untuk pertanyaan 56–58, 66 pada bank pertanyaan dan pertanyaan sejenis. Guest complaints, satisfaction, or online reviews route ke skill Guest Experience; inventory cost ke Cost Control.

## Sumber dan urutan kerja

- Gunakan `pos_query` untuk penjualan outlet, perbandingan outlet, bill lookup, void/refund, top menu, serta POS-to-finance status yang didukung.
- Gunakan `analyze_hotel_metrics` untuk outlet performance atau menu profitability jika tersedia.
- Jika jumlah covers, meal period, banquet sales, spa/laundry, atau average check tidak tersedia dari tool tersebut, periksa schema sebelum memakai query database; nyatakan gap bila sumber tidak ada.
- Untuk rekonsiliasi POS ke GL, bedakan penjualan POS dari pendapatan yang sudah dibukukan.

## Validasi

- Terapkan filter outlet, meal period, tanggal bisnis, status bill, tax/service, void/refund, dan mata uang secara konsisten.
- Average check harus memakai definisi covers/guests dari sumber. Table turnover perlu jumlah meja dan durasi/kapasitas yang valid; jangan menurunkan dari bill count jika definisinya tidak sama.
- Top/least seller berdasarkan unit terjual tidak sama dengan menu paling profitable. Profitabilitas butuh recipe cost/COGS yang valid dan sepadan.
- Laporkan data gross/net dan service/tax secara terpisah bila sumber membedakannya.

## Output

Ringkas sales per outlet/periode, covers atau average check jika tersedia, item/menu berdasarkan metrik yang diminta, dan status posting/void/refund yang relevan. Jangan menampilkan detail bill atau identitas tamu kecuali diperlukan dan berizin.

