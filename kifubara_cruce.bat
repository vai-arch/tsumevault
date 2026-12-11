@echo off
rem AR7: que partidas que nos faltan estan en kifubara (por defecto solo Main; --todas para todas las fases).
rem Escribe kifumaster\data\kifubara_faltan.csv y un kifubara.txt en cada edicion con alguna.
cd /d "%~dp0"
python "%~dp0kifumaster\kifubara_cruce.py" %*
pause
