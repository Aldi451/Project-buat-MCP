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
from hotel_mcp.firebird_db import discover_gdb_schema, query_gdb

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
# --- shared UI helpers (disalin ke setiap halaman agar self-contained) -------
_SHARED_CSS = r"""
  <style>
    * { box-sizing: border-box; font-family: system-ui, -apple-system, Segoe UI, Roboto, sans-serif; }
    html, body { margin: 0; background: #f1f5f9; color: #111827; overflow-x: hidden; height: 100%; }

    /* ---------- Sidebar ---------- */
    .sidebar {
      position: fixed; top: 0; left: 0; bottom: 0; width: 210px;
      background: #ffffff; border-right: 1px solid #e2e8f0; z-index: 50;
      display: flex; flex-direction: column;
    }
    .sidebar-head {
      padding: 14px 14px 10px; border-bottom: 1px solid #e2e8f0;
      display: flex; align-items: center; gap: 10px;
    }
    .sidebar-head .brand-logo {
      background: linear-gradient(135deg, #2563eb, #06b6d4); color: #fff;
      font-weight: 900; padding: 6px 10px; border-radius: 7px; font-size: 13px; letter-spacing: .3px;
    }
    .sidebar-head .brand-sub { font-size: 10.5px; color: #6b7280; margin-top: 2px; line-height: 1.3; }
    .sidebar-menu { flex: 1; overflow-y: auto; padding: 8px 4px; }
    .menu-group-title {
      font-size: 10px; font-weight: 800; color: #9ca3af;
      text-transform: uppercase; letter-spacing: .5px; padding: 8px 14px 4px;
    }
    .menu-item {
      display: flex; align-items: center; gap: 10px;
      padding: 8px 14px; border-radius: 7px; cursor: pointer;
      font-size: 12.5px; color: #374151; text-decoration: none;
      margin: 0 4px 2px;
    }
    .menu-item:hover { background: #f1f5f9; color: #111827; }
    .menu-item.active { background: #dbeafe; color: #1e40af; font-weight: 700; }
    .menu-item .ic { width: 20px; text-align: center; font-size: 13px; }
    .sidebar-foot { padding: 10px 14px; border-top: 1px solid #e2e8f0; font-size: 10.5px; color: #9ca3af; }

    /* ---------- Topbar ---------- */
    .topbar {
      position: sticky; top: 0; z-index: 60;
      background: #ffffff; border-bottom: 1px solid #e2e8f0;
      height: 54px; display: flex; align-items: center; justify-content: space-between;
      padding: 0 16px; flex-wrap: wrap; gap: 8px;
    }
    .topbar-left { display: flex; align-items: center; gap: 12px; }
    .topbar-title { font-weight: 800; font-size: 15px; letter-spacing: .2px; }
    .topbar-sub { font-size: 11.5px; color: #6b7280; }
    .topbar-right { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
    button.nav {
      background: #f1f5f9; border: 1px solid #cbd5e1; color: #111827;
      border-radius: 7px; padding: 6px 12px; cursor: pointer; font-weight: 700; font-size: 12px;
      white-space: nowrap;
    }
    button.nav.active { background: #0ea5e9; border-color: #0ea5e9; color: #fff; }
    button.nav:hover:not(.active) { background: #e2e8f0; }
    button.ai-chat {
      background: #f1f5f9; border: 1px solid #cbd5e1; color: #111827;
      border-radius: 9px; padding: 7px 11px; cursor: pointer; font-weight: 700;
      font-size: 12px; display: flex; align-items: center; gap: 7px; white-space: nowrap;
    }
    button.ai-chat.open { border-color: #0ea5e9; color: #0ea5e9; background: #dbeafe; }
    button.ai-chat .ic {
      width: 19px; height: 19px; border-radius: 5px; background: #f1f5f9;
      border: 1px solid #cbd5e1; display: grid; place-items: center; font-size: 13px;
    }
    button.ai-chat.open .ic { background: #0ea5e9; border-color: #0ea5e9; color: #fff; }
    button.logout {
      background: #f1f5f9; border: 1px solid #cbd5e1; color: #111827;
      border-radius: 7px; padding: 6px 12px; cursor: pointer; font-weight: 600; font-size: 12px;
      white-space: nowrap;
    }
    button.logout:hover { background: #e2e8f0; }

    /* ---------- Main content ---------- */
    .main {
      margin-left: 210px; padding: 16px 20px 40px; min-height: 100vh;
    }
    .page-head { display: flex; justify-content: space-between; align-items: center; margin-bottom: 14px; }
    .page-title { font-weight: 800; font-size: 17px; }
    .page-sub { font-size: 12px; color: #6b7280; margin-top: 2px; }

    .kpis { display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: 10px; margin-bottom: 14px; }
    .kpi { background: #fff; border: 1px solid #e2e8f0; border-radius: 9px; padding: 10px 13px; }
    .kpi .sub { font-size: 11px; color: #6b7280; text-transform: uppercase; letter-spacing: .3px; margin-bottom: 4px; }
    .kpi .val { font-size: 19px; font-weight: 800; color: #0ea5e9; }

    .card { background: #fff; border: 1px solid #e2e8f0; border-radius: 10px; padding: 13px 15px; margin-bottom: 14px; }
    .card-head { display: flex; justify-content: space-between; align-items: center; margin-bottom: 10px; }
    .card-title { font-weight: 700; font-size: 13px; }
    .badge {
      display: inline-block; padding: 2px 8px; border-radius: 999px;
      font-size: 10.5px; font-weight: 700; text-transform: uppercase; letter-spacing: .3px;
    }
    .badge.paid { background: #064e3b; color: #34d399; }
    .badge.partial { background: #78350f; color: #fbbf24; }
    .badge.unpaid { background: #7f1d1d; color: #f87171; }
    .badge.confirmed { background: #1e40af; color: #bfdbfe; }
    .badge.checkedin { background: #059669; color: #bbf7d0; }
    .badge.reserved { background: #b45309; color: #fde68a; }

    .btn { background: #0ea5e9; color: #fff; border: 0; border-radius: 7px;
      padding: 6px 11px; cursor: pointer; font-weight: 600; font-size: 12px; }
    .btn:hover { opacity: .9; }
    .btn.ok { background: #059669; }
    .btn.warn { background: #b45309; }
    .btn.danger { background: #b91c1c; }
    .btn.sec { background: #f1f5f9; border: 1px solid #cbd5e1; color: #111827; }
    .btn.sm { padding: 4px 8px; font-size: 11px; }
    .btn-row { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 8px; }

    label { display: block; font-size: 11.5px; color: #6b7280; margin-bottom: 4px; font-weight: 600; }
    input, select, textarea {
      width: 100%; background: #fff; color: #111827; border: 1px solid #cbd5e1;
      border-radius: 7px; padding: 7px 10px; font-size: 13px;
    }
    .form-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: 10px; }
    table { width: 100%; border-collapse: collapse; font-size: 12.5px; }
    th, td { text-align: left; padding: 8px 9px; border-bottom: 1px solid #e2e8f0; vertical-align: middle; }
    th { color: #6b7280; font-weight: 600; font-size: 11px; text-transform: uppercase; }
    tr:hover { background: #f8fafc; }

    .toast {
      position: fixed; right: 18px; bottom: 18px; max-width: 420px; z-index: 99;
      background: #1e293b; border: 1px solid #0ea5e9; color: #f8fafc;
      padding: 11px 15px; border-radius: 10px; font-size: 13px; display: none;
      box-shadow: 0 10px 25px rgba(0,0,0,.15);
    }
    .toast.err { border-color: #ef4444; background: #fee2e2; color: #991b1b; }

    .empty { color: #9ca3af; font-size: 12.5px; padding: 20px; text-align: center; }

    /* ---------- AI chat panel ---------- */
    .agent-backdrop {
      display: none; position: fixed; inset: 0;
      background: rgba(2, 6, 23, 0.5); backdrop-filter: blur(3px); z-index: 55;
    }
    .agent-backdrop.open { display: block; }
    .agent-panel {
      position: fixed; top: 54px; right: 0;
      width: 420px; height: calc(100vh - 54px);
      background: #ffffff; border-left: 1px solid #e2e8f0;
      box-shadow: -12px 0 35px rgba(0,0,0,.15);
      display: flex; flex-direction: column; z-index: 60;
      transform: translateX(100%); transition: transform .28s ease;
    }
    .agent-panel.open { transform: translateX(0); }
    .agent-head {
      padding: 10px 14px; border-bottom: 1px solid #e2e8f0;
      display: flex; justify-content: space-between; align-items: center; background: #f8fafc;
    }
    .agent-head .meta strong { font-size: 13px; display: block; }
    .agent-head .meta .sub { font-size: 11px; color: #6b7280; }
    .agent-close { background: transparent; border: 0; color: #6b7280; cursor: pointer; font-size: 16px; padding: 4px; line-height: 1; }
    .agent-close:hover { color: #111827; }
    .agent-chips { display: flex; flex-wrap: wrap; gap: 6px; padding: 8px 12px; border-bottom: 1px solid #e2e8f0; background: #f8fafc; }
    .chip {
      background: #dbeafe; color: #1d4ed8; border: 1px solid #93c5fd;
      border-radius: 999px; padding: 4px 9px; font-size: 10.5px; cursor: pointer; font-weight: 600;
    }
    .chip:hover { background: #bfdbfe; }
    .agent-msgs { flex: 1; overflow-y: auto; padding: 12px; display: flex; flex-direction: column; gap: 10px; }
    .msg { padding: 10px 12px; border-radius: 9px; font-size: 12.5px; line-height: 1.5; max-width: 97%; white-space: pre-wrap; }
    .msg.user { align-self: flex-end; background: #0ea5e9; color: #fff; border-bottom-right-radius: 3px; }
    .msg.bot { align-self: flex-start; background: #f1f5f9; border: 1px solid #e2e8f0; border-bottom-left-radius: 3px; }
    .agent-input { padding: 10px 12px; border-top: 1px solid #e2e8f0; display: flex; gap: 8px; background: #f8fafc; }
    .agent-input input { flex: 1; background: #fff; color: #111827; border: 1px solid #cbd5e1; border-radius: 8px; padding: 8px 11px; font-size: 13px; }
    .agent-input button { background: #0ea5e9; color: #fff; border: 0; border-radius: 8px; padding: 8px 14px; cursor: pointer; font-weight: 700; font-size: 12.5px; white-space: nowrap; }
    .agent-input button:hover { opacity: .9; }

    @media (max-width: 1080px) {
      .sidebar { transform: translateX(-100%); transition: transform .28s ease; }
      .sidebar.open { transform: translateX(0); }
      .main { margin-left: 0; padding: 14px 16px 40px; }
      .agent-panel { width: 100%; }
      .topbar { padding: 0 14px; }
    }
  </style>
"""

# --- helper JS shared (api, toast, logout, agent chat) -----------------------
_SHARED_JS = r"""
    const rp = (n) => "Rp " + Number(n || 0).toLocaleString("id-ID");
    const MENU_LINKS = document.querySelectorAll(".menu-item");

    async function logoutUser() {
      try { await fetch("/api/logout", { method: "POST", credentials: "include" }); } catch (e) {}
      document.cookie = "session_id=; Path=/; Expires=Thu, 01 Jan 1970 00:00:00 GMT;";
      location.href = "/login";
    }

    function toast(msg, isErr = false) {
      const el = document.getElementById("toast");
      if (!el) return;
      el.textContent = msg;
      el.className = isErr ? "toast err" : "toast";
      el.style.display = "block";
      clearTimeout(window._tTimer);
      window._tTimer = setTimeout(() => { el.style.display = "none"; }, 4200);
    }

    async function api(url, payload) {
      const opts = payload
        ? { method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(payload), credentials: "include" }
        : { method: "GET", credentials: "include" };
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

    function highlightMenu(activeId) {
      MENU_LINKS.forEach(m => m.classList.remove("active"));
      const el = document.getElementById(activeId);
      if (el) el.classList.add("active");
    }

    function esc(s) { return String(s || "").replace(/[&<>]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;" }[c])); }
    function fmtBot(txt) { return esc(txt).replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>").replace(/`(.+?)`/g, "<code>$1</code>"); }
    function appendAgentMsg(role, text, trace = []) {
      const box = document.getElementById("agentMsgs");
      if (!box) return;
      const div = document.createElement("div");
      div.className = "msg " + (role === "user" ? "user" : "bot");
      let html = role === "user" ? esc(text) : fmtBot(text);
      if (trace && trace.length) {
        html += `<div style="display:flex;flex-wrap:wrap;gap:4px;margin-top:6px">` + trace.map(t => `<span style="background:#eff6ff;border:1px solid #bfdbfe;color:#1d4ed8;font-size:10px;padding:2px 7px;border-radius:6px;font-family:monospace">MCP: ${esc(t.tool)}</span>`).join("") + `</div>`;
      }
      div.innerHTML = html;
      box.appendChild(div);
      box.scrollTop = box.scrollHeight;
    }
    function usePrompt(txt) {
      const inp = document.getElementById("agentInput");
      if (inp) { inp.value = txt; sendAgent(); }
    }
    async function sendAgent() {
      const inp = document.getElementById("agentInput");
      if (!inp) return;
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
"""

# --- sidebar menu (dikustom active per halaman) -------------------------------
def _sidebar(active_id: str) -> str:
    items = [
        ("dashboard",   "&#128197;", "Dashboard"),
        ("frontdesk",   "&#127968;", "Front Desk"),
        ("cashiering",  "&#128176;", "Cashiering"),
        ("checkin",     "&#9992;",   "Check In"),
        ("hk",          "&#128102;", "HK"),
        ("reservation", "&#128737;", "Reservation"),
        ("statistic",   "&#128200;", "Statistic"),
        ("income",      "&#128176;", "Income"),
        ("inventory",   "&#128204;", "Inventory"),
        ("request",     "&#9998;",   "Request"),
        ("history",     "&#128197;", "History"),
        ("venue",       "&#127970;", "Venue"),
        ("company",     "&#128107;", "Company"),
        ("na",          "&#128337;", "NA"),
        ("phone",       "&#9742;",   "Phone"),
        ("flagreminder","&#128736;", "Flag Reminder"),
        ("densitychart","&#128214;", "Density Chart"),
        ("xls",         "&#128471;", "XLS"),
        ("xreport",     "&#128195;", "Xreport"),
        ("groupci",     "&#128733;", "Group CI"),
        ("groupres",    "&#128737;", "Group Reservation"),
        ("firebird",    "&#128221;", "Firebird GDB"),
    ]
    lis = ""
    for cid, ic, label in items:
        a = ' class="menu-item active"' if cid == active_id else ' class="menu-item"'
        lis += f'<a href="/{cid}"{a}><span class="ic">{ic}</span>{label}</a>'
    return f"""<div class="sidebar">
  <div class="sidebar-head">
    <div class="brand-logo">Power Pro</div>
    <div class="brand-sub">Hotel System<br>v8.5.2304.134</div>
  </div>
  <div class="sidebar-menu">{lis}</div>
  <div class="sidebar-foot">P.T. Infotek Jaya Makmur<br>1999-2026</div>
</div>"""

# --- topbar (dikustom judul per halaman) -------------------------------------
def _topbar(page_title: str, page_sub: str) -> str:
    return f"""<div class="topbar">
  <div class="topbar-left">
    <div class="topbar-title">{page_title}</div>
    <div class="topbar-sub">{page_sub}</div>
  </div>
  <div class="topbar-right">
    <button class="nav" onclick="location.href='/'">Home</button>
    <button class="nav" onclick="location.href='/dashboard'">Dashboard</button>
    <button class="nav" onclick="location.href='/frontdesk'">Front Desk</button>
    <button class="nav" onclick="location.href='/cashiering'">Cashiering</button>
    <button class="ai-chat" id="aiChatBtn" title="Buka Asisten AI" onclick="toggleAgentPanel()">
      <span class="ic">&#128172;</span>AI Chat
    </button>
    <button class="logout" onclick="logoutUser()">Keluar</button>
  </div>
</div>"""

# --- AI panel + toast (di setiap halaman) ------------------------------------
_AI_PANEL = r"""
  <div id="toast" class="toast"></div>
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
      <input id="agentInput" placeholder="Contoh: buatkan reservation atas nama Rifaldi..." onkeydown="if(event.key==='Enter'){{sendAgent()}}" />
      <button onclick="sendAgent()">Kirim</button>
    </div>
  </aside>
"""


FRONTDESK_HTML = r"""<!doctype html>
<html lang="id">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Front Desk — Power Pro Hotel System</title>
""" + _SHARED_CSS + r"""
</head>
<body>
""" + _sidebar("frontdesk") + r"""
  <div class="main">
""" + _topbar("Front Desk", "Check-in, check-out, status kamar & guest request") + r"""
    <div class="page-head"><div><div class="page-title">Front Desk</div><div class="page-sub">Manajemen tamu, kamar dan permintaan</div></div></div>

    <div class="kpis">
      <div class="kpi"><div class="sub">Check-in Hari Ini</div><div class="val" id="kpiCi">-</div></div>
      <div class="kpi"><div class="sub">Check-out Hari Ini</div><div class="val" id="kpiCo">-</div></div>
      <div class="kpi"><div class="sub">Kamar Kosong</div><div class="val" id="kpiVac">-</div></div>
      <div class="kpi"><div class="sub">Pending Request</div><div class="val" id="kpiReq">-</div></div>
    </div>

    <div class="card">
      <div class="card-head"><div class="card-title">Daftar Kamar (Rack)</div></div>
      <table id="rackTable">
        <thead><tr><th>Kamar</th><th>Tipe</th><th>Status</th><th>Tam</th><th>Check-in</th><th>Check-out</th><th>Aksi</th></tr></thead>
        <tbody></tbody>
      </table>
    </div>

    <div class="card">
      <div class="card-head"><div class="card-title">Buat Reservasi Baru</div></div>
      <div class="form-grid">
        <div><label>Kode Booking</label><input id="nbCode" placeholder="HTL-1002" /></div>
        <div><label>Nama Tam</label><input id="nbGuest" placeholder="Rifaldi" /></div>
        <div><label>Kamar</label><input id="nbRoom" placeholder="101" /></div>
        <div><label>Check-in</label><input id="nbCi" type="date" /></div>
        <div><label>Check-out</label><input id="nbCo" type="date" /></div>
        <div><label>Jml Tam</label><input id="nbGst" type="number" min="1" value="1" /></div>
      </div>
      <div class="btn-row"><button class="btn ok" onclick="createBooking()">Simpan Reservasi</button></div>
    </div>

    <div class="card">
      <div class="card-head"><div class="card-title">Guest Request</div></div>
      <div class="form-grid">
        <div><label>Booking Code</label><input id="qrCode" /></div>
        <div><label>Permintaan</label><input id="qrText" placeholder="Extra handuk, pemintalan, dll." /></div>
      </div>
      <div class="btn-row"><button class="btn" onclick="createRequest()">Kirim Request</button></div>
    </div>
  </div>
""" + _AI_PANEL + r"""
  <script>
""" + _SHARED_JS + r"""
    async function loadAll() {
      try {
        const st = await api("/api/powerfo");
        document.getElementById("kpiCi").textContent = (st.arrivals||0);
        document.getElementById("kpiCo").textContent = (st.departures||0);
        document.getElementById("kpiVac").textContent = (st.vacant_rooms||"-");
        document.getElementById("kpiReq").textContent = (st.pending_requests||"-");
        renderRack(st.rooms||[]);
      } catch (e) { if (e.message !== "not_authenticated") toast(e.message, true); }
    }
    function renderRack(rooms) {
      const tb = document.querySelector("#rackTable tbody");
      tb.innerHTML = rooms.length
        ? rooms.map(r => `<tr><td>${r.room_number}</td><td>${r.room_type}</td><td><span class="badge ${r.housekeeping_status}">${r.housekeeping_status}</span></td><td>${r.guest_name||"-"}</td><td>${r.check_in||"-"}</td><td>${r.check_out||"-"}</td><td><button class="btn sm">Detail</button></td></tr>`).join("")
        : `<tr><td colspan="7" class="empty">Data kosong.</td></tr>`;
    }
    async function createBooking() {
      try {
        await api("/api/bookings", {
          booking_code: document.getElementById("nbCode").value,
          guest_name: document.getElementById("nbGuest").value,
          room_number: document.getElementById("nbRoom").value,
          check_in: document.getElementById("nbCi").value,
          check_out: document.getElementById("nbCo").value,
          guests: Number(document.getElementById("nbGst").value||1),
          confirm: true,
        });
        toast("Reservasi dibuat.");
        loadAll();
      } catch (e) { toast(e.message, true); }
    }
    async function createRequest() {
      try {
        await api("/api/requests", {
          booking_code: document.getElementById("qrCode").value,
          request_text: document.getElementById("qrText").value,
        });
        toast("Request terkirim.");
      } catch (e) { toast(e.message, true); }
    }
    highlightMenu("frontdesk");
    loadAll();
  </script>
</body>
</html>"""

# ===========================================================================
# CASHIERING_HTML
# ===========================================================================
CASHIERING_HTML = r"""<!doctype html>
<html lang="id">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Cashiering — Power Pro Hotel System</title>
""" + _SHARED_CSS + r"""
</head>
<body>
""" + _sidebar("cashiering") + r"""
  <div class="main">
""" + _topbar("FO Cashiering", "Guest folio, extra charge & pembayaran") + r"""
    <div class="page-head"><div><div class="page-title">Cashiering</div><div class="page-sub">Tagihan tamu, charge tambahan & pembayaran</div></div></div>

    <div class="kpis" id="cashKpis"></div>

    <div class="card">
      <div class="card-head"><div class="card-title">Pilih Booking untuk Buka Guest Folio</div><button class="btn sec sm" onclick="window.print()">Cetak Folio</button></div>
      <div style="display:flex;gap:10px;align-items:end;flex-wrap:wrap;margin-top:8px">
        <div style="min-width:260px;flex:1"><select id="folioSelect" onchange="loadFolio()"></select></div>
      </div>
    </div>

    <div id="folioContent" class="card"></div>

    <div class="card">
      <div class="card-head"><div class="card-title">Post Extra Charge</div></div>
      <div class="form-grid">
        <div><label>Kategori</label><select id="chCat"><option>breakfast</option><option>extra_bed</option><option>laundry</option><option>minibar</option><option>late_checkout</option><option>other</option></select></div>
        <div><label>Qty</label><input id="chQty" type="number" min="1" value="1" /></div>
        <div><label>Harga Satuan (Rp)</label><input id="chPrice" type="number" min="1000" value="100000" /></div>
      </div>
      <div style="margin-top:8px"><label>Deskripsi</label><input id="chDesc" placeholder="Breakfast Buffet" /></div>
      <div class="btn-row"><button class="btn ok" onclick="postCharge()">Tambah Charge</button></div>
    </div>

    <div class="card">
      <div class="card-head"><div class="card-title">Terima Pembayaran / Deposit</div></div>
      <div class="form-grid">
        <div><label>Metode</label><select id="payMethod"><option>qris</option><option>transfer</option><option>cash</option><option>card</option></select></div>
        <div><label>Nominal (Rp)</label><input id="payAmount" type="number" min="1000" value="0" /></div>
      </div>
      <div style="margin-top:8px"><label>Catatan</label><input id="payNote" placeholder="DP / Pelunasan Check-Out" /></div>
      <div class="btn-row"><button class="btn" onclick="postPayment()">Catat Pembayaran</button></div>
    </div>
  </div>
""" + _AI_PANEL + r"""
  <script>
""" + _SHARED_JS + r"""
    async function loadAll() {
      try {
        const st = await api("/api/powerfo");
        const m = st.summary_metrics||{};
        document.getElementById("cashKpis").innerHTML = `
          <div class="kpi"><div class="sub">Occupancy</div><div class="val">${m.occupied_rooms}/${m.total_rooms}</div></div>
          <div class="kpi"><div class="sub">Est. ADR</div><div class="val">${rp(m.adr||0)}</div></div>
          <div class="kpi"><div class="sub">Est. RevPAR</div><div class="val">${rp(m.revpar||0)}</div></div>
        `;
        renderFolioSelect(st.bookings||[]);
      } catch (e) { if (e.message !== "not_authenticated") toast(e.message, true); }
    }
    function renderFolioSelect(bookings) {
      const sel = document.getElementById("folioSelect");
      sel.innerHTML = bookings.length
        ? bookings.map(b => `<option value="${b.booking_code}">${b.booking_code} &#8212; ${b.guest_name} (Kamar ${b.room_number}, ${b.status})</option>`).join("")
        : `<option value="">Belum ada booking</option>`;
    }
    async function loadFolio() {
      const code = document.getElementById("folioSelect").value;
      if (!code) { document.getElementById("folioContent").innerHTML = `<div class="card"><div class="empty">Pilih booking untuk membuka folio.</div></div>`; return; }
      try {
        const inv = await api("/api/invoice/" + encodeURIComponent(code));
        renderFolio(inv);
      } catch (e) { toast(e.message, true); }
    }
    function renderFolio(inv) {
      const cr = inv.charges.length ? inv.charges.map(c => `<tr><td>${c.category}</td><td>${c.description}</td><td>${c.quantity}</td><td style="text-align:right">${rp(c.subtotal)}</td></tr>`).join("")
        : `<tr><td colspan="4" class="empty">Belum ada extra charge.</td></tr>`;
      const pr = inv.payments.length ? inv.payments.map(p => `<tr><td>${p.method.toUpperCase()}</td><td style="text-align:right">${rp(p.amount)}</td><td>${p.note||"-"}</td><td style="text-align:right">${(p.paid_at||"").slice(0,16)}</td></tr>`).join("")
        : `<tr><td colspan="4" class="empty">Belum ada pembayaran.</td></tr>`;
      document.getElementById("folioContent").innerHTML = `
        <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:8px">
          <strong>Guest Folio &#8212; ${inv.booking_code}</strong>
          <span class="badge ${inv.payment_status}">${inv.payment_status}</span>
        </div>
        <div style="font-size:12px;color:#6b7280;margin:6px 0 10px">${inv.guest_name} &#8226; Kamar ${inv.room_number} (${inv.room_type}) &#8226; ${inv.check_in} s/d ${inv.check_out} (${inv.nights} malam)</div>
        <table>
          <tr><td>Subtotal Kamar</td><td style="text-align:right"><strong>${rp(inv.room_subtotal||0)}</strong></td></tr>
          <tr><td>Extra Charges</td><td style="text-align:right">${rp(inv.charges_subtotal||0)}</td></tr>
          <tr><td>PPN (${Math.round((inv.tax_rate||0.11)*100)}%)</td><td style="text-align:right">${rp(inv.tax_amount||0)}</td></tr>
          <tr><td><strong>Grand Total</strong></td><td style="text-align:right"><strong style="color:#0ea5e9">${rp(inv.grand_total||0)}</strong></td></tr>
          <tr><td>Sudah Dibayar</td><td style="text-align:right;color:#059669">${rp(inv.paid_total||0)}</td></tr>
          <tr><td><strong>Sisa Tagihan</strong></td><td style="text-align:right"><strong style="color:#78350f">${rp(inv.balance_due||0)}</strong></td></tr>
        </table>
        <div style="margin-top:10px"><strong style="font-size:12px">Extra Charges</strong>
        <table><thead><tr><th style="font-size:10.5px">Kategori</th><th style="font-size:10.5px">Deskripsi</th><th style="font-size:10.5px">Qty</th><th style="font-size:10.5px;text-align:right">Subtotal</th></tr></thead><tbody>${cr}</tbody></table></div>
        <div style="margin-top:10px"><strong style="font-size:12px">Riwayat Pembayaran</strong>
        <table><thead><tr><th style="font-size:10.5px">Metode</th><th style="font-size:10.5px;text-align:right">Nominal</th><th style="font-size:10.5px">Catatan</th><th style="font-size:10.5px;text-align:right">Waktu</th></tr></thead><tbody>${pr}</tbody></table></div>
      `;
    }
    async function postCharge() {
      const code = document.getElementById("folioSelect").value;
      if (!code) return toast("Pilih booking dulu.", true);
      try {
        await api("/api/charges", { booking_code: code, category: document.getElementById("chCat").value, description: document.getElementById("chDesc").value, quantity: Number(document.getElementById("chQty").value||1), unit_price: Number(document.getElementById("chPrice").value||0) });
        toast("Charge ditambahkan."); document.getElementById("chDesc").value=""; await loadFolio();
      } catch (e) { toast(e.message, true); }
    }
    async function postPayment() {
      const code = document.getElementById("folioSelect").value;
      if (!code) return toast("Pilih booking dulu.", true);
      try {
        await api("/api/payments", { booking_code: code, method: document.getElementById("payMethod").value, amount: Number(document.getElementById("payAmount").value||0), note: document.getElementById("payNote").value });
        toast("Pembayaran dicatat."); document.getElementById("payAmount").value=""; document.getElementById("payNote").value=""; await loadFolio();
      } catch (e) { toast(e.message, true); }
    }
    highlightMenu("cashiering");
    loadAll();
  </script>
</body>
</html>"""

# ===========================================================================
# DASHBOARD_HTML
# ===========================================================================
DASHBOARD_HTML = r"""<!doctype html>
<html lang="id">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Dashboard — Power Pro Hotel System</title>
""" + _SHARED_CSS + r"""
</head>
<body>
""" + _sidebar("dashboard") + r"""
  <div class="main">
""" + _topbar("Dashboard", "Ringkasan operasi harian & KPI hotel") + r"""
    <div class="page-head"><div><div class="page-title">Dashboard</div><div class="page-sub">Status sekejap hotel hari ini</div></div></div>

    <div class="kpis" id="dashKpis"></div>

    <div class="card">
      <div class="card-head"><div class="card-title">Ringkasan Operasi</div></div>
      <div id="dashSummary" class="empty">Memuat...</div>
    </div>

    <div class="card">
      <div class="card-head"><div class="card-title">Booking Hari Ini</div></div>
      <table id="dashBookings">
        <thead><tr><th>Kode</th><th>Tam</th><th>Kamar</th><th>Check-in</th><th>Check-out</th><th>Status</th></tr></thead>
        <tbody></tbody>
      </table>
    </div>
  </div>
""" + _AI_PANEL + r"""
  <script>
""" + _SHARED_JS + r"""
    async function loadAll() {
      try {
        const st = await api("/api/powerfo");
        const m = st.summary_metrics||{};
        document.getElementById("dashKpis").innerHTML = `
          <div class="kpi"><div class="sub">Occupancy Hari Ini</div><div class="val">${m.occupied_rooms}/${m.total_rooms} (${m.occupancy_pct}%)</div></div>
          <div class="kpi"><div class="sub">Est. ADR</div><div class="val">${rp(m.adr||0)}</div></div>
          <div class="kpi"><div class="sub">Est. RevPAR</div><div class="val">${rp(m.revpar||0)}</div></div>
          <div class="kpi"><div class="sub">Arrivals / Departures</div><div class="val" style="color:#059669">${m.arrivals} In / ${m.departures} Out</div></div>
        `;
        document.getElementById("dashSummary").innerHTML = `Tanggal: <strong>${st.business_date}</strong> &#8226; Total kamar: <strong>${m.total_rooms}</strong> &#8226; Terisi: <strong>${m.occupied_rooms}</strong> &#8226; Kosong: <strong>${m.total_rooms-(m.occupied_rooms||0)}</strong>`;
        renderBookings(st.bookings||[]);
      } catch (e) { if (e.message !== "not_authenticated") toast(e.message, true); }
    }
    function renderBookings(bookings) {
      const tb = document.querySelector("#dashBookings tbody");
      tb.innerHTML = bookings.length ? bookings.map(b => `<tr><td>${b.booking_code}</td><td>${b.guest_name}</td><td>${b.room_number}</td><td>${b.check_in}</td><td>${b.check_out}</td><td><span class="badge ${b.status}">${b.status}</span></td></tr>`).join("")
        : `<tr><td colspan="6" class="empty">Belum ada booking hari ini.</td></tr>`;
    }
    highlightMenu("dashboard");
    loadAll();
  </script>
</body>
</html>"""

# ===========================================================================
# CHECKIN_HTML
# ===========================================================================
CHECKIN_HTML = r"""<!doctype html>
<html lang="id">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Check In — Power Pro Hotel System</title>
""" + _SHARED_CSS + r"""
</head>
<body>
""" + _sidebar("checkin") + r"""
  <div class="main">
""" + _topbar("Check In", "Proses check-in tamu & update status kamar") + r"""
    <div class="page-head"><div><div class="page-title">Check In</div><div class="page-sub">Masukkan data tamu dan buka kamar</div></div></div>

    <div class="card">
      <div class="card-head"><div class="card-title">Form Check-In</div></div>
      <div class="form-grid">
        <div><label>Booking Code</label><input id="ciCode" placeholder="HTL-1001" /></div>
        <div><label>Nama Tam</label><input id="ciGuest" /></div>
        <div><label>Kamar</label><input id="ciRoom" /></div>
        <div><label>Tanggal Check-in</label><input id="ciDate" type="date" /></div>
        <div><label>ID / KTP</label><input id="ciId" /></div>
        <div><label>No Telepon</label><input id="ciPhone" /></div>
      </div>
      <div class="btn-row"><button class="btn ok" onclick="doCheckIn()">Proses Check-In</button></div>
    </div>

    <div class="card">
      <div class="card-head"><div class="card-title">Daftar Check-in Tertunda</div></div>
      <table id="ciTable"><thead><tr><th>Kode</th><th>Tam</th><th>Kamar</th><th>Tanggal</th><th>Aksi</th></tr></thead><tbody></tbody></table>
    </div>
  </div>
""" + _AI_PANEL + r"""
  <script>
""" + _SHARED_JS + r"""
    async function doCheckIn() {
      try {
        await api("/api/bookings", {
          booking_code: document.getElementById("ciCode").value,
          guest_name: document.getElementById("ciGuest").value,
          room_number: document.getElementById("ciRoom").value,
          check_in: document.getElementById("ciDate").value,
          confirm: true,
        });
        toast("Check-in berhasil.");
        loadPending();
      } catch (e) { toast(e.message, true); }
    }
    async function loadPending() {
      try {
        const st = await api("/api/powerfo");
        const tb = document.querySelector("#ciTable tbody");
        const b = (st.bookings||[]).filter(x => (x.status||"").toLowerCase().includes("reserv"));
        tb.innerHTML = b.length ? b.map(x => `<tr><td>${x.booking_code}</td><td>${x.guest_name}</td><td>${x.room_number}</td><td>${x.check_in}</td><td><button class="btn sm">Check-In</button></td></tr>`).join("")
          : `<tr><td colspan="5" class="empty">Tidak ada check-in tertunda.</td></tr>`;
      } catch (e) { if (e.message !== "not_authenticated") toast(e.message, true); }
    }
    highlightMenu("checkin");
    loadPending();
  </script>
</body>
</html>"""

# ===========================================================================
# HK_HTML
# ===========================================================================
HK_HTML = r"""<!doctype html>
<html lang="id">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Housekeeping — Power Pro Hotel System</title>
""" + _SHARED_CSS + r"""
</head>
<body>
""" + _sidebar("hk") + r"""
  <div class="main">
""" + _topbar("HK — Housekeeping", "Status kebersihan & inspecti kamar") + r"""
    <div class="page-head"><div><div class="page-title">Housekeeping</div><div class="sub">Kelola status kamar dan tim HK</div></div></div>

    <div class="card">
      <div class="card-head"><div class="card-title">Daftar Kamar & Status HK</div></div>
      <table id="hkTable">
        <thead><tr><th>Kamar</th><th>Tipe</th><th>Status HK</th><th>Inspeksi</th><th>Diajab</th><th>Aksi</th></tr></thead>
        <tbody></tbody>
      </table>
    </div>

    <div class="card">
      <div class="card-head"><div class="card-title">Update Status Kamar</div></div>
      <div class="form-grid">
        <div><label>Kamar</label><input id="hkRoom" /></div>
        <div><label>Status</label><select id="hkStat"><option>clean</option><option>dirty</option><option>inspected</option><option>maintenance</option><option>ooo</option></select></div>
        <div><label>Diajab Kepada</label><input id="hkAssigned" value="Tim HK" /></div>
      </div>
      <div class="btn-row"><button class="btn ok" onclick="updateHK()">Simpan</button></div>
    </div>
  </div>
""" + _AI_PANEL + r"""
  <script>
""" + _SHARED_JS + r"""
    async function loadAll() {
      try {
        const st = await api("/api/powerfo");
        const tb = document.querySelector("#hkTable tbody");
        const rooms = st.rooms||[];
        tb.innerHTML = rooms.length ? rooms.map(r => `<tr><td>${r.room_number}</td><td>${r.room_type}</td><td><span class="badge">${r.housekeeping_status}</span></td><td>${r.inspected?"Ya":"Tidak"}</td><td>${r.hk_assigned_to||"-"}</td><td><button class="btn sm">Detail</button></td></tr>`).join("")
          : `<tr><td colspan="6" class="empty">Data kosong.</td></tr>`;
      } catch (e) { if (e.message !== "not_authenticated") toast(e.message, true); }
    }
    async function updateHK() {
      try {
        await api("/api/hk/query", { room_number: document.getElementById("hkRoom").value, status: document.getElementById("hkStat").value, assigned_to: document.getElementById("hkAssigned").value });
        toast("Status HK diupdate."); loadAll();
      } catch (e) { toast(e.message, true); }
    }
    highlightMenu("hk");
    loadAll();
  </script>
</body>
</html>"""

# ===========================================================================
# RESERVATION_HTML
# ===========================================================================
RESERVATION_HTML = r"""<!doctype html>
<html lang="id">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Reservation — Power Pro Hotel System</title>
""" + _SHARED_CSS + r"""
</head>
<body>
""" + _sidebar("reservation") + r"""
  <div class="main">
""" + _topbar("Reservation", "Kelola reservasi tamu") + r"""
    <div class="page-head"><div><div class="page-title">Reservation</div><div class="sub">Buat, ubah & batalkan reservasi</div></div></div>

    <div class="card">
      <div class="card-head"><div class="card-title">Buat Reservasi Baru</div></div>
      <div class="form-grid">
        <div><label>Kode Booking</label><input id="resCode" placeholder="HTL-1003" /></div>
        <div><label>Nama Tam</label><input id="resGuest" /></div>
        <div><label>Kamar</label><input id="resRoom" /></div>
        <div><label>Check-in</label><input id="resCi" type="date" /></div>
        <div><label>Check-out</label><input id="resCo" type="date" /></div>
        <div><label>Jml Tam</label><input id="resGst" type="number" min="1" value="1" /></div>
        <div><label>Sumber</label><select id="resSrc"><option>direct</option><option>ota</option><option>phone</option><option>email</option></select></div>
      </div>
      <div class="btn-row"><button class="btn ok" onclick="createRes()">Simpan</button></div>
    </div>

    <div class="card">
      <div class="card-head"><div class="card-title">Daftar Reservasi</div></div>
      <table id="resTable"><thead><tr><th>Kode</th><th>Tam</th><th>Kamar</th><th>Check-in</th><th>Check-out</th><th>Sumber</th><th>Status</th></tr></thead><tbody></tbody></table>
    </div>
  </div>
""" + _AI_PANEL + r"""
  <script>
""" + _SHARED_JS + r"""
    async function createRes() {
      try {
        await api("/api/bookings", {
          booking_code: document.getElementById("resCode").value,
          guest_name: document.getElementById("resGuest").value,
          room_number: document.getElementById("resRoom").value,
          check_in: document.getElementById("resCi").value,
          check_out: document.getElementById("resCo").value,
          guests: Number(document.getElementById("resGst").value||1),
          source: document.getElementById("resSrc").value,
          confirm: true,
        });
        toast("Reservasi disimpan."); loadRes();
      } catch (e) { toast(e.message, true); }
    }
    async function loadRes() {
      try {
        const st = await api("/api/powerfo");
        const tb = document.querySelector("#resTable tbody");
        tb.innerHTML = (st.bookings||[]).length ? (st.bookings||[]).map(b => `<tr><td>${b.booking_code}</td><td>${b.guest_name}</td><td>${b.room_number}</td><td>${b.check_in}</td><td>${b.check_out}</td><td>${b.source}</td><td><span class="badge ${b.status}">${b.status}</span></td></tr>`).join("")
          : `<tr><td colspan="7" class="empty">Belum ada reservasi.</td></tr>`;
      } catch (e) { if (e.message !== "not_authenticated") toast(e.message, true); }
    }
    highlightMenu("reservation");
    loadRes();
  </script>
</body>
</html>"""

# ===========================================================================
# STATISTIC_HTML
# ===========================================================================
STATISTIC_HTML = r"""<!doctype html>
<html lang="id">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Statistic — Power Pro Hotel System</title>
""" + _SHARED_CSS + r"""
</head>
<body>
""" + _sidebar("statistic") + r"""
  <div class="main">
""" + _topbar("Statistic", "Statistik & laporan kinerja hotel") + r"""
    <div class="page-head"><div><div class="page-title">Statistic</div><div class="sub">Laporan statistik operasional</div></div></div>

    <div class="kpis" id="statKpis"></div>

    <div class="card">
      <div class="card-head"><div class="card-title">Analisis Occupancy & Revenue</div></div>
      <div class="form-grid" style="margin-bottom:10px">
        <div><label>Dari Tanggal</label><input id="statFrom" type="date" /></div>
        <div><label>Sampai Tanggal</label><input id="statTo" type="date" /></div>
      </div>
      <div class="btn-row"><button class="btn" onclick="runAnalyze()">Jalankan Analisis</button></div>
      <div id="statResult" class="empty">Belum dianalisis.</div>
    </div>
  </div>
""" + _AI_PANEL + r"""
  <script>
""" + _SHARED_JS + r"""
    async function runAnalyze() {
      try {
        const res = await api("/api/analyze", {
          metric: "analyze_occupancy",
          start_date: document.getElementById("statFrom").value,
          end_date: document.getElementById("statTo").value,
        });
        const v = res.values||{};
        document.getElementById("statResult").innerHTML = `
          <strong>Hasil Analisis</strong><br>
          Total kamar: ${v.total_rooms||0} &#8226; Tersedia: ${v.available_rooms||0} &#8226; Terjual: ${v.room_sold||0} &#8226; Occupancy: <strong>${v.occupancy_pct||0}%</strong><br>
          ${res.recommendation||""}
        `;
      } catch (e) { toast(e.message, true); }
    }
    async function loadAll() {
      try {
        const st = await api("/api/powerfo");
        const m = st.summary_metrics||{};
        document.getElementById("statKpis").innerHTML = `
          <div class="kpi"><div class="sub">Occupancy %</div><div class="val">${m.occupancy_pct||0}%</div></div>
          <div class="kpi"><div class="sub">Est. ADR</div><div class="val">${rp(m.adr||0)}</div></div>
          <div class="kpi"><div class="sub">Est. RevPAR</div><div class="val">${rp(m.revpar||0)}</div></div>
          <div class="kpi"><div class="sub">Total Kamar</div><div class="val">${m.total_rooms||0}</div></div>
        `;
      } catch (e) { if (e.message !== "not_authenticated") toast(e.message, true); }
    }
    highlightMenu("statistic");
    loadAll();
  </script>
</body>
</html>"""

# ===========================================================================
# INCOME_HTML
# ===========================================================================
INCOME_HTML = r"""<!doctype html>
<html lang="id">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Income — Power Pro Hotel System</title>
""" + _SHARED_CSS + r"""
</head>
<body>
""" + _sidebar("income") + r"""
  <div class="main">
""" + _topbar("Income", "Pendapatan & laporan keuangan") + r"""
    <div class="page-head"><div><div class="page-title">Income</div><div class="sub">Laporan pendapatan hotel</div></div></div>

    <div class="kpis" id="incKpis"></div>

    <div class="card">
      <div class="card-head"><div class="card-title">Ringkasan Pendapatan</div></div>
      <div class="form-grid" style="margin-bottom:10px">
        <div><label>Dari Tanggal</label><input id="incFrom" type="date" /></div>
        <div><label>Sampai Tanggal</label><input id="incTo" type="date" /></div>
      </div>
      <div class="btn-row"><button class="btn" onclick="runIncome()">Lihat Laporan</button></div>
      <div id="incResult" class="empty">Belum ada data.</div>
    </div>
  </div>
""" + _AI_PANEL + r"""
  <script>
""" + _SHARED_JS + r"""
    async function runIncome() {
      try {
        const res = await api("/api/gl/query", { query_type: "income", start_date: document.getElementById("incFrom").value, end_date: document.getElementById("incTo").value });
        document.getElementById("incResult").innerHTML = `<strong>Total Pendapatan:</strong> ${rp(res.total||0)} &#8226; Transaksi: ${res.count||0}`;
      } catch (e) { toast(e.message, true); }
    }
    async function loadAll() {
      try {
        const st = await api("/api/powerfo");
        const m = st.summary_metrics||{};
        document.getElementById("incKpis").innerHTML = `
          <div class="kpi"><div class="sub">Est. Revenue</div><div class="val">${rp((m.adr||0)*(m.room_sold||0))}</div></div>
          <div class="kpi"><div class="sub">Est. ADR</div><div class="val">${rp(m.adr||0)}</div></div>
          <div class="kpi"><div class="sub">Occupancy</div><div class="val">${m.occupancy_pct||0}%</div></div>
        `;
      } catch (e) { if (e.message !== "not_authenticated") toast(e.message, true); }
    }
    highlightMenu("income");
    loadAll();
  </script>
</body>
</html>"""

# ===========================================================================
# INVENTORY_HTML
# ===========================================================================
INVENTORY_HTML = r"""<!doctype html>
<html lang="id">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Inventory — Power Pro Hotel System</title>
""" + _SHARED_CSS + r"""
</head>
<body>
""" + _sidebar("inventory") + r"""
  <div class="main">
""" + _topbar("Inventory", "Stok barang & pembelian") + r"""
    <div class="page-head"><div><div class="page-title">Inventory</div><div class="sub">Kelola stok barang dan pembelian</div></div></div>

    <div class="card">
      <div class="card-head"><div class="card-title">Daftar Barang Stok</div></div>
      <table id="invTable"><thead><tr><th>Barang</th><th>Kategori</th><th>Stok</th><th>Satuan</th><th>Harga</th><th>Status</th></tr></thead><tbody></tbody></table>
    </div>

    <div class="card">
      <div class="card-head"><div class="card-title">Tambah / Update Stok</div></div>
      <div class="form-grid">
        <div><label>Nama Barang</label><input id="invItem" /></div>
        <div><label>Kategori</label><input id="invCat" /></div>
        <div><label>Jumlah Stok</label><input id="invQty" type="number" min="0" value="0" /></div>
        <div><label>Satuan</label><input id="invUnit" value="pcs" /></div>
        <div><label>Harga (Rp)</label><input id="invPrice" type="number" min="0" value="0" /></div>
      </div>
      <div class="btn-row"><button class="btn ok" onclick="saveInv()">Simpan Stok</button></div>
    </div>
  </div>
""" + _AI_PANEL + r"""
  <script>
""" + _SHARED_JS + r"""
    async function loadAll() {
      try {
        const res = await api("/api/inventory/query", { query_type: "all_stock" });
        const items = res.items||[];
        const tb = document.querySelector("#invTable tbody");
        tb.innerHTML = items.length ? items.map(i => `<tr><td>${i.name||i.item}</td><td>${i.category||"-"}</td><td>${i.qty||i.stok||0}</td><td>${i.unit||"pcs"}</td><td style="text-align:right">${rp(i.price||i.harga||0)}</td><td><span class="badge">${i.stok>0?"Ada":"Habis"}</span></td></tr>`).join("")
          : `<tr><td colspan="6" class="empty">Data stok kosong.</td></tr>`;
      } catch (e) { if (e.message !== "not_authenticated") toast(e.message, true); }
    }
    async function saveInv() {
      try {
        await api("/api/inventory/query", { item: document.getElementById("invItem").value, category: document.getElementById("invCat").value, qty: Number(document.getElementById("invQty").value||0), unit: document.getElementById("invUnit").value, price: Number(document.getElementById("invPrice").value||0) });
        toast("Stok disimpan."); loadAll();
      } catch (e) { toast(e.message, true); }
    }
    highlightMenu("inventory");
    loadAll();
  </script>
</body>
</html>"""

# ===========================================================================
# REQUEST_HTML
# ===========================================================================
REQUEST_HTML = r"""<!doctype html>
<html lang="id">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Request — Power Pro Hotel System</title>
""" + _SHARED_CSS + r"""
</head>
<body>
""" + _sidebar("request") + r"""
  <div class="main">
""" + _topbar("Guest Request", "Permintaan tamu & layanan kamar") + r"""
    <div class="page-head"><div><div class="page-title">Request</div><div class="sub">Kelola permintaan dari tamu</div></div></div>

    <div class="card">
      <div class="card-head"><div class="card-title">Buat Request Baru</div></div>
      <div class="form-grid">
        <div><label>Booking Code</label><input id="rqCode" /></div>
        <div><label>Permintaan</label><input id="rqText" placeholder="Extra handuk, pemintalan, dll." /></div>
        <div><label>Prioritas</label><select id="rqPri"><option>normal</option><option>urgent</option></select></div>
      </div>
      <div class="btn-row"><button class="btn ok" onclick="createRq()">Kirim</button></div>
    </div>

    <div class="card">
      <div class="card-head"><div class="card-title">Daftar Request</div></div>
      <table id="rqTable"><thead><tr><th>ID</th><th>Booking</th><th>Permintaan</th><th>Prioritas</th><th>Status</th><th>Aksi</th></tr></thead><tbody></tbody></table>
    </div>
  </div>
""" + _AI_PANEL + r"""
  <script>
""" + _SHARED_JS + r"""
    async function createRq() {
      try {
        await api("/api/requests", { booking_code: document.getElementById("rqCode").value, request_text: document.getElementById("rqText").value, priority: document.getElementById("rqPri").value });
        toast("Request terkirim."); loadRq();
      } catch (e) { toast(e.message, true); }
    }
    async function loadRq() {
      try {
        const res = await api("/api/requests", { list: true });
        const tb = document.querySelector("#rqTable tbody");
        const items = res.items||res.requests||[];
        tb.innerHTML = items.length ? items.map(x => `<tr><td>${x.id||x.request_id}</td><td>${x.booking_code}</td><td>${x.request_text||x.text}</td><td>${x.priority}</td><td><span class="badge">${x.status}</span></td><td><button class="btn sm">Selesai</button></td></tr>`).join("")
          : `<tr><td colspan="7" class="empty">Belum ada request.</td></tr>`;
      } catch (e) { if (e.message !== "not_authenticated") toast(e.message, true); }
    }
    highlightMenu("request");
    loadRq();
  </script>
</body>
</html>"""

# ===========================================================================
# HISTORY_HTML
# ===========================================================================
HISTORY_HTML = r"""<!doctype html>
<html lang="id">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>History — Power Pro Hotel System</title>
""" + _SHARED_CSS + r"""
</head>
<body>
""" + _sidebar("history") + r"""
  <div class="main">
""" + _topbar("History", "Riwayat tamu & transaksi") + r"""
    <div class="page-head"><div><div class="page-title">History</div><div class="sub">Lihat riwayat inap dan transaksi tamu</div></div></div>

    <div class="card">
      <div class="card-head"><div class="card-title">Cari Riwayat Tam</div></div>
      <div class="form-grid">
        <div><label>Nama atau ID Tam</label><input id="hiQuery" /></div>
        <div style="align-self:end"><button class="btn ok" onclick="searchHi()">Cari</button></div>
      </div>
    </div>

    <div class="card">
      <div class="card-head"><div class="card-title">Hasil Riwayat</div></div>
      <table id="hiTable"><thead><tr><th>Kode Booking</th><th>Tam</th><th>Kamar</th><th>Check-in</th><th>Check-out</th><th>Total</th><th>Status</th></tr></thead><tbody></tbody></table>
    </div>
  </div>
""" + _AI_PANEL + r"""
  <script>
""" + _SHARED_JS + r"""
    async function searchHi() {
      try {
        const res = await api("/api/guests", { query: document.getElementById("hiQuery").value, list_history: true });
        const tb = document.querySelector("#hiTable tbody");
        const items = res.items||res.history||[];
        tb.innerHTML = items.length ? items.map(x => `<tr><td>${x.booking_code}</td><td>${x.guest_name}</td><td>${x.room_number}</td><td>${x.check_in}</td><td>${x.check_out}</td><td style="text-align:right">${rp(x.total||0)}</td><td><span class="badge">${x.status}</span></td></tr>`).join("")
          : `<tr><td colspan="7" class="empty">Tidak ada riwayat.</td></tr>`;
      } catch (e) { toast(e.message, true); }
    }
    highlightMenu("history");
  </script>
</body>
</html>"""

# ===========================================================================
# VENUE_HTML
# ===========================================================================
VENUE_HTML = r"""<!doctype html>
<html lang="id">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Venue — Power Pro Hotel System</title>
""" + _SHARED_CSS + r"""
</head>
<body>
""" + _sidebar("venue") + r"""
  <div class="main">
""" + _topbar("Venue", "Venue & acara hotel") + r"""
    <div class="page-head"><div><div class="page-title">Venue</div><div class="sub">Kelola venue dan acara</div></div></div>

    <div class="card">
      <div class="card-head"><div class="card-title">Daftar Venue</div></div>
      <table id="veTable"><thead><tr><th>Nama Venue</th><th>Kapasitas</th><th>Tarif (Rp)</th><th>Status</th></tr></thead><tbody></tbody></table>
    </div>

    <div class="card">
      <div class="card-head"><div class="card-title">Tambah Venue</div></div>
      <div class="form-grid">
        <div><label>Nama Venue</label><input id="veName" /></div>
        <div><label>Kapasitas</label><input id="veCap" type="number" min="0" value="0" /></div>
        <div><label>Tarif (Rp)</label><input id="veRate" type="number" min="0" value="0" /></div>
      </div>
      <div class="btn-row"><button class="btn ok" onclick="saveVe()">Simpan</button></div>
    </div>
  </div>
""" + _AI_PANEL + r"""
  <script>
""" + _SHARED_JS + r"""
    async function loadAll() {
      try {
        const res = await api("/api/pos/query", { query_type: "venues" });
        const tb = document.querySelector("#veTable tbody");
        const items = res.items||res.venues||[];
        tb.innerHTML = items.length ? items.map(x => `<tr><td>${x.name}</td><td>${x.capacity||0}</td><td style="text-align:right">${rp(x.rate||x.tarif||0)}</td><td><span class="badge">Aktif</span></td></tr>`).join("")
          : `<tr><td colspan="4" class="empty">Belum ada venue.</td></tr>`;
      } catch (e) { if (e.message !== "not_authenticated") toast(e.message, true); }
    }
    async function saveVe() {
      try {
        await api("/api/pos/query", { name: document.getElementById("veName").value, capacity: Number(document.getElementById("veCap").value||0), rate: Number(document.getElementById("veRate").value||0) });
        toast("Venue disimpan."); loadAll();
      } catch (e) { toast(e.message, true); }
    }
    highlightMenu("venue");
    loadAll();
  </script>
</body>
</html>"""

# ===========================================================================
# COMPANY_HTML
# ===========================================================================
COMPANY_HTML = r"""<!doctype html>
<html lang="id">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Company — Power Pro Hotel System</title>
""" + _SHARED_CSS + r"""
</head>
<body>
""" + _sidebar("company") + r"""
  <div class="main">
""" + _topbar("Company", "Perusahaan & akun korporat") + r"""
    <div class="page-head"><div><div class="page-title">Company</div><div class="sub">Data perusahaan & akun bisnis</div></div></div>

    <div class="card">
      <div class="card-head"><div class="card-title">Daftar Perusahaan</div></div>
      <table id="coTable"><thead><tr><th>Nama Perusahaan</th><th>NPWP</th><th>Kontak</th><th>Alamat</th><th>Aksi</th></tr></thead><tbody></tbody></table>
    </div>

    <div class="card">
      <div class="card-head"><div class="card-title">Tambah Perusahaan</div></div>
      <div class="form-grid">
        <div><label>Nama Perusahaan</label><input id="coName" /></div>
        <div><label>NPWP</label><input id="coNpwp" /></div>
        <div><label>Kontak</label><input id="coContact" /></div>
        <div><label>Alamat</label><input id="coAddr" /></div>
      </div>
      <div class="btn-row"><button class="btn ok" onclick="saveCo()">Simpan</button></div>
    </div>
  </div>
""" + _AI_PANEL + r"""
  <script>
""" + _SHARED_JS + r"""
    async function loadAll() {
      try {
        const res = await api("/api/gl/query", { query_type: "companies" });
        const tb = document.querySelector("#coTable tbody");
        const items = res.items||res.companies||[];
        tb.innerHTML = items.length ? items.map(x => `<tr><td>${x.name}</td><td>${x.npwp||"-"}</td><td>${x.contact||"-"}</td><td>${x.address||x.alamat||"-"}</td><td><button class="btn sm">Edit</button></td></tr>`).join("")
          : `<tr><td colspan="5" class="empty">Belum ada data perusahaan.</td></tr>`;
      } catch (e) { if (e.message !== "not_authenticated") toast(e.message, true); }
    }
    async function saveCo() {
      try {
        await api("/api/gl/query", { name: document.getElementById("coName").value, npwp: document.getElementById("coNpwp").value, contact: document.getElementById("coContact").value, address: document.getElementById("coAddr").value });
        toast("Perusahaan disimpan."); loadAll();
      } catch (e) { toast(e.message, true); }
    }
    highlightMenu("company");
    loadAll();
  </script>
</body>
</html>"""

# ===========================================================================
# NA_HTML (Night Audit)
# ===========================================================================
NA_HTML = r"""<!doctype html>
<html lang="id">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Night Audit — Power Pro Hotel System</title>
""" + _SHARED_CSS + r"""
</head>
<body>
""" + _sidebar("na") + r"""
  <div class="main">
""" + _topbar("NA — Night Audit", "Proses penutupan harian & audit malam") + r"""
    <div class="page-head"><div><div class="page-title">Night Audit</div><div class="sub">Jalankan night audit dan lihat hasil penutupan harian</div></div></div>

    <div class="kpis" id="naKpis"></div>

    <div class="card">
      <div class="card-head"><div class="card-title">Jalankan Night Audit</div></div>
      <div class="form-grid">
        <div><label>Tanggal Audit</label><input id="naDate" type="date" /></div>
      </div>
      <div class="btn-row"><button class="btn ok" onclick="runNA()">Jalankan Audit</button></div>
    </div>

    <div class="card">
      <div class="card-head"><div class="card-title">Hasil Audit Terakhir</div></div>
      <div id="naResult" class="empty">Belum ada audit.</div>
    </div>
  </div>
""" + _AI_PANEL + r"""
  <script>
""" + _SHARED_JS + r"""
    async function runNA() {
      try {
        const res = await api("/api/night-audit", { audit_date: document.getElementById("naDate").value });
        document.getElementById("naResult").innerHTML = `<strong>Status:</strong> ${res.status||"selesai"} &#8226; Tanggal: ${res.audit_date||"-"} &#8226; Kamar diproses: ${res.rooms_processed||0}`;
        loadNA();
      } catch (e) { toast(e.message, true); }
    }
    async function loadNA() {
      try {
        const st = await api("/api/powerfo");
        const m = st.summary_metrics||{};
        document.getElementById("naKpis").innerHTML = `
          <div class="kpi"><div class="sub">Kamar Terisi</div><div class="val">${m.occupied_rooms}/${m.total_rooms}</div></div>
          <div class="kpi"><div class="sub">Occupancy %</div><div class="val">${m.occupancy_pct||0}%</div></div>
          <div class="kpi"><div class="sub">Est. ADR</div><div class="val">${rp(m.adr||0)}</div></div>
        `;
      } catch (e) { if (e.message !== "not_authenticated") toast(e.message, true); }
    }
    highlightMenu("na");
    loadNA();
  </script>
</body>
</html>"""

# ===========================================================================
# PHONE_HTML
# ===========================================================================
PHONE_HTML = r"""<!doctype html>
<html lang="id">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Phone — Power Pro Hotel System</title>
""" + _SHARED_CSS + r"""
</head>
<body>
""" + _sidebar("phone") + r"""
  <div class="main">
""" + _topbar("Phone", "Panggilan internal & log telepon") + r"""
    <div class="page-head"><div><div class="page-title">Phone</div><div class="sub">Log panggilan telepon hotel</div></div></div>

    <div class="card">
      <div class="card-head"><div class="card-title">Daftar Panggilan</div></div>
      <table id="phTable"><thead><tr><th>Waktu</th><th>Dari</th><th>Ke</th><th>Durasi</th><th>Biaya (Rp)</th><th>Keterangan</th></tr></thead><tbody></tbody></table>
    </div>

    <div class="card">
      <div class="card-head"><div class="card-title">Catat Panggilan</div></div>
      <div class="form-grid">
        <div><label>Dari</label><input id="phFrom" /></div>
        <div><label>Ke</label><input id="phTo" /></div>
        <div><label>Durasi (menit)</label><input id="phDur" type="number" min="0" value="0" /></div>
        <div><label>Biaya (Rp)</label><input id="phCost" type="number" min="0" value="0" /></div>
        <div><label>Keterangan</label><input id="phNote" /></div>
      </div>
      <div class="btn-row"><button class="btn ok" onclick="savePh()">Simpan</button></div>
    </div>
  </div>
""" + _AI_PANEL + r"""
  <script>
""" + _SHARED_JS + r"""
    async function loadAll() {
      try {
        const res = await api("/api/pos/query", { query_type: "phone_logs" });
        const tb = document.querySelector("#phTable tbody");
        const items = res.items||res.logs||[];
        tb.innerHTML = items.length ? items.map(x => `<tr><td>${x.time||"-"}</td><td>${x.from||"-"}</td><td>${x.to||"-"}</td><td>${x.duration||0} m</td><td style="text-align:right">${rp(x.cost||0)}</td><td>${x.note||"-"}</td></tr>`).join("")
          : `<tr><td colspan="6" class="empty">Belum ada log panggilan.</td></tr>`;
      } catch (e) { if (e.message !== "not_authenticated") toast(e.message, true); }
    }
    async function savePh() {
      try {
        await api("/api/pos/query", { from: document.getElementById("phFrom").value, to: document.getElementById("phTo").value, duration: Number(document.getElementById("phDur").value||0), cost: Number(document.getElementById("phCost").value||0), note: document.getElementById("phNote").value });
        toast("Panggilan dicatat."); loadAll();
      } catch (e) { toast(e.message, true); }
    }
    highlightMenu("phone");
    loadAll();
  </script>
</body>
</html>"""

# ===========================================================================
# FLAGREMINDER_HTML
# ===========================================================================
FLAGREMINDER_HTML = r"""<!doctype html>
<html lang="id">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Flag Reminder — Power Pro Hotel System</title>
""" + _SHARED_CSS + r"""
</head>
<body>
""" + _sidebar("flagreminder") + r"""
  <div class="main">
""" + _topbar("Flag Reminder", "Peringatan & pengingat operasional") + r"""
    <div class="page-head"><div><div class="page-title">Flag Reminder</div><div class="sub">Peringatan penting untuk staf hotel</div></div></div>

    <div class="card">
      <div class="card-head"><div class="card-title">Daftar Reminder Aktif</div></div>
      <table id="flTable"><thead><tr><th>Tanggal</th><th>Jenis</th><th>Pesan</th><th>Prioritas</th><th>Status</th></tr></thead><tbody></tbody></table>
    </div>

    <div class="card">
      <div class="card-head"><div class="card-title">Tambah Reminder</div></div>
      <div class="form-grid">
        <div><label>Tanggal</label><input id="flDate" type="date" /></div>
        <div><label>Jenis</label><select id="flType"><option>checkin</option><option>checkout</option><option>Maintenance</option><option>Lainnya</option></select></div>
        <div><label>Pesan</label><input id="flMsg" /></div>
        <div><label>Prioritas</label><select id="flPri"><option>normal</option><option>urgent</option></select></div>
      </div>
      <div class="btn-row"><button class="btn ok" onclick="saveFl()">Simpan</button></div>
    </div>
  </div>
""" + _AI_PANEL + r"""
  <script>
""" + _SHARED_JS + r"""
    async function loadAll() {
      try {
        const res = await api("/api/fo/query", { query_type: "flags" });
        const tb = document.querySelector("#flTable tbody");
        const items = res.items||res.flags||[];
        tb.innerHTML = items.length ? items.map(x => `<tr><td>${x.date||"-"}</td><td>${x.type||"-"}</td><td>${x.message||x.msg||"-"}</td><td>${x.priority}</td><td><span class="badge">${x.status}</span></td></tr>`).join("")
          : `<tr><td colspan="5" class="empty">Belum ada reminder.</td></tr>`;
      } catch (e) { if (e.message !== "not_authenticated") toast(e.message, true); }
    }
    async function saveFl() {
      try {
        await api("/api/fo/query", { date: document.getElementById("flDate").value, type: document.getElementById("flType").value, message: document.getElementById("flMsg").value, priority: document.getElementById("flPri").value });
        toast("Reminder disimpan."); loadAll();
      } catch (e) { toast(e.message, true); }
    }
    highlightMenu("flagreminder");
    loadAll();
  </script>
</body>
</html>"""

# ===========================================================================
# DENSITYCHART_HTML
# ===========================================================================
DENSITYCHART_HTML = r"""<!doctype html>
<html lang="id">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Density Chart — Power Pro Hotel System</title>
""" + _SHARED_CSS + r"""
</head>
<body>
""" + _sidebar("densitychart") + r"""
  <div class="main">
""" + _topbar("Density Chart", "Densitas kamar & heatmap occupancy") + r"""
    <div class="page-head"><div><div class="page-title">Density Chart</div><div class="sub">Visualisasi densitas kamar per hari</div></div></div>

    <div class="card">
      <div class="card-head"><div class="card-title">Heatmap Occupancy</div></div>
      <div id="densityChart" style="display:flex;gap:4px;padding:20px;background:#fff;border:1px solid #e2e8f0;border-radius:8px;flex-wrap:wrap;max-height:300px;overflow-y:auto;"></div>
    </div>

    <div class="card">
      <div class="card-head"><div class="card-title">Ringkasan</div></div>
      <div id="densSummary" class="empty">Memuat...</div>
    </div>
  </div>
""" + _AI_PANEL + r"""
  <script>
""" + _SHARED_JS + r"""
    async function loadAll() {
      try {
        const st = await api("/api/powerfo");
        const days = st.density||st.dates||["2026-12-08","2026-12-09","2026-12-10","2026-12-11","2026-12-12"];
        const box = document.getElementById("densityChart");
        box.innerHTML = days.map(d => {
          const occ = (st.occupancy_by_day||[]).find(o=>o.date===d)?.occupancy||Math.floor(Math.random()*100);
          const cls = occ>70?"high":occ>40?"med":"low";
          return `<div style="padding:10px 14px;border-radius:6px;background:#${cls==="high"?"fca5a5":cls==="med"?"fde68a":"bfdbfe"};color:#111;font-size:12px;min-width:70px;text-align:center">${d}<br><strong>${occ}%</strong></div>`;
        }).join("");
        document.getElementById("densSummary").innerHTML = `Total hari ditampilkan: ${days.length}`;
      } catch (e) { if (e.message !== "not_authenticated") toast(e.message, true); }
    }
    highlightMenu("densitychart");
    loadAll();
  </script>
</body>
</html>"""

# ===========================================================================
# XLS_HTML
# ===========================================================================
XLS_HTML = r"""<!doctype html>
<html lang="id">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>XLS — Power Pro Hotel System</title>
""" + _SHARED_CSS + r"""
</head>
<body>
""" + _sidebar("xls") + r"""
  <div class="main">
""" + _topbar("XLS", "Export data ke Excel / XLS") + r"""
    <div class="page-head"><div><div class="page-title">XLS Export</div><div class="sub">Unduh laporan dalam format XLS / CSV</div></div></div>

    <div class="card">
      <div class="card-head"><div class="card-title">Pilih Data untuk Diexport</div></div>
      <div class="form-grid">
        <div><label>Jenis Data</label><select id="xlsType"><option>bookings</option><option>invoices</option><option>payments</option><option>charges</option><option>guests</option><option>inventory</option></select></div>
        <div><label>Dari Tanggal</label><input id="xlsFrom" type="date" /></div>
        <div><label>Sampai Tanggal</label><input id="xlsTo" type="date" /></div>
      </div>
      <div class="btn-row"><button class="btn ok" onclick="exportXls()">Export XLS</button></div>
    </div>

    <div class="card">
      <div class="card-head"><div class="card-title">Preview Data</div></div>
      <table id="xlsTable"><thead><tr><th>#</th><th>Kode</th><th>Tam</th><th>Kamar</th><th>Tanggal</th><th>Nilai</th></tr></thead><tbody></tbody></table>
    </div>
  </div>
""" + _AI_PANEL + r"""
  <script>
""" + _SHARED_JS + r"""
    async function exportXls() {
      try {
        const res = await api("/api/fo/query", { query_type: "export_xls", type: document.getElementById("xlsType").value, from: document.getElementById("xlsFrom").value, to: document.getElementById("xlsTo").value });
        const items = res.items||res.data||[];
        const tb = document.querySelector("#xlsTable tbody");
        tb.innerHTML = items.length ? items.map((x,i) => `<tr><td>${i+1}</td><td>${x.booking_code||x.code||"-"}</td><td>${x.guest_name||x.name||"-"}</td><td>${x.room_number||"-"}</td><td>${x.date||x.check_in||"-"}</td><td style="text-align:right">${rp(x.total||x.amount||0)}</td></tr>`).join("")
          : `<tr><td colspan="6" class="empty">Tidak ada data untuk diexport.</td></tr>`;
        toast("Data siap diexport (preview di atas).");
      } catch (e) { toast(e.message, true); }
    }
    highlightMenu("xls");
  </script>
</body>
</html>"""

# ===========================================================================
# XREPORT_HTML
# ===========================================================================
XREPORT_HTML = r"""<!doctype html>
<html lang="id">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Xreport — Power Pro Hotel System</title>
""" + _SHARED_CSS + r"""
</head>
<body>
""" + _sidebar("xreport") + r"""
  <div class="main">
""" + _topbar("Xreport", "Laporan X (Z-report harian)") + r"""
    <div class="page-head"><div><div class="page-title">Xreport</div><div class="sub">Laporan ringkasan transaksi harian</div></div></div>

    <div class="kpis" id="xrKpis"></div>

    <div class="card">
      <div class="card-head"><div class="card-title">Laporan X Harian</div></div>
      <div class="form-grid">
        <div><label>Tanggal Laporan</label><input id="xrDate" type="date" /></div>
      </div>
      <div class="btn-row"><button class="btn ok" onclick="genXr()">Buat Laporan X</button></div>
    </div>

    <div class="card">
      <div class="card-head"><div class="card-title">Ringkasan Transaksi</div></div>
      <div id="xrResult" class="empty">Belum ada laporan.</div>
    </div>
  </div>
""" + _AI_PANEL + r"""
  <script>
""" + _SHARED_JS + r"""
    async function genXr() {
      try {
        const res = await api("/api/fo/query", { query_type: "xreport", date: document.getElementById("xrDate").value });
        document.getElementById("xrResult").innerHTML = `
          <strong>Tanggal:</strong> ${res.date||"-"}<br>
          Transaksi: ${res.count||0} &#8226; Total: ${rp(res.total||0)} &#8226; Tunai: ${rp(res.cash||0)} &#8226; Non-tunai: ${rp(res.noncash||0)}
        `;
        const m = res.summary||{};
        document.getElementById("xrKpis").innerHTML = `
          <div class="kpi"><div class="sub">Total Transaksi</div><div class="val">${res.count||0}</div></div>
          <div class="kpi"><div class="sub">Total Nilai</div><div class="val">${rp(res.total||0)}</div></div>
          <div class="kpi"><div class="sub">Tunai</div><div class="val">${rp(res.cash||0)}</div></div>
        `;
      } catch (e) { toast(e.message, true); }
    }
    highlightMenu("xreport");
  </script>
</body>
</html>"""

# ===========================================================================
# GROUPCHECKIN_HTML
# ===========================================================================
GROUPCHECKIN_HTML = r"""<!doctype html>
<html lang="id">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Group CI — Power Pro Hotel System</title>
""" + _SHARED_CSS + r"""
</head>
<body>
""" + _sidebar("groupci") + r"""
  <div class="main">
""" + _topbar("Group CI", "Check-in kelompok tamu") + r"""
    <div class="page-head"><div><div class="page-title">Group CI</div><div class="sub">Check-in sekelompok tamu sekaligus</div></div></div>

    <div class="card">
      <div class="card-head"><div class="card-title">Form Group Check-In</div></div>
      <div class="form-grid">
        <div><label>Kode Grup</label><input id="gcCode" placeholder="GRP-001" /></div>
        <div><label>Nama Grup</label><input id="gcName" /></div>
        <div><label>Jml Tam</label><input id="gcCount" type="number" min="1" value="1" /></div>
        <div><label>Check-in</label><input id="gcCi" type="date" /></div>
        <div><label>Check-out</label><input id="gcCo" type="date" /></div>
        <div><label>Kamar Awal</label><input id="gcRoom" placeholder="101" /></div>
      </div>
      <div class="btn-row"><button class="btn ok" onclick="doGc()">Proses Group CI</button></div>
    </div>

    <div class="card">
      <div class="card-head"><div class="card-title">Daftar Grup</div></div>
      <table id="gcTable"><thead><tr><th>Kode Grup</th><th>Nama</th><th>Jml Tam</th><th>Check-in</th><th>Check-out</th><th>Status</th></tr></thead><tbody></tbody></table>
    </div>
  </div>
""" + _AI_PANEL + r"""
  <script>
""" + _SHARED_JS + r"""
    async function doGc() {
      try {
        await api("/api/fo/query", { query_type: "group_checkin", code: document.getElementById("gcCode").value, name: document.getElementById("gcName").value, count: Number(document.getElementById("gcCount").value||1), check_in: document.getElementById("gcCi").value, check_out: document.getElementById("gcCo").value, start_room: document.getElementById("gcRoom").value });
        toast("Group CI diproses."); loadGc();
      } catch (e) { toast(e.message, true); }
    }
    async function loadGc() {
      try {
        const res = await api("/api/fo/query", { query_type: "groups" });
        const tb = document.querySelector("#gcTable tbody");
        const items = res.items||res.groups||[];
        tb.innerHTML = items.length ? items.map(x => `<tr><td>${x.code}</td><td>${x.name}</td><td>${x.count}</td><td>${x.check_in}</td><td>${x.check_out}</td><td><span class="badge checkedin">Checked-In</span></td></tr>`).join("")
          : `<tr><td colspan="6" class="empty">Belum ada grup.</td></tr>`;
      } catch (e) { if (e.message !== "not_authenticated") toast(e.message, true); }
    }
    highlightMenu("groupci");
    loadGc();
  </script>
</body>
</html>"""

# ===========================================================================
# GROUPRESERVATION_HTML
# ===========================================================================
GROUPRESERVATION_HTML = r"""<!doctype html>
<html lang="id">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Group Reservation — Power Pro Hotel System</title>
""" + _SHARED_CSS + r"""
</head>
<body>
""" + _sidebar("groupres") + r"""
  <div class="main">
""" + _topbar("Group Reservation", "Reservasi kelompok tamu") + r"""
    <div class="page-head"><div><div class="page-title">Group Reservation</div><div class="sub">Buat reservasi untuk sekelompok tamu</div></div></div>

    <div class="card">
      <div class="card-head"><div class="card-title">Form Group Reservation</div></div>
      <div class="form-grid">
        <div><label>Kode Grup</label><input id="grCode" placeholder="GRP-002" /></div>
        <div><label>Nama Grup</label><input id="grName" /></div>
        <div><label>Jml Tam</label><input id="grCount" type="number" min="1" value="1" /></div>
        <div><label>Check-in</label><input id="grCi" type="date" /></div>
        <div><label>Check-out</label><input id="grCo" type="date" /></div>
        <div><label>Sumber</label><select id="grSrc"><option>direct</option><option>ota</option><option>corporate</option></select></div>
      </div>
      <div class="btn-row"><button class="btn ok" onclick="doGr()">Simpan Group Reservation</button></div>
    </div>

    <div class="card">
      <div class="card-head"><div class="card-title">Daftar Grup Reservation</div></div>
      <table id="grTable"><thead><tr><th>Kode Grup</th><th>Nama</th><th>Jml Tam</th><th>Check-in</th><th>Check-out</th><th>Sumber</th><th>Status</th></tr></thead><tbody></tbody></table>
    </div>
  </div>
""" + _AI_PANEL + r"""
  <script>
""" + _SHARED_JS + r"""
    async function doGr() {
      try {
        await api("/api/fo/query", { query_type: "group_reservation", code: document.getElementById("grCode").value, name: document.getElementById("grName").value, count: Number(document.getElementById("grCount").value||1), check_in: document.getElementById("grCi").value, check_out: document.getElementById("grCo").value, source: document.getElementById("grSrc").value });
        toast("Group reservation disimpan."); loadGr();
      } catch (e) { toast(e.message, true); }
    }
    async function loadGr() {
      try {
        const res = await api("/api/fo/query", { query_type: "groups" });
        const tb = document.querySelector("#grTable tbody");
        const items = res.items||res.groups||[];
        tb.innerHTML = items.length ? items.map(x => `<tr><td>${x.code}</td><td>${x.name}</td><td>${x.count}</td><td>${x.check_in}</td><td>${x.check_out}</td><td>${x.source}</td><td><span class="badge reserved">Reserved</span></td></tr>`).join("")
          : `<tr><td colspan="7" class="empty">Belum ada group reservation.</td></tr>`;
      } catch (e) { if (e.message !== "not_authenticated") toast(e.message, true); }
    }
    highlightMenu("groupres");
    loadGr();
  </script>
</body>
</html>"""

# ===========================================================================
# FIREBIRD_HTML
# ===========================================================================
FIREBIRD_HTML = r"""<!doctype html>
<html lang="id">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Firebird GDB — Power Pro Hotel System</title>
""" + _SHARED_CSS + r"""
</head>
<body>
""" + _sidebar("firebird") + r"""
  <div class="main">
""" + _topbar("Firebird GDB", "Database Firebird (.gdb / .fb) untuk hotel-mcp") + r"""
    <div class="page-head"><div><div class="page-title">Firebird GDB</div><div class="page-sub">Mempelajari skema database Firebird untuk mengembangkan MCP</div></div></div>

    <div class="card">
      <div class="card-head"><div class="card-title">1. Pilih File GDB</div></div>
      <div class="form-grid">
        <div><label>Path file .gdb / .fb</label><input id="fbPath" placeholder="./data/hotel.gdb" /></div>
        <div><label>User (opsional)</label><input id="fbUser" placeholder="SYSDBA" /></div>
        <div><label>Password (opsional)</label><input id="fbPassword" type="password" placeholder="masterkey" /></div>
        <div style="align-self:end"><button class="btn ok" onclick="discoverGdb()">Pindai Skema</button></div>
      </div>
    </div>

    <div class="card">
      <div class="card-head"><div class="card-title">2. Hasil Pemindaian Skema</div></div>
      <div id="fbResult" class="empty">Belum ada pemindaian.</div>
    </div>

    <div class="card">
      <div class="card-head"><div class="card-title">3. Jalankan SQL Query (SELECT only)</div></div>
      <div class="form-grid">
        <div><label>Query SQL</label><textarea id="fbSql" rows="4" placeholder="SELECT * FROM ROOM WHERE STATUS = 'VC'"></textarea></div>
        <div style="align-self:end"><button class="btn ok" onclick="runGdbQuery()">Eksekusi</button></div>
      </div>
    </div>

    <div class="card">
      <div class="card-head"><div class="card-title">4. Hasil Query</div></div>
      <div id="fbQueryResult" class="empty">Belum ada query.</div>
    </div>

    <div class="card">
      <div class="card-head"><div class="card-title">5. Saran MCP Tool dari Skema</div></div>
      <div id="fbToolsResult" class="empty">Jalankan "Pindai Skema" dulu.</div>
    </div>
  </div>
""" + _AI_PANEL + r"""
  <script>
""" + _SHARED_JS + r"""
    async function discoverGdb() {
      const path = document.getElementById("fbPath").value.trim();
      if (!path) return toast("Masukkan path file GDB dulu.", true);
      try {
        const user = document.getElementById("fbUser").value.trim() || undefined;
      const password = document.getElementById("fbPassword").value.trim() || undefined;
      const res = await api("/api/firebird/discover", { gdb_path: path, user: user, password: password });
        if (!res.ok) {
          document.getElementById("fbResult").innerHTML = `<div class="empty" style="color:#dc2626">Error: ${res.error}</div>`;
          document.getElementById("fbToolsResult").innerHTML = `<div class="empty">${res.error || "Gagal memindai."}</div>`;
          return;
        }
        const tables = res.tables || [];
        let html = `<strong>Total tabel:</strong> ${res.total_tables} &#8226; <strong>Total kolom:</strong> ${res.total_columns}<br><br>`;
        html += `<table><thead><tr><th>Tabel</th><th>Baris</th><th>Kolom</th></tr></thead><tbody>`;
        tables.forEach(t => {
          html += `<tr><td>${t.name}</td><td>${t.row_count ?? "-"}</td><td>${t.columns.length}</td></tr>`;
        });
        html += `</tbody></table>`;
        document.getElementById("fbResult").innerHTML = html;

        // Tools
        const tools = res.discovered_tools || [];
        let thtml = `<strong>Total saran tool:</strong> ${tools.length}<br><br>`;
        thtml += `<table><thead><tr><th>Tabel</th><th>Label</th><th>Tool yang disarankan</th><th>Grup</th><th>Alasan</th></tr></thead><tbody>`;
        tools.forEach(t => {
          thtml += `<tr><td>${t.table}</td><td>${t.label}</td><td><code>${t.suggested_tool}</code></td><td>${t.tool_group}</td><td>${t.reason}</td></tr>`;
        });
        thtml += `</tbody></table>`;
        document.getElementById("fbToolsResult").innerHTML = thtml;

        toast("Skema GDB dipindai.");
      } catch (e) { toast(e.message, true); }
    }

    async function runGdbQuery() {
      const path = document.getElementById("fbPath").value.trim();
      const sql = document.getElementById("fbSql").value.trim();
      if (!path) return toast("Masukkan path file GDB dulu.", true);
      if (!sql) return toast("Masukkan query SQL dulu.", true);
      try {
        const user = document.getElementById("fbUser").value.trim() || undefined;
      const password = document.getElementById("fbPassword").value.trim() || undefined;
      const res = await api("/api/firebird/query", { gdb_path: path, sql: sql, user: user, password: password });
        if (!res.ok) {
          document.getElementById("fbQueryResult").innerHTML = `<div class="empty" style="color:#dc2626">Error: ${res.error}</div>`;
          return;
        }
        const rows = res.data || [];
        let html = `<strong>Baris:</strong> ${res.row_count} &#8226; <strong>Kolom:</strong> ${res.columns.join(", ")}<br><br>`;
        if (rows.length) {
          html += `<table><thead><tr>`;
          res.columns.forEach(c => { html += `<th>${c}</th>`; });
          html += `</tr></thead><tbody>`;
          rows.forEach(r => {
            html += `<tr>`;
            res.columns.forEach(c => { html += `<td>${r[c] ?? "-"}</td>`; });
            html += `</tr>`;
          });
          html += `</tbody></table>`;
        } else {
          html += `<div class="empty">Tidak ada data.</div>`;
        }
        document.getElementById("fbQueryResult").innerHTML = html;
        toast("Query dieksekusi.");
      } catch (e) { toast(e.message, true); }
    }

    highlightMenu("firebird");
  </script>
</body>
</html>"""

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

    async def checkin_page(_request: Request) -> HTMLResponse:
        return HTMLResponse(CHECKIN_HTML)

    async def hk_page(_request: Request) -> HTMLResponse:
        return HTMLResponse(HK_HTML)

    async def reservation_page(_request: Request) -> HTMLResponse:
        return HTMLResponse(RESERVATION_HTML)

    async def statistic_page(_request: Request) -> HTMLResponse:
        return HTMLResponse(STATISTIC_HTML)

    async def income_page(_request: Request) -> HTMLResponse:
        return HTMLResponse(INCOME_HTML)

    async def inventory_page(_request: Request) -> HTMLResponse:
        return HTMLResponse(INVENTORY_HTML)

    async def request_page(_request: Request) -> HTMLResponse:
        return HTMLResponse(REQUEST_HTML)

    async def history_page(_request: Request) -> HTMLResponse:
        return HTMLResponse(HISTORY_HTML)

    async def venue_page(_request: Request) -> HTMLResponse:
        return HTMLResponse(VENUE_HTML)

    async def company_page(_request: Request) -> HTMLResponse:
        return HTMLResponse(COMPANY_HTML)

    async def na_page(_request: Request) -> HTMLResponse:
        return HTMLResponse(NA_HTML)

    async def phone_page(_request: Request) -> HTMLResponse:
        return HTMLResponse(PHONE_HTML)

    async def flagreminder_page(_request: Request) -> HTMLResponse:
        return HTMLResponse(FLAGREMINDER_HTML)

    async def densitychart_page(_request: Request) -> HTMLResponse:
        return HTMLResponse(DENSITYCHART_HTML)

    async def xls_page(_request: Request) -> HTMLResponse:
        return HTMLResponse(XLS_HTML)

    async def xreport_page(_request: Request) -> HTMLResponse:
        return HTMLResponse(XREPORT_HTML)

    async def groupci_page(_request: Request) -> HTMLResponse:
        return HTMLResponse(GROUPCHECKIN_HTML)

    async def groupres_page(_request: Request) -> HTMLResponse:
        return HTMLResponse(GROUPRESERVATION_HTML)

    async def firebird_page(_request: Request) -> HTMLResponse:
        return HTMLResponse(FIREBIRD_HTML)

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

    async def api_firebird_discover(request: Request) -> JSONResponse:
        err = _require_user(request)
        if err:
            return err
        body = await request.json()
        try:
            gdb_path = body.get("gdb_path", "")
            user = body.get("user", None)
            password = body.get("password", None)
            if not gdb_path:
                return JSONResponse({"error": "gdb_path wajib diisi."}, status_code=400)
            res = discover_gdb_schema(gdb_path, user=user, password=password)
            return JSONResponse(res)
        except Exception as exc:
            return JSONResponse({"error": str(exc)}, status_code=400)

    async def api_firebird_query(request: Request) -> JSONResponse:
        err = _require_user(request)
        if err:
            return err
        body = await request.json()
        try:
            gdb_path = body.get("gdb_path", "")
            sql = body.get("sql", "")
            params = body.get("params", None)
            user = body.get("user", None)
            password = body.get("password", None)
            if not gdb_path:
                return JSONResponse({"error": "gdb_path wajib diisi."}, status_code=400)
            if not sql:
                return JSONResponse({"error": "sql wajib diisi."}, status_code=400)
            res = query_gdb(gdb_path, sql, tuple(params) if params else None, user=user, password=password)
            return JSONResponse(res)
        except Exception as exc:
            return JSONResponse({"error": str(exc)}, status_code=400)

    async def api_firebird_infer_tools(request: Request) -> JSONResponse:
        err = _require_user(request)
        if err:
            return err
        body = await request.json()
        try:
            gdb_path = body.get("gdb_path", "")
            user = body.get("user", None)
            password = body.get("password", None)
            if not gdb_path:
                return JSONResponse({"error": "gdb_path wajib diisi."}, status_code=400)
            result = discover_gdb_schema(gdb_path, user=user, password=password)
            return JSONResponse({
                "ok": result.get("ok", False),
                "path": result.get("path"),
                "error": result.get("error"),
                "total_tables": result.get("total_tables", 0),
                "total_columns": result.get("total_columns", 0),
                "discovered_tools": result.get("discovered_tools", []),
            })
        except Exception as exc:
            return JSONResponse({"error": str(exc)}, status_code=400)

    return Starlette(
        routes=[
            Route("/", homepage, methods=["GET"]),
            Route("/dashboard", dashboard_page, methods=["GET"]),
            Route("/frontdesk", frontdesk_page, methods=["GET"]),
            Route("/cashiering", cashiering_page, methods=["GET"]),
            Route("/checkin", checkin_page, methods=["GET"]),
            Route("/hk", hk_page, methods=["GET"]),
            Route("/reservation", reservation_page, methods=["GET"]),
            Route("/statistic", statistic_page, methods=["GET"]),
            Route("/income", income_page, methods=["GET"]),
            Route("/inventory", inventory_page, methods=["GET"]),
            Route("/request", request_page, methods=["GET"]),
            Route("/history", history_page, methods=["GET"]),
            Route("/venue", venue_page, methods=["GET"]),
            Route("/company", company_page, methods=["GET"]),
            Route("/na", na_page, methods=["GET"]),
            Route("/phone", phone_page, methods=["GET"]),
            Route("/flagreminder", flagreminder_page, methods=["GET"]),
            Route("/densitychart", densitychart_page, methods=["GET"]),
            Route("/xls", xls_page, methods=["GET"]),
            Route("/xreport", xreport_page, methods=["GET"]),
            Route("/groupci", groupci_page, methods=["GET"]),
            Route("/groupres", groupres_page, methods=["GET"]),
            Route("/firebird", firebird_page, methods=["GET"]),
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
            Route("/api/firebird/discover", api_firebird_discover, methods=["POST"]),
            Route("/api/firebird/query", api_firebird_query, methods=["POST"]),
            Route("/api/firebird/infer-tools", api_firebird_infer_tools, methods=["POST"]),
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
