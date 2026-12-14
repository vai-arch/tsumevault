#!/usr/bin/env python3
"""Tests de kifumaster/gte_cruce.py con datos pequeños hechos a mano (archivo, kifubara y una página de GtE).
    python tests/test_gte_cruce.py"""
import contextlib, csv, importlib.util, io, json, os, shutil, sqlite3, sys, tempfile

N = F = 0
def check(name, cond, extra=""):
    global N, F
    N += 1
    print(("PASS " if cond else "FAIL ") + name + ("" if cond or not extra else "  " + str(extra)[:900]))
    F += 0 if cond else 1

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TMP = tempfile.mkdtemp()
DATA = os.path.join(TMP, "data")
os.makedirs(os.path.join(DATA, "gte", "jp", "honinbo"))
os.makedirs(os.path.join(DATA, "kifubara"))
os.environ["KIFU_DATA"] = DATA
os.environ["KIFU_GOGOD_ALIAS"] = os.path.join(TMP, "sin_alias.txt")
os.environ["KIFU_DUPS"] = os.path.join(TMP, "sin_dups.txt")

# archivo: 4 jugadores (uno con alias), 2 partidas (una con SGF)
db = sqlite3.connect(os.path.join(DATA, "archive.db"))
db.executescript("""CREATE TABLE ar_players(id INTEGER PRIMARY KEY, name TEXT);
CREATE TABLE ar_player_aliases(alias TEXT, player_id INTEGER);
CREATE TABLE ar_games(id TEXT, date TEXT, black_id INTEGER, white_id INTEGER, has_sgf INTEGER, result TEXT, visible INTEGER, sgf_path TEXT);
INSERT INTO ar_players VALUES (1,'Fukuoka Kotaro'),(2,'Ichiriki Ryo'),(3,'Iyama Yuta'),(4,'Xu Jiayuan');
INSERT INTO ar_player_aliases VALUES ('Kyo Kagen',4);
INSERT INTO ar_games VALUES ('a1','2026-05-13',2,1,1,'W+R',1,'x'),('a2','2025-11-16',3,4,0,'B+R',1,'y');""")
db.commit(); db.close()
# kifubara: la del título y la de la preliminar de 2025 (con el otro nombre de Xu Jiayuan); y una que no está en GtE
with open(os.path.join(DATA, "kifubara", "games.tsv"), "w", encoding="utf-8") as f:
    f.write("uuid\tnegras\tblancas\tfecha\ttorneo\tronda\tresultado\tleida\n")
    f.write("u1\tIchiriki Ryo\tFukuoka Kotaro\t2026-05-13\tHoninbo\tGame 1\tW+R\t\n")
    f.write("u2\tIyama Yuta\tKyo Kagen\t2025-11-17\tHoninbo\tPreliminary\tB+R\t\n")
    f.write("u9\tIyama Yuta\tFukuoka Kotaro\t2026-02-01\tOtro\t\t\t\n")
R = lambda w, res, date: (f'<span class="tournament-result"><span class="tournament-result-item">{w}</span>'
                          f'<span class="tournament-result-item">{res}</span><span class="tournament-result-item">{date}</span></span>')
PAGE = f'''<main><article><h2>81st Honinbo</h2>
<section><h3>Title match</h3><TABLE class="title-medium"><TR><TH>Players</TH>
 <TH><span class="tournament-result"><span class="tournament-result-item">1st round</span><span class="tournament-result-item">2026-05-13</span></span></TH></TR>
 <TR><TD>Ichiriki Ryo (Honinbo)</TD><TD></TD></TR>
 <TR><TD>Fukuoka Kotaro (7 dan)</TD><TD><a href="/kifu/jp/81_honinbo_tm_1">W+R</a></TD></TR></TABLE></section>
<section><h3>The last preliminary tournament</h3><table class="inner-table"><tr><th>Players</th><th>Final</th></tr>
 <tr><td>Iyama Yuta(G)</td><td rowspan="2">{R("Iyama Yuta","B+R","11-16")}</td></tr><tr><td>Kyo Kagen(9d)</td></tr></table></section>
<section><h3>Preliminary tournament A</h3><table class="inner-table"><tr><th>Players</th><th>Final</th></tr>
 <tr><td>Nadie Conocido(5d)</td><td rowspan="2">{R("Nadie Conocido","W+R","10-02")}</td></tr><tr><td>Otro Nuevo(2d)</td></tr></table></section>
</article></main>'''
open(os.path.join(DATA, "gte", "jp", "honinbo", "81.html"), "w", encoding="utf-8").write(PAGE)
json.dump({"jp/honinbo": {"slug": "honinbo", "en_curso": 82, "ediciones": {"81": {"modificada": "", "leida": "2026-12-14T18:40:00", "cerrada": True}}}},
          open(os.path.join(DATA, "gte", "estado.json"), "w", encoding="utf-8"))

spec = importlib.util.spec_from_file_location("gc", os.path.join(ROOT, "kifumaster", "gte_cruce.py"))
gc = importlib.util.module_from_spec(spec); spec.loader.exec_module(gc)
out = io.StringIO()
with contextlib.redirect_stdout(out):
    rc = gc.main([])
rows = list(csv.DictReader(open(os.path.join(DATA, "gte", "cruce.tsv"), encoding="utf-8"), delimiter="\t"))
by = {r["ganador"]: r for r in rows}
check("termina bien y escribe una fila por partida de GtE", rc == 0 and len(rows) == 3, out.getvalue())
t = by.get("Fukuoka Kotaro", {})
check("título: casa con kifubara y con el archivo (con SGF); nivel título", t.get("kifubara") == "u1" and t.get("archivo") == "a1" and t.get("archivo_sgf") == "1" and t.get("nivel") == "titulo", t)
p = by.get("Iyama Yuta", {})
check("fecha sin año: elige el año que casa (2025, no 2026) y casa a ±1 día con el otro nombre del rival (alias)",
      p.get("fecha") == "2025-11-16" and p.get("kifubara") == "u2" and p.get("archivo") == "a2" and p.get("archivo_sgf") == "", p)
check("la preliminar final cuenta como importante", p.get("nivel") == "preliminar final" and gc.importante(p.get("nivel")))
n = by.get("Nadie Conocido", {})
check("jugadores desconocidos: sin pareja; fecha = la más reciente no posterior a la referencia (la última fecha completa)",
      n.get("kifubara") == "" and n.get("archivo") == "" and n.get("fecha") == "2025-10-02" and n.get("nivel") == "preliminar", n)
o = out.getvalue()
check("resumen: 2 importantes, 2 en kifubara, 1 con SGF, 0 solo en GtE; 1 solo en GtE contando preliminares",
      "jp/honinbo                     2      2       2       1        0      0   |     3        1" in o, o)
shutil.rmtree(TMP, ignore_errors=True)
print(f"\n{N - F}/{N} PASS" if not F else f"\n{F} FAIL de {N}")
sys.exit(1 if F else 0)
