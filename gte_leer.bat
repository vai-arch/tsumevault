@echo off
rem Catalogo v2: lee de Go to Everyone las paginas de los torneos seguidos (sin SGF). Opciones: --atras N, --solo jp/honinbo
cd /d "%~dp0"
python "%~dp0kifumaster\gte_leer.py" %*
pause
