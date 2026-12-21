"""hotel_mcp.agent — Agentic AI Enterprise Assistant over real MCP (stdio).

Connects to `hotel-mcp` via `mcp.client.stdio.stdio_client` and supports:
- Multi-turn conversation memory (`session_context`: remembers last booking/room/folio)
- Optional OpenAI-compatible LLM (`HOTEL_LLM_BASE_URL` + `HOTEL_LLM_MODEL`)
- Built-in free PowerPro ERP NLU covering read-only reporting and diagnostics.
"""

from __future__ import annotations

import json
import os
import re
import sys
from datetime import date, timedelta
from pathlib import Path
from typing import Any
from urllib import request as urllib_request

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from hotel_mcp.dataset_loader import CORE_INTENT_TO_MCP, match_dataset_prompt
from hotel_mcp.write_guard import mcp_writes_enabled

_WRITE_ACTION_RE = re.compile(
    r"\b(buat(?:kan)?|bikin|create|tambahkan|tambah|catat|rekam|ubah|update|perbarui|"
    r"hapus|delete|remove|cancel|batalkan|check[\s_-]?in|check[\s_-]?out|perpanjang|"
    r"extend|tandai|mark|jalankan|run|submit|post|schedule|jadwalkan|log|assign|"
    r"ajukan|siapkan)\b",
    re.IGNORECASE,
)
_WRITE_ENTITY_RE = re.compile(
    r"\b(booking|reservasi|reservation|payment|pembayaran|bayar|deposit|charge|biaya|"
    r"housekeeping|kamar|room status|night audit|audit|ticket|tiket|work order|"
    r"maintenance|purchase order|purchase request|inventory transfer|stock adjustment|"
    r"transfer|jurnal|journal|invoice|stock|inventory|"
    r"profil tamu|guest profile|database|guest request|room block|change request|"
    r"permintaan|amenity|wake.?up call)\b",
    re.IGNORECASE,
)
_REPORT_RE = re.compile(
    r"\b(laporan|rekap|report|summary|ringkasan|analisis|statistik|daftar|list|"
    r"troubleshooting|diagnostik|langkah)\b",
    re.IGNORECASE,
)
_EXPLICIT_WRITE_ACTION_RE = re.compile(
    r"\b(tambahkan|tambah|catat|rekam|ubah|update|perbarui|hapus|delete|remove|"
    r"cancel|batalkan|check[\s_-]?in|check[\s_-]?out|perpanjang|extend|tandai|"
    r"mark|jalankan|run|submit|post|schedule|jadwalkan|assign|ajukan|siapkan)\b",
    re.IGNORECASE,
)


def _is_write_request(message: str) -> bool:
    if _REPORT_RE.search(message) and not _EXPLICIT_WRITE_ACTION_RE.search(message):
        return False
    return bool(_WRITE_ACTION_RE.search(message) and _WRITE_ENTITY_RE.search(message))


def _rp(n: int | float) -> str:
    return f"Rp {int(round(n)):,}"


def _parse_amount(num_str: str, suffix: str | None) -> int:
    cleaned = num_str.replace(".", "").replace(",", "").strip()
    val = int(cleaned)
    suf = (suffix or "").lower()
    if suf in ("k", "rb", "ribu"):
        return val * 1_000
    if suf in ("jt", "juta", "m"):
        return val * 1_000_000
    return val


def _extract_first_booking_code(text: str) -> str | None:
    m = re.search(r"\b(HTL-\d+)\b", text, re.IGNORECASE)
    return m.group(1).upper() if m else None


def _extract_folio_number(text: str) -> str | None:
    m = re.search(r"\b(FOL-\d+)\b", text, re.IGNORECASE)
    return m.group(1).upper() if m else None


def _extract_voucher_no(text: str) -> str | None:
    m = re.search(r"\b(JV-\d{4}-\d+)\b", text, re.IGNORECASE)
    return m.group(1).upper() if m else None


def _extract_bill_no(text: str) -> str | None:
    m = re.search(r"\b(POS-\d+)\b", text, re.IGNORECASE)
    return m.group(1).upper() if m else None


def _extract_account_code(text: str) -> str | None:
    m = re.search(r"\b(110[1-3]|210[1-2]|3101|410[1-3]|510[1-3])\b", text)
    return m.group(1) if m else None


def _extract_room_number(text: str) -> str | None:
    m = re.search(r"\b(?:kamar|room|no\.?)\s*#?\s*(\d{3})\b", text, re.IGNORECASE)
    if m:
        return m.group(1)
    m2 = re.search(r"\b(10[1-9]|20[1-9]|30[1-9])\b", text)
    return m2.group(1) if m2 else None


def _extract_room_type(text: str) -> str | None:
    lower = text.lower()
    for rtype in ("Deluxe", "Standard", "Suite"):
        if re.search(rf"\b{rtype.lower()}\b", lower):
            return rtype
    return None


def _extract_nights(text: str) -> int:
    m = re.search(r"\b(\d+)\s*(?:malam|mlm|nights?|hari)\b", text, re.IGNORECASE)
    return max(1, int(m.group(1))) if m else 1


def _extract_dates(text: str, business_date: str) -> tuple[str, str, int]:
    iso_dates = re.findall(r"\b(20\d{2}-\d{2}-\d{2})\b", text)
    if len(iso_dates) >= 2:
        d_in = date.fromisoformat(iso_dates[0])
        d_out = date.fromisoformat(iso_dates[1])
        nights = max(1, (d_out - d_in).days)
        return d_in.isoformat(), (d_in + timedelta(days=nights)).isoformat(), nights
    base = date.fromisoformat(business_date)
    if len(iso_dates) == 1:
        base = date.fromisoformat(iso_dates[0])
    elif re.search(r"\b(besok|tomorrow)\b", text, re.IGNORECASE):
        base = base + timedelta(days=1)
    nights = _extract_nights(text)
    return base.isoformat(), (base + timedelta(days=nights)).isoformat(), nights


def _extract_guest_name(text: str) -> str | None:
    patterns = [
        r"(?:atas\s+nama|a\.?n\.?|nama\s+tamu|nama|for\s+guest|under\s+name)\s+([A-Za-z][A-Za-z .'-]{1,60}?)(?=\s+(?:untuk|selama|di\s+kamar|kamar|room|tanggal|tgl|check|harga|rate|tarif|dengan|include|sudah|termasuk|no\.?\s*hp|hp|telepon|phone|\d+\s*(?:malam|tamu|orang))|$|,|\.)",
    ]
    for pat in patterns:
        m = re.search(pat, text, re.IGNORECASE)
        if m:
            name = re.sub(r"\s+", " ", m.group(1)).strip(" ,.-")
            if name and name.lower() not in {"tamu", "supplier", "perusahaan", "outlet", "barang"}:
                return " ".join(w.capitalize() if w.islower() else w for w in name.split())
    return None


def _extract_custom_rate(text: str) -> int | None:
    patterns = [
        r"(?:harga(?:\s+kamar)?|rate|tarif|budget|senilai)\s*(?:rp\.?\s*)?(\d+(?:[.,]\d+)?)\s*(k|rb|ribu|jt|juta)?\b",
        r"\brp\.?\s*(\d+(?:[.,]\d+)?)\s*(k|rb|ribu|jt|juta)?\b",
    ]
    for pat in patterns:
        m = re.search(pat, text, re.IGNORECASE)
        if m:
            amt = _parse_amount(m.group(1), m.group(2))
            if amt >= 10_000:
                return amt
    return None


def _extract_any_amount(text: str) -> int | None:
    m = re.search(r"(?:rp\.?\s*)?(\d+(?:[.,]\d+)?)\s*(k|rb|ribu|jt|juta)\b", text, re.IGNORECASE)
    if m:
        return _parse_amount(m.group(1), m.group(2))
    m2 = re.search(r"rp\.?\s*(\d+(?:[.,]\d+)?)", text, re.IGNORECASE)
    if m2:
        return _parse_amount(m2.group(1), None)
    return None


def _extract_phone(text: str) -> str:
    m = re.search(r"\b(08\d{7,12}|\+62\d{8,13})\b", text)
    return m.group(1) if m else ""


def _parse_tool_json(result: Any) -> Any:
    if not getattr(result, "content", None):
        return None
    if len(result.content) == 1:
        raw = result.content[0].text
        try:
            return json.loads(raw)
        except Exception:
            return raw
    items = []
    for block in result.content:
        try:
            items.append(json.loads(block.text))
        except Exception:
            items.append(block.text)
    return items


def _is_affirmative(text: str) -> bool:
    clean = re.sub(r"[^a-z0-9\s]", "", text.lower()).strip()
    return clean in {
        "ya", "iya", "ya konfirmasi", "konfirmasi", "confirm", "ok", "oke",
        "okay", "yes", "setuju", "lanjut", "lanjutkan", "proses", "buatkan", "simpan", "acc",
    }


def _is_negative(text: str) -> bool:
    clean = re.sub(r"[^a-z0-9\s]", "", text.lower()).strip()
    return clean in {"batal", "batalkan", "cancel", "tidak", "gak", "ga", "no", "jangan"}


async def _call_mcp_tool(
    session: ClientSession,
    trace: list[dict[str, Any]],
    name: str,
    arguments: dict[str, Any],
) -> Any:
    res = await session.call_tool(name, arguments)
    parsed = _parse_tool_json(res)
    if res.is_error:
        raise ValueError(str(parsed))
    trace.append({"tool": name, "arguments": arguments, "status": "ok"})
    return parsed


async def _execute_pending(
    session: ClientSession,
    trace: list[dict[str, Any]],
    pending: dict[str, Any],
    context: dict[str, Any],
) -> dict[str, Any]:
    kind = pending.get("kind")
    if kind == "create_booking":
        params = dict(pending["tool_args"])
        params["confirm"] = True
        booking = await _call_mcp_tool(session, trace, "create_booking", params)
        code = booking["booking_code"]
        context["last_booking_code"] = code
        context["last_room_number"] = booking["room_number"]

        extra_msg = ""
        if pending.get("include_breakfast"):
            guests = int(params.get("guests", 1))
            nights = int(pending.get("nights", 1))
            await _call_mcp_tool(
                session,
                trace,
                "add_charge",
                {
                    "booking_code": code,
                    "description": "Breakfast (Included in Room Rate)",
                    "unit_price": 0,
                    "quantity": max(1, guests * nights),
                    "category": "breakfast",
                },
            )
            extra_msg = " + item **Breakfast (Included, Rp 0)** tercatat di Guest Folio"

        return {
            "reply": (
                f"Reservasi **berhasil dikonfirmasi dan disimpan**!\n"
                f"- Kode Booking: **{code}**\n"
                f"- Tamu: **{booking['guest_name']}**\n"
                f"- Kamar: **{booking['room_number']}**\n"
                f"- Menginap: **{booking['check_in']} s/d {booking['check_out']}**\n"
                f"- Total Kamar: **{_rp(booking['total_price'])}**{extra_msg}."
            ),
            "pending_action": None,
            "refresh_dashboard": True,
            "trace": trace,
            "context": context,
            "mode": pending.get("mode", "mcp-agent"),
        }

    if kind == "cancel_booking":
        params = dict(pending["tool_args"])
        params["confirm"] = True
        res = await _call_mcp_tool(session, trace, "cancel_booking", params)
        return {
            "reply": f"Booking **{res['booking_code']}** berhasil dibatalkan.",
            "pending_action": None,
            "refresh_dashboard": True,
            "trace": trace,
            "context": context,
            "mode": pending.get("mode", "mcp-agent"),
        }

    if kind == "run_night_audit":
        params = dict(pending["tool_args"])
        audit = await _call_mcp_tool(session, trace, "run_night_audit", params)
        return {
            "reply": (
                f"Night Audit tanggal **{audit['audit_date']}** selesai!\n"
                f"- Occupancy: **{audit['occupancy_pct']}%** ({audit['occupied_rooms']}/{audit['total_rooms']} kamar)\n"
                f"- ADR: **{_rp(audit['adr'])}** | RevPAR: **{_rp(audit['revpar'])}**\n"
                f"- Business Date hotel maju +1 hari."
            ),
            "pending_action": None,
            "refresh_dashboard": True,
            "trace": trace,
            "context": context,
            "mode": pending.get("mode", "mcp-agent"),
        }

    if kind == "execute_erp_action":
        params = dict(pending["tool_args"])
        params["confirm"] = True
        res = await _call_mcp_tool(session, trace, "execute_erp_action", params)
        return {
            "reply": (
                f"Aksi **{res['action_type']}** berhasil dieksekusi!\n"
                f"- Record ID: **{res['record_id']}**\n"
                f"- Audit Reference: **`{res['audit_ref']}`**\n"
                f"- Detail: {res['details']}\n"
                f"- Pelaksana: `{res['requesting_user']}` ({res['created_at']})"
            ),
            "pending_action": None,
            "refresh_dashboard": True,
            "trace": trace,
            "context": context,
            "mode": pending.get("mode", "mcp-agent"),
        }

    raise ValueError(f"Unsupported pending action kind: {kind}")


def _try_llm_agent_supported() -> tuple[str, str, str] | None:
    base_url = os.getenv("HOTEL_LLM_BASE_URL", "").strip()
    if not base_url:
        return None
    model = os.getenv("HOTEL_LLM_MODEL", "qwen2.5:7b-instruct").strip()
    api_key = os.getenv("HOTEL_LLM_API_KEY", "local-no-key").strip()
    return base_url.rstrip("/"), model, api_key


def _try_gemini_supported() -> tuple[str, str] | None:
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key:
        return None
    model = os.getenv("GEMINI_MODEL", "gemini-1.5-flash").strip()
    return api_key, model


async def _run_with_gemini(
    session: ClientSession,
    trace: list[dict[str, Any]],
    message: str,
    business_date: str,
    gemini_cfg: tuple[str, str],
    context: dict[str, Any],
) -> dict[str, Any] | None:
    """Panggil Google Gemini API langsung (generateContent) dengan function calling."""
    api_key, model = gemini_cfg
    tools_resp = await session.list_tools()
    function_declarations = [
        {
            "name": t.name,
            "description": t.description or "",
            "parameters": t.inputSchema,
        }
        for t in tools_resp.tools
    ]
    ctx_note = f" Konteks percakapan: {json.dumps(context, ensure_ascii=False)}." if context else ""
    skill_root = Path(__file__).resolve().parents[2] / "skill" / "hotel_agent_skills_bundle"
    core_skill = skill_root / "SKILL.md"
    system_skill = skill_root / "03_system_prompt_agent.txt"
    skill_instructions = ""
    for skill_file in (core_skill, system_skill):
        try:
            skill_instructions += "\\n\\n" + skill_file.read_text(encoding="utf-8")
        except OSError:
            pass
    system_instruction = (
        f"Anda adalah Asisten AI Perusahaan PowerPro. Tanggal bisnis hotel hari ini adalah {business_date}.{ctx_note} "
        "Profil Telegram hanyalah konteks identitas yang dideklarasikan pengguna, bukan verifikasi jabatan atau otorisasi. "
        "Jangan berikan akses istimewa berdasarkan nama, department, atau role yang didaftarkan. "
        f"Ikuti skill hotel berikut dengan ketat: {skill_instructions} "

        "Selalu panggil MCP tool yang sesuai (fo_operations_query, hk_operations_query, ar_query, ap_query, "
        "`gl_finance_query`, `pos_query`, `inventory_query`, `engineering_query`, `it_admin_query`, `create_booking`, dst.) "
        "sebelum menjawab. Jangan pernah mengangka-angka. JANGAN pernah mengirim confirm=True pada create_booking/cancel_booking di percakapan pertama. "
        "Balas dalam bahasa Indonesia yang jelas."
    )

    contents: list[dict[str, Any]] = [
        {"role": "user", "parts": [{"text": message}]}
    ]

    for _ in range(6):
        req_body = json.dumps(
            {
                "systemInstruction": {"parts": [{"text": system_instruction}]},
                "contents": contents,
                "tools": [{"functionDeclarations": function_declarations}]
                if function_declarations
                else [],
                "toolConfig": {"functionCallingConfig": {"mode": "AUTO"}},
            }
        ).encode("utf-8")
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
        req = urllib_request.Request(
            url,
            data=req_body,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib_request.urlopen(req, timeout=20) as resp:
                data = json.loads(resp.read().decode("utf-8"))
        except Exception:
            return None

        candidates = data.get("candidates") or []
        if not candidates:
            return None
        parts = candidates[0].get("content", {}).get("parts", [])

        text_parts = [p.get("text", "") for p in parts if p.get("text")]
        function_calls = [p.get("functionCall") for p in parts if p.get("functionCall")]

        if function_calls:
            # Simpan respons model (dengan functionCall) ke riwayat percakapan
            contents.append({"role": "model", "parts": parts})

            for fc in function_calls:
                fn_name = fc.get("name")
                fn_args = fc.get("args") or {}
                if fn_name in ("create_booking", "cancel_booking"):
                    fn_args["confirm"] = False
                result_data = await _call_mcp_tool(session, trace, fn_name, fn_args)
                if (
                    fn_name == "create_booking"
                    and isinstance(result_data, dict)
                    and "estimated_total" in result_data
                ):
                    include_breakfast = bool(
                        re.search(r"breakfast|sarapan", message, re.IGNORECASE)
                    )
                    return {
                        "reply": "Preview reservasi via `hotel-mcp` sudah siap. Klik **Konfirmasi & Simpan** (atau balas `ya`).",
                        "pending_action": {
                            "kind": "create_booking",
                            "title": "Konfirmasi Pembuatan Reservasi",
                            "summary": result_data,
                            "include_breakfast": include_breakfast,
                            "nights": result_data["nights"],
                            "tool_args": fn_args,
                            "mode": f"gemini:{model}",
                        },
                        "refresh_dashboard": False,
                        "trace": trace,
                        "context": context,
                        "mode": f"gemini:{model}",
                    }
                contents.append(
                    {
                        "role": "function",
                        "parts": [
                            {
                                "functionResponse": {
                                    "name": fn_name,
                                    "response": result_data,
                                }
                            }
                        ],
                    }
                )
            continue

        # Tidak ada pemanggilan fungsi — kembalikan teks
        return {
            "reply": "".join(text_parts) or "Selesai.",
            "pending_action": None,
            "refresh_dashboard": bool(trace),
            "trace": trace,
            "context": context,
            "mode": f"gemini:{model}",
        }
    return None


async def _run_with_external_llm(
    session: ClientSession,
    trace: list[dict[str, Any]],
    message: str,
    business_date: str,
    llm_cfg: tuple[str, str, str],
    context: dict[str, Any],
) -> dict[str, Any] | None:
    base_url, model, api_key = llm_cfg
    tools_resp = await session.list_tools()
    openai_tools = [
        {
            "type": "function",
            "function": {
                "name": t.name,
                "description": t.description or "",
                "parameters": t.inputSchema,
            },
        }
        for t in tools_resp.tools
    ]
    ctx_note = f" Conversation context: {json.dumps(context, ensure_ascii=False)}." if context else ""
    skill_root = Path(__file__).resolve().parents[2] / "skill" / "hotel_agent_skills_bundle"
    skill_text = ""
    for skill_file in (skill_root / "SKILL.md", skill_root / "03_system_prompt_agent.txt"):
        try:
            skill_text += "\\n\\n" + skill_file.read_text(encoding="utf-8")
        except OSError:
            pass
    messages: list[dict[str, Any]] = [
        {
            "role": "system",
            "content": (
                f"You are PowerPro Enterprise AI Assistant. Today's hotel business_date is {business_date}.{ctx_note} "
                "Telegram profile fields are user-declared context, not verified identity or authorization. Do not grant privileged access based on them. "
                f"Follow these hotel agent skills: {skill_text} "
                "Always call the appropriate MCP tool (`fo_operations_query`, `hk_operations_query`, `ar_query`, `ap_query`, "
                "`gl_finance_query`, `pos_query`, `inventory_query`, `engineering_query`, `it_admin_query`, `create_booking`, etc.) "
                "before answering. Never invent numbers. NEVER pass confirm=True on create_booking/cancel_booking on the first pass. "
                "Reply clearly in Indonesian."
            ),
        },
        {"role": "user", "content": message},
    ]

    for _ in range(6):
        req_body = json.dumps(
            {"model": model, "messages": messages, "tools": openai_tools, "temperature": 0.1}
        ).encode("utf-8")
        req = urllib_request.Request(
            f"{base_url}/chat/completions",
            data=req_body,
            headers={"Content-Type": "application/json", "Authorization": f"Bearer {api_key}"},
            method="POST",
        )
        try:
            with urllib_request.urlopen(req, timeout=20) as resp:
                data = json.loads(resp.read().decode("utf-8"))
        except Exception:
            return None

        choice = data["choices"][0]["message"]
        messages.append(choice)
        tool_calls = choice.get("tool_calls") or []
        if not tool_calls:
            return {
                "reply": choice.get("content") or "Selesai.",
                "pending_action": None,
                "refresh_dashboard": bool(trace),
                "trace": trace,
                "context": context,
                "mode": f"llm:{model}",
            }

        for tc in tool_calls:
            fn_name = tc["function"]["name"]
            fn_args = json.loads(tc["function"].get("arguments") or "{}")
            if fn_name in ("create_booking", "cancel_booking"):
                fn_args["confirm"] = False
            result_data = await _call_mcp_tool(session, trace, fn_name, fn_args)
            if fn_name == "create_booking" and isinstance(result_data, dict) and "estimated_total" in result_data:
                include_breakfast = bool(re.search(r"breakfast|sarapan", message, re.IGNORECASE))
                return {
                    "reply": "Preview reservasi via `hotel-mcp` sudah siap. Klik **Konfirmasi & Simpan** (atau balas `ya`).",
                    "pending_action": {
                        "kind": "create_booking",
                        "title": "Konfirmasi Pembuatan Reservasi",
                        "summary": result_data,
                        "include_breakfast": include_breakfast,
                        "nights": result_data["nights"],
                        "tool_args": fn_args,
                        "mode": f"llm:{model}",
                    },
                    "refresh_dashboard": False,
                    "trace": trace,
                    "context": context,
                    "mode": f"llm:{model}",
                }
            messages.append(
                {"role": "tool", "tool_call_id": tc["id"], "content": json.dumps(result_data, ensure_ascii=False)}
            )
    return None


def _fmt_erp_response(title: str, data: dict[str, Any]) -> str:
    """Format any structured PowerPro ERP MCP output cleanly into readable Indonesian Markdown."""
    lines = [f"**{title}**"]
    for k, v in data.items():
        if k == "query_type":
            continue
        if isinstance(v, list):
            lines.append(f"- **{k}** ({len(v)} data):")
            if not v:
                lines.append("  - *(Tidak ada data / 0 temuan)*")
            for item in v[:8]:
                if isinstance(item, dict):
                    summary = ", ".join(
                        f"{ik}={_rp(iv) if isinstance(iv, int) and ('price' in ik or 'amount' in ik or 'total' in ik or 'revenue' in ik or 'balance' in ik or 'outstanding' in ik or 'cost' in ik or 'debit' in ik or 'credit' in ik or 'rate' in ik or 'value' in ik or 'paid' in ik) else iv}"
                        for ik, iv in list(item.items())[:6]
                        if iv not in ("", None)
                    )
                    lines.append(f"  - {summary}")
                else:
                    lines.append(f"  - {item}")
            if len(v) > 8:
                lines.append(f"  - *...dan {len(v) - 8} data lainnya*")
        elif isinstance(v, dict):
            sub = ", ".join(
                f"{sk}: {_rp(sv) if isinstance(sv, int) and sv > 1000 else sv}"
                for sk, sv in v.items()
            )
            lines.append(f"- **{k}**: {sub}")
        else:
            is_money = isinstance(v, int) and any(
                w in k for w in ("revenue", "total_ar", "total_ap", "outstanding", "deposit", "profit", "expenses", "cash", "assets", "liabilities", "equity", "debit", "credit", "delta", "valuation", "paid", "void", "difference", "subledger", "gl_")
            )
            lines.append(f"- **{k}**: {_rp(v) if is_money else v}")
    return "\n".join(lines)


async def _run_builtin_agent(
    session: ClientSession,
    trace: list[dict[str, Any]],
    message: str,
    business_date: str,
    context: dict[str, Any],
) -> dict[str, Any]:
    lower = message.lower().strip()
    mode = "builtin-mcp-agent"

    def _ok(reply: str, refresh: bool = False, pending: dict[str, Any] | None = None) -> dict[str, Any]:
        return {
            "reply": reply,
            "pending_action": pending,
            "refresh_dashboard": refresh,
            "trace": trace,
            "context": context,
            "mode": mode,
        }

    if _is_write_request(message) and not mcp_writes_enabled():
        return _ok(
            "MCP ini hanya-baca, jadi saya tidak dapat membuat atau mengubah data hotel. "
            "Saya bisa membantu membaca status, laporan, atau menyiapkan analisis SELECT."
        )

    # --- 0. SECURITY GUARDRAILS (README.txt policy) ---
    if re.search(r"\b(select\s+.+\s+from|drop\s+table|delete\s+from|truncate\s+table|alter\s+table)\b", lower):
        return _ok("Akses SQL bebas ke database produksi ditolak demi keamanan. Silakan ajukan pertanyaan operasional dan saya akan memanggil MCP tool tervalidasi.")
    if re.search(r"\b(tampilkan\s+password|api\s*token|secret\s*key|cvv\s+kartu)\b", lower):
        return _ok("Demi privasi dan keamanan, agen dilarang meminta atau menampilkan password, API token, maupun data kartu pembayaran sensitif.")

    # --- 0b. GLOSSARY & EXACT DATASET ROUTER (200 glossary + 900 exact prompts) ---
    async def _dispatch_dataset_match(match_obj: dict[str, Any]) -> dict[str, Any]:
        rec = match_obj["record"]
        rtype = rec.get("record_type")
        if rtype in ("core_intent", "prompt_variant") and rec.get("intent") in CORE_INTENT_TO_MCP:
            tool_name, qtype_spec = CORE_INTENT_TO_MCP[rec["intent"]]
            args: dict[str, Any] = {}
            if ":" in qtype_spec:
                qtype, preset = qtype_spec.split(":", 1)
                args["query_type"] = qtype
                args["query"] = preset
            else:
                args["query_type"] = qtype_spec
                if tool_name == "fo_operations_query":
                    if qtype_spec == "search_guest":
                        args["query"] = _extract_guest_name(message) or ""
                    elif qtype_spec == "search_code":
                        args["query"] = _extract_first_booking_code(message) or ""
                    elif qtype_spec == "folio_lookup":
                        args["query"] = _extract_folio_number(message) or _extract_first_booking_code(message) or context.get("last_booking_code", "")
                    elif qtype_spec == "room_history":
                        args["query"] = _extract_room_number(message) or context.get("last_room_number", "301")
                elif tool_name == "gl_finance_query":
                    if qtype_spec == "voucher_lookup":
                        args["voucher_no"] = _extract_voucher_no(message) or ""
                    elif qtype_spec == "account_transactions":
                        args["account_code"] = _extract_account_code(message) or ""
                elif tool_name == "pos_query" and qtype_spec == "bill_lookup":
                    args["bill_no"] = _extract_bill_no(message) or ""
                elif tool_name == "engineering_query" and qtype_spec == "repair_history":
                    args["room_number"] = _extract_room_number(message) or ""
                elif tool_name == "it_admin_query" and qtype_spec == "errors_by_folio":
                    args["folio_number"] = _extract_folio_number(message) or context.get("last_folio_number", "FOL-")
            res = await _call_mcp_tool(session, trace, tool_name, args)
            return _ok(_fmt_erp_response(f"{rec['department']} — {rec['intent'].replace('_', ' ').title()}", res))

        if rtype == "troubleshooting":
            target = _extract_folio_number(message) or _extract_first_booking_code(message) or _extract_room_number(message) or ""
            res = await _call_mcp_tool(
                session, trace, "troubleshoot_issue", {"scenario": rec["required_tool"], "target_id": target}
            )
            return _ok(_fmt_erp_response(f"Troubleshooting ({rec['department']}) — {rec['required_tool']}", res))

        if rtype == "analysis":
            res = await _call_mcp_tool(
                session, trace, "analyze_hotel_metrics", {"metric": rec["required_tool"], "start_date": business_date, "end_date": business_date}
            )
            return _ok(_fmt_erp_response(f"Analisis Manajemen — {rec['required_tool']}", res))

        action_type = rec["required_tool"]
        ref = (
            _extract_first_booking_code(message)
            or _extract_folio_number(message)
            or _extract_room_number(message)
            or rec["department"]
        )
        amt = _extract_any_amount(message) or 250_000
        tool_args = {
            "action_type": action_type,
            "entity_reference": ref,
            "details": message.strip(),
            "amount": amt,
            "quantity": 1,
            "priority": "high" if "prioritas" in lower or "urgent" in lower else "medium",
            "requesting_user": "frontdesk",
            "confirm": False,
        }
        preview = await _call_mcp_tool(session, trace, "execute_erp_action", tool_args)
        return _ok(
            (
                f"Draft eksekusi **`{action_type}`** (`{rec['department']}`) siap:\n"
                f"- Target / Referensi: **{preview['entity_reference']}**\n"
                f"- Dampak: {preview['impact']}\n"
                f"- Mode: `write_with_confirmation` (wajib persetujuan user).\n\n"
                "Silakan klik **Konfirmasi & Simpan** (atau balas `ya`) untuk mengeksekusi & mencatat Audit Log."
            ),
            pending={
                "kind": "execute_erp_action",
                "title": f"Konfirmasi {action_type}",
                "summary": preview,
                "tool_args": tool_args,
                "mode": mode,
            },
        )

    ds_match = match_dataset_prompt(message)
    if ds_match is not None and ds_match["match_type"] == "glossary":
        rec = ds_match["record"]
        gl = await _call_mcp_tool(session, trace, "glossary_lookup", {"query": rec["term"]})
        item = gl["matches"][0] if gl.get("matches") else rec
        return _ok(
            f"**Glosarium Perhotelan — {item['term']}** (`{item['department']}`)\n"
            f"- **Definisi:** {item['definition']}"
        )
    if ds_match is not None and ds_match["match_type"] == "exact_prompt":
        return await _dispatch_dataset_match(ds_match)

    # --- A. ACTION COMMANDS (Night Audit, Cancel, C/I, C/O, Extend, Payment, Charge, HK Update, Booking) ---
    if re.search(r"\bnight\s*audit\b|\bend\s*of\s*day\b|\btutup\s*hari\b", lower):
        mark_ns = bool(re.search(r"no.?show", lower))
        return _ok(
            f"Siap menjalankan **Night Audit (End of Day)** untuk `{business_date}`. Silakan konfirmasi.",
            pending={
                "kind": "run_night_audit",
                "title": "Konfirmasi Night Audit (End of Day)",
                "summary": {"audit_date": business_date, "mark_pending_arrivals_no_show": mark_ns},
                "tool_args": {"mark_pending_arrivals_no_show": mark_ns, "notes": "Executed via PowerFO AI Agent"},
                "mode": mode,
            },
        )

    if re.search(r"\b(batal|batalkan|cancel)\b", lower) and _extract_first_booking_code(message):
        code = _extract_first_booking_code(message) or ""
        preview = await _call_mcp_tool(session, trace, "cancel_booking", {"booking_code": code, "confirm": False})
        return _ok(
            f"Preview pembatalan untuk **{code}** siap. Klik **Konfirmasi** untuk membatalkan.",
            pending={
                "kind": "cancel_booking",
                "title": f"Konfirmasi Pembatalan {code}",
                "summary": preview,
                "tool_args": {"booking_code": code, "confirm": True},
                "mode": mode,
            },
        )

    if re.search(r"\bcheck[\s_-]?in\b|\bcheck[\s_-]?out\b", lower) and not re.search(
        r"siapa|daftar|belum|akan|dijadwalkan|besok|apakah", lower
    ):
        code = _extract_first_booking_code(message) or context.get("last_booking_code")
        if code:
            action = "check_out" if re.search(r"\bcheck[\s_-]?out\b", lower) else "check_in"
            res = await _call_mcp_tool(session, trace, "update_stay_status", {"booking_code": code, "action": action})
            context["last_booking_code"] = res["booking_code"]
            return _ok(
                f"Berhasil! Booking **{res['booking_code']}** ({res['guest_name']}) sekarang berstatus **{res['status']}**.",
                refresh=True,
            )

    if re.search(r"\b(perpanjang|extend)\b", lower):
        code = _extract_first_booking_code(message) or context.get("last_booking_code")
        if code:
            bk = await _call_mcp_tool(session, trace, "get_booking", {"booking_code": code})
            add_n = _extract_nights(message)
            new_out = (date.fromisoformat(bk["check_out"]) + timedelta(days=add_n)).isoformat()
            updated = await _call_mcp_tool(session, trace, "extend_stay", {"booking_code": code, "new_check_out": new_out})
            context["last_booking_code"] = code
            return _ok(
                f"Stay **{code}** diperpanjang +{add_n} malam hingga **{updated['check_out']}** (Total kamar: **{_rp(updated['total_price'])}**).",
                refresh=True,
            )

    if re.search(r"\b(bayar|pelunasan|dp|deposit)\b", lower) and _extract_any_amount(message) and not re.search(
        r"apakah\s+ada|tampilkan|daftar|belum|saldo", lower
    ):
        code = _extract_first_booking_code(message) or context.get("last_booking_code")
        amt = _extract_any_amount(message)
        if code and amt:
            method = "qris" if "qris" in lower else "cash" if "cash" in lower or "tunai" in lower else "card" if "card" in lower or "edc" in lower else "transfer"
            rec = await _call_mcp_tool(
                session, trace, "record_payment", {"booking_code": code, "amount": amt, "method": method, "note": "Via AI Agent"}
            )
            context["last_booking_code"] = code
            return _ok(
                f"Pembayaran **{_rp(rec['amount'])}** via **{rec['method'].upper()}** berhasil dicatat untuk **{code}**.",
                refresh=True,
            )

    if re.search(r"\b(tambah|tambahkan|post)\s*(?:charge|biaya|sarapan|breakfast|laundry|minibar)\b", lower) and _extract_any_amount(message):
        code = _extract_first_booking_code(message) or context.get("last_booking_code")
        amt = _extract_any_amount(message)
        if code and amt is not None:
            cat = "breakfast" if re.search(r"sarapan|breakfast", lower) else "laundry" if "laundry" in lower else "minibar" if "minibar" in lower else "other"
            item = await _call_mcp_tool(
                session, trace, "add_charge", {"booking_code": code, "description": message.strip()[:60], "unit_price": amt, "quantity": 1, "category": cat}
            )
            context["last_booking_code"] = code
            return _ok(f"Extra charge **{item['description']}** ({_rp(item['subtotal'])}) ditambahkan ke **{code}**.", refresh=True)

    if re.search(r"\b(tandai|ubah|set)\s+kamar\s+\d{3}\b.*\b(clean|dirty|maintenance)\b", lower):
        room_num = _extract_room_number(message)
        hk = "clean" if "clean" in lower else "dirty" if "dirty" in lower else "maintenance"
        if room_num:
            res = await _call_mcp_tool(
                session, trace, "update_room_housekeeping", {"room_number": room_num, "housekeeping_status": hk}
            )
            context["last_room_number"] = room_num
            return _ok(f"Status Housekeeping Kamar **{res['room_number']}** diubah menjadi **{res['housekeeping_status']}**.", refresh=True)

    # Create Reservation / Walk-in (must contain guest name or explicit reservation creation intent, not ERP draft/block requests)
    if (
        re.search(r"\b(buatkan|buat|bikin|daftarkan|create)\b", lower)
        and re.search(r"\b(reservasi|reservation|booking|walk[\s_-]?in|kamar)\b", lower)
        and not re.search(
            r"rekap|laporan|daftar|ringkasan|preventive|room\s*block|work\s*order|tiket|jurnal|invoice|purchase|penyesuaian|transfer|proposal|change\s*request|catatan\s+pada\s+reservasi|permintaan\s+amenity",
            lower,
        )
    ):
        guest_name = _extract_guest_name(message)
        if not guest_name:
            return _ok("Sebutkan nama tamu dengan format `atas nama <Nama Tamu>`, misalnya: `buatkan 1 reservation atas nama Rifaldi Hidayat untuk 1 malam di kamar deluxe harga kamar 350k sudah include breakfast`.")
        check_in, check_out, nights = _extract_dates(message, business_date)
        room_number = _extract_room_number(message)
        room_type = _extract_room_type(message)
        custom_rate = _extract_custom_rate(message)
        include_breakfast = bool(re.search(r"breakfast|sarapan|makan\s*pagi", lower))
        guests_m = re.search(r"\b(\d+)\s*(?:tamu|orang|pax|guests?)\b", lower)
        guests = int(guests_m.group(1)) if guests_m else 1
        phone = _extract_phone(message)
        source = "walk_in" if re.search(r"walk[\s_-]?in", lower) else "ota" if re.search(r"\b(ota|traveloka|agoda|booking\.com)\b", lower) else "corporate" if re.search(r"\b(corporate|perusahaan)\b", lower) else "direct"

        avail = await _call_mcp_tool(
            session, trace, "check_availability",
            {"check_in": check_in, "check_out": check_out, "guests": guests, **({"room_type": room_type} if room_type and not room_number else {})},
        )
        avail_list = avail if isinstance(avail, list) else [avail] if avail else []
        if not avail_list:
            return _ok(f"Maaf, tidak ada kamar `{room_type or 'tersedia'}` untuk {check_in} s/d {check_out}.")
        if room_number:
            matching = [r for r in avail_list if r["room_number"] == room_number]
            if not matching:
                return _ok(f"Kamar **{room_number}** tidak tersedia untuk {check_in} s/d {check_out}.")
            chosen_room = room_number
        else:
            clean_first = [r for r in avail_list if r["housekeeping_status"] == "clean"]
            chosen_room = (clean_first or avail_list)[0]["room_number"]

        notes_parts = []
        if include_breakfast:
            notes_parts.append("Include Breakfast")
        if custom_rate is not None:
            notes_parts.append(f"Special Rate {_rp(custom_rate)}/malam")
        tool_args: dict[str, Any] = {
            "room_number": chosen_room, "guest_name": guest_name,
            "check_in": check_in, "check_out": check_out,
            "guests": guests, "guest_phone": phone,
            "notes": " | ".join(notes_parts), "source": source,
            "guarantee_type": "guaranteed", "confirm": False,
        }
        if custom_rate is not None:
            tool_args["custom_rate_per_night"] = custom_rate

        preview = await _call_mcp_tool(session, trace, "create_booking", tool_args)
        context["last_room_number"] = chosen_room
        return _ok(
            (
                f"Draft reservasi lewat `hotel-mcp` siap dikonfirmasi:\n"
                f"- Tamu: **{preview['guest_name']}**\n"
                f"- Kamar: **{preview['room_number']} ({preview['room_type']})**\n"
                f"- Tanggal: **{preview['check_in']} s/d {preview['check_out']} ({preview['nights']} malam)**\n"
                f"- Tarif: **{_rp(preview['rate_per_night'])}/malam** | Breakfast: **{'Include' if include_breakfast else 'Standard'}**\n"
                f"- **Estimasi Total: {_rp(preview['estimated_total'])}**"
            ),
            pending={
                "kind": "create_booking",
                "title": "Konfirmasi Pembuatan Reservasi (2-Step MCP)",
                "summary": {**preview, "include_breakfast": include_breakfast},
                "include_breakfast": include_breakfast,
                "nights": preview["nights"],
                "tool_args": tool_args,
                "mode": mode,
            },
        )

    # --- B. DEPT 10: IT SUPPORT & SYSTEM ADMINISTRATOR (Q90–Q100) ---
    if re.search(r"koneksi\s+database|database\s+pms", lower):
        return _ok(_fmt_erp_response("Status Koneksi Database PMS", await _call_mcp_tool(session, trace, "it_admin_query", {"query_type": "db_health"})))
    if re.search(r"error.*powerpro.*hari\s+ini|powerpro.*error", lower):
        return _ok(_fmt_erp_response("Error Sistem PowerPro Hari Ini", await _call_mcp_tool(session, trace, "it_admin_query", {"query_type": "powerpro_errors_today"})))
    if re.search(r"analisis\s+penyebab\s+error|rekomendasi\s+penyelesaian", lower):
        return _ok(_fmt_erp_response("Analisis Root Cause Error & Rekomendasi IT", await _call_mcp_tool(session, trace, "it_admin_query", {"query_type": "error_root_cause"})))
    if re.search(r"log\s+error.*folio|error.*nomor\s+folio", lower):
        fol = _extract_folio_number(message) or context.get("last_folio_number", "FOL-")
        return _ok(_fmt_erp_response("Log Error Berdasarkan Folio", await _call_mcp_tool(session, trace, "it_admin_query", {"query_type": "errors_by_folio", "folio_number": fol})))
    if re.search(r"daftar\s+error.*aplikasi|error\s+yang\s+terjadi", lower):
        return _ok(_fmt_erp_response("Daftar Error Aplikasi", await _call_mcp_tool(session, trace, "it_admin_query", {"query_type": "app_errors"})))
    if re.search(r"transaksi\s+yang\s+gagal\s+diposting|gagal\s+diposting", lower):
        return _ok(_fmt_erp_response("Audit Transaksi Gagal Posting", await _call_mcp_tool(session, trace, "it_admin_query", {"query_type": "failed_postings"})))
    if re.search(r"aktivitas\s+user|berdasarkan\s+username", lower):
        m = re.search(r"username\s+([A-Za-z0-9_.-]+)", lower)
        uname = m.group(1) if m else ""
        return _ok(_fmt_erp_response("Histori Aktivitas User", await _call_mcp_tool(session, trace, "it_admin_query", {"query_type": "user_activity", "username": uname})))
    if re.search(r"perbedaan\s+data.*front\s+office.*accounting|front\s+office.*accounting", lower):
        return _ok(_fmt_erp_response("Rekonsiliasi Front Office vs Accounting", await _call_mcp_tool(session, trace, "it_admin_query", {"query_type": "fo_vs_accounting"})))
    if re.search(r"proses\s+sinkronisasi\s+ota\s+berjalan\s+normal", lower):
        return _ok(_fmt_erp_response("Status Sinkronisasi OTA", await _call_mcp_tool(session, trace, "it_admin_query", {"query_type": "ota_sync_status"})))
    if re.search(r"kegagalan\s+login|gagal\s+login", lower):
        return _ok(_fmt_erp_response("Daftar User Kegagalan Login", await _call_mcp_tool(session, trace, "it_admin_query", {"query_type": "failed_logins"})))
    if re.search(r"tiket\s+permasalahan\s+it|tiket\s+it", lower):
        return _ok(_fmt_erp_response("Ringkasan Tiket IT Belum Selesai", await _call_mcp_tool(session, trace, "it_admin_query", {"query_type": "open_tickets"})))

    # --- C. DEPT 9: ENGINEERING & MAINTENANCE (Q84–Q89) ---
    if re.search(r"kamar\s+yang\s+sedang\s+mengalami\s+kerusakan|kamar.*rusak", lower):
        return _ok(_fmt_erp_response("Kamar Mengalami Kerusakan", await _call_mcp_tool(session, trace, "engineering_query", {"query_type": "damaged_rooms"})))
    if re.search(r"pekerjaan\s+engineering|engineering\s+yang\s+belum\s+selesai", lower):
        return _ok(_fmt_erp_response("Work Order Engineering Belum Selesai", await _call_mcp_tool(session, trace, "engineering_query", {"query_type": "open_work_orders"})))
    if re.search(r"histori\s+perbaikan", lower):
        rm = _extract_room_number(message) or ""
        return _ok(_fmt_erp_response("Histori Perbaikan Kamar", await _call_mcp_tool(session, trace, "engineering_query", {"query_type": "repair_history", "room_number": rm})))
    if re.search(r"preventive\s+maintenance", lower):
        return _ok(_fmt_erp_response("Jadwal Preventive Maintenance", await _call_mcp_tool(session, trace, "engineering_query", {"query_type": "preventive_maintenance"})))
    if re.search(r"kerusakan\s+fasilitas\s+hotel", lower):
        return _ok(_fmt_erp_response("Laporan Kerusakan Fasilitas Bulan Ini", await _call_mcp_tool(session, trace, "engineering_query", {"query_type": "monthly_damage_report"})))

    # --- D. DEPT 8: INVENTORY & PURCHASING (Q76–Q83) ---
    if re.search(r"stok\s+barang\s+yang\s+hampir\s+habis|stok\s+hampir\s+habis", lower):
        return _ok(_fmt_erp_response("Stok Barang Hampir Habis", await _call_mcp_tool(session, trace, "inventory_query", {"query_type": "low_stock"})))
    if re.search(r"mencapai\s+minimum\s+stock|minimum\s+stock", lower):
        return _ok(_fmt_erp_response("Barang Mencapai Minimum Stock", await _call_mcp_tool(session, trace, "inventory_query", {"query_type": "min_stock"})))
    if re.search(r"jumlah\s+stok\s+barang\s+saat\s+ini|daftar\s+stok", lower):
        return _ok(_fmt_erp_response("Daftar Stok Barang Saat Ini", await _call_mcp_tool(session, trace, "inventory_query", {"query_type": "current_stock"})))
    if re.search(r"histori\s+pembelian.*nama\s+barang|histori\s+pembelian", lower):
        m = re.search(r"barang\s+([A-Za-z0-9 ]+)$", message, re.IGNORECASE)
        item = m.group(1).strip() if m and m.group(1).strip().lower() not in ("barang",) else ""
        if item.lower() in ("berdasarkan nama barang", "nama barang"):
            item = ""
        return _ok(_fmt_erp_response("Histori Pembelian Barang", await _call_mcp_tool(session, trace, "inventory_query", {"query_type": "purchase_history", "item_name": item})))
    if re.search(r"purchase\s+order", lower):
        return _ok(_fmt_erp_response("Daftar Purchase Order Belum Selesai", await _call_mcp_tool(session, trace, "inventory_query", {"query_type": "open_pos"})))
    if re.search(r"purchase\s+request", lower):
        return _ok(_fmt_erp_response("Purchase Request Belum Disetujui", await _call_mcp_tool(session, trace, "inventory_query", {"query_type": "unapproved_prs"})))
    if re.search(r"mutasi\s+barang", lower):
        return _ok(_fmt_erp_response("Histori Mutasi Barang", await _call_mcp_tool(session, trace, "inventory_query", {"query_type": "stock_movements"})))
    if re.search(r"nilai\s+persediaan", lower):
        return _ok(_fmt_erp_response("Laporan Nilai Persediaan per Kategori", await _call_mcp_tool(session, trace, "inventory_query", {"query_type": "inventory_valuation"})))

    # --- E. DEPT 7: POS & F&B (Q66–Q75) ---
    if re.search(r"penjualan\s+seluruh\s+outlet", lower):
        return _ok(_fmt_erp_response("Total Penjualan Seluruh Outlet Hari Ini", await _call_mcp_tool(session, trace, "pos_query", {"query_type": "outlet_sales_today"})))
    if re.search(r"omzet\s+restoran", lower):
        return _ok(_fmt_erp_response("Omzet Restoran Hari Ini", await _call_mcp_tool(session, trace, "pos_query", {"query_type": "restaurant_revenue_today"})))
    if re.search(r"transaksi\s+pos.*bill|nomor\s+bill", lower):
        bill = _extract_bill_no(message) or ""
        return _ok(_fmt_erp_response("Detail Transaksi POS by Bill", await _call_mcp_tool(session, trace, "pos_query", {"query_type": "bill_lookup", "bill_no": bill})))
    if re.search(r"berdasarkan\s+nama\s+outlet|transaksi\s+outlet", lower):
        m = re.search(r"outlet\s+([A-Za-z &]+)$", message, re.IGNORECASE)
        outlet = m.group(1).strip() if m and "nama outlet" not in m.group(1).lower() else ""
        return _ok(_fmt_erp_response("Transaksi POS per Outlet", await _call_mcp_tool(session, trace, "pos_query", {"query_type": "outlet_transactions", "outlet": outlet})))
    if re.search(r"pos\s+yang\s+belum\s+diposting", lower):
        return _ok(_fmt_erp_response("Transaksi POS Belum Diposting ke GL", await _call_mcp_tool(session, trace, "pos_query", {"query_type": "unposted_to_gl"})))
    if re.search(r"transaksi\s+void|total.*void", lower):
        return _ok(_fmt_erp_response("Total Transaksi Void POS Hari Ini", await _call_mcp_tool(session, trace, "pos_query", {"query_type": "void_today"})))
    if re.search(r"histori\s+refund", lower):
        return _ok(_fmt_erp_response("Histori Refund Transaksi POS", await _call_mcp_tool(session, trace, "pos_query", {"query_type": "refund_history"})))
    if re.search(r"menu\s+dengan\s+penjualan\s+tertinggi|menu\s+terlaris", lower):
        return _ok(_fmt_erp_response("Menu Penjualan Tertinggi", await _call_mcp_tool(session, trace, "pos_query", {"query_type": "top_menu"})))
    if re.search(r"bandingkan\s+penjualan\s+antar.?outlet", lower):
        return _ok(_fmt_erp_response("Perbandingan Penjualan Antar-Outlet Bulan Ini", await _call_mcp_tool(session, trace, "pos_query", {"query_type": "outlet_comparison"})))
    if re.search(r"selisih.*laporan\s+pos.*finance|pos\s+dan\s+laporan\s+finance", lower):
        return _ok(_fmt_erp_response("Rekonsiliasi POS vs Finance", await _call_mcp_tool(session, trace, "pos_query", {"query_type": "pos_vs_finance"})))

    # --- F. DEPT 4: ACCOUNTING AR (Q36–Q45) ---
    if re.search(r"city\s+ledger\s+yang\s+belum\s+diposting", lower):
        return _ok(_fmt_erp_response("Transaksi City Ledger Belum Diposting", await _call_mcp_tool(session, trace, "ar_query", {"query_type": "unposted_city_ledger"})))
    if re.search(r"city\s+ledger.*outstanding|outstanding.*city\s+ledger", lower):
        return _ok(_fmt_erp_response("City Ledger Outstanding Balance", await _call_mcp_tool(session, trace, "ar_query", {"query_type": "city_ledger_outstanding"})))
    if re.search(r"total\s+piutang\s+hotel", lower):
        return _ok(_fmt_erp_response("Total Piutang Hotel (AR)", await _call_mcp_tool(session, trace, "ar_query", {"query_type": "total_ar"})))
    if re.search(r"selisih\s+antara\s+ar\s+dan\s+general\s+ledger|ar\s+dan\s+general\s+ledger", lower):
        return _ok(_fmt_erp_response("Rekonsiliasi AR vs General Ledger", await _call_mcp_tool(session, trace, "ar_query", {"query_type": "ar_vs_gl"})))
    if re.search(r"transaksi\s+ar\s+berdasarkan\s+nama\s+perusahaan", lower):
        return _ok(_fmt_erp_response("Transaksi AR per Perusahaan", await _call_mcp_tool(session, trace, "ar_query", {"query_type": "by_company", "company": ""})))
    if re.search(r"histori\s+pembayaran\s+dari\s+perusahaan", lower):
        return _ok(_fmt_erp_response("Histori Pembayaran Perusahaan (AR)", await _call_mcp_tool(session, trace, "ar_query", {"query_type": "payment_history", "company": ""})))
    if re.search(r"total\s+outstanding\s+berdasarkan\s+masing-masing\s+customer", lower):
        return _ok(_fmt_erp_response("Total Outstanding per Customer (AR)", await _call_mcp_tool(session, trace, "ar_query", {"query_type": "customer_summary"})))
    if re.search(r"deposit\s+yang\s+masih\s+memiliki\s+saldo", lower):
        return _ok(_fmt_erp_response("Daftar Saldo Deposit Tamu", await _call_mcp_tool(session, trace, "ar_query", {"query_type": "deposit_balances"})))
    if re.search(r"aging\s+piutang", lower):
        return _ok(_fmt_erp_response("Rekap Aging Piutang (AR)", await _call_mcp_tool(session, trace, "ar_query", {"query_type": "aging_report"})))
    if re.search(r"invoice\s+yang\s+sudah\s+melewati\s+jatuh\s+tempo", lower):
        return _ok(_fmt_erp_response("Invoice AR Jatuh Tempo (Overdue)", await _call_mcp_tool(session, trace, "ar_query", {"query_type": "overdue_invoices"})))

    # --- G. DEPT 5: ACCOUNTING AP (Q46–Q53) ---
    if re.search(r"hutang\s+hotel\s+kepada\s+supplier", lower):
        return _ok(_fmt_erp_response("Daftar Hutang Hotel ke Supplier (AP)", await _call_mcp_tool(session, trace, "ap_query", {"query_type": "supplier_payables"})))
    if re.search(r"total\s+outstanding\s+account\s+payable", lower):
        return _ok(_fmt_erp_response("Total Outstanding Account Payable (AP)", await _call_mcp_tool(session, trace, "ap_query", {"query_type": "total_ap"})))
    if re.search(r"invoice\s+supplier\s+yang\s+belum\s+dibayar", lower):
        return _ok(_fmt_erp_response("Invoice Supplier Belum Dibayar", await _call_mcp_tool(session, trace, "ap_query", {"query_type": "unpaid_invoices"})))
    if re.search(r"pembayaran\s+berdasarkan\s+nama\s+supplier", lower):
        return _ok(_fmt_erp_response("Histori Pembayaran Supplier", await _call_mcp_tool(session, trace, "ap_query", {"query_type": "payment_history", "supplier": ""})))
    if re.search(r"invoice\s+yang\s+sudah\s+jatuh\s+tempo", lower):
        return _ok(_fmt_erp_response("Invoice Supplier Jatuh Tempo (AP Overdue)", await _call_mcp_tool(session, trace, "ap_query", {"query_type": "overdue_invoices"})))
    if re.search(r"total\s+pembayaran\s+supplier\s+bulan\s+ini", lower):
        return _ok(_fmt_erp_response("Total Pembayaran Supplier Bulan Ini", await _call_mcp_tool(session, trace, "ap_query", {"query_type": "monthly_payments"})))
    if re.search(r"invoice\s+yang\s+tercatat\s+dua\s+kali|duplikat", lower):
        return _ok(_fmt_erp_response("Deteksi Duplikasi Invoice Supplier", await _call_mcp_tool(session, trace, "ap_query", {"query_type": "duplicate_invoices"})))
    if re.search(r"rekap\s+hutang\s+berdasarkan\s+supplier", lower):
        return _ok(_fmt_erp_response("Rekap Hutang per Supplier", await _call_mcp_tool(session, trace, "ap_query", {"query_type": "summary_by_supplier"})))

    # --- H. DEPT 6: GENERAL LEDGER & FINANCE (Q54–Q65) ---
    if re.search(r"profit\s+and\s+loss|laba\s+rugi", lower):
        return _ok(_fmt_erp_response("Laporan Profit & Loss Bulan Ini", await _call_mcp_tool(session, trace, "gl_finance_query", {"query_type": "profit_and_loss"})))
    if re.search(r"total\s+pendapatan\s+hotel\s+hari\s+ini", lower):
        return _ok(_fmt_erp_response("Total Pendapatan Hotel Hari Ini (GL)", await _call_mcp_tool(session, trace, "gl_finance_query", {"query_type": "total_revenue_today"})))
    if re.search(r"balance\s+sheet|neraca", lower):
        return _ok(_fmt_erp_response("Laporan Balance Sheet", await _call_mcp_tool(session, trace, "gl_finance_query", {"query_type": "balance_sheet"})))
    if re.search(r"selisih\s+antara\s+trial\s+balance\s+dan\s+general\s+ledger|trial\s+balance\s+dan\s+general\s+ledger", lower):
        return _ok(_fmt_erp_response("Rekonsiliasi Trial Balance vs General Ledger", await _call_mcp_tool(session, trace, "gl_finance_query", {"query_type": "tb_vs_gl"})))
    if re.search(r"trial\s+balance", lower):
        return _ok(_fmt_erp_response("Laporan Trial Balance", await _call_mcp_tool(session, trace, "gl_finance_query", {"query_type": "trial_balance"})))
    if re.search(r"pengeluaran\s+operasional\s+bulan\s+ini", lower):
        return _ok(_fmt_erp_response("Total Pengeluaran Operasional Bulan Ini", await _call_mcp_tool(session, trace, "gl_finance_query", {"query_type": "monthly_expenses"})))
    if re.search(r"cash\s+flow|arus\s+kas", lower):
        return _ok(_fmt_erp_response("Laporan Cash Flow Hotel", await _call_mcp_tool(session, trace, "gl_finance_query", {"query_type": "cash_flow"})))
    if re.search(r"jurnal\s+berdasarkan\s+nomor\s+voucher|voucher", lower):
        vno = _extract_voucher_no(message) or ""
        return _ok(_fmt_erp_response("Jurnal Berdasarkan Nomor Voucher", await _call_mcp_tool(session, trace, "gl_finance_query", {"query_type": "voucher_lookup", "voucher_no": vno})))
    if re.search(r"jurnal\s+yang\s+belum\s+diposting", lower):
        return _ok(_fmt_erp_response("Jurnal GL Belum Diposting", await _call_mcp_tool(session, trace, "gl_finance_query", {"query_type": "unposted_journals"})))
    if re.search(r"kode\s+account", lower):
        ac = _extract_account_code(message) or ""
        return _ok(_fmt_erp_response("Transaksi GL per Kode Account", await _call_mcp_tool(session, trace, "gl_finance_query", {"query_type": "account_transactions", "account_code": ac})))
    if re.search(r"bandingkan\s+pendapatan\s+bulan\s+ini", lower):
        return _ok(_fmt_erp_response("Perbandingan Pendapatan Bulan Ini vs Bulan Lalu", await _call_mcp_tool(session, trace, "gl_finance_query", {"query_type": "mom_comparison"})))
    if re.search(r"kondisi\s+keuangan\s+hotel", lower):
        return _ok(_fmt_erp_response("Ringkasan Kondisi Keuangan Hotel", await _call_mcp_tool(session, trace, "gl_finance_query", {"query_type": "financial_summary"})))

    # --- I. DEPT 2: HOUSEKEEPING (Q16–Q25 + Q86 OO count) ---
    if re.search(r"status\s+seluruh\s+kamar|status\s+semua\s+kamar", lower):
        return _ok(_fmt_erp_response("Status Seluruh Kamar (HK)", await _call_mcp_tool(session, trace, "hk_operations_query", {"query_type": "all_status"})))
    if re.search(r"berstatus\s+dirty|kamar.*dirty", lower):
        return _ok(_fmt_erp_response("Jumlah Kamar Dirty", await _call_mcp_tool(session, trace, "hk_operations_query", {"query_type": "dirty_count"})))
    if re.search(r"berstatus\s+clean|kamar.*clean", lower):
        return _ok(_fmt_erp_response("Jumlah Kamar Clean", await _call_mcp_tool(session, trace, "hk_operations_query", {"query_type": "clean_count"})))
    if re.search(r"belum\s+selesai\s+dibersihkan", lower):
        return _ok(_fmt_erp_response("Kamar Belum Selesai Dibersihkan", await _call_mcp_tool(session, trace, "hk_operations_query", {"query_type": "uncleaned_rooms"})))
    if re.search(r"out\s+of\s+order", lower):
        if re.search(r"berapa\s+jumlah", lower):
            return _ok(_fmt_erp_response("Jumlah Kamar Out of Order (OO)", await _call_mcp_tool(session, trace, "engineering_query", {"query_type": "ooo_count"})))
        return _ok(_fmt_erp_response("Kamar Berstatus Out of Order (OO)", await _call_mcp_tool(session, trace, "hk_operations_query", {"query_type": "ooo_rooms"})))
    if re.search(r"pemeriksaan\s+housekeeping", lower):
        return _ok(_fmt_erp_response("Kamar Membutuhkan Pemeriksaan HK", await _call_mcp_tool(session, trace, "hk_operations_query", {"query_type": "inspection_needed"})))
    if re.search(r"housekeeping.*berbeda.*front\s+office|discrepancy", lower):
        return _ok(_fmt_erp_response("Discrepancy Status HK vs Front Office", await _call_mcp_tool(session, trace, "hk_operations_query", {"query_type": "hk_fo_discrepancy"})))
    if re.search(r"belum\s+diinspeksi", lower):
        return _ok(_fmt_erp_response("Kamar Belum Diinspeksi", await _call_mcp_tool(session, trace, "hk_operations_query", {"query_type": "uninspected_rooms"})))
    if re.search(r"rekap\s+pekerjaan\s+housekeeping", lower):
        return _ok(_fmt_erp_response("Rekap Pekerjaan Housekeeping Hari Ini", await _call_mcp_tool(session, trace, "hk_operations_query", {"query_type": "daily_recap"})))
    if re.search(r"histori\s+perubahan\s+status\s+kamar", lower):
        return _ok(_fmt_erp_response("Histori Perubahan Status Kamar", await _call_mcp_tool(session, trace, "hk_operations_query", {"query_type": "status_history"})))

    # --- J. DEPT 3: RESERVATION & OTA (Q26–Q35) ---
    if re.search(r"reservasi\s+yang\s+masuk\s+hari\s+ini", lower):
        return _ok(_fmt_erp_response("Seluruh Reservasi Masuk Hari Ini", await _call_mcp_tool(session, trace, "fo_operations_query", {"query_type": "bookings_created_today"})))
    if re.search(r"booking\.com", lower):
        return _ok(_fmt_erp_response("Reservasi dari Booking.com", await _call_mcp_tool(session, trace, "fo_operations_query", {"query_type": "ota_channel_list", "query": "Booking.com"})))
    if re.search(r"\bagoda\b", lower):
        return _ok(_fmt_erp_response("Reservasi dari Agoda", await _call_mcp_tool(session, trace, "fo_operations_query", {"query_type": "ota_channel_list", "query": "Agoda"})))
    if re.search(r"\btraveloka\b", lower):
        return _ok(_fmt_erp_response("Reservasi dari Traveloka", await _call_mcp_tool(session, trace, "fo_operations_query", {"query_type": "ota_channel_list", "query": "Traveloka"})))
    if re.search(r"ota\s+yang\s+belum\s+masuk\s+ke\s+sistem", lower):
        return _ok(_fmt_erp_response("Reservasi OTA Belum Masuk PMS", await _call_mcp_tool(session, trace, "fo_operations_query", {"query_type": "ota_unsynced"})))
    if re.search(r"gagal\s+sinkronisasi", lower):
        return _ok(_fmt_erp_response("Reservasi Gagal Sinkronisasi OTA", await _call_mcp_tool(session, trace, "fo_operations_query", {"query_type": "ota_failed_sync"})))
    if re.search(r"double\s+booking", lower):
        return _ok(_fmt_erp_response("Deteksi Double Booking", await _call_mcp_tool(session, trace, "fo_operations_query", {"query_type": "double_bookings"})))
    if re.search(r"room\s+assignment|belum\s+mendapatkan\s+kamar", lower):
        return _ok(_fmt_erp_response("Reservasi Belum Room Assignment", await _call_mcp_tool(session, trace, "fo_operations_query", {"query_type": "unassigned_rooms"})))
    if re.search(r"\btentative\b", lower):
        return _ok(_fmt_erp_response("Daftar Reservasi Tentative", await _call_mcp_tool(session, trace, "fo_operations_query", {"query_type": "tentative_bookings"})))
    if re.search(r"perbedaan\s+harga\s+kamar.*ota|rate\s+parity", lower):
        return _ok(_fmt_erp_response("Audit Rate Parity PMS vs OTA", await _call_mcp_tool(session, trace, "fo_operations_query", {"query_type": "ota_rate_parity"})))

    # --- K. DEPT 1: FRONT OFFICE (Q01–Q15) ---
    if re.search(r"sedang\s+menginap|in.?house", lower):
        return _ok(_fmt_erp_response("Tamu Sedang Menginap (In-House)", await _call_mcp_tool(session, trace, "fo_operations_query", {"query_type": "in_house"})))
    if re.search(r"vip\s+yang\s+akan\s+datang|tamu\s+vip", lower):
        return _ok(_fmt_erp_response("Daftar Tamu VIP Datang Hari Ini", await _call_mcp_tool(session, trace, "fo_operations_query", {"query_type": "vip_arrivals"})))
    if re.search(r"dijadwalkan\s+check[\s_-]?in|arrivals", lower):
        return _ok(_fmt_erp_response("Tamu Dijadwalkan Check-In Hari Ini", await _call_mcp_tool(session, trace, "fo_operations_query", {"query_type": "arrivals_today"})))
    if re.search(r"check[\s_-]?out\s+besok", lower):
        return _ok(_fmt_erp_response("Tamu Akan Check-Out Besok", await _call_mcp_tool(session, trace, "fo_operations_query", {"query_type": "departures_tomorrow"})))
    if re.search(r"belum\s+melakukan\s+proses\s+check[\s_-]?out", lower):
        return _ok(_fmt_erp_response("Tamu Belum Proses Check-Out", await _call_mcp_tool(session, trace, "fo_operations_query", {"query_type": "pending_checkout"})))
    if re.search(r"cari\s+reservasi.*nama\s+tamu|cari\s+tamu", lower):
        g = _extract_guest_name(message) or ""
        return _ok(_fmt_erp_response("Pencarian Reservasi by Nama Tamu", await _call_mcp_tool(session, trace, "fo_operations_query", {"query_type": "search_guest", "query": g})))
    if re.search(r"cari\s+reservasi.*confirmation|nomor\s+confirmation", lower):
        c = _extract_first_booking_code(message) or ""
        return _ok(_fmt_erp_response("Pencarian Reservasi by Confirmation Code", await _call_mcp_tool(session, trace, "fo_operations_query", {"query_type": "search_code", "query": c})))
    if re.search(r"tersedia\s+untuk\s+malam\s+ini|kamar\s+yang\s+masih\s+tersedia", lower):
        return _ok(_fmt_erp_response("Kamar Tersedia Malam Ini", await _call_mcp_tool(session, trace, "fo_operations_query", {"query_type": "available_tonight"})))
    if re.search(r"kamar\s+yang\s+masih\s+vacant|\bvacant\b", lower):
        return _ok(_fmt_erp_response("Daftar Kamar Vacant", await _call_mcp_tool(session, trace, "fo_operations_query", {"query_type": "vacant_rooms"})))
    if re.search(r"kamar\s+yang\s+sudah\s+occupied|\boccupied\b", lower):
        return _ok(_fmt_erp_response("Daftar Kamar Occupied", await _call_mcp_tool(session, trace, "fo_operations_query", {"query_type": "occupied_rooms"})))
    if re.search(r"belum\s+melakukan\s+deposit", lower):
        return _ok(_fmt_erp_response("Reservasi Belum Deposit", await _call_mcp_tool(session, trace, "fo_operations_query", {"query_type": "unpaid_deposits"})))
    if re.search(r"room\s+revenue\s+hari\s+ini", lower):
        return _ok(_fmt_erp_response("Total Room Revenue Hari Ini", await _call_mcp_tool(session, trace, "fo_operations_query", {"query_type": "room_revenue_today"})))
    if re.search(r"belum\s+menyelesaikan\s+pembayaran", lower):
        return _ok(_fmt_erp_response("Tamu Belum Menyelesaikan Pembayaran", await _call_mcp_tool(session, trace, "fo_operations_query", {"query_type": "unpaid_balances"})))
    if re.search(r"informasi\s+folio|nomor\s+folio", lower):
        fol = _extract_folio_number(message) or _extract_first_booking_code(message) or context.get("last_booking_code", "")
        return _ok(_fmt_erp_response("Informasi Folio Tamu", await _call_mcp_tool(session, trace, "fo_operations_query", {"query_type": "folio_lookup", "query": fol})))
    if re.search(r"histori\s+transaksi\s+tamu.*nomor\s+kamar", lower):
        rm = _extract_room_number(message) or context.get("last_room_number", "301")
        return _ok(_fmt_erp_response(f"Histori Transaksi Kamar {rm}", await _call_mcp_tool(session, trace, "fo_operations_query", {"query_type": "room_history", "query": rm})))

    # --- L. GENERIC CONVENIENCE COMMANDS (Invoice, Availability, Guest Request, Room Rack) ---
    if re.search(r"\b(invoice|tagihan|folio|bill|struk)\b", lower):
        code = _extract_first_booking_code(message) or context.get("last_booking_code")
        if code:
            inv = await _call_mcp_tool(session, trace, "generate_invoice", {"booking_code": code})
            context["last_booking_code"] = code
            return _ok(
                f"Invoice **{inv['booking_code']}** ({inv['guest_name']}, Kamar {inv['room_number']}): "
                f"Grand Total **{_rp(inv['grand_total'])}** | Sudah Bayar {_rp(inv['paid_total'])} | **Sisa ({inv['payment_status']}): {_rp(inv['balance_due'])}**."
            )

    if re.search(r"\b(cek|available|tersedia|kosong|availability)\b", lower):
        check_in, check_out, nights = _extract_dates(message, business_date)
        room_type = _extract_room_type(message)
        avail = await _call_mcp_tool(
            session, trace, "check_availability",
            {"check_in": check_in, "check_out": check_out, **({"room_type": room_type} if room_type else {})},
        )
        avail_list = avail if isinstance(avail, list) else [avail] if avail else []
        lines = [
            f"- Kamar **{r['room_number']}** ({r['room_type']}) — {_rp(r['rate_per_night'])}/malam • est. {nights} mlm: **{_rp(r['estimated_total'])}** [{r['housekeeping_status']}]"
            for r in avail_list
        ]
        return _ok(f"Kamar tersedia untuk **{check_in} s/d {check_out}** ({nights} malam):\n" + ("\n".join(lines) if lines else "Tidak ada kamar kosong."))

    if re.search(r"\b(minta|request|handuk|bantal|rusak|ac|bersih|runner)\b", lower):
        room_num = _extract_room_number(message) or context.get("last_room_number")
        if room_num:
            req_type = "maintenance" if re.search(r"rusak|ac|bocor|mati", lower) else "guest_request"
            prio = "high" if re.search(r"urgent|segera|cepat|rusak", lower) else "medium"
            req = await _call_mcp_tool(
                session, trace, "create_guest_request",
                {"room_number": room_num, "description": message.strip(), "request_type": req_type, "priority": prio},
            )
            return _ok(f"Request Runner **#{req['id']}** untuk Kamar **{room_num}** (`{req_type}`, `{prio}`) sudah dicatat!", refresh=True)

    if re.search(r"\b(rack|okupansi|occupancy|summary)\b", lower):
        rack = await _call_mcp_tool(session, trace, "get_room_rack", {"target_date": business_date, "days": 7})
        c = rack["counts"]
        return _ok(f"Status **PowerFO Room Rack** ({business_date}): VC={c['VC']}, VD={c['VD']}, OC={c['OC']}, OD={c['OD']}, OO={c['OO']}.")

    if ds_match is not None:
        return await _dispatch_dataset_match(ds_match)

    return _ok(
        "Halo! Saya **PowerPro Enterprise AI Agent** yang terhubung ke tool laporan dan baca-saja (`hotel-mcp`). "
        "Kamu bisa tanya soal **FO/Reservasi, Housekeeping, OTA, AR, AP, General Ledger, POS F&B, Inventory, Engineering, IT Support, Glosarium 200 istilah, Troubleshooting, dan Analisis Manajemen** "
        "— mode ini tidak membuat atau mengubah data."
    )


async def run_agent_turn(
    message: str,
    db_path: str | Path,
    pending_action: dict[str, Any] | None = None,
    confirm_pending: bool | None = None,
    session_context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Run one conversational/confirmation turn against `hotel-mcp` over real stdio MCP."""
    trace: list[dict[str, Any]] = []
    context: dict[str, Any] = dict(session_context or {})
    # Fail-closed sama seperti registrasi tool: tolak alur tulis hanya
    # ketika HOTEL_MCP_WRITES_ENABLED tidak aktif (default produksi).
    if (pending_action is not None or _is_write_request(message)) and not mcp_writes_enabled():
        return {
            "reply": (
                "MCP ini hanya-baca, jadi saya tidak dapat membuat atau mengubah data hotel. "
                "Saya bisa membantu membaca status, laporan, atau menyiapkan analisis SELECT."
            ),
            "pending_action": None,
            "refresh_dashboard": False,
            "trace": trace,
            "context": context,
        }
    server_params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "hotel_mcp.server", "--db-path", str(db_path)],
        env={
            **os.environ,
            "PYTHONPATH": str(Path(__file__).resolve().parents[1] / "src"),
        },
        cwd=str(Path(__file__).resolve().parents[1]),
    )

    async with stdio_client(server_params) as (read_stream, write_stream):
        async with ClientSession(read_stream, write_stream) as session:
            await session.initialize()

            audit_res = await session.read_resource("hotel://night-audits")
            audit_data = json.loads(audit_res.contents[0].text)
            business_date = audit_data["business_date"]

            if pending_action is not None:
                if confirm_pending is True or _is_affirmative(message):
                    return await _execute_pending(session, trace, pending_action, context)
                if confirm_pending is False or _is_negative(message):
                    return {
                        "reply": "Baik, aksi dibatalkan — tidak ada perubahan yang disimpan ke database.",
                        "pending_action": None,
                        "refresh_dashboard": False,
                        "trace": trace,
                        "context": context,
                        "mode": pending_action.get("mode", "builtin-mcp-agent"),
                    }

            gemini_cfg = _try_gemini_supported()
            if gemini_cfg is not None:
                llm_out = await _run_with_gemini(
                    session, trace, message, business_date, gemini_cfg, context
                )
                if llm_out is not None:
                    return llm_out

            llm_cfg = _try_llm_agent_supported()
            if llm_cfg is not None:
                llm_out = await _run_with_external_llm(
                    session, trace, message, business_date, llm_cfg, context
                )
                if llm_out is not None:
                    return llm_out

            return await _run_builtin_agent(session, trace, message, business_date, context)
