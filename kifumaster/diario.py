#!/usr/bin/env python3
"""Pasada diaria del archivo de partidas, en el servidor o en el PC (docs/WORKPLAN_CATALOGO.md, «Archivo en el servidor»).

Desde el 15-dic-2026 el servidor es el original del archivo y hace lo diario; el PC baja copia y pone lo de kifubara.

    python3 kifumaster/diario.py --servidor            en el servidor (cron, kifumaster/archivo_diario.sh)
    python3 kifumaster/diario.py --servidor --solo-catalogo    solo rehacer el catálogo (lo pide el PC al subir SGF)
    python  kifumaster/diario.py                       en el PC (diario.bat, a mano o la tarea programada)
    python  kifumaster/diario.py --solo-bajar          en otro ordenador: solo el paso «bajar» (copias_bajar.bat)
    … --simular                                        enseña los pasos sin ejecutarlos

En el servidor:
  1. gte_leer          páginas de GtE que han cambiado y su calendario
  2. playgo_leer       torneos de PlayGo que han cambiado (solo datos)
  3. kifubara_crawl    índice de kifubara: solo lo nuevo
  4. kifu_build        catálogo (partidas nuevas, gte.txt)
  5. playgo_cruce      qué partidas sin SGF tiene PlayGo (data/playgo/pendientes.tsv)
  6. gte_bajar         hasta 100 SGF al día de GtE (con permiso de su autor) de lo que kifubara no tiene
  7. playgo_bajar      hasta 100 SGF al día de PlayGo (con permiso de su dueño)
     jugadores_bajar   fichas de jugadores: goratings y Wikidata cada semana, resúmenes de Wikipedia (jugadores.py)
  8. kifu_build        otra vez, para que sepa qué SGF ya tiene
  9. publicar          archive.db al servidor web (sustitución atómica)
  y deja data/estado_diario.json (lo enseña la app en el estado del servidor).
En el PC:
  1. bajar             del servidor: SGF nuevos, archive.db, estado de GtE e índice de kifubara, copias de seguridad
     fotos_faltan      data/fotos_faltan.csv: nombre y dirección de las fotos de jugadores que aún no están en el servidor
     descargar_fotos   las de ese CSV, a data/fotos (script de Victor)
     subir_fotos       las fotos de jugadores de data/fotos que el servidor aún no tiene
  2. colecciones       lo que falta y ya está en GoGoD o Brouwer, en este PC
  3. kifubara_cruce    qué falta todavía y está en kifubara (kifubara.txt)
  4. kifubara_bajar    hasta 100 SGF al día con tu sesión (abre el Chrome de kifubara_chrome.bat si no está)
  5. subir             los SGF nuevos del PC y el registro de kifubara
  6. catálogo          si se subió algo, el servidor rehace su catálogo
  7. marcar            el servidor apunta cuándo sincronizó el PC
     biblioteca        los libros (Calibre), si hay versión nueva y aquí no hay nada sin subir
Si un paso falla se sigue con los demás; los que dependen de uno crítico que falló no se hacen. Registro en
data/logs/diario_AAAA-MM-DD.log y resumen al final. No se lanzan dos a la vez (data/diario.lock).
"""
import argparse, contextlib, datetime, json, os, re, shutil, sqlite3, subprocess, sys, time, urllib.request
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
DATA = os.environ.get("KIFU_DATA", os.path.join(HERE, "data"))
LOGS = os.path.join(DATA, "logs")
LOCK = os.path.join(DATA, "diario.lock")
CDP = os.environ.get("KIFUBARA_CDP", "http://127.0.0.1:9222")
PY = sys.executable


ARCHIVE_DIR = os.environ.get("TSUMEVAULT_ARCHIVE_DIR", "/opt/tsumevault/archive")   # el del servidor web
ESTADO = os.path.join(DATA, "estado_diario.json")


def script(name, *args):
    return [PY, os.path.join(HERE, name), *args]


# Un paso: (nombre, orden o función(log) → código, crítico, necesita_que_no_fallara_un_crítico)
def steps_servidor(solo_catalogo=False):
    build = [("kifu_build", script("kifu_build.py"), True, False), ("publicar", publicar, False, True)]
    if solo_catalogo:
        return build
    return [("gte_leer", script("gte_leer.py"), False, False),
            ("playgo_leer", script("playgo_leer.py"), False, False),
            ("kifubara_crawl", script("kifubara_crawl.py"), False, False),
            ("kifu_build", script("kifu_build.py"), True, False),
            ("playgo_cruce", script("playgo_cruce.py", "--pendientes"), False, True),
            ("gte_bajar", script("gte_bajar.py"), False, False),
            ("playgo_bajar", script("playgo_bajar.py"), False, False),
            ("jugadores_bajar", script("jugadores_bajar.py"), False, False),   # fichas: goratings y Wikidata una vez por semana
            ("kifu_build (2)", script("kifu_build.py"), True, False),
            ("publicar", publicar, False, True)]


def _fotos_servidor():
    """{clave} de las fotos que hay ahora mismo en el servidor."""
    import jugadores, kifu_upload as up
    return jugadores.claves_de(up.ssh(f"mkdir -p {up.REMOTE}/fotos && ls -1 {up.REMOTE}/fotos").splitlines())


def subir_fotos(log):
    """data/fotos (en el PC) → archive/fotos del servidor: solo las que faltan, sin tocar las que ya están. Llegan primero a
    una carpeta aparte y se pasan de golpe: una subida cortada no deja una foto a medias."""
    import jugadores, kifu_upload as up
    carpeta = os.path.join(DATA, "fotos")
    os.makedirs(carpeta, exist_ok=True)
    con = sqlite3.connect(os.path.join(DATA, "archive.db"))
    try:
        rutas, avisos = jugadores.fotos_por_subir(con, carpeta, _fotos_servidor())
    finally:
        con.close()
    for a in avisos:
        log(f"  no se sube {a}")
    tmp = f"{up.REMOTE}/fotos.subiendo"
    for i in range(0, len(rutas), 50):                     # por tandas: la línea de órdenes de Windows tiene un máximo
        up.ssh(f"rm -rf {tmp} && mkdir -p {tmp}")
        up.scp(rutas[i:i + 50], f"{tmp}/")
        up.ssh(f"mv -n {tmp}/* {up.REMOTE}/fotos/ && rm -rf {tmp}")
    log(f"fotos de jugadores: {len(rutas)} subidas desde {carpeta}")
    return 0


def fotos_faltan(log):
    """data/fotos_faltan.csv, con el archive.db recién bajado y lo que hay ahora mismo en la carpeta de fotos del servidor."""
    import jugadores
    puestas = _fotos_servidor()
    ruta = os.path.join(DATA, "fotos_faltan.csv")
    con = sqlite3.connect(os.path.join(DATA, "archive.db"))
    try:
        n = jugadores.escribir_fotos_faltan(con, puestas, ruta)
    except PermissionError:
        log(f"No puedo escribir {ruta}: ciérralo en Excel y vuelve a lanzarlo.")
        return 1
    finally:
        con.close()
    log(f"fotos de jugadores: {len(puestas)} puestas, faltan {n} → {ruta}")
    return 0


def biblioteca(log):
    """La biblioteca de libros (Calibre): la baja si se puede hacer sin preguntar (tools/biblioteca_sync.py)."""
    sys.path.insert(0, os.path.join(ROOT, "tools"))
    import biblioteca_sync
    return biblioteca_sync.para_diario(log)


def steps_pc(upload=True):
    import kifu_sync
    s = [("bajar", kifu_sync.bajar, True, False),
         ("fotos_faltan", fotos_faltan, False, True)]
    if upload:
        s.append(("descargar_fotos", script("descargar_fotos.py"), False, True))
        s.append(("subir_fotos", subir_fotos, False, True))
    s += [("colecciones", script("colecciones.py"), False, True),      # antes que kifubara: lo que ya es tuyo no se le pide
          ("kifubara_cruce", script("kifubara_cruce.py", "--todas"), False, True),
          ("kifubara_bajar", script("kifubara_bajar.py"), False, True)]
    if upload:
        def marcar(log):
            kifu_sync.marcar({"kifubara_hoy": _kifubara_today()})
            return 0
        s += [("subir", kifu_sync.subir, False, False),
              ("catálogo (servidor)", kifu_sync.reconstruir, False, False),   # siempre: también cuenta el registro de kifubara
              ("marcar", marcar, False, False)]
    s.append(("biblioteca", biblioteca, False, False))
    return s


def steps_bajar():
    """TC: el ordenador de apoyo. Trae las copias y lo nuevo del servidor; no sube nada ni toca kifubara."""
    import kifu_sync
    return [("bajar", kifu_sync.bajar, True, False), ("biblioteca", biblioteca, False, False)]


PAUSA = 3          # kifubara_bajar: kifubara pide parar hasta mañana; no es un fallo


def bien(name, code):
    return code in (0, None) or name == "kifubara_bajar" and code == PAUSA


def informa(inf, res, lineas):
    """TC: resume la pasada del PC para el cuadro de tareas de la app. lineas: {paso: [lo que escribió]}."""
    def num(paso, patron):
        m = [re.search(patron, x) for x in lineas.get(paso, [])]
        m = [x for x in m if x]
        return int(m[-1].group(1)) if m else None
    copias, sgf, kb = num("bajar", r"^Copias de seguridad: .*?(\d+) nuevas"), num("bajar", r"^SGF: .*?(\d+) por bajar"), num("kifubara_bajar", r"^Guardados (\d+) SGF")
    col = num("colecciones", r"^Colecciones: (\d+) partidas copiadas")
    quedan = num("kifubara_bajar", r"^Guardados .*Quedan (\d+)")
    resumen = ", ".join(t for t in (copias is not None and f"{copias} copias nuevas", sgf and f"{sgf} partidas del servidor", col and f"{col} de tus colecciones", kb is not None and f"kifubara {kb}" + (f" (quedan {quedan})" if quedan else "")) if t)
    libros = next((x.strip() for x in reversed(lineas.get("biblioteca", [])) if x.startswith("Biblioteca: ")), "")
    if libros.startswith("Biblioteca: bajada"):
        resumen = ", ".join(x for x in (resumen, "biblioteca al día") if x)
        libros = ""
    elif re.match("Biblioteca: (al día|no está|el servidor aún)", libros):
        libros = ""
    malos = [n for n, c, _ in res if not bien(n, c)]
    if not malos:
        if any(c == PAUSA for _, c, _ in res):
            inf.aviso("kifubara pidió parar, sigue mañana", "\n".join([resumen, *(x.strip() for x in lineas.get("kifubara_bajar", []) if x.startswith(("Parado", "En pausa")))]))
        elif libros:                                         # Calibre abierto, cambios sin subir o conflicto: lo tiene que ver
            inf.aviso(libros[:90], "\n".join(x for x in (libros, resumen) if x))
        else:
            inf.bien(resumen)
        return
    detalle = []
    for n in malos:
        ls = [x for x in lineas.get(n, []) if x.strip()]
        detalle.append(f"{n}: " + (next((x for x in reversed(ls) if re.match(r"\s*(Parado|falló|ERROR|No encuentro)", x)), ls[-1] if ls else "sin mensaje")).strip())
    inf.mal("falló: " + ", ".join(malos), "\n".join([*detalle, *([resumen] if resumen else [])]))


def steps(upload=True):                                       # compatibilidad: la pasada del PC
    return steps_pc(upload)


def _kifubara_today():
    try:
        import kifubara_bajar as kb
        today = datetime.date.today().isoformat()
        return sum(1 for r in kb.read_ledger() if r[0][:10] == today)
    except Exception:
        return None


def publicar(log, data=None, archive_dir=None):
    """archive.db recién hecha → el servidor web (copia y mv: nunca lee una a medias). En el servidor, lists/ ya
    es archive/sgf (enlace), así que los SGF no hay que moverlos."""
    src = os.path.join(data or DATA, "archive.db")
    dst_dir = archive_dir or ARCHIVE_DIR
    if not os.path.exists(src):
        log("no hay archive.db que publicar"); return 1
    os.makedirs(dst_dir, exist_ok=True)
    tmp = os.path.join(dst_dir, "archive.db.new")
    shutil.copyfile(src, tmp)
    os.replace(tmp, os.path.join(dst_dir, "archive.db"))
    log(f"archive.db publicada en {dst_dir}")
    return 0


def chrome_ready(cdp=CDP):
    try:
        with urllib.request.urlopen(cdp + "/json/version", timeout=3) as r:
            return r.status == 200
    except Exception:
        return False


def open_chrome(wait=25):
    """Abre el Chrome de kifubara (su perfil recuerda la sesión) si no está ya escuchando en el puerto 9222."""
    if chrome_ready():
        return True
    bat = os.path.join(ROOT, "kifubara_chrome.bat")
    if os.name != "nt" or not os.path.exists(bat):
        return False
    subprocess.Popen(["cmd", "/c", bat], cwd=ROOT)
    for _ in range(wait):
        time.sleep(1)
        if chrome_ready():
            time.sleep(3)                                   # que cargue el perfil
            return True
    return False


def run(plan, log, runner=None, before=None):
    """Ejecuta los pasos; devuelve [(nombre, código, segundos)]. runner(cmd, log) → código de salida.
    Un paso marcado como crítico (kifu_build) que falla deja sin hacer la subida."""
    runner = runner or _run_cmd
    out, critical_failed = [], False
    for step in plan:
        name, cmd, critical = step[:3]
        needs_ok = step[3] if len(step) > 3 else name == "kifu_upload"
        if needs_ok and critical_failed:
            log(f"\n=== {name}: no se hace (falló un paso anterior del que depende) ===")
            out.append((name, None, 0.0))
            continue
        if before:
            before(name, log)
        log(f"\n=== {name} ===")
        t = time.time()
        try:
            if callable(cmd):
                with contextlib.redirect_stdout(_LogWriter(log)):
                    code = cmd(log)
                # una función puede devolver un resumen (bajar: {'archive_db': True, ...}): eso no es un fallo;
                # los fallos son un código distinto de 0 o una excepción
                code = code if isinstance(code, int) and not isinstance(code, bool) else 0
            else:
                code = runner(cmd, log)
        except SystemExit as e:
            code = e.code if isinstance(e.code, int) else 1
            if not isinstance(e.code, int) and e.code:
                log(str(e.code))
        except Exception as e:                               # el paso ni siquiera arrancó o falló dentro
            log(f"falló: {e}")
            code = -1
        out.append((name, code, time.time() - t))
        if code != 0 and critical:
            critical_failed = True
    return out


class _LogWriter:
    """print() de los pasos que son funciones → al registro, línea a línea."""
    def __init__(self, log):
        self.log, self.buf = log, ""

    def write(self, s):
        self.buf += s
        while "\n" in self.buf:
            line, self.buf = self.buf.split("\n", 1)
            self.log(line)
        return len(s)

    def flush(self):
        if self.buf:
            self.log(self.buf); self.buf = ""


def write_estado(res, started, path=None):
    """data/estado_diario.json: lo lee el servidor web para el indicador del archivo en la app."""
    path = path or ESTADO
    tail = {}
    gte_hoy = gte_pend = None
    try:
        import gte_bajar as gb
        today = datetime.date.today().isoformat()
        gte_hoy = sum(1 for r in gb.read_ledger() if r[0][:10] == today and r[3] == "ok")
        gte_pend = len(gb.pending())
    except Exception:
        pass
    pg_hoy = pg_pend = pg_perm = None
    try:
        import playgo_bajar as pb
        today = datetime.date.today().isoformat()
        pg_hoy = sum(1 for r in pb.read_ledger() if r[0][:10] == today and r[3] == "ok")
        done = {r[1] for r in pb.read_ledger() if r[3] == "ok"}
        pg_pend = sum(1 for p in pb.pending() if p[0] not in done and not os.path.exists(os.path.join(pb.LISTS, *p[2].split("/"))))
        pg_perm = pb.PLAYGO_SGF_PERMITIDO
    except Exception:
        pass
    body = {"inicio": started, "fin": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
            "ok": all(c in (0, None) for _, c, _ in res),
            "pasos": [{"paso": n, "codigo": c, "segundos": round(t)} for n, c, t in res],
            "gte": {"bajadas_hoy": gte_hoy, "pendientes": gte_pend},
            "playgo": {"bajadas_hoy": pg_hoy, "pendientes": pg_pend, "permitido": pg_perm}}
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(body, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)
    return body


def _run_cmd(cmd, log):
    env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUNBUFFERED="1")
    p = subprocess.Popen(cmd, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=env, stdin=subprocess.DEVNULL,
                         text=True, encoding="utf-8", errors="replace")
    for line in p.stdout:
        log(line.rstrip("\n"))
    return p.wait()


def _kifubara_budget_left():
    """¿Le queda cupo hoy a kifubara_bajar? (si no, no hace falta abrir su Chrome)."""
    try:
        import kifubara_bajar as kb
        today = datetime.date.today().isoformat()
        rows = kb.read_ledger()
        return sum(1 for r in rows if r[0][:10] == today) < kb.DAILY_MAX and not kb.pausada(rows, today)
    except Exception:
        return True


def _before(name, log):
    if name == "kifubara_bajar" and _kifubara_budget_left() and not open_chrome():
        log("(no encuentro el Chrome de kifubara en el puerto 9222: kifubara_bajar lo dirá y se seguirá con lo demás)")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--simular", action="store_true", help="solo enseñar los pasos")
    ap.add_argument("--servidor", action="store_true", help="la pasada del servidor (cron)")
    ap.add_argument("--solo-catalogo", action="store_true", help="con --servidor: solo kifu_build y publicar")
    ap.add_argument("--sin-subir", action="store_true", help="en el PC: no subir nada al servidor")
    ap.add_argument("--solo-bajar", action="store_true", help="en otro ordenador: solo traer las copias y lo nuevo del servidor")
    ap.add_argument("--auto", action="store_true", help="la tarea programada: espera a que haya conexión")
    a = ap.parse_args(argv)
    plan = steps_servidor(a.solo_catalogo) if a.servidor else steps_bajar() if a.solo_bajar else steps_pc(upload=not a.sin_subir)
    if a.simular:
        for step in plan:
            name, cmd = step[:2]
            print(f"{name}: " + (cmd.__name__ if callable(cmd) else " ".join(os.path.basename(c) if i < 2 else c for i, c in enumerate(cmd))))
        return 0
    os.makedirs(LOGS, exist_ok=True)
    if a.servidor and a.solo_catalogo:                       # lo pide el PC: si la pasada del servidor está en marcha, esperar
        for _ in range(60):
            if not os.path.exists(LOCK) or time.time() - os.path.getmtime(LOCK) >= 6 * 3600:
                break
            time.sleep(10)
    if os.path.exists(LOCK) and time.time() - os.path.getmtime(LOCK) < 6 * 3600:
        print(f"Ya hay una pasada en marcha (o se cortó hace menos de 6 h): {LOCK}. Si no es así, bórralo.")
        return 2
    open(LOCK, "w").write(str(os.getpid()))
    path = os.path.join(LOGS, f"diario_{datetime.date.today().isoformat()}.log")
    f = open(path, "a", encoding="utf-8")

    lineas, paso = {}, [""]

    def log(msg):
        print(msg, flush=True, file=sys.__stdout__)   # no a sys.stdout: dentro de un paso función está redirigido al registro
        f.write(msg + "\n"); f.flush()
        lineas.setdefault(paso[0], []).extend(msg.split("\n"))

    def before(name, log):
        paso[0] = name
        if not a.servidor:
            _before(name, log)

    if a.servidor:
        inf = contextlib.nullcontext()
    else:                                                    # TC: el servidor sabe lo suyo; el PC avisa de cómo le ha ido
        sys.path.insert(0, os.path.join(ROOT, "tools"))
        from informe import Informe
        inf = Informe("copias" if a.solo_bajar else "diario", a.auto)
    try:
        with inf:
            return _pasada(a, plan, log, before, path, inf, lineas)
    finally:
        f.close()
        try:
            os.remove(LOCK)
        except OSError:
            pass


def _pasada(a, plan, log, before, path, inf, lineas):
    started = datetime.datetime.now().astimezone().isoformat(timespec="seconds")
    kind = "servidor" + (" (solo catálogo)" if a.solo_catalogo else "") if a.servidor else "PC"
    log(f"##### pasada diaria ({kind}) {started} #####")
    res = run(plan, log, before=before)
    if not a.servidor:
        informa(inf, res, lineas)
    if a.servidor and not a.solo_catalogo:
        write_estado(res, started)
    log("\n===== resumen =====")
    for name, code, secs in res:
        st = "no se hizo" if code is None else "ok" if code == 0 else "en pausa" if bien(name, code) else f"FALLO ({code})"
        log(f"  {name:16} {st:12} {secs:6.0f} s")
    log(f"Registro: {path}")
    return 0 if all(bien(n, c) for n, c, _ in res) else 1


if __name__ == "__main__":
    sys.exit(main())
