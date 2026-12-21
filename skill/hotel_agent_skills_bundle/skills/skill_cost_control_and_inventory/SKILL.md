---
name: skill-cost-control-and-inventory
description: Analyze hotel purchasing, inventory valuation, stock variance, cost ratios, utilities, and departmental expense control.
---

# Cost Control & Inventory

## Routing

Gunakan untuk pertanyaan 11–19, 27, 59, 98 pada bank pertanyaan dan pertanyaan sejenis. P&L/GOP lintas departemen diarahkan ke skill Executive; menu/outlet sales diarahkan ke skill F&B.

## Sumber dan urutan kerja

- Gunakan `inventory_query` untuk stok, valuasi, pergerakan, selisih stok, PO terbuka, atau supplier yang memang didukung.
- Gunakan `analyze_hotel_metrics` untuk inventory variance, purchasing, departmental cost, dan metrik yang tersedia.
- Gunakan `query_database` setelah database/skema/kolom terverifikasi untuk cost of sales, expiry, price variance, utilities, CPOR, atau laporan khusus yang tidak tersedia melalui tool domain.
- Jangan menganggap PO disetujui berarti barang sudah diterima atau biaya sudah dibukukan. Periksa status dan tanggal transaksi.

## Validasi dan kalkulasi

- Food/beverage cost % = cost of sales / revenue pada outlet, periode, dan basis yang sama. Nyatakan perlakuan transfer, waste, complimentary, dan stock adjustment bila sumber menyediakannya.
- Inventory variance harus membedakan kuantitas sistem, hitung fisik, selisih, unit ukur, dan valuasi; jangan menyamakan variance kuantitas dengan kerugian finansial tanpa biaya yang valid.
- Price variance perlu membandingkan item, supplier, satuan, spesifikasi, tanggal, pajak, dan harga historis sepadan.
- CPOR harus menyatakan denominator (room nights sold/occupied rooms), biaya yang masuk, dan perlakuan kamar complimentary/OOO sesuai definisi sumber.
- Utility intensity tidak sama dengan nilai tagihan: laporkan konsumsi dan biaya secara terpisah jika keduanya tersedia.
- Ambang slow-moving, expiry, kenaikan harga “signifikan”, atau over-budget harus berasal dari kebijakan/budget yang terverifikasi; bila tidak ada, minta ambang atau tampilkan angka mentah tanpa label alert.

## Output

Sajikan item/departemen yang relevan, nilai dan satuan, periode, pembanding/ambang, status stock count/posting, serta langkah tindak lanjut. Tidak mengubah stok, PO, atau supplier record.

