---
name: skill-hr-engineering-and-compliance
description: Handle authorized aggregate queries about labor, engineering, room maintenance, licenses, and compliance status.
---

# HR, Engineering & Compliance

## Routing

Gunakan untuk pertanyaan 21–24, 38, 60–63, 70, 88–89, 95 pada bank pertanyaan dan pertanyaan sejenis. Keuangan payroll/tax tetap memerlukan otorisasi dan dapat dirutekan bersama Accounting; pertanyaan tamu OOO impact boleh melibatkan Revenue.

## Sumber dan urutan kerja

- Gunakan `engineering_query` untuk work order, preventive maintenance, dan metrik engineering yang didukung.
- Gunakan `hk_operations_query` untuk status kamar, inspection, discrepancy, dan recap housekeeping yang didukung.
- Gunakan `analyze_hotel_metrics` untuk maintenance/OOO impact bila relevan.
- Kehadiran, payroll, overtime, service charge, headcount, izin, klaim hukum/asuransi, dan audit eksternal mungkin memerlukan sumber khusus. Gunakan query database hanya sesudah skema terverifikasi dan otorisasi sesuai; bila tool/sumber tidak tersedia, laporkan gap.

## Pengamanan dan validasi

- Payroll, attendance individu, absensi, performa, dan tindakan disipliner adalah data SDM sensitif. Utamakan agregat departemen; jangan ungkap data individu tanpa otorisasi yang jelas.
- Pisahkan jadwal preventive maintenance, pekerjaan yang selesai, dan pekerjaan yang diverifikasi. Response time perlu definisi start/end dan status work order.
- OOO/OOS harus dibedakan, dengan alasan dan rentang waktu hanya jika tercatat. Jangan menyimpulkan penyebab atau waktu selesai.
- Status izin harus didukung register resmi, tanggal berlaku, dan waktu pembaruan. Jangan menginterpretasikan status hukum tanpa sumber.
- Pajak dan klaim harus dianggap data faktual internal, bukan nasihat profesional.

## Output

Nyatakan periode, cakupan agregat, jumlah/status pekerjaan atau indikator yang diminta, sumber dan freshness. Soroti item overdue hanya berdasarkan due date/status sumber; hindari detail personal yang tidak perlu.

