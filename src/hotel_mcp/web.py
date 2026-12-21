"""hotel_mcp.web — Konsol Pengaturan Database & Pindai Skema.

Fitur login (sesi, halaman login, dashboard, frontdesk, cashiering, dst.) sudah
DIHAPUS. Yang tersisa:

    * MCP server (`hotel_mcp.server`) — jalankan via stdio / streamable-http,
      terhubung ke AI model apa saja yang mendukung MCP.
    * Pembacaan database — pengaturan database FO / POS / BO / custom,
      pindai skema (tabel, view, stored procedure, trigger, index, generator,
      ...), describe tabel, dan query SQL baca-saja.

Perubahan konfigurasi tanpa token dapat diaktifkan khusus untuk localhost.
Akses selain loopback tetap memerlukan bearer token admin.

Run with:
    .venv/bin/hotel-web --port 8850
"""

from __future__ import annotations

import argparse
import ipaddress
import os
from pathlib import Path

import uvicorn
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import HTMLResponse, JSONResponse
from starlette.routing import Route

from hotel_mcp.db_registry import (
    add_database,
    database_status,
    get_database,
    list_databases,
    public_database,
    remove_database,
)
from hotel_mcp.schema_scan import describe_database_table, run_read_query, scan_database_schema
from hotel_mcp.write_guard import require_admin_authorization

LOCAL_ADMIN_ENV = "HOTEL_MCP_LOCAL_ADMIN"


def _require_config_admin(request: Request) -> None:
    """Allow tokenless configuration only for explicitly enabled loopback access."""
    local_admin_enabled = os.getenv(LOCAL_ADMIN_ENV, "").strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }
    client_host = request.client.host if request.client else ""
    try:
        is_loopback = ipaddress.ip_address(client_host).is_loopback
    except ValueError:
        is_loopback = False

    if local_admin_enabled and is_loopback:
        return
    require_admin_authorization(request.headers.get("authorization"))


# ---------------------------------------------------------------------------
# HTML — Konsol Pengaturan Database (self-contained)
# ---------------------------------------------------------------------------

SETTINGS_HTML = r"""<!doctype html>
<html lang="id">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Hotel MCP — Pengaturan Database</title>
<style>
  * { box-sizing: border-box; font-family: system-ui, -apple-system, Segoe UI, Roboto, sans-serif; }
  html, body { margin: 0; background: #f1f5f9; color: #111827; }
  .wrap { max-width: 1080px; margin: 0 auto; padding: 22px 16px 60px; }
  header.top {
    background: linear-gradient(135deg, #2563eb, #06b6d4); color: #fff;
    padding: 18px 20px; border-radius: 12px; margin-bottom: 18px;
    display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 10px;
  }
  header.top h1 { font-size: 19px; margin: 0; letter-spacing: .3px; }
  header.top p { margin: 4px 0 0; font-size: 12.5px; opacity: .92; }
  .badge { background: rgba(255,255,255,.18); border: 1px solid rgba(255,255,255,.35);
    padding: 4px 10px; border-radius: 999px; font-size: 11.5px; font-weight: 700; }
  .card { background: #fff; border: 1px solid #e2e8f0; border-radius: 12px; padding: 16px 18px; margin-bottom: 16px; }
  .card h2 { font-size: 14.5px; margin: 0 0 4px; }
  .card .sub { font-size: 12px; color: #6b7280; margin: 0 0 12px; }
  table { width: 100%; border-collapse: collapse; font-size: 12.5px; }
  th { text-align: left; font-size: 11px; text-transform: uppercase; letter-spacing: .4px; color: #6b7280; padding: 8px 8px; border-bottom: 2px solid #e2e8f0; }
  td { padding: 9px 8px; border-bottom: 1px solid #f1f5f9; vertical-align: middle; }
  tr:hover td { background: #f8fafc; }
  .pill { display: inline-block; padding: 2px 9px; border-radius: 999px; font-size: 10.5px; font-weight: 800; }
  .pill.ok { background: #dcfce7; color: #166534; }
  .pill.warn { background: #fef9c3; color: #854d0e; }
  .pill.err { background: #fee2e2; color: #991b1b; }
  .pill.type { background: #e0e7ff; color: #3730a3; }
  form.grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(170px, 1fr)); gap: 10px; }
  label.f { font-size: 11px; font-weight: 700; color: #374151; display: block; margin-bottom: 3px; }
  input, select, textarea {
    width: 100%; padding: 8px 10px; border: 1px solid #cbd5e1; border-radius: 7px;
    font-size: 12.5px; background: #fff; color: #111827;
  }
  textarea { min-height: 90px; font-family: ui-monospace, Menlo, Consolas, monospace; font-size: 12px; }
  input:focus, select:focus, textarea:focus { outline: 2px solid #bfdbfe; border-color: #2563eb; }
  button {
    background: #2563eb; border: 1px solid #2563eb; color: #fff; border-radius: 7px;
    padding: 8px 14px; font-size: 12.5px; font-weight: 700; cursor: pointer;
  }
  button:hover { background: #1d4ed8; }
  button.ghost { background: #f1f5f9; border-color: #cbd5e1; color: #111827; }
  button.ghost:hover { background: #e2e8f0; }
  button.danger { background: #fff; border-color: #fca5a5; color: #b91c1c; }
  button.danger:hover { background: #fef2f2; }
  button.sm { padding: 4px 9px; font-size: 11.5px; }
  .row { display: flex; gap: 8px; flex-wrap: wrap; align-items: center; }
  .actions-cell { white-space: nowrap; }
  #toast {
    position: fixed; bottom: 18px; left: 50%; transform: translateX(-50%);
    background: #111827; color: #fff; padding: 10px 18px; border-radius: 9px;
    font-size: 12.5px; opacity: 0; pointer-events: none; transition: opacity .25s; z-index: 99;
    max-width: 90vw;
  }
  #toast.show { opacity: .96; }
  #toast.err { background: #991b1b; }
  .empty { color: #9ca3af; font-size: 12.5px; padding: 14px 0; text-align: center; }
  .schema-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: 8px; margin-bottom: 12px; }
  .stat { background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 9px; padding: 9px 11px; }
  .stat .n { font-size: 19px; font-weight: 800; color: #1e40af; }
  .stat .l { font-size: 10.5px; color: #6b7280; text-transform: uppercase; letter-spacing: .4px; }
  details.obj { border: 1px solid #e2e8f0; border-radius: 8px; margin-bottom: 6px; background: #fff; }
  details.obj summary { cursor: pointer; padding: 8px 11px; font-size: 12.5px; font-weight: 700; list-style: none; }
  details.obj summary::-webkit-details-marker { display: none; }
  details.obj summary::before { content: "▸ "; color: #2563eb; }
  details.obj[open] summary::before { content: "▾ "; }
  details.obj .body { padding: 4px 12px 12px; }
  code, .mono { font-family: ui-monospace, Menlo, Consolas, monospace; font-size: 11.5px; }
  .src { background: #0f172a; color: #e2e8f0; padding: 9px 11px; border-radius: 7px; overflow-x: auto; white-space: pre; font-size: 11px; margin-top: 6px; }
  h3.sec { font-size: 12px; text-transform: uppercase; letter-spacing: .5px; color: #6b7280; margin: 16px 0 8px; }
  .hint { background: #eff6ff; border: 1px solid #bfdbfe; color: #1e40af; border-radius: 8px; padding: 9px 12px; font-size: 12px; margin-top: 10px; }
  .hint code { background: #dbeafe; padding: 1px 5px; border-radius: 4px; }
</style>
</head>
<body>
<div class="wrap">

<header class="top">
  <div>
    <h1>Hotel MCP — Pengaturan Database</h1>
    <p>Kelola database Hotel A / B / C atau hotel lain, pindai skema, dan jalankan query SELECT.</p>
  </div>
  <span class="badge">MCP stdio / streamable-http &bull; AI model apa saja</span>
</header>

<div class="card">
  <h2>Database Terdaftar</h2>
  <p class="sub">Kelompokkan koneksi FO / POS / BO berdasarkan hotel. Kredensial tidak ditampilkan kembali.</p>
  <table>
    <thead>
      <tr><th>Hotel</th><th>Nama</th><th>Label</th><th>Tipe</th><th>Path / DSN</th><th>Status</th><th>Aksi</th></tr>
    </thead>
    <tbody id="dbRows"><tr><td colspan="7" class="empty">Memuat…</td></tr></tbody>
  </table>
</div>

<div class="card">
  <h2>Tambah / Ubah Database</h2>
  <p class="sub">Firebird bisa berupa file lokal atau DSN server, misalnya <code class="mono">db.example.com/3050:D:\\Data\\HOTEL.GDB</code>.</p>
  <form class="grid" id="dbForm" onsubmit="return saveDb(event)">
    <div><label class="f">Hotel</label><input id="fHotel" list="hotelOptions" placeholder="Hotel A / Hotel B / Hotel C"><datalist id="hotelOptions"><option value="Hotel A"><option value="Hotel B"><option value="Hotel C"></datalist></div>
    <div><label class="f">Nama (unik per hotel)</label><input id="fName" placeholder="fo / pos / ..." required pattern="[a-z0-9][a-z0-9_-]*"></div>
    <div><label class="f">Label</label><input id="fLabel" placeholder="Database HR"></div>
    <div><label class="f">Tipe</label>
      <select id="fType"><option value="sqlite">sqlite</option><option value="firebird">firebird</option></select>
    </div>
    <div><label class="f">Path / DSN</label><input id="fPath" placeholder="./data/FO.gdb atau db.example.com/3050:D:\\Data\\FO.GDB" required></div>
    <div><label class="f">User (firebird, opsional)</label><input id="fUser" autocomplete="off"></div>
    <div><label class="f">Password (firebird, opsional)</label><input id="fPass" type="password" autocomplete="new-password"></div>
    <div style="grid-column: 1/-1;" class="row">
      <button type="submit">Simpan Database</button>
      <button type="button" class="ghost" onclick="resetForm()">Kosongkan Form</button>
    </div>
  </form>
</div>

<div class="card">
  <h2>Pindai Skema</h2>
  <p class="sub">Membaca tabel, kolom, view, stored procedure (+ parameter), trigger, index, generator, exception, domain, foreign key, dan estimasi baris.</p>
  <div class="row">
    <select id="scanDb" style="max-width:260px"></select>
    <label class="row" style="font-size:12px; gap:5px;">
      <input type="checkbox" id="scanSrc" style="width:auto"> sertakan source SP / trigger / DDL
    </label>
    <button onclick="scanSchema()">Pindai Sekarang</button>
    <button class="ghost" onclick="describeTable()">Describe 1 Tabel…</button>
    <input id="descTable" placeholder="nama tabel" style="max-width:170px">
  </div>
  <div id="scanResult" style="margin-top:14px"><div class="empty">Belum dipindai.</div></div>
</div>

<div class="card">
  <h2>Query Baca-Saja</h2>
  <p class="sub">Hanya satu perintah <code class="mono">SELECT</code> — hasil dibatasi 1000 baris.</p>
  <div class="row" style="margin-bottom:8px">
    <select id="queryDb" style="max-width:260px"></select>
    <button onclick="runQuery()">Jalankan Query</button>
  </div>
  <textarea id="sqlBox" placeholder="SELECT * FROM RDB$RELATIONS ROWS 1..50   -- contoh Firebird&#10;SELECT name, type FROM sqlite_master          -- contoh SQLite"></textarea>
  <div id="queryResult" style="margin-top:10px"></div>
</div>

<div class="hint">
  <b>Terhubung ke AI model apa saja</b> — server MCP ini memakai protokol MCP standar (stdio / streamable-http), tanpa ketergantungan LLM tertentu.
  Contoh config MCP client (path absolut):
  <div class="src" style="margin-top:6px">{
  "mcpServers": {
    "hotel-mcp": {
      "command": "/ABSOLUTE/PATH/Project-buat-MCP/.venv/bin/hotel-mcp",
      "args": []
    }
  }
}</div>
  Lewat MCP, AI Anda memakai tool baca-saja: <code>list_hotels</code>, <code>list_databases</code>,
  <code>scan_database_schema</code>,
  <code>describe_database_table</code>, <code>query_database</code>, plus resource
  <code>db://list</code> &amp; <code>db://{hotel}/{name}/schema</code>.
</div>

</div>
<div id="toast"></div>

<script>
let DBS = [];
let EDITING_DB = null;

function toast(msg, isErr) {
  const t = document.getElementById("toast");
  t.textContent = msg;
  t.className = "show" + (isErr ? " err" : "");
  setTimeout(() => { t.className = ""; }, 3200);
}

async function api(url, opts) {
  const options = { ...(opts || {}), headers: { ...((opts && opts.headers) || {}) } };
  const res = await fetch(url, options);
  let data = null;
  try { data = await res.json(); } catch (e) { data = { error: "Respons tidak valid" }; }
  if (!res.ok) throw new Error(data.error || ("HTTP " + res.status));
  return data;
}

function esc(s) {
  return String(s ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
}

function dbKey(d) {
  return JSON.stringify([String(d.hotel || ""), String(d.name)]);
}

function selectedDb(id) {
  return DBS.find(d => dbKey(d) === document.getElementById(id).value);
}

function dbApiUrl(d, action) {
  return "/api/databases/" + encodeURIComponent(d.name) + "/" + action +
    "?hotel=" + encodeURIComponent(d.hotel || "");
}

async function loadDbs() {
  try {
    DBS = await api("/api/databases");
    renderDbs();
    fillSelects();
  } catch (e) {
    document.getElementById("dbRows").innerHTML =
      '<tr><td colspan="7" class="empty">Gagal memuat: ' + esc(e.message) + "</td></tr>";
  }
}

function statusPill(st) {
  if (!st) return '<span class="pill warn">?</span>';
  if (st.driver_ready === false) return '<span class="pill warn">driver belum siap</span>';
  if (st.remote) return '<span class="pill ok">DSN remote</span>';
  if (!st.file_exists) return '<span class="pill err">file tidak ada</span>';
  const kb = st.size_bytes != null ? Math.round(st.size_bytes / 1024) + " KB" : "";
  return '<span class="pill ok">siap</span>' + (kb ? ' <span class="mono" style="color:#6b7280">' + kb + "</span>" : "");
}

function renderDbs() {
  const tb = document.getElementById("dbRows");
  if (!DBS.length) {
    tb.innerHTML = '<tr><td colspan="7" class="empty">Belum ada database terdaftar.</td></tr>';
    return;
  }
  tb.innerHTML = DBS.map((d, i) => `
    <tr>
      <td>${esc(d.hotel || "Belum dikelompokkan")}</td>
      <td><b class="mono">${esc(d.name)}</b></td>
      <td>${esc(d.label)}</td>
      <td><span class="pill type">${esc(d.type)}</span></td>
      <td class="mono" style="color:#6b7280">${esc(d.path)}</td>
      <td>${statusPill(d.status)}</td>
      <td class="actions-cell">
        <button class="sm ghost" onclick="editDb(${i})">Ubah</button>
        <button class="sm ghost" onclick="scanDbNamed(${i})">Pindai</button>
        <button class="sm danger" onclick="delDb(${i})">Hapus</button>
      </td>
    </tr>`).join("");
}

function fillSelects() {
  for (const id of ["scanDb", "queryDb"]) {
    const sel = document.getElementById(id);
    const cur = sel.value;
    sel.innerHTML = DBS.map(d => `<option value="${esc(dbKey(d))}">${esc(d.hotel || "Belum dikelompokkan")} / ${esc(d.name)} — ${esc(d.label)}</option>`).join("")
      || '<option value="">(belum ada database)</option>';
    if (cur && DBS.some(d => dbKey(d) === cur)) sel.value = cur;
  }
}

function resetForm() {
  EDITING_DB = null;
  ["fHotel", "fName", "fLabel", "fPath", "fUser", "fPass"].forEach(id => document.getElementById(id).value = "");
  document.getElementById("fType").value = "sqlite";
}

function editDb(index) {
  const d = DBS[index];
  if (!d) return;
  EDITING_DB = { name: d.name, hotel: d.hotel || "" };
  document.getElementById("fName").value = d.name;
  document.getElementById("fHotel").value = d.hotel || "";
  document.getElementById("fLabel").value = d.label || "";
  document.getElementById("fType").value = d.type;
  document.getElementById("fPath").value = d.path || "";
  document.getElementById("fUser").value = d.user || "";
  document.getElementById("fPass").value = d.password || "";
  document.getElementById("fName").focus();
}

async function saveDb(ev) {
  ev.preventDefault();
  const body = {
    hotel: document.getElementById("fHotel").value.trim(),
    name: document.getElementById("fName").value.trim().toLowerCase(),
    label: document.getElementById("fLabel").value.trim(),
    type: document.getElementById("fType").value,
    path: document.getElementById("fPath").value.trim(),
    user: document.getElementById("fUser").value,
    password: document.getElementById("fPass").value,
    overwrite: true,
  };
  if (EDITING_DB) {
    body.previous_name = EDITING_DB.name;
    body.previous_hotel = EDITING_DB.hotel;
  }
  try {
    await api("/api/databases", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    toast(`Database "${body.hotel || "Belum dikelompokkan"} / ${body.name}" tersimpan.`);
    resetForm();
    await loadDbs();
  } catch (e) { toast(e.message, true); }
  return false;
}

async function delDb(index) {
  const d = DBS[index];
  if (!d) return;
  const label = `${d.hotel || "Belum dikelompokkan"} / ${d.name}`;
  if (!confirm(`Hapus pengaturan database "${label}"? (file database tidak dihapus)`)) return;
  try {
    await api("/api/databases/" + encodeURIComponent(d.name) + "?hotel=" + encodeURIComponent(d.hotel || ""), { method: "DELETE" });
    toast(`Database "${label}" dihapus dari pengaturan.`);
    await loadDbs();
  } catch (e) { toast(e.message, true); }
}

function objDetails(title, items, render) {
  if (!items || !items.length) return "";
  return `<h3 class="sec">${esc(title)} (${items.length})</h3>` +
    items.map(o => `<details class="obj"><summary>${render.summary(o)}</summary>
      <div class="body">${render.body(o)}</div></details>`).join("");
}

function colTable(cols) {
  if (!cols || !cols.length) return '<div class="empty">Tidak ada kolom.</div>';
  return `<table><thead><tr><th>Kolom</th><th>Tipe</th><th>Null</th><th>Default / PK</th></tr></thead><tbody>` +
    cols.map(c => `<tr>
      <td class="mono"><b>${esc(c.name)}</b></td>
      <td class="mono">${esc(c.type)}</td>
      <td>${c.nullable === false ? "NO" : (c.nullable === true ? "YES" : "-")}</td>
      <td class="mono">${esc(c.default ?? (c.primary_key ? "PK" : ""))}${c.primary_key ? " <b>PK</b>" : ""}</td>
    </tr>`).join("") + "</tbody></table>";
}

function renderScan(s) {
  const box = document.getElementById("scanResult");
  if (!s.ok) {
    box.innerHTML = `<div class="empty" style="color:#b91c1c">Gagal: ${esc(s.error || "tidak diketahui")}</div>`;
    return;
  }
  const t = s.totals || {};
  const stats = [
    ["Tables", t.tables], ["Views", t.views], ["Columns", t.columns],
    ["Procedures", t.procedures], ["Triggers", t.triggers], ["Indexes", t.indexes],
    ["Generators", t.generators], ["Exceptions", t.exceptions], ["Domains", t.domains],
  ].map(([l, n]) => `<div class="stat"><div class="n">${n ?? 0}</div><div class="l">${l}</div></div>`).join("");

  let html = `<div class="schema-grid">${stats}</div>`;
  if (s.note) html += `<div class="hint">${esc(s.note)}</div>`;
  if (s.warnings && s.warnings.length) {
    html += `<div class="hint" style="background:#fef9c3;border-color:#fde047;color:#854d0e;">
      <b>Sebagian bagian gagal dibaca</b> (scan tetap lanjut):<br>${s.warnings.map(w => "• " + esc(w)).join("<br>")}</div>`;
  }

  html += objDetails("Tables", s.tables, {
    summary: o => `${esc(o.name)} <span style="color:#6b7280;font-weight:400">— ${o.column_count ?? (o.columns||[]).length} kolom${o.row_count != null ? `, ~${o.row_count} baris` : ""}</span>`,
    body: o => colTable(o.columns) +
      (o.foreign_keys && o.foreign_keys.length
        ? `<h3 class="sec">Foreign Keys</h3><div class="mono">${o.foreign_keys.map(f => esc(JSON.stringify(f))).join("<br>")}</div>` : ""),
  });
  html += objDetails("Views", s.views, {
    summary: o => `${esc(o.name)} <span style="color:#6b7280;font-weight:400">— ${(o.columns||[]).length} kolom</span>`,
    body: o => colTable(o.columns) + (o.sql ? `<div class="src">${esc(o.sql)}</div>` : ""),
  });
  html += objDetails("Stored Procedures", s.procedures, {
    summary: o => `${esc(o.name)} <span style="color:#6b7280;font-weight:400">— ${esc(o.kind || "")}, ${(o.parameters||[]).length} parameter</span>`,
    body: o =>
      ((o.parameters || []).length
        ? `<table><thead><tr><th>Parameter</th><th>Arah</th><th>Tipe</th></tr></thead><tbody>` +
          o.parameters.map(p => `<tr><td class="mono">${esc(p.name)}</td><td>${esc(p.direction)}</td><td class="mono">${esc(p.type)}</td></tr>`).join("") +
          `</tbody></table>` : "") +
      (o.source ? `<div class="src">${esc(o.source)}</div>` : ""),
  });
  html += objDetails("Triggers", s.triggers, {
    summary: o => `${esc(o.name)} <span style="color:#6b7280;font-weight:400">— ON ${esc(o.table || "?")} · ${esc(o.timing || "")}${o.active === false ? " · INACTIVE" : ""}</span>`,
    body: o => (o.source ? `<div class="src">${esc(o.source)}</div>` : '<div class="empty">Source tidak disertakan (centang "sertakan source").</div>'),
  });
  html += objDetails("Indexes", s.indexes, {
    summary: o => `${esc(o.name)} <span style="color:#6b7280;font-weight:400">— ON ${esc(o.table || "?")}${o.unique ? " · UNIQUE" : ""} (${esc((o.columns||[]).join(", "))})</span>`,
    body: () => "",
  });
  html += objDetails("Generators / Sequences", s.generators, {
    summary: o => `<span class="mono">${esc(o.name)}</span>${o.initial_value != null ? ` <span style="color:#6b7280;font-weight:400">= ${esc(o.initial_value)}</span>` : ""}`,
    body: () => "",
  });
  html += objDetails("Exceptions", s.exceptions, {
    summary: o => `<span class="mono">${esc(o.name)}</span> <span style="color:#6b7280;font-weight:400">${esc(o.message || "")}</span>`,
    body: () => "",
  });
  html += objDetails("Domains", s.domains, {
    summary: o => `<span class="mono">${esc(o.name)}</span> <span style="color:#6b7280;font-weight:400">${esc(o.type || "")}</span>`,
    body: o => `<div class="mono">${esc(o.description || "")}</div>`,
  });
  if (s.discovered_tools && s.discovered_tools.length) {
    html += objDetails("Saran MCP Tool (discovered_tools)", s.discovered_tools, {
      summary: o => `<span class="mono">${esc(o.suggested_tool)}</span> <span style="color:#6b7280;font-weight:400">← ${esc(o.object)} (${esc(o.label)})</span>`,
      body: o => `<div class="mono">${esc(o.reason || "")}</div>`,
    });
  }
  box.innerHTML = html;
}

async function scanSchema() {
  const d = selectedDb("scanDb");
  if (!d) return toast("Pilih database dulu.", true);
  document.getElementById("scanResult").innerHTML = '<div class="empty">Memindai…</div>';
  try {
    const s = await api(dbApiUrl(d, "scan"), {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ include_sources: document.getElementById("scanSrc").checked, hotel: d.hotel || "" }),
    });
    renderScan(s);
  } catch (e) {
    document.getElementById("scanResult").innerHTML = `<div class="empty" style="color:#b91c1c">${esc(e.message)}</div>`;
  }
}

async function scanDbNamed(index) {
  const d = DBS[index];
  if (!d) return;
  document.getElementById("scanDb").value = dbKey(d);
  document.getElementById("queryDb").value = dbKey(d);
  await scanSchema();
  document.getElementById("scanResult").scrollIntoView({ behavior: "smooth" });
}

async function describeTable() {
  const d = selectedDb("scanDb");
  const table = document.getElementById("descTable").value.trim();
  if (!d || !table) return toast("Pilih database dan isi nama tabel.", true);
  try {
    const s = await api(dbApiUrl(d, "describe"), {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ table, hotel: d.hotel || "" }),
    });
    if (!s.ok) return toast(s.error || "Tabel tidak ditemukan.", true);
    const o = s.object;
    document.getElementById("scanResult").innerHTML =
      `<h3 class="sec">${esc(s.hotel || "Belum dikelompokkan")} / ${esc(s.database)} → ${esc(o.name)}</h3>` + colTable(o.columns) +
      (s.indexes && s.indexes.length ? objDetails("Indexes", s.indexes, {
        summary: i => `<span class="mono">${esc(i.name)}</span> <span style="color:#6b7280;font-weight:400">(${esc((i.columns||[]).join(", "))})</span>`,
        body: () => "",
      }) : "") +
      (s.triggers && s.triggers.length ? objDetails("Triggers", s.triggers, {
        summary: t => `<span class="mono">${esc(t.name)}</span> <span style="color:#6b7280;font-weight:400">${esc(t.timing || "")}</span>`,
        body: () => "",
      }) : "");
  } catch (e) { toast(e.message, true); }
}

async function runQuery() {
  const d = selectedDb("queryDb");
  const sql = document.getElementById("sqlBox").value.trim();
  const box = document.getElementById("queryResult");
  if (!d || !sql) return toast("Pilih database dan isi SQL.", true);
  box.innerHTML = '<div class="empty">Menjalankan…</div>';
  try {
    const s = await api(dbApiUrl(d, "query"), {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ sql, hotel: d.hotel || "" }),
    });
    if (!s.ok) { box.innerHTML = `<div class="empty" style="color:#b91c1c">${esc(s.error || "Query gagal.")}</div>`; return; }
    if (!s.columns || !s.columns.length) { box.innerHTML = '<div class="empty">Query OK — tidak ada kolom hasil.</div>'; return; }
    const rows = s.data || [];
    box.innerHTML =
      `<div class="mono" style="color:#6b7280;margin-bottom:6px">${rows.length} baris${s.truncated ? " (dibatasi)" : ""} · ${s.columns.length} kolom</div>` +
      `<div style="overflow-x:auto"><table><thead><tr>${s.columns.map(c => `<th>${esc(c)}</th>`).join("")}</tr></thead><tbody>` +
      rows.map(r => `<tr>${s.columns.map(c => `<td class="mono">${esc(r[c])}</td>`).join("")}</tr>`).join("") +
      "</tbody></table></div>";
  } catch (e) {
    box.innerHTML = `<div class="empty" style="color:#b91c1c">${esc(e.message)}</div>`;
  }
}

loadDbs();
</script>
</body>
</html>
"""

# ---------------------------------------------------------------------------
# Web app
# ---------------------------------------------------------------------------


def create_web_app(db_path: str | Path | None = None) -> Starlette:
    """Buat Starlette app konsol pengaturan database.

    `db_path` dipertahankan untuk kompatibilitas API lama (tidak dipakai lagi —
    PMS SQLite diatur lewat `HOTEL_MCP_DB_PATH` / `--db-path` MCP server).
    """

    async def index(_request: Request) -> HTMLResponse:
        return HTMLResponse(SETTINGS_HTML)

    async def api_databases_list(_request: Request) -> JSONResponse:
        try:
            return JSONResponse(list_databases())
        except ValueError as exc:
            return JSONResponse({"error": str(exc)}, status_code=400)

    async def api_databases_upsert(request: Request) -> JSONResponse:
        try:
            _require_config_admin(request)
            body = await request.json()
            entry = add_database(
                name=str(body.get("name", "")),
                db_type=str(body.get("type", body.get("db_type", "sqlite"))),
                path=str(body.get("path", "")),
                label=str(body.get("label", "")),
                user=str(body.get("user", "") or ""),
                password=str(body.get("password", "") or ""),
                overwrite=bool(body.get("overwrite", False)),
                hotel=str(body.get("hotel", "") or ""),
                previous_name=(
                    str(body["previous_name"])
                    if body.get("previous_name") is not None
                    else None
                ),
                previous_hotel=(
                    str(body["previous_hotel"])
                    if body.get("previous_hotel") is not None
                    else None
                ),
            )
            return JSONResponse({"ok": True, "database": entry})
        except PermissionError as exc:
            return JSONResponse({"error": str(exc)}, status_code=403)
        except ValueError as exc:
            return JSONResponse({"error": str(exc)}, status_code=400)
        except Exception as exc:
            return JSONResponse({"error": str(exc)}, status_code=400)

    async def api_databases_delete(request: Request) -> JSONResponse:
        try:
            _require_config_admin(request)
            name = request.path_params["name"]
            hotel = request.query_params.get("hotel")
            return JSONResponse({"ok": True, **remove_database(name, hotel)})
        except PermissionError as exc:
            return JSONResponse({"error": str(exc)}, status_code=403)
        except ValueError as exc:
            return JSONResponse({"error": str(exc)}, status_code=404)
        except Exception as exc:
            return JSONResponse({"error": str(exc)}, status_code=400)

    async def api_scan(request: Request) -> JSONResponse:
        try:
            body = await request.json()
            result = scan_database_schema(
                request.path_params["name"],
                include_sources=bool(body.get("include_sources", False)),
                hotel=body.get("hotel"),
            )
            return JSONResponse(result, status_code=200 if result.get("ok") else 400)
        except ValueError as exc:
            return JSONResponse({"error": str(exc)}, status_code=404)
        except Exception as exc:
            return JSONResponse({"error": str(exc)}, status_code=400)

    async def api_describe(request: Request) -> JSONResponse:
        try:
            body = await request.json()
            table = str(body.get("table", "")).strip()
            if not table:
                return JSONResponse({"error": "Parameter `table` wajib diisi."}, status_code=400)
            result = describe_database_table(
                request.path_params["name"], table, hotel=body.get("hotel")
            )
            return JSONResponse(result, status_code=200 if result.get("ok") else 404)
        except ValueError as exc:
            return JSONResponse({"error": str(exc)}, status_code=404)
        except Exception as exc:
            return JSONResponse({"error": str(exc)}, status_code=400)

    async def api_query(request: Request) -> JSONResponse:
        try:
            body = await request.json()
            sql = str(body.get("sql", "")).strip()
            if not sql:
                return JSONResponse({"error": "Parameter `sql` wajib diisi."}, status_code=400)
            params = body.get("params")
            if isinstance(params, str) and params.strip():
                import json as _json

                try:
                    params = _json.loads(params)
                except Exception:
                    return JSONResponse(
                        {"error": 'Parameter `params` harus berupa JSON array.'},
                        status_code=400,
                    )
            result = run_read_query(
                request.path_params["name"],
                sql,
                tuple(params) if isinstance(params, (list, tuple)) else None,
                max_rows=int(body.get("max_rows", 200) or 200),
                hotel=body.get("hotel"),
            )
            return JSONResponse(result, status_code=200 if result.get("ok") else 400)
        except ValueError as exc:
            return JSONResponse({"error": str(exc)}, status_code=404)
        except Exception as exc:
            return JSONResponse({"error": str(exc)}, status_code=400)

    async def api_status(request: Request) -> JSONResponse:
        """Status satu database (file, driver, ukuran)."""
        try:
            entry = get_database(
                request.path_params["name"], request.query_params.get("hotel")
            )
            return JSONResponse(
                {"database": public_database(entry), "status": database_status(entry)}
            )
        except ValueError as exc:
            return JSONResponse({"error": str(exc)}, status_code=404)

    return Starlette(
        routes=[
            Route("/", index, methods=["GET"]),
            Route("/api/databases", api_databases_list, methods=["GET"]),
            Route("/api/databases", api_databases_upsert, methods=["POST"]),
            Route("/api/databases/{name:str}", api_databases_delete, methods=["DELETE"]),
            Route("/api/databases/{name:str}/status", api_status, methods=["GET"]),
            Route("/api/databases/{name:str}/scan", api_scan, methods=["POST"]),
            Route("/api/databases/{name:str}/describe", api_describe, methods=["POST"]),
            Route("/api/databases/{name:str}/query", api_query, methods=["POST"]),
        ],
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the hotel-mcp database settings console.")
    parser.add_argument("--host", default="127.0.0.1", help="Bind host (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=8850, help="Bind port (default: 8850)")
    parser.add_argument(
        "--local-admin",
        action="store_true",
        help="Allow tokenless database settings changes from localhost only.",
    )
    parser.add_argument(
        "--db-path",
        default=None,
        help="(kompatibilitas lama, tidak dipakai) SQLite PMS path",
    )
    args = parser.parse_args()

    if args.local_admin:
        try:
            is_loopback_host = ipaddress.ip_address(args.host).is_loopback
        except ValueError:
            is_loopback_host = False
        if not is_loopback_host:
            parser.error("--local-admin requires a loopback --host such as 127.0.0.1 or ::1.")
        os.environ[LOCAL_ADMIN_ENV] = "true"

    app = create_web_app(db_path=args.db_path)
    uvicorn.run(app, host=args.host, port=args.port)


if __name__ == "__main__":
    main()
