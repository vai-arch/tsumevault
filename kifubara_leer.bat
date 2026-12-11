@echo off
rem AR7: indice de partidas de kifubara.app desde su listado publico (una pagina de 50 cada 6-8 s, respeta robots.txt).
rem Ano a ano; por defecto solo 2026; --desde 1900-01-01 para todo el historico (~6 h). Reanudable. No baja SGF.
cd /d "%~dp0"
python "%~dp0kifumaster\kifubara_crawl.py" %*
pause
