# Servidor de TsumeVault (VPS Hetzner): inventario y receta de reconstrucción

Inventario tomado el 4-dic-2026. Si algo cambia en el servidor (motor nuevo, paquete, servicio,
cron…), actualiza este documento en la misma rama que el cambio.

## 1. Qué hay y cómo está protegido

| Qué | Dónde (VPS) | Fuente de verdad | Protección |
|---|---|---|---|
| Base de datos | `/opt/tsumevault/tsumeVault.db` | Solo el servidor | Backup nocturno (`backup_db.sh`, 7 diarias / 8 semanales / 12 mensuales en `/opt/tsumevault/backups/`) |
| Progreso de lecciones | `/opt/tsumevault/player_state.json` | Solo el servidor | Backup nocturno (mismo script y rotación) |
| Código del servidor | `/opt/tsumevault/*.py`, `ai_engines.json`, `fuego_tv.cfg`, `Caddyfile`, `backup_db.sh`, `tsumevault_healthcheck.sh` | git `server/` | `_subir_servidor.bat` en cada deploy |
| Config de KataGo | `/opt/katago-models/tv_human.cfg` | git `server/tv_human.cfg` | `_subir_servidor.bat` en cada deploy |
| Servicio systemd | `/etc/systemd/system/tsumevault.service` + `tsumevault.service.d/katago.conf` | git `server/systemd/` (referencia) | Se instala a mano (sección 3.4) |
| Cron | `/etc/cron.d/tsumevault-backup`; crontab de root (healthcheck) | git `server/tsumevault-backup.cron`, `server/root.crontab` | Se instala a mano (sección 3.6) |
| Versión desplegada | `/opt/tsumevault/server_version.txt` | La genera `_subir_servidor.bat` desde git | Se ve en ⚙ → Estado del servidor |
| Bajada diaria de Fox | Hilo del propio servidor, 04:30 UTC (`TSUMEVAULT_FOX_DAILY`, `off` la apaga) | git `server/fox_api.py` | Nada que instalar; última bajada en ⚙ → Estado del servidor |
| Biblioteca de vídeos | `/opt/tsumevault/videos/videos.db` | Solo el servidor | Backup nocturno (`videos_AAAA-MM-DD.db.gz`, misma rotación); `diario.bat` lo baja al PC |
| Clave de YouTube | `/opt/tsumevault/videos/youtube_key.txt` | PC (`videos\youtube_key.txt`, fuera de git) | La sube `_subir_servidor.bat` si está en el PC; se puede volver a sacar de Google Cloud |
| Revisión diaria de los vídeos | Hilo del propio servidor, 05:05 UTC (`TSUMEVAULT_VIDEOS_DAILY`, `off` la apaga) | git `server/videos_api.py`, `videos_yt.py` | Nada que instalar; última revisión en ⚙ → Estado del servidor |
| Biblioteca de libros (1,1 GB) | `/opt/tsumevault/books/` (`current` es la versión en uso) | Solo el servidor; la escriben el portátil y el PC con `biblioteca.bat` | Una copia entera en cada ordenador (`biblioteca\`); versiones de los últimos 30 días en el propio servidor |
| Lo leído de cada libro | `/opt/tsumevault/books/books.db` | Solo el servidor | Backup nocturno (`libros_AAAA-MM-DD.db.gz`, misma rotación) |
| Estado de las tareas automáticas | `/opt/tsumevault/tareas.json`, `healthcheck.stamp` | Solo el servidor | Ninguna: se rehace solo (docs/WORKPLAN_TAREAS.md) |
| Lecciones (9,4 GB) | `/opt/tsumevault/player/` | PC de Victor (`player\`) | Discos externos; se suben con `_subir_lecciones.bat` |
| Archivo de partidas (92 MB) | `/opt/tsumevault/archive/` (`archive.db` + `sgf/`) | PC (`kifumaster\data\archive.db`, `archive\sgf\`) | Discos externos; se suben con `_subir_archivo.bat` |
| Motores y modelos (~950 MB) | `/opt/KataGo`, `/opt/katago-models`, `/opt/pachi`, `/opt/fuego` | Reproducibles (sección 3.5) | Comprimido `motores\motores_AAAAMMDD.tgz` en el repo del PC (ignorado por git) y en los discos externos |

El servidor solo **escribe** `tsumeVault.db`, `videos/videos.db`, `books/books.db`, `player_state.json` y `tareas.json`. `all_lessons.json`, `recorded.json` y
`archive.db` solo los lee: su original está en el PC.

## 2. El sistema

- **Hetzner Cloud, ARM64** (Ampere, `aarch64`), 2 núcleos, 3,7 GB de RAM, disco de 38 GB.
- **Ubuntu 24.04 LTS**, zona horaria UTC (el cron va en UTC).
- **Swap**: `/swapfile` de 2 GB, en `/etc/fstab`. `vm.swappiness` por defecto (60).
- **Puertos**: 22 (ssh), 80/443 (Caddy), 3002 (servidor Python, escucha en `0.0.0.0`). `ufw` inactivo.
- **Dominio**: `tsumevault.duckdns.org` → IP del VPS (registro A en duckdns.org; no hay actualizador en el VPS: la IP es fija).
- **Python**: 3.12 del sistema; el servidor solo usa la librería estándar (sin `pip install`).

## 3. Receta: reconstruir desde un VPS nuevo

### 3.1 Crear el VPS

1. Hetzner Cloud → servidor **ARM64 (CAX)**, Ubuntu 24.04, con tu clave ssh. Los binarios del
   comprimido de motores son ARM64: con un servidor x86 hay que recompilar (3.5 B).
2. **IP nueva**: cámbiala en duckdns.org y en los `.bat` del repo que la llevan fija
   (`grep -l 46.225.97.185 *.bat`).

### 3.2 Paquetes

```bash
apt update && apt upgrade -y
apt install -y sqlite3 python3 git curl rsync htop
# para compilar motores (solo si se recompila, 3.5 B):
apt install -y build-essential cmake g++ libeigen3-dev libzip-dev zlib1g-dev \
  autoconf automake libtool subversion \
  libboost-filesystem-dev libboost-program-options-dev libboost-system-dev \
  libboost-thread-dev libboost-date-time-dev libboost-test-dev
apt install -y gnugo          # GNU Go 3.8 -> /usr/games/gnugo
```

Las librerías de ejecución de los motores (`libzip`, `libgomp`, `libboost-*`) quedan instaladas
con lo anterior. Si al restaurar desde el comprimido un motor no arranca por falta de una
librería: `ldd /opt/fuego/fuegomain/fuego | grep "not found"` (ídem con `katago` y `pachi`).

### 3.3 Swap y Caddy

```bash
fallocate -l 2G /swapfile && chmod 600 /swapfile && mkswap /swapfile && swapon /swapfile \
  && echo '/swapfile none swap sw 0 0' >> /etc/fstab

apt install -y debian-keyring debian-archive-keyring apt-transport-https
curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/gpg.key' | gpg --dearmor -o /usr/share/keyrings/caddy-stable-archive-keyring.gpg
curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/debian.deb.txt' | tee /etc/apt/sources.list.d/caddy-stable.list
apt update && apt install -y caddy
mkdir -p /opt/tsumevault
```

El Caddyfile se sube con `_subir_servidor.bat` (3.4); después se enlaza:
`ln -sf /opt/tsumevault/Caddyfile /etc/caddy/Caddyfile && systemctl reload caddy`.
Caddy pide el certificado HTTPS solo, en cuanto el dominio apunte a la IP nueva.

### 3.4 Servidor TsumeVault

1. En el PC: `.\_subir_servidor.bat` (código, `ai_engines.json`, `fuego_tv.cfg`, `Caddyfile`,
   `backup_db.sh`, `tsumevault_healthcheck.sh`, `tv_human.cfg`). La primera vez fallarán el
   `restart` y la copia de `tv_human.cfg` si aún no existen el servicio ni `/opt/katago-models`:
   repítelo al acabar 3.5 y 3.4.2.
2. Servicio (desde la raíz del repo en el PC):
   ```
   ssh root@IP "mkdir -p /etc/systemd/system/tsumevault.service.d /opt/katago-models/logs"
   scp server\systemd\tsumevault.service root@IP:/etc/systemd/system/
   scp server\systemd\katago.conf root@IP:/etc/systemd/system/tsumevault.service.d/
   ssh root@IP "systemctl daemon-reload && systemctl enable --now tsumevault"
   ```

### 3.5 Motores y modelos

**A. Desde el comprimido (lo normal):**
```
scp motores\motores_AAAAMMDD.tgz root@IP:/tmp/
ssh root@IP "tar xzf /tmp/motores_AAAAMMDD.tgz -C / && rm /tmp/motores_AAAAMMDD.tgz && mkdir -p /opt/katago-models/logs"
```
El comprimido guarda rutas absolutas (`opt/KataGo`, `opt/katago-models`, `opt/pachi`, `opt/fuego`).

**B. Recompilando** (si no hay comprimido o el servidor no es ARM64). Versiones del 4-dic-2026:

- **KataGo** v1.18.2, commit `d91ea85`, backend Eigen (CPU), Release:
  ```bash
  cd /opt && git clone https://github.com/lightvector/KataGo.git && cd KataGo && git checkout d91ea85
  cd cpp && cmake . -DUSE_BACKEND=EIGEN -DCMAKE_BUILD_TYPE=Release && make -j2   # ~1 h en 2 núcleos
  ```
- **Modelos** en `/opt/katago-models/` (nombres exactos, los usa `katago.conf`):
  - `b18c384nbt-humanv0.bin.gz` (modelo humano, 95 MB): release v1.15.0 de KataGo en GitHub.
  - `g170e-b15c192-s1672170752-d466197061.txt.gz` (46 MB): modelo g170 antiguo de las releases de KataGo.
  - Sin verificar las URLs exactas: comprobar en https://github.com/lightvector/KataGo/releases.
- **Pachi** 12.90, commit `617986f4`, compilado **sin red neuronal** (`DCNN=0`):
  ```bash
  cd /opt && git clone https://github.com/pasky/pachi.git && cd pachi && git checkout 617986f4 && make DCNN=0 -j2
  ```
  (Sin verificar paso a paso: el historial de bash no lo guarda; `docs/WORKPLAN_IA.md` registra `make DCNN=0`.)
- **Fuego** SVN r2038 (`trunk`), C++14, Boost 1.83 sin parches:
  ```bash
  cd /opt && svn checkout -r 2038 https://svn.code.sf.net/p/fuego/code/trunk fuego && cd fuego
  autoreconf -i && ./configure CXXFLAGS="-O3 -std=c++14" && make -j2   # binario: fuegomain/fuego
  ```
  (Sin verificar paso a paso; puede necesitar ajustes de flags.)
- **GNU Go**: paquete apt (3.2).

Comprobar: en la app, ⚙ → Estado del servidor (KataGo disponible) y una partida contra cada motor.

### 3.6 Cron

```
scp server\tsumevault-backup.cron root@IP:/etc/cron.d/tsumevault-backup
scp server\root.crontab root@IP:/tmp/root.crontab
ssh root@IP "chmod 644 /etc/cron.d/tsumevault-backup && crontab /tmp/root.crontab && rm /tmp/root.crontab"
```

### 3.7 Datos

1. **BD y progreso de lecciones**, desde el último backup (del VPS viejo si sigue vivo, o de una
   copia bajada al PC):
   ```bash
   systemctl stop tsumevault
   gunzip -c tsumeVault_AAAA-MM-DD.db.gz > /opt/tsumevault/tsumeVault.db
   gunzip -c player_state_AAAA-MM-DD.json.gz > /opt/tsumevault/player_state.json
   sqlite3 /opt/tsumevault/tsumeVault.db 'PRAGMA integrity_check;'    # debe decir ok
   systemctl start tsumevault
   ```
   La biblioteca de vídeos, igual y con el servicio parado: `gunzip -c videos_AAAA-MM-DD.db.gz > /opt/tsumevault/videos/videos.db`.
   Si no hay ningún backup: `subir_BD_a_Hetzner.bat` con la última BD bajada con `bajar_BD_de_Hetzner.bat`.
2. **Lecciones**: `.\_subir_lecciones.bat` (varios GB; si se corta, se relanza).
3. **Archivo de partidas**: `.\_subir_archivo.bat`.
4. Lanzar el primer backup a mano: `ssh root@IP /opt/tsumevault/backup_db.sh`.

### 3.8 Comprobación final

- `https://tsumevault.duckdns.org/sync/static_version` responde.
- La app sincroniza; ⚙ → Estado del servidor sin avisos (KataGo, backups).
- Auditoría de la BD (⚙) sin errores; una lección se reproduce; el archivo de partidas abre.

## 4. Mantenimiento

- **Cambias algo de motores** (versión, recompilación, modelo nuevo): actualiza la sección 3.5 y
  rehaz el comprimido, en el PC desde la raíz del repo (queda en `motores\`, ignorada por git):
  ```
  mkdir motores -Force | Out-Null; ssh root@46.225.97.185 'tar czf /tmp/motores_AAAAMMDD.tgz --exclude=/opt/katago-models/logs /opt/KataGo /opt/katago-models /opt/pachi /opt/fuego'; scp root@46.225.97.185:/tmp/motores_AAAAMMDD.tgz motores\; ssh root@46.225.97.185 'rm /tmp/motores_AAAAMMDD.tgz'
  ```
  y cópialo a los discos externos.
- **`tv_human.cfg`, healthcheck, Caddyfile, `fuego_tv.cfg`, `ai_engines.json`**: se editan en git y
  se suben con el deploy; no editarlos en el servidor (el siguiente deploy los pisaría).
- **Unidad systemd o `katago.conf`**: editar en `server/systemd/` y reinstalar como en 3.4.2.

## 5. Observaciones del inventario (pendientes de decidir)

- El puerto 3002 escucha en `0.0.0.0` y `ufw` está inactivo: salvo un firewall en la consola de
  Hetzner, el servidor Python es accesible desde internet sin HTTPS ni Caddy.
- En `/opt/tsumevault` hay copias manuales antiguas (`*.db.bak*`, `tsumeVault_pre_*.db`,
  `bak_20261124/`, `tsumevault_server.py.bak-*`, `tsumevault.html` de mayo…) que ya cubre el backup
  nocturno y se podrían borrar.
