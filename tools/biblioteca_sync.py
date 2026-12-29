#!/usr/bin/env python3
"""Mantiene la biblioteca de Calibre (biblioteca\\) igual en el servidor, el portátil y el PC (docs/WORKPLAN_BIBLIOTECA.md).

    python tools/biblioteca_sync.py             baja lo nuevo, abre Calibre y, al cerrarlo, sube los cambios (biblioteca.bat)
    … --bajar | --subir                         solo una de las dos cosas
    … --simular                                 enseña lo que haría

El servidor es el original y numera las versiones (server/books_store.py). Aquí, biblioteca/.tsumevault_sync.json recuerda
la última versión que tuvo este ordenador y sus ficheros: comparando con ella se sabe si ha cambiado este, el servidor o
los dos. Si han cambiado los dos hay conflicto (dos catálogos de Calibre no se pueden mezclar): se pregunta cuál vale, y
la otra se guarda.
Calibre toca su base de datos solo con abrirse (columnas, tamaño de la ventana). Eso no cuenta como cambio: se mira lo
que hay dentro, no los bytes. Va con la siguiente subida de verdad.
"""
import argparse, contextlib, hashlib, json, os, re, shutil, socket, sqlite3, subprocess, sys, tarfile, tempfile, time

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.environ.get("TSUMEVAULT") or os.path.dirname(HERE)
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "kifumaster"))
import kifu_upload as up                                       # noqa: E402  (ssh: el mismo servidor y las mismas opciones)

BIB = os.path.join(REPO, "biblioteca")
GUARDADO = os.path.join(REPO, "biblioteca_revisar", "_guardado")
REMOTE = os.environ.get("BIBLIOTECA_REMOTE", "python3 /opt/tsumevault/books_store.py")
ESTADO, TMP, LOCK = ".tsumevault_sync.json", ".tsumevault_tmp", ".tsumevault_lock"
DB = "metadata.db"
CON_CONTENIDO = {DB, ".calnotes/notes.db"}                     # bases de datos: se comparan por lo que guardan
MARGEN = 1 << 30                                               # lo que tiene que quedar libre en el servidor

T_LARGO = 4 * 3600


class Parar(Exception):
    """Algo que Victor tiene que saber o decidir; no es un fallo de conexión."""


# ---------------------------------------------------------------- servidor

def remoto(orden, datos=None):
    try:
        r = subprocess.run(up.tool("ssh") + up.OPTS + [up.HOST, f"{REMOTE} {orden}"], capture_output=True, timeout=600,
                           input=json.dumps(datos).encode() if datos is not None else b"")
    except subprocess.TimeoutExpired:
        raise RuntimeError("el servidor no responde")
    if r.returncode:
        err = r.stderr.decode("utf-8", "replace").strip()
        if "No such file" in err and "books_store" in err:
            err = "falta books_store.py en el servidor: despliega la rama"
        raise RuntimeError(f"servidor ({orden}): {err[-400:] or r.returncode}")
    return json.loads(r.stdout)


@contextlib.contextmanager
def _canal(orden, **kw):
    """ssh con la entrada o la salida abiertas, para no tener un giga en memoria."""
    with tempfile.TemporaryFile() as err:
        pr = subprocess.Popen(up.tool("ssh") + up.OPTS + [up.HOST, f"{REMOTE} {orden}"], stderr=err, **kw)
        fallo = None
        try:
            yield pr
        except (OSError, tarfile.TarError) as e:               # se cortó: manda lo que diga ssh
            fallo = e
        finally:
            for s in (pr.stdin, pr.stdout):
                with contextlib.suppress(OSError):
                    if s:
                        s.close()
            try:
                code = pr.wait(timeout=T_LARGO if fallo is None else 60)
            except subprocess.TimeoutExpired:
                pr.kill(); code = -1
        if code or fallo:
            err.seek(0)
            raise RuntimeError(f"se cortó la conexión ({orden}): " + (err.read().decode("utf-8", "replace").strip()[-300:] or str(fallo or code)))


class Avance:
    def __init__(self, total, log):
        self.total, self.log, self.n, self.t = total, log, 0, time.time()

    def mas(self, n):
        self.n += n
        if time.time() - self.t > 5:
            self.t = time.time()
            self.log(f"  {mb(self.n)} de {mb(self.total)}")


def mb(n):
    return f"{n / 1e6:.0f} MB" if n >= 1e6 else f"{max(1, round(n / 1e3))} KB"


def mandar(shas, donde, total, log):
    av = Avance(total, log)
    with _canal("recibir", stdin=subprocess.PIPE, stdout=subprocess.PIPE) as pr:
        with tarfile.open(fileobj=pr.stdin, mode="w|") as tar:
            for sha in shas:
                info = tarfile.TarInfo(sha)
                info.size = os.path.getsize(donde[sha])
                with open(donde[sha], "rb") as f:
                    tar.addfile(info, f)
                av.mas(info.size)
        pr.stdin.close()
        r = json.loads(pr.stdout.read() or b"{}")
    if r.get("bad") or r.get("ok") != len(shas):
        raise RuntimeError("algún fichero cambió mientras se subía; vuelve a lanzarlo")


def traer(shas, carpeta, total, log):
    """Los ficheros pedidos, a carpeta/<sha>, comprobados. Los que ya estén ahí (una bajada cortada) no se repiten."""
    shas = [s for s in shas if not os.path.exists(os.path.join(carpeta, s))]
    if not shas:
        return
    av = Avance(total, log)
    with _canal("enviar", stdin=subprocess.PIPE, stdout=subprocess.PIPE) as pr:
        pr.stdin.write(json.dumps(shas).encode()); pr.stdin.close()
        with tarfile.open(fileobj=pr.stdout, mode="r|") as tar:
            for m in tar:
                if m.name not in shas:
                    continue
                src, h, dst = tar.extractfile(m), hashlib.sha256(), os.path.join(carpeta, m.name)
                with open(dst + ".part", "wb") as f:
                    for b in iter(lambda: src.read(1 << 20), b""):
                        h.update(b); f.write(b)
                if h.hexdigest() == m.name:
                    os.replace(dst + ".part", dst)
                av.mas(m.size)
    faltan = [s for s in shas if not os.path.exists(os.path.join(carpeta, s))]
    if faltan:
        raise RuntimeError(f"{len(faltan)} ficheros no han llegado bien; vuelve a lanzarlo")


# ---------------------------------------------------------------- este ordenador

def fuera(rel):
    """Lo que no se sincroniza: papelera e índice de texto de Calibre, temporales y lo de este programa."""
    n = rel.rsplit("/", 1)[-1].lower()
    return (rel.startswith((".caltrash/", ".tsumevault")) or n.startswith(("full-text-search.db", "~$")) or n in ("thumbs.db", "desktop.ini", ".ds_store")
            or n.endswith(("-journal", "-wal", "-shm", ".tmp", ".part")))


def menor(rel):
    """Copias que Calibre saca de su base de datos cuando quiere: que cambien no significa que hayas cambiado algo."""
    return rel.rsplit("/", 1)[-1] in ("metadata.opf", "metadata_db_prefs_backup.json")


def ruta(rel, base=None):
    return os.path.join(base or BIB, *rel.split("/"))


def contenido(path):
    """Huella de lo que guarda una base de datos de Calibre, sin preferencias de pantalla ni tablas auxiliares."""
    con = sqlite3.connect(f"file:{path.replace(os.sep, '/').replace('%', '%25').replace('?', '%3f').replace('#', '%23')}?mode=ro", uri=True)
    try:
        h = hashlib.sha256()
        for (t,) in con.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name").fetchall():
            if t.startswith("sqlite_") or "fts" in t or t in ("preferences", "metadata_dirtied", "annotations_dirtied"):
                continue
            h.update(t.encode())
            for row in sorted(map(repr, con.execute(f'SELECT * FROM "{t}"'))):
                h.update(row.encode("utf-8", "surrogatepass"))
        return h.hexdigest()
    except sqlite3.DatabaseError as e:
        raise Parar(f"no se puede leer {path}: {e}")
    finally:
        con.close()


def leer_estado():
    try:
        with open(ruta(ESTADO), encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return {"version": None, "files": {}, "contenido": {}}


def escribir_estado(e):
    with open(ruta(ESTADO) + ".tmp", "w", encoding="utf-8") as f:
        json.dump(e, f, ensure_ascii=False)
    os.replace(ruta(ESTADO) + ".tmp", ruta(ESTADO))


def mirar(e):
    """{ruta: [tamaño, sha]} de lo que hay ahora. Un fichero con el mismo tamaño y fecha que la última vez no se vuelve a leer."""
    vistos, files, cache = e.get("vistos", {}), {}, {}
    for d, ds, fs in os.walk(BIB):
        ds.sort()
        for n in fs:
            full = os.path.join(d, n)
            rel = os.path.relpath(full, BIB).replace(os.sep, "/")
            if fuera(rel):
                continue
            st = os.stat(full)
            v = vistos.get(rel)
            sha = v[2] if v and v[:2] == [st.st_size, st.st_mtime_ns] else up.sha256(full)
            cache[rel] = [st.st_size, st.st_mtime_ns, sha]
            files[rel] = [st.st_size, sha]
    e["vistos"] = cache
    return files


def cambios(e, files, base=None):
    """Rutas que ha cambiado este ordenador respecto a la última versión que tuvo. Si se cortó una bajada (pendiente),
    lo que ya es de la versión nueva tampoco es un cambio suyo."""
    base = e["files"] if base is None else base
    pend = e.get("pendiente") or {"files": {}, "contenido": {}}
    out = []
    for rel in sorted(set(base) | set(files) | set(pend["files"])):
        b = files.get(rel)
        if b == base.get(rel) or e.get("pendiente") and b == pend["files"].get(rel):
            continue
        if menor(rel):
            continue
        if rel in CON_CONTENIDO and b and contenido(ruta(rel)) in (e["contenido"].get(rel), pend["contenido"].get(rel)):
            continue
        out.append(rel)
    return out


_ID = re.compile(r"\((\d+)\)$")


def libros(files):
    """{id de Calibre: título de la carpeta} (biblioteca/<autor>/<título> (id)/…)."""
    out = {}
    for rel in files:
        p = rel.split("/")
        m = len(p) >= 3 and _ID.search(p[1])
        if m:
            out[int(m.group(1))] = p[1][:m.start()].strip()
    return out


def resumen(rels):
    ls = sorted(libros(rels).values(), key=str.lower)
    t = ", ".join(ls[:6]) + (f" y {len(ls) - 6} más" if len(ls) > 6 else "")
    return f"{len(ls)} libro{'s' * (len(ls) != 1)} ({t})" if ls else "el catálogo"


def calibre_abierto():
    if "BIBLIOTECA_CALIBRE_ABIERTO" in os.environ:             # pruebas
        return os.path.exists(os.environ["BIBLIOTECA_CALIBRE_ABIERTO"])
    if os.name != "nt":
        return False
    s = subprocess.run(["tasklist", "/FO", "CSV", "/NH"], capture_output=True, text=True, errors="replace").stdout.lower()
    return any(f'"{p}"' in s for p in ("calibre.exe", "calibre-parallel.exe", "calibre-server.exe", "calibre-debug.exe"))


def exigir_cerrado():
    if calibre_abierto():
        raise Parar("Calibre está abierto. Ciérralo y vuelve a lanzarlo.")


@contextlib.contextmanager
def candado():
    """Del sistema: si se cierra la ventana a mitad, se suelta solo."""
    os.makedirs(BIB, exist_ok=True)
    with open(ruta(LOCK), "w") as f:
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise Parar("Ya se está sincronizando en otra ventana.")
        yield


# ---------------------------------------------------------------- situación

def situacion(srv, e, files):
    """('igual' | 'bajar' | 'subir' | 'conflicto', rutas cambiadas aquí)."""
    v = e["version"]
    if v is None:                                              # este ordenador no ha sincronizado nunca
        if not files:
            return ("bajar" if srv["version"] else "igual"), []
        if DB not in files:
            raise Parar(f"{BIB} no parece una biblioteca de Calibre (no tiene {DB}).")
        if not srv["version"]:
            return "subir", sorted(files)
        if all(menor(r) or files.get(r) == srv["files"].get(r) for r in set(files) | set(srv["files"])):
            return "bajar", []
        return "conflicto", sorted(r for r in set(files) | set(srv["files"]) if files.get(r) != srv["files"].get(r) and not menor(r))
    mios = cambios(e, files)
    if DB not in files and not e.get("pendiente"):
        raise Parar(f"En {BIB} ya no está {DB}. No se toca nada: comprueba la carpeta.")
    if srv["version"] == v and not e.get("pendiente"):
        return ("subir" if mios else "igual"), mios
    if srv["version"] < v:                                     # al servidor le han puesto algo más antiguo (o está vacío)
        return "conflicto", mios
    return ("conflicto" if mios else "bajar"), mios


def arreglar_mayusculas(rel):
    """Windows no distingue mayúsculas: si solo cambia eso en una carpeta o un fichero, hay que renombrarlo a propósito."""
    d = BIB
    for parte in rel.split("/"):
        try:
            hay = os.listdir(d)
        except FileNotFoundError:
            return
        if parte not in hay:
            otro = [x for x in hay if x.lower() == parte.lower()]
            if not otro:
                return
            os.rename(os.path.join(d, otro[0]), os.path.join(d, otro[0] + ".tmp"))
            os.rename(os.path.join(d, otro[0] + ".tmp"), os.path.join(d, parte))
        d = os.path.join(d, parte)


def poner_version(srv, e, files, log):
    """Deja la biblioteca de este ordenador como la del servidor."""
    dest = srv["files"]
    os.makedirs(ruta(TMP), exist_ok=True)
    cambian = [r for r, v in dest.items() if files.get(r) != v]
    aqui = {v[1]: r for r, v in files.items()}
    pedir = {dest[r][1]: dest[r][0] for r in cambian if dest[r][1] not in aqui}
    if pedir:
        log(f"Bajando {resumen(cambian)}: {mb(sum(pedir.values()))}…")
    traer(sorted(pedir), ruta(TMP), sum(pedir.values()), log)
    for r in cambian:                                          # movidos de carpeta: ya están aquí
        t = os.path.join(ruta(TMP), dest[r][1])
        if not os.path.exists(t):
            shutil.copyfile(ruta(aqui[dest[r][1]]), t)
    cont = {r: contenido(os.path.join(ruta(TMP), dest[r][1]) if r in cambian else ruta(r)) for r in CON_CONTENIDO if r in dest}
    exigir_cerrado()
    e["pendiente"] = {"version": srv["version"], "files": dest, "contenido": cont}
    escribir_estado(e)                                         # si se corta a partir de aquí, la próxima vez sigue
    try:
        for r in sorted(cambian, key=lambda r: r == DB):       # el catálogo, al final
            arreglar_mayusculas(r)
            os.makedirs(os.path.dirname(ruta(r)), exist_ok=True)
            t = os.path.join(ruta(TMP), dest[r][1])
            shutil.copyfile(t, ruta(r) + ".part")
            os.replace(ruta(r) + ".part", ruta(r))
        minus = {r.lower() for r in dest}
        for r in files:
            if r not in dest and not (r.lower() in minus and not _distingue_mayusculas()):
                if os.path.exists(ruta(r)):
                    os.remove(ruta(r))
                d = os.path.dirname(ruta(r))
                while d != BIB and os.path.isdir(d) and not os.listdir(d):
                    os.rmdir(d); d = os.path.dirname(d)
    except PermissionError as x:
        raise Parar(f"No se puede cambiar {x.filename}: ¿lo tienes abierto? Ciérralo y vuelve a lanzarlo; seguirá por donde iba.")
    e.update(version=srv["version"], files=dest, contenido=cont, pendiente=None)
    mirar(e)
    escribir_estado(e)
    shutil.rmtree(ruta(TMP), ignore_errors=True)
    log(f"Biblioteca: bajada la versión {srv['version']}")


def _distingue_mayusculas():
    return not os.path.exists(ruta(ESTADO.upper()))


def guardar_lo_mio(rels):
    d = os.path.join(GUARDADO, time.strftime("%Y-%m-%d_%H%M%S"))
    for r in sorted(set(rels) | {DB}):
        if os.path.exists(ruta(r)):
            os.makedirs(os.path.dirname(ruta(r, d)), exist_ok=True)
            shutil.copy2(ruta(r), ruta(r, d))
    return d


def mandar_version(srv, e, files, mios, log):
    exigir_cerrado()
    f = remoto("faltan", {"files": files})
    if f["bytes"] > f["free"] - MARGEN:
        raise Parar(f"En el servidor no cabe: hay que subir {mb(f['bytes'])} y quedan {mb(f['free'])} libres.")
    log(f"Subiendo {resumen(mios)}" + (f": {mb(f['bytes'])}…" if f["need"] else "…"))
    if f["need"]:
        donde = {v[1]: ruta(r) for r, v in files.items()}
        mandar(f["need"], donde, f["bytes"], log)
    r = remoto("publicar", {"base": srv["version"], "host": socket.gethostname(), "files": files})
    if "conflict" in r:
        raise Parar("Otro ordenador acaba de subir cambios. Vuelve a lanzarlo.")
    e.update(version=r["version"], files=files, contenido={x: contenido(ruta(x)) for x in CON_CONTENIDO if x in files}, pendiente=None)
    escribir_estado(e)
    log(f"Biblioteca: subida la versión {r['version']} ({len(libros(files))} libros)")


# ---------------------------------------------------------------- órdenes

def preguntar(texto, auto):
    if auto or not sys.stdin or not sys.stdin.isatty() and "BIBLIOTECA_RESPUESTAS" not in os.environ:
        return ""
    try:
        return input(texto).strip().lower()
    except EOFError:
        return ""


def conflicto(srv, e, files, mios, auto, log):
    log("CONFLICTO: han cambiado la biblioteca del servidor y la de este ordenador, y no se pueden mezclar.")
    log(f"  Servidor: versión {srv['version']}" + (f", subida desde {srv['host']} ({srv['at'][:16].replace('T', ' ')} UTC)" if srv["version"] else " (vacío)"))
    log(f"  Este ordenador: cambios en {resumen(mios)}" if mios else "  Este ordenador: tiene una versión posterior, sin cambios")
    de_aqui = not e.get("pendiente")                            # con una bajada a medias, aquí hay mezcla de dos versiones: no se puede subir
    solo_alli = sorted(t for i, t in libros(srv["files"]).items() if i not in libros(files))
    if de_aqui and solo_alli:
        log(f"  Solo están en el servidor: {', '.join(solo_alli)}")
    r = preguntar("¿Cuál vale? [s] la del servidor (lo de aquí se guarda)  " + ("[a] la de aquí (la del servidor se guarda 30 días)  " if de_aqui else "") + "[Intro] nada ahora: ", auto)
    if r == "s" and srv["version"]:
        d = guardar_lo_mio(mios)
        log(f"Lo de este ordenador, guardado en {d}")
        poner_version(srv, e, files, log)
        return 0
    if r == "a" and de_aqui:
        mandar_version(srv, e, files, mios, log)
        return 0
    raise Parar("Biblioteca: conflicto sin resolver. No se ha tocado nada; lanza biblioteca.bat para decidir cuál vale.")


def sincronizar(que, auto=False, simular=False, log=print):
    """que: 'bajar' o 'subir'. Devuelve lo que había que hacer."""
    exigir_cerrado()
    srv = remoto("estado")
    with candado():
        e = leer_estado()
        files = mirar(e)
        sit, mios = situacion(srv, e, files)
        if simular:
            log({"igual": f"Está al día (versión {srv['version']}).", "bajar": f"Se bajaría la versión {srv['version']}.",
                 "subir": f"Se subirían cambios en {resumen(mios)}.", "conflicto": f"CONFLICTO: el servidor va por la versión {srv['version']} y aquí hay cambios en {resumen(mios)}."}[sit])
            return sit
        if sit == "conflicto":
            conflicto(srv, e, files, mios, auto, log)
        elif sit == "bajar":
            poner_version(srv, e, files, log)
        elif sit == "igual":
            escribir_estado(e)
            log(f"Biblioteca: al día (versión {srv['version']})" if srv["version"] else "Biblioteca: el servidor aún no tiene ninguna")
        elif que == "bajar":
            escribir_estado(e)
            log(f"Biblioteca: hay cambios sin subir en {resumen(mios)}")
        else:
            antes, ahora = libros(srv["files"]), libros(files)
            borrados = sorted(t for i, t in antes.items() if i not in ahora)
            if borrados:
                log(f"Vas a borrar {len(borrados)} libro{'s' * (len(borrados) != 1)} también en el servidor:")
                for t in borrados:
                    log(f"  - {t}")
                if preguntar("¿Subir los cambios? [s/N]: ", auto) not in ("s", "si", "sí"):
                    escribir_estado(e)
                    raise Parar("Biblioteca: no se ha subido nada. Tus cambios siguen en este ordenador.")
            mandar_version(srv, e, files, mios, log)
        return sit


def calibre():
    env = os.environ.get("BIBLIOTECA_CALIBRE")                 # pruebas
    if env:
        return env.split()
    for v, d in (("ProgramFiles", "Calibre2"), ("ProgramFiles(x86)", "Calibre2"), ("LocalAppData", r"Programs\calibre")):
        p = os.path.join(os.environ.get(v, ""), d, "calibre.exe")
        if os.path.exists(p):
            return [p]
    p = shutil.which("calibre")
    if p:
        return [p]
    raise Parar("No encuentro Calibre en este ordenador.")


def abrir(log=print):
    """Lo de siempre: bajar, trabajar en Calibre y subir."""
    prog = calibre()
    try:
        sincronizar("bajar", log=log)
    except RuntimeError as x:
        log(f"Sin conexión con el servidor ({x}).\nSe abre Calibre con lo que hay aquí; los cambios se subirán la próxima vez.")
    if not os.path.exists(ruta(DB)):
        raise Parar("Aquí todavía no hay biblioteca y no se ha podido bajar.")
    log("Calibre abierto. No cierres esta ventana: al cerrar Calibre se suben los cambios.")
    subprocess.run(prog + ["--with-library", BIB])
    while calibre_abierto():                                   # se reinició solo, o termina de cerrarse
        time.sleep(2)
    sincronizar("subir", log=log)


def para_diario(log=print):
    """Paso de diario.py: baja si se puede hacer sin preguntar; si no, lo dice y la pasada sigue."""
    if not os.path.exists(ruta(DB)):
        log("Biblioteca: no está en este ordenador (biblioteca.bat --bajar la trae)")
        return 0
    try:
        sincronizar("bajar", auto=True, log=log)
    except Parar as x:
        log(str(x) if str(x).startswith("Biblioteca") else f"Biblioteca: {x}")
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--bajar", action="store_true")
    g.add_argument("--subir", action="store_true")
    ap.add_argument("--simular", action="store_true")
    a = ap.parse_args(argv)
    with contextlib.suppress(AttributeError):
        sys.stdout.reconfigure(errors="replace")
    try:
        if a.simular:
            sincronizar("subir", simular=True)
        elif a.bajar or a.subir:
            sincronizar("bajar" if a.bajar else "subir")
        else:
            abrir()
    except Parar as x:
        print(x); return 3
    except RuntimeError as x:
        print(f"ERROR: {x}"); return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
