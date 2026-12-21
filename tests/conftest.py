"""Environment global untuk seluruh suite test.

`main` diracun fail-closed: tool tulis MCP disembunyikan, diblokir, dan alur
agen menolak request tulis — kecuali diaktifkan eksplisit lewat environment
(write_guard). Test yang memang menguji alur tulis (booking 2-step, pembayaran,
registry database, konfirmasi ERP) mengaktifkannya lewat env di sini — perilaku
produksi default tetap read-only.
"""

import os

# Semua 16 tool tulis diizinkan untuk test.
WRITE_TOOLS = (
    "create_booking,cancel_booking,update_stay_status,update_room_housekeeping,"
    "add_charge,record_payment,upsert_guest_profile,extend_stay,mark_no_show,"
    "create_guest_request,update_guest_request,run_night_audit,execute_erp_action,"
    "add_database,remove_database,update_fo_room_status"
)

# Env yang harus ikut ke anak proses stdio (spawn server MCP dari test).
WRITE_ENV = {
    "HOTEL_MCP_WRITES_ENABLED": "true",
    "HOTEL_MCP_ALLOWED_WRITE_TOOLS": WRITE_TOOLS,
    # Token dummy >= 32 karakter untuk jalur admin bearer; test web memakai
    # HOTEL_MCP_LOCAL_ADMIN (loopback) sehingga tidak butuh header.
    "HOTEL_MCP_ADMIN_TOKEN": "hotel-mcp-test-admin-token-0123456789",
}

# Proses pytest sendiri (test web/TestClient, run_agent_turn in-process spawn
# dengan **os.environ): aktifkan alur tulis + admin loopback.
for _key, _value in WRITE_ENV.items():
    os.environ.setdefault(_key, _value)
os.environ.setdefault("HOTEL_MCP_LOCAL_ADMIN", "true")
