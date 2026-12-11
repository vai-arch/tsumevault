#!/usr/bin/env python3
"""Tests de kifumaster/kifubara_crawl.py y kifubara_cruce.py con un kifubara falso en local (sin red).
    python tests/test_kifubara.py"""
import base64, csv, http.server, importlib.util, io, os, shutil, socketserver, sqlite3, sys, tempfile, threading, contextlib, gzip

N = F = 0
def check(name, cond, extra=""):
    global N, F
    N += 1
    print(("PASS " if cond else "FAIL ") + name + ("" if cond or not extra else "  " + str(extra)[:600]))
    F += 0 if cond else 1

U = lambda c: f"{c * 8}-{c * 4}-{c * 4}-{c * 4}-{c * 12}"
HEAD = """<!DOCTYPE html><html><head><title>t</title>
<meta property="og:title" content="{b} (9p) vs {w} (8p) - {ev}, {y}">
<meta property="og:description" content="{d}. Partida de Go">
<meta name="description" content="Result: {r}. {d}. Go game">
<script type="application/ld+json">
{{"@context":"https://schema.org","@type":"Article","datePublished":"{d}",
 "author":[{{"@type":"Person","name":"{b}"}},{{"@type":"Person","name":"{w}"}}],"description":"Result: {r}. {d} {ev}"}}
</script></head><body>"""
PAGES = {
    U("a"): dict(b="Iyama Yuta", w="Ichiriki Ryo", ev="Meijin", y=2026, d="2026-10-01", r="B+R"),
    U("b"): dict(b="Shin Jinseo", w="Park Junghwan", ev="Kuksu", y=2026, d="2026-10-02", r="W+1.5"),
    U("c"): dict(b="Iyama Yuta", w="Ichiriki Ryo", ev="Meijin", y=2026, d="2026-10-03", r="W+R"),    # ganador distinto
    U("d"): dict(b="Nadie", w="Otro", ev="X", y=2026, d="2026-10-04", r="B+R"),
    U("e"): dict(b="Iyama Yuta", w="Ichiriki Ryo", ev="Meijin", y=2026, d="2026-10-05", r="B+R"),    # preliminar
}
FILL = base64.b64encode(os.urandom(450_000))
STATE = {"bytes": {}, "hits": [], "fail": {}, "robots": "User-agent: *\nCrawl-delay: 5\nDisallow: /api/\nDisallow: /games/*/sgf\nDisallow: /study\n"}

class H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self):
        STATE["hits"].append((self.path, self.headers.get("User-Agent", "")))
        if self.path == "/robots.txt":
            return self._send(200, STATE["robots"].encode())
        if self.path == "/sitemap.xml":
            base = f"http://127.0.0.1:{PORT}"
            locs = "".join(f"<url><loc>{base}/games/{u}</loc></url><url><loc>{base}/ko/games/{u}</loc></url>" for u in PAGES)
            locs += f"<url><loc>{base}/games</loc></url><url><loc>{base}/games/{U('9')}</loc></url>"
            return self._send(200, f'<?xml version="1.0"?><urlset>{locs}</urlset>'.encode())
        if self.path.startswith("/games/"):
            u = self.path.split("/")[2]
            if STATE["fail"].get(u, 0) > 0:
                STATE["fail"][u] -= 1
                return self._send(503, b"busy")
            if u not in PAGES:
                return self._send(404, b"no")
            body = HEAD.format(**PAGES[u]).encode() + b"<div>" + FILL + b"</div></body></html>"   # ~600 KB como las de verdad, sin comprimir apenas
            return self._send(200, gzip.compress(body), gz=True, track=u)
        self._send(404, b"")
    def _send(self, code, body, gz=False, track=None):
        self.send_response(code)
        if gz: self.send_header("Content-Encoding", "gzip")
        self.send_header("Content-Length", str(len(body))); self.end_headers()
        sent = 0
        try:
            for i in range(0, len(body), 4096):
                self.wfile.write(body[i:i + 4096]); sent += min(4096, len(body) - i)
        except (BrokenPipeError, ConnectionResetError):
            pass
        if track: STATE["bytes"][track] = sent

srv = socketserver.ThreadingTCPServer(("127.0.0.1", 0), H); srv.daemon_threads = True
PORT = srv.server_address[1]
threading.Thread(target=srv.serve_forever, daemon=True).start()

TMP = tempfile.mkdtemp(); DATA = os.path.join(TMP, "data"); os.makedirs(DATA)
os.environ.update(KIFU_DATA=DATA, KIFUBARA_BASE=f"http://127.0.0.1:{PORT}", KIFU_DELAY="0", KIFU_BACKOFF="0,0",
                  KIFU_GOGOD_ALIAS=os.path.join(TMP, "alias.txt"))
load = lambda n: (lambda s: (s.loader.exec_module(m := importlib.util.module_from_spec(s)), m)[1])(
    importlib.util.spec_from_file_location(n, os.path.join(os.path.dirname(__file__), "..", "kifumaster", n + ".py")))
kc = load("kifubara_crawl")
def run(mod, *a):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        rc = mod.main(list(a))
    return rc, out.getvalue()

# ── parse_head ──
p = kc.parse_head(HEAD.format(**PAGES[U("b")]).encode())
check("parse_head: negras, blancas, fecha, torneo, resultado", (p["negras"], p["blancas"], p["fecha"], p["torneo"], p["resultado"]) == ("Shin Jinseo", "Park Junghwan", "2026-10-02", "Kuksu", "W+1.5"), p)
p2 = kc.parse_head(b'<head><meta property="og:title" content="A B (9p) vs C D (1p) - Some Cup, 2025"><meta property="og:description" content="2025-03-04. x"><meta name="description" content="Resultado: B+R. 2025"></head>')
check("resultado: B+R, W+1.5, B+0.5, W+T y «W+» sin más (el punto final no cuenta)", [kc.parse_head(f'<head><meta name="description" content="Result: {r}. 2026-01-01"></head>'.encode())["resultado"] for r in ["B+R", "W+1.5", "B+0.5", "W+T", "W+"]] == ["B+R", "W+1.5", "B+0.5", "W+T", "W+"])
check("parse_head sin JSON-LD: del título y las meta", (p2["negras"], p2["blancas"], p2["fecha"], p2["torneo"], p2["resultado"]) == ("A B", "C D", "2025-03-04", "Some Cup", "B+R"), p2)

# ── lectura con límite ──
STATE["fail"][U("b")] = 1                     # un 503 que se recupera
rc, out = run(kc, "--limite", "3")
idx = os.path.join(DATA, "kifubara", "games.tsv")
rows = list(csv.DictReader(open(idx, encoding="utf-8"), delimiter="\t"))
check("lee robots.txt y sitemap; solo /games/<uuid> (sin duplicados de idioma ni listados)", rc == 0 and "sitemap: 6 partidas" in out, out)
check("--limite 3: tres partidas en el índice", len(rows) == 3 and rows[0]["uuid"] == U("a") and rows[1]["negras"] == "Shin Jinseo", rows)
check("503 → espera y reintenta", any("503" in l for l in out.splitlines()) and rows[1]["resultado"] == "W+1.5", out)
st_, body_ = kc.get(f"http://127.0.0.1:{PORT}/games/{U('a')}", head_only=True)
check("get(head_only): devuelve hasta </head>, no la página entera", st_ == 200 and b"</head>" in body_ and len(body_) < 60_000, len(body_))
check("User-Agent identificable en todas las peticiones", all(ua.startswith("TsumeVault-archive/") for _, ua in STATE["hits"]))
check("nunca pide /games/*/sgf ni /api/", not any(pth.endswith("/sgf") or pth.startswith("/api/") for pth, _ in STATE["hits"]))
# ── reanudar ──
STATE["hits"].clear()
rc, out = run(kc)
rows = list(csv.DictReader(open(idx, encoding="utf-8"), delimiter="\t"))
pages = [pth for pth, _ in STATE["hits"] if pth.startswith("/games/")]
check("reanuda: solo pide las que faltan (3 más: d, e y una 404)", len(pages) == 3 and len(rows) == 6, (pages, len(rows)))
check("la 404 queda anotada y no se vuelve a pedir", any(r["uuid"] == U("9") and r["titulo"] == "HTTP 404" for r in rows))
STATE["hits"].clear(); rc, out = run(kc)
check("tercera vez: no pide ninguna página de partida", not [pth for pth, _ in STATE["hits"] if pth.startswith("/games/")] and "por leer 0" in out, out)
# ── robots.txt que prohíbe ──
os.remove(idx); STATE["robots"] = "User-agent: *\nDisallow: /games/\n"; STATE["hits"].clear()
rc, out = run(kc)
check("si robots.txt prohíbe /games/, se para sin pedir ninguna", rc == 1 and not [pth for pth, _ in STATE["hits"] if pth.startswith("/games/")], out)
STATE["robots"] = "User-agent: *\nCrawl-delay: 5\n"
# ── 503 persistente: se para ──
os.remove(os.path.join(DATA, "kifubara", "games.tsv")) if os.path.exists(idx) else None
STATE["fail"][U("a")] = 99
rc, out = run(kc, "--limite", "1")
check("503 persistente: tras los reintentos se para (código 1) sin anotar la partida", rc == 1 and not os.path.exists(idx), out)
STATE["fail"][U("a")] = 0
rc, out = run(kc)

# ── cruce ──
con = sqlite3.connect(os.path.join(DATA, "archive.db"))
con.executescript("""
CREATE TABLE ar_tournaments (slug TEXT PRIMARY KEY, name TEXT, kind TEXT);
CREATE TABLE ar_editions (id INTEGER PRIMARY KEY, tournament_slug TEXT, slug TEXT, label TEXT, date_from TEXT, date_to TEXT);
CREATE TABLE ar_sections (id INTEGER PRIMARY KEY, event_name TEXT);
CREATE TABLE ar_players (id INTEGER PRIMARY KEY, name TEXT UNIQUE);
CREATE TABLE ar_player_aliases (alias TEXT, player_id INTEGER, script TEXT);
CREATE TABLE ar_games (id TEXT PRIMARY KEY, date TEXT, black_id INTEGER, white_id INTEGER, result TEXT, edition_id INTEGER,
  section_id INTEGER, phase TEXT, sgf_path TEXT, visible INTEGER);
INSERT INTO ar_tournaments VALUES ('meijin','Meijin','kifumaster'), ('kuksu','Kuksu','kifumaster');
INSERT INTO ar_editions VALUES (1,'meijin','52','52nd','2025-11-01','2026-10-30'), (2,'kuksu','70','70th','2026-01-01','2026-12-01');
INSERT INTO ar_sections VALUES (1,'52nd Meijin'), (2,'70th Kuksu');
INSERT INTO ar_players VALUES (1,'Iyama Yuta'),(2,'Ichiriki Ryo'),(3,'Shin Jinseo'),(4,'Park Junghwan');
""")
G = lambda c: c * 32
for gid, d, b, w, r, ed, sec, ph in [(G("1"), "2026-10-01", 1, 2, "B+R", 1, 1, ""), (G("2"), "2026-10-02", 3, 4, "W+1.5", 2, 2, ""),
        (G("3"), "2026-10-03", 1, 2, "B+R", 1, 1, ""), (G("4"), "2026-10-05", 1, 2, "B+R", 1, 1, "Preliminary B"),
        (G("5"), "2026-10-07", 1, 2, "B+R", 1, 1, "")]:
    t, e = ("meijin", "52") if ed == 1 else ("kuksu", "70")
    con.execute("INSERT INTO ar_games VALUES (?,?,?,?,?,?,?,?,?,1)", (gid, d, b, w, r, ed, sec, ph, f"{t}/{e}/{gid}.sgf"))
con.commit(); con.close()
os.makedirs(os.path.join(DATA, "lists", "kuksu", "70"))
open(os.path.join(DATA, "lists", "kuksu", "70", G("2") + ".sgf"), "w").write("(;)")          # ya la tenemos
os.makedirs(os.path.join(DATA, "lists", "meijin", "51")); open(os.path.join(DATA, "lists", "meijin", "51", "kifubara.txt"), "w").write("viejo")
kx = load("kifubara_cruce")
STATE["hits"].clear()
rc, out = run(kx)
R = list(csv.reader(open(os.path.join(DATA, "kifubara_faltan.csv"), encoding="utf-8-sig"), delimiter=";"))
check("cruce Main: solo la 1 (la 2 ya tiene SGF, la 3 ganador distinto, la 4 es preliminar, la 5 no está)", rc == 0 and len(R) == 2 and R[1][8] == G("1")
      and R[1][9].endswith(f"/games/{U('a')}") and R[1][4] == "Main", (R, out))
kt = os.path.join(DATA, "lists", "meijin", "52", "kifubara.txt")
check("kifubara.txt en la carpeta de la edición con id y enlace", os.path.exists(kt) and open(kt, encoding="utf-8").read().startswith(f"{G('1')} http://127.0.0.1:{PORT}/games/{U('a')}"))
check("los kifubara.txt viejos se quitan", not os.path.exists(os.path.join(DATA, "lists", "meijin", "51", "kifubara.txt")))
check("resumen por torneo: Meijin faltan 3 Main, 1 en kifubara", any(l.startswith("Meijin") and l.split()[-2:] == ["3", "1"] for l in out.splitlines()), out)
rc, out = run(kx, "--todas")
R = list(csv.reader(open(os.path.join(DATA, "kifubara_faltan.csv"), encoding="utf-8-sig"), delimiter=";"))
check("--todas: también la preliminar", sorted(r[8] for r in R[1:]) == sorted([G("1"), G("4")]) and any(r[4] == "Preliminary B" for r in R), R)
check("el cruce no pide nada a kifubara", STATE["hits"] == [], STATE["hits"])

srv.shutdown(); shutil.rmtree(TMP)
print(f"\n{N - F}/{N} PASS")
sys.exit(1 if F else 0)
