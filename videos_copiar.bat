@echo off
rem Copia en este PC los videos de la biblioteca de TsumeVault (docs/WORKPLAN_VIDEOS.md, entrega 3).
rem   .\videos_copiar.bat            lo que falta, hasta el tope del dia
rem   .\videos_copiar.bat --max 3    como mucho 3 videos
rem   .\videos_copiar.bat --ver      solo ensena lo que falta, sin descargar nada
rem   .\videos_copiar.bat --auto     la tarea diaria (videos_copiar_programar.bat): sin pausa y con registro
rem Se puede cortar con Ctrl+C: la proxima vez sigue donde estaba.
rem Carpeta y ajustes de este PC: videos\videos_copiar.ini (se crea solo la primera vez)
setlocal
cd /d "%~dp0"
set "PY=python"
where python >nul 2>nul || (
  for %%P in ("%USERPROFILE%\anaconda3" "%USERPROFILE%\miniconda3" "%ProgramData%\anaconda3" "%ProgramData%\miniconda3" "%LocalAppData%\anaconda3" "%LocalAppData%\miniconda3") do if exist "%%~P\python.exe" set "PY=%%~P\python.exe"
)
"%PY%" "%~dp0tools\videos_copiar.py" %*
set "RC=%ERRORLEVEL%"
if /i not "%~1"=="--auto" pause
exit /b %RC%
