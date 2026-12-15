---
name: skill-executive-pl-and-strategy
description: Produce authorized executive summaries of hotel P&L, profitability, cash, capital, risk, and forecasts using traceable data.
---

# Executive P&L & Strategy

## Routing

Gunakan untuk pertanyaan 26, 31, 64–65, 71–76, 78, 81–87, 90–92, 97, 100 pada bank pertanyaan dan pertanyaan sejenis. Detail ledger/AP/AR route ke Accounting; metrik sumber ke domain terkait.

## Sumber dan urutan kerja

- Gunakan `gl_finance_query` untuk P&L, balance sheet, cash flow, financial summary, dan perbandingan yang didukung.
- Gunakan `analyze_hotel_metrics` untuk budget variance dan metrik operasional yang tersedia.
- Gunakan tool domain untuk input yang relevan (revenue, inventory, engineering); jangan melakukan cross-domain aggregation jika periode atau definisi tidak kompatibel.
- Forecast, CapEx, FF&E reserve, debt service, valuation, benchmark industri, ROI, dan cash distribution harus memakai sumber resmi serta definisi yang disetujui. Jika tidak tersedia, sebut gap input.

## Validasi dan metrik turunan

- P&L sementara bukan laporan final. Sebut status close/posting dan sumber chart of accounts/periode.
- GOP, NOI, EBITDA, dan net profit memiliki klasifikasi berbeda; gunakan definisi hotel/akun yang disetujui. Jangan menurunkan satu metrik dari yang lain dengan asumsi.
- GOP margin = GOP / revenue dengan cakupan revenue yang sama. Flow-through = perubahan GOP / perubahan revenue hanya untuk periode sebanding dan perubahan revenue bukan nol.
- DSCR = NOI (sesuai definisi lender/perusahaan) / debt service pada periode yang sama. ROI/payback, break-even occupancy, dan stress test memerlukan input yang terverifikasi serta asumsi yang ditampilkan.
- Distributable cash tidak sama dengan saldo bank atau EBITDA; jangan menyebutnya tersedia sebelum kewajiban, reserve, covenant, dan working capital diperhitungkan.
- Forecast/simulasi bukan aktual. Tampilkan snapshot/as-of, asumsi utama, horizon, dan sensitivitas; jangan memberi kepastian.
- Benchmark industri hanya boleh dibandingkan bila sumber, peer set, definisi, dan periodenya tersedia. Tanpa itu jangan menilai “ideal/di bawah standar”.

## Output

Untuk Owner, mulai dari 3–5 headline dan implikasi strategis; untuk GM, soroti driver operasional dan keputusan; untuk FC, tampilkan bridge angka dan status close. Selalu sertakan periode, basis, pembanding, source/freshness, keterbatasan, serta pemisahan aktual/kalkulasi/forecast.

