@echo off
rem TC: trae del servidor las copias de seguridad y lo nuevo del archivo de partidas. No sube nada ni usa kifubara.
rem Para el ordenador de apoyo; el principal ya lo hace con diario.bat. Se programa con copias_programar.bat
call "%~dp0diario.bat" --solo-bajar %*
