@echo off
setlocal
rem Despliega una rama preparada por Claude: la fusiona en main y deja main igual en
rem GitHub. Si la rama cambia el cliente, sube tambien la version del service worker
rem (tools\bump_version.py) para que los moviles no se queden con la copia en cache.
rem Si la rama cambia algo de server\ (o _subir_servidor.bat), sube el servidor al VPS y lo reinicia
rem (_subir_servidor.bat); si no, no lo toca (el reinicio corta partidas y analisis en
rem marcha). Para forzarlo, lanza _subir_servidor.bat a mano.
rem Uso:  .\_desplegar_rama.bat nombre-de-la-rama      (por ejemplo: pachi)
if "%~1"=="" (
    echo Uso: %~nx0 nombre-de-la-rama
    pause
    exit /b 1
)
set "RAMA=%~1"
cd /d "%~dp0"

git diff --quiet && git diff --cached --quiet || (
    echo ERROR: hay cambios sin commit. Guardalos o descartalos antes de desplegar.
    pause
    exit /b 1
)

echo Bajando de GitHub...
git fetch || goto :error
git switch main || goto :error
git merge --ff-only origin/main || goto :error

echo.
echo Cambios de la rama %RAMA%:
git --no-pager diff --stat main origin/%RAMA% || goto :error
set "CLIENTE="
for /f %%F in ('git --no-pager diff --name-only main origin/%RAMA% -- *.html sw.js manifest.json js wgo                                  ') do set "CLIENTE=1"
set "SERVIDOR="
for /f %%F in ('git --no-pager diff --name-only main origin/%RAMA% -- server _subir_servidor.bat') do set "SERVIDOR=1"

echo.
echo Fusionando %RAMA% en main...
git merge --ff-only origin/%RAMA% || (
    echo ERROR: no se puede fusionar sin conflictos. Avisa a Claude.
    pause
    exit /b 1
)

if defined CLIENTE (
    echo.
    echo La rama cambia el cliente: subiendo la version del service worker...
    python "%~dp0tools\bump_version.py" || goto :error
    git add sw.js tsumevault.html || goto :error
    git commit -m "bump service worker (%RAMA%)" || goto :error
)

if defined SERVIDOR (
    call "%~dp0_subir_servidor.bat" nopause
) else (
    echo.
    echo La rama no cambia el servidor: no se sube ni se reinicia.
)
rem Archivo en el servidor: si solo cambia kifumaster (scripts, correcciones...), se sube su codigo sin reiniciar nada.
rem (Se mira despues de fusionar, con ORIG_HEAD: asi este .bat no cambia antes de la linea que se esta ejecutando.)
set "KIFU="
for /f %%F in ('git --no-pager diff --name-only ORIG_HEAD HEAD -- kifumaster') do set "KIFU=1"
if defined KIFU if not defined SERVIDOR (
    echo.
    echo La rama cambia kifumaster: subiendo su codigo al servidor...
    python "%~dp0kifumaster\kifu_sync.py" codigo || goto :error
)

echo Subiendo main a GitHub...
git push || goto :error
echo.
echo Hecho: %RAMA% desplegada.
pause
exit /b 0

:error
echo.
echo ERROR: algo ha fallado. Revisa el mensaje de arriba antes de seguir.
pause
exit /b 1
