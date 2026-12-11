#!/usr/bin/env python3
"""Tests de kifumaster/kifubara_crawl.py (listado /games) y kifubara_cruce.py con un kifubara falso en local (sin red).
    python tests/test_kifubara.py"""
import csv, datetime, http.server, importlib.util, io, json, os, shutil, socketserver, sqlite3, sys, tempfile, threading, contextlib, gzip

N = F = 0
def check(name, cond, extra=""):
    global N, F
    N += 1
    print(("PASS " if cond else "FAIL ") + name + ("" if cond or not extra else "  " + str(extra)[:700]))
    F += 0 if cond else 1

TODAY = datetime.date.today()
iso = lambda d: d.isoformat()
U = lambda i: f"{i:08x}-0000-4000-8000-{i:012x}"
# partidas del kifubara falso, de la más reciente a la más antigua: (id, fecha, negras, blancas, torneo, ronda, resultado)
TM, TK, TG, TL = "aaaaaaaa-0000-4000-8000-00000000000a", "bbbbbbbb-0000-4000-8000-00000000000b", "cccccccc-0000-4000-8000-00000000000c", "dddddddd-0000-4000-8000-00000000000d"
GAMES = [
    (1, iso(TODAY), "An Kuk-hyeon", "Kang Dongyun", "2026 Go League", "League", "W+R", TL),
    (2, iso(TODAY - datetime.timedelta(days=1)), "Ding Hao", "Tang Weixing", "Chunlan Cup", "Semifinal", "B+R", TL),
    (3, "2026-10-07", "Iyama Yuta", "Ichiriki Ryo", "Meijin", "Main", "B+R", TM),          # página 2 empieza a mitad de este día
    (4, "2026-10-07", "Shibano Toramaru", "Iyama Yuta", "Meijin", "Main", "W+R", TM),
    (5, "2026-10-05", "Iyama Yuta", "Ichiriki Ryo", "Meijin", "Preliminary B", "B+R", TM),
    (6, "2026-10-03", "Iyama Yuta", "Ichiriki Ryo", "Meijin", "Main", "W+R", TM),          # ganador distinto al de kifumaster
    (7, "2026-10-02", "Shin Jinseo", "Park Junghwan", "Kuksu", "Final", "W+1.5", TK),
    (8, "2026-10-01", "Iyama Yuta", "Ichiriki Ryo", "Meijin", "Main", "B+R", TM),
] + [(100 + k, d, "Cho U", "Kono Rin", "Gosei", "Main", "B+R", TG) for k, d in enumerate(
    ["2025-12-30", "2025-11-01", "2025-10-01", "2025-06-01",                               # 2025: 4 partidas
     "2024-12-01", "2024-11-01", "2024-10-01", "2024-09-01", "2024-08-01", "2024-07-01", "2024-06-01", "2024-05-01",   # 2024: 8 (> tope de 6)
     "2016-01-01"])]                                                                       # hueco de 7 años: no se llega
PER_PAGE = 3
STATE = {"hits": [], "fail": 0, "robots": "User-agent: *\nCrawl-delay: 5\nDisallow: /api/\nDisallow: /games/*/sgf\nDisallow: /study\nAllow: /study/explore\n"}

def label(d):
    if d == iso(TODAY): return "Today"
    if d == iso(TODAY - datetime.timedelta(days=1)): return "Yesterday"
    return d

CAP = 2      # como el de verdad (10), pero con páginas de 3: como mucho 6 partidas por consulta

def row(g):
    i, d, b, w, ev, ro, res = g[:7]
    return (f'<a class="game-row gr-int-1" data-game-id="{U(i)}" href="/games/{U(i)}" aria-label="View game">\n'
            f'<span class="gc-stone gc-stone-b" aria-hidden="true"></span>\n<span class="gr-name" title="{b}">{b}</span>\n'
            f'<span class="gc-stone gc-stone-w" aria-hidden="true"></span>\n<span class="gr-name" title="{w}">{w}</span>\n'
            f'<span class="gr-event-cell"><span class="gr-event">{ev}</span>\n<span class="gr-round">{ro}</span></span>\n'
            f'<span class="gr-tags-cell"><span class="tag"><span class="tag-label">Paliza</span></span></span>\n'
            f'<span class="gr-result"><span class="kf-result num">{res}</span></span>\n'
            f'<span class="gr-moves num"><span class="kf-result">188 moves</span></span></a>')

def page(games_list, page_no, extra=""):
    """Como el de verdad: encabezado <h2> al cambiar de día; si la página empieza con el mismo día que acabó la
    anterior, no lo repite."""
    start = (page_no - 1) * PER_PAGE
    chunk = games_list[start:start + PER_PAGE]
    out = ['<html><head><title>x</title></head><body><h2 class="gl-spotlight-event">16th Chunlan Cup semifinal</h2>']
    prev = games_list[start - 1][1] if start else None
    for g in chunk:
        if g[1] != prev:
            out.append(f"<h2>{label(g[1])}</h2>")
        prev = g[1]
        out.append(row(g))
    if start + PER_PAGE < len(games_list) and page_no < CAP:
        out.append(f'<a class="load-more" href="?view=list{extra}&amp;page={page_no + 1}&amp;cursor={U(chunk[-1][0])}">Load more</a>')
    out.append('<h2 class="auth-prompt-title">Sign in to Kifubara</h2></body></html>')
    return "\n".join(out).encode()

class H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self):
        STATE["hits"].append((self.path, self.headers.get("User-Agent", "")))
        if self.path == "/robots.txt":
            return self._send(200, STATE["robots"].encode())
        if self.path == "/sitemap.xml":
            STATE["sitemaps"] = STATE.get("sitemaps", 0) + 1
            b = f"http://127.0.0.1:{PORT}"
            locs = "".join(f"<url><loc>{b}/tournaments/{t}</loc></url><url><loc>{b}/ko/tournaments/{t}</loc></url>" for t in (TL, TM, TK, TG))
            return self._send(200, f'<?xml version="1.0"?><urlset><url><loc>{b}/games/{U(1)}</loc></url>{locs}</urlset>'.encode())
        if self.path.startswith("/games?"):
            if STATE["fail"] > 0:
                STATE["fail"] -= 1
                return self._send(503, b"busy")
            q = dict(x.split("=", 1) for x in self.path.split("?", 1)[1].split("&"))
            if q.get("time") != "all":                    # como el de verdad: sin time=all, solo los últimos 30 días
                lst, extra = [g for g in GAMES if g[1] >= iso(TODAY - datetime.timedelta(days=30))], ""
            else:
                lst, extra = GAMES, "&amp;time=all"
                if q.get("tournament_id"):
                    lst = [g for g in lst if g[7] == q["tournament_id"]]
                    extra += f"&amp;tournament_id={q['tournament_id']}"
                if q.get("era_from"):
                    lst = [g for g in lst if q["era_from"] <= g[1][:4] <= q.get("era_to", "9999")]
                    extra += f"&amp;era_from={q['era_from']}&amp;era_to={q.get('era_to', '')}"
            return self._send(200, gzip.compress(page(lst, int(q.get("page", 1)), extra)), gz=True)
        self._send(404, b"")
    def _send(self, code, body, gz=False):
        self.send_response(code)
        if gz: self.send_header("Content-Encoding", "gzip")
        self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)

srv = socketserver.ThreadingTCPServer(("127.0.0.1", 0), H); srv.daemon_threads = True
PORT = srv.server_address[1]
threading.Thread(target=srv.serve_forever, daemon=True).start()

TMP = tempfile.mkdtemp(); DATA = os.path.join(TMP, "data"); os.makedirs(DATA)
os.environ.update(KIFU_DATA=DATA, KIFUBARA_BASE=f"http://127.0.0.1:{PORT}", KIFU_DELAY="0", KIFU_BACKOFF="0,0", KIFUBARA_CAP=str(CAP),
                  KIFU_GOGOD_ALIAS=os.path.join(TMP, "alias.txt"))
def load(n):
    s = importlib.util.spec_from_file_location(n, os.path.join(os.path.dirname(__file__), "..", "kifumaster", n + ".py"))
    m = importlib.util.module_from_spec(s); s.loader.exec_module(m); return m
kc = load("kifubara_crawl")
def run(mod, *a):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        rc = mod.main(list(a))
    return rc, out.getvalue()
IDX = os.path.join(DATA, "kifubara", "games.tsv")
index = lambda: list(csv.DictReader(open(IDX, encoding="utf-8"), delimiter="\t")) if os.path.exists(IDX) else []
game_pages = lambda: [p for p, _ in STATE["hits"] if p.startswith("/games")]

# ── funciones puras ──
t = datetime.date(2026, 12, 11)    # viernes
check("day_date: ISO, Today/Yesterday, Hoy/Ayer y días de la semana hacia atrás", [kc.day_date(x, t) for x in
      ["2026-11-26", "Today", "Yesterday", "hoy", "Ayer", "Wednesday", "Friday", "lunes", "Sign in to Kifubara"]] ==
      ["2026-11-26", "2026-12-11", "2026-12-10", "2026-12-11", "2026-12-10", "2026-12-09", "2026-12-04", "2026-12-07", None])
rows, nxt, last = kc.parse_list(page(GAMES, 1), TODAY)
check("parse_list: filas con id, colores, torneo, ronda, resultado y fecha del encabezado", rows[0] == {"uuid": U(1), "negras": "An Kuk-hyeon",
      "blancas": "Kang Dongyun", "fecha": iso(TODAY), "torneo": "2026 Go League", "ronda": "League", "resultado": "W+R"} and rows[2]["fecha"] == "2026-10-07", rows)
check("parse_list: siguiente página relativa a /games, y el último día", nxt == f"http://127.0.0.1:{PORT}/games?view=list&page=2&cursor={U(3)}" and last == "2026-10-07", (nxt, last))
rows2, _, _ = kc.parse_list(page(GAMES, 2), TODAY, "2026-10-07")
rows2b, _, _ = kc.parse_list(page(GAMES, 2), TODAY)
check("página que empieza a mitad de un día: hereda la fecha de la anterior (sin ella, vacía)", rows2[0]["fecha"] == "2026-10-07" and rows2b[0]["fecha"] == "", (rows2[0], rows2b[0]))

# ── índice de la versión anterior (sitemap): se aparta ──
os.makedirs(os.path.join(DATA, "kifubara"))
open(IDX, "w", encoding="utf-8").write("uuid\tnegras\tblancas\tfecha\ttorneo\tresultado\ttitulo\tleida\nx\ta\tb\t2026-01-01\tt\tB+R\ttit\t2026\n")
# ── primera vez, interrumpida con --limite ──
rc, out = run(kc, "--limite", "6")
st = json.load(open(os.path.join(DATA, "kifubara", "estado.json")))
check("baja el sitemap una vez para la lista de torneos (4, sin repetir los de idioma)", STATE.get("sitemaps") == 1 and "4 torneos" in out, out)
check("el índice viejo (sitemap) se aparta y se empieza de cero", os.path.exists(os.path.join(DATA, "kifubara", "games_sitemap_viejo.tsv"))
      and not any(r["uuid"] == "x" for r in index()), out)
check("primero «al día» (este año y el anterior, con time=all) y luego torneo a torneo; se para en el límite",
      game_pages()[0].endswith(f"era_from={TODAY.year}&era_to={TODAY.year}") and "time=all" in game_pages()[0] and any("tournament_id=" in p for p in game_pages()) and len(game_pages()) == 6 and not all(json.load(open(os.path.join(DATA, "kifubara", "estado.json")))["torneos"].get(t, {}).get("hecho") for t in (TL, TM)), game_pages())
# ── reanudar y terminar ──
STATE["hits"].clear()
rc, out = run(kc)
ids = [r["uuid"] for r in index()]
st = json.load(open(os.path.join(DATA, "kifubara", "estado.json")))
check("termina todos los torneos; sin duplicados", rc == 0 and len(ids) == len(set(ids)) and all(st["torneos"][t]["hecho"] for t in (TL, TM, TK, TG)), (out[-900:], st))
check("torneo pequeño: completo de una vez (todas las del Meijin)", all(any(r["uuid"] == U(i) for r in index()) for i in (3, 4, 5, 6, 8)))
check("torneo que llega al tope: sigue año a año desde su año más reciente (2025, 2024…)", st["torneos"][TG]["por_anos"]
      and any(f"tournament_id={TG}&era_from=2025" in p for p in game_pages()) and any(f"tournament_id={TG}&era_from=2024" in p for p in game_pages()), game_pages())
check("año con más partidas que el tope: avisa y trae las que da (6 de 8 de 2024)", "AVISO" in out and sum(r["fecha"].startswith("2024") for r in index()) == 6, out[-1200:])
check("para tras 6 años seguidos vacíos (2023…2018): no llega a 2016", not any(r["fecha"].startswith("2016") for r in index())
      and not any(f"tournament_id={TG}&era_from=2017" in p for p in game_pages()), [p for p in game_pages() if TG in p])
check("ninguna fila sin fecha", all(r["fecha"] for r in index()), [r for r in index() if not r["fecha"]])
# ── otra vez: al día y nada más ──
STATE["hits"].clear(); rc, out = run(kc)
check("otra vez: solo la primera página de este año y del anterior; ningún torneo", rc == 0 and len(game_pages()) == 2 and not any("tournament_id" in p for p in game_pages()), game_pages())
GAMES.insert(0, (13, iso(TODAY), "Ding Hao", "Gu Zihao", "Chunlan Cup", "Final", "B+R", TL))
STATE["hits"].clear(); rc, out = run(kc)
check("partidas nuevas arriba: entran por «al día»", any(r["uuid"] == U(13) for r in index()), (game_pages(), out))
GAMES.pop(0)
check("la lista de torneos sale del sitemap guardado: no se vuelve a pedir", STATE.get("sitemaps") == 1)
# ── cortesía ──
check("User-Agent identificable en todas las peticiones; nunca /sgf, /api ni páginas de partida", all(ua.startswith("TsumeVault-archive/") for _, ua in STATE["hits"])
      and not any(p.endswith("/sgf") or p.startswith("/api/") or p.startswith("/games/") for p, _ in STATE["hits"]))
# ── robots.txt que prohíbe ──
shutil.rmtree(os.path.join(DATA, "kifubara")); STATE["robots"] = "User-agent: *\nDisallow: /games\n"; STATE["hits"].clear()
rc, out = run(kc)
check("si robots.txt prohíbe /games, se para sin pedir ninguna página", rc == 1 and not game_pages(), out)
STATE["robots"] = "User-agent: *\nCrawl-delay: 5\n"
# ── 503 ──
STATE["fail"] = 1; rc, out = run(kc, "--limite", "1")
check("503 → espera y reintenta", rc == 0 and "503" in out and len(index()) == 3, out)
STATE["fail"] = 99; rc, out = run(kc)
check("503 persistente: se para (código 1) y conserva lo leído", rc == 1 and len(index()) == 3, out)
STATE["fail"] = 0; rc, out = run(kc)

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
        (G("5"), "2026-10-12", 1, 2, "B+R", 1, 1, "")]:
    t_, e = ("meijin", "52") if ed == 1 else ("kuksu", "70")
    con.execute("INSERT INTO ar_games VALUES (?,?,?,?,?,?,?,?,?,1)", (gid, d, b, w, r, ed, sec, ph, f"{t_}/{e}/{gid}.sgf"))
con.commit(); con.close()
os.makedirs(os.path.join(DATA, "lists", "kuksu", "70"))
open(os.path.join(DATA, "lists", "kuksu", "70", G("2") + ".sgf"), "w").write("(;)")          # ya la tenemos
os.makedirs(os.path.join(DATA, "lists", "meijin", "51")); open(os.path.join(DATA, "lists", "meijin", "51", "kifubara.txt"), "w").write("viejo")
kx = load("kifubara_cruce")
STATE["hits"].clear()
rc, out = run(kx)
R = list(csv.reader(open(os.path.join(DATA, "kifubara_faltan.csv"), encoding="utf-8-sig"), delimiter=";"))
check("cruce Main: solo la 1 (la 2 ya tiene SGF, la 3 ganador distinto, la 4 es preliminar, la 5 no está)", rc == 0 and len(R) == 2 and R[1][8] == G("1")
      and R[1][9].endswith(f"/games/{U(8)}") and R[1][4] == "Main", (R, out))
kt = os.path.join(DATA, "lists", "meijin", "52", "kifubara.txt")
check("kifubara.txt en la carpeta de la edición con id y enlace", os.path.exists(kt) and open(kt, encoding="utf-8").read().startswith(f"{G('1')} http://127.0.0.1:{PORT}/games/{U(8)}"))
check("los kifubara.txt viejos se quitan", not os.path.exists(os.path.join(DATA, "lists", "meijin", "51", "kifubara.txt")))
check("resumen por torneo: Meijin faltan 3 Main, 1 en kifubara", any(l.startswith("Meijin") and l.split()[-2:] == ["3", "1"] for l in out.splitlines()), out)
rc, out = run(kx, "--todas")
R = list(csv.reader(open(os.path.join(DATA, "kifubara_faltan.csv"), encoding="utf-8-sig"), delimiter=";"))
check("--todas: también la preliminar (la del 7 no le quita la del 5: primero las fechas exactas)", sorted(r[8] for r in R[1:]) == sorted([G("1"), G("4")]) and any(r[4] == "Preliminary B" for r in R), R)
check("el cruce no pide nada a kifubara", STATE["hits"] == [], STATE["hits"])

srv.shutdown(); shutil.rmtree(TMP)
print(f"\n{N - F}/{N} PASS")
sys.exit(1 if F else 0)
