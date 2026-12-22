#!/usr/bin/env python3
"""Sincronización PC ↔ servidor del archivo de partidas (docs/WORKPLAN_CATALOGO.md, «Archivo en el servidor»).

Desde el 15-dic-2026 el servidor es el original del archivo: su pasada diaria (diario.py --servidor) lee GtE, el
índice de kifubara, rehace el catálogo y baja los SGF de GtE. El PC solo baja de kifubara (con el Chrome de Victor)
y guarda una copia de todo. Cada cosa tiene un solo dueño:
    servidor: archive.db, SGF (su sitio), páginas y calendario de GtE, registro de GtE, índice de kifubara
    PC:       registro de kifubara (data/kifubara/descargas.tsv; se sube para que el servidor sepa cuáles fallaron)
    los dos:  SGF nuevos (se suman; nadie borra)

    python kifumaster/kifu_sync.py bajar      trae del servidor lo que falte (lo llama diario.py en el PC)
    python kifumaster/kifu_sync.py subir      sube los SGF nuevos del PC y el registro de kifubara, y el servidor
                                              rehace su catálogo (_subir_archivo.bat)
    python kifumaster/kifu_sync.py codigo     sube el código de kifumaster al servidor (_subir_servidor.bat)
    python kifumaster/kifu_sync.py --simular bajar

bajar: 1) SGF que el servidor tiene y el PC no (un tar por una conexión) y, si el servidor tiene uno en otra carpeta,
se mueve aquí igual; 2) archive.db si cambió; 3) estado de GtE (páginas, calendario, estado, registro) y el índice de
kifubara a data/; 4) las copias de seguridad de la base de datos de problemas y de player_state (backups/ del
servidor) a data/backups_servidor/. Nunca borra nada en el PC.
"""
import argparse, hashlib, io, json, os, posixpath, re, subprocess, sys, tarfile, time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import kifu_upload as up                                     # noqa: E402  (ssh, scp, comillas, SGF locales)

DATA = up.DATA
LISTS = os.path.join(DATA, "lists")
HOST, OPTS, sh_quote = up.HOST, up.OPTS, up.sh_quote
ARCH = up.REMOTE                                               # /opt/tsumevault/archive (sgf/ y archive.db)
KDATA = os.environ.get("KIFU_REMOTE_DATA", "/opt/tsumevault/kifudata")
BACKUPS = os.environ.get("KIFU_REMOTE_BACKUPS", "/opt/tsumevault/backups")
LOCAL_BACKUPS = os.path.join(DATA, "backups_servidor")
STATE_FILES = ["gte", "playgo", "kifubara/games.tsv", "kifubara/estado.json", "estado_diario.json",   # dueño: el servidor
               "goratings", "wikidata", "wikipedia"]     # fichas de jugadores (las que aún no existan se saltan)
BATCH = 4000


def _ssh_bytes(cmd, input_=None, timeout=None):
    """Orden por ssh que devuelve bytes (un tar)."""
    try:
        p = subprocess.run(up.tool("ssh") + OPTS + [HOST, cmd], input=input_, capture_output=True,
                           stdin=None if input_ is not None else subprocess.DEVNULL, timeout=timeout or up.T_BIG)
    except subprocess.TimeoutExpired:
        raise RuntimeError(f"ssh sin terminar: {cmd[:80]}")
    if p.returncode != 0:
        raise RuntimeError(f"ssh falló ({p.returncode}): {cmd[:80]}\n{p.stderr.decode('utf-8', 'replace').strip()[-500:]}")
    return p.stdout


def _safe_extract(data, dest, log, overwrite):
    """Extrae un tar.gz en dest sin salirse de la carpeta. Devuelve cuántos ficheros escribió."""
    n = 0
    dest = os.path.abspath(dest)
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as tar:
        for m in tar:
            name = m.name.lstrip("./")
            if not name or not (m.isfile() or m.isdir()):
                continue
            target = os.path.abspath(os.path.join(dest, *name.split("/")))
            if target != dest and not target.startswith(dest + os.sep):
                log(f"  AVISO: ruta rara en el tar, se salta: {m.name}"); continue
            if m.isdir():
                os.makedirs(target, exist_ok=True); continue
            if os.path.exists(target) and not overwrite:
                continue
            os.makedirs(os.path.dirname(target), exist_ok=True)
            tmp = target + ".part"
            with tar.extractfile(m) as src, open(tmp, "wb") as f:
                f.write(src.read())
            os.replace(tmp, target)
            n += 1
    return n


def _remote_files(base, pattern):
    """{ruta relativa: tamaño} de los ficheros de una carpeta del servidor (find)."""
    out = up.ssh(f"mkdir -p {sh_quote(base)} && cd {sh_quote(base)} && find . -type f -name {sh_quote(pattern)} -printf '%s %P\\n'")
    files = {}
    for l in out.splitlines():
        size, _, rel = l.strip().partition(" ")
        if rel:
            files[rel] = int(size) if size.isdigit() else 0
    return files


def _pull(base, rels, dest, log, overwrite=False):
    """Trae esas rutas relativas de base (servidor) a dest (PC), en tandas de un tar por conexión."""
    n = 0
    rels = sorted(rels)
    for i in range(0, len(rels), BATCH):
        part = rels[i:i + BATCH]
        data = _ssh_bytes(f"cd {sh_quote(base)} && tar --hard-dereference -czf - -T -", input_="\n".join(part).encode("utf-8"))
        n += _safe_extract(data, dest, log, overwrite)
    return n


def bajar(log=print, simular=False):
    res = {}
    # 1) SGF
    log("Comparando los SGF del PC con los del servidor…")
    remote = {}
    for rel in _remote_files(f"{ARCH}/sgf", "*.sgf"):
        gid = posixpath.basename(rel)[:-4].lower()
        if up._ID.match(gid) and rel.count("/") == 2:
            remote.setdefault(gid, rel)
    local, _ = up.local_sgf(lambda gid: False)                  # por el nombre: aquí no hace falta abrirlos
    missing = [rel for gid, rel in remote.items() if gid not in local]
    moved = [(gid, rel) for gid, rel in remote.items() if gid in local and local[gid][1] != rel]
    log(f"SGF: {len(remote)} en el servidor, {len(local)} en el PC; {len(missing)} por bajar, {len(moved)} por mover aquí")
    if not simular:
        for gid, rel in moved:                                  # el servidor manda en dónde va cada uno
            dst = os.path.join(LISTS, *rel.split("/"))
            if not os.path.exists(dst):
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                os.replace(local[gid][0], dst)
        if missing:
            res["sgf"] = _pull(f"{ARCH}/sgf", missing, LISTS, log)
            log(f"  bajados {res['sgf']}")
    # 2) archive.db
    db = os.path.join(DATA, "archive.db")
    theirs = up.ssh(f"sha256sum {ARCH}/archive.db 2>/dev/null || true").split()
    theirs = theirs[0] if theirs else ""
    mine = up.sha256(db) if os.path.exists(db) else ""
    if not theirs:
        log("archive.db: el servidor no tiene")
    elif theirs == mine:
        log("archive.db: igual que la del servidor")
    else:
        log("archive.db: distinta; bajando…")
        if not simular:
            data = _ssh_bytes(f"cd {ARCH} && tar -czf - archive.db")
            tmp = os.path.join(DATA, ".bajando")
            os.makedirs(tmp, exist_ok=True)
            _safe_extract(data, tmp, log, True)
            if up.sha256(os.path.join(tmp, "archive.db")) != theirs:
                raise RuntimeError("archive.db bajada no coincide con la del servidor (¿la estaba rehaciendo?); vuelve a lanzarlo")
            os.replace(os.path.join(tmp, "archive.db"), db)
            res["archive_db"] = True
    # 3) estado del que es dueño el servidor (GtE, índice de kifubara, resultado de su pasada)
    present = up.ssh(f"cd {KDATA} 2>/dev/null && ls -d {' '.join(STATE_FILES)} 2>/dev/null || true").split()
    if present and not simular:
        data = _ssh_bytes(f"cd {KDATA} && tar -czf - {' '.join(sh_quote(p) for p in present)}")
        res["estado"] = _safe_extract(data, DATA, log, True)
    log(f"Estado del servidor (GtE, índice de kifubara): {', '.join(present) or 'nada'}")
    # 4) copias de seguridad de la base de datos de problemas y de player_state
    rb = _remote_files(BACKUPS, "*.gz")
    have = {os.path.relpath(os.path.join(d, n), LOCAL_BACKUPS).replace("\\", "/")
            for d, _, fs in os.walk(LOCAL_BACKUPS) for n in fs} if os.path.isdir(LOCAL_BACKUPS) else set()
    new_bk = [r for r in rb if r not in have]
    log(f"Copias de seguridad: {len(rb)} en el servidor, {len(new_bk)} nuevas")
    if new_bk and not simular:
        res["backups"] = _pull(BACKUPS, new_bk, LOCAL_BACKUPS, log)
    return res


def subir(log=print, simular=False):
    """SGF nuevos del PC (solo los que el servidor no tiene en ningún sitio; no mueve nada: el servidor manda) y el
    registro de kifubara. Devuelve el código de kifu_upload (1 si saltó algún fichero)."""
    args = ["--solo-sgf"] + (["--simular"] if simular else [])
    n = up.main(args)
    led = os.path.join(DATA, "kifubara", "descargas.tsv")
    if os.path.exists(led) and not simular:
        up.ssh(f"mkdir -p {KDATA}/kifubara")
        up.scp([led], f"{KDATA}/kifubara/descargas.tsv")
        log("registro de kifubara subido")
    return n


def reconstruir(log=print, simular=False):
    """Pide al servidor que rehaga el catálogo con los SGF recién subidos (si su pasada está en marcha, espera)."""
    if simular:
        log("(simulado) kifu_build en el servidor"); return 0
    out = up.ssh(f"{KDATA_SCRIPT} --solo-catalogo 2>&1 | tail -5", timeout=900)
    for l in out.splitlines():
        log("  servidor: " + l)
    return 0


KDATA_SCRIPT = os.environ.get("KIFU_REMOTE_SCRIPT", "/opt/tsumevault/kifumaster/archivo_diario.sh")


def marcar(resumen, log=print, simular=False):
    """Deja en el servidor cuándo sincronizó el PC por última vez (lo enseña el estado del servidor en la app)."""
    body = json.dumps(dict(resumen, at=time.strftime("%Y-%m-%dT%H:%M:%S%z")), ensure_ascii=False)
    if not simular:
        up.ssh(f"mkdir -p {KDATA} && printf %s {sh_quote(body)} > {KDATA}/sincronizacion_pc.json.tmp && "
               f"mv -f {KDATA}/sincronizacion_pc.json.tmp {KDATA}/sincronizacion_pc.json")


REMOTE_CODE = os.environ.get("KIFU_REMOTE_CODE", "/opt/tsumevault/kifumaster")


def subir_codigo(log=print, simular=False):
    """El código de kifumaster (*.py, sus ficheros de configuración *.txt y competiciones/*.json, y archivo_diario.sh) al servidor, en un tar
    (lo llama _subir_servidor.bat). Los .sh con saltos de línea de Linux, pase lo que pase en el PC."""
    files = sorted(f for f in os.listdir(HERE) if f.endswith((".py", ".txt", ".sh")) and os.path.isfile(os.path.join(HERE, f)))
    comp = os.path.join(HERE, "competiciones")
    files += sorted("competiciones/" + f for f in os.listdir(comp) if f.endswith(".json")) if os.path.isdir(comp) else []
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        for f in files:
            data = open(os.path.join(HERE, f), "rb").read()
            if f.endswith(".sh"):
                data = data.replace(b"\r\n", b"\n")
            info = tarfile.TarInfo(f)
            info.size, info.mode = len(data), 0o755 if f.endswith(".sh") else 0o644
            tar.addfile(info, io.BytesIO(data))
    log(f"kifumaster: {len(files)} ficheros → {REMOTE_CODE}")
    if not simular:
        _ssh_bytes(f"mkdir -p {REMOTE_CODE} && tar -xzf - -C {REMOTE_CODE} --no-same-owner", input_=buf.getvalue())
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("que", choices=["bajar", "subir", "codigo"])
    ap.add_argument("--simular", action="store_true")
    a = ap.parse_args(argv)
    try:
        if a.que == "bajar":
            bajar(simular=a.simular)
        elif a.que == "codigo":
            subir_codigo(simular=a.simular)
        else:                                                # a mano (_subir_archivo.bat): subir y que el servidor rehaga
            subir(simular=a.simular)
            reconstruir(simular=a.simular)
    except RuntimeError as e:
        print(f"ERROR: {e}")
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
