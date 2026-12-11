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
CAP_PAGES = int(os.environ.get("KIFUBARA_CAP", "10"))     # el listado no da más de 10 páginas (500) por consulta
MAX_EMPTY_YEARS = 6                                       # años seguidos sin partidas → el torneo no tiene más atrás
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


def tournament_ids(log):
    """Ids de los torneos del sitemap (/tournaments/<uuid>); usa data/kifubara/sitemap.xml si ya está (pesa ~27 MB)."""
    path = os.path.join(DIR, "sitemap.xml")
    if os.path.exists(path):
        body = open(path, "rb").read()
    else:
        log("Bajo sitemap.xml (una vez) para la lista de torneos…")
        time.sleep(DELAY[0])
        st, body = get(BASE + "/sitemap.xml")
        if st != 200:
            log(f"sitemap.xml: {st}. No puedo saber los torneos: paro."); raise SystemExit(1)
        open(path, "wb").write(body)
    ids = re.findall(re.escape(BASE) + r"/tournaments/([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})</loc>",
                     body.decode("utf-8", "replace"))
    return list(dict.fromkeys(ids))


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
    ap.add_argument("--solo-torneos", action="store_true", help="no revisar lo nuevo de este año y el anterior")
    ap.add_argument("--desde", help=argparse.SUPPRESS)                    # versión anterior: ya no hace falta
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

    def list_url(tid=None, year=None):
        u = f"{BASE}/games?view=list&time=all"
        if tid:
            u += f"&tournament_id={tid}"
        if year:
            u += f"&era_from={year}&era_to={year}"
        return u

    def walk(url, label, st=None):
        """Recorre páginas desde url. Con st (estado de un torneo o de un año de un torneo): guarda tras cada página la
        cola, cuántas páginas lleva (st['pag']) y la fecha de la primera partida (st['primera']), y para al llegar al
        tope de páginas del listado. Sin st (modo «al día»): para en la primera página sin nada nuevo.
        Devuelve (filas vistas en esta llamada, tope alcanzado)."""
        n_rows, n_pages = 0, 0
        while url and not (args.limite and pages >= args.limite):
            rows, nxt = fetch(url)
            new = take(rows)
            n_rows += len(rows); n_pages += 1
            nonlocal_total[0] += len(new)
            oldest = min((r["fecha"] for r in rows if r["fecha"]), default="?")
            done = (st["pag"] + 1) if st is not None else n_pages
            log(f"{label} pág. {done}: {len(rows)} partidas (hasta {oldest}), {len(new)} nuevas")
            if st is not None:
                if st["pag"] == 0:
                    st["primera"] = next((r["fecha"] for r in rows if r["fecha"]), None)
                st.update(pag=done, cola=nxt, ultimo_dia=state.get("ultimo_dia")); save_state(state)
            elif not new:
                return n_rows, False
            if done >= CAP_PAGES:
                return n_rows, True                       # el listado no da más de CAP_PAGES páginas por consulta
            url = nxt
        return n_rows, False

    nonlocal_total = [0]
    try:
        torneos = tournament_ids(log)
        st_t = state.setdefault("torneos", {})
        hechos = sum(1 for t in torneos if st_t.get(t, {}).get("hecho"))
        log(f"Kifubara: {len(torneos)} torneos ({hechos} ya completos). Ya en el índice: {len(seen)} partidas.")
        # 1) al día: lo nuevo de este año y el anterior (de arriba hasta la primera página sin nada nuevo)
        if not args.solo_torneos:
            for y in (today.year, today.year - 1):
                state["ultimo_dia"] = None
                walk(list_url(year=y), f"al día {y}")
        # 2) torneo a torneo; el que llega al tope de páginas, por años (del más reciente hacia atrás)
        for tid in torneos:
            if args.limite and pages >= args.limite:
                break
            t = st_t.setdefault(tid, {"hecho": False, "cola": None, "por_anos": False, "ano": None, "vacios": 0, "pag": 0})
            if t["hecho"]:
                continue
            if not t["por_anos"]:
                if not t["cola"]:
                    t.update(pag=0, primera=None)
                state["ultimo_dia"] = t.get("ultimo_dia") if t["cola"] else None
                n, capped = walk(t["cola"] or list_url(tid), f"torneo {tid[:8]}", t)
                if capped:
                    t.update(por_anos=True, ano=int((t.get("primera") or str(today.year))[:4]), cola=None, pag=0, vacios=0)
                    save_state(state)
                    log(f"torneo {tid[:8]}: llega al tope de {CAP_PAGES * 50}: sigo año a año desde {t['ano']}")
                elif t["cola"]:
                    break                                  # --limite a mitad de torneo
                else:
                    t["hecho"] = True; save_state(state)
                    continue
            while t["ano"] >= 1900 and t["vacios"] < MAX_EMPTY_YEARS and not (args.limite and pages >= args.limite):
                y = t["ano"]
                if not t["cola"]:
                    t.update(pag=0, n_ano=0)
                state["ultimo_dia"] = t.get("ultimo_dia") if t["cola"] else None
                n, capped = walk(t["cola"] or list_url(tid, y), f"torneo {tid[:8]} {y}", t)
                t["n_ano"] = t.get("n_ano", 0) + n; save_state(state)
                if capped:
                    log(f"AVISO torneo {tid[:8]} {y}: más de {CAP_PAGES * 50} partidas en un año; faltarán las más antiguas de ese año.")
                elif t["cola"]:
                    break                                  # --limite a mitad de año
                t.update(vacios=0 if t["n_ano"] else t["vacios"] + 1, ano=y - 1, cola=None, pag=0, n_ano=0); save_state(state)
            if t["ano"] < 1900 or t["vacios"] >= MAX_EMPTY_YEARS:
                t["hecho"] = True; save_state(state)
            elif args.limite and pages >= args.limite:
                break
        log(f"Hecho: {pages} páginas, {nonlocal_total[0]} partidas nuevas; índice con {len(seen)} partidas ({INDEX}). "
            f"Torneos completos: {sum(1 for t in torneos if st_t.get(t, {}).get('hecho'))}/{len(torneos)}.")
        return 0
    except SystemExit as e:
        return e.code if isinstance(e.code, int) and e.code else 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print("\nParado. Lo leído ya está guardado; vuelve a lanzarlo para seguir.")
        sys.exit(130)
