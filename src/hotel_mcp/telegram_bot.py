"""Telegram front end for the hotel skills agent (optional dependency: telegram)."""
from __future__ import annotations

import asyncio
import json
import logging
import os
import sqlite3
from pathlib import Path
from typing import Any

from telegram import Update
from telegram.ext import Application, CommandHandler, ContextTypes, MessageHandler, filters

from hotel_mcp.agent import run_agent_turn

log = logging.getLogger("hotel-mcp.telegram")
_FIELDS = ("hotel", "name", "department", "position", "email", "timezone")
_LABELS = {
    "hotel": "Nama hotel/properti",
    "name": "Nama lengkap",
    "department": "Department",
    "position": "Jabatan atau peran (contoh: FC, GM, Owner; ini bukan bukti otorisasi)",
    "email": "Email (opsional, ketik - untuk melewati)",
    "timezone": "Zona waktu hotel (contoh: Asia/Jakarta)",
}


def _connect() -> sqlite3.Connection:
    path = Path(os.getenv("HOTEL_TELEGRAM_PROFILES_DB", "./data/telegram_profiles.sqlite3"))
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.execute("CREATE TABLE IF NOT EXISTS profiles (telegram_user_id INTEGER PRIMARY KEY, profile_json TEXT NOT NULL, updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)")
    conn.commit()
    return conn


def get_profile(user_id: int) -> dict[str, Any] | None:
    with _connect() as conn:
        row = conn.execute("SELECT profile_json FROM profiles WHERE telegram_user_id=?", (user_id,)).fetchone()
    return json.loads(row[0]) if row else None


def save_profile(user_id: int, profile: dict[str, str]) -> None:
    with _connect() as conn:
        conn.execute("INSERT INTO profiles(telegram_user_id,profile_json) VALUES(?,?) ON CONFLICT(telegram_user_id) DO UPDATE SET profile_json=excluded.profile_json, updated_at=CURRENT_TIMESTAMP", (user_id, json.dumps(profile, ensure_ascii=False)))


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.effective_message.reply_text(
        "Halo! Saya asisten hotel berbasis skill. Gunakan /register untuk mendaftarkan konteks profil, "
        "/me untuk melihatnya, atau /help untuk bantuan. Profil yang dimasukkan adalah deklarasi pengguna, "
        "bukan verifikasi jabatan maupun pemberian hak akses."
    )


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.effective_message.reply_text("Perintah: /register (isi/perbarui profil), /me (lihat profil), /cancel (batalkan). Setelah profil tersimpan, kirim pertanyaan hotel. Data profil disimpan lokal di server; jangan kirim kredensial atau data tamu sensitif.")


async def register(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    context.user_data["profile_form"] = {}
    context.user_data["profile_field"] = 0
    await update.effective_message.reply_text("Pendaftaran profil. Jawab pertanyaan berikut. Gunakan /cancel kapan saja.\n\n" + _LABELS[_FIELDS[0]])


async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    context.user_data.pop("profile_form", None)
    context.user_data.pop("profile_field", None)
    await update.effective_message.reply_text("Pendaftaran dibatalkan.")


async def me(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    profile = get_profile(update.effective_user.id)
    if not profile:
        await update.effective_message.reply_text("Profil belum terdaftar. Gunakan /register.")
        return
    await update.effective_message.reply_text("Profil tersimpan (deklarasi pengguna, tidak terverifikasi):\n" + "\n".join(f"{_LABELS[key].split(' (')[0]}: {value or '—'}" for key, value in profile.items()))


async def on_text(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user_id = update.effective_user.id
    text = (update.effective_message.text or "").strip()
    if "profile_form" in context.user_data:
        form = context.user_data["profile_form"]
        idx = context.user_data["profile_field"]
        key = _FIELDS[idx]
        form[key] = "" if text == "-" else text
        idx += 1
        if idx < len(_FIELDS):
            context.user_data["profile_field"] = idx
            await update.effective_message.reply_text(_LABELS[_FIELDS[idx]])
            return
        save_profile(user_id, form)
        context.user_data.pop("profile_form", None)
        context.user_data.pop("profile_field", None)
        await update.effective_message.reply_text("Profil disimpan. Catatan: profil ini hanya konteks deklaratif; tidak memverifikasi identitas atau hak akses. Silakan kirim pertanyaan hotel.")
        return

    profile = get_profile(user_id)
    if not profile:
        await update.effective_message.reply_text("Sebelum bertanya, daftarkan profil dengan /register.")
        return
    sessions = context.application.bot_data.setdefault("agent_sessions", {})
    agent_context = sessions.setdefault(user_id, {})
    agent_context["telegram_profile"] = profile
    agent_context["telegram_user_id"] = user_id
    db_path = os.getenv("HOTEL_MCP_DB_PATH", "./data/hotel.db")
    try:
        result = await run_agent_turn(text, db_path=db_path, session_context=agent_context)
        sessions[user_id] = result.get("context", agent_context)
        answer = result.get("reply", "Maaf, saya tidak mendapat jawaban.")
        await update.effective_message.reply_text(answer[:4000])
    except Exception:
        log.exception("Agent turn failed for Telegram user %s", user_id)
        await update.effective_message.reply_text("Maaf, terjadi kendala saat memproses pertanyaan. Coba lagi nanti.")


def main() -> None:
    token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    if not token:
        raise SystemExit("Set TELEGRAM_BOT_TOKEN sebelum menjalankan hotel-telegram-bot")
    logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"))
    app = Application.builder().token(token).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("help", help_command))
    app.add_handler(CommandHandler("register", register))
    app.add_handler(CommandHandler("me", me))
    app.add_handler(CommandHandler("cancel", cancel))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, on_text))
    app.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
