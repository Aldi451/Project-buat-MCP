@echo off
setlocal

echo.
echo ================================================================
echo  PowerFO Hotel System - Konsol Database & MCP (Lokal Windows)
echo ================================================================
echo.

set "PROJECT_DIR=%~dp0"
set "PY=%PROJECT_DIR%.venv\Scripts\python.exe"

if not exist "%PY%" goto missing_venv

cd /d "%PROJECT_DIR%"
if errorlevel 1 goto project_error

"%PY%" -c "import hotel_mcp.web" >nul 2>&1
if errorlevel 1 goto install_dependencies
goto run_server

:install_dependencies
echo [INFO] Dependensi konsol belum siap. Menyiapkan project dan web dependencies...
"%PY%" -m pip install -e ".[web]"
if errorlevel 1 goto install_error

:run_server
echo.
echo [INFO] Menjalankan konsol lokal di http://127.0.0.1:8850
echo [INFO] Tekan Ctrl+C untuk berhenti.
echo.
"%PY%" -m hotel_mcp.web --local-admin --host 127.0.0.1 --port 8850
if errorlevel 1 goto server_error
exit /b 0

:missing_venv
echo [ERROR] Virtual environment project tidak ditemukan:
echo         "%PY%"
echo Buat dengan: py -m venv "%PROJECT_DIR%.venv"
pause
exit /b 1

:project_error
echo [ERROR] Tidak dapat membuka folder project: "%PROJECT_DIR%"
pause
exit /b 1

:install_error
echo [ERROR] Instalasi dependency gagal. Periksa koneksi dan pesan error di atas.
pause
exit /b 1

:server_error
echo [ERROR] Konsol web gagal dijalankan. Periksa pesan error di atas.

pause
exit /b 1
