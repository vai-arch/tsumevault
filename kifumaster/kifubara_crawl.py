#!/usr/bin/env python3
"""Índice de partidas de kifubara.app para saber cuáles de las que nos faltan están allí (docs/WORKPLAN_ARCHIVO.md, AR7).

    python kifumaster/kifubara_crawl.py              continúa (o empieza): partidas del sitemap que aún no están en el índice
    python kifumaster/kifubara_crawl.py --limite 5   solo 5 partidas (pruebas)

Qué hace: baja robots.txt y sitemap.xml y, para cada página de partida /games/<uuid> del sitemap que aún no esté en
data/kifubara/games.tsv, lee SOLO LA CABECERA de la página (corta la conexión en </head>: cada página pesa ~500 KB y
lo que hace falta son unos KB) y apunta negras, blancas, fecha, torneo y resultado (JSON-LD + og:title).

Lo que NO hace: no baja SGF ni nada de /games/*/sgf ni /api/ (robots.txt lo prohíbe); los SGF se bajan a mano desde
la web. Cortesía: respeta robots.txt (se comprueba cada URL y su Crawl-delay), una petición cada 6-8 s como mínimo,
de una en una, User-Agent identificable. Ante 429 o 5xx espera 1, 5 y 30 min; si sigue, se para. Reanudable: cada
partida leída se añade a games.tsv en el momento; Ctrl-C cuando quieras. kifubara la mantiene una sola persona.
"""
import argparse, datetime, html, json, os, random, re, sys, time, urllib.error, urllib.request, urllib.robotparser, zlib

BASE = os.environ.get("KIFUBARA_BASE", "https://kifubara.app").rstrip("/")
UA = "TsumeVault-archive/0.3 (estudio personal; +https://github.com/vai-arch/tsumevault)"
HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.environ.get("KIFU_DATA", os.path.join(HERE, "data"))
DIR = os.path.join(DATA, "kifubara")
INDEX = os.path.join(DIR, "games.tsv")
LOGS = os.path.join(DATA, "logs")
_d = os.environ.get("KIFU_DELAY")                         # solo los tests lo cambian
DELAY = (float(_d), float(_d)) if _d is not None else (6.0, 8.0)
BACKOFF = [float(x) for x in os.environ.get("KIFU_BACKOFF", "60,300,1800").split(",")]
HEAD_MAX = 256 * 1024                                     # nunca más de esto por página, aunque no aparezca </head>
COLS = ["uuid", "negras", "blancas", "fecha", "torneo", "resultado", "titulo", "leida"]
_GAME = re.compile(re.escape(BASE) + r"/games/([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})/?$")


class Log:
    def __init__(self):
        os.makedirs(LOGS, exist_ok=True)
        self.f = open(os.path.join(LOGS, "kifubara_" + datetime.date.today().strftime("%Y%m%d") + ".log"), "a", encoding="utf-8")

    def __call__(self, msg):
        line = f"{datetime.datetime.now():%H:%M:%S} {msg}"
        print(line, flush=True)
        self.f.write(line + "\n"); self.f.flush()


def get(url, head_only=False):
    """(status, body). Con head_only lee por trozos y corta al ver </head> (o a los HEAD_MAX bytes)."""
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Encoding": "gzip", "Accept-Language": "en"})
    try:
        r = urllib.request.urlopen(req, timeout=60)
    except urllib.error.HTTPError as e:
        return e.code, b""
    with r:
        gz = r.headers.get("Content-Encoding", "").lower() == "gzip"
        dec = zlib.decompressobj(16 + zlib.MAX_WBITS) if gz else None
        out, raw = b"", 0
        while True:
            chunk = r.read(16384)
            if not chunk:
                break
            raw += len(chunk)
            out += dec.decompress(chunk) if dec else chunk
            if head_only and (b"</head>" in out or raw >= HEAD_MAX):
                break
        if dec and not head_only:
            out += dec.flush()
        return r.status, out


def parse_head(body):
    """Cabecera de una página de partida → {negras, blancas, fecha, torneo, resultado, titulo} (vacíos si faltan)."""
    txt = body.decode("utf-8", "replace")
    txt = txt[: txt.find("</head>")] if "</head>" in txt else txt
    out = dict.fromkeys(["negras", "blancas", "fecha", "torneo", "resultado", "titulo"], "")
    m = re.search(r'<meta property="og:title" content="([^"]*)"', txt)
    title = html.unescape(m.group(1)).strip() if m else ""
    out["titulo"] = title
    for block in re.findall(r'<script type="application/ld\+json">(.*?)</script>', txt, re.S):
        try:
            j = json.loads(block)
        except ValueError:
            continue
        if j.get("@type") != "Article":
            continue
        names = [a.get("name", "") for a in j.get("author", []) if isinstance(a, dict)]
        if len(names) == 2:
            out["negras"], out["blancas"] = names            # el título va «negras vs blancas»: mismo orden
        out["fecha"] = (j.get("datePublished") or "")[:10]
        r = re.search(r"\b([BW]\+(?:\d+(?:\.\d+)?|[A-Za-z]+)?)", j.get("description") or "")
        out["resultado"] = r.group(1) if r else ""
    if not out["negras"] and " vs " in title:              # sin JSON-LD: del título «A (7p) vs B (6p) - Torneo, 2026»
        a, b = title.split(" vs ", 1)
        out["negras"] = re.sub(r"\s*\([^)]*\)\s*$", "", a).strip()
        out["blancas"] = re.sub(r"\s*\([^)]*\)\s*$", "", b.split(" - ", 1)[0]).strip()
    t = re.search(r" - (.+?)(?:, \d{4})?$", title)
    out["torneo"] = t.group(1).strip() if t else ""
    if not out["resultado"]:
        r = re.search(r'<meta name="description" content="[^"]*?\b([BW]\+(?:\d+(?:\.\d+)?|[A-Za-z]+)?)', txt)
        out["resultado"] = r.group(1) if r else ""
    if not out["fecha"]:
        d = re.search(r'<meta property="og:description" content="(\d{4}-\d{2}-\d{2})', txt)
        out["fecha"] = d.group(1) if d else ""
    return out


def read_index():
    done = set()
    if os.path.exists(INDEX):
        for line in open(INDEX, encoding="utf-8"):
            if line.strip() and not line.startswith("uuid\t"):
                done.add(line.split("\t", 1)[0])
    return done


def append_row(row):
    new = not os.path.exists(INDEX)
    with open(INDEX, "a", encoding="utf-8", newline="\n") as f:
        if new:
            f.write("\t".join(COLS) + "\n")
        f.write("\t".join(str(row.get(c, "")).replace("\t", " ").replace("\n", " ") for c in COLS) + "\n")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--limite", type=int, default=0, help="como mucho N partidas (pruebas)")
    args = ap.parse_args(argv)
    os.makedirs(DIR, exist_ok=True)
    log = Log()

    st, body = get(BASE + "/robots.txt")
    rp = urllib.robotparser.RobotFileParser()
    rp.parse(body.decode("utf-8", "replace").splitlines() if st == 200 else [])
    cd = rp.crawl_delay(UA) or 0
    lo, hi = max(DELAY[0], cd + 1 if cd else 0), max(DELAY[1], cd + 3 if cd else 0)
    if _d is not None:                                    # tests
        lo = hi = DELAY[0]
    time.sleep(lo)

    st, body = get(BASE + "/sitemap.xml")
    if st != 200:
        log(f"sitemap.xml: {st}. Nada que hacer."); return 1
    with open(os.path.join(DIR, "sitemap.xml"), "wb") as f:
        f.write(body)
    locs = re.findall(r"<loc>\s*([^<\s]+)\s*</loc>", body.decode("utf-8", "replace"))
    uuids = list(dict.fromkeys(m.group(1) for m in (_GAME.match(u) for u in locs) if m))
    done = read_index()
    pending = [u for u in uuids if u not in done]
    if args.limite:
        pending = pending[: args.limite]
    log(f"sitemap: {len(uuids)} partidas; ya en el índice {len(uuids) - len([u for u in uuids if u not in done])}; "
        f"por leer {len(pending)} (pausa {lo:g}-{hi:g} s: {len(pending) * (lo + hi) / 2 / 3600:.1f} h aprox.).")

    n = 0
    for i, u in enumerate(pending):
        url = f"{BASE}/games/{u}"
        if not rp.can_fetch(UA, url):
            log(f"robots.txt no permite {url}: paro."); return 1
        time.sleep(random.uniform(lo, hi))
        attempt = 0
        while True:
            try:
                st, body = get(url, head_only=True)
            except (urllib.error.URLError, OSError) as e:
                st, body = 599, b""
                log(f"error de red en {u}: {e}")
            if st in (429,) or st >= 500:
                if attempt >= len(BACKOFF):
                    log(f"{st} repetido en {u}: paro. Vuelve a lanzarlo otro día; sigue donde lo dejó."); return 1
                log(f"{st} en {u}: espero {BACKOFF[attempt]:g} s ({attempt + 1}/{len(BACKOFF)}).")
                time.sleep(BACKOFF[attempt]); attempt += 1
                continue
            break
        row = {"uuid": u, "leida": datetime.datetime.now().isoformat(timespec="seconds")}
        if st == 200:
            row.update(parse_head(body))
        else:
            row["titulo"] = f"HTTP {st}"
        append_row(row)
        n += 1
        if n % 50 == 0 or i == len(pending) - 1:
            log(f"{n}/{len(pending)} leídas (última: {row.get('titulo', '')[:60]})")
    log(f"Hecho: {n} partidas nuevas en el índice ({INDEX}).")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print("\nParado. Lo leído ya está guardado; vuelve a lanzarlo para seguir.")
        sys.exit(130)
