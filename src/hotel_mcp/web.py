"""hotel_mcp.web — PowerFO-inspired Hotel Front Office Web Dashboard.

Replicates core PowerFO (Power Pro Front Office) workflows on top of the exact
same SQLite database (`hotel.db`) used by `hotel-mcp`:
- Room Rack (VC / VD / OC / OD / OO) & 7-Day Visual Density Chart
- Reservations & Walk-In Registration (+ Extend Stay & No-Show)
- FO Cashier / Guest Folio (Post Extra Charges, Record Payments/DP, Invoice 11% PPN)
- Housekeeping & Runner (Guest Requests / Maintenance Work Orders / Lost & Found)
- Guest CRM (VIP Tier & Stay History)
- Night Audit / End of Day (ADR, RevPAR, Revenue Snapshot, Business Date Rollover)

Run with:
    .venv/bin/hotel-web --port 8850 --db-path ./data/hotel.db
"""

from __future__ import annotations

import argparse
from pathlib import Path

import uvicorn
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import HTMLResponse, JSONResponse
from starlette.routing import Route

from hotel_mcp.agent import run_agent_turn
from hotel_mcp.db import HotelStorage, parse_iso_date

DASHBOARD_HTML = r"""<!doctype html>
<html lang="id">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>PowerFO — Hotel Front Office PMS</title>
  <style>
    :root {
      --bg: #080d1a; --surface: #0f172a; --card: #111827; --border: #233046;
      --text: #e2e8f0; --muted: #94a3b8; --accent: #38bdf8;
      --green: #34d399; --amber: #fbbf24; --red: #f87171; --orange: #fb923c; --purple: #a78bfa;
    }
    * { box-sizing: border-box; font-family: system-ui, -apple-system, Segoe UI, sans-serif; }
    body { margin: 0; background: var(--bg); color: var(--text); }
    .topbar {
      background: #0c1425; border-bottom: 1px solid var(--border);
      padding: 12px 22px; display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 12px;
    }
    .brand { display: flex; align-items: center; gap: 12px; }
    .logo {
      background: linear-gradient(135deg, #2563eb, #06b6d4); color: #fff;
      font-weight: 800; padding: 6px 10px; border-radius: 8px; font-size: 14px; letter-spacing: .4px;
    }
    .title { font-weight: 700; font-size: 17px; }
    .sub { color: var(--muted); font-size: 12px; }
    .bdate-pill {
      background: #172554; border: 1px solid #1d4ed8; color: #93c5fd;
      padding: 6px 12px; border-radius: 8px; font-size: 12.5px; font-weight: 700;
    }
    .wrap { max-width: 1320px; margin: 0 auto; padding: 18px 22px 40px; }
    .kpis { display: grid; grid-template-columns: repeat(auto-fit, minmax(175px, 1fr)); gap: 10px; margin-bottom: 14px; }
    .kpi { background: var(--card); border: 1px solid var(--border); border-radius: 10px; padding: 11px 14px; }
    .kpi-val { font-size: 20px; font-weight: 800; margin-top: 4px; color: var(--accent); }
    .rack-legend { display: flex; flex-wrap: wrap; gap: 8px; margin-bottom: 14px; align-items: center; }
    .tabs { display: flex; flex-wrap: wrap; gap: 6px; border-bottom: 1px solid var(--border); padding-bottom: 10px; margin-bottom: 16px; }
    .tab {
      background: var(--surface); color: var(--muted); border: 1px solid var(--border);
      border-radius: 8px; padding: 8px 14px; cursor: pointer; font-weight: 600; font-size: 13px;
    }
    .tab.active { background: #1d4ed8; color: #fff; border-color: #2563eb; }
    .panel { display: none; }
    .panel.active { display: block; }
    .card { background: var(--card); border: 1px solid var(--border); border-radius: 11px; padding: 14px 16px; margin-bottom: 14px; }
    .grid-2 { display: grid; grid-template-columns: repeat(auto-fit, minmax(340px, 1fr)); gap: 14px; }
    .rooms-rack { display: grid; grid-template-columns: repeat(auto-fit, minmax(240px, 1fr)); gap: 12px; margin-bottom: 16px; }
    .room-card {
      background: var(--surface); border: 1px solid var(--border); border-radius: 10px; padding: 12px 14px;
      border-left: 4px solid var(--border);
    }
    .room-card.VC { border-left-color: var(--green); }
    .room-card.VD { border-left-color: var(--amber); }
    .room-card.OC { border-left-color: var(--accent); }
    .room-card.OD { border-left-color: var(--orange); }
    .room-card.OO { border-left-color: var(--red); }
    .badge {
      display: inline-block; padding: 2px 8px; border-radius: 999px;
      font-size: 11px; font-weight: 700; text-transform: uppercase; letter-spacing: .3px;
    }
    .VC, .clean, .checked_in, .done, .paid { background: #064e3b; color: var(--green); }
    .VD, .dirty, .partial, .in_progress { background: #78350f; color: var(--amber); }
    .OC, .confirmed, .open { background: #0c4a6e; color: var(--accent); }
    .OD { background: #7c2d12; color: var(--orange); }
    .OO, .maintenance, .cancelled, .no_show, .unpaid, .high { background: #7f1d1d; color: var(--red); }
    .checked_out, .regular { background: #1e293b; color: var(--muted); }
    .silver { background: #334155; color: #e2e8f0; }
    .gold { background: #713f12; color: #fde047; }
    button {
      background: #1d4ed8; color: #fff; border: 0; border-radius: 7px;
      padding: 6px 11px; cursor: pointer; font-weight: 600; font-size: 12px;
    }
    button:hover { opacity: .9; }
    button.ok { background: #059669; }
    button.warn { background: #b45309; }
    button.danger { background: #b91c1c; }
    button.sec { background: #1e293b; border: 1px solid var(--border); color: var(--text); }
    button.sm { padding: 4px 8px; font-size: 11.5px; }
    .btn-row { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 8px; }
    label { display: block; font-size: 11.5px; color: var(--muted); margin-bottom: 4px; font-weight: 600; }
    input, select, textarea {
      width: 100%; background: #090e1a; color: var(--text); border: 1px solid var(--border);
      border-radius: 7px; padding: 7px 10px; font-size: 13px;
    }
    .form-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(165px, 1fr)); gap: 10px; }
    table { width: 100%; border-collapse: collapse; font-size: 12.5px; }
    th, td { text-align: left; padding: 9px 8px; border-bottom: 1px solid var(--border); vertical-align: middle; }
    th { color: var(--muted); font-weight: 600; font-size: 11.5px; text-transform: uppercase; }
    .tape-table th, .tape-table td { border: 1px solid var(--border); text-align: center; padding: 6px 4px; font-size: 11.5px; }
    .tape-booked { background: #1e3a8a; color: #dbeafe; font-weight: 600; border-radius: 4px; padding: 3px 4px; }
    .tape-in { background: #065f46; color: #d1fae5; font-weight: 600; border-radius: 4px; padding: 3px 4px; }
    .toast {
      position: fixed; right: 18px; bottom: 18px; max-width: 420px; z-index: 99;
      background: #1e293b; border: 1px solid var(--accent); color: #f8fafc;
      padding: 11px 15px; border-radius: 10px; font-size: 13px; display: none; box-shadow: 0 10px 25px rgba(0,0,0,.45);
    }
    .toast.err { border-color: var(--red); background: #450a0a; }
    .main-layout { display: grid; grid-template-columns: minmax(0, 1fr) 390px; gap: 18px; align-items: start; }
    @media (max-width: 1080px) { .main-layout { grid-template-columns: 1fr; } }
    .agent-panel {
      background: var(--card); border: 1px solid #1d4ed8; border-radius: 12px;
      display: flex; flex-direction: column; height: calc(100vh - 110px); min-height: 520px; position: sticky; top: 14px;
      box-shadow: 0 12px 30px rgba(0,0,0,.35);
    }
    .agent-head {
      padding: 12px 14px; border-bottom: 1px solid var(--border);
      display: flex; justify-content: space-between; align-items: center; gap: 8px; background: #0c1425; border-radius: 12px 12px 0 0;
    }
    .agent-chips { display: flex; flex-wrap: wrap; gap: 6px; padding: 8px 12px; border-bottom: 1px solid var(--border); background: #0b1120; }
    .chip {
      background: #172554; color: #bfdbfe; border: 1px solid #1e40af; border-radius: 999px;
      padding: 4px 9px; font-size: 11px; cursor: pointer; font-weight: 600;
    }
    .chip:hover { background: #1e3a8a; }
    .agent-msgs { flex: 1; overflow-y: auto; padding: 12px; display: flex; flex-direction: column; gap: 10px; }
    .msg { padding: 10px 12px; border-radius: 10px; font-size: 12.5px; line-height: 1.5; max-width: 95%; white-space: pre-wrap; }
    .msg.user { align-self: flex-end; background: #1d4ed8; color: #fff; border-bottom-right-radius: 3px; }
    .msg.bot { align-self: flex-start; background: var(--surface); border: 1px solid var(--border); border-bottom-left-radius: 3px; }
    .trace-row { display: flex; flex-wrap: wrap; gap: 4px; margin-top: 6px; }
    .trace-pill { background: #09152b; border: 1px solid #1e3a8a; color: #7dd3fc; font-size: 10.5px; padding: 2px 7px; border-radius: 6px; font-family: monospace; }
    .confirm-box {
      margin-top: 8px; background: #0a192f; border: 1px solid #0ea5e9; border-radius: 9px; padding: 10px;
    }
    .agent-input { padding: 10px 12px; border-top: 1px solid var(--border); display: flex; gap: 8px; background: #0c1425; border-radius: 0 0 12px 12px; }
    @media print { .topbar .btn-row, .tabs, .no-print, .agent-panel { display: none !important; } }
  </style>
</head>
<body>
  <div class="topbar">
    <div class="brand">
      <div class="logo">PowerFO</div>
      <div>
        <div class="title">Hotel Front Office PMS — Web & MCP Unified</div>
        <div class="sub">Sinkron real-time dengan <code>hotel-mcp</code> (Antigravity CLI / Claude) via SQLite</div>
      </div>
    </div>
    <div style="display:flex;align-items:center;gap:10px;flex-wrap:wrap">
      <div id="bdatePill" class="bdate-pill">Business Date: -</div>
      <button class="sec" onclick="loadAll()">Refresh Data</button>
    </div>
  </div>

  <div class="wrap" style="max-width:1600px">
    <div id="kpis" class="kpis"></div>
    <div id="rackLegend" class="rack-legend"></div>

    <div class="main-layout">
      <div>
        <div class="tabs">
          <button class="tab active" data-tab="rack" onclick="switchTab('rack', this)">1. Room Rack & Density</button>
          <button class="tab" data-tab="reservations" onclick="switchTab('reservations', this)">2. Reservations & Walk-In</button>
          <button class="tab" data-tab="folio" onclick="switchTab('folio', this)">3. FO Cashier / Guest Folio</button>
          <button class="tab" data-tab="runner" onclick="switchTab('runner', this)">4. Housekeeping & Runner</button>
          <button class="tab" data-tab="crm" onclick="switchTab('crm', this)">5. Guest CRM</button>
          <button class="tab" data-tab="nightaudit" onclick="switchTab('nightaudit', this)">6. Night Audit (End of Day)</button>
        </div>

    <!-- TAB 1: ROOM RACK & VISUAL DENSITY CHART -->
    <div id="tab-rack" class="panel active">
      <div id="roomsRack" class="rooms-rack"></div>
      <div class="card">
        <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:10px">
          <strong>Visual Room Density Chart (7 Hari ke Depan)</strong>
          <span class="sub">Klik kamar kosong di atas untuk Walk-In cepat</span>
        </div>
        <div style="overflow-x:auto">
          <table class="tape-table" id="densityChart"></table>
        </div>
      </div>
    </div>

    <!-- TAB 2: RESERVATIONS & WALK-IN -->
    <div id="tab-reservations" class="panel">
      <div class="card">
        <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:10px">
          <strong>Form Reservasi Baru / Walk-In Registration</strong>
          <span class="sub">Otomatis hitung surcharge weekend (+20% Jum/Sab) & cegah double-booking</span>
        </div>
        <div class="form-grid">
          <div><label>Nama Tamu</label><input id="bkName" placeholder="Budi Santoso" /></div>
          <div><label>No. HP / WA</label><input id="bkPhone" placeholder="08123456789" /></div>
          <div><label>Kamar</label><select id="bkRoom"></select></div>
          <div><label>Check-In</label><input id="bkIn" type="date" /></div>
          <div><label>Check-Out</label><input id="bkOut" type="date" /></div>
          <div><label>Tamu</label><input id="bkGuests" type="number" min="1" value="1" /></div>
          <div>
            <label>Sumber</label>
            <select id="bkSource">
              <option value="walk_in">Walk-In</option>
              <option value="direct" selected>Direct / Phone</option>
              <option value="ota">OTA (Booking/Traveloka)</option>
              <option value="corporate">Corporate</option>
            </select>
          </div>
          <div>
            <label>Jaminan</label>
            <select id="bkGuarantee">
              <option value="guaranteed" selected>Guaranteed</option>
              <option value="tentative">Tentative</option>
            </select>
          </div>
        </div>
        <div style="margin-top:10px" class="form-grid">
          <div><label>Catatan / Request</label><input id="bkNotes" placeholder="Late check-in, non-smoking..." /></div>
        </div>
        <div class="btn-row" style="align-items:center;margin-top:12px">
          <button class="sec" onclick="previewBooking()">Hitung Estimasi Harga</button>
          <button class="ok" onclick="submitBooking()">Simpan Reservasi</button>
          <span id="bkPreviewMsg" class="sub"></span>
        </div>
      </div>

      <div class="card">
        <div style="display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap;margin-bottom:10px">
          <strong>Daftar Reservasi & Registrasi</strong>
          <div style="display:flex;gap:8px;align-items:center">
            <select id="bkFilterStatus" style="width:auto" onchange="renderBookings()">
              <option value="all">Semua Status</option>
              <option value="confirmed">Confirmed</option>
              <option value="checked_in">Checked-In</option>
              <option value="checked_out">Checked-Out</option>
              <option value="no_show">No-Show</option>
              <option value="cancelled">Cancelled</option>
            </select>
            <input id="bkSearch" style="width:200px" placeholder="Cari kode / tamu..." oninput="renderBookings()" />
          </div>
        </div>
        <div style="overflow-x:auto">
          <table>
            <thead>
              <tr>
                <th>Kode</th><th>Kamar</th><th>Tamu</th><th>Source</th><th>Check-In</th><th>Check-Out</th><th>Total</th><th>Status</th><th>Aksi Front Office</th>
              </tr>
            </thead>
            <tbody id="bookingsBody"></tbody>
          </table>
        </div>
      </div>
    </div>

    <!-- TAB 3: FO CASHIER / GUEST FOLIO -->
    <div id="tab-folio" class="panel">
      <div class="card">
        <div style="display:flex;gap:12px;align-items:end;flex-wrap:wrap">
          <div style="min-width:280px;flex:1">
            <label>Pilih Booking untuk Buka Guest Folio</label>
            <select id="folioSelect" onchange="loadFolio()"></select>
          </div>
          <button class="sec no-print" onclick="window.print()">Cetak Folio</button>
        </div>
      </div>

      <div id="folioContent" class="grid-2"></div>
    </div>

    <!-- TAB 4: HOUSEKEEPING & RUNNER -->
    <div id="tab-runner" class="panel">
      <div class="grid-2">
        <div class="card">
          <strong>Buat Guest Request / Work Order (Power Pro Runner)</strong>
          <div class="form-grid" style="margin-top:10px">
            <div><label>Kamar</label><select id="rqRoom"></select></div>
            <div>
              <label>Kategori</label>
              <select id="rqType">
                <option value="guest_request">Guest Request</option>
                <option value="housekeeping">Housekeeping</option>
                <option value="maintenance">Maintenance</option>
                <option value="lost_found">Lost & Found</option>
              </select>
            </div>
            <div>
              <label>Prioritas</label>
              <select id="rqPrio">
                <option value="low">Low</option>
                <option value="medium" selected>Medium</option>
                <option value="high">High</option>
              </select>
            </div>
          </div>
          <div style="margin-top:10px">
            <label>Deskripsi Permintaan</label>
            <input id="rqDesc" placeholder="Contoh: Tambah 2 handuk, AC kurang dingin..." />
          </div>
          <div class="btn-row"><button class="ok" onclick="createRequest()">Kirim Request</button></div>
        </div>

        <div class="card">
          <strong>Antrian Request & Maintenance</strong>
          <div style="overflow-x:auto;margin-top:10px">
            <table>
              <thead><tr><th>#</th><th>Kamar</th><th>Tipe</th><th>Deskripsi</th><th>Prioritas</th><th>Status</th><th>Aksi</th></tr></thead>
              <tbody id="requestsBody"></tbody>
            </table>
          </div>
        </div>
      </div>
    </div>

    <!-- TAB 5: GUEST CRM -->
    <div id="tab-crm" class="panel">
      <div class="grid-2">
        <div class="card">
          <strong>Simpan / Update Profil Tamu (CRM)</strong>
          <div class="form-grid" style="margin-top:10px">
            <div><label>Nama Tamu</label><input id="crmName" placeholder="Tari Putri" /></div>
            <div><label>No. HP (ID Unik)</label><input id="crmPhone" placeholder="08123456789" /></div>
            <div>
              <label>VIP Tier</label>
              <select id="crmTier">
                <option value="regular">Regular</option>
                <option value="silver">Silver</option>
                <option value="gold">Gold VIP</option>
              </select>
            </div>
          </div>
          <div style="margin-top:10px">
            <label>Preferensi Kamar / Catatan</label>
            <input id="crmPref" placeholder="High floor, non-smoking, extra pillow" />
          </div>
          <div class="btn-row"><button class="ok" onclick="saveGuestProfile()">Simpan Profil</button></div>
        </div>

        <div class="card">
          <strong>Cari Riwayat Tamu</strong>
          <div style="display:flex;gap:8px;margin-top:10px">
            <input id="crmQuery" placeholder="Ketik nama atau no. HP..." />
            <button onclick="searchGuest()">Cari</button>
          </div>
          <div id="crmResult" style="margin-top:12px" class="sub">Masukkan nama atau no. HP untuk melihat profil & riwayat menginap.</div>
        </div>
      </div>
    </div>

    <!-- TAB 6: NIGHT AUDIT (END OF DAY) -->
    <div id="tab-nightaudit" class="panel">
      <div class="grid-2">
        <div class="card">
          <strong>Night Audit Execution (End of Day)</strong>
          <p class="sub" style="line-height:1.5">
            Menutup transaksi harian pada <strong>Business Date</strong> aktif, menghitung Occupancy %, ADR, RevPAR,
            serta memajukan tanggal operasional hotel ke hari berikutnya (+1 hari).
          </p>
          <div style="margin:10px 0">
            <label style="display:flex;align-items:center;gap:8px;color:var(--text);cursor:pointer">
              <input id="naNoShow" type="checkbox" style="width:auto" />
              Otomatis tandai tamu <code>confirmed</code> yang belum check-in hari ini sebagai <strong>No-Show</strong>
            </label>
          </div>
          <div><label>Catatan Night Auditor</label><input id="naNotes" placeholder="Shift 3 reconciliation OK" /></div>
          <div class="btn-row" style="margin-top:12px">
            <button class="warn" onclick="executeNightAudit()">Jalankan Night Audit (Close Business Day)</button>
          </div>
        </div>

        <div class="card">
          <strong>Riwayat Night Audit</strong>
          <div style="overflow-x:auto;margin-top:10px">
            <table>
              <thead><tr><th>Tanggal</th><th>Occ%</th><th>Room Rev</th><th>Charges</th><th>Payments</th><th>ADR</th><th>RevPAR</th></tr></thead>
              <tbody id="auditsBody"></tbody>
            </table>
          </div>
        </div>
      </div>
    </div>
      </div><!-- end left PowerFO PMS column -->

      <!-- RIGHT COLUMN: AGENTIC AI CHAT (MCP CLIENT) -->
      <aside class="agent-panel no-print">
        <div class="agent-head">
          <div>
            <strong style="font-size:14px">PowerFO AI Agent</strong>
            <div class="sub">Terhubung via MCP (`stdio` → `hotel-mcp`)</div>
          </div>
          <span class="badge OC">MCP Agent</span>
        </div>
        <div class="agent-chips">
          <button class="chip" onclick="usePrompt('buatkan 1 reservation atas nama Rifaldi Hidayat untuk 1 malam di kamar deluxe harga kamar 350k sudah include breakfast')">+ Rifaldi 350k + Breakfast</button>
          <button class="chip" onclick="usePrompt('Apa itu Room Blocking?')">Glosarium</button>
          <button class="chip" onclick="usePrompt('Analisis tren occupancy untuk periode yang dipilih.')">Analisis Occ%</button>
          <button class="chip" onclick="usePrompt('Tolong analisis masalah ini: ota reservation tidak masuk pms.')">Troubleshoot OTA</button>
          <button class="chip" onclick="usePrompt('Tolong buat tiket bantuan it.')">Buat Tiket IT</button>
          <button class="chip" onclick="usePrompt('jalankan night audit')">Night Audit</button>
        </div>
        <div id="agentMsgs" class="agent-msgs">
          <div class="msg bot">Halo! Ketik perintah resepsionis apa saja — saya akan memanggil <strong>hotel-mcp</strong>, menyiapkan preview, dan menunggu konfirmasi kamu sebelum menyimpan ke database.</div>
        </div>
        <div class="agent-input">
          <input id="agentInput" placeholder="Contoh: buatkan reservation atas nama Rifaldi..." onkeydown="if(event.key==='Enter'){sendAgent()}" />
          <button onclick="sendAgent()">Kirim</button>
        </div>
      </aside>
    </div>
  </div>

  <div id="toast" class="toast"></div>

  <script>
    let STATE = null;
    const rp = (n) => "Rp " + Number(n || 0).toLocaleString("id-ID");

    function toast(msg, isErr = false) {
      const el = document.getElementById("toast");
      el.textContent = msg;
      el.className = isErr ? "toast err" : "toast";
      el.style.display = "block";
      clearTimeout(window._tTimer);
      window._tTimer = setTimeout(() => { el.style.display = "none"; }, 4200);
    }

    function switchTab(name, btn) {
      document.querySelectorAll(".tab").forEach(t => t.classList.remove("active"));
      document.querySelectorAll(".panel").forEach(p => p.classList.remove("active"));
      btn.classList.add("active");
      document.getElementById("tab-" + name).classList.add("active");
    }

    async function api(url, payload) {
      const opts = payload
        ? { method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(payload) }
        : { method: "GET" };
      const res = await fetch(url, opts);
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || "Permintaan gagal");
      return data;
    }

    function addDays(iso, days) {
      const d = new Date(iso + "T00:00:00");
      d.setDate(d.getDate() + days);
      return d.toISOString().slice(0, 10);
    }

    async function loadAll() {
      try {
        STATE = await api("/api/powerfo");
        renderAll();
      } catch (e) {
        toast(e.message, true);
      }
    }

    function renderAll() {
      const { business_date, rack, bookings, requests, audits, summary_metrics } = STATE;
      document.getElementById("bdatePill").textContent = "Business Date: " + business_date;

      // Default form dates if empty
      const inEl = document.getElementById("bkIn");
      const outEl = document.getElementById("bkOut");
      if (!inEl.value) inEl.value = business_date;
      if (!outEl.value) outEl.value = addDays(business_date, 2);

      // KPIs
      document.getElementById("kpis").innerHTML = `
        <div class="kpi"><div class="sub">Occupancy Hari Ini</div><div class="kpi-val">${summary_metrics.occupied_rooms}/${summary_metrics.total_rooms} (${summary_metrics.occupancy_pct}%)</div></div>
        <div class="kpi"><div class="sub">Est. ADR (Avg Daily Rate)</div><div class="kpi-val">${rp(summary_metrics.adr)}</div></div>
        <div class="kpi"><div class="sub">Est. RevPAR</div><div class="kpi-val">${rp(summary_metrics.revpar)}</div></div>
        <div class="kpi"><div class="sub">Arrivals / Departures</div><div class="kpi-val" style="color:var(--green)">${summary_metrics.arrivals} In / ${summary_metrics.departures} Out</div></div>
        <div class="kpi"><div class="sub">Open Runner Requests</div><div class="kpi-val" style="color:var(--amber)">${requests.filter(r => r.status !== "done").length}</div></div>
      `;

      // Rack Legend
      const c = rack.counts;
      document.getElementById("rackLegend").innerHTML = `
        <span class="sub" style="font-weight:700">Room Rack Status:</span>
        <span class="badge VC">VC Vacant Clean: ${c.VC}</span>
        <span class="badge VD">VD Vacant Dirty: ${c.VD}</span>
        <span class="badge OC">OC Occupied Clean: ${c.OC}</span>
        <span class="badge OD">OD Occupied Dirty: ${c.OD}</span>
        <span class="badge OO">OO Maintenance: ${c.OO}</span>
      `;

      // Room Rack Cards
      document.getElementById("roomsRack").innerHTML = rack.rooms.map(r => `
        <div class="room-card ${r.rack_code}">
          <div style="display:flex;justify-content:space-between;align-items:center">
            <strong>Kamar ${r.room_number} • ${r.room_type}</strong>
            <span class="badge ${r.rack_code}">${r.rack_code}</span>
          </div>
          <div class="sub" style="margin:4px 0">${r.capacity} tamu • ${rp(r.rate_per_night)}/malam</div>
          ${r.active_booking_code
            ? `<div style="margin-top:6px;font-size:12.5px"><strong>${r.active_guest_name}</strong> (${r.active_booking_code})<br><span class="sub">C/O: ${r.active_check_out} • ${r.active_status}</span></div>`
            : `<div class="sub" style="margin-top:6px">Siap dipesan / Walk-In</div>`
          }
          <div class="btn-row">
            ${!r.occupied ? `<button class="sm" onclick="quickWalkIn('${r.room_number}')">Walk-In</button>` : ""}
            ${r.active_booking_code ? `<button class="sm sec" onclick="openFolio('${r.active_booking_code}')">Folio</button>` : ""}
            ${r.housekeeping_status !== "clean" ? `<button class="sm ok" onclick="setHK('${r.room_number}','clean')">Set Clean</button>` : ""}
            ${r.housekeeping_status !== "dirty" ? `<button class="sm warn" onclick="setHK('${r.room_number}','dirty')">Set Dirty</button>` : ""}
            ${r.housekeeping_status !== "maintenance" && !r.occupied ? `<button class="sm danger" onclick="setHK('${r.room_number}','maintenance')">OO</button>` : ""}
          </div>
        </div>
      `).join("");

      // Density Chart
      const thDates = rack.dates.map(d => `<th>${d.slice(5)}</th>`).join("");
      const rowsHtml = rack.density_chart.map(row => {
        const tds = row.cells.map(cell => {
          if (!cell.booking_code) return `<td class="sub">·</td>`;
          const cls = cell.status === "checked_in" ? "tape-in" : "tape-booked";
          return `<td><div class="${cls}" title="${cell.booking_code} - ${cell.guest_name}">${cell.guest_name.split(" ")[0]}</div></td>`;
        }).join("");
        return `<tr><td style="text-align:left;font-weight:700">${row.room_number} (${row.room_type})</td>${tds}</tr>`;
      }).join("");
      document.getElementById("densityChart").innerHTML = `<thead><tr><th style="text-align:left">Kamar</th>${thDates}</tr></thead><tbody>${rowsHtml}</tbody>`;

      // Room selects
      const roomOpts = rack.rooms.map(r => `<option value="${r.room_number}">Kamar ${r.room_number} (${r.room_type} - ${rp(r.rate_per_night)})</option>`).join("");
      document.getElementById("bkRoom").innerHTML = roomOpts;
      document.getElementById("rqRoom").innerHTML = roomOpts;

      // Folio select
      const prevFolio = document.getElementById("folioSelect").value;
      document.getElementById("folioSelect").innerHTML = bookings.length
        ? bookings.map(b => `<option value="${b.booking_code}">${b.booking_code} — ${b.guest_name} (Kamar ${b.room_number}, ${b.status})</option>`).join("")
        : `<option value="">Belum ada booking</option>`;
      if (prevFolio && bookings.some(b => b.booking_code === prevFolio)) {
        document.getElementById("folioSelect").value = prevFolio;
      }

      renderBookings();
      renderRequests();
      renderAudits();
      if (document.getElementById("folioSelect").value) loadFolio();
      else document.getElementById("folioContent").innerHTML = `<div class="card sub">Belum ada booking untuk dibuka folio-nya.</div>`;
    }

    function quickWalkIn(roomNumber) {
      document.getElementById("bkRoom").value = roomNumber;
      document.getElementById("bkSource").value = "walk_in";
      document.getElementById("bkIn").value = STATE.business_date;
      document.getElementById("bkOut").value = addDays(STATE.business_date, 1);
      switchTab("reservations", document.querySelector('[data-tab="reservations"]'));
      previewBooking();
    }

    function openFolio(code) {
      document.getElementById("folioSelect").value = code;
      switchTab("folio", document.querySelector('[data-tab="folio"]'));
      loadFolio();
    }

    async function setHK(roomNumber, hk) {
      try {
        const res = await api("/api/action", { action: "housekeeping", room_number: roomNumber, housekeeping_status: hk });
        toast(res.message);
        await loadAll();
      } catch (e) { toast(e.message, true); }
    }

    function readBookingPayload(confirm) {
      return {
        room_number: document.getElementById("bkRoom").value,
        guest_name: document.getElementById("bkName").value,
        guest_phone: document.getElementById("bkPhone").value,
        check_in: document.getElementById("bkIn").value,
        check_out: document.getElementById("bkOut").value,
        guests: Number(document.getElementById("bkGuests").value || 1),
        source: document.getElementById("bkSource").value,
        guarantee_type: document.getElementById("bkGuarantee").value,
        notes: document.getElementById("bkNotes").value,
        confirm,
      };
    }

    async function previewBooking() {
      try {
        const res = await api("/api/bookings", readBookingPayload(false));
        document.getElementById("bkPreviewMsg").textContent =
          `Estimasi: ${res.nights} malam (weekend surcharge ${rp(res.weekend_surcharge)}) = ${rp(res.estimated_total)}`;
      } catch (e) {
        document.getElementById("bkPreviewMsg").textContent = "Error: " + e.message;
        toast(e.message, true);
      }
    }

    async function submitBooking() {
      try {
        const res = await api("/api/bookings", readBookingPayload(true));
        toast("Reservasi berhasil dibuat: " + res.booking_code);
        document.getElementById("bkName").value = "";
        document.getElementById("bkNotes").value = "";
        document.getElementById("bkPreviewMsg").textContent = "";
        await loadAll();
      } catch (e) { toast(e.message, true); }
    }

    function renderBookings() {
      const fStatus = document.getElementById("bkFilterStatus").value;
      const q = (document.getElementById("bkSearch").value || "").toLowerCase().trim();
      const list = STATE.bookings.filter(b => {
        if (fStatus !== "all" && b.status !== fStatus) return false;
        if (q && !(b.booking_code.toLowerCase().includes(q) || b.guest_name.toLowerCase().includes(q))) return false;
        return true;
      });
      document.getElementById("bookingsBody").innerHTML = list.length
        ? list.map(b => `
          <tr>
            <td><strong>${b.booking_code}</strong></td>
            <td>${b.room_number}</td>
            <td><strong>${b.guest_name}</strong><div class="sub">${b.guest_phone || "-"}</div></td>
            <td><span class="badge regular">${b.source}</span></td>
            <td>${b.check_in}</td>
            <td>${b.check_out}</td>
            <td>${rp(b.total_price)}</td>
            <td><span class="badge ${b.status}">${b.status}</span></td>
            <td>
              <div class="btn-row" style="margin-top:0">
                <button class="sm sec" onclick="openFolio('${b.booking_code}')">Folio</button>
                ${b.status === "confirmed" ? `<button class="sm ok" onclick="bookingAction('check_in','${b.booking_code}')">C/I</button>` : ""}
                ${b.status === "checked_in" ? `<button class="sm warn" onclick="bookingAction('check_out','${b.booking_code}')">C/O</button>` : ""}
                ${["confirmed","checked_in"].includes(b.status) ? `<button class="sm sec" onclick="extendOneNight('${b.booking_code}','${b.check_out}')">+1 Malam</button>` : ""}
                ${b.status === "confirmed" ? `<button class="sm danger" onclick="bookingAction('no_show','${b.booking_code}')">No-Show</button>` : ""}
                ${["confirmed","checked_in"].includes(b.status) ? `<button class="sm danger" onclick="bookingAction('cancel','${b.booking_code}')">Cancel</button>` : ""}
              </div>
            </td>
          </tr>
        `).join("")
        : `<tr><td colspan="9" class="sub">Tidak ada data reservasi.</td></tr>`;
    }

    async function bookingAction(action, code) {
      try {
        const res = await api("/api/action", { action, booking_code: code });
        toast(res.message);
        await loadAll();
      } catch (e) { toast(e.message, true); }
    }

    async function extendOneNight(code, currentOut) {
      try {
        const nextOut = addDays(currentOut, 1);
        const res = await api("/api/action", { action: "extend", booking_code: code, new_check_out: nextOut });
        toast(res.message);
        await loadAll();
      } catch (e) { toast(e.message, true); }
    }

    async function loadFolio() {
      const code = document.getElementById("folioSelect").value;
      if (!code) return;
      try {
        const inv = await api("/api/invoice/" + encodeURIComponent(code));
        const chargesRows = inv.charges.length
          ? inv.charges.map(c => `<tr><td>${c.category}</td><td>${c.description}</td><td>${c.quantity}</td><td>${rp(c.subtotal)}</td></tr>`).join("")
          : `<tr><td colspan="4" class="sub">Belum ada extra charge.</td></tr>`;
        const payRows = inv.payments.length
          ? inv.payments.map(p => `<tr><td>${p.method.toUpperCase()}</td><td>${rp(p.amount)}</td><td>${p.note || "-"}</td><td class="sub">${p.paid_at.slice(0,16)}</td></tr>`).join("")
          : `<tr><td colspan="4" class="sub">Belum ada pembayaran.</td></tr>`;

        document.getElementById("folioContent").innerHTML = `
          <div class="card">
            <div style="display:flex;justify-content:space-between;align-items:center">
              <strong>Guest Folio — ${inv.booking_code}</strong>
              <span class="badge ${inv.payment_status}">${inv.payment_status}</span>
            </div>
            <div class="sub" style="margin:6px 0 12px">${inv.guest_name} • Kamar ${inv.room_number} (${inv.room_type}) • ${inv.check_in} s/d ${inv.check_out} (${inv.nights} malam)</div>
            <table>
              <tr><td>Subtotal Kamar</td><td style="text-align:right"><strong>${rp(inv.room_subtotal)}</strong></td></tr>
              <tr><td>Subtotal Extra Charges</td><td style="text-align:right">${rp(inv.charges_subtotal)}</td></tr>
              <tr><td>PPN (${Math.round(inv.tax_rate * 100)}%)</td><td style="text-align:right">${rp(inv.tax_amount)}</td></tr>
              <tr><td><strong>Grand Total</strong></td><td style="text-align:right"><strong style="color:var(--accent)">${rp(inv.grand_total)}</strong></td></tr>
              <tr><td>Sudah Dibayar</td><td style="text-align:right;color:var(--green)">${rp(inv.paid_total)}</td></tr>
              <tr><td><strong>Sisa Tagihan</strong></td><td style="text-align:right"><strong style="color:var(--amber)">${rp(inv.balance_due)}</strong></td></tr>
            </table>
            <h4 style="margin:14px 0 6px">Extra Charges</h4>
            <table><thead><tr><th>Kategori</th><th>Deskripsi</th><th>Qty</th><th>Subtotal</th></tr></thead><tbody>${chargesRows}</tbody></table>
            <h4 style="margin:14px 0 6px">Riwayat Pembayaran</h4>
            <table><thead><tr><th>Metode</th><th>Nominal</th><th>Catatan</th><th>Waktu</th></tr></thead><tbody>${payRows}</tbody></table>
          </div>

          <div class="no-print">
            <div class="card">
              <strong>Post Extra Charge (FO Cashier)</strong>
              <div class="form-grid" style="margin-top:10px">
                <div>
                  <label>Kategori</label>
                  <select id="chCat">
                    <option value="breakfast">Breakfast</option>
                    <option value="extra_bed">Extra Bed</option>
                    <option value="laundry">Laundry</option>
                    <option value="minibar">Minibar</option>
                    <option value="late_checkout">Late Check-Out</option>
                    <option value="other">Lainnya</option>
                  </select>
                </div>
                <div><label>Qty</label><input id="chQty" type="number" min="1" value="1" /></div>
                <div><label>Harga Satuan (Rp)</label><input id="chPrice" type="number" min="1000" value="100000" /></div>
              </div>
              <div style="margin-top:10px"><label>Deskripsi</label><input id="chDesc" placeholder="Breakfast Buffet" /></div>
              <div class="btn-row"><button class="ok" onclick="postCharge('${inv.booking_code}')">Tambah Charge</button></div>
            </div>

            <div class="card">
              <strong>Terima Pembayaran / Deposit (DP)</strong>
              <div class="form-grid" style="margin-top:10px">
                <div>
                  <label>Metode</label>
                  <select id="payMethod">
                    <option value="qris">QRIS</option>
                    <option value="transfer">Transfer Bank</option>
                    <option value="cash">Cash</option>
                    <option value="card">EDC / Card</option>
                  </select>
                </div>
                <div><label>Nominal (Rp)</label><input id="payAmount" type="number" min="1000" value="${inv.balance_due || 500000}" /></div>
              </div>
              <div style="margin-top:10px"><label>Catatan</label><input id="payNote" placeholder="DP / Pelunasan Check-Out" /></div>
              <div class="btn-row"><button onclick="postPayment('${inv.booking_code}')">Catat Pembayaran</button></div>
            </div>
          </div>
        `;
      } catch (e) { toast(e.message, true); }
    }

    async function postCharge(code) {
      try {
        await api("/api/charges", {
          booking_code: code,
          category: document.getElementById("chCat").value,
          description: document.getElementById("chDesc").value,
          quantity: Number(document.getElementById("chQty").value || 1),
          unit_price: Number(document.getElementById("chPrice").value || 0),
        });
        toast("Extra charge ditambahkan ke " + code);
        await loadAll();
      } catch (e) { toast(e.message, true); }
    }

    async function postPayment(code) {
      try {
        await api("/api/payments", {
          booking_code: code,
          method: document.getElementById("payMethod").value,
          amount: Number(document.getElementById("payAmount").value || 0),
          note: document.getElementById("payNote").value,
        });
        toast("Pembayaran dicatat untuk " + code);
        await loadAll();
      } catch (e) { toast(e.message, true); }
    }

    function renderRequests() {
      document.getElementById("requestsBody").innerHTML = STATE.requests.length
        ? STATE.requests.map(r => `
          <tr>
            <td>#${r.id}</td>
            <td>${r.room_number}</td>
            <td>${r.request_type}</td>
            <td>${r.description}</td>
            <td><span class="badge ${r.priority}">${r.priority}</span></td>
            <td><span class="badge ${r.status}">${r.status}</span></td>
            <td>
              <div class="btn-row" style="margin-top:0">
                ${r.status === "open" ? `<button class="sm warn" onclick="reqAction(${r.id},'in_progress')">Proses</button>` : ""}
                ${r.status !== "done" ? `<button class="sm ok" onclick="reqAction(${r.id},'done')">Selesai</button>` : ""}
              </div>
            </td>
          </tr>
        `).join("")
        : `<tr><td colspan="7" class="sub">Belum ada request tamu/maintenance.</td></tr>`;
    }

    async function createRequest() {
      try {
        await api("/api/requests", {
          room_number: document.getElementById("rqRoom").value,
          request_type: document.getElementById("rqType").value,
          priority: document.getElementById("rqPrio").value,
          description: document.getElementById("rqDesc").value,
        });
        document.getElementById("rqDesc").value = "";
        toast("Request berhasil dicatat.");
        await loadAll();
      } catch (e) { toast(e.message, true); }
    }

    async function reqAction(id, status) {
      try {
        await api("/api/requests/status", { request_id: id, status });
        toast(`Request #${id} -> ${status}`);
        await loadAll();
      } catch (e) { toast(e.message, true); }
    }

    async function saveGuestProfile() {
      try {
        const res = await api("/api/guests", {
          name: document.getElementById("crmName").value,
          phone: document.getElementById("crmPhone").value,
          tier: document.getElementById("crmTier").value,
          preferences: document.getElementById("crmPref").value,
        });
        toast("Profil tamu disimpan: " + res.name + " (" + res.tier + ")");
        document.getElementById("crmQuery").value = res.phone;
        await searchGuest();
      } catch (e) { toast(e.message, true); }
    }

    async function searchGuest() {
      const q = document.getElementById("crmQuery").value.trim();
      if (!q) return;
      try {
        const res = await api("/api/guests?q=" + encodeURIComponent(q));
        const profHtml = res.profiles.length
          ? res.profiles.map(p => `<div style="margin-bottom:8px"><strong>${p.name}</strong> (${p.phone}) <span class="badge ${p.tier}">${p.tier}</span><div class="sub">Preferensi: ${p.preferences || "-"}</div></div>`).join("")
          : `<div class="sub">Belum ada profil CRM terdaftar.</div>`;
        const bkHtml = res.bookings.length
          ? res.bookings.map(b => `<div>• ${b.booking_code}: Kamar ${b.room_number} (${b.check_in}..${b.check_out}) — ${rp(b.total_price)} [${b.status}]</div>`).join("")
          : `<div class="sub">Belum ada riwayat menginap.</div>`;
        document.getElementById("crmResult").innerHTML = `${profHtml}<hr style="border-color:var(--border);margin:8px 0"><div><strong>Total Menginap:</strong> ${res.total_bookings}x • <strong>Total Room Spend:</strong> ${rp(res.total_room_spend)}</div><div style="margin-top:6px">${bkHtml}</div>`;
      } catch (e) { toast(e.message, true); }
    }

    function renderAudits() {
      document.getElementById("auditsBody").innerHTML = STATE.audits.length
        ? STATE.audits.map(a => `
          <tr>
            <td><strong>${a.audit_date}</strong></td>
            <td>${a.occupancy_pct}% (${a.occupied_rooms}/${a.total_rooms})</td>
            <td>${rp(a.room_revenue)}</td>
            <td>${rp(a.charges_revenue)}</td>
            <td>${rp(a.payments_collected)}</td>
            <td>${rp(a.adr)}</td>
            <td>${rp(a.revpar)}</td>
          </tr>
        `).join("")
        : `<tr><td colspan="7" class="sub">Belum ada Night Audit yang ditutup.</td></tr>`;
    }

    async function executeNightAudit() {
      try {
        const res = await api("/api/night-audit", {
          mark_pending_arrivals_no_show: document.getElementById("naNoShow").checked,
          notes: document.getElementById("naNotes").value,
        });
        toast(`Night Audit ${res.audit_date} selesai! Occ ${res.occupancy_pct}%, RevPAR ${rp(res.revpar)}`);
        document.getElementById("naNotes").value = "";
        await loadAll();
      } catch (e) { toast(e.message, true); }
    }

    let PENDING_ACTION = null;
    let AGENT_CONTEXT = {};

    function esc(s) {
      return String(s || "").replace(/[&<>]/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;"}[c]));
    }

    function fmtBot(txt) {
      return esc(txt).replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>").replace(/`(.+?)`/g, "<code>$1</code>");
    }

    function appendAgentMsg(role, text, trace = [], pending = null) {
      const box = document.getElementById("agentMsgs");
      const div = document.createElement("div");
      div.className = "msg " + (role === "user" ? "user" : "bot");
      let html = role === "user" ? esc(text) : fmtBot(text);

      if (trace && trace.length) {
        html += `<div class="trace-row">` + trace.map(t => `<span class="trace-pill">MCP: ${esc(t.tool)}</span>`).join("") + `</div>`;
      }
      if (pending) {
        const s = pending.summary || {};
        const detail = pending.kind === "create_booking"
          ? `${esc(s.guest_name)} • Kamar ${esc(s.room_number)} (${esc(s.room_type)}) • ${esc(s.check_in)} s/d ${esc(s.check_out)} • ${rp(s.estimated_total)}`
          : pending.kind === "execute_erp_action"
            ? `${esc(s.action_type)} • Ref: ${esc(s.entity_reference)} • ${esc(s.impact)}`
            : pending.kind === "run_night_audit"
              ? `Business Date: ${esc(s.audit_date)} (tutup hari & rollover +1 hari)`
              : JSON.stringify(s);
        html += `
          <div class="confirm-box">
            <div style="font-weight:700;color:var(--accent);margin-bottom:4px">${esc(pending.title || "Konfirmasi Aksi")}</div>
            <div class="sub" style="color:var(--text);margin-bottom:8px">${detail}</div>
            <div class="btn-row" style="margin-top:0">
              <button class="ok sm" onclick="confirmPending(true)">Konfirmasi & Simpan</button>
              <button class="danger sm" onclick="confirmPending(false)">Batalkan</button>
            </div>
          </div>`;
      }
      div.innerHTML = html;
      box.appendChild(div);
      box.scrollTop = box.scrollHeight;
    }

    function usePrompt(txt) {
      document.getElementById("agentInput").value = txt;
      sendAgent();
    }

    async function sendAgent() {
      const inp = document.getElementById("agentInput");
      const text = inp.value.trim();
      if (!text) return;
      inp.value = "";
      appendAgentMsg("user", text);
      try {
        const res = await api("/api/agent", {
          message: text,
          pending_action: PENDING_ACTION,
          session_context: AGENT_CONTEXT,
        });
        PENDING_ACTION = res.pending_action || null;
        if (res.context) AGENT_CONTEXT = res.context;
        appendAgentMsg("bot", res.reply, res.trace || [], PENDING_ACTION);
        if (res.refresh_dashboard) await loadAll();
      } catch (e) {
        appendAgentMsg("bot", "Error: " + e.message);
        toast(e.message, true);
      }
    }

    async function confirmPending(ok) {
      if (!PENDING_ACTION) return;
      appendAgentMsg("user", ok ? "Ya, konfirmasi" : "Batalkan");
      try {
        const res = await api("/api/agent", {
          message: ok ? "ya" : "batal",
          pending_action: PENDING_ACTION,
          confirm_pending: ok,
          session_context: AGENT_CONTEXT,
        });
        PENDING_ACTION = res.pending_action || null;
        if (res.context) AGENT_CONTEXT = res.context;
        appendAgentMsg("bot", res.reply, res.trace || [], PENDING_ACTION);
        if (res.refresh_dashboard) await loadAll();
      } catch (e) {
        appendAgentMsg("bot", "Error: " + e.message);
        toast(e.message, true);
      }
    }

    loadAll();
  </script>
</body>
</html>
"""


def create_web_app(db_path: str | Path | None = None) -> Starlette:
    storage = HotelStorage(db_path=db_path)

    async def homepage(_request: Request) -> HTMLResponse:
        return HTMLResponse(DASHBOARD_HTML)

    async def api_dashboard(_request: Request) -> JSONResponse:
        rooms = [r.model_dump() for r in storage.list_rooms()]
        bookings = [b.model_dump() for b in storage.list_bookings()]
        report = storage.occupancy_report().model_dump()
        return JSONResponse({"rooms": rooms, "bookings": bookings, "report": report})

    async def api_powerfo(_request: Request) -> JSONResponse:
        bdate_str = storage.get_business_date()
        bdate = parse_iso_date(bdate_str)
        rack = storage.get_room_rack(target_date=bdate_str, days=7)
        bookings = storage.list_bookings()
        report = storage.occupancy_report(target_date=bdate_str)
        requests = storage.list_guest_requests()
        audits = storage.list_night_audits()

        is_weekend = bdate.weekday() in (4, 5)
        est_room_rev = 0
        for item in rack.rooms:
            if item.active_booking_code:
                nightly = item.rate_per_night
                if is_weekend:
                    nightly += round(nightly * 0.20)
                est_room_rev += nightly
        occ_rooms = report.occupied_or_reserved_rooms
        total_rooms = report.total_rooms
        occ_pct = round((occ_rooms / total_rooms) * 100, 1) if total_rooms else 0.0
        adr = round(est_room_rev / occ_rooms) if occ_rooms else 0
        revpar = round(est_room_rev / total_rooms) if total_rooms else 0

        return JSONResponse(
            {
                "business_date": bdate_str,
                "rack": rack.model_dump(),
                "bookings": [b.model_dump() for b in bookings],
                "requests": [r.model_dump() for r in requests],
                "audits": [a.model_dump() for a in audits],
                "summary_metrics": {
                    "total_rooms": total_rooms,
                    "occupied_rooms": occ_rooms,
                    "occupancy_pct": occ_pct,
                    "adr": adr,
                    "revpar": revpar,
                    "arrivals": len(report.arrivals_today),
                    "departures": len(report.departures_today),
                },
            }
        )

    async def api_bookings(request: Request) -> JSONResponse:
        body = await request.json()
        try:
            res = storage.create_booking(
                room_number=body["room_number"],
                guest_name=body["guest_name"],
                check_in=body["check_in"],
                check_out=body["check_out"],
                guests=int(body.get("guests", 1)),
                guest_phone=body.get("guest_phone", ""),
                notes=body.get("notes", ""),
                source=body.get("source", "direct"),
                guarantee_type=body.get("guarantee_type", "guaranteed"),
                confirm=bool(body.get("confirm", False)),
            )
            return JSONResponse(res.model_dump())
        except Exception as exc:
            return JSONResponse({"error": str(exc)}, status_code=400)

    async def api_invoice(request: Request) -> JSONResponse:
        code = request.path_params["booking_code"]
        try:
            return JSONResponse(storage.generate_invoice(code).model_dump())
        except Exception as exc:
            return JSONResponse({"error": str(exc)}, status_code=404)

    async def api_charges(request: Request) -> JSONResponse:
        body = await request.json()
        try:
            item = storage.add_charge(
                booking_code=body["booking_code"],
                description=body["description"],
                unit_price=int(body["unit_price"]),
                quantity=int(body.get("quantity", 1)),
                category=body.get("category", "other"),
            )
            return JSONResponse(item.model_dump())
        except Exception as exc:
            return JSONResponse({"error": str(exc)}, status_code=400)

    async def api_payments(request: Request) -> JSONResponse:
        body = await request.json()
        try:
            rec = storage.record_payment(
                booking_code=body["booking_code"],
                amount=int(body["amount"]),
                method=body.get("method", "transfer"),
                note=body.get("note", ""),
            )
            return JSONResponse(rec.model_dump())
        except Exception as exc:
            return JSONResponse({"error": str(exc)}, status_code=400)

    async def api_requests(request: Request) -> JSONResponse:
        body = await request.json()
        try:
            req = storage.create_guest_request(
                room_number=body["room_number"],
                description=body["description"],
                request_type=body.get("request_type", "guest_request"),
                priority=body.get("priority", "medium"),
                booking_code=body.get("booking_code", ""),
            )
            return JSONResponse(req.model_dump())
        except Exception as exc:
            return JSONResponse({"error": str(exc)}, status_code=400)

    async def api_request_status(request: Request) -> JSONResponse:
        body = await request.json()
        try:
            req = storage.update_guest_request(
                request_id=int(body["request_id"]),
                status=body["status"],
            )
            return JSONResponse(req.model_dump())
        except Exception as exc:
            return JSONResponse({"error": str(exc)}, status_code=400)

    async def api_guests(request: Request) -> JSONResponse:
        try:
            if request.method == "GET":
                q = request.query_params.get("q", "")
                return JSONResponse(storage.get_guest_history(q).model_dump())
            body = await request.json()
            prof = storage.upsert_guest_profile(
                name=body["name"],
                phone=body["phone"],
                tier=body.get("tier", "regular"),
                preferences=body.get("preferences", ""),
            )
            return JSONResponse(prof.model_dump())
        except Exception as exc:
            return JSONResponse({"error": str(exc)}, status_code=400)

    async def api_night_audit(request: Request) -> JSONResponse:
        body = await request.json()
        try:
            rec = storage.run_night_audit(
                mark_pending_arrivals_no_show=bool(
                    body.get("mark_pending_arrivals_no_show", False)
                ),
                notes=body.get("notes", ""),
            )
            return JSONResponse(rec.model_dump())
        except Exception as exc:
            return JSONResponse({"error": str(exc)}, status_code=400)

    async def api_agent(request: Request) -> JSONResponse:
        body = await request.json()
        try:
            result = await run_agent_turn(
                message=body.get("message", ""),
                db_path=storage.db_path,
                pending_action=body.get("pending_action"),
                confirm_pending=body.get("confirm_pending"),
                session_context=body.get("session_context"),
            )
            return JSONResponse(result)
        except Exception as exc:
            return JSONResponse({"error": str(exc)}, status_code=400)

    async def api_action(request: Request) -> JSONResponse:
        body = await request.json()
        action = body.get("action")
        try:
            if action == "mark_clean":
                room = storage.update_room_housekeeping(body["room_number"], "clean")
                return JSONResponse({"message": f"Kamar {room.room_number} ditandai clean."})
            if action == "housekeeping":
                room = storage.update_room_housekeeping(
                    body["room_number"], body["housekeeping_status"]
                )
                return JSONResponse(
                    {"message": f"Kamar {room.room_number} -> {room.housekeeping_status}."}
                )
            if action in ("check_in", "check_out"):
                booking = storage.update_stay_status(body["booking_code"], action)
                return JSONResponse(
                    {"message": f"Booking {booking.booking_code} -> {booking.status}."}
                )
            if action == "extend":
                booking = storage.extend_stay(body["booking_code"], body["new_check_out"])
                return JSONResponse(
                    {
                        "message": f"Booking {booking.booking_code} diperpanjang s/d {booking.check_out}."
                    }
                )
            if action == "no_show":
                booking = storage.mark_no_show(body["booking_code"])
                return JSONResponse(
                    {"message": f"Booking {booking.booking_code} ditandai no_show."}
                )
            if action == "cancel":
                res = storage.cancel_booking(body["booking_code"], confirm=True)
                return JSONResponse(
                    {"message": f"Booking {res['booking_code']} dibatalkan."}
                )
            return JSONResponse({"error": "Unsupported action"}, status_code=400)
        except Exception as exc:
            return JSONResponse({"error": str(exc)}, status_code=400)

    return Starlette(
        routes=[
            Route("/", homepage, methods=["GET"]),
            Route("/api/dashboard", api_dashboard, methods=["GET"]),
            Route("/api/powerfo", api_powerfo, methods=["GET"]),
            Route("/api/bookings", api_bookings, methods=["POST"]),
            Route("/api/invoice/{booking_code:str}", api_invoice, methods=["GET"]),
            Route("/api/charges", api_charges, methods=["POST"]),
            Route("/api/payments", api_payments, methods=["POST"]),
            Route("/api/requests", api_requests, methods=["POST"]),
            Route("/api/requests/status", api_request_status, methods=["POST"]),
            Route("/api/guests", api_guests, methods=["GET", "POST"]),
            Route("/api/night-audit", api_night_audit, methods=["POST"]),
            Route("/api/agent", api_agent, methods=["POST"]),
            Route("/api/action", api_action, methods=["POST"]),
        ]
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the PowerFO hotel-web dashboard.")
    parser.add_argument("--host", default="0.0.0.0", help="Bind host (default: 0.0.0.0)")
    parser.add_argument("--port", type=int, default=8850, help="Bind port (default: 8850)")
    parser.add_argument("--db-path", default=None, help="SQLite DB file path")
    args = parser.parse_args()

    app = create_web_app(db_path=args.db_path)
    uvicorn.run(app, host=args.host, port=args.port)


if __name__ == "__main__":
    main()
