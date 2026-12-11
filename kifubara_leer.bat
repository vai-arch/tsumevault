@echo off
rem AR7: indice de partidas de kifubara.app (solo la cabecera de cada pagina, una cada 6-8 s, respeta robots.txt).
rem Reanudable: Ctrl-C cuando quieras y vuelve a lanzarlo. No baja SGF.
cd /d "%~dp0"
python "%~dp0kifumaster\kifubara_crawl.py" %*
pause
