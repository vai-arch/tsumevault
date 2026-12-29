@echo off
rem Escribe en Calibre las fichas revisadas de biblioteca_revisar\fichas.json. Con Calibre cerrado.
rem   .\biblioteca_fichas.bat              ensena los cambios, sin tocar nada
rem   .\biblioteca_fichas.bat --aplicar    copia la base de datos y los escribe
setlocal
cd /d "%~dp0"
set "CD_EXE="
for %%P in ("%ProgramFiles%\Calibre2\calibre-debug.exe" "%ProgramFiles(x86)%\Calibre2\calibre-debug.exe" "%LocalAppData%\Programs\calibre\calibre-debug.exe") do if not defined CD_EXE if exist "%%~P" set "CD_EXE=%%~P"
if not defined CD_EXE for /f "delims=" %%P in ('where calibre-debug 2^>nul') do if not defined CD_EXE set "CD_EXE=%%P"
if not defined CD_EXE (
  echo No encuentro calibre-debug.exe, que viene con Calibre.
  exit /b 1
)
"%CD_EXE%" -e "%~dp0tools\biblioteca_fichas.py" -- %*
exit /b %ERRORLEVEL%
