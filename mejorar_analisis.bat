@echo off
rem Analiza mis partidas con el KataGo de este PC y sube el resultado (docs/WORKPLAN_PARTIDAS.md, seccion 9).
rem   .\mejorar_analisis.bat              todas las pendientes (o max_partidas del .ini)
rem   .\mejorar_analisis.bat --max 1      solo la mas reciente
rem   .\mejorar_analisis.bat --rapida     prueba de velocidad, sin guardar nada
rem   .\mejorar_analisis.bat --prueba     velocidad y calidad con una partida entera, sin guardar nada
rem   .\mejorar_analisis.bat --auto       la tarea diaria (mejorar_analisis_programar.bat): sin pausa y con registro
rem Antes de analizar, el servidor baja las partidas nuevas de Fox.
rem Se puede cortar con Ctrl+C: lo ya subido se queda y la proxima vez sigue con el resto.
rem Rutas y ajustes de este PC: mejorar_analisis.ini (se crea solo la primera vez)
setlocal
cd /d "%~dp0"
set "PY=python"
where python >nul 2>nul || (
  for %%P in ("%USERPROFILE%\anaconda3" "%USERPROFILE%\miniconda3" "%ProgramData%\anaconda3" "%ProgramData%\miniconda3" "%LocalAppData%\anaconda3" "%LocalAppData%\miniconda3") do if exist "%%~P\python.exe" set "PY=%%~P\python.exe"
)
"%PY%" "%~dp0tools\mejorar_analisis.py" %*
set "RC=%ERRORLEVEL%"
if /i not "%~1"=="--auto" pause
exit /b %RC%
