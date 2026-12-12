@echo off
rem AR7b: abre un Chrome aparte (perfil propio en kifumaster\data\kifubara\chrome_perfil, fuera de git)
rem con el puerto 9222 para kifubara_bajar.bat. La primera vez, inicia sesion en kifubara; el perfil la recuerda.
set "CHROME=%ProgramFiles%\Google\Chrome\Application\chrome.exe"
if not exist "%CHROME%" set "CHROME=%ProgramFiles(x86)%\Google\Chrome\Application\chrome.exe"
if not exist "%CHROME%" set "CHROME=%LocalAppData%\Google\Chrome\Application\chrome.exe"
start "" "%CHROME%" --remote-debugging-port=9222 --user-data-dir="%~dp0kifumaster\data\kifubara\chrome_perfil" https://kifubara.app/
