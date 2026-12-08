@echo off
:: ============================================================================
:: run.bat - Jalankan PowerFO Hotel Web (hotel-mcp) di Windows Lokal
:: ============================================================================
:: Langkah:
::   1. Cek Python tersedia
::   2. Buat & aktifkan venv jika belum ada
::   3. Install dependencies (starlette, uvicorn, mcp, pydantic, pytest)
::   4. Set PYTHONPATH ke folder src
::   5. Jalankan server di http://localhost:8850
:: ============================================================================

echo.
echo ================================================================
echo  PowerFO Hotel System - Web Dashboard (Lokal Windows)
echo ================================================================
echo.

:: Cek python tersedia
where python >nul 2>&1
if errorlevel 1 goto notfound
set PY=python
goto checkdone

:notfound
where python3 >nul 2>&1
if errorlevel 1 goto nopython
set PY=python3
goto checkdone

:nopython
echo [ERROR] Python tidak ditemukan di PATH.
echo Silakan install Python terlebih dahulu dari https://python.org
echo lalu coba lagi.
pause
exit /b 1

:checkdone
echo [INFO] Python ditemukan: %PY%
%PY% --version

:: Tentukan folder project (lokasi file run.bat)
set PROJECT_DIR=%~dp0
cd /d "%PROJECT_DIR%"

:: Buat venv jika belum ada
if not exist ".venv\python.exe" (
    echo.
    echo [INFO] Membuat virtual environment (.venv) ...
    %PY% -m venv .venv
    if errorlevel 1 (
        echo [ERROR] Gagal membuat .venv
        pause
        exit /b 1
    )
) else (
    echo [INFO] Virtual environment (.venv) sudah ada.
)

:: Aktifkan venv & install dependencies
call .venv\Scripts\activate.bat
if errorlevel 1 (
    echo [ERROR] Gagal mengaktifkan .venv\Scripts\activate.bat
    pause
    exit /b 1
)

echo.
echo [INFO] Install / update dependencies ...
pip install --upgrade pip >nul 2>&1
pip install starlette uvicorn "mcp>=2.0.0" pydantic pytest >nul 2>&1
if errorlevel 1 (
    echo [WARNING] Beberapa dependency mungkin gagal terinstall, coba lanjutkan anyway.
)

:: Install package secara editable agar hotel_mcp / notes_mcp ditemukan dari mana saja
pip install --no-deps -e . >nul 2>&1

:: Set PYTHONPATH ke src
set PYTHONPATH=%PROJECT_DIR%src;%PYTHONPATH%

echo.
echo [INFO] Menjalankan server di http://localhost:8850
echo [INFO] Tekan Ctrl+C untuk berhenti.
echo.
echo ================================================================
echo  LOGIN DEFAULT:
echo    User ID : ADMIN
echo    Password: pps88
echo ================================================================
echo.

python -m uvicorn hotel_mcp.web:create_web_app --factory --host 0.0.0.0 --port 8850

:: Jika server dihentikan, jangan langsung tutup jendela
pause
