@echo off
rem Catalogo v2: cruza las partidas de Go to Everyone con kifubara y el archivo (informe, no cambia nada)
cd /d "%~dp0"
python "%~dp0kifumaster\gte_cruce.py" %*
pause
