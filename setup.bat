@echo off
title Sistem Agenda & Sertifikat - Setup
cd /d "%~dp0"
echo.
echo  == Sistem Agenda & Sertifikat: setup (sekali jalan, butuh internet untuk pip) ==
echo.
where py >nul 2>nul && (set PY=py -3) || (set PY=python)
if not exist ".venv\Scripts\python.exe" (
    echo  Membuat virtual environment...
    %PY% -m venv .venv || goto :gagal
)
echo  Memasang paket Python...
".venv\Scripts\python.exe" -m pip install --upgrade pip -q
".venv\Scripts\python.exe" -m pip install -r requirements.txt -q || goto :gagal
echo  Menyiapkan database...
set FLASK_APP=sima
".venv\Scripts\python.exe" -m flask init-db || goto :gagal
echo.
echo  Setup selesai. Jalankan aplikasi dengan: jalankan.bat
pause
exit /b 0
:gagal
echo.
echo  Setup GAGAL. Pastikan Python 3.10+ terpasang (python.org).
pause
exit /b 1
