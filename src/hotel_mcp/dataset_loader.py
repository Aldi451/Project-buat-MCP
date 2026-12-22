"""hotel_mcp.dataset_loader — Loader & Intent Index for hotel_mcp_dataset_1100.jsonl.

Provides:
- Fast cached access to all 5,000 dataset records (100 core_intent, 4,500 prompt_variant,
  200 glossary, 100 troubleshooting, 100 analysis). Read-only policy: tanpa record
  execution/tulis — dataset tidak mengajarkan perintah update/insert/delete.
- Deterministic glossary lookup for all 200 hospitality terms.
- Exact + fuzzy token/bigram matcher mapping natural prompts to real MCP tools.
"""

from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path
from typing import Any

DATASET_PATH = Path(__file__).parent / "datasets" / "hotel_mcp_dataset_1100.jsonl"

_STOPWORDS = {
    "tolong",
    "bisa",
    "mohon",
    "coba",
    "silakan",
    "saya",
    "ingin",
    "mau",
    "akan",
    "yang",
    "dan",
    "atau",
    "di",
    "ke",
    "dari",
    "untuk",
    "dengan",
    "pada",
    "ini",
    "itu",
    "ada",
    "apakah",
    "berikan",
    "kasih",
    "tampilkan",
    "lihat",
    "cek",
    "periksa",
    "berdasarkan",
    "daftar",
    "data",
    "hotel",
    "hari",
    "bulan",
    "saat",
}


def normalize_text(text: str) -> str:
    cleaned = re.sub(r"[^a-z0-9\s]", " ", text.lower())
    return re.sub(r"\s+", " ", cleaned).strip()


def _content_tokens(text: str) -> set[str]:
    toks = set(normalize_text(text).split())
    reduced = {t for t in toks if t not in _STOPWORDS and len(t) > 1}
    return reduced or toks


# Exact mapping from all 100 core_intent -> (real_mcp_tool, query_type)
CORE_INTENT_TO_MCP: dict[str, tuple[str, str]] = {
    # Front Office (01-10)
    "tampilkan_tamu_yang_sedang_menginap_hari_ini": ("fo_operations_query", "in_house"),
    "tampilkan_daftar_kedatangan_hari_ini": ("fo_operations_query", "arrivals_today"),
    "tampilkan_daftar_keberangkatan_besok": ("fo_operations_query", "departures_tomorrow"),
    "cari_reservasi_berdasarkan_nama_tamu": ("fo_operations_query", "search_guest"),
    "cari_reservasi_berdasarkan_nomor_konfirmasi": ("fo_operations_query", "search_code"),
    "hitung_kamar_yang_tersedia_malam_ini": ("fo_operations_query", "available_tonight"),
    "tampilkan_kamar_vacant": ("fo_operations_query", "vacant_rooms"),
    "tampilkan_kamar_occupied": ("fo_operations_query", "occupied_rooms"),
    "tampilkan_reservasi_yang_belum_membayar_deposit": ("fo_operations_query", "unpaid_deposits"),
    "tampilkan_tamu_vip_yang_akan_datang": ("fo_operations_query", "vip_arrivals"),
    # Housekeeping (11-20)
    "tampilkan_status_seluruh_kamar": ("hk_operations_query", "all_status"),
    "hitung_kamar_berstatus_dirty": ("hk_operations_query", "dirty_count"),
    "hitung_kamar_berstatus_clean": ("hk_operations_query", "clean_count"),
    "tampilkan_kamar_yang_belum_dibersihkan": ("hk_operations_query", "uncleaned_rooms"),
    "tampilkan_kamar_berstatus_out_of_order": ("hk_operations_query", "ooo_rooms"),
    "tampilkan_kamar_yang_menunggu_inspeksi": ("hk_operations_query", "inspection_needed"),
    "bandingkan_status_kamar_fo_dan_hk": ("hk_operations_query", "hk_fo_discrepancy"),
    "tampilkan_kamar_yang_belum_diinspeksi": ("hk_operations_query", "uninspected_rooms"),
    "buat_rekap_pekerjaan_housekeeping_hari_ini": ("hk_operations_query", "daily_recap"),
    "tampilkan_histori_perubahan_status_kamar": ("hk_operations_query", "status_history"),
    # Reservation & OTA (21-30)
    "tampilkan_reservasi_yang_masuk_hari_ini": ("fo_operations_query", "bookings_created_today"),
    "hitung_reservasi_dari_booking_com": ("fo_operations_query", "ota_channel_list:Booking.com"),
    "hitung_reservasi_dari_agoda": ("fo_operations_query", "ota_channel_list:Agoda"),
    "tampilkan_reservasi_dari_traveloka": ("fo_operations_query", "ota_channel_list:Traveloka"),
    "cari_reservasi_ota_yang_belum_masuk_pms": ("fo_operations_query", "ota_unsynced"),
    "tampilkan_kegagalan_sinkronisasi_ota": ("fo_operations_query", "ota_failed_sync"),
    "deteksi_reservasi_double_booking": ("fo_operations_query", "double_bookings"),
    "tampilkan_reservasi_tanpa_room_assignment": ("fo_operations_query", "unassigned_rooms"),
    "tampilkan_reservasi_berstatus_tentative": ("fo_operations_query", "tentative_bookings"),
    "bandingkan_harga_pms_dengan_harga_ota": ("fo_operations_query", "ota_rate_parity"),
    # Accounting AR (31-40)
    "tampilkan_outstanding_city_ledger": ("ar_query", "city_ledger_outstanding"),
    "hitung_total_piutang_hotel": ("ar_query", "total_ar"),
    "tampilkan_invoice_ar_yang_overdue": ("ar_query", "overdue_invoices"),
    "cari_transaksi_ar_berdasarkan_nama_perusahaan": ("ar_query", "by_company"),
    "tampilkan_histori_pembayaran_perusahaan": ("ar_query", "payment_history"),
    "rekap_outstanding_per_customer": ("ar_query", "customer_summary"),
    "tampilkan_deposit_yang_masih_bersaldo": ("ar_query", "deposit_balances"),
    "rekonsiliasi_ar_dengan_general_ledger": ("ar_query", "ar_vs_gl"),
    "tampilkan_transaksi_ar_yang_belum_diposting": ("ar_query", "unposted_city_ledger"),
    "buat_laporan_aging_piutang": ("ar_query", "aging_report"),
    # Accounting AP (41-50)
    "tampilkan_hutang_hotel_kepada_supplier": ("ap_query", "supplier_payables"),
    "hitung_total_outstanding_account_payable": ("ap_query", "total_ap"),
    "tampilkan_invoice_supplier_yang_belum_dibayar": ("ap_query", "unpaid_invoices"),
    "cari_pembayaran_berdasarkan_nama_supplier": ("ap_query", "payment_history"),
    "tampilkan_invoice_ap_yang_jatuh_tempo": ("ap_query", "overdue_invoices"),
    "hitung_pembayaran_supplier_bulan_ini": ("ap_query", "monthly_payments"),
    "deteksi_invoice_supplier_duplikat": ("ap_query", "duplicate_invoices"),
    "buat_rekap_hutang_per_supplier": ("ap_query", "summary_by_supplier"),
    "tampilkan_histori_pembelian_supplier": ("ap_query", "supplier_purchase_history"),
    "tampilkan_ap_berdasarkan_periode": ("ap_query", "ap_by_period"),
    # Finance & GL (51-60)
    "tampilkan_laporan_profit_and_loss_bulan_ini": ("gl_finance_query", "profit_and_loss"),
    "hitung_total_pendapatan_hotel_hari_ini": ("gl_finance_query", "total_revenue_today"),
    "tampilkan_balance_sheet": ("gl_finance_query", "balance_sheet"),
    "tampilkan_trial_balance": ("gl_finance_query", "trial_balance"),
    "rekap_pengeluaran_operasional_bulan_ini": ("gl_finance_query", "monthly_expenses"),
    "tampilkan_laporan_cash_flow": ("gl_finance_query", "cash_flow"),
    "cari_jurnal_berdasarkan_nomor_voucher": ("gl_finance_query", "voucher_lookup"),
    "tampilkan_jurnal_yang_belum_diposting": ("gl_finance_query", "unposted_journals"),
    "periksa_selisih_trial_balance_dan_gl": ("gl_finance_query", "tb_vs_gl"),
    "tampilkan_transaksi_berdasarkan_kode_account": ("gl_finance_query", "account_transactions"),
    # POS & F&B (61-70)
    "tampilkan_total_penjualan_seluruh_outlet_hari_ini": ("pos_query", "outlet_sales_today"),
    "hitung_omzet_restoran_hari_ini": ("pos_query", "restaurant_revenue_today"),
    "cari_transaksi_pos_berdasarkan_nomor_bill": ("pos_query", "bill_lookup"),
    "tampilkan_transaksi_berdasarkan_outlet": ("pos_query", "outlet_transactions"),
    "tampilkan_transaksi_pos_yang_belum_diposting_ke_gl": ("pos_query", "unposted_to_gl"),
    "hitung_transaksi_void_hari_ini": ("pos_query", "void_today"),
    "tampilkan_histori_refund_pos": ("pos_query", "refund_history"),
    "tampilkan_menu_dengan_penjualan_tertinggi": ("pos_query", "top_menu"),
    "bandingkan_penjualan_antar_outlet": ("pos_query", "outlet_comparison"),
    "rekonsiliasi_laporan_pos_dengan_finance": ("pos_query", "pos_vs_finance"),
    # Inventory & Purchasing (71-80)
    "tampilkan_barang_dengan_stok_hampir_habis": ("inventory_query", "low_stock"),
    "tampilkan_jumlah_stok_barang_saat_ini": ("inventory_query", "current_stock"),
    "tampilkan_barang_yang_mencapai_minimum_stock": ("inventory_query", "min_stock"),
    "cari_histori_pembelian_berdasarkan_nama_barang": ("inventory_query", "purchase_history"),
    "tampilkan_purchase_order_yang_belum_selesai": ("inventory_query", "open_pos"),
    "tampilkan_purchase_request_yang_belum_disetujui": ("inventory_query", "unapproved_prs"),
    "tampilkan_histori_mutasi_barang": ("inventory_query", "stock_movements"),
    "buat_laporan_nilai_persediaan_per_kategori": ("inventory_query", "inventory_valuation"),
    "tampilkan_barang_yang_sering_mengalami_selisih_stok": ("inventory_query", "stock_variance_items"),
    "tampilkan_daftar_supplier_aktif": ("inventory_query", "active_suppliers"),
    # Engineering (81-90)
    "tampilkan_kamar_yang_mengalami_kerusakan": ("engineering_query", "damaged_rooms"),
    "tampilkan_work_order_engineering_yang_belum_selesai": ("engineering_query", "open_work_orders"),
    "hitung_kamar_berstatus_out_of_order": ("engineering_query", "ooo_count"),
    "tampilkan_histori_perbaikan_berdasarkan_nomor_kamar": ("engineering_query", "repair_history"),
    "buat_daftar_preventive_maintenance": ("engineering_query", "preventive_maintenance"),
    "tampilkan_laporan_kerusakan_fasilitas_bulan_ini": ("engineering_query", "monthly_damage_report"),
    "tampilkan_aset_yang_jadwal_perawatannya_terlambat": ("engineering_query", "overdue_preventive_assets"),
    "tampilkan_pekerjaan_maintenance_prioritas_tinggi": ("engineering_query", "high_priority_work_orders"),
    "rekap_biaya_perbaikan_per_aset": ("engineering_query", "repair_cost_by_asset"),
    "tampilkan_histori_gangguan_listrik_dan_air": ("engineering_query", "utility_incidents"),
    # IT Support (91-100)
    "periksa_koneksi_database_pms": ("it_admin_query", "db_health"),
    "tampilkan_error_powerpro_hari_ini": ("it_admin_query", "powerpro_errors_today"),
    "tampilkan_daftar_error_aplikasi": ("it_admin_query", "app_errors"),
    "cari_log_error_berdasarkan_nomor_folio": ("it_admin_query", "errors_by_folio"),
    "periksa_transaksi_yang_gagal_diposting": ("it_admin_query", "failed_postings"),
    "tampilkan_aktivitas_user_berdasarkan_username": ("it_admin_query", "user_activity"),
    "bandingkan_data_front_office_dan_accounting": ("it_admin_query", "fo_vs_accounting"),
    "periksa_status_sinkronisasi_ota": ("it_admin_query", "ota_sync_status"),
    "tampilkan_user_dengan_kegagalan_login": ("it_admin_query", "failed_logins"),
    "buat_ringkasan_tiket_it_yang_belum_selesai": ("it_admin_query", "open_tickets"),
}


@lru_cache(maxsize=1)
def load_dataset() -> dict[str, Any]:
    if not DATASET_PATH.exists():
        return {
            "records": [],
            "glossary": [],
            "glossary_map": {},
            "exact_prompts": {},
            "prompt_entries": [],
        }

    records: list[dict[str, Any]] = []
    with DATASET_PATH.open("r", encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if line:
                records.append(json.loads(line))

    glossary: list[dict[str, Any]] = []
    glossary_map: dict[str, dict[str, Any]] = {}
    exact_prompts: dict[str, dict[str, Any]] = {}
    prompt_entries: list[tuple[set[str], str, dict[str, Any]]] = []

    for r in records:
        if r.get("record_type") == "glossary":
            glossary.append(r)
            glossary_map[normalize_text(r["term"])] = r
        elif r.get("user_prompt"):
            norm = normalize_text(r["user_prompt"])
            exact_prompts[norm] = r
            prompt_entries.append((_content_tokens(r["user_prompt"]), norm, r))

    return {
        "records": records,
        "glossary": glossary,
        "glossary_map": glossary_map,
        "exact_prompts": exact_prompts,
        "prompt_entries": prompt_entries,
    }


def lookup_glossary_terms(query: str, limit: int = 10) -> dict[str, Any]:
    ds = load_dataset()
    q_norm = normalize_text(query)
    if not q_norm:
        return {
            "query": query,
            "total_terms": len(ds["glossary"]),
            "matches": ds["glossary"][:limit],
        }

    if q_norm in ds["glossary_map"]:
        return {
            "query": query,
            "total_terms": len(ds["glossary"]),
            "matches": [ds["glossary_map"][q_norm]],
        }

    matches = [
        item
        for item in ds["glossary"]
        if q_norm in normalize_text(item["term"])
        or q_norm in normalize_text(item["definition"])
    ]
    return {
        "query": query,
        "total_terms": len(ds["glossary"]),
        "matches": matches[:limit],
    }


def match_dataset_prompt(user_message: str) -> dict[str, Any] | None:
    """Match a user message against the 900 prompt records + 200 glossary terms."""
    ds = load_dataset()
    norm = normalize_text(user_message)
    if not norm:
        return None

    # 1. Exact prompt match (covers all 100 core + 500 variants + 100 troubleshoot + 100 analysis + 100 execution)
    if norm in ds["exact_prompts"]:
        return {"match_type": "exact_prompt", "score": 1.0, "record": ds["exact_prompts"][norm]}

    # 2. Glossary question pattern ("apa itu X", "definisi X", "arti X", or bare term)
    m = re.match(
        r"^(?:apa\s+(?:itu|arti|maksud|pengertian)|definisi|jelaskan\s+istilah|arti\s+istilah)\s+(.+)$",
        norm,
    )
    term_cand = m.group(1).strip() if m else norm
    if term_cand in ds["glossary_map"]:
        return {"match_type": "glossary", "score": 1.0, "record": ds["glossary_map"][term_cand]}

    # 3. Fuzzy token Jaccard similarity across dataset prompts
    user_tokens = _content_tokens(user_message)
    if not user_tokens:
        return None

    best_score = 0.0
    best_record: dict[str, Any] | None = None
    for toks, p_norm, rec in ds["prompt_entries"]:
        inter = len(user_tokens & toks)
        if inter == 0:
            continue
        union = len(user_tokens | toks)
        score = inter / union
        if norm in p_norm or p_norm in norm:
            score += 0.2
        if score > best_score:
            best_score = score
            best_record = rec

    if best_record is not None and best_score >= 0.55:
        return {"match_type": "fuzzy_prompt", "score": round(best_score, 3), "record": best_record}
    return None
