@echo off
rem Abre Calibre con la biblioteca de Go y la mantiene igual en el servidor y en los dos ordenadores.
rem   .\biblioteca.bat             baja lo nuevo, abre Calibre y, al cerrarlo, sube los cambios
rem   .\biblioteca.bat --bajar     solo bajar (la primera vez en un ordenador, trae la biblioteca entera)
rem   .\biblioteca.bat --subir     solo subir (despues de biblioteca_cortar.bat o biblioteca_fichas.bat)
rem   .\biblioteca.bat --simular   ensena lo que haria
rem Solo se para a preguntar si vas a borrar libros o si los dos ordenadores han cambiado cosas (docs\WORKPLAN_BIBLIOTECA.md)
setlocal
cd /d "%~dp0"
set "PY=python"
where python >nul 2>nul || (
  for %%P in ("%USERPROFILE%\anaconda3" "%USERPROFILE%\miniconda3" "%ProgramData%\anaconda3" "%ProgramData%\miniconda3" "%LocalAppData%\anaconda3" "%LocalAppData%\miniconda3") do if exist "%%~P\python.exe" set "PY=%%~P\python.exe"
)
"%PY%" "%~dp0tools\biblioteca_sync.py" %*
set "RES=%ERRORLEVEL%"
rem Si algo no ha ido bien, la ventana se queda abierta para poder leerlo
if not "%RES%"=="0" pause
exit /b %RES%
