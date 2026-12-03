#!/bin/bash
# BK1: copia de seguridad diaria de la base de datos (la lanza /etc/cron.d/tsumevault-backup).
# - Copia en caliente con sqlite3 .backup (segura con WAL y con el servicio en marcha).
# - PRAGMA integrity_check sobre la copia: si falla, se descarta y sale con error sin tocar
#   las copias buenas.
# - gzip y renombrado atómico a daily/tsumeVault_AAAA-MM-DD.db.gz (nunca queda un fichero a medias).
# - Domingo: enlace duro en weekly/. Día 1: enlace duro en monthly/ (no ocupan espacio extra).
# - Rotación: 7 diarias, 8 semanales, 12 mensuales.
# Variables (solo para pruebas): TSUMEVAULT_DB, TSUMEVAULT_BACKUP_DIR, BACKUP_DATE (AAAA-MM-DD).
set -euo pipefail

DB="${TSUMEVAULT_DB:-/opt/tsumevault/tsumeVault.db}"
DIR="${TSUMEVAULT_BACKUP_DIR:-/opt/tsumevault/backups}"
DAY="${BACKUP_DATE:-$(date -u +%Y-%m-%d)}"
KEEP_DAILY=7
KEEP_WEEKLY=8
KEEP_MONTHLY=12

log() { echo "$(date -u +%Y-%m-%dT%H:%M:%SZ) $*"; }

mkdir -p "$DIR/daily" "$DIR/weekly" "$DIR/monthly"
NAME="tsumeVault_${DAY}.db.gz"
TMP="$DIR/.tmp_${DAY}.db"
TMPGZ="$DIR/.tmp_${DAY}.db.gz"
trap 'rm -f "$TMP" "$TMPGZ"' EXIT

sqlite3 "$DB" ".backup '$TMP'"
CHECK="$(sqlite3 "$TMP" 'PRAGMA integrity_check;' 2>&1 || true)"
if [ "$CHECK" != "ok" ]; then
  log "ERROR: la copia no pasa integrity_check: ${CHECK:0:200}"
  exit 1
fi
gzip -c "$TMP" > "$TMPGZ"
mv -f "$TMPGZ" "$DIR/daily/$NAME"

if [ "$(date -u -d "$DAY" +%u)" = "7" ]; then ln -f "$DIR/daily/$NAME" "$DIR/weekly/$NAME"; fi
if [ "$(date -u -d "$DAY" +%d)" = "01" ]; then ln -f "$DIR/daily/$NAME" "$DIR/monthly/$NAME"; fi

prune() {  # $1 = carpeta, $2 = cuántas conservar (los nombres llevan la fecha: orden = antigüedad)
  find "$1" -maxdepth 1 -name 'tsumeVault_*.db.gz' | sort -r | tail -n +"$(( $2 + 1 ))" | xargs -r rm -f
}
prune "$DIR/daily" "$KEEP_DAILY"
prune "$DIR/weekly" "$KEEP_WEEKLY"
prune "$DIR/monthly" "$KEEP_MONTHLY"

log "OK $NAME ($(stat -c %s "$DIR/daily/$NAME") bytes)"
