HOTEL MCP AI DATASET - 5.000 RECORDS (READ-ONLY)

Isi:
- 100 core intent hotel
- 4.500 variasi prompt (45 per core intent)
- 200 istilah/glosarium
- 100 skenario troubleshooting
- 100 skenario analisis

KEBIJAKAN READ-ONLY:
Dataset ini HANYA berisi materi baca-saja (lihat, laporan, analisis,
troubleshooting). Record execution/tulis (create, update, insert, delete,
cancel, bayar, night audit, dst.) TIDAK disimpan di sini, agar agent tidak
diajarkan perintah yang mengubah data hotel. Nama file tetap
hotel_mcp_dataset_1100.jsonl (nama historis); jumlah record aktual 5.000.

File:
- hotel_mcp_dataset_1100.jsonl: satu objek JSON per baris, cocok untuk ingestion.

PENTING:
Nama required_tool adalah placeholder konseptual. Sesuaikan dengan nama MCP tools yang benar-benar tersedia.
required_parameters adalah panduan awal, bukan kontrak API final.
Gunakan tool yang terdaftar dan parameter tervalidasi; jangan izinkan SQL bebas ke database produksi.
Gunakan akun read-only untuk pencarian, pembatasan property_id, audit log, dan approval untuk tindakan tulis.
Jangan menebak folio, reservation ID, nomor kamar, customer, nominal, atau tanggal.
Bedakan angka 0, NULL, data tidak ditemukan, dan kegagalan akses.
Untuk tindakan tulis, tampilkan preview dan minta persetujuan eksplisit.
Jangan meminta atau menampilkan password, API token, atau data pembayaran sensitif.
