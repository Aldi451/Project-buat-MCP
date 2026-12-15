# 100 Pertanyaan Strategis Perhotelan (FC, GM, Owner) & Output Data

Daftar ini dibagi berdasarkan sudut pandang (*Point of View* / POV), prioritas harian hingga tahunan, serta jenis output data yang dibutuhkan oleh **Financial Controller (FC)**, **General Manager (GM)**, dan **Owner**.

---

## 1. Financial Controller (FC) — 35 Pertanyaan
**POV & Fokus Utama:** Akurasi pembukuan, kepatuhan (*compliance*), *cash flow*, pengendalian biaya (*cost control*), piutang/utang (*AR/AP*), rekonsiliasi pajak, dan efisiensi operasional.

### A. Revenue, Audit & Reconciliation
1. **"Berapa total *Daily Revenue* kemarin setelah dipotong *tax & service*?"**
   - *Output Data:* Laporan *Daily Revenue Summary* (Net Revenue per departemen: Room, F&B, Minor Operating Departments).
2. **"Apakah ada selisih antara *Front Office Revenue* dengan *General Ledger* bulan ini?"**
   - *Output Data:* Laporan rekonsiliasi FO vs GL beserta daftar transaksi jurnal yang belum *posting* atau *unbalanced*.
3. **"Tampilkan daftar transaksi *void*, *rebate*, dan *allowance* hari ini beserta alasannya."**
   - *Output Data:* *Void & Rebate Report* (waktu transaksi, nomor kamar/bill, nominal, *user ID*, dan keterangan).
4. **"Berapa total *City Ledger* yang masih *outstanding* di atas 30 hari?"**
   - *Output Data:* *Aging Account Receivable (AR) Report* dikelompokkan berdasarkan rentang waktu (0-30, 31-60, 61-90, >90 hari).
5. **"Perusahaan atau *Travel Agent* mana saja yang memiliki piutang terbesar saat ini?"**
   - *Output Data:* *Top 10 Debtor List* lengkap dengan *credit limit* dan tanggal jatuh tempo.
6. **"Berapa total *Guest Ledger* (*in-house balance*) yang melebihi batas kredit (*high balance*) hari ini?"**
   - *Output Data:* *High Balance Report* (nama tamu, nomor kamar, saldo tagihan saat ini, dan metode jaminan pembayaran).
7. **"Tampilkan rincian penerimaan pembayaran berdasarkan *payment method* (*Cash, Credit Card, QRIS, Transfer*) kemarin."**
   - *Output Data:* *Payment Settlement Summary* yang siap dicocokkan dengan mesin EDC dan rekening koran.
8. **"Apakah proses *Night Audit* semalam berjalan lancar tanpa *pending posting*?"**
   - *Output Data:* Status *Night Audit Log*, daftar *room charge* yang gagal ter-posting, atau *open check* di POS.
9. **"Berapa total *Advance Deposit* yang diterima bulan ini dan berapa yang sudah terpakai?"**
   - *Output Data:* *Deposit Ledger Report* (saldo awal, deposit masuk, deposit dialokasikan ke *folio*, saldo akhir).
10. **"Tampilkan perbandingan *Actual Revenue* vs *Budget* dan *Forecast* bulan berjalan."**
    - *Output Data:* Tabel varians pendapatan (Actual vs Budget vs Last Year) dalam nominal dan persentase (%).

### B. Cost Control, Purchasing & Inventory
11. **"Berapa persentase *Food Cost* dan *Beverage Cost* minggu ini dibandingkan standar *budget*?"**
    - *Output Data:* *F&B Cost Flash Report* (Total Cost of Sales dibagi Total F&B Revenue).
12. **"Item bahan baku apa saja yang mengalami kenaikan harga beli signifikan dalam 3 bulan terakhir?"**
    - *Output Data:* *Price Variance Report* dari modul *Purchasing/Inventory* (harga lama vs harga baru, nama *supplier*).
13. **"Berapa nilai total persediaan (*ending inventory*) di *General Store* dan *F&B Store* akhir bulan ini?"**
    - *Output Data:* *Inventory Valuation Report* per kategori gudang.
14. **"Tampilkan daftar barang *slow-moving* atau mendekati kedaluwarsa di gudang."**
    - *Output Data:* *Slow-Moving & Expiry Stock Report* (nama item, kuantitas, nilai rupiah, tanggal terakhir keluar).
15. **"Apakah ada selisih hasil *stock opname* fisik dengan sistem bulan ini?"**
    - *Output Data:* *Inventory Discrepancy Report* (stok sistem, stok fisik, selisih kuantitas, dan nilai kerugian/kelebihan).
16. **"Berapa total *Purchase Order (PO)* yang sudah disetujui tetapi barangnya belum diterima?"**
    - *Output Data:* *Pending PO / Open Receiving Report*.
17. **"Berapa biaya *complimentary* dan *officer check* (makan karyawan/manajemen) di F&B bulan ini?"**
    - *Output Data:* *Internal Consumption & Complimentary Cost Report* berdasarkan harga pokok (*cost*).
18. **"Tampilkan rincian pengeluaran *Utility* (listrik, air, gas) bulan ini dibandingkan bulan lalu dan *occupancy*."**
    - *Output Data:* *Utility Cost per Occupied Room (CPOR)* dan perbandingan pemakaian kWh/m³.
19. **"Departemen mana yang pengeluarannya sudah melebihi *budget* bulan ini?"**
    - *Output Data:* *Departmental Expense Variance Alert* (pos biaya yang *over-budget*).
20. **"Berapa total tagihan *Account Payable (AP)* yang jatuh tempo minggu ini?"**
    - *Output Data:* *AP Due Date Schedule* (nama *vendor*, nomor *invoice*, nominal, tanggal jatuh tempo).

### C. Payroll, Tax & Financial Statements
21. **"Berapa rasio *Payroll & Related Expenses* terhadap total pendapatan bulan ini?"**
    - *Output Data:* *Labor Cost Ratio Report* (gaji pokok, lembur, tunjangan, BPJS dibagi Total Revenue).
22. **"Tampilkan total jam lembur (*overtime*) per departemen bulan ini."**
    - *Output Data:* *Overtime Summary Report* (jumlah jam dan biaya lembur per departemen).
23. **"Berapa total pungutan PB1 (Pajak Restoran/Hotel) dan PPh yang harus disetor bulan ini?"**
    - *Output Data:* *Tax Liability Summary* (PB1, PPh 21, PPh 23, PPh Pasal 4 ayat 2).
24. **"Berapa besar *Service Charge* yang terkumpul bulan ini dan estimasi perolehan per karyawan?"**
    - *Output Data:* *Service Charge Distribution Calculation* (total terkumpul dikurangi *loss & breakage* dibagi jumlah poin/karyawan).
25. **"Bagaimana posisi *Cash Flow* harian dan saldo kas/bank hotel saat ini?"**
    - *Output Data:* *Daily Cash Position Report* (saldo per rekening bank, kas kecil/*petty cash*, proyeksi kas masuk & keluar).
26. **"Tampilkan laporan *Profit & Loss (P&L)* sementara (*month-to-date*)."**
    - *Output Data:* *MTD Income Statement* (Revenue, Departmental Expenses, GOP, Undistributed Expenses, EBITDA).
27. **"Berapa nilai *Cost Per Occupied Room (CPOR)* untuk *Housekeeping* dan *Laundry* bulan ini?"**
    - *Output Data:* Perhitungan biaya *amenities*, *chemical*, dan *linen* dibagi jumlah *Room Nights Sold*.
28. **"Apakah ada transaksi kas kecil (*Petty Cash*) yang belum dipertanggungjawabkan (*unsettled*)?"**
    - *Output Data:* *Outstanding Petty Cash Voucher List*.
29. **"Berapa total komisi *OTA (Online Travel Agent)* yang harus dibayarkan bulan ini?"**
    - *Output Data:* *OTA Commission Reconciliation Report* (Booking.com, Traveloka, Agoda, Expedia, dll.).
30. **"Tampilkan daftar aset tetap (*Fixed Assets*) yang baru dibeli dan jadwal penyusutannya."**
    - *Output Data:* *Fixed Asset Addition & Depreciation Schedule*.
31. **"Berapa *Break-Even Occupancy* hotel kita pada struktur biaya bulan ini?"**
    - *Output Data:* Kalkulasi titik impas okupansi berdasarkan *Fixed Cost*, *Variable Cost*, dan *ADR* aktual.
32. **"Tampilkan jurnal penyesuaian (*Adjustment Journal*) yang dibuat manual selama 7 hari terakhir."**
    - *Output Data:* *Manual Journal Audit Log* (nomor jurnal, akun debit/kredit, nominal, pembuat jurnal).
33. **"Berapa total *bad debt* (piutang tak tertagih) yang diusulkan untuk *write-off* tahun ini?"**
    - *Output Data:* *Bad Debt Provision & Write-Off Candidate List*.
34. **"Bagaimana perbandingan *Working Capital* (modal kerja) kita bulan ini dibanding kuartal lalu?"**
    - *Output Data:* *Balance Sheet Liquidity Summary* (Current Assets vs Current Liabilities).
35. **"Berapa selisih kurs (*Foreign Exchange Gain/Loss*) dari transaksi valas bulan ini?"**
    - *Output Data:* *Forex Variance Report* (jika hotel menerima pembayaran mata uang asing).

---

## 2. General Manager (GM) — 35 Pertanyaan
**POV & Fokus Utama:** Operasional harian, kepuasan tamu (*guest satisfaction*), performa penjualan (*sales & marketing*), strategi harga (*revenue management*), efisiensi tim, dan pencapaian target bulanan (*GOP*).

### A. Daily Operations & Room Performance
36. **"Bagaimana performa kamar semalam (*Occupancy, ADR, RevPAR*) dibanding *budget* dan tahun lalu?"**
    - *Output Data:* *Manager Flash Report* (OCC %, Average Daily Rate, Revenue Per Available Room).
37. **"Berapa proyeksi okupansi hotel untuk 7 hari dan 30 hari ke depan (*On The Books*)?"**
    - *Output Data:* *7-Day & 30-Day Occupancy Forecast* (kamar terjual, sisa kamar, grup *tentative/definite*).
38. **"Ada berapa kamar *Out of Order (OOO)* dan *Out of Service (OOS)* hari ini, dan apa kendalanya?"**
    - *Output Data:* *Room Status & Maintenance Discrepancy Report* (nomor kamar, alasan kerusakan, estimasi selesai).
39. **"Siapa saja tamu *VIP*, *Repeat Guest*, atau tamu yang berulang tahun yang *check-in* hari ini?"**
    - *Output Data:* *Daily VIP & Special Attention Arrival List* (nama, kategori VIP, preferensi kamar, *special request*).
40. **"Apakah ada keluhan tamu (*guest complaint*) yang tercatat dalam 24 jam terakhir dan bagaimana status penanganannya?"**
    - *Output Data:* *Guest Incident & Logbook Summary* (kategori keluhan, departemen terkait, status *open/resolved*).
41. **"Bagaimana tren skor ulasan tamu (*Guest Review Score*) di OTA dan Google minggu ini?"**
    - *Output Data:* *Online Reputation Summary* (rata-rata rating, sentimen positif/negatif utama).
42. **"Berapa jumlah *walk-in*, *no-show*, dan *last-minute cancellation* semalam?"**
    - *Output Data:* *Reservation Exception Report* (jumlah kamar dan potensi pendapatan yang hilang/didapat).
43. **"Jam berapa puncak *check-in* dan *check-out* kemarin, dan apakah terjadi antrean panjang?"**
    - *Output Data:* *Front Desk Traffic & Turnaround Time Report*.
44. **"Berapa rata-rata waktu pembersihan kamar (*room turn-around time*) oleh *Housekeeping* hari ini?"**
    - *Output Data:* *Housekeeping Productivity Report* (waktu rata-rata *Vacant Dirty* ke *Vacant Clean/Inspected*).
45. **"Apakah ada *event* atau *banquet* besar hari ini dan besok, dan bagaimana kesiapan ruangannya?"**
    - *Output Data:* *Banquet Event Order (BEO) Daily Summary* (nama acara, jumlah pax, PIC, kebutuhan teknis).

### B. Sales, Marketing & Revenue Management
46. **"Segmen pasar mana (*Corporate, OTA, Government, Leisure, MICE*) yang menyumbang *room night* tertinggi bulan ini?"**
    - *Output Data:* *Market Segment Production Report* (Room Nights, Room Revenue, ADR per segmen).
47. **"Saluran distribusi mana yang paling menguntungkan setelah dikurangi biaya komisi (*Net ADR*)?"**
    - *Output Data:* *Channel Profitability Analysis* (Direct Booking vs OTA vs Travel Agent).
48. **"Bagaimana perbandingan tarif kamar (*BAR / Best Available Rate*) kita dengan *competitor set* hari ini?"**
    - *Output Data:* *Rate Shopper / Competitor Price Comparison Table*.
49. **"Berapa *Market Penetration Index (MPI)*, *Average Rate Index (ARI)*, dan *Revenue Generation Index (RGI)* kita minggu ini?"**
    - *Output Data:* *STR / Competitive Benchmarking Summary* (posisi hotel dibanding kompetitor).
50. **"Tampilkan performa produksi *Sales Executive* bulan ini terhadap target masing-masing."**
    - *Output Data:* *Salesperson Production Leaderboard* (jumlah *room night*, *banquet revenue*, dan persentase pencapaian target).
51. **"Berapa banyak *booking* baru yang masuk dalam 24 jam terakhir (*Daily Pickup*) dan untuk tanggal menginap kapan saja?"**
    - *Output Data:* *Daily Reservation Pickup Report* (penambahan kamar dan pendapatan per tanggal menginap).
52. **"Bagaimana performa paket promo atau *campaign* digital yang sedang berjalan bulan ini?"**
    - *Output Data:* *Promo Code / Package Conversion Report* (jumlah kamar terjual dan total pendapatan dari promo tersebut).
53. **"Klien *Corporate* atau *Government* mana yang produksinya turun drastis dibanding tahun lalu?"**
    - *Output Data:* *Account Production Drop Alert* (perbandingan *YTD Room Nights* tahun ini vs tahun lalu).
54. **"Berapa tingkat konversi dari *inquiry* MICE/Wedding menjadi *definite booking* bulan ini?"**
    - *Output Data:* *Banquet Sales Funnel Report* (jumlah penawaran masuk vs kontrak ditandatangani).
55. **"Tanggal berapa saja di bulan depan yang okupansinya masih rendah (*low demand dates*) dan butuh strategi promo?"**
    - *Output Data:* *Low Occupancy Alert Calendar* (tanggal dengan okupansi di bawah ambang batas).

### C. F&B Operations & Departmental Efficiency
56. **"Outlet F&B mana (*Restaurant, Lounge, Room Service, Banquet*) yang menghasilkan pendapatan tertinggi minggu ini?"**
    - *Output Data:* *F&B Revenue by Outlet & Meal Period* (Breakfast, Lunch, Dinner).
57. **"Berapa *Average Check* per tamu dan *Table Turnover Rate* di restoran utama kemarin?"**
    - *Output Data:* *Restaurant Cover & Average Spend Report*.
58. **"Menu makanan dan minuman apa yang paling laris (*top sellers*) dan paling tidak laku (*least sellers*) bulan ini?"**
    - *Output Data:* *Menu Engineering / Item Sales Ranking Report*.
59. **"Berapa rasio *breakfast capture* (jumlah tamu menginap yang sarapan) dan biaya sarapan per tamu hari ini?"**
    - *Output Data:* *Breakfast Consumption & Cost per Cover Report*.
60. **"Bagaimana tingkat kehadiran karyawan (*attendance*), keterlambatan, dan cuti hari ini?"**
    - *Output Data:* *Daily HR Attendance & Manpower Summary* per departemen.
61. **"Departemen mana yang memiliki tingkat *turnover* karyawan tertinggi dalam 6 bulan terakhir?"**
    - *Output Data:* *HR Turnover & Retention Report*.
62. **"Apakah semua jadwal *preventive maintenance* (AC, genset, lift, boiler) minggu ini sudah selesai?"**
    - *Output Data:* *Engineering Preventive Maintenance Compliance Report*.
63. **"Berapa rata-rata waktu respons (*response time*) tim *Engineering* untuk memperbaiki kerusakan di kamar tamu?"**
    - *Output Data:* *Work Order Resolution Time Report*.
64. **"Bagaimana pencapaian *Gross Operating Profit (GOP)* bulan ini dibanding *budget*?"**
    - *Output Data:* *GOP Flash Summary* (Total Revenue dikurangi Total Departmental & Undistributed Expenses).
65. **"Apa saja 3 risiko operasional terbesar yang perlu perhatian saya minggu ini?"**
    - *Output Data:* *Executive Exception Summary* (gabungan dari kamar OOO lama, stok kritis, komplain berulang, atau piutang macet).
66. **"Berapa total pendapatan *Spa, Laundry*, dan fasilitas tambahan lainnya bulan ini?"**
    - *Output Data:* *Minor Operating Departments (MOD) Revenue Summary*.
67. **"Apakah ada penyesuaian harga jual (*upselling*) dari *Front Office* kemarin, dan berapa tambahan pendapatannya?"**
    - *Output Data:* *Front Office Upselling Performance Report* (per agen/resepsionis).
68. **"Bagaimana proyeksi *closing* pendapatan akhir bulan ini (*Month-End Forecast*)?"**
    - *Output Data:* *MTD Actual + Remaining On-The-Books Forecast*.
69. **"Berapa persentase tamu *repeaters* (tamu yang kembali menginap) bulan ini?"**
    - *Output Data:* *Guest Loyalty & Repeat Stay Ratio*.
70. **"Apakah semua perizinan operasional (SLF, sertifikat laik sehat, izin lingkungan) dalam status aktif?"**
    - *Output Data:* *Compliance & License Expiry Tracker*.

---

## 3. Owner / Pemilik Hotel — 30 Pertanyaan
**POV & Fokus Utama:** Imbal hasil investasi (*ROI*), profitabilitas bersih (*Net Profit / EBITDA*), arus kas yang bisa dibagikan (*Owner's Draw / Dividend*), nilai aset properti, *CapEx*, dan pertumbuhan bisnis jangka panjang (*YoY*).

### A. Profitability, ROI & Cash Distribution
71. **"Berapa *Gross Operating Profit (GOP)* dan *GOP Margin (%)* hotel bulan ini dibanding tahun lalu?"**
    - *Output Data:* *Executive P&L Summary* (fokus pada perbandingan *Year-on-Year* dan *Budget*).
72. **"Berapa *Net Operating Income (NOI)* dan *EBITDA* kuartal ini setelah dikurangi biaya manajemen, asuransi, dan pajak properti?"**
    - *Output Data:* *Bottom-Line Profitability Statement*.
73. **"Berapa kas bersih yang tersedia untuk dibagikan sebagai dividen atau *Owner's Draw* bulan ini?"**
    - *Output Data:* *Distributable Cash Flow Statement* (setelah menyisihkan *FF&E Reserve* dan *Working Capital*).
74. **"Bagaimana tren pertumbuhan *Total Revenue* dan *Net Profit* secara *Year-to-Date (YTD)* dibanding tahun lalu?"**
    - *Output Data:* *YTD Financial Growth Comparison Chart & Table*.
75. **"Berapa *Return on Investment (ROI)* dan estimasi *Payback Period* properti ini berdasarkan performa tahun berjalan?"**
    - *Output Data:* *Investment Return Metric Report*.
76. **"Berapa *Flow-Through* (persentase kenaikan pendapatan yang berhasil dikonversi menjadi kenaikan laba) bulan ini?"**
    - *Output Data:* *GOP Flow-Through Analysis* (Delta GOP / Delta Revenue).
77. **"Apakah hotel membutuhkan suntikan dana (*cash call*) dari *Owner* dalam 3 bulan ke depan?"**
    - *Output Data:* *90-Day Cash Flow Projection & Liquidity Warning*.
78. **"Bagaimana perbandingan efisiensi biaya operasional hotel kita dengan standar industri hotel sekelasnya?"**
    - *Output Data:* *Industry Benchmark Comparison* (Payroll %, F&B Cost %, Utility %, GOP %).
79. **"Berapa total beban bunga dan cicilan pinjaman bank hotel yang dibayar bulan ini?"**
    - *Output Data:* *Debt Service & Loan Amortization Summary*.
80. **"Bagaimana rasio kemampuan bayar utang (*Debt Service Coverage Ratio / DSCR*) hotel saat ini?"**
    - *Output Data:* Kalkulasi DSCR (NOI dibagi Total Debt Service).

### B. CapEx, Asset Value & Strategic Growth
81. **"Berapa saldo dana cadangan penggantian aset (*FF&E Reserve*) saat ini dan sudah digunakan untuk apa saja?"**
    - *Output Data:* *FF&E Reserve Fund Statement* (alokasi bulanan vs realisasi penggunaan).
82. **"Bagaimana progres realisasi anggaran belanja modal (*CapEx*) tahun ini dan apakah ada proyek yang *over-budget*?"**
    - *Output Data:* *CapEx Project Tracker* (anggaran disetujui, realisasi biaya, progres fisik %).
83. **"Renovasi atau perbaikan aset besar apa yang paling mendesak dilakukan tahun depan?"**
    - *Output Data:* *Capital Expenditure Priority Proposal* (estimasi biaya dan dampak ke kepuasan tamu/okupansi).
84. **"Bagaimana posisi *RevPAR* hotel kita dibanding kompetitor utama dalam 12 bulan terakhir?"**
    - *Output Data:* *12-Month Rolling RevPAR Index Trend*.
85. **"Berapa kontribusi pendapatan dari unit bisnis non-kamar (sewa ruang komersial, MICE, F&B luar) terhadap total pendapatan?"**
    - *Output Data:* *Revenue Diversification Breakdown*.
86. **"Apakah tarif kontrak kerja sama dengan *Hotel Operator* (jika dikelola operator) sudah sepadan dengan hasil yang diberikan?"**
    - *Output Data:* *Operator Management & Incentive Fee Analysis* (Base Fee + Incentive Fee vs GOP).
87. **"Bagaimana perkembangan nilai aset properti dan potensi ekspansi atau penambahan kamar/fasilitas?"**
    - *Output Data:* *Asset Utilization & Expansion Feasibility Summary*.
88. **"Apakah ada sengketa hukum, klaim asuransi, atau temuan audit eksternal yang berisiko finansial bagi perusahaan?"**
    - *Output Data:* *Legal, Insurance & External Audit Risk Register*.
89. **"Berapa total kewajiban pajak tahunan (PPh Badan, PBB) dan bagaimana kesiapan pencadangan dananya?"**
    - *Output Data:* *Annual Tax Provision & Compliance Summary*.
90. **"Departemen atau lini bisnis mana di hotel yang paling menguntungkan dan mana yang paling membebani laba?"**
    - *Output Data:* *Departmental Profit Contribution Ranking*.

### C. Long-Term Outlook & Executive Summary
91. **"Bagaimana proyeksi kinerja keuangan hotel untuk satu tahun penuh (*Full Year Forecast*)?"**
    - *Output Data:* *Full Year Financial Projection* (Actual YTD + Forecast sisa bulan vs Full Year Budget).
92. **"Apa faktor utama yang menyebabkan deviasi besar antara target *Budget* awal tahun dengan realisasi saat ini?"**
    - *Output Data:* *Executive Variance Commentary* (dampak okupansi, tarif, atau kenaikan biaya tertentu).
93. **"Bagaimana tren perubahan *Guest Mix* (domestik vs mancanegara, *corporate* vs *leisure*) dalam 2 tahun terakhir?"**
    - *Output Data:* *Multi-Year Market Mix Shift Report*.
94. **"Seberapa besar ketergantungan hotel kita pada *OTA* dibanding *Direct Booking* selama setahun terakhir?"**
    - *Output Data:* *Distribution Channel Dependency Trend* (persentase kontribusi dan total komisi yang dibayar).
95. **"Apakah jumlah karyawan (*headcount*) saat ini sudah ideal dibanding tingkat okupansi rata-rata tahun ini?"**
    - *Output Data:* *Staff-to-Room Ratio & Productivity Trend*.
96. **"Bagaimana tingkat kepuasan tamu (*Guest Satisfaction Index*) dalam setahun terakhir dan pengaruhnya terhadap *repeat business*?"**
    - *Output Data:* *Annual Reputation & Retention Scorecard*.
97. **"Jika okupansi turun 15% pada musim sepi (*low season*), berapa titik aman *cash flow* kita?"**
    - *Output Data:* *Stress-Test / Sensitivity Analysis Simulation*.
98. **"Apa saja inisiatif efisiensi energi atau digitalisasi yang berhasil menekan biaya tahun ini?"**
    - *Output Data:* *Cost-Saving Initiatives Impact Report*.
99. **"Bagaimana posisi neraca keuangan (*Balance Sheet*) hotel saat ini: total aset, total liabilitas, dan ekuitas?"**
    - *Output Data:* *Executive Balance Sheet Snapshot*.
100. **"Berikan ringkasan eksekutif satu halaman mengenai kesehatan bisnis hotel kita bulan ini."**
     - *Output Data:* *Owner's One-Page Monthly Executive Scorecard* (Okupansi, RevPAR, Total Revenue, GOP %, Net Cash Flow, dan Highlights Utama).
