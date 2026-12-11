@echo off
rem AR7: indice de partidas de kifubara.app desde su listado publico (una pagina de 50 cada 6-8 s, respeta robots.txt).
rem Por defecto hasta el 1-1-2026; --desde AAAA-MM-DD para ir mas atras. Reanudable. No baja SGF.
cd /d "%~dp0"
python "%~dp0kifumaster\kifubara_crawl.py" %*
pause
