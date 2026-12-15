#!/usr/bin/env python3
"""Baja de Go to Everyone los SGF que faltan (los gte.txt que escribe kifu_build). docs/WORKPLAN_CATALOGO.md.

    python kifumaster/gte_bajar.py              baja lo pendiente (como mucho DAILY_MAX al día)
    python kifumaster/gte_bajar.py --simular    solo dice qué bajaría y en qué orden

PERMISO: el robots.txt de GtE prohíbe /kifu/ y /sgf/ a los robots; su autor autorizó a Victor (15-dic-2026) a bajar
hasta 100 partidas al día. Solo este script pide /kifu/, y solo dentro de ese tope (contando también las fallidas),
de una en una y con pausas. Si el permiso se retirase: GTE_SGF_PERMITIDO = False y solo enseña lo pendiente.

Qué entra (lo decide kifu_build/catalogo.write_gte_lists): partidas con kifu en GtE, sin SGF, que kifubara no va a
dar. Orden: torneos seguidos con nivel importante, luego seguidos preliminares, luego el resto; lo más reciente
antes. Registro en data/gte/descargas.tsv (cuándo, id, kifu, estado): cuenta para el tope diario y para no volver a
pedir lo que GtE no tiene (404/410; --reintentar las vuelve a probar). Nunca sobrescribe un SGF. Se para ante
403/429/5xx, una respuesta que no es SGF dos veces seguidas o 3 fallos seguidos.
"""
import argparse, datetime, os, random, re, sys, time, urllib.error, urllib.parse, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import kifubara_bajar as kb                                  # noqa: E402  (prioridades y comprobación de SGF)

DATA = os.environ.get("KIFU_DATA", os.path.join(HERE, "data"))
LISTS = os.path.join(DATA, "lists")
LEDGER = os.path.join(DATA, "gte", "descargas.tsv")
BASE = os.environ.get("GTE_BASE", "https://gotoeveryone.k2ss.info").rstrip("/")
UA = "TsumeVault-archive/0.1 (estudio personal; +https://github.com/vai-arch/tsumevault)"

GTE_SGF_PERMITIDO = True           # permiso del autor de GtE, 15-dic-2026: hasta 100 partidas al día
DAILY_MAX = 100                    # el tope acordado; cuentan todas las peticiones del día, también las fallidas
DELAY = (15.0, 30.0)               # segundos entre peticiones (igual que con kifubara)
TIMEOUT = 30
MAX_FAILS_IN_ROW = 3
PERMANENT = {"http 404", "http 410"}
LINE = re.compile(r"^([0-9a-f]{32})\s+([a-z]{2}/\S+)\s*(.*)$", re.I)


class Stop(Exception):
    pass


def descargar_sgf(kifu):
    """(estado HTTP, bytes) del SGF del kifu «<país>/<id>» de GtE: el enlace «/kifu/<país>/<id>» de sus páginas
    (type="application/x-go-sgf"), con nuestro User-Agent identificable. Un error de red se deja subir (run se para)."""
    url = f"{BASE}/kifu/{urllib.parse.quote(kifu, safe='/')}"
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/x-go-sgf, text/plain;q=0.9, */*;q=0.1"})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
            return r.status, r.read(2_000_000)
    except urllib.error.HTTPError as e:
        return e.code, b""


def pending(lists=LISTS):
    """(carpeta, id, kifu, descripción) de cada línea de los gte.txt."""
    out = []
    for d, dirs, files in os.walk(lists):
        dirs.sort()
        if "gte.txt" not in files:
            continue
        for line in open(os.path.join(d, "gte.txt"), encoding="utf-8"):
            m = LINE.match(line.strip())
            if m:
                out.append((d, m.group(1).lower(), m.group(2), m.group(3).strip()))
    return out


def read_ledger(path=LEDGER):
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
            f.write("cuando\tid\tkifu\testado\n")
        f.write("\t".join(row) + "\n")


def run(lists=LISTS, ledger=LEDGER, simulate=False, retry=False, max_now=DAILY_MAX, permitted=None, fetch=None,
        delay=DELAY, log=print, now=None, sleep=time.sleep, prio=None):
    permitted = GTE_SGF_PERMITIDO if permitted is None else permitted
    fetch = fetch or descargar_sgf
    now = now or datetime.datetime.now
    rows = read_ledger(ledger)
    today = now().date().isoformat()
    used = sum(1 for r in rows if r[0][:10] == today)
    last = {}
    for r in rows:
        last[r[1]] = r[3]
    todo = [p for p in pending(lists)
            if not os.path.exists(os.path.join(p[0], p[1] + ".sgf")) and (retry or last.get(p[1]) not in PERMANENT)]
    rank = kb.priorities() if prio is None else prio
    todo.sort(key=lambda p: rank.get(p[1], (9, "")))
    budget = max(0, min(max_now, DAILY_MAX - used))
    res = {"pendientes": len(todo), "hoy_ya": used, "bajadas": 0, "fallidas": 0, "permitido": permitted}
    if not permitted or simulate:
        why = "simulación" if permitted else "sin permiso de GtE: no se baja nada"
        log(f"GtE: {len(todo)} partidas pendientes ({why}). Hoy se bajarían {min(budget, len(todo))}:")
        for d, gid, kifu, desc in todo[:min(budget, len(todo), 15)]:
            log(f"  {os.path.relpath(d, lists)}  {kifu}  {desc}")
        return res
    if budget == 0:
        log(f"GtE: tope diario alcanzado ({DAILY_MAX}); mañana más. Pendientes: {len(todo)}")
        return res
    fails = 0
    try:
        for i, (d, gid, kifu, desc) in enumerate(todo[:budget]):
            if i:
                sleep(random.uniform(*delay))
            stamp = now().isoformat(timespec="seconds")
            try:
                status, body = fetch(kifu)
            except Exception as e:
                append_ledger([stamp, gid, kifu, "error"], ledger)
                raise Stop(f"no se pudo pedir {kifu}: {kb.first_line(e)}")
            if status in (403, 429) or status >= 500:
                append_ledger([stamp, gid, kifu, f"http {status}"], ledger)
                raise Stop(f"GtE respondió {status}: se para hasta otro día")
            if status != 200:
                append_ledger([stamp, gid, kifu, f"http {status}"], ledger)
                res["fallidas"] += 1; fails += 1
                log(f"  {gid}: HTTP {status}, se salta")
            elif not kb.SGF.match(body or b""):
                append_ledger([stamp, gid, kifu, "no es SGF"], ledger)
                res["fallidas"] += 1; fails += 1
                log(f"  {gid}: la respuesta no es un SGF")
            else:
                dst = os.path.join(d, gid + ".sgf")
                if not os.path.exists(dst):
                    with open(dst, "wb") as f:
                        f.write(body)
                append_ledger([stamp, gid, kifu, "ok"], ledger)
                res["bajadas"] += 1; fails = 0
                log(f"  ok {os.path.relpath(dst, lists)}  {desc}")
            if fails >= MAX_FAILS_IN_ROW:
                raise Stop(f"{fails} fallos seguidos: se para")
    except Stop as e:
        log("Parado: " + str(e))
        res["parado"] = str(e)
    log(f"GtE: {res['bajadas']} bajadas, {res['fallidas']} fallidas; quedan {len(todo) - res['bajadas']}")
    return res


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--max", type=int, default=DAILY_MAX, help=f"como mucho N en esta pasada (nunca más de {DAILY_MAX} al día)")
    ap.add_argument("--simular", action="store_true", help="solo decir qué bajaría")
    ap.add_argument("--reintentar", action="store_true", help="volver a probar las que GtE no tenía")
    a = ap.parse_args(argv)
    r = run(simulate=a.simular, retry=a.reintentar, max_now=a.max)
    return 1 if r.get("parado") else 0


if __name__ == "__main__":
    sys.exit(main())
