#!/usr/bin/env python3
"""Baja de kifubara, con la cuenta de Victor, las partidas que nos faltan: como mucho 100 al día y despacio
(docs/WORKPLAN_ARCHIVO.md, AR7b). El dueño de kifubara lo autorizó para este proyecto con ese límite (12-dic-2026).

    python kifumaster/kifubara_bajar.py              baja hasta completar las 100 de hoy
    python kifumaster/kifubara_bajar.py --max 20     como mucho 20 en esta pasada (sin pasar de 100 en el día)
    python kifumaster/kifubara_bajar.py --simular    dice qué bajaría, sin conectarse a nada
    python kifumaster/kifubara_bajar.py --reintentar vuelve a probar las que fallaron otros días

Lee los kifubara.txt de cada edición (los escribe kifubara_cruce.py) y guarda cada partida como <id>.sgf en esa
carpeta. Usa el Chrome abierto con kifubara_chrome.bat (puerto de depuración 9222), donde Victor ha iniciado sesión.

Cuidados:
  - 100 peticiones al día como máximo, contando las que fallan; el registro (data/kifubara/descargas.tsv) se lee
    al empezar, así que da igual cuántas veces se lance en el día.
  - Una petición cada vez, con 15-30 s de espera al azar entre una y otra (las 100 tardan unos 40 minutos).
  - Se para en seco ante un 429, 403 o error del servidor, ante algo que no sea un SGF (sesión caducada) o tras
    3 fallos seguidos.
  - Nunca sobrescribe un SGF que ya esté en la carpeta, y lo que ya se bajó o falló no se vuelve a pedir.
  - Las que en kifubara vienen de GoGoD (las de antes de 1965 y algunas recientes) solo se pueden bajar de una en una al
    día, a petición de sus autores. Victor tiene GoGoD y salen de ahí (colecciones.py). Para las que falten, la pasada pide UNA
    al día, la última; si kifubara avisa del límite, se apunta «límite gogod» y se sigue con las demás.
"""
import argparse, sqlite3, datetime, os, random, re, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.environ.get("KIFU_DATA", os.path.join(HERE, "data"))
LISTS = os.path.join(DATA, "lists")
LEDGER = os.path.join(DATA, "kifubara", "descargas.tsv")
BASE = os.environ.get("KIFUBARA_BASE", "https://kifubara.app").rstrip("/")
CDP = os.environ.get("KIFUBARA_CDP", "http://127.0.0.1:9222")
DAILY_MAX = 100                                   # lo pactado con kifubara: no subir
DELAY = (15.0, 30.0)
MAX_FAILS_IN_ROW = 3
MAX_LIMITE_SEGUIDAS = 10            # rechazadas por ser de GoGoD: van juntas (mismo torneo y época) y no es un fallo; el resto sí baja
LINE = re.compile(r"^([0-9a-f]{32})\s+(\S+/games/([0-9a-f-]{36}))\b(.*)$", re.I)
LIMITE = "límite gogod"
PERMANENT = {"http 400", "http 404", "http 410", LIMITE}   # no está: no volver a pedirla (salvo --reintentar). La limitada, a su ritmo: una al día
SGF = re.compile(rb"^\s*\(\s*;")
GOGOD_YEAR = 1965                                  # antes de este año, kifubara solo deja 1 al día (partidas de GoGoD)
GOGOD_LIMIT = re.compile(rb"Daily download limit|GoGoD collection", re.I)


PAUSA = 3                                          # código de salida: kifubara pide parar (429). No es una avería: sigue mañana


def texto(body):
    """Lo que dice una página de kifubara, sin etiquetas y corto, para el registro de la pasada."""
    t = re.sub(r"(?is)<(script|style|head)\b.*?</\1>|<[^>]+>", " ", (body or b"")[:200000].decode("utf-8", "replace"))
    return re.sub(r"\s+", " ", t).strip()[:300]


def pausada(rows, today):
    """¿Ha contestado hoy kifubara «demasiadas peticiones»? Entonces no se le pregunta más hasta mañana."""
    return any(r[0][:10] == today and r[3] == "http 429" for r in rows)


def first_line(e):
    """Solo la primera línea del error: el «Call log» de Playwright incluye las cookies de la sesión."""
    return (str(e).strip().splitlines() or [type(e).__name__])[0][:200]


class Stop(Exception):
    """Motivo para dejar de pedir hoy."""


def pending(lists=LISTS):
    """(carpeta, id de kifumaster, uuid de kifubara, descripción) de cada línea de los kifubara.txt, por carpeta."""
    out = []
    for d, dirs, files in os.walk(lists):
        dirs.sort()
        if "kifubara.txt" not in files:
            continue
        for line in open(os.path.join(d, "kifubara.txt"), encoding="utf-8"):
            m = LINE.match(line.strip())
            if m:
                out.append((d, m.group(1).lower(), m.group(3).lower(), m.group(4).strip()))
    return out


def priorities(db=None, torneos=None):
    """id → clave de orden: primero los torneos seguidos (kifubara_torneos.txt, «; seguido») y, dentro, título,
    principal y preliminar final antes que las preliminares; luego lo más reciente. Sin archive.db, {}."""
    db = db or os.path.join(DATA, "archive.db")
    torneos = torneos or os.path.join(HERE, "kifubara_torneos.txt")
    if not os.path.exists(db):
        return {}
    seguidos = set()
    if os.path.exists(torneos):
        for line in open(torneos, encoding="utf-8-sig"):
            line = line.split("#", 1)[0].rstrip()
            if " = " in line and line.endswith("; seguido"):
                seguidos.add(line.split(" = ", 1)[1].replace("; seguido", "").replace("promover:", "").strip())
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    try:
        has_nivel = any(r[1] == "nivel" for r in con.execute("PRAGMA table_info(ar_games)"))
        q = "SELECT g.id, e.tournament_slug, g.date, " + ("g.nivel" if has_nivel else "NULL") + \
            " FROM ar_games g JOIN ar_editions e ON e.id = g.edition_id"
        out = {}
        for gid, slug, date, nivel in con.execute(q):
            imp = nivel in ("titulo", "principal", "preliminar final") if nivel else True
            inv = "".join(chr(0x7e - ord(c) + 0x20) if " " <= c <= "~" else c for c in (date or ""))   # más reciente primero
            out[gid.lower()] = ((0 if slug in seguidos else 2) + (0 if imp else 1), inv)
        return out
    finally:
        con.close()


def read_ledger(path=LEDGER):
    """Filas del registro: (fecha y hora, id, uuid, estado)."""
    rows = []
    if os.path.exists(path):
        for line in open(path, encoding="utf-8"):
            p = line.rstrip("\n").split("\t")
            if len(p) >= 4 and p[0] != "cuando":
                rows.append(p[:4])
    return rows


def append_ledger(row, path=LEDGER):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    new = not os.path.exists(path)
    with open(path, "a", encoding="utf-8", newline="\n") as f:
        if new:
            f.write("cuando\tid\tuuid\testado\n")
        f.write("\t".join(row) + "\n")


def game_years(db=None):
    """id → año de la partida según archive.db ({} sin catálogo)."""
    db = db or os.path.join(DATA, "archive.db")
    if not os.path.exists(db):
        return {}
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    try:
        return {gid.lower(): int(d[:4]) for gid, d in con.execute("SELECT id, date FROM ar_games")
                if d and d[:4].isdigit()}
    finally:
        con.close()


def _playgo_covered():
    try:
        import playgo_bajar
        return playgo_bajar.covered_ids()
    except Exception:
        return set()


def run(fetch, *, max_now=DAILY_MAX, retry=False, simulate=False, sleep=time.sleep, now=datetime.datetime.now,
        lists=LISTS, ledger=LEDGER, log=print, estado=None):
    """fetch(url) -> (estado HTTP, bytes). Devuelve el número de SGF guardados. Si se para antes de tiempo, deja el motivo en
    estado["parado"] (TC: así la tarea diaria no la da por buena)."""
    today = now().date().isoformat()
    rows = read_ledger(ledger)
    used = sum(1 for r in rows if r[0][:10] == today)
    if pausada(rows, today) and not simulate:
        log("En pausa: kifubara ya ha pedido parar hoy (429). Sigue mañana.")
        if estado is not None:
            estado["pausa"] = True
        return 0
    done = {r[1] for r in rows if r[3] == "ok"}
    failed = {r[1] for r in rows if r[3] in PERMANENT}  # un 429, la sesión caducada… no cuentan como fallo de la partida
    playgo = _playgo_covered()                                 # las bajará PlayGo: el cupo de kifubara, para Japón
    todo = [p for p in pending(lists)
            if not os.path.exists(os.path.join(p[0], p[1] + ".sgf")) and p[1] not in done
            and (retry or p[1] not in failed) and p[1] not in playgo]
    if playgo:
        log(f"(PlayGo se encarga de {len(playgo)} partidas; esas no se piden a kifubara)")
    years = game_years()
    old = [p for p in todo if years.get(p[1], 9999) < GOGOD_YEAR]
    if old:
        todo = [p for p in todo if years.get(p[1], 9999) >= GOGOD_YEAR]
        log(f"({len(old)} son de antes de {GOGOD_YEAR}: en kifubara son de GoGoD y solo deja 1 al día)")
    # las que kifubara limita (vienen de GoGoD): UNA al día, la última de la pasada, si hoy no se ha gastado ya. Por turno: la que
    # hace más que no se pide
    limite = {r[1]: r[0][:10] for r in rows if r[3] == LIMITE}  # id → último día que la rechazó
    conocidas = set(limite) | {p[1] for p in old}
    una = [] if retry else [p for p in pending(lists) if p[1] in conocidas and p[1] not in done and p[1] not in playgo
                            and not os.path.exists(os.path.join(p[0], p[1] + ".sgf"))]
    una.sort(key=lambda p: (limite.get(p[1], ""), p[1]))
    gastada = any(r[0][:10] == today and (r[3] == LIMITE or r[3] == "ok" and r[1] in conocidas) for r in rows)
    if una:
        log(f"(limitadas a 1 al día por ser de GoGoD: {len(una)}" + ("; la de hoy ya está gastada)" if gastada else ")"))
    rank = priorities()
    todo.sort(key=lambda p: rank.get(p[1], (9, "")))            # sort estable: sin catálogo, el orden de carpetas
    budget = max(0, min(max_now, DAILY_MAX - used))
    log(f"Pendientes en kifubara.txt: {len(todo)}. Hoy ya se han pedido {used} de {DAILY_MAX}; "
        f"en esta pasada, como mucho {budget}.")
    if simulate:
        for d, gid, uuid, desc in (todo + ([] if gastada else una[:1]))[:budget]:
            log(f"  bajaría {os.path.relpath(d, lists)}\\{gid}.sgf  {desc}")
        return 0
    saved, fails, seguidas = 0, 0, 0
    try:
        for i, (d, gid, uuid, desc) in enumerate((todo + una[:1])[:budget]):
            if i >= len(todo) and gastada:
                break
            if i:
                sleep(random.uniform(*DELAY))
            url = f"{BASE}/games/{uuid}/sgf"
            stamp = now().isoformat(timespec="seconds")
            try:
                status, body = fetch(url)
            except Exception as e:                                       # red caída, Chrome cerrado…
                append_ledger([stamp, gid, uuid, "error"], ledger)
                raise Stop(f"no se pudo pedir {url}: {first_line(e)}. Puede ser un corte de red; prueba más tarde y, si se repite, déjalo")
            if status in (403, 429) and b"gogod" in (body or b"").lower():   # tiene que nombrar GoGoD: un «Daily download limit» a secas es el nuestro
                append_ledger([stamp, gid, uuid, LIMITE], ledger)   # el límite es de esa partida: se sigue con las demás
                gastada = True
                log(f"  {gid}: es de GoGoD (kifubara solo deja 1 al día), se salta")
                seguidas += 1
                if seguidas >= MAX_LIMITE_SEGUIDAS:           # tantas seguidas ya no parece cosa de cada partida: no se insiste
                    if estado is not None:
                        estado["pausa"] = True
                    raise Stop(f"{seguidas} partidas seguidas con el límite de GoGoD: sigue mañana")
                continue
            if status == 429:
                append_ledger([stamp, gid, uuid, "http 429"], ledger)
                if estado is not None:
                    estado["pausa"] = True
                raise Stop(f"kifubara respondió 429 (demasiadas peticiones): sigue mañana. Partida: {url[:-4]}. Dice: {texto(body) or '(nada)'}")
            if status == 403 or status >= 500:
                append_ledger([stamp, gid, uuid, f"http {status}"], ledger)
                hint = (" ¿Has iniciado sesión en el Chrome de kifubara_chrome.bat?" if status == 403 else
                        " Prueba más tarde.")
                raise Stop(f"kifubara respondió {status}.{hint}")
            if status != 200:
                append_ledger([stamp, gid, uuid, f"http {status}"], ledger)
                fails += 1
                log(f"  {gid}: HTTP {status}, se salta")
            elif not SGF.match(body or b"") and GOGOD_LIMIT.search(body or b""):
                append_ledger([stamp, gid, uuid, LIMITE], ledger)   # partida de GoGoD: 1 al día; no es la sesión
                gastada = True
                log(f"  {gid}: es de GoGoD (kifubara solo deja 1 al día), se salta")
            elif not SGF.match(body or b""):
                append_ledger([stamp, gid, uuid, "no es SGF"], ledger)
                raise Stop("la respuesta no es un SGF: ¿ha caducado la sesión? Entra en kifubara en el Chrome y vuelve a lanzarlo")
            else:
                dst = os.path.join(d, gid + ".sgf")
                if not os.path.exists(dst):                              # nunca pisar uno que ya esté
                    with open(dst, "wb") as f:
                        f.write(body)
                append_ledger([stamp, gid, uuid, "ok"], ledger)
                saved, fails, seguidas = saved + 1, 0, 0
                log(f"  {saved:3d} {os.path.relpath(d, lists)}\\{gid}.sgf  {desc}")
            if fails >= MAX_FAILS_IN_ROW:
                raise Stop(f"{fails} fallos seguidos; se para")
    except Stop as e:
        log(f"Parado: {e}")
        if estado is not None:
            estado["parado"] = str(e)
    left = len(todo) + len(una) - saved
    log(f"\nGuardados {saved} SGF. Quedan {left} en los kifubara.txt.")
    if saved:
        log("Cuando quieras: kifu_build.bat y luego _subir_archivo.bat.")
    return saved


def chrome_fetcher(cdp=CDP):
    """Pide con la sesión del Chrome abierto (kifubara_chrome.bat)."""
    from playwright.sync_api import sync_playwright
    pw = sync_playwright().start()
    try:
        browser = pw.chromium.connect_over_cdp(cdp, timeout=30000)
    except Exception as e:
        pw.stop()
        raise SystemExit(f"No encuentro el Chrome en {cdp}: ábrelo con kifubara_chrome.bat e inicia sesión en kifubara.\n({first_line(e)})")
    ctx = browser.contexts[0]

    def fetch(url):
        r = ctx.request.get(url, timeout=30000)
        return r.status, r.body()
    return fetch, pw


def probe(cdp=CDP):
    """--probar: solo se conecta al Chrome y mira si hay sesión de kifubara (sus cookies). No pide nada a kifubara ni
    toca el registro: sirve para comprobar el Chrome sin gastar descargas del día."""
    import importlib.metadata, json, time as _t, urllib.request as _u
    try:
        ver = importlib.metadata.version("playwright")
    except Exception:
        ver = "?"
    print(f"Playwright {ver}")
    try:
        with _u.urlopen(cdp + "/json/version", timeout=5) as r:
            info = json.load(r)
        print(f"Chrome en {cdp}: {info.get('Browser')}")
        with _u.urlopen(cdp + "/json/list", timeout=5) as r:
            tabs = [t for t in json.load(r) if t.get("type") == "page"]
        print(f"Pestañas abiertas: {len(tabs)}" + "".join(f"\n  - {t.get('url', '')[:90]}" for t in tabs[:10]))
    except Exception as e:
        print(f"No contesta {cdp}: {first_line(e)}. Abre el Chrome con kifubara_chrome.bat.")
        return 1
    from playwright.sync_api import sync_playwright
    t0 = _t.time()
    with sync_playwright() as pw:
        try:
            browser = pw.chromium.connect_over_cdp(cdp, timeout=30000)
        except Exception as e:
            print(f"Playwright no consigue conectarse ({_t.time() - t0:.0f} s): {first_line(e)}")
            print("Prueba: cerrar las demás pestañas de ese Chrome, cerrar el Chrome entero y volver a abrirlo, o actualizar "
                  "Playwright (pip install -U playwright) si Chrome se ha actualizado.")
            return 1
        ctx = browser.contexts[0]
        cookies = [c for c in ctx.cookies() if "kifubara" in c.get("domain", "")]
        print(f"Conectado en {_t.time() - t0:.1f} s. Cookies de kifubara: {len(cookies)}"
              + ("" if cookies else " → parece que no hay sesión: inicia sesión en kifubara en ese Chrome"))
    return 0 if cookies else 1


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--max", type=int, default=DAILY_MAX, help=f"como mucho N en esta pasada (nunca más de {DAILY_MAX} al día)")
    ap.add_argument("--simular", action="store_true", help="solo decir qué bajaría")
    ap.add_argument("--reintentar", action="store_true", help="volver a probar las que fallaron otros días")
    ap.add_argument("--probar", action="store_true", help="solo comprobar el Chrome y la sesión (no baja nada ni gasta del tope)")
    args = ap.parse_args(argv)
    if args.probar:
        return probe()
    if not os.path.isdir(LISTS):
        print(f"No encuentro {LISTS}")
        return 1
    if args.simular:
        run(None, max_now=args.max, retry=args.reintentar, simulate=True)
        return 0
    # el Chrome solo se busca si de verdad hay algo que pedir hoy (con el tope del día ya gastado, ni se conecta)
    conn, estado = {}, {}

    def fetch(url):
        if "fetch" not in conn:
            conn["fetch"], conn["pw"] = chrome_fetcher()
        return conn["fetch"](url)
    try:
        run(fetch, max_now=args.max, retry=args.reintentar, estado=estado)
    finally:
        if "pw" in conn:
            conn["pw"].stop()           # suelta la conexión; el Chrome sigue abierto
    return PAUSA if estado.get("pausa") else 1 if estado.get("parado") else 0


if __name__ == "__main__":
    sys.exit(main())
