@echo off
rem AR7b: baja de kifubara (con tu sesion) las partidas de los kifubara.txt, como mucho 100 al dia.
rem Antes: kifubara_chrome.bat e iniciar sesion. Opciones: --simular, --max N, --reintentar
cd /d "%~dp0"
python "%~dp0kifumaster\kifubara_bajar.py" %*
pause
