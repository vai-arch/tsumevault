@echo off
echo Subiendo tsumevault_server.py al servidor...

scp "%~dp0server\ai_engines.py" root@46.225.97.185:/opt/tsumevault/
scp "%~dp0server\ai_engines.json" root@46.225.97.185:/opt/tsumevault/
scp "%~dp0server\fuego_tv.cfg" root@46.225.97.185:/opt/tsumevault/
scp "%~dp0server\tsumevault_server.py" root@46.225.97.185:/opt/tsumevault/
scp "%~dp0server\archive_api.py" root@46.225.97.185:/opt/tsumevault/
scp "%~dp0server\archive_follow.py" root@46.225.97.185:/opt/tsumevault/
scp "%~dp0server\fox_api.py" root@46.225.97.185:/opt/tsumevault/
rem Archivo en el servidor: el código de kifumaster (scripts, configuración y la pasada diaria) en un tar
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
