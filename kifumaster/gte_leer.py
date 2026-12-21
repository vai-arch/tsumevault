#!/usr/bin/env python3
"""Lee de Go to Everyone (gotoeveryone.k2ss.info) las páginas de los torneos seguidos (docs/WORKPLAN_CATALOGO.md).

    python kifumaster/gte_leer.py               edición en curso de cada torneo de gte_torneos.txt (+1 anterior la 1.ª vez)
    python kifumaster/gte_leer.py --atras 5     la 1.ª vez, además, las 5 ediciones anteriores
    python kifumaster/gte_leer.py --solo jp/honinbo
    python kifumaster/gte_leer.py --solo kr/kl --historico   todas sus ediciones anteriores aún sin leer (una vez)

Qué lee: /api/titles/ (la lista de títulos que usa su propia portada: edición en curso y fecha de la última
actualización) y, de cada torneo seguido, /news/<país>/<código>/<edición>/: la página con sus fases, cuadros,
resultados, fechas y enlaces a los kifus. Guarda el HTML tal cual en data/gte/<país>/<código>/<edición>.html;
otro script lo interpreta. Una edición ya leída no se vuelve a pedir salvo que GtE diga que ha cambiado (solo pasa
con la edición en curso).

También lee el calendario de GtE (/json/schedules/AAAA/MM.json): el mes anterior, el actual y los tres siguientes,
en data/gte/agenda/AAAA-MM.json (kifu_build lo pasa al catálogo: próximas partidas de los torneos seguidos).

Lo que NO hace: no pide SGF ni kifus (/kifu/, /sgf/, *.sgf); eso es cosa de gte_bajar.py, con el permiso del autor
y su tope diario. Cortesía: respeta robots.txt
(con sus comodines), una petición cada 6-8 s, de una en una, User-Agent identificable. Ante 429 o 5xx espera 1, 5 y
30 min; si sigue, se para. Es una web personal: unas 40 páginas la primera vez y pocas después.
"""
import argparse, datetime, gzip, json, os, random, re, sys, time, urllib.error, urllib.request

BASE = os.environ.get("GTE_BASE", "https://gotoeveryone.k2ss.info").rstrip("/")
UA = "TsumeVault-archive/0.1 (estudio personal; +https://github.com/vai-arch/tsumevault)"
HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.environ.get("KIFU_DATA", os.path.join(HERE, "data"))
DIR = os.path.join(DATA, "gte")
STATE = os.path.join(DIR, "estado.json")
LOGS = os.path.join(DATA, "logs")
TORNEOS = os.environ.get("GTE_TORNEOS", os.path.join(HERE, "gte_torneos.txt"))
_d = os.environ.get("KIFU_DELAY")                         # solo los tests lo cambian
DELAY = (float(_d), float(_d)) if _d is not None else (6.0, 8.0)
BACKOFF = [float(x) for x in os.environ.get("KIFU_BACKOFF", "60,300,1800").split(",")]
NUNCA = re.compile(r"(^/kifu/|^/sgf/|\.sgf$)", re.I)     # kifus y SGF: nunca desde aquí


class Log:
    def __init__(self):
        os.makedirs(LOGS, exist_ok=True)
        self.f = open(os.path.join(LOGS, "gte_" + datetime.date.today().strftime("%Y%m%d") + ".log"), "a", encoding="utf-8")

    def __call__(self, msg):
        line = f"{datetime.datetime.now():%H:%M:%S} {msg}"
        print(line, flush=True)
        self.f.write(line + "\n"); self.f.flush()


def read_torneos(path=TORNEOS):
    """gte_torneos.txt → {(país, código): slug}."""
    out = {}
    for line in open(path, encoding="utf-8-sig"):
        line = line.split("#", 1)[0].strip()
        if "=" in line:
            a, b = (x.strip() for x in line.split("=", 1))
            if "/" in a and b:
                cc, code = a.split("/", 1)
                out[(cc.lower(), code)] = b
    return out


class Robots:
    """robots.txt con comodines (* y $), como los usa GtE. Solo el grupo «User-Agent: *»."""
    def __init__(self, text):
        self.rules, mine = [], False
        for raw in text.splitlines():
            line = raw.split("#", 1)[0].strip()
            if ":" not in line:
                continue
            k, v = (x.strip() for x in line.split(":", 1))
            k = k.lower()
            if k == "user-agent":
                mine = v == "*"
            elif mine and k in ("disallow", "allow") and v:
                rx = re.escape(v).replace(r"\*", ".*")
                rx = rx[:-2] + "$" if rx.endswith(r"\$") else rx
                self.rules.append((k == "allow", len(v), re.compile("^" + rx)))

    def allowed(self, path):
        hits = [(n, ok) for ok, n, rx in self.rules if rx.match(path)]
        return max(hits)[1] if hits else True


def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Encoding": "gzip", "Accept-Language": "en"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            body = r.read()
            if r.headers.get("Content-Encoding", "").lower() == "gzip":
                body = gzip.decompress(body)
            return r.status, body
    except urllib.error.HTTPError as e:
        return e.code, b""


class Fetcher:
    def __init__(self, robots, log):
        self.robots, self.log, self.last = robots, log, 0.0
        self.count = 0

    def __call__(self, path):
        if NUNCA.search(path):
            raise SystemExit(f"Petición prohibida desde gte_leer: {path}")
        if not self.robots.allowed(path):
            self.log(f"robots.txt no deja leer {path}; se salta")
            return None
        for i, wait in enumerate([0.0] + BACKOFF):
            if wait:
                self.log(f"  esperando {wait:.0f} s antes de reintentar…")
                time.sleep(wait)
            pause = self.last + random.uniform(*DELAY) - time.time()
            if pause > 0:
                time.sleep(pause)
            status, body = get(BASE + path)
            self.last = time.time(); self.count += 1
            if status == 200:
                return body
            if status == 404:
                self.log(f"  404 en {path}")
                return None
            if status != 429 and status < 500:
                raise SystemExit(f"GtE respondió {status} en {path}; se para")
            self.log(f"  GtE respondió {status} en {path}")
        raise SystemExit("GtE sigue respondiendo con error; se para hasta otro día")


def load_state():
    if os.path.exists(STATE):
        return json.load(open(STATE, encoding="utf-8"))
    return {}


def save_state(st):
    os.makedirs(DIR, exist_ok=True)
    tmp = STATE + ".tmp"
    json.dump(st, open(tmp, "w", encoding="utf-8"), ensure_ascii=False, indent=1, sort_keys=True)
    os.replace(tmp, STATE)


def page_path(cc, code, ed):
    return os.path.join(DIR, cc, code, f"{ed}.html")


AGENDA_ATRAS, AGENDA_DELANTE = 1, 3                       # meses del calendario que se leen en cada pasada


def agenda_months(today, back=AGENDA_ATRAS, ahead=AGENDA_DELANTE):
    """[(año, mes)] del mes `back` anterior al `ahead` siguiente."""
    out = []
    for k in range(-back, ahead + 1):
        m = today.year * 12 + today.month - 1 + k
        out.append((m // 12, m % 12 + 1))
    return out


def read_agenda(fetch, log, today=None):
    """Lee el calendario de GtE de los meses de agenda_months y lo guarda tal cual (si es JSON válido)."""
    today = today or datetime.date.today()
    os.makedirs(os.path.join(DIR, "agenda"), exist_ok=True)
    n = 0
    for y, m in agenda_months(today):
        body = fetch(f"/json/schedules/{y}/{m:02d}.json")
        if body is None:
            continue
        try:
            days = json.loads(body.decode("utf-8"))
            assert isinstance(days, list)
        except (ValueError, AssertionError):
            log(f"calendario {y}-{m:02d}: no es el JSON esperado; se deja el anterior")
            continue
        with open(os.path.join(DIR, "agenda", f"{y}-{m:02d}.json"), "wb") as f:
            f.write(body)
        n += sum(len(d.get("items") or []) for d in days)
    log(f"Calendario: {n} partidas anunciadas entre {agenda_months(today)[0][0]}-{agenda_months(today)[0][1]:02d} y "
        f"{agenda_months(today)[-1][0]}-{agenda_months(today)[-1][1]:02d}")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--atras", type=int, default=1, help="la primera vez, cuántas ediciones anteriores leer (por defecto 1)")
    ap.add_argument("--solo", help="solo este torneo, p. ej. jp/honinbo")
    ap.add_argument("--historico", action="store_true", help="con --solo: todas las ediciones anteriores que aún no se han leído (ligas por equipos: plantillas y campeón)")
    args = ap.parse_args(argv)
    log = Log()
    torneos = read_torneos()
    if args.solo:
        cc, _, code = args.solo.partition("/")
        torneos = {k: v for k, v in torneos.items() if k == (cc.lower(), code)}
        if not torneos:
            log(f"{args.solo} no está en gte_torneos.txt"); return 1
    status, body = get(BASE + "/robots.txt")
    robots = Robots(body.decode("utf-8", "replace") if status == 200 else "")
    fetch = Fetcher(robots, log)
    raw = fetch("/api/titles/")
    if raw is None:
        log("No se pudo leer /api/titles/"); return 1
    titles = {(t.get("countryCode", "").lower(), t.get("htmlFileName", "")): t for t in json.loads(raw.decode("utf-8"))}
    st = load_state()
    leidas = nuevas = 0
    for (cc, code), slug in sorted(torneos.items()):
        t = titles.get((cc, code))
        if not t:
            log(f"{cc}/{code} ({slug}): GtE no lo lista ahora; se salta")
            continue
        cur, mod = int(t["htmlFileHolding"]), t.get("htmlFileModified", "")
        key = f"{cc}/{code}"
        s = st.setdefault(key, {"ediciones": {}})
        prev = s.get("en_curso")
        s["slug"], s["en_curso"], s["campeon"], s["edicion_campeon"] = slug, cur, t.get("winnerName", ""), t.get("holding")
        eds = s["ediciones"]
        quiero = [cur] + ([e for e in range(cur - args.atras, cur) if e > 0] if not eds else [])
        if args.historico and args.solo:                 # una vez, a mano: lo que falte, de la más nueva a la más vieja
            quiero += [e for e in range(cur - 1, 0, -1) if str(e) not in eds and e not in quiero and not s.get("no_hay", {}).get(str(e))]
        cerrar = prev if prev and prev != cur and str(prev) in eds and not eds[str(prev)].get("cerrada") else None
        if cerrar:                                       # la que estaba en curso ha terminado: una última lectura
            quiero.append(cerrar)
        for ed in quiero:
            e = eds.get(str(ed))
            if ed != cerrar and e and os.path.exists(page_path(cc, code, ed)) and (ed != cur or e.get("modificada") == mod):
                continue
            body = fetch(f"/news/{cc}/{code}/{ed}/")
            if body is None:
                if args.historico and ed != cur:            # GtE no la tiene: no volver a pedirla
                    s.setdefault("no_hay", {})[str(ed)] = True
                    save_state(st)
                continue
            os.makedirs(os.path.dirname(page_path(cc, code, ed)), exist_ok=True)
            with open(page_path(cc, code, ed), "wb") as f:
                f.write(body)
            nuevas += e is None
            eds[str(ed)] = {"modificada": mod if ed == cur else e.get("modificada", "") if e else "",
                            "leida": datetime.datetime.now().isoformat(timespec="seconds")}
            if ed != cur:
                eds[str(ed)]["cerrada"] = True
            leidas += 1
            log(f"{key} ({slug}) edición {ed}: {len(body) // 1024} KB")
            save_state(st)
    save_state(st)
    if not args.solo:
        read_agenda(fetch, log)
    log(f"Hecho: {leidas} páginas leídas ({nuevas} ediciones nuevas), {fetch.count} peticiones en total.")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print("\nInterrumpido; lo leído queda guardado.")
        sys.exit(130)
