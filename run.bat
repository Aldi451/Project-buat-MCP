@echo off

echo.
echo ================================================================
echo  PowerFO Hotel System - Web Dashboard (Lokal Windows)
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

rem Cek apakah venv sudah ada
if exist ".venv\python.exe" goto venv_exists
goto create_venv

:create_venv
echo.
echo [INFO] Membuat virtual environment (.venv) ...
%PY% -m venv .venv
if errorlevel 1 goto venv_error
goto venv_ready

:venv_error
echo [ERROR] Gagal membuat .venv
pause
exit /b 1

:venv_exists
echo [INFO] Virtual environment (.venv) sudah ada.

:venv_ready

rem Aktifkan venv
call .venv\Scripts\activate.bat
if errorlevel 1 goto activate_error
goto install_deps

:activate_error
echo [ERROR] Gagal mengaktifkan .venv\Scripts\activate.bat
pause
exit /b 1

:install_deps
echo.
echo [INFO] Install / update dependencies ...
pip install --upgrade pip >nul 2>&1
pip install starlette uvicorn "mcp>=2.0.0" pydantic pytest >nul 2>&1

rem Install package secara editable
pip install --no-deps -e . >nul 2>&1

rem Set PYTHONPATH ke src
set PYTHONPATH=%PROJECT_DIR%src;%PYTHONPATH%

goto run_server

:run_server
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

pause
