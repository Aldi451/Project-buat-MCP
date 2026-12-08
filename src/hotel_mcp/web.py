"""hotel_mcp.web — PowerFO-inspired Hotel Front Office Web Dashboard (dengan login & AI chat).

Login default:
    user id: ADMIN
    password: pps88

Chat AI (PowerFO AI Agent) diakses melalui ikon kolom komentar (💬) di pojok kanan
atas topbar. Klik ikon tersebut untuk membuka/menutup panel chat di kanan.

Semua end-point API tetap didukung oleh storage `hotel-mcp` (SQLite) dan agent MCP
yang sama, sekarang dilindungi oleh sesi login.

Run with:
    .venv/bin/hotel-web --port 8850 --db-path ./data/hotel.db
"""

from __future__ import annotations

import argparse
import secrets
import time
from pathlib import Path

import uvicorn
from starlette.applications import Starlette
from starlette.middleware import Middleware
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import HTMLResponse, JSONResponse, RedirectResponse
from starlette.routing import Route

from hotel_mcp.agent import run_agent_turn
from hotel_mcp.db import HotelStorage, parse_iso_date

# ---------------------------------------------------------------------------
# Sesi / auth (sederhana, in-memory + cookie)
# ---------------------------------------------------------------------------
SESSIONS: dict[str, dict] = {}
SESSION_TTL_SEC = 60 * 60 * 8  # 8 jam
ADMIN_USERID = "ADMIN"
ADMIN_PASSWORD = "pps88"

PUBLIC_PATHS = {"/login", "/api/login", "/api/logout", "/favicon.ico"}


class AuthMiddleware(BaseHTTPMiddleware):
    """Melindungi semua rute kecuali halaman login / API login / logout."""

    async def dispatch(self, request: Request, call_next):
        path = request.url.path
        if path in PUBLIC_PATHS or path.startswith("/static/"):
            return await call_next(request)

        sid = request.cookies.get("session_id")
        sess = SESSIONS.get(sid) if sid else None
        now = time.time()
        if not sess or now - sess.get("ts", 0) > SESSION_TTL_SEC:
            if path.startswith("/api/"):
                return JSONResponse(
                    {"error": "not_authenticated", "login_required": True},
                    status_code=401,
                )
            return RedirectResponse("/login", status_code=302)

        sess["ts"] = now
        request.state.user = sess["user"]
        response = await call_next(request)
        return response


def _require_user(request: Request):
    user = getattr(request.state, "user", None)
    if not user:
        return JSONResponse({"error": "not_authenticated"}, status_code=401)
    return None

# ---------------------------------------------------------------------------
# HTML — Halaman Login
# ---------------------------------------------------------------------------
LOGIN_HTML = r"""<!doctype html>
<html lang="id">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Masuk — Power Pro Hotel System</title>
  <style>
    * { box-sizing: border-box; font-family: system-ui, -apple-system, Segoe UI, Roboto, sans-serif; }
    html, body { margin: 0; height: 100%; background: #ffffff; color: #111827; overflow-x: hidden; }
    body { display: flex; align-items: center; justify-content: center; padding: 40px 20px; }

    /* decorative big flower bottom-left (like reference) */
    .flower-big {
      position: fixed; left: 0; bottom: 0; z-index: 0; opacity: 0.9;
      width: min(220px, 35vw); height: auto; max-width: 90vw;
    }
    .flower-big circle.petal { fill: #22d3ee; }
    .flower-big circle.center { fill: #0ea5e9; }

    .card {
      background: #ffffff; border-radius: 16px;
      padding: 40px 36px 32px; width: min(92vw, 470px); box-shadow: 0 24px 48px rgba(0,0,0,.12);
      position: relative; z-index: 10; border: 1px solid #e5e7eb;
    }

    /* header: logo left, title right (same row like reference) */
    .header { display: flex; align-items: center; gap: 16px; margin-bottom: 22px; }
    .logo { width: 56px; height: 56px; border-radius: 50%; background: #0ea5e9;
      flex-shrink: 0; display: grid; place-items: center; }
    .logo circle.petal { fill: #22d3ee; }
    .logo circle.center { fill: #0ea5e9; }
    .brand-title { font-weight: 800; font-size: 20px; letter-spacing: .1px; margin: 0; }

    .copyright { font-size: 10.5px; color: #6b7280; line-height: 1.6; margin-top: 6px; word-wrap: break-word; }
    .registered { font-size: 10.5px; color: #6b7280; margin-top: 10px; }
    .login-title { font-weight: 800; font-size: 19px; text-align: center; margin: 30px 0 24px; letter-spacing: .2px; }

    label { display: block; font-size: 12px; color: #374151; margin-bottom: 7px; font-weight: 700; margin-top: 18px; }
    input { width: 100%; background: #fff; color: #111827; border: 1px solid #cbd5e1; border-radius: 8px;
      padding: 11px 13px; font-size: 14px; text-transform: uppercase; }
    input::placeholder { color: #9ca3af; }
    input[type="password"] { text-transform: none; }
    input:focus { outline: 0; border-color: #0ea5e9; box-shadow: 0 0 0 3px rgba(14,165,230,.12); }

    .btn-row { display: flex; gap: 12px; margin-top: 30px; flex-wrap: wrap; }
    button { border: 1px solid #cbd5e1; border-radius: 8px; padding: 11px 16px; font-size: 13px;
      font-weight: 800; cursor: pointer; background: #fff; color: #111827; flex: 1 1 45%; min-width: 120px; }
    button.login { background: #0ea5e9; border-color: #0ea5e9; color: #fff; }
    button.login:hover { background: #0284c7; }
    button.exit:hover { background: #f1f5f9; }

    .err { color: #dc2626; font-size: 12px; font-weight: 700; text-align: center; margin-top: 14px; display: none; }

    .footer-rest {
      position: fixed; right: 24px; bottom: 24px; z-index: 5;
      font-size: 9px; color: #9ca3af; text-align: right; line-height: 1.5;
      max-width: 38vw; word-wrap: break-word; overflow-wrap: break-word;
    }
    .footer-rest b { color: #111827; }

    /* small screens */
    @media (max-width: 480px) {
      body { padding: 20px 16px; }
      .flower-big { display: none; }
      .card { padding: 32px 24px 26px; width: min(94vw, 400px); border-radius: 14px; }
      .logo { width: 48px; height: 48px; }
      .brand-title { font-size: 18px; }
      .copyright { font-size: 10px; margin-top: 4px; }
      .registered { font-size: 10px; margin-top: 8px; }
      .login-title { font-size: 18px; margin: 24px 0 20px; }
      label { font-size: 11.5px; margin-top: 16px; }
      input { padding: 10px 12px; font-size: 13.5px; }
      .btn-row { flex-direction: column; gap: 10px; margin-top: 26px; }
      button { flex: 1 1 100%; min-width: 0; width: 100%; padding: 11px; }
      .footer-rest { font-size: 8.5px; max-width: 85vw; right: 12px; bottom: 12px; }
    }
  </style>
</head>
<body>

  <!-- big decorative flower bottom-left -->
  <svg class="flower-big" viewBox="0 0 210 210" xmlns="http://www.w3.org/2000/svg">
    <circle class="petal" cx="105" cy="62" r="26" />
    <circle class="petal" cx="105" cy="148" r="26" />
    <circle class="petal" cx="62" cy="105" r="26" />
    <circle class="petal" cx="148" cy="105" r="26" />
    <circle class="center" cx="105" cy="105" r="20" />
  </svg>

  <div class="card">
    <div class="header">
      <svg class="logo" viewBox="0 0 56 56" xmlns="http://www.w3.org/2000/svg">
        <circle class="petal" cx="28" cy="15" r="9" />
        <circle class="petal" cx="28" cy="41" r="9" />
        <circle class="petal" cx="15" cy="28" r="9" />
        <circle class="petal" cx="41" cy="28" r="9" />
        <circle class="center" cx="28" cy="28" r="7" />
      </svg>
      <div class="brand-title">Power Pro Hotel System</div>
    </div>
    <div class="copyright">Copyright by<br>P.T. Infotek Jaya Makmur<br>1999-2026<br>www.powerpro.id<br>demo version</div>
    <div class="registered">Registered to</div>
    <div class="login-title">Login</div>

    <form id="loginForm" novalidate>
      <div><label>User</label><input id="userid" autocapitalize="characters" autocomplete="off" /></div>
      <div><label>Password</label><input id="password" type="password" autocomplete="off" /></div>
      <div class="err" id="loginErr">User ID atau password salah.</div>
      <div class="btn-row">
        <button class="login" type="submit">Login</button>
        <button type="button" class="exit" onclick="location.reload()">Exit</button>
      </div>
    </form>
  </div>

  <div class="footer-rest">
    <b>Power Pro Restaurant System</b><br>
    Copy right &copy; 1999-2026 P.T. Infotek Jaya Makmur. All rights reserved.<br>
    Version 8.5.2304.134<br>
    https://www.powerpro.id
  </div>

  <script>
    (function(){
      var form = document.getElementById("loginForm");
      var err = document.getElementById("loginErr");
      var userid = document.getElementById("userid");

      // auto capslock untuk pengisian user id
      userid.addEventListener("input", function(){
        userid.value = userid.value.toUpperCase();
      });

      form.addEventListener("submit", async function(e){
        e.preventDefault();
        err.style.display = "none";
        try {
          var res = await fetch("/api/login", {
            method: "POST",
            headers: {"Content-Type": "application/json"},
            body: JSON.stringify({userid: userid.value, password: document.getElementById("password").value}),
            credentials: "include",
          });
          var data = await res.json();
          if (!res.ok) {
            err.style.display = "block";
            err.textContent = data.error || "User ID atau password salah.";
            return;
          }
          location.replace("/");
        } catch (ex) {
          err.style.display = "block";
          err.textContent = "Gagal terhubung ke server. Coba lagi.";
          console.error(ex);
        }
      });
    })();
  </script>
</body>
</html>
"""

# ---------------------------------------------------------------------------
# HTML — Dashboard (diproyeksi setelah login)
# ---------------------------------------------------------------------------
# ---------------------------------------------------------------------------
# HTML — Halaman Front Desk (diproyeksi setelah login)
# ---------------------------------------------------------------------------
FRONTDESK_HTML = r"""<!doctype html>
<html lang="id">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Front Desk — Power Pro Hotel System</title>
  <style>
    * { box-sizing: border-box; font-family: system-ui, -apple-system, Segoe UI, Roboto, sans-serif; }
    html, body { margin: 0; background: #f8fafc; color: #111827; overflow-x: hidden; }

    .topbar {
      position: sticky; top: 0; z-index: 60;
      background: #ffffff; border-bottom: 1px solid #e2e8f0;
      height: 56px; display: flex; align-items: center; justify-content: space-between;
      padding: 0 22px; flex-wrap: wrap; gap: 10px;
    }
    .topbar-left { display: flex; align-items: center; gap: 12px; }
    .brand { display: flex; align-items: center; gap: 11px; }
    .logo {
      background: linear-gradient(135deg, #2563eb, #06b6d4); color: #fff;
      font-weight: 800; padding: 6px 11px; border-radius: 8px; font-size: 14px; letter-spacing: .4px;
    }
    .title { font-weight: 700; font-size: 16px; }
    .sub { color: #6b7280; font-size: 12px; }

    .topbar-right { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
    button.nav {
      background: #f1f5f9; border: 1px solid #cbd5e1; color: #111827;
      border-radius: 8px; padding: 7px 14px; cursor: pointer; font-weight: 700; font-size: 12.5px;
    }
    button.nav.active { background: #0ea5e9; border-color: #0ea5e9; color: #fff; }
    button.nav:hover { background: #e2e8f0; }
    button.ai-chat {
      background: #f1f5f9; border: 1px solid #cbd5e1; color: #111827;
      border-radius: 10px; padding: 8px 11px; cursor: pointer; font-weight: 700;
      font-size: 12.5px; display: flex; align-items: center; gap: 8px;
    }
    button.ai-chat.open { border-color: #0ea5e9; color: #0ea5e9; background: #dbeafe; }
    button.ai-chat .ic {
      width: 20px; height: 20px; border-radius: 6px; background: #f1f5f9;
      border: 1px solid #cbd5e1; display: grid; place-items: center; font-size: 15px;
    }
    button.ai-chat.open .ic { background: #0ea5e9; border-color: #0ea5e9; color: #fff; }
    button.logout {
      background: #f1f5f9; border: 1px solid #cbd5e1; color: #111827;
      border-radius: 8px; padding: 7px 14px; cursor: pointer; font-weight: 600; font-size: 12.5px;
    }
    button.logout:hover { background: #e2e8f0; }

    .wrap { max-width: 1400px; margin: 0 auto; padding: 16px 22px 40px; }
    .main-layout { display: grid; grid-template-columns: 1fr; gap: 0; position: relative; }

    .agent-backdrop {
      display: none; position: fixed; inset: 0;
      background: rgba(2, 6, 23, 0.5); backdrop-filter: blur(3px);
      z-index: 55;
    }
    .agent-backdrop.open { display: block; }
    .agent-panel {
      position: fixed; top: 56px; right: 0;
      width: 430px; height: calc(100vh - 56px);
      background: #ffffff; border-left: 1px solid #e2e8f0;
      box-shadow: -12px 0 35px rgba(0,0,0,.15);
      display: flex; flex-direction: column; z-index: 60;
      transform: translateX(100%); transition: transform .28s ease;
    }
    .agent-panel.open { transform: translateX(0); }

    .agent-head {
      padding: 10px 14px; border-bottom: 1px solid #e2e8f0;
      display: flex; justify-content: space-between; align-items: center;
      background: #f8fafc;
    }
    .agent-head .meta strong { font-size: 14px; display: block; }
    .agent-head .meta .sub { font-size: 11px; color: #6b7280; }
    .agent-close { background: transparent; border: 0; color: #6b7280; cursor: pointer; font-size: 17px; padding: 4px; line-height: 1; }
    .agent-close:hover { color: #111827; }

    .agent-chips { display: flex; flex-wrap: wrap; gap: 6px; padding: 8px 12px; border-bottom: 1px solid #e2e8f0; background: #f8fafc; }
    .chip {
      background: #dbeafe; color: #1d4ed8; border: 1px solid #93c5fd;
      border-radius: 999px; padding: 4px 9px; font-size: 11px; cursor: pointer; font-weight: 600;
    }
    .chip:hover { background: #bfdbfe; }

    .agent-msgs { flex: 1; overflow-y: auto; padding: 12px; display: flex; flex-direction: column; gap: 10px; }
    .msg { padding: 10px 12px; border-radius: 10px; font-size: 12.5px; line-height: 1.5; max-width: 97%; white-space: pre-wrap; }
    .msg.user { align-self: flex-end; background: #0ea5e9; color: #fff; border-bottom-right-radius: 3px; }
    .msg.bot { align-self: flex-start; background: #f1f5f9; border: 1px solid #e2e8f0; border-bottom-left-radius: 3px; }
    .trace-row { display: flex; flex-wrap: wrap; gap: 4px; margin-top: 6px; }
    .trace-pill { background: #eff6ff; border: 1px solid #bfdbfe; color: #1d4ed8; font-size: 10.5px; padding: 2px 7px; border-radius: 6px; font-family: monospace; }
    .confirm-box { margin-top: 8px; background: #eff6ff; border: 1px solid #93c5fd; border-radius: 9px; padding: 10px; }
    .agent-input { padding: 10px 12px; border-top: 1px solid #e2e8f0; display: flex; gap: 8px; background: #f8fafc; }
    .agent-input input { flex: 1; background: #fff; color: #111827; border: 1px solid #cbd5e1; border-radius: 8px; padding: 8px 11px; font-size: 13px; }
    .agent-input button { background: #0ea5e9; color: #fff; border: 0; border-radius: 8px; padding: 8px 14px; cursor: pointer; font-weight: 700; font-size: 12.5px; white-space: nowrap; }
    .agent-input button:hover { opacity: .9; }

    .kpis { display: grid; grid-template-columns: repeat(auto-fit, minmax(175px, 1fr)); gap: 10px; margin-bottom: 14px; }
    .kpi { background: #fff; border: 1px solid #e2e8f0; border-radius: 10px; padding: 11px 14px; }
    .kpi-val { font-size: 20px; font-weight: 800; margin-top: 4px; color: #0ea5e9; }

    .tabs { display: flex; flex-wrap: wrap; gap: 6px; border-bottom: 1px solid #e2e8f0; padding-bottom: 10px; margin-bottom: 16px; }
    .tab {
      background: #fff; color: #6b7280; border: 1px solid #e2e8f0;
      border-radius: 8px; padding: 8px 14px; cursor: pointer; font-weight: 600; font-size: 13px;
    }
    .tab.active { background: #0ea5e9; color: #fff; border-color: #0ea5e9; }
    .panel { display: none; }
    .panel.active { display: block; }

    .card { background: #fff; border: 1px solid #e2e8f0; border-radius: 11px; padding: 14px 16px; margin-bottom: 14px; }
    .grid-2 { display: grid; grid-template-columns: repeat(auto-fit, minmax(340px, 1fr)); gap: 14px; }
    .badge {
      display: inline-block; padding: 2px 8px; border-radius: 999px;
      font-size: 11px; font-weight: 700; text-transform: uppercase; letter-spacing: .3px;
    }
    .VC, .clean { background: #064e3b; color: #34d399; }
    .VD, .dirty { background: #78350f; color: #fbbf24; }
    .OC, .confirmed { background: #0c4a6e; color: #38bdf8; }
    .OD { background: #7c2d12; color: #fb923c; }
    .OO, .maintenance, .no_show { background: #7f1d1d; color: #f87171; }

    button {
      background: #0ea5e9; color: #fff; border: 0; border-radius: 7px;
      padding: 6px 11px; cursor: pointer; font-weight: 600; font-size: 12px;
    }
    button:hover { opacity: .9; }
    button.ok { background: #059669; }
    button.warn { background: #b45309; }
    button.danger { background: #b91c1c; }
    button.sec { background: #f1f5f9; border: 1px solid #cbd5e1; color: #111827; }
    button.sm { padding: 4px 8px; font-size: 11.5px; }
    .btn-row { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 8px; }
    label { display: block; font-size: 11.5px; color: #6b7280; margin-bottom: 4px; font-weight: 600; }
    input, select, textarea {
      width: 100%; background: #fff; color: #111827; border: 1px solid #cbd5e1;
      border-radius: 7px; padding: 7px 10px; font-size: 13px;
    }
    .form-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(165px, 1fr)); gap: 10px; }
    table { width: 100%; border-collapse: collapse; font-size: 12.5px; }
    th, td { text-align: left; padding: 9px 8px; border-bottom: 1px solid #e2e8f0; vertical-align: middle; }
    th { color: #6b7280; font-weight: 600; font-size: 11.5px; text-transform: uppercase; }
    .toast {
      position: fixed; right: 18px; bottom: 18px; max-width: 420px; z-index: 99;
      background: #1e293b; border: 1px solid #0ea5e9; color: #f8fafc;
      padding: 11px 15px; border-radius: 10px; font-size: 13px; display: none; box-shadow: 0 10px 25px rgba(0,0,0,.15);
    }
    .toast.err { border-color: #ef4444; background: #fee2e2; color: #991b1b; }

    @media (max-width: 1080px) {
      .agent-panel { width: 100%; }
      .topbar { flex-direction: column; align-items: stretch; gap: 12px; padding: 12px 22px; height: auto; }
      .topbar-left, .topbar-right { width: 100%; justify-content: center; }
    }
  </style>
</head>
<body>
  <div class="topbar">
    <div class="topbar-left">
      <div class="brand">
        <div class="logo">Power Pro</div>
        <div>
          <div class="title">Hotel Front Desk</div>
          <div class="sub">Power Pro Hotel System &#8226; MCP Unified</div>
        </div>
      </div>
    </div>
    <div class="topbar-right">
      <button class="nav" onclick="switchPage('dashboard', this)">Dashboard</button>
      <button class="nav active" onclick="switchPage('frontdesk', this)">Front Desk</button>
      <button class="ai-chat" id="aiChatBtn" title="Buka Asisten AI" onclick="toggleAgentPanel()">
        <span class="ic">&#128172;</span> <span>AI Chat</span>
      </button>
      <button class="logout" onclick="logoutUser()">Keluar</button>
    </div>
  </div>

  <div class="wrap">
    <div id="kpis" class="kpis"></div>

    <div class="main-layout">
      <div>
        <div id="tab-dashboard" class="panel">
          <div class="card">
            <strong>Halaman Dashboard</strong>
            <div class="sub" style="margin-top:6px">Klik tab "Dashboard" di atas untuk melihat ringkasan operasional hotel.</div>
          </div>
        </div>
        <div id="tab-frontdesk" class="panel active">
          <div class="grid-2">
            <div class="card">
              <strong>Check-In / Check-Out Cepat</strong>
              <div class="form-grid" style="margin-top:10px">
                <div><label>Kode Booking</label><input id="fdBooking" placeholder="HTL-1001" /></div>
                <div>
                  <label>Aksi</label>
                  <select id="fdAction">
                    <option value="check_in">Check-In</option>
                    <option value="check_out">Check-Out</option>
                  </select>
                </div>
              </div>
              <div class="btn-row"><button class="ok" onclick="fdProcess()">Proses</button></div>
              <div id="fdResult" style="margin-top:10px" class="sub"></div>
            </div>

            <div class="card">
              <strong>Buat Reservasi Baru</strong>
              <div class="form-grid" style="margin-top:10px">
                <div><label>Nama Tamu</label><input id="fdName" placeholder="Budi Santoso" /></div>
                <div><label>Kamar</label><select id="fdRoom"></select></div>
                <div><label>Check-In</label><input id="fdIn" type="date" /></div>
                <div><label>Check-Out</label><input id="fdOut" type="date" /></div>
              </div>
              <div class="btn-row"><button class="ok" onclick="fdBook()">Simpan Reservasi</button></div>
              <div id="fdBookResult" style="margin-top:10px" class="sub"></div>
            </div>

            <div class="card">
              <strong>Daftar Tamu Aktif</strong>
              <div style="overflow-x:auto;margin-top:10px">
                <table>
                  <thead><tr><th>Kode</th><th>Kamar</th><th>Tamu</th><th>Status</th><th>Aksi</th></tr></thead>
                  <tbody id="fdBookingsBody"></tbody>
                </table>
              </div>
            </div>

            <div class="card">
              <strong>Request Tamu / Housekeeping</strong>
              <div class="form-grid" style="margin-top:10px">
                <div><label>Kamar</label><select id="fdReqRoom"></select></div>
                <div><label>Deskripsi</label><input id="fdReqDesc" placeholder="Extra handuk, AC, dll." /></div>
              </div>
              <div class="btn-row"><button class="ok" onclick="fdRequest()">Kirim Request</button></div>
              <div id="fdReqResult" style="margin-top:10px" class="sub"></div>
            </div>
          </div>
        </div>
      </div>
    </div>
  </div>

  <div class="agent-backdrop" id="agentBackdrop" onclick="toggleAgentPanel()"></div>
  <aside class="agent-panel" id="agentPanel">
    <div class="agent-head">
      <div class="meta">
        <strong>PowerFO AI Agent</strong>
        <div class="sub">Terhubung via MCP (&#8594; hotel-mcp)</div>
      </div>
      <button class="agent-close" onclick="toggleAgentPanel(); return false;">&#215;</button>
    </div>
    <div class="agent-chips">
      <button class="chip" onclick="usePrompt('buatkan 1 reservation atas nama Rifaldi Hidayat untuk 1 malam di kamar deluxe harga kamar 350k sudah include breakfast')">+ Rifaldi 350k + Breakfast</button>
      <button class="chip" onclick="usePrompt('Apa itu Room Blocking?')">Glosarium</button>
      <button class="chip" onclick="usePrompt('Analisis tren occupancy untuk periode yang dipilih.')">Analisis Occ%</button>
      <button class="chip" onclick="usePrompt('Tolong buat tiket bantuan it.')">Buat Tiket IT</button>
    </div>
    <div id="agentMsgs" class="agent-msgs">
      <div class="msg bot">Halo! Saya asisten AI Power Pro Hotel. Ketik perintah apa saja atau pilih chip di atas.</div>
    </div>
    <div class="agent-input">
      <input id="agentInput" placeholder="Contoh: buatkan reservation atas nama Rifaldi..." onkeydown="if(event.key==='Enter'){sendAgent()}" />
      <button onclick="sendAgent()">Kirim</button>
    </div>
  </aside>

  <div id="toast" class="toast"></div>

  <script>
    const rp = (n) => "Rp " + Number(n || 0).toLocaleString("id-ID");

    async function logoutUser() {
      try { await fetch("/api/logout", { method: "POST" }); } catch (e) {}
      document.cookie = "session_id=; Path=/; Expires=Thu, 01 Jan 1970 00:00:00 GMT;";
      location.href = "/login";
    }

    function toast(msg, isErr = false) {
      const el = document.getElementById("toast");
      el.textContent = msg;
      el.className = isErr ? "toast err" : "toast";
      el.style.display = "block";
      clearTimeout(window._tTimer);
      window._tTimer = setTimeout(() => { el.style.display = "none"; }, 4200);
    }

    async function api(url, payload) {
      const opts = payload
        ? { method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(payload) }
        : { method: "GET" };
      const res = await fetch(url, opts);
      if (res.status === 401) { toast("Sesi habis, silakan login lagi.", true); location.href = "/login"; throw new Error("not_authenticated"); }
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || "Permintaan gagal");
      return data;
    }

    const aiChatBtn = document.getElementById("aiChatBtn");
    const agentPanel = document.getElementById("agentPanel");
    const agentBackdrop = document.getElementById("agentBackdrop");

    function toggleAgentPanel() {
      const open = !agentPanel.classList.contains("open");
      agentPanel.classList.toggle("open");
      agentBackdrop.classList.toggle("open");
      aiChatBtn.classList.toggle("open", open);
    }

    function switchPage(page, btn) {
      document.querySelectorAll(".nav").forEach(n => n.classList.remove("active"));
      document.querySelectorAll(".panel").forEach(p => p.classList.remove("active"));
      btn.classList.add("active");
      document.getElementById("tab-" + page).classList.add("active");
    }

    async function loadAll() {
      try {
        const rooms = await api("/api/dashboard");
        const roomOpts = rooms.rooms.map(r => `<option value="${r.room_number}">Kamar ${r.room_number} (${r.room_type})</option>`).join("");
        document.getElementById("fdRoom").innerHTML = roomOpts;
        document.getElementById("fdReqRoom").innerHTML = roomOpts;

        const today = new Date().toISOString().slice(0, 10);
        document.getElementById("fdIn").value = today;
        document.getElementById("fdOut").value = today;

        renderFrontdeskBookings();
      } catch (e) {
        if (e.message !== "not_authenticated") toast(e.message, true);
      }
    }

    function renderFrontdeskBookings() {
      // Will be populated when dashboard data loads
    }

    async function fdProcess() {
      const code = document.getElementById("fdBooking").value;
      const action = document.getElementById("fdAction").value;
      if (!code) return toast("Masukkan kode booking.", true);
      try {
        const res = await api("/api/action", { action, booking_code: code });
        toast(res.message);
        document.getElementById("fdBooking").value = "";
        document.getElementById("fdResult").textContent = "";
        await loadAll();
      } catch (e) { toast(e.message, true); }
    }

    async function fdBook() {
      try {
        const res = await api("/api/bookings", {
          room_number: document.getElementById("fdRoom").value,
          guest_name: document.getElementById("fdName").value,
          check_in: document.getElementById("fdIn").value,
          check_out: document.getElementById("fdOut").value,
          confirm: true,
        });
        toast("Reservasi dibuat: " + res.booking_code);
        document.getElementById("fdName").value = "";
        document.getElementById("fdBookResult").textContent = "";
        await loadAll();
      } catch (e) { toast(e.message, true); }
    }

    async function fdRequest() {
      try {
        await api("/api/requests", {
          room_number: document.getElementById("fdReqRoom").value,
          description: document.getElementById("fdReqDesc").value,
        });
        document.getElementById("fdReqDesc").value = "";
        toast("Request terkirim.");
        await loadAll();
      } catch (e) { toast(e.message, true); }
    }

    function esc(s) { return String(s || "").replace(/[&<>]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;" }[c])); }
    function fmtBot(txt) { return esc(txt).replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>").replace(/`(.+?)`/g, "<code>$1</code>"); }
    function appendAgentMsg(role, text, trace = [], pending = null) {
      const box = document.getElementById("agentMsgs");
      const div = document.createElement("div");
      div.className = "msg " + (role === "user" ? "user" : "bot");
      let html = role === "user" ? esc(text) : fmtBot(text);
      if (trace && trace.length) {
        html += `<div class="trace-row">` + trace.map(t => `<span class="trace-pill">MCP: ${esc(t.tool)}</span>`).join("") + `</div>`;
      }
      div.innerHTML = html;
      box.appendChild(div);
      box.scrollTop = box.scrollHeight;
    }
    function usePrompt(txt) { document.getElementById("agentInput").value = txt; sendAgent(); }
    async function sendAgent() {
      const inp = document.getElementById("agentInput");
      const text = inp.value.trim();
      if (!text) return;
      inp.value = "";
      appendAgentMsg("user", text);
      try {
        const res = await api("/api/agent", { message: text, session_context: {} });
        appendAgentMsg("bot", res.reply, res.trace || []);
      } catch (e) {
        appendAgentMsg("bot", "Error: " + e.message);
        toast(e.message, true);
      }
    }

    loadAll();
  </script>
</body>
</html>"""

# HTML — Halaman Cashiering (PowerFO FO Cashier / Guest Folio)
# ---------------------------------------------------------------------------
CASHIERING_HTML = r"""<!doctype html>
<html lang="id">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Cashiering — Power Pro Hotel System</title>
  <style>
    * { box-sizing: border-box; font-family: system-ui, -apple-system, Segoe UI, Roboto, sans-serif; }
    html, body { margin: 0; background: #f8fafc; color: #111827; overflow-x: hidden; }

    .topbar {
      position: sticky; top: 0; z-index: 60;
      background: #ffffff; border-bottom: 1px solid #e2e8f0;
      height: 56px; display: flex; align-items: center; justify-content: space-between;
      padding: 0 22px; flex-wrap: wrap; gap: 10px;
    }
    .topbar-left { display: flex; align-items: center; gap: 12px; }
    .brand { display: flex; align-items: center; gap: 11px; }
    .logo {
      background: linear-gradient(135deg, #2563eb, #06b6d4); color: #fff;
      font-weight: 800; padding: 6px 11px; border-radius: 8px; font-size: 14px; letter-spacing: .4px;
    }
    .title { font-weight: 700; font-size: 16px; }
    .sub { color: #6b7280; font-size: 12px; }

    .topbar-right { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
    button.nav {
      background: #f1f5f9; border: 1px solid #cbd5e1; color: #111827;
      border-radius: 8px; padding: 7px 14px; cursor: pointer; font-weight: 700; font-size: 12.5px;
    }
    button.nav.active { background: #0ea5e9; border-color: #0ea5e9; color: #fff; }
    button.nav:hover { background: #e2e8f0; }
    button.ai-chat {
      background: #f1f5f9; border: 1px solid #cbd5e1; color: #111827;
      border-radius: 10px; padding: 8px 11px; cursor: pointer; font-weight: 700;
      font-size: 12.5px; display: flex; align-items: center; gap: 8px;
    }
    button.ai-chat.open { border-color: #0ea5e9; color: #0ea5e9; background: #dbeafe; }
    button.ai-chat .ic {
      width: 20px; height: 20px; border-radius: 6px; background: #f1f5f9;
      border: 1px solid #cbd5e1; display: grid; place-items: center; font-size: 15px;
    }
    button.ai-chat.open .ic { background: #0ea5e9; border-color: #0ea5e9; color: #fff; }
    button.logout {
      background: #f1f5f9; border: 1px solid #cbd5e1; color: #111827;
      border-radius: 8px; padding: 7px 14px; cursor: pointer; font-weight: 600; font-size: 12.5px;
    }
    button.logout:hover { background: #e2e8f0; }

    .wrap { max-width: 1400px; margin: 0 auto; padding: 16px 22px 40px; }

    .kpis { display: grid; grid-template-columns: repeat(auto-fit, minmax(175px, 1fr)); gap: 10px; margin-bottom: 14px; }
    .kpi { background: #fff; border: 1px solid #e2e8f0; border-radius: 10px; padding: 11px 14px; }
    .kpi-val { font-size: 20px; font-weight: 800; margin-top: 4px; color: #0ea5e9; }

    .card { background: #fff; border: 1px solid #e2e8f0; border-radius: 11px; padding: 14px 16px; margin-bottom: 14px; }
    .badge {
      display: inline-block; padding: 2px 8px; border-radius: 999px;
      font-size: 11px; font-weight: 700; text-transform: uppercase; letter-spacing: .3px;
    }
    .paid { background: #064e3b; color: #34d399; }
    .partial { background: #78350f; color: #fbbf24; }
    .unpaid { background: #7f1d1d; color: #f87171; }
    .overpaid { background: #0c4a6e; color: #38bdf8; }

    button {
      background: #0ea5e9; color: #fff; border: 0; border-radius: 7px;
      padding: 6px 11px; cursor: pointer; font-weight: 600; font-size: 12px;
    }
    button:hover { opacity: .9; }
    button.ok { background: #059669; }
    button.warn { background: #b45309; }
    button.danger { background: #b91c1c; }
    button.sec { background: #f1f5f9; border: 1px solid #cbd5e1; color: #111827; }
    button.sm { padding: 4px 8px; font-size: 11.5px; }
    .btn-row { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 8px; }
    label { display: block; font-size: 11.5px; color: #6b7280; margin-bottom: 4px; font-weight: 600; }
    input, select, textarea {
      width: 100%; background: #fff; color: #111827; border: 1px solid #cbd5e1;
      border-radius: 7px; padding: 7px 10px; font-size: 13px;
    }
    .form-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(165px, 1fr)); gap: 10px; }
    table { width: 100%; border-collapse: collapse; font-size: 12.5px; }
    th, td { text-align: left; padding: 9px 8px; border-bottom: 1px solid #e2e8f0; vertical-align: middle; }
    th { color: #6b7280; font-weight: 600; font-size: 11.5px; text-transform: uppercase; }
    .toast {
      position: fixed; right: 18px; bottom: 18px; max-width: 420px; z-index: 99;
      background: #1e293b; border: 1px solid #0ea5e9; color: #f8fafc;
      padding: 11px 15px; border-radius: 10px; font-size: 13px; display: none; box-shadow: 0 10px 25px rgba(0,0,0,.15);
    }
    .toast.err { border-color: #ef4444; background: #fee2e2; color: #991b1b; }

    .agent-backdrop {
      display: none; position: fixed; inset: 0;
      background: rgba(2, 6, 23, 0.5); backdrop-filter: blur(3px);
      z-index: 55;
    }
    .agent-backdrop.open { display: block; }
    .agent-panel {
      position: fixed; top: 56px; right: 0;
      width: 430px; height: calc(100vh - 56px);
      background: #ffffff; border-left: 1px solid #e2e8f0;
      box-shadow: -12px 0 35px rgba(0,0,0,.15);
      display: flex; flex-direction: column; z-index: 60;
      transform: translateX(100%); transition: transform .28s ease;
    }
    .agent-panel.open { transform: translateX(0); }

    .agent-head {
      padding: 10px 14px; border-bottom: 1px solid #e2e8f0;
      display: flex; justify-content: space-between; align-items: center;
      background: #f8fafc;
    }
    .agent-head .meta strong { font-size: 14px; display: block; }
    .agent-head .meta .sub { font-size: 11px; color: #6b7280; }
    .agent-close { background: transparent; border: 0; color: #6b7280; cursor: pointer; font-size: 17px; padding: 4px; line-height: 1; }
    .agent-close:hover { color: #111827; }

    .agent-chips { display: flex; flex-wrap: wrap; gap: 6px; padding: 8px 12px; border-bottom: 1px solid #e2e8f0; background: #f8fafc; }
    .chip {
      background: #dbeafe; color: #1d4ed8; border: 1px solid #93c5fd;
      border-radius: 999px; padding: 4px 9px; font-size: 11px; cursor: pointer; font-weight: 600;
    }
    .chip:hover { background: #bfdbfe; }

    .agent-msgs { flex: 1; overflow-y: auto; padding: 12px; display: flex; flex-direction: column; gap: 10px; }
    .msg { padding: 10px 12px; border-radius: 10px; font-size: 12.5px; line-height: 1.5; max-width: 97%; white-space: pre-wrap; }
    .msg.user { align-self: flex-end; background: #0ea5e9; color: #fff; border-bottom-right-radius: 3px; }
    .msg.bot { align-self: flex-start; background: #f1f5f9; border: 1px solid #e2e8f0; border-bottom-left-radius: 3px; }

    .agent-input { padding: 10px 12px; border-top: 1px solid #e2e8f0; display: flex; gap: 8px; background: #f8fafc; }
    .agent-input input { flex: 1; background: #fff; color: #111827; border: 1px solid #cbd5e1; border-radius: 8px; padding: 8px 11px; font-size: 13px; }
    .agent-input button { background: #0ea5e9; color: #fff; border: 0; border-radius: 8px; padding: 8px 14px; cursor: pointer; font-weight: 700; font-size: 12.5px; white-space: nowrap; }
    .agent-input button:hover { opacity: .9; }

    @media (max-width: 1080px) {
      .agent-panel { width: 100%; }
      .topbar { flex-direction: column; align-items: stretch; gap: 12px; padding: 12px 22px; height: auto; }
      .topbar-left, .topbar-right { width: 100%; justify-content: center; }
    }
  </style>
</head>
<body>
  <div class="topbar">
    <div class="topbar-left">
      <div class="brand">
        <div class="logo">Power Pro</div>
        <div>
          <div class="title">FO Cashiering</div>
          <div class="sub">Power Pro Hotel System &#8226; Guest Folio &amp; Payments</div>
        </div>
      </div>
    </div>
    <div class="topbar-right">
      <button class="nav" onclick="switchPage('cashiering', this)">Cashiering</button>
      <button class="nav" onclick="switchPage('dashboard', this)">Dashboard</button>
      <button class="nav" onclick="switchPage('frontdesk', this)">Front Desk</button>
      <button class="ai-chat" id="aiChatBtn" title="Buka Asisten AI" onclick="toggleAgentPanel()">
        <span class="ic">&#128172;</span> <span>AI Chat</span>
      </button>
      <button class="logout" onclick="logoutUser()">Keluar</button>
    </div>
  </div>

  <div class="wrap">
    <div id="kpis" class="kpis"></div>

    <div class="card">
      <strong>Pilih Booking untuk Buka Guest Folio</strong>
      <div style="display:flex;gap:12px;align-items:end;flex-wrap:wrap;margin-top:10px">
        <div style="min-width:280px;flex:1">
          <select id="folioSelect" onchange="loadFolio()"></select>
        </div>
        <button class="sec" onclick="window.print()">Cetak Folio</button>
      </div>
    </div>

    <div id="folioContent" class="card"></div>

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
      <div class="btn-row"><button class="ok" onclick="postCharge()">Tambah Charge</button></div>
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
        <div><label>Nominal (Rp)</label><input id="payAmount" type="number" min="1000" value="0" /></div>
      </div>
      <div style="margin-top:10px"><label>Catatan</label><input id="payNote" placeholder="DP / Pelunasan Check-Out" /></div>
      <div class="btn-row"><button onclick="postPayment()">Catat Pembayaran</button></div>
    </div>
  </div>

  <div class="agent-backdrop" id="agentBackdrop" onclick="toggleAgentPanel()"></div>
  <aside class="agent-panel" id="agentPanel">
    <div class="agent-head">
      <div class="meta">
        <strong>PowerFO AI Agent</strong>
        <div class="sub">Terhubung via MCP (&#8594; hotel-mcp)</div>
      </div>
      <button class="agent-close" onclick="toggleAgentPanel(); return false;">&#215;</button>
    </div>
    <div class="agent-chips">
      <button class="chip" onclick="usePrompt('Analisis tren occupancy untuk periode yang dipilih.')">Analisis Occ%</button>
      <button class="chip" onclick="usePrompt('Apa itu Room Blocking?')">Glosarium</button>
      <button class="chip" onclick="usePrompt('Tolong buat tiket bantuan it.')">Buat Tiket IT</button>
    </div>
    <div id="agentMsgs" class="agent-msgs">
      <div class="msg bot">Halo! Saya asisten AI Power Pro Hotel. Ketik perintah apa saja atau pilih chip di atas.</div>
    </div>
    <div class="agent-input">
      <input id="agentInput" placeholder="Contoh: buatkan reservation atas nama Rifaldi..." onkeydown="if(event.key==='Enter'){sendAgent()}" />
      <button onclick="sendAgent()">Kirim</button>
    </div>
  </aside>

  <div id="toast" class="toast"></div>

  <script>
    const rp = (n) => "Rp " + Number(n || 0).toLocaleString("id-ID");

    async function logoutUser() {
      try { await fetch("/api/logout", { method: "POST" }); } catch (e) {}
      document.cookie = "session_id=; Path=/; Expires=Thu, 01 Jan 1970 00:00:00 GMT;";
      location.href = "/login";
    }

    function toast(msg, isErr = false) {
      const el = document.getElementById("toast");
      el.textContent = msg;
      el.className = isErr ? "toast err" : "toast";
      el.style.display = "block";
      clearTimeout(window._tTimer);
      window._tTimer = setTimeout(() => { el.style.display = "none"; }, 4200);
    }

    async function api(url, payload) {
      const opts = payload
        ? { method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(payload) }
        : { method: "GET" };
      const res = await fetch(url, opts);
      if (res.status === 401) { toast("Sesi habis, silakan login lagi.", true); location.href = "/login"; throw new Error("not_authenticated"); }
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || "Permintaan gagal");
      return data;
    }

    const aiChatBtn = document.getElementById("aiChatBtn");
    const agentPanel = document.getElementById("agentPanel");
    const agentBackdrop = document.getElementById("agentBackdrop");

    function toggleAgentPanel() {
      const open = !agentPanel.classList.contains("open");
      agentPanel.classList.toggle("open");
      agentBackdrop.classList.toggle("open");
      aiChatBtn.classList.toggle("open", open);
    }

    function switchPage(page, btn) {
      document.querySelectorAll(".nav").forEach(n => n.classList.remove("active"));
      btn.classList.add("active");
      if (page === "dashboard") location.href = "/dashboard";
      if (page === "frontdesk") location.href = "/frontdesk";
    }

    async function loadAll() {
      try {
        const st = await api("/api/powerfo");
        renderKPIs(st);
        renderFolioSelect(st.bookings);
      } catch (e) {
        if (e.message !== "not_authenticated") toast(e.message, true);
      }
    }

    function renderKPIs(s) {
      const m = s.summary_metrics;
      document.getElementById("kpis").innerHTML = `
        <div class="kpi"><div class="sub">Occupancy Hari Ini</div><div class="kpi-val">${m.occupied_rooms}/${m.total_rooms} (${m.occupancy_pct}%)</div></div>
        <div class="kpi"><div class="sub">Est. ADR</div><div class="kpi-val">${rp(m.adr)}</div></div>
        <div class="kpi"><div class="sub">Est. RevPAR</div><div class="kpi-val">${rp(m.revpar)}</div></div>
        <div class="kpi"><div class="sub">Arrivals / Departures</div><div class="kpi-val" style="color:#059669">${m.arrivals} In / ${m.departures} Out</div></div>
      `;
    }

    function renderFolioSelect(bookings) {
      const sel = document.getElementById("folioSelect");
      sel.innerHTML = bookings.length
        ? bookings.map(b => `<option value="${b.booking_code}">${b.booking_code} &#8212; ${b.guest_name} (Kamar ${b.room_number}, ${b.status})</option>`).join("")
        : `<option value="">Belum ada booking</option>`;
    }

    async function loadFolio() {
      const code = document.getElementById("folioSelect").value;
      if (!code) {
        document.getElementById("folioContent").innerHTML = `<div class="card sub">Belum ada booking untuk dibuka folio-nya.</div>`;
        return;
      }
      try {
        const inv = await api("/api/invoice/" + encodeURIComponent(code));
        renderFolio(inv);
      } catch (e) { toast(e.message, true); }
    }

    function renderFolio(inv) {
      const chargesRows = inv.charges.length
        ? inv.charges.map(c => `<tr><td>${c.category}</td><td>${c.description}</td><td>${c.quantity}</td><td>${rp(c.subtotal)}</td></tr>`).join("")
        : `<tr><td colspan="4" class="sub">Belum ada extra charge.</td></tr>`;
      const payRows = inv.payments.length
        ? inv.payments.map(p => `<tr><td>${p.method.toUpperCase()}</td><td>${rp(p.amount)}</td><td>${p.note || "-"}<td class="sub">${p.paid_at.slice(0,16)}</td></tr>`).join("")
        : `<tr><td colspan="4" class="sub">Belum ada pembayaran.</td></tr>`;

      document.getElementById("folioContent").innerHTML = `
        <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:12px">
          <strong>Guest Folio &#8212; ${inv.booking_code}</strong>
          <span class="badge ${inv.payment_status}">${inv.payment_status}</span>
        </div>
        <div class="sub" style="margin:6px 0 12px">${inv.guest_name} &#8226; Kamar ${inv.room_number} (${inv.room_type}) &#8226; ${inv.check_in} s/d ${inv.check_out} (${inv.nights} malam)</div>
        <table>
          <tr><td>Subtotal Kamar</td><td style="text-align:right"><strong>${rp(inv.room_subtotal)}</strong></td></tr>
          <tr><td>Subtotal Extra Charges</td><td style="text-align:right">${rp(inv.charges_subtotal)}</td></tr>
          <tr><td>PPN (${Math.round(inv.tax_rate * 100)}%)</td><td style="text-align:right">${rp(inv.tax_amount)}</td></tr>
          <tr><td><strong>Grand Total</strong></td><td style="text-align:right"><strong style="color:#0ea5e9">${rp(inv.grand_total)}</strong></td></tr>
          <tr><td>Sudah Dibayar</td><td style="text-align:right;color:#059669">${rp(inv.paid_total)}</td></tr>
          <tr><td><strong>Sisa Tagihan</strong></td><td style="text-align:right"><strong style="color:#78350f">${rp(inv.balance_due)}</strong></td></tr>
        </table>
        <h4 style="margin:14px 0 6px">Extra Charges</h4>
        <table><thead><tr><th>Kategori</th><th>Deskripsi</th><th>Qty</th><th>Subtotal</th></tr></thead><tbody>${chargesRows}</tbody></table>
        <h4 style="margin:14px 0 6px">Riwayat Pembayaran</h4>
        <table><thead><tr><th>Metode</th><th>Nominal</th><th>Catatan</th><th>Waktu</th></tr></thead><tbody>${payRows}</tbody></table>
      `;
    }

    async function postCharge() {
      const code = document.getElementById("folioSelect").value;
      if (!code) return toast("Pilih booking terlebih dahulu.", true);
      try {
        await api("/api/charges", {
          booking_code: code,
          category: document.getElementById("chCat").value,
          description: document.getElementById("chDesc").value,
          quantity: Number(document.getElementById("chQty").value || 1),
          unit_price: Number(document.getElementById("chPrice").value || 0),
        });
        toast("Extra charge ditambahkan ke " + code);
        document.getElementById("chDesc").value = "";
        await loadFolio();
      } catch (e) { toast(e.message, true); }
    }

    async function postPayment() {
      const code = document.getElementById("folioSelect").value;
      if (!code) return toast("Pilih booking terlebih dahulu.", true);
      try {
        await api("/api/payments", {
          booking_code: code,
          method: document.getElementById("payMethod").value,
          amount: Number(document.getElementById("payAmount").value || 0),
          note: document.getElementById("payNote").value,
        });
        toast("Pembayaran dicatat untuk " + code);
        document.getElementById("payAmount").value = "";
        document.getElementById("payNote").value = "";
        await loadFolio();
      } catch (e) { toast(e.message, true); }
    }

    // ---------- AI chat ----------
    function esc(s) { return String(s || "").replace(/[&<>]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;" }[c])); }
    function fmtBot(txt) { return esc(txt).replace(/\\*\\*(.+?)\\*\\*/g, "<strong>$1</strong>").replace(/`(.+?)`/g, "<code>$1</code>"); }
    function appendAgentMsg(role, text, trace = []) {
      const box = document.getElementById("agentMsgs");
      const div = document.createElement("div");
      div.className = "msg " + (role === "user" ? "user" : "bot");
      let html = role === "user" ? esc(text) : fmtBot(text);
      if (trace && trace.length) {
        html += `<div style="display:flex;flex-wrap:wrap;gap:4px;margin-top:6px">` + trace.map(t => `<span style="background:#eff6ff;border:1px solid #bfdbfe;color:#1d4ed8;font-size:10.5px;padding:2px 7px;border-radius:6px;font-family:monospace">MCP: ${esc(t.tool)}</span>`).join("") + `</div>`;
      }
      div.innerHTML = html;
      box.appendChild(div);
      box.scrollTop = box.scrollHeight;
    }
    function usePrompt(txt) { document.getElementById("agentInput").value = txt; sendAgent(); }
    async function sendAgent() {
      const inp = document.getElementById("agentInput");
      const text = inp.value.trim();
      if (!text) return;
      inp.value = "";
      appendAgentMsg("user", text);
      try {
        const res = await api("/api/agent", { message: text, session_context: {} });
        appendAgentMsg("bot", res.reply, res.trace || []);
      } catch (e) {
        appendAgentMsg("bot", "Error: " + e.message);
        toast(e.message, true);
      }
    }

    loadAll();
  </script>
</body>
</html>"""

DASHBOARD_HTML = r"""<!doctype html>
<html lang="id">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Dashboard &mdash; Power Pro Hotel System</title>
  <style>
    * { box-sizing: border-box; font-family: system-ui, -apple-system, Segoe UI, Roboto, sans-serif; }
    html, body { margin: 0; background: #f8fafc; color: #111827; overflow-x: hidden; }

    .topbar {
      position: sticky; top: 0; z-index: 60;
      background: #ffffff; border-bottom: 1px solid #e2e8f0;
      height: 56px; display: flex; align-items: center; justify-content: space-between;
      padding: 0 22px; flex-wrap: wrap; gap: 10px;
    }
    .topbar-left { display: flex; align-items: center; gap: 12px; }
    .brand { display: flex; align-items: center; gap: 11px; }
    .logo {
      background: linear-gradient(135deg, #2563eb, #06b6d4); color: #fff;
      font-weight: 800; padding: 6px 11px; border-radius: 8px; font-size: 14px; letter-spacing: .4px;
    }
    .title { font-weight: 700; font-size: 16px; }
    .sub { color: #6b7280; font-size: 12px; }

    .topbar-right { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
    button.nav {
      background: #f1f5f9; border: 1px solid #cbd5e1; color: #111827;
      border-radius: 8px; padding: 7px 14px; cursor: pointer; font-weight: 700; font-size: 12.5px;
    }
    button.nav.active { background: #0ea5e9; border-color: #0ea5e9; color: #fff; }
    button.nav:hover { background: #e2e8f0; }
    button.ai-chat {
      background: #f1f5f9; border: 1px solid #cbd5e1; color: #111827;
      border-radius: 10px; padding: 8px 11px; cursor: pointer; font-weight: 700;
      font-size: 12.5px; display: flex; align-items: center; gap: 8px;
    }
    button.ai-chat.open { border-color: #0ea5e9; color: #0ea5e9; background: #dbeafe; }
    button.ai-chat .ic {
      width: 20px; height: 20px; border-radius: 6px; background: #f1f5f9;
      border: 1px solid #cbd5e1; display: grid; place-items: center; font-size: 15px;
    }
    button.ai-chat.open .ic { background: #0ea5e9; border-color: #0ea5e9; color: #fff; }
    button.logout {
      background: #f1f5f9; border: 1px solid #cbd5e1; color: #111827;
      border-radius: 8px; padding: 7px 14px; cursor: pointer; font-weight: 600; font-size: 12.5px;
    }
    button.logout:hover { background: #e2e8f0; }

    .wrap { max-width: 1400px; margin: 0 auto; padding: 16px 22px 40px; }
    .main-layout { display: grid; grid-template-columns: 1fr; gap: 0; position: relative; }

    .agent-backdrop {
      display: none; position: fixed; inset: 0;
      background: rgba(2, 6, 23, 0.5); backdrop-filter: blur(3px);
      z-index: 55;
    }
    .agent-backdrop.open { display: block; }
    .agent-panel {
      position: fixed; top: 56px; right: 0;
      width: 430px; height: calc(100vh - 56px);
      background: #ffffff; border-left: 1px solid #e2e8f0;
      box-shadow: -12px 0 35px rgba(0,0,0,.15);
      display: flex; flex-direction: column; z-index: 60;
      transform: translateX(100%); transition: transform .28s ease;
    }
    .agent-panel.open { transform: translateX(0); }

    .agent-head {
      padding: 10px 14px; border-bottom: 1px solid #e2e8f0;
      display: flex; justify-content: space-between; align-items: center;
      background: #f8fafc;
    }
    .agent-head .meta strong { font-size: 14px; display: block; }
    .agent-head .meta .sub { font-size: 11px; color: #6b7280; }
    .agent-close { background: transparent; border: 0; color: #6b7280; cursor: pointer; font-size: 17px; padding: 4px; line-height: 1; }
    .agent-close:hover { color: #111827; }

    .agent-chips { display: flex; flex-wrap: wrap; gap: 6px; padding: 8px 12px; border-bottom: 1px solid #e2e8f0; background: #f8fafc; }
    .chip {
      background: #dbeafe; color: #1d4ed8; border: 1px solid #93c5fd;
      border-radius: 999px; padding: 4px 9px; font-size: 11px; cursor: pointer; font-weight: 600;
    }
    .chip:hover { background: #bfdbfe; }

    .agent-msgs { flex: 1; overflow-y: auto; padding: 12px; display: flex; flex-direction: column; gap: 10px; }
    .msg { padding: 10px 12px; border-radius: 10px; font-size: 12.5px; line-height: 1.5; max-width: 97%; white-space: pre-wrap; }
    .msg.user { align-self: flex-end; background: #0ea5e9; color: #fff; border-bottom-right-radius: 3px; }
    .msg.bot { align-self: flex-start; background: #f1f5f9; border: 1px solid #e2e8f0; border-bottom-left-radius: 3px; }
    .trace-row { display: flex; flex-wrap: wrap; gap: 4px; margin-top: 6px; }
    .trace-pill { background: #eff6ff; border: 1px solid #bfdbfe; color: #1d4ed8; font-size: 10.5px; padding: 2px 7px; border-radius: 6px; font-family: monospace; }
    .confirm-box { margin-top: 8px; background: #eff6ff; border: 1px solid #93c5fd; border-radius: 9px; padding: 10px; }
    .agent-input { padding: 10px 12px; border-top: 1px solid #e2e8f0; display: flex; gap: 8px; background: #f8fafc; }
    .agent-input input { flex: 1; background: #fff; color: #111827; border: 1px solid #cbd5e1; border-radius: 8px; padding: 8px 11px; font-size: 13px; }
    .agent-input button { background: #0ea5e9; color: #fff; border: 0; border-radius: 8px; padding: 8px 14px; cursor: pointer; font-weight: 700; font-size: 12.5px; white-space: nowrap; }
    .agent-input button:hover { opacity: .9; }

    .kpis { display: grid; grid-template-columns: repeat(auto-fit, minmax(175px, 1fr)); gap: 10px; margin-bottom: 14px; }
    .kpi { background: #fff; border: 1px solid #e2e8f0; border-radius: 10px; padding: 11px 14px; }
    .kpi-val { font-size: 20px; font-weight: 800; margin-top: 4px; color: #0ea5e9; }

    .tabs { display: flex; flex-wrap: wrap; gap: 6px; border-bottom: 1px solid #e2e8f0; padding-bottom: 10px; margin-bottom: 16px; }
    .tab {
      background: #fff; color: #6b7280; border: 1px solid #e2e8f0;
      border-radius: 8px; padding: 8px 14px; cursor: pointer; font-weight: 600; font-size: 13px;
    }
    .tab.active { background: #0ea5e9; color: #fff; border-color: #0ea5e9; }
    .panel { display: none; }
    .panel.active { display: block; }

    .card { background: #fff; border: 1px solid #e2e8f0; border-radius: 11px; padding: 14px 16px; margin-bottom: 14px; }
    .grid-2 { display: grid; grid-template-columns: repeat(auto-fit, minmax(340px, 1fr)); gap: 14px; }
    .rooms-rack { display: grid; grid-template-columns: repeat(auto-fit, minmax(240px, 1fr)); gap: 12px; margin-bottom: 16px; }
    .room-card {
      background: #fff; border: 1px solid #e2e8f0; border-radius: 10px; padding: 12px 14px;
      border-left: 4px solid #e2e8f0;
    }
    .badge {
      display: inline-block; padding: 2px 8px; border-radius: 999px;
      font-size: 11px; font-weight: 700; text-transform: uppercase; letter-spacing: .3px;
    }
    .VC, .clean { background: #064e3b; color: #34d399; }
    .VD, .dirty { background: #78350f; color: #fbbf24; }
    .OC, .confirmed { background: #0c4a6e; color: #38bdf8; }
    .OD { background: #7c2d12; color: #fb923c; }
    .OO, .maintenance, .no_show { background: #7f1d1d; color: #f87171; }

    button {
      background: #0ea5e9; color: #fff; border: 0; border-radius: 7px;
      padding: 6px 11px; cursor: pointer; font-weight: 600; font-size: 12px;
    }
    button:hover { opacity: .9; }
    button.ok { background: #059669; }
    button.warn { background: #b45309; }
    button.danger { background: #b91c1c; }
    button.sec { background: #f1f5f9; border: 1px solid #cbd5e1; color: #111827; }
    button.sm { padding: 4px 8px; font-size: 11.5px; }
    .btn-row { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 8px; }
    label { display: block; font-size: 11.5px; color: #6b7280; margin-bottom: 4px; font-weight: 600; }
    input, select, textarea {
      width: 100%; background: #fff; color: #111827; border: 1px solid #cbd5e1;
      border-radius: 7px; padding: 7px 10px; font-size: 13px;
    }
    .form-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(165px, 1fr)); gap: 10px; }
    table { width: 100%; border-collapse: collapse; font-size: 12.5px; }
    th, td { text-align: left; padding: 9px 8px; border-bottom: 1px solid #e2e8f0; vertical-align: middle; }
    th { color: #6b7280; font-weight: 600; font-size: 11.5px; text-transform: uppercase; }
    .tape-table th, .tape-table td { border: 1px solid #e2e8f0; text-align: center; padding: 6px 4px; font-size: 11.5px; }
    .tape-booked { background: #dbeafe; color: #1d4ed8; font-weight: 600; border-radius: 4px; padding: 3px 4px; }
    .tape-in { background: #d1fae5; color: #065f46; font-weight: 600; border-radius: 4px; padding: 3px 4px; }
    .toast {
      position: fixed; right: 18px; bottom: 18px; max-width: 420px; z-index: 99;
      background: #1e293b; border: 1px solid #0ea5e9; color: #f8fafc;
      padding: 11px 15px; border-radius: 10px; font-size: 13px; display: none; box-shadow: 0 10px 25px rgba(0,0,0,.15);
    }
    .toast.err { border-color: #ef4444; background: #fee2e2; color: #991b1b; }

    @media (max-width: 1080px) {
      .agent-panel { width: 100%; }
      .topbar { flex-direction: column; align-items: stretch; gap: 12px; padding: 12px 22px; height: auto; }
      .topbar-left, .topbar-right { width: 100%; justify-content: center; }
    }
    @media print { .topbar .btn-row, .tabs, .no-print, .agent-panel, .agent-backdrop { display: none !important; } }
  </style>
</head>
<body>
  <div class="topbar">
    <div class="topbar-left">
      <div class="brand">
        <div class="logo">Power Pro</div>
        <div>
          <div class="title">Hotel Dashboard</div>
          <div class="sub">Power Pro Hotel System &#8226; MCP Unified</div>
        </div>
      </div>
    </div>
    <div class="topbar-right">
      <button class="nav active" id="navDashboard" onclick="switchPage('dashboard', this)">Dashboard</button>
      <button class="nav" id="navFrontdesk" onclick="switchPage('frontdesk', this)">Front Desk</button>
      <button class="ai-chat" id="aiChatBtn" title="Buka Asisten AI" onclick="toggleAgentPanel()">
        <span class="ic">&#128172;</span> <span>AI Chat</span>
      </button>
      <button class="logout" onclick="logoutUser()">Keluar</button>
    </div>
  </div>

  <div class="wrap">
    <div id="kpis" class="kpis"></div>

    <div class="main-layout">
      <div>
        <div id="tab-dashboard" class="panel active">
          <div id="dashboardContent" style="margin-bottom:20px"></div>
        </div>
        <div id="tab-frontdesk" class="panel">
          <div class="card">
            <strong>Halaman Front Desk</strong>
            <div class="sub" style="margin-top:6px">Klik tab "Front Desk" di atas untuk mengakses fitur check-in, check-out, dan reservasi cepat.</div>
          </div>
        </div>
      </div>
    </div>
  </div>

  <div class="agent-backdrop" id="agentBackdrop" onclick="toggleAgentPanel()"></div>
  <aside class="agent-panel" id="agentPanel">
    <div class="agent-head">
      <div class="meta">
        <strong>PowerFO AI Agent</strong>
        <div class="sub">Terhubung via MCP (&#8594; hotel-mcp)</div>
      </div>
      <button class="agent-close" onclick="toggleAgentPanel(); return false;">&#215;</button>
    </div>
    <div class="agent-chips">
      <button class="chip" onclick="usePrompt('buatkan 1 reservation atas nama Rifaldi Hidayat untuk 1 malam di kamar deluxe harga kamar 350k sudah include breakfast')">+ Rifaldi 350k + Breakfast</button>
      <button class="chip" onclick="usePrompt('Apa itu Room Blocking?')">Glosarium</button>
      <button class="chip" onclick="usePrompt('Analisis tren occupancy untuk periode yang dipilih.')">Analisis Occ%</button>
      <button class="chip" onclick="usePrompt('Tolong buat tiket bantuan it.')">Buat Tiket IT</button>
    </div>
    <div id="agentMsgs" class="agent-msgs">
      <div class="msg bot">Halo! Saya asisten AI Power Pro Hotel. Ketik perintah apa saja atau pilih chip di atas.</div>
    </div>
    <div class="agent-input">
      <input id="agentInput" placeholder="Contoh: buatkan reservation atas nama Rifaldi..." onkeydown="if(event.key==='Enter'){sendAgent()}" />
      <button onclick="sendAgent()">Kirim</button>
    </div>
  </aside>

  <div id="toast" class="toast"></div>

  <script>

    let STATE = null;
    let PENDING_ACTION = null;
    let AGENT_CONTEXT = {};
    const rp = (n) => "Rp " + Number(n || 0).toLocaleString("id-ID");

    // ---------- auth helpers ----------
    async function logoutUser() {
      try { await fetch("/api/logout", { method: "POST" }); } catch (e) {}
      document.cookie = "session_id=; Path=/; Expires=Thu, 01 Jan 1970 00:00:00 GMT;";
      location.href = "/login";
    }

    function toast(msg, isErr = false) {
      const el = document.getElementById("toast");
      el.textContent = msg;
      el.className = isErr ? "toast err" : "toast";
      el.style.display = "block";
      clearTimeout(window._tTimer);
      window._tTimer = setTimeout(() => { el.style.display = "none"; }, 4200);
    }

    async function api(url, payload) {
      const opts = payload
        ? { method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(payload) }
        : { method: "GET" };
      const res = await fetch(url, opts);
      if (res.status === 401) { toast("Sesi habis, silakan login lagi.", true); location.href = "/login"; throw new Error("not_authenticated"); }
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || "Permintaan gagal");
      return data;
    }

    function addDays(iso, days) {
      const d = new Date(iso + "T00:00:00");
      d.setDate(d.getDate() + days);
      return d.toISOString().slice(0, 10);
    }

    // ---------- AI chat panel toggle ----------
    const aiChatBtn = document.getElementById("aiChatBtn");
    const agentPanel = document.getElementById("agentPanel");
    const agentBackdrop = document.getElementById("agentBackdrop");

    function toggleAgentPanel() {
      const open = !agentPanel.classList.contains("open");
      agentPanel.classList.toggle("open");
      agentBackdrop.classList.toggle("open");
      aiChatBtn.classList.toggle("open", open);
      if (!open) {
        // klik di luar panel (backdrop) menutup
      }
    }

    // ---------- dashboard ----------
    function switchTab(name, btn) {
      document.querySelectorAll(".tab").forEach(t => t.classList.remove("active"));
      document.querySelectorAll(".panel").forEach(p => p.classList.remove("active"));
      btn.classList.add("active");
      document.getElementById("tab-" + name).classList.add("active");
    }

    async function loadAll() {
      try {
        STATE = await api("/api/powerfo");
        renderAll();
      } catch (e) {
        if (e.message !== "not_authenticated") toast(e.message, true);
      }
    }

    function renderAll() {
      const { business_date, rack, bookings, requests, audits, summary_metrics } = STATE;
      document.getElementById("bdatePill").textContent = "Business Date: " + business_date;

      const inEl = document.getElementById("bkIn");
      const outEl = document.getElementById("bkOut");
      if (!inEl.value) inEl.value = business_date;
      if (!outEl.value) outEl.value = addDays(business_date, 2);

      document.getElementById("kpis").innerHTML = `
        <div class="kpi"><div class="sub">Occupancy Hari Ini</div><div class="kpi-val">${summary_metrics.occupied_rooms}/${summary_metrics.total_rooms} (${summary_metrics.occupancy_pct}%)</div></div>
        <div class="kpi"><div class="sub">Est. ADR (Avg Daily Rate)</div><div class="kpi-val">${rp(summary_metrics.adr)}</div></div>
        <div class="kpi"><div class="sub">Est. RevPAR</div><div class="kpi-val">${rp(summary_metrics.revpar)}</div></div>
        <div class="kpi"><div class="sub">Arrivals / Departures</div><div class="kpi-val" style="color:var(--green)">${summary_metrics.arrivals} In / ${summary_metrics.departures} Out</div></div>
        <div class="kpi"><div class="sub">Open Runner Requests</div><div class="kpi-val" style="color:var(--amber)">${requests.filter(r => r.status !== "done").length}</div></div>
      `;

      const c = rack.counts;
      document.getElementById("rackLegend").innerHTML = `
        <span class="sub" style="font-weight:700">Room Rack Status:</span>
        <span class="badge VC">VC Vacant Clean: ${c.VC}</span>
        <span class="badge VD">VD Vacant Dirty: ${c.VD}</span>
        <span class="badge OC">OC Occupied Clean: ${c.OC}</span>
        <span class="badge OD">OD Occupied Dirty: ${c.OD}</span>
        <span class="badge OO">OO Maintenance: ${c.OO}</span>
      `;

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

      const roomOpts = rack.rooms.map(r => `<option value="${r.room_number}">Kamar ${r.room_number} (${r.room_type} - ${rp(r.rate_per_night)})</option>`).join("");
      document.getElementById("bkRoom").innerHTML = roomOpts;
      document.getElementById("rqRoom").innerHTML = roomOpts;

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

    // ---------- AI chat ----------
    function esc(s) {
      return String(s || "").replace(/[&<>]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;" }[c]));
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
              ? `Business Date: ${esc(s.audit_date)} (tutup hari &amp; rollover +1 hari)`
              : JSON.stringify(s);
        html += `
          <div class="confirm-box">
            <div style="font-weight:700;color:var(--accent);margin-bottom:4px">${esc(pending.title || "Konfirmasi Aksi")}</div>
            <div class="sub" style="color:var(--text);margin-bottom:8px">${detail}</div>
            <div class="btn-row" style="margin-top:0">
              <button class="ok sm" onclick="confirmPending(true)">Konfirmasi &amp; Simpan</button>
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

# ---------------------------------------------------------------------------
# Aplikasi Starlette
# ---------------------------------------------------------------------------
def create_web_app(db_path: str | Path | None = None) -> Starlette:
    storage = HotelStorage(db_path=db_path)

    async def homepage(_request: Request) -> HTMLResponse:
        return HTMLResponse(DASHBOARD_HTML)

    async def dashboard_page(_request: Request) -> HTMLResponse:
        return HTMLResponse(DASHBOARD_HTML)

    async def frontdesk_page(_request: Request) -> HTMLResponse:
        return HTMLResponse(FRONTDESK_HTML)

    async def cashiering_page(_request: Request) -> HTMLResponse:
        return HTMLResponse(CASHIERING_HTML)

    async def login_page(_request: Request) -> HTMLResponse:
        return HTMLResponse(LOGIN_HTML)

    async def api_login(request: Request) -> JSONResponse:
        body = await request.json()
        userid = str(body.get("userid", "")).strip()
        password = str(body.get("password", ""))
        if userid == ADMIN_USERID and password == ADMIN_PASSWORD:
            sid = secrets.token_urlsafe(32)
            SESSIONS[sid] = {"user": userid, "ts": time.time()}
            resp = JSONResponse({"ok": True, "user": userid})
            resp.set_cookie(
                "session_id", sid, httponly=True, path="/",
                max_age=SESSION_TTL_SEC, samesite=None,
            )
            return resp
        return JSONResponse({"error": "user_id atau password salah"}, status_code=401)

    async def api_logout(_request: Request) -> JSONResponse:
        sid = _request.cookies.get("session_id")
        if sid:
            SESSIONS.pop(sid, None)
        resp = JSONResponse({"ok": True})
        resp.delete_cookie("session_id", path="/")
        return resp

    async def api_dashboard(request: Request) -> JSONResponse:
        err = _require_user(request)
        if err:
            return err
        rooms = [r.model_dump() for r in storage.list_rooms()]
        bookings = [b.model_dump() for b in storage.list_bookings()]
        report = storage.occupancy_report().model_dump()
        return JSONResponse({"rooms": rooms, "bookings": bookings, "report": report})

    async def api_powerfo(request: Request) -> JSONResponse:
        err = _require_user(request)
        if err:
            return err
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
        err = _require_user(request)
        if err:
            return err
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
        err = _require_user(request)
        if err:
            return err
        code = request.path_params["booking_code"]
        try:
            return JSONResponse(storage.generate_invoice(code).model_dump())
        except Exception as exc:
            return JSONResponse({"error": str(exc)}, status_code=404)

    async def api_charges(request: Request) -> JSONResponse:
        err = _require_user(request)
        if err:
            return err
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
        err = _require_user(request)
        if err:
            return err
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
        err = _require_user(request)
        if err:
            return err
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
        err = _require_user(request)
        if err:
            return err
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
        err = _require_user(request)
        if err:
            return err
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
        err = _require_user(request)
        if err:
            return err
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

    async def api_fo_query(request: Request) -> JSONResponse:
        err = _require_user(request)
        if err:
            return err
        body = await request.json()
        try:
            res = storage.fo_operations_query(
                query_type=body.get("query_type", ""),
                query=body.get("query", ""),
            )
            return JSONResponse(res)
        except Exception as exc:
            return JSONResponse({"error": str(exc)}, status_code=400)

    async def api_hk_query(request: Request) -> JSONResponse:
        err = _require_user(request)
        if err:
            return err
        body = await request.json()
        try:
            res = storage.hk_operations_query(
                query_type=body.get("query_type", ""),
            )
            return JSONResponse(res)
        except Exception as exc:
            return JSONResponse({"error": str(exc)}, status_code=400)

    async def api_ar_query(request: Request) -> JSONResponse:
        err = _require_user(request)
        if err:
            return err
        body = await request.json()
        try:
            res = storage.ar_query(
                query_type=body.get("query_type", ""),
                company=body.get("company", ""),
            )
            return JSONResponse(res)
        except Exception as exc:
            return JSONResponse({"error": str(exc)}, status_code=400)

    async def api_ap_query(request: Request) -> JSONResponse:
        err = _require_user(request)
        if err:
            return err
        body = await request.json()
        try:
            res = storage.ap_query(
                query_type=body.get("query_type", ""),
                supplier=body.get("supplier", ""),
            )
            return JSONResponse(res)
        except Exception as exc:
            return JSONResponse({"error": str(exc)}, status_code=400)

    async def api_gl_query(request: Request) -> JSONResponse:
        err = _require_user(request)
        if err:
            return err
        body = await request.json()
        try:
            res = storage.gl_finance_query(
                query_type=body.get("query_type", ""),
                voucher_no=body.get("voucher_no", ""),
                account_code=body.get("account_code", ""),
            )
            return JSONResponse(res)
        except Exception as exc:
            return JSONResponse({"error": str(exc)}, status_code=400)

    async def api_pos_query(request: Request) -> JSONResponse:
        err = _require_user(request)
        if err:
            return err
        body = await request.json()
        try:
            res = storage.pos_query(
                query_type=body.get("query_type", ""),
                bill_no=body.get("bill_no", ""),
                outlet=body.get("outlet", ""),
            )
            return JSONResponse(res)
        except Exception as exc:
            return JSONResponse({"error": str(exc)}, status_code=400)

    async def api_inventory_query(request: Request) -> JSONResponse:
        err = _require_user(request)
        if err:
            return err
        body = await request.json()
        try:
            res = storage.inventory_query(
                query_type=body.get("query_type", ""),
                item_name=body.get("item_name", ""),
            )
            return JSONResponse(res)
        except Exception as exc:
            return JSONResponse({"error": str(exc)}, status_code=400)

    async def api_engineering_query(request: Request) -> JSONResponse:
        err = _require_user(request)
        if err:
            return err
        body = await request.json()
        try:
            res = storage.engineering_query(
                query_type=body.get("query_type", ""),
                room_number=body.get("room_number", ""),
            )
            return JSONResponse(res)
        except Exception as exc:
            return JSONResponse({"error": str(exc)}, status_code=400)

    async def api_it_query(request: Request) -> JSONResponse:
        err = _require_user(request)
        if err:
            return err
        body = await request.json()
        try:
            res = storage.it_admin_query(
                query_type=body.get("query_type", ""),
                folio_number=body.get("folio_number", ""),
                username=body.get("username", ""),
            )
            return JSONResponse(res)
        except Exception as exc:
            return JSONResponse({"error": str(exc)}, status_code=400)

    async def api_glossary(request: Request) -> JSONResponse:
        err = _require_user(request)
        if err:
            return err
        body = await request.json()
        try:
            from hotel_mcp.dataset_loader import lookup_glossary_terms
            res = lookup_glossary_terms(query=body.get("query", ""))
            return JSONResponse(res)
        except Exception as exc:
            return JSONResponse({"error": str(exc)}, status_code=400)

    async def api_troubleshoot(request: Request) -> JSONResponse:
        err = _require_user(request)
        if err:
            return err
        body = await request.json()
        try:
            res = storage.troubleshoot_issue(
                scenario=body.get("scenario", ""),
                target_id=body.get("target_id", ""),
            )
            return JSONResponse(res)
        except Exception as exc:
            return JSONResponse({"error": str(exc)}, status_code=400)

    async def api_analyze(request: Request) -> JSONResponse:
        err = _require_user(request)
        if err:
            return err
        body = await request.json()
        try:
            res = storage.analyze_hotel_metrics(
                metric=body.get("metric", ""),
                start_date=body.get("start_date", ""),
                end_date=body.get("end_date", ""),
            )
            return JSONResponse(res)
        except Exception as exc:
            return JSONResponse({"error": str(exc)}, status_code=400)

    async def api_erp_execute(request: Request) -> JSONResponse:
        err = _require_user(request)
        if err:
            return err
        body = await request.json()
        try:
            res = storage.execute_erp_action(
                action_type=body.get("action_type", ""),
                entity_reference=body.get("entity_reference", ""),
                details=body.get("details", ""),
                amount=int(body.get("amount", 0)),
                quantity=int(body.get("quantity", 1)),
                priority=body.get("priority", "medium"),
                requesting_user=body.get("requesting_user", "frontdesk"),
                confirm=bool(body.get("confirm", False)),
            )
            return JSONResponse(res)
        except Exception as exc:
            return JSONResponse({"error": str(exc)}, status_code=400)

    async def api_agent(request: Request) -> JSONResponse:
        err = _require_user(request)
        if err:
            return err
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
        err = _require_user(request)
        if err:
            return err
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
                    {"message": f"Booking {booking.booking_code} diperpanjang s/d {booking.check_out}."}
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
            Route("/dashboard", dashboard_page, methods=["GET"]),
            Route("/frontdesk", frontdesk_page, methods=["GET"]),
            Route("/cashiering", cashiering_page, methods=["GET"]),
            Route("/login", login_page, methods=["GET"]),
            Route("/api/login", api_login, methods=["POST"]),
            Route("/api/logout", api_logout, methods=["POST"]),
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
            Route("/api/fo/query", api_fo_query, methods=["POST"]),
            Route("/api/hk/query", api_hk_query, methods=["POST"]),
            Route("/api/ar/query", api_ar_query, methods=["POST"]),
            Route("/api/ap/query", api_ap_query, methods=["POST"]),
            Route("/api/gl/query", api_gl_query, methods=["POST"]),
            Route("/api/pos/query", api_pos_query, methods=["POST"]),
            Route("/api/inventory/query", api_inventory_query, methods=["POST"]),
            Route("/api/engineering/query", api_engineering_query, methods=["POST"]),
            Route("/api/it/query", api_it_query, methods=["POST"]),
            Route("/api/glossary", api_glossary, methods=["POST"]),
            Route("/api/troubleshoot", api_troubleshoot, methods=["POST"]),
            Route("/api/analyze", api_analyze, methods=["POST"]),
            Route("/api/erp/execute", api_erp_execute, methods=["POST"]),
            Route("/api/agent", api_agent, methods=["POST"]),
            Route("/api/action", api_action, methods=["POST"]),
        ],
        middleware=[Middleware(AuthMiddleware)],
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
