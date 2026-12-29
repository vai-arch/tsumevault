#!/bin/bash
# BK1: copia de seguridad diaria de la base de datos (la lanza /etc/cron.d/tsumevault-backup).
# - Copia en caliente con sqlite3 .backup (segura con WAL y con el servicio en marcha).
# - PRAGMA integrity_check sobre la copia: si falla, se descarta y sale con error sin tocar
#   las copias buenas.
# - gzip y renombrado atómico a daily/tsumeVault_AAAA-MM-DD.db.gz (nunca queda un fichero a medias).
# - Domingo: enlace duro en weekly/. Día 1: enlace duro en monthly/ (no ocupan espacio extra).
# - Rotación: 7 diarias, 8 semanales, 12 mensuales.
# - SR1: también player_state.json (progreso de las lecciones; vive fuera de la BD), con el mismo
#   esquema y rotación: player_state_AAAA-MM-DD.json.gz. Si falta (instalación nueva), se avisa y sigue.
# - Lo hecho a mano en el archivo de partidas (archive/: arreglos.json del botón Fix, audit_ack.json de los avisos
#   marcados, audit_corte.json del año de corte, fotos/ de las fichas de jugadores): archivo_manual_AAAA-MM-DD.tar.gz, misma rotación. Si no hay, nada.
# - Las páginas semanales de ratings de goratings (kifudata/goratings/): no se pueden volver a bajar las de semanas
#   pasadas. goratings_AAAA-MM-DD.tar.gz, misma rotación. Si aún no existe la carpeta, nada.
# - La biblioteca de vídeos (videos/videos.db): videos_AAAA-MM-DD.db.gz, misma copia en caliente, comprobación y rotación. Si no existe, nada.
# - Lo leído de cada libro (books/books.db; los libros no: están enteros en cada ordenador): libros_AAAA-MM-DD.db.gz, igual que la de vídeos.
# Variables (solo para pruebas): TSUMEVAULT_BOOKS_DIR, TSUMEVAULT_VIDEOS_DIR, TSUMEVAULT_DB, TSUMEVAULT_PLAYER_STATE, TSUMEVAULT_ARCHIVE_DIR, TSUMEVAULT_KIFUDATA, TSUMEVAULT_BACKUP_DIR,
# BACKUP_DATE (AAAA-MM-DD).
set -euo pipefail

DB="${TSUMEVAULT_DB:-/opt/tsumevault/tsumeVault.db}"
PSTATE="${TSUMEVAULT_PLAYER_STATE:-/opt/tsumevault/player_state.json}"
ARCH="${TSUMEVAULT_ARCHIVE_DIR:-/opt/tsumevault/archive}"
KDATA="${TSUMEVAULT_KIFUDATA:-/opt/tsumevault/kifudata}"
VDB="${TSUMEVAULT_VIDEOS_DIR:-/opt/tsumevault/videos}/videos.db"
LDB="${TSUMEVAULT_BOOKS_DIR:-/opt/tsumevault/books}/books.db"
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
PNAME="player_state_${DAY}.json.gz"
TMPPS="$DIR/.tmp_${DAY}.json.gz"
ANAME="archivo_manual_${DAY}.tar.gz"
TMPAR="$DIR/.tmp_${DAY}.tar.gz"
GNAME="goratings_${DAY}.tar.gz"
TMPGR="$DIR/.tmp_gr_${DAY}.tar.gz"
VNAME="videos_${DAY}.db.gz"
LNAME="libros_${DAY}.db.gz"
TMPV="$DIR/.tmp_v_${DAY}.db"
trap 'rm -f "$TMP" "$TMPGZ" "$TMPPS" "$TMPAR" "$TMPGR" "$TMPV" "$TMPV.gz"' EXIT

sqlite3 "$DB" ".backup '$TMP'"
CHECK="$(sqlite3 "$TMP" 'PRAGMA integrity_check;' 2>&1 || true)"
if [ "$CHECK" != "ok" ]; then
  log "ERROR: la copia no pasa integrity_check: ${CHECK:0:200}"
  exit 1
fi
gzip -c "$TMP" > "$TMPGZ"
mv -f "$TMPGZ" "$DIR/daily/$NAME"

PS_MSG=""
if [ -f "$PSTATE" ]; then
  gzip -c "$PSTATE" > "$TMPPS"
  mv -f "$TMPPS" "$DIR/daily/$PNAME"
  PS_MSG=" + $PNAME"
else
  log "AVISO: no existe $PSTATE (sin copia del progreso de lecciones)"
fi

AR_MSG=""
MANUAL=()
for F in arreglos.json audit_ack.json audit_corte.json; do [ -f "$ARCH/$F" ] && MANUAL+=("$F"); done
[ -d "$ARCH/fotos" ] && MANUAL+=("fotos")
if [ ${#MANUAL[@]} -gt 0 ]; then
  tar -czf "$TMPAR" -C "$ARCH" "${MANUAL[@]}"
  mv -f "$TMPAR" "$DIR/daily/$ANAME"
  AR_MSG=" + $ANAME"
fi

GR_MSG=""
if [ -d "$KDATA/goratings" ]; then
  tar -czf "$TMPGR" -C "$KDATA" goratings
  mv -f "$TMPGR" "$DIR/daily/$GNAME"
  GR_MSG=" + $GNAME"
fi

# La de los problemas ya está a salvo: si esta falla, se avisa y se sigue
V_MSG=""
copia_aparte() {  # $1 = base de datos, $2 = nombre de la copia
  [ -f "$1" ] || return 0
  rm -f "$TMPV"
  if sqlite3 "$1" ".backup '$TMPV'" && [ "$(sqlite3 "$TMPV" 'PRAGMA integrity_check;' 2>&1)" = "ok" ]; then
    gzip -c "$TMPV" > "$TMPV.gz"
    mv -f "$TMPV.gz" "$DIR/daily/$2"
    V_MSG="$V_MSG + $2"
  else
    log "AVISO: la copia de $1 ha fallado o no pasa integrity_check (se conservan las anteriores)"
  fi
}
copia_aparte "$VDB" "$VNAME"
copia_aparte "$LDB" "$LNAME"

for F in "$NAME" "$PNAME" "$ANAME" "$GNAME" "$VNAME" "$LNAME"; do
  [ -f "$DIR/daily/$F" ] || continue
  if [ "$(date -u -d "$DAY" +%u)" = "7" ]; then ln -f "$DIR/daily/$F" "$DIR/weekly/$F"; fi
  if [ "$(date -u -d "$DAY" +%d)" = "01" ]; then ln -f "$DIR/daily/$F" "$DIR/monthly/$F"; fi
done

prune() {  # $1 = carpeta, $2 = cuántas conservar, $3 = patrón (los nombres llevan la fecha: orden = antigüedad)
  find "$1" -maxdepth 1 -name "$3" | sort -r | tail -n +"$(( $2 + 1 ))" | xargs -r rm -f
}
for P in 'tsumeVault_*.db.gz' 'player_state_*.json.gz' 'archivo_manual_*.tar.gz' 'goratings_*.tar.gz' 'videos_*.db.gz' 'libros_*.db.gz'; do
  prune "$DIR/daily" "$KEEP_DAILY" "$P"
  prune "$DIR/weekly" "$KEEP_WEEKLY" "$P"
  prune "$DIR/monthly" "$KEEP_MONTHLY" "$P"
done

log "OK $NAME ($(stat -c %s "$DIR/daily/$NAME") bytes)$PS_MSG$AR_MSG$GR_MSG$V_MSG"
