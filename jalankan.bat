@echo off
title Sistem Agenda & Sertifikat - Server
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    echo Belum di-setup. Jalankan setup.bat terlebih dahulu.
    pause
    exit /b 1
)
start "" http://localhost:5000
".venv\Scripts\python.exe" run.py %*
pause
