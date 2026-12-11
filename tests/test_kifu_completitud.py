#!/usr/bin/env python3
"""Tests de kifumaster/kifu_completitud.py: completitud por torneo, edición, sección y fase.
    python tests/test_kifu_completitud.py"""
import csv, importlib.util, io, os, shutil, sqlite3, sys, tempfile, contextlib

N = F = 0
def check(name, cond, extra=""):
    global N, F
    N += 1
    print(("PASS " if cond else "FAIL ") + name + ("" if cond or not extra else "  " + str(extra)))
    F += 0 if cond else 1

TMP = tempfile.mkdtemp(); DATA = os.path.join(TMP, "data"); os.makedirs(DATA)
os.environ["KIFU_DATA"] = DATA
spec = importlib.util.spec_from_file_location("kc", os.path.join(os.path.dirname(__file__), "..", "kifumaster", "kifu_completitud.py"))
kc = importlib.util.module_from_spec(spec); spec.loader.exec_module(kc)

check("pct con coma decimal y vacío sin partidas", kc.pct(1, 3) == "33,3" and kc.pct(0, 0) == "" and kc.pct(2, 2) == "100,0")
check("año: el de la fecha final; si no, la inicial", kc.year_of("2025-11-06", "2026-09-17") == "2026" and kc.year_of("2024-01-01", "") == "2024" and kc.year_of(None, None) == "")

con = sqlite3.connect(os.path.join(DATA, "archive.db"))
con.executescript("""
CREATE TABLE ar_tournaments (slug TEXT PRIMARY KEY, name TEXT, country TEXT, kind TEXT);
CREATE TABLE ar_editions (id INTEGER PRIMARY KEY, tournament_slug TEXT, slug TEXT, label TEXT, date_from TEXT, date_to TEXT, ord INTEGER);
CREATE TABLE ar_sections (id INTEGER PRIMARY KEY, edition_id INTEGER, event_name TEXT, ord INTEGER);
CREATE TABLE ar_games (id TEXT PRIMARY KEY, edition_id INTEGER, section_id INTEGER, phase TEXT, has_sgf INTEGER, sgf_path TEXT, visible INTEGER);
INSERT INTO ar_tournaments VALUES ('meijin','Meijin','japan','kifumaster'), ('kisei','Kisei','japan','kifumaster'), ('otros-x','X','other','otros');
INSERT INTO ar_editions VALUES (1,'meijin','52','52nd','2025-11-06','2026-09-17',0), (2,'meijin','51','51st','2024-11-01','2025-09-01',1),
  (3,'kisei','50','50th','2025-01-01','2025-12-01',0), (4,'otros-x','1','1st','2020-01-01','2020-02-01',0);
INSERT INTO ar_sections VALUES (10,1,'52nd Meijin',0), (11,1,'52nd Meijin League',1), (20,2,'51st Meijin',0), (30,3,'50th Kisei',0), (40,4,'X',0);
""")
rows = [("a1", 1, 10, "", 1), ("a2", 1, 10, "", 1), ("a3", 1, 10, "Preliminary B", 0), ("a4", 1, 11, "", 0),
        ("b1", 2, 20, "", 1), ("c1", 3, 30, "", 0), ("c2", 3, 30, "", 0), ("x1", 4, 40, "", 1)]
for gid, ed, sec, ph, sgf in rows:
    t, e = {1: ("meijin", "52"), 2: ("meijin", "51"), 3: ("kisei", "50"), 4: ("otros-x", "1")}[ed]
    vis = 0 if ed == 4 else 1
    path = f"{t}/{e}/{gid}.sgf" if vis else None
    con.execute("INSERT INTO ar_games VALUES (?,?,?,?,?,?,?)", (gid, ed, sec, ph, 1 if gid == "c2" else 0, path, vis))   # has_sgf de la base: se ignora
    if sgf and path:
        p = os.path.join(DATA, "lists", *path.split("/")); os.makedirs(os.path.dirname(p), exist_ok=True); open(p, "w").write("(;)")
con.commit(); con.close()

out = io.StringIO()
with contextlib.redirect_stdout(out):
    rc = kc.main([])
txt = out.getvalue()
with open(os.path.join(DATA, "completitud.csv"), encoding="utf-8-sig") as f:
    R = list(csv.reader(f, delimiter=";"))
check("CSV para Excel en español: cabecera con ';' y BOM", rc == 0 and R[0][:4] == ["nivel", "torneo", "país", "edición"] and open(os.path.join(DATA, "completitud.csv"), "rb").read(3) == b"\xef\xbb\xbf")
lv = lambda r: (r[0], r[1], r[3], r[7], r[8], r[9], r[10], r[12])
L = [lv(r) for r in R[1:]]
check("torneo Meijin: 5 partidas, 3 con SGF (mirando el disco, no has_sgf)", ("torneo", "Meijin", "2 ediciones", "", "", "5", "3", "60,0") in L, L)
check("edición 52nd con su año (2026) y total 4/2", any(r[0] == "edición" and r[3] == "52nd" and r[4] == "2026" and r[9] == "4" and r[10] == "2" for r in R))
check("fases de la 52nd: Main 2/2, Preliminary B 0/1, y la otra sección (Main 0/1)",
      ("fase", "Meijin", "52nd", "52nd Meijin", "Main", "2", "2", "100,0") in L and ("fase", "Meijin", "52nd", "52nd Meijin", "Preliminary B", "1", "0", "0,0") in L
      and ("fase", "Meijin", "52nd", "52nd Meijin League", "Main", "1", "0", "0,0") in L, L)
order = [r[3] for r in R if r[1] == "Meijin" and r[0] == "edición"]
check("ediciones de la más reciente a la más antigua", order == ["52nd", "51st"], order)
check("has_sgf de la base no cuenta si no hay fichero (Kisei 0/2)", ("torneo", "Kisei", "1 ediciones", "", "", "2", "0", "0,0") in L, L)
check("los torneos «otros» ocultos no salen", not any(r[1] == "X" for r in R))
check("resumen en pantalla con total", "Meijin" in txt and "TOTAL" in txt and "7" in txt.split("TOTAL")[1], txt)
shutil.rmtree(TMP)
print(f"\n{N - F}/{N} PASS")
sys.exit(1 if F else 0)
