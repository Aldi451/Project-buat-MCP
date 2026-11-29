# notes-mcp — Belajar Bikin MCP Server Open-Source dari Nol (Gratis)

Proyek ini adalah **Local Notes & Task Manager MCP Server** yang dibangun dari nol menggunakan **Python + Official MCP SDK (`mcp`)** — 100% gratis, tanpa API key berbayar, dan mengikuti standar produksi proyek open-source.

---

## 1. Apa itu MCP (Model Context Protocol)?

**MCP** adalah protokol terbuka (berbasis **JSON-RPC 2.0**) yang menjadi standar cara aplikasi AI (**Host/Client** seperti Claude Desktop, Cursor, VS Code, atau client Python buatan sendiri) berkomunikasi dengan sumber data & aksi eksternal (**MCP Server**).

```text
+-------------------+      JSON-RPC 2.0       +----------------------+
|   MCP Host / AI   | <=====================> |  notes-mcp (Server)  |
| (ClientSession)   |   stdio / HTTP Stream   |  Tools/Res/Prompts   |
+-------------------+                         +----------------------+
                                                         |
                                                         v
                                              +----------------------+
                                              | ./data/ (Markdown &  |
                                              | todos.json lokal)    |
                                              +----------------------+
```

### Dua Transport Utama:
1. **`stdio` (Standard Input/Output)** — Client menjalankan server sebagai subprocess lokal. Semua pesan JSON-RPC lewat `stdin`/`stdout`. **Aturan wajib**: jangan pernah `print()` ke `stdout` di server `stdio`! Semua log harus ke `sys.stderr`.
2. **`streamable-http`** — Server berjalan sebagai web service HTTP untuk remote/cloud deployment.

---

## 2. Tiga Primitif Inti MCP di Proyek Ini

| Primitif | Siapa yang mengontrol? | Fungsi | Contoh di `notes-mcp` |
| --- | --- | --- | --- |
| **Tools** | Model (AI memilih kapan memanggil) | Melakukan aksi / mutasi / query deterministik | `save_note`, `list_notes`, `read_note`, `search_notes`, `delete_note`, `add_todo`, `list_todos`, `toggle_todo`, `delete_todo`, `get_summary` |
| **Resources** | Application / Client | Membaca konteks read-only via URI | `notes://index`, `notes://todos`, `notes://note/{note_id}` |
| **Prompts** | User (dipilih manual sebagai template) | Template prompt siap pakai untuk workflow AI | `daily_standup_summary`, `organize_notes` |

---

## 3. Struktur Proyek

```text
Project-buat-MCP/
├── pyproject.toml            # Packaging Python modern + CLI entry point `notes-mcp`
├── LICENSE                   # Lisensi open-source MIT
├── .gitignore
├── src/notes_mcp/
│   ├── __init__.py
│   ├── storage.py            # Layer penyimpanan Markdown & JSON + proteksi path-traversal
│   └── server.py             # MCPServer (Tools, Resources, Prompts, stdio/HTTP)
├── scripts/
│   ├── test_client.py          # Demo MCP Client end-to-end lewat stdio
│   ├── interactive_sandbox.py  # Sandbox CLI interaktif (tanpa Node.js)
│   └── local_llm_client.py     # Contoh bridge ke LLM lokal gratis (Ollama / llama.cpp)
├── docs/
│   └── replikasi-lokal-mcp.png # Visual alur & hasil eksekusi lokal
└── tests/
    └── test_mcp_server.py      # Unit test storage + end-to-end MCP protocol test
```

---

## 4. Cara Install & Menjalankan Lokal (100% Gratis)

Pastikan sudah terpasang **Python >= 3.10**.

```bash
# 1. Buat virtual environment
python3 -m venv .venv

# 2. Install package dalam mode editable + pytest
.venv/bin/pip install -e ".[dev]"
```

### Menjalankan Server Secara Langsung (`stdio`)
```bash
.venv/bin/notes-mcp --data-dir ./data
```
*(Saat dijalankan langsung di terminal, server menunggu frame JSON-RPC di `stdin`. Untuk melihatnya beraksi dengan client sungguhan, jalankan script demo di bawah!)*

---

## 5. Testing & Debugging Lokal

### A. Demo Interaktif Client <-> Server (`stdio`)
Script ini mensimulasikan MCP Host yang menyalakan server, melakukan handshake `initialize`, mengecek capabilities, memanggil tools, membaca resources, dan mengambil prompt:

```bash
.venv/bin/python scripts/test_client.py
```

### B. Automated Test Suite (`pytest`)
```bash
.venv/bin/pytest -v
```

### C. Interactive CLI Sandbox (Tanpa Node.js, 100% Gratis)
Kalau belum install Node.js/MCP Inspector, gunakan sandbox CLI bawaan untuk memilih Tool/Resource/Prompt secara interaktif di terminal:
```bash
.venv/bin/python scripts/interactive_sandbox.py
```

### D. Testing Visual dengan MCP Inspector (Butuh Node.js)
Jika ingin UI web interaktif untuk klik-klik tools/resources/prompts:
```bash
npx @modelcontextprotocol/inspector .venv/bin/notes-mcp --data-dir ./data
# Atau jika memakai `uv` + `mcp[cli]`:
uv run mcp dev src/notes_mcp/server.py
```

### E. Sambungkan ke LLM Lokal Gratis (`llama.cpp` / Ollama)
Untuk menguji tool calling langsung dengan model lokal (tanpa API key berbayar), jalankan Ollama atau `llama-server` lalu jalankan:
```bash
LOCAL_LLM_URL=http://localhost:11434/v1/chat/completions \
LOCAL_LLM_MODEL=qwen2.5:3b \
.venv/bin/python scripts/local_llm_client.py "Catat ide belajar MCP dan buat todo high priority"
```

---

## 6. Cara Pasang ke Client Populer (Claude Desktop, Antigravity, Cursor, VS Code)

Semua aplikasi AI memakai konfigurasi JSON yang serupa. Wajib pakai **path absolut lengkap** (di Windows gunakan `\\`, contoh `C:\\Users\\nama\\Project-buat-MCP\\.venv\\Scripts\\notes-mcp.exe`).

```json
{
  "mcpServers": {
    "notes-mcp": {
      "command": "/ABSOLUTE/PATH/TO/Project-buat-MCP/.venv/bin/notes-mcp",
      "args": ["--data-dir", "/ABSOLUTE/PATH/TO/Project-buat-MCP/data"]
    }
  }
}
```

Lokasi file config:
- **Claude Desktop**: Settings -> Developer -> Edit Config (`~/Library/Application Support/Claude/claude_desktop_config.json` di macOS, `%APPDATA%\Claude\claude_desktop_config.json` di Windows)
- **Antigravity / Antigravity CLI (`agy`)**: `~/.gemini/config/mcp_config.json` (lalu cek status dengan `/mcp`)
- **Cursor**: `~/.cursor/mcp.json` atau `.cursor/mcp.json` di root proyek

---

## 7. Checklist Best Practices & 3 Kesalahan Paling Umum

### 3 Kesalahan Paling Umum Pemula MCP:
1. **Memakai `print()` ke `stdout` pada server `stdio`** — `stdout` khusus untuk frame JSON-RPC. Selalu pakai `logging` ke `sys.stderr`.
2. **Menulis path relatif di config JSON client** — Host/AI client tidak tahu working directory proyekmu; selalu pakai path absolut.
3. **Lupa restart penuh aplikasi client** — Setelah mengubah config JSON, tutup penuh aplikasi (Quit, bukan cuma minimize/tutup jendela), lalu buka lagi.

### Prinsip Desain MCP yang Baik:
1. **Docstring = Prompt untuk AI** — LLM tidak membaca isi kode Python-mu; tulis docstring yang membedakan kapan memakai tiap tool (misal `list_notes` vs `read_note` vs `search_notes`).
2. **Filter Deterministik Anti-Halusinasi** — Beri parameter terstruktur (`status`, `priority`, `tag`, `query`) serta `get_summary()` agar AI menjawab dari data pasti, bukan menebak.
3. **Validasi input & keamanan path** — Selalu sanitasi ID/path (`validate_note_id`) agar LLM tidak bisa melakukan path traversal (`../`).
4. **Gunakan `ToolAnnotations`** (`read_only_hint`, `destructive_hint`, `idempotent_hint`, `open_world_hint`) agar client AI tahu tool mana yang aman dibaca vs berbahaya/menghapus data.
5. **Selalu sertakan `tests/` & `LICENSE`** — Agar proyek siap di-publish gratis ke GitHub & PyPI (`python -m build && twine upload dist/*`).
