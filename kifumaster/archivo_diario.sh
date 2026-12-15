#!/bin/bash
# Pasada diaria del archivo de partidas en el servidor (kifumaster/diario.py --servidor). La lanza el cron
# /etc/cron.d/tsumevault-archivo; el PC la pide con --solo-catalogo después de subir SGF (kifu_sync).
# Datos en /opt/tsumevault/kifudata (lists → /opt/tsumevault/archive/sgf); archive.db publicada en /opt/tsumevault/archive.
set -u
cd /opt/tsumevault || exit 1
export KIFU_DATA=/opt/tsumevault/kifudata
export TSUMEVAULT_ARCHIVE_DIR=/opt/tsumevault/archive
export PYTHONIOENCODING=utf-8
exec /usr/bin/python3 /opt/tsumevault/kifumaster/diario.py --servidor "$@"
