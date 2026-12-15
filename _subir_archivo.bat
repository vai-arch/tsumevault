@echo off
rem Sube al servidor los SGF nuevos del PC (los de kifubara o los que bajes a mano) y el registro de kifubara, y el
rem servidor rehace su catalogo. Desde el 15-dic-2026 el servidor es el original del archivo: archive.db ya NO se
rem sube desde aqui (la hace el servidor) y nada se mueve alli. Normalmente no hace falta: lo hace diario.bat.
rem   .\_subir_archivo.bat             sube
rem   .\_subir_archivo.bat --simular   solo ensena lo que haria
rem Bajar del servidor lo nuevo (copia local): python kifumaster\kifu_sync.py bajar
cd /d "%~dp0"
python "%~dp0kifumaster\kifu_sync.py" subir %*
pause
