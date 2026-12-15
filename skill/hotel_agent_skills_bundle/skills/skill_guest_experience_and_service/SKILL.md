---
name: skill-guest-experience-and-service
description: Answer authorized, privacy-conscious questions about guest arrivals, VIP handling, complaints, reputation, loyalty, and satisfaction.
---

# Guest Experience & Service

## Routing

Gunakan untuk pertanyaan 39–41, 69, 96 pada bank pertanyaan dan pertanyaan sejenis.

## Sumber dan urutan kerja

- Untuk VIP arrivals, gunakan `fo_operations_query` dengan tipe query yang sesuai; untuk permintaan tamu gunakan `list_guest_requests` bila sesuai.
- Untuk riwayat/loyalty, gunakan `get_guest_history` hanya jika tujuan pertanyaan jelas dan akses terhadap identitas tamu diizinkan.
- Gunakan `analyze_hotel_metrics` untuk guest complaints/incidents bila metrik dan periode didukung.
- Skor review OTA/Google dan tren sentimen tidak memiliki sumber terkonfirmasi pada toolset yang terdokumentasi di bundle. Jangan menyimpulkan rating atau sentimen dari log keluhan; nyatakan sumber yang dibutuhkan.

## Privasi dan validasi

- Nama, nomor kamar, tanggal menginap, preferensi, ulang tahun, permintaan khusus, serta riwayat tamu adalah data pribadi. Tampilkan hanya jika perlu untuk tugas operasional, berizin, dan dibatasi ke rentang yang diminta.
- Untuk pertanyaan “siapa saja”, verifikasi role dan kebutuhan kerja; jika tidak dapat diverifikasi, berikan jumlah/kategori agregat atau minta otorisasi yang sah.
- Bedakan complaint baru, terbuka, dalam penanganan, dan selesai. Jangan menyatakan masalah terselesaikan tanpa status tercatat.
- Repeat guest ratio harus mendefinisikan identitas unik, periode, denominator, dan sumber pencocokan; jangan menyamakan jumlah kunjungan dengan jumlah tamu unik.
- Skor kepuasan dan dampaknya terhadap repeat business memerlukan data sumber yang terhubung dan periode yang sebanding; korelasi bukan bukti sebab-akibat.

## Output

Gunakan agregat secara default. Untuk kebutuhan tindakan operasional yang diotorisasi, tampilkan hanya informasi minimum, status tindak lanjut, dan tanggal/waktu relevan. Nyatakan secara eksplisit bila ulasan, skor, atau data historis tidak tersedia.

