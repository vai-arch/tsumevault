@echo off
echo Subiendo tsumevault_server.py al servidor...

scp "%~dp0server\ai_engines.py" root@46.225.97.185:/opt/tsumevault/
scp "%~dp0server\ai_engines.json" root@46.225.97.185:/opt/tsumevault/
scp "%~dp0server\fuego_tv.cfg" root@46.225.97.185:/opt/tsumevault/
scp "%~dp0server\tsumevault_server.py" root@46.225.97.185:/opt/tsumevault/
scp "%~dp0server\archive_api.py" root@46.225.97.185:/opt/tsumevault/
scp "%~dp0server\archive_follow.py" root@46.225.97.185:/opt/tsumevault/
scp "%~dp0server\archive_players.py" root@46.225.97.185:/opt/tsumevault/
scp "%~dp0server\fox_api.py" root@46.225.97.185:/opt/tsumevault/
scp "%~dp0server\videos_api.py" root@46.225.97.185:/opt/tsumevault/
scp "%~dp0server\videos_yt.py" root@46.225.97.185:/opt/tsumevault/
scp "%~dp0server\tasks_api.py" root@46.225.97.185:/opt/tsumevault/
scp "%~dp0server\books_store.py" root@46.225.97.185:/opt/tsumevault/
scp "%~dp0server\books_api.py" root@46.225.97.185:/opt/tsumevault/
scp "%~dp0server\counting.py" root@46.225.97.185:/opt/tsumevault/
rem VS6: la clave de YouTube (videos\youtube_key.txt, fuera de git) va tal cual al servidor; en un PC que no la tenga, no se toca la que haya
if exist "%~dp0videos\youtube_key.txt" (
    ssh -n root@46.225.97.185 "mkdir -p /opt/tsumevault/videos"
    scp "%~dp0videos\youtube_key.txt" root@46.225.97.185:/opt/tsumevault/videos/
    ssh -n root@46.225.97.185 "chmod 600 /opt/tsumevault/videos/youtube_key.txt"
)
rem Version del servidor (la ensena la app en Estado del servidor): fecha y commit del ultimo cambio de server\, con "+" si hay cambios sin commit
set "VERF=%TEMP%\tsumevault_server_version.txt"
set "VERS="
for /f "delims=" %%V in ('git -C "%~dp0." log -1 "--date=format-local:%%Y-%%m-%%d %%H:%%M" "--format=%%cd (%%h)" -- server ":(exclude)server/tsumeVault.db"') do set "VERS=%%V"
git -C "%~dp0." diff --quiet HEAD -- server ":(exclude)server/tsumeVault.db" || set "VERS=%VERS% +"
>"%VERF%" echo(%VERS%
scp "%VERF%" root@46.225.97.185:/opt/tsumevault/server_version.txt
rem Archivo en el servidor: el codigo de kifumaster (scripts, configuracion y la pasada diaria) en un tar
python "%~dp0kifumaster\kifu_sync.py" codigo
scp "%~dp0server\Caddyfile" root@46.225.97.185:/opt/tsumevault/
rem -n en los ssh: no leer del teclado (en Windows se quedaba esperando un Intro)
rem BK1: script de copia de seguridad diaria (el cron se instala una vez a mano)
scp "%~dp0server\backup_db.sh" root@46.225.97.185:/opt/tsumevault/
ssh -n root@46.225.97.185 "chmod +x /opt/tsumevault/backup_db.sh"
rem SR1: git es la fuente de verdad de la config de KataGo y del healthcheck (docs/SERVIDOR.md)
scp "%~dp0server\tv_human.cfg" root@46.225.97.185:/opt/katago-models/
scp "%~dp0server\tsumevault_healthcheck.sh" root@46.225.97.185:/opt/tsumevault/
ssh -n root@46.225.97.185 "chmod +x /opt/tsumevault/tsumevault_healthcheck.sh"
echo Reiniciando servicio...

ssh -n root@46.225.97.185 "sudo systemctl reload caddy"
ssh -n root@46.225.97.185 "systemctl restart tsumevault"


echo Listo.
rem Desde _desplegar_rama.bat (nopause) sin pausa; suelto, espera para leer la salida
if /i not "%~1"=="nopause" pause
