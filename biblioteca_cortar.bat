@echo off
rem Separa las paginas dobles y quita los bordes de un libro en PDF, para leerlo en el movil.
rem   .\biblioteca_cortar.bat 94             analiza el libro 94 de Calibre y abre la vista previa
rem   .\biblioteca_cortar.bat 94 --aplicar   guarda el original, crea el PDF cortado y lo pone en Calibre
rem   .\biblioteca_cortar.bat 94 --deshacer  devuelve a Calibre el original
rem   .\biblioteca_cortar.bat --todos        analiza todos los que parecen de pagina doble y abre la lista
rem Admite varios numeros a la vez: .\biblioteca_cortar.bat 12 14 17 --aplicar
rem   .\biblioteca_cortar.bat "C:\ruta\libro.pdf"
rem La base de datos de Calibre no se toca. Todo queda en biblioteca_revisar\<libro>\ (correcciones.txt: cortes a mano)
setlocal
cd /d "%~dp0"
set "PY=python"
where python >nul 2>nul || (
  for %%P in ("%USERPROFILE%\anaconda3" "%USERPROFILE%\miniconda3" "%ProgramData%\anaconda3" "%ProgramData%\miniconda3" "%LocalAppData%\anaconda3" "%LocalAppData%\miniconda3") do if exist "%%~P\python.exe" set "PY=%%~P\python.exe"
)
"%PY%" -c "import numpy, scipy, PIL, pypdf, pypdfium2" 2>nul || (
  echo Faltan librerias de Python. Instalalas con:
  echo   "%PY%" -m pip install numpy scipy pillow pypdf pypdfium2
  exit /b 1
)
"%PY%" "%~dp0tools\biblioteca_cortar.py" %*
exit /b %ERRORLEVEL%
