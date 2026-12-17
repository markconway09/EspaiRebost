@echo off
rem Arrenca l'Espai Rebost. Feu-hi doble clic. Per aturar-lo, tanqueu aquesta finestra o premeu Ctrl+C.
chcp 65001 >nul
title Espai Rebost
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo No s'ha trobat l'entorn de Python ^(.venv^).
    echo Instal·leu-lo primer: python -m venv .venv  i  .venv\Scripts\pip install -r requirements.txt
    pause
    exit /b 1
)

echo Arrencant l'Espai Rebost...
echo El navegador s'obrira sol quan el programa estigui a punt (http://localhost:8000).
echo A les tauletes: http://^<IP d'aquest ordinador^>:8000
echo.

rem En segon pla: espera que el programa respongui (fins a 60 s) i obre el navegador
start "" /b powershell -NoProfile -WindowStyle Hidden -Command "for ($i = 0; $i -lt 60; $i++) { try { Invoke-WebRequest -Uri 'http://127.0.0.1:8000/entrar/' -UseBasicParsing -TimeoutSec 2 | Out-Null; Start-Process 'http://localhost:8000'; break } catch { Start-Sleep -Seconds 1 } }"

".venv\Scripts\python.exe" servidor.py

echo.
echo El programa s'ha aturat.
pause
