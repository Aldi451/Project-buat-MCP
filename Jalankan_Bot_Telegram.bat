@echo off
setlocal
title MCP AI PowerPro Telegram Bot
chcp 65001 >nul

set "PROJECT=D:\PowerPro\Tools\Web\MCP\MCP_only"
set "PYTHON=%PROJECT%\.venv\Scripts\python.exe"
set "BOT=%PROJECT%\.venv\Scripts\hotel-telegram-bot.exe"

if not exist "%BOT%" (
    echo [ERROR] Hotel Telegram bot tidak ditemukan: %BOT%
    echo Jalankan: %PYTHON% -m pip install -e "%PROJECT%[telegram]"
    pause
    exit /b 1
)

cd /d "%PROJECT%"

echo.
echo Menjalankan MCP AI PowerPro Telegram Bot.
echo Tekan Ctrl+C untuk menghentikan.
echo.

"%BOT%"
if errorlevel 1 (
    echo.
    echo [ERROR] Bot Telegram berhenti. Periksa pesan error di atas.
    pause
)
