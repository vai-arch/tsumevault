@echo off
rem Listado de completitud del archivo (torneo, edicion, seccion y fase con su % de partidas con SGF)
rem en kifumaster\data\completitud.csv (se abre con Excel).
cd /d "%~dp0"
python "%~dp0kifumaster\kifu_completitud.py"
pause
