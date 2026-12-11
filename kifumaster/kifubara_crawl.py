#!/usr/bin/env python3
"""Índice de partidas de kifubara.app para saber cuáles de las que nos faltan están allí (docs/WORKPLAN_ARCHIVO.md, AR7).

    python kifumaster/kifubara_crawl.py                      años 2026 y siguientes (donde acaban GoGoD y Brouwer)
    python kifumaster/kifubara_crawl.py --desde 1900-01-01   todo el histórico (~2.900 páginas, ~6 h; reanudable)
    python kifumaster/kifubara_crawl.py --limite 3           solo 3 páginas (pruebas)

Qué lee: el listado público /games?view=list&time=all&era_from=AAAA&era_to=AAAA (sin time=all solo muestra los
últimos 30 días), AÑO A AÑO, del actual hacia atrás: 50 partidas por página, de la más reciente a la más antigua,
agrupadas por día. De cada fila: id, negras, blancas, fecha (el encabezado del día), torneo, ronda y resultado.
Cada año terminado queda marcado; en las pasadas siguientes solo se revisan el año actual y el anterior (hasta la
primera página sin nada nuevo). Índice en data/kifubara/games.tsv; estado en data/kifubara/estado.json.

Lo que NO hace: no abre las páginas de partida ni baja SGF; nada de /games/*/sgf ni /api/ (robots.txt lo prohíbe).
Los SGF se bajan a mano desde la web. Cortesía: respeta robots.txt (cada URL y su Crawl-delay), una petición cada
6-8 s como mínimo, de una en una, User-Agent identificable. Ante 429 o 5xx espera 1, 5 y 30 min; si sigue, se para.
Reanudable: lo leído se guarda página a página; Ctrl-C cuando quieras. kifubara la mantiene una sola persona.
"""
import argparse, datetime, gzip, html, json, os, random, re, sys, time, urllib.error, urllib.parse, urllib.request, urllib.robotparser

BASE = os.environ.get("KIFUBARA_BASE", "https://kifubara.app").rstrip("/")
UA = "TsumeVault-archive/0.3 (estudio personal; +https://github.com/vai-arch/tsumevault)"
HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.environ.get("KIFU_DATA", os.path.join(HERE, "data"))
DIR = os.path.join(DATA, "kifubara")
INDEX = os.path.join(DIR, "games.tsv")
STATE = os.path.join(DIR, "estado.json")
LOGS = os.path.join(DATA, "logs")
_d = os.environ.get("KIFU_DELAY")                         # solo los tests lo cambian
DELAY = (float(_d), float(_d)) if _d is not None else (6.0, 8.0)
BACKOFF = [float(x) for x in os.environ.get("KIFU_BACKOFF", "60,300,1800").split(",")]
DEFAULT_DESDE = "2026-01-01"                              # por año: solo cuenta el año
COLS = ["uuid", "negras", "blancas", "fecha", "torneo", "ronda", "resultado", "leida"]
DAYS = {"monday": 0, "tuesday": 1, "wednesday": 2, "thursday": 3, "friday": 4, "saturday": 5, "sunday": 6,
        "lunes": 0, "martes": 1, "miércoles": 2, "miercoles": 2, "jueves": 3, "viernes": 4, "sábado": 5, "sabado": 5, "domingo": 6}


class Log:
    def __init__(self):
        os.makedirs(LOGS, exist_ok=True)
        self.f = open(os.path.join(LOGS, "kifubara_" + datetime.date.today().strftime("%Y%m%d") + ".log"), "a", encoding="utf-8")

    def __call__(self, msg):
        line = f"{datetime.datetime.now():%H:%M:%S} {msg}"
        print(line, flush=True)
        self.f.write(line + "\n"); self.f.flush()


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


def day_date(label, today):
    """Encabezado de día → fecha ISO: '2026-11-26' tal cual; Today/Yesterday/Hoy/Ayer y días de la semana, contando
    hacia atrás desde hoy (los días de la semana solo aparecen en la última semana)."""
    t = label.strip().lower()
    if re.match(r"^\d{4}-\d{2}-\d{2}$", t):
        return t
    if t in ("today", "hoy"):
        return today.isoformat()
    if t in ("yesterday", "ayer"):
        return (today - datetime.timedelta(days=1)).isoformat()
    if t in DAYS:
        back = (today.weekday() - DAYS[t]) % 7 or 7
        return (today - datetime.timedelta(days=back)).isoformat()
    return None


def parse_list(body, today, cur=None):
    """Página del listado → (filas, url de la siguiente página o None, último día visto). Cada fila: uuid, negras,
    blancas, fecha, torneo, ronda, resultado. cur: el día con el que acabó la página anterior (si la nueva empieza
    sin encabezado, sus primeras filas son de ese día)."""
    txt = body.decode("utf-8", "replace")
    rows = []
    for m in re.finditer(r"<h2[^>]*>(.*?)</h2>|<a class=\"game-row[^\"]*\"[^>]*data-game-id=\"([0-9a-f-]{36})\"[^>]*>(.*?)</a>", txt, re.S):
        if m.group(1) is not None:
            d = day_date(re.sub(r"<[^>]+>", "", html.unescape(m.group(1))), today)
            if d:
                cur = d
            continue
        inner = m.group(3)
        names = dict(re.findall(r'gc-stone-([bw])"[^>]*></span>\s*<span class="gr-name"[^>]*title="([^"]*)"', inner))
        field = lambda cls: (lambda x: html.unescape(re.sub(r"<[^>]+>", "", x.group(1))).strip() if x else "")(
            re.search(r'<span class="' + cls + r'"[^>]*>(.*?)</span>', inner, re.S))
        res = re.search(r'<span class="kf-result num">\s*([^<]*?)\s*</span>', inner)
        rows.append({"uuid": m.group(2), "negras": html.unescape(names.get("b", "")), "blancas": html.unescape(names.get("w", "")),
                     "fecha": cur or "", "torneo": field("gr-event"), "ronda": field("gr-round"), "resultado": res.group(1) if res else ""})
    nxt = re.search(r'(?:href|hx-get)="([^"]*cursor=[^"]+)"', txt)          # en el HTML, «&» va como «&amp;»
    url = None
    if nxt:
        rel = html.unescape(nxt.group(1))
        url = urllib.parse.urljoin(BASE + "/games", rel) if rel.startswith("?") else urllib.parse.urljoin(BASE + "/", rel)
    return rows, url, cur


def read_index():
    seen = set()
    if os.path.exists(INDEX):
        for line in open(INDEX, encoding="utf-8"):
            if line.strip() and not line.startswith("uuid\t"):
                seen.add(line.split("\t", 1)[0])
    return seen


def append_rows(rows):
    new = not os.path.exists(INDEX)
    stamp = datetime.datetime.now().isoformat(timespec="seconds")
    with open(INDEX, "a", encoding="utf-8", newline="\n") as f:
        if new:
            f.write("\t".join(COLS) + "\n")
        for r in rows:
            r = dict(r, leida=stamp)
            f.write("\t".join(str(r.get(c, "")).replace("\t", " ").replace("\n", " ") for c in COLS) + "\n")


def load_state():
    st = json.load(open(STATE, encoding="utf-8")) if os.path.exists(STATE) else {}
    return st if "anos" in st else {"anos": {}}            # estado de una versión anterior (sin años): de cero


def save_state(st):
    tmp = STATE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(st, f, indent=1)
    os.replace(tmp, STATE)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--desde", default=DEFAULT_DESDE, help=f"hasta qué fecha hacia atrás (AAAA-MM-DD; por defecto {DEFAULT_DESDE})")
    ap.add_argument("--limite", type=int, default=0, help="como mucho N páginas (pruebas)")
    args = ap.parse_args(argv)
    os.makedirs(DIR, exist_ok=True)
    log = Log()
    today = datetime.date.today()

    st_, body = get(BASE + "/robots.txt")
    rp = urllib.robotparser.RobotFileParser()
    rp.parse(body.decode("utf-8", "replace").splitlines() if st_ == 200 else [])
    cd = rp.crawl_delay(UA) or 0
    lo, hi = max(DELAY[0], cd + 1 if cd else 0), max(DELAY[1], cd + 3 if cd else 0)
    if _d is not None:                                    # tests
        lo = hi = DELAY[0]

    if os.path.exists(INDEX):                             # índice de la versión del sitemap (otras columnas): apartarlo
        head = open(INDEX, encoding="utf-8").readline().rstrip("\n").split("\t")
        if head != COLS:
            old = os.path.join(DIR, "games_sitemap_viejo.tsv")
            os.replace(INDEX, old)
            if os.path.exists(STATE):
                os.remove(STATE)
            log(f"El índice era de la versión anterior (sitemap): lo dejo como {old} y empiezo de cero.")
    seen = read_index()
    state = load_state()
    pages = 0

    def fetch(url):
        nonlocal pages
        if not rp.can_fetch(UA, url):
            log(f"robots.txt no permite {url}: paro."); raise SystemExit(1)
        time.sleep(random.uniform(lo, hi))
        attempt = 0
        while True:
            try:
                status, body = get(url)
            except (urllib.error.URLError, OSError) as e:
                status, body = 599, b""
                log(f"error de red: {e}")
            if status == 429 or status >= 500:
                if attempt >= len(BACKOFF):
                    log(f"{status} repetido: paro. Vuelve a lanzarlo otro día; sigue donde lo dejó."); raise SystemExit(1)
                log(f"{status}: espero {BACKOFF[attempt]:g} s ({attempt + 1}/{len(BACKOFF)}).")
                time.sleep(BACKOFF[attempt]); attempt += 1
                continue
            if status != 200:
                log(f"{status} en {url}: paro."); raise SystemExit(1)
            pages += 1
            rows, nxt, state["ultimo_dia"] = parse_list(body, today, state.get("ultimo_dia"))
            return rows, nxt

    def take(rows):
        new = [r for r in rows if r["uuid"] not in seen]
        seen.update(r["uuid"] for r in new)
        if new:
            append_rows(new)
        return new

    def year_url(y):
        return f"{BASE}/games?view=list&time=all&era_from={y}&era_to={y}"

    try:
        desde_y = int(args.desde[:4])
        years = list(range(today.year, desde_y - 1, -1))
        log(f"Listado de kifubara, años {today.year} a {desde_y}. Ya en el índice: {len(seen)}.")
        total_new = 0
        for y in years:
            if args.limite and pages >= args.limite:
                break
            ys = state["anos"].setdefault(str(y), {"cola": None, "hecho": False})
            recent = y >= today.year - 1
            if ys["hecho"] and not recent:
                continue
            if ys["hecho"]:                                # al día: de arriba hasta la primera página sin nada nuevo
                url, mode = year_url(y), "al día"
                state["ultimo_dia"] = None
            else:                                          # recorrido completo del año (o seguirlo donde se quedó)
                url, mode = ys["cola"] or year_url(y), "completo"
                state["ultimo_dia"] = ys.get("ultimo_dia") if ys["cola"] else None
            n_year = 0
            while url and not (args.limite and pages >= args.limite):
                rows, nxt = fetch(url)
                new = take(rows)
                n_year += len(new); total_new += len(new)
                oldest = min((r["fecha"] for r in rows if r["fecha"]), default="?")
                log(f"{y} pág. {pages}: {len(rows)} partidas (hasta {oldest}), {len(new)} nuevas")
                if mode == "completo":
                    ys.update(cola=nxt, ultimo_dia=state.get("ultimo_dia"), hecho=not nxt); save_state(state)
                elif not new:
                    break
                url = nxt
            if mode == "completo" and ys["hecho"]:
                log(f"{y}: año completo ({n_year} nuevas).")
        log(f"Hecho: {pages} páginas, {total_new} partidas nuevas; índice con {len(seen)} partidas ({INDEX}).")
        return 0
    except SystemExit as e:
        return e.code or 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print("\nParado. Lo leído ya está guardado; vuelve a lanzarlo para seguir.")
        sys.exit(130)
