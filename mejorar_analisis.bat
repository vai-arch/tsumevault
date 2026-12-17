@echo off
rem Analiza mis partidas con el KataGo de este PC (docs/WORKPLAN_PARTIDAS.md, seccion 9).
rem   .\mejorar_analisis.bat --rapida     prueba de velocidad (unos minutos)
rem   .\mejorar_analisis.bat --prueba     velocidad y calidad con una partida entera (solo con tarjeta grafica)
rem Rutas y ajustes de este PC: mejorar_analisis.ini (se crea solo la primera vez)
setlocal
cd /d "%~dp0"
set "PY=python"
where python >nul 2>nul || (
  for %%P in ("%USERPROFILE%\anaconda3" "%USERPROFILE%\miniconda3" "%ProgramData%\anaconda3" "%ProgramData%\miniconda3" "%LocalAppData%\anaconda3" "%LocalAppData%\miniconda3") do if exist "%%~P\python.exe" set "PY=%%~P\python.exe"
)
"%PY%" "%~dp0tools\mejorar_analisis.py" %*
pause
