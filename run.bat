@echo off

echo.
echo ================================================================
echo  PowerFO Hotel System - Konsol Database & MCP (Lokal Windows)
echo ================================================================
echo.

rem Cek python tersedia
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

rem Tentukan folder project
set PROJECT_DIR=%~dp0
cd /d "%PROJECT_DIR%"

echo [INFO] Install / update dependencies ...
%PY% -m pip install --upgrade pip >nul 2>&1
%PY% -m pip install starlette uvicorn "mcp>=2.0.0" pydantic >nul 2>&1
if errorlevel 1 goto pip_error

rem Install package secara editable
%PY% -m pip install --no-deps -e . >nul 2>&1
if errorlevel 1 goto pip_error

goto run_server

:pip_error
echo [WARNING] Beberapa dependency mungkin gagal terinstall, coba lanjutkan anyway.

:run_server
echo.
echo [INFO] Menjalankan konsol lokal di http://127.0.0.1:8850
echo [INFO] Tekan Ctrl+C untuk berhenti.
echo.
echo ================================================================
echo  KONSOL PENGATURAN DATABASE (tanpa login):
echo    Buka http://127.0.0.1:8850 untuk kelola database
echo    FO / POS / BO / custom + pindai skema.
echo    Akses selain localhost memerlukan admin token.
echo ================================================================
echo.

%PY% -m hotel_mcp.web --local-admin --host 127.0.0.1 --port 8850

pause
