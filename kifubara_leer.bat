@echo off
rem AR7: indice de partidas de kifubara.app desde su listado publico (una pagina de 50 cada 6-8 s, respeta robots.txt).
rem Torneo a torneo (y por anos si pasa de 500): la primera vez todo, ~6 h. Reanudable. No baja SGF.
cd /d "%~dp0"
python "%~dp0kifumaster\kifubara_crawl.py" %*
pause
