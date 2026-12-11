@echo off
rem AR6: copia los SGF de GoGoD (kifumaster\data\gogod\) a las carpetas de edicion de kifumaster.
rem   kifu_gogod.bat --simular   solo informa, no copia nada
rem   kifu_gogod.bat --fuente aeb [--simular]   lo mismo con la coleccion de Brouwer (kifumaster\data\aeb\)
cd /d "%~dp0"
python "%~dp0kifumaster\kifu_gogod.py" %*
pause
