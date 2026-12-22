@echo off
rem Pasada diaria del archivo (kifumaster\diario.py): lo nuevo de GtE y kifubara, SGF del dia y subida a TsumeVault.
rem   .\diario.bat              todo (al acabar espera una tecla)
rem   .\diario.bat --simular    solo ensena los pasos
rem   .\diario.bat --auto       sin esperar una tecla (lo usa la tarea programada de diario_programar.bat)
rem Registro en kifumaster\data\logs\diario_AAAA-MM-DD.log
cd /d "%~dp0"
set "AUTO="
set "ARGS="
:args
if "%~1"=="" goto run
if /i "%~1"=="--auto" (set "AUTO=1"& set "ARGS=%ARGS% --auto") else (set "ARGS=%ARGS% %1")
shift
goto args
:run
rem la tarea programada no carga la consola de Anaconda: si python no esta en el PATH, se busca el de Anaconda/Miniconda
set "PY=python"
where python >nul 2>nul || (
  for %%P in ("%USERPROFILE%\anaconda3" "%USERPROFILE%\miniconda3" "%ProgramData%\anaconda3" "%ProgramData%\miniconda3" "%LocalAppData%\anaconda3" "%LocalAppData%\miniconda3") do if exist "%%~P\python.exe" set "PY=%%~P\python.exe"
)
"%PY%" "%~dp0kifumaster\diario.py" %ARGS%
if not defined AUTO pause
