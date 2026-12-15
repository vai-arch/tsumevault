#!/usr/bin/env python3
"""Baja de PlayGo los SGF que faltan en el archivo (data/playgo/pendientes.tsv, de playgo_cruce.py --pendientes).
docs/WORKPLAN_CATALOGO.md, «PlayGo».

    python kifumaster/playgo_bajar.py              baja lo pendiente (como mucho DAILY_MAX al día)
    python kifumaster/playgo_bajar.py --simular    solo dice qué bajaría y en qué orden

PERMISO: el dueño de PlayGo autorizó a Victor (15-dic-2026) a bajar así: como mucho 100 partidas al día (contando las
fallidas), de una en una, con pausas largas y User-Agent identificable. Es el único script que pide SGF a PlayGo. Si
el permiso se retirase: PLAYGO_SGF_PERMITIDO = False y solo enseña lo pendiente.

Por cada partida, dos peticiones: /game/<game_key> a su API (devuelve el enlace al SGF, firmado y con caducidad) y
ese enlace (solo se acepta su almacén de S3 y la ruta /pro_games/…). Orden: torneos seguidos con nivel importante,
luego seguidos preliminares, luego el resto; lo más reciente antes (las prioridades de kifubara_bajar). Guarda
<id>.sgf en la carpeta de la partida en lists/ (nunca sobrescribe). Registro en data/playgo/descargas.tsv (cuándo,
id, game_key, estado): cuenta para el tope y para no volver a pedir lo que no tiene (404/410; --reintentar las vuelve
a probar). Se para ante 403/429/5xx, una respuesta que no es SGF dos veces seguidas o 3 fallos seguidos.
Mientras PlayGo tenga una partida pendiente y haya permiso, kifubara_bajar no la pide (para gastar su cupo en Japón).
"""
import argparse, datetime, json, os, random, sys, time, urllib.error, urllib.parse, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import kifubara_bajar as kb                                  # noqa: E402  (prioridades y comprobación de SGF)

DATA = os.environ.get("KIFU_DATA", os.path.join(HERE, "data"))
LISTS = os.path.join(DATA, "lists")
PENDIENTES = os.path.join(DATA, "playgo", "pendientes.tsv")
LEDGER = os.path.join(DATA, "playgo", "descargas.tsv")
API = os.environ.get("PLAYGO_API", "https://api2.playgo.gg/api/v2/pro-games").rstrip("/")
SGF_HOST = "baduk-ws-backend-prod-assets.s3.amazonaws.com"
UA = "TsumeVault-archive/0.1 (estudio personal; +https://github.com/vai-arch/tsumevault)"

PLAYGO_SGF_PERMITIDO = True        # permiso del dueño de PlayGo, 15-dic-2026: hasta 100 partidas al día
DAILY_MAX = 100                    # lo que se le pide; cuentan todas las partidas pedidas en el día, también las fallidas
DELAY = (15.0, 30.0)               # segundos entre partidas (igual que con kifubara y GtE)
TIMEOUT = 30
MAX_FAILS_IN_ROW = 3
PERMANENT = {"http 404", "http 410", "sin sgf"}


class Stop(Exception):
    pass


def _get(url, accept):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": accept})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
            return r.status, r.read(2_000_000)
    except urllib.error.HTTPError as e:
        return e.code, b""


def descargar_sgf(game_key, get=_get, sleep=time.sleep):
    """(estado, bytes) del SGF de una partida: pide a la API el enlace firmado y luego el fichero.
    Estado: un número HTTP, o «sin sgf» si la API dice que no tiene SGF o da un enlace que no es el de su almacén."""
    status, body = get(f"{API}/game/{urllib.parse.quote(game_key, safe='')}", "application/json")
    if status != 200:
        return status, b""
    try:
        g = json.loads(body.decode("utf-8")).get("game") or {}
    except ValueError:
        return "no es JSON", b""
    url = g.get("sgf_url") or ""
    u = urllib.parse.urlsplit(url)
    if not g.get("has_sgf") or u.scheme != "https" or u.hostname != SGF_HOST or not u.path.startswith("/pro_games/"):
        return "sin sgf", b""
    sleep(random.uniform(1.0, 2.0))
    return get(url, "application/x-go-sgf, text/plain;q=0.9, */*;q=0.1")


def pending(path=PENDIENTES):
    """(id, game_key, ruta del SGF relativa a lists/, descripción)."""
    out = []
    if os.path.exists(path):
        for line in open(path, encoding="utf-8"):
            p = line.rstrip("\n").split("\t")
            if len(p) >= 4 and p[0] != "id" and len(p[0]) == 32 and ".." not in p[2]:
                out.append((p[0].lower(), p[1], p[2], p[3]))
    return out


def covered_ids(path=PENDIENTES, ledger=LEDGER):
    """Ids que PlayGo va a bajar (vacío si no hay permiso): kifubara_bajar no los pide. Las que PlayGo ya intentó y no
    pudo dar (404, sin SGF, no es SGF) vuelven a kifubara."""
    if not PLAYGO_SGF_PERMITIDO:
        return set()
    last = {r[1]: r[3] for r in read_ledger(ledger)}
    return {p[0] for p in pending(path) if last.get(p[0]) not in PERMANENT | {"no es SGF"}}


def read_ledger(path=LEDGER):
    """Filas del registro: (fecha y hora, id, game_key, estado)."""
    return kb.read_ledger(path)


def append_ledger(row, path=LEDGER):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    new = not os.path.exists(path)
    with open(path, "a", encoding="utf-8", newline="\n") as f:
        if new:
            f.write("cuando\tid\tgame_key\testado\n")
        f.write("\t".join(row) + "\n")


def run(lists=LISTS, ledger=LEDGER, pend=PENDIENTES, simulate=False, retry=False, max_now=DAILY_MAX, permitted=None,
        fetch=None, delay=DELAY, log=print, now=None, sleep=time.sleep, prio=None):
    permitted = PLAYGO_SGF_PERMITIDO if permitted is None else permitted
    fetch = fetch or descargar_sgf
    now = now or datetime.datetime.now
    rows = read_ledger(ledger)
    today = now().date().isoformat()
    used = sum(1 for r in rows if r[0][:10] == today)
    last = {r[1]: r[3] for r in rows}
    todo = [p for p in pending(pend)
            if not os.path.exists(os.path.join(lists, *p[2].split("/"))) and last.get(p[0]) != "ok"
            and (retry or last.get(p[0]) not in PERMANENT)]
    rank = kb.priorities() if prio is None else prio
    todo.sort(key=lambda p: rank.get(p[0], (9, "")))
    budget = max(0, min(max_now, DAILY_MAX - used))
    res = {"pendientes": len(todo), "hoy_ya": used, "bajadas": 0, "fallidas": 0, "permitido": permitted}
    if not permitted or simulate:
        why = "simulación" if permitted else "sin permiso de PlayGo todavía: no se baja nada"
        log(f"PlayGo: {len(todo)} partidas pendientes ({why}). Hoy se bajarían {min(budget, len(todo))}:")
        for gid, key, rel, desc in todo[:min(budget, len(todo), 15)]:
            log(f"  {rel}  {desc}")
        return res
    if budget == 0:
        log(f"PlayGo: tope diario alcanzado ({DAILY_MAX}); mañana más. Pendientes: {len(todo)}")
        return res
    fails = bad = 0
    try:
        for i, (gid, key, rel, desc) in enumerate(todo[:budget]):
            if i:
                sleep(random.uniform(*delay))
            stamp = now().isoformat(timespec="seconds")
            try:
                status, body = fetch(key)
            except Exception as e:
                append_ledger([stamp, gid, key, "error"], ledger)
                raise Stop(f"no se pudo pedir {key}: {kb.first_line(e)}")
            if isinstance(status, int) and (status in (403, 429) or status >= 500):
                append_ledger([stamp, gid, key, f"http {status}"], ledger)
                raise Stop(f"PlayGo respondió {status}: se para hasta otro día")
            if status != 200:
                st = f"http {status}" if isinstance(status, int) else status
                append_ledger([stamp, gid, key, st], ledger)
                res["fallidas"] += 1; fails += 1
                log(f"  {gid}: {st}, se salta")
            elif not kb.SGF.match(body or b""):
                append_ledger([stamp, gid, key, "no es SGF"], ledger)
                res["fallidas"] += 1; fails += 1; bad += 1
                log(f"  {gid}: la respuesta no es un SGF")
                if bad >= 2:
                    raise Stop("dos respuestas seguidas que no son SGF: se para")
                continue
            else:
                dst = os.path.join(lists, *rel.split("/"))
                if not os.path.exists(dst):
                    os.makedirs(os.path.dirname(dst), exist_ok=True)
                    with open(dst, "wb") as f:
                        f.write(body)
                append_ledger([stamp, gid, key, "ok"], ledger)
                res["bajadas"] += 1; fails = 0
                log(f"  ok {rel}  {desc}")
            bad = 0
            if fails >= MAX_FAILS_IN_ROW:
                raise Stop(f"{fails} fallos seguidos: se para")
    except Stop as e:
        log("Parado: " + str(e))
        res["parado"] = str(e)
    log(f"PlayGo: {res['bajadas']} bajadas, {res['fallidas']} fallidas; quedan {len(todo) - res['bajadas']}")
    return res


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--max", type=int, default=DAILY_MAX, help=f"como mucho N en esta pasada (nunca más de {DAILY_MAX} al día)")
    ap.add_argument("--simular", action="store_true", help="solo decir qué bajaría")
    ap.add_argument("--reintentar", action="store_true", help="volver a probar las que PlayGo no tenía")
    a = ap.parse_args(argv)
    r = run(simulate=a.simular, retry=a.reintentar, max_now=a.max)
    return 1 if r.get("parado") else 0


if __name__ == "__main__":
    sys.exit(main())
