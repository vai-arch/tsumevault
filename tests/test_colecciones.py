#!/usr/bin/env python3
"""kifumaster/colecciones.py: rellena desde GoGoD y Brouwer lo que falta, y solo cuando hay algo nuevo que buscar.
    python tests/test_colecciones.py"""
import contextlib, io, os, shutil, sqlite3, sys, tempfile

N = F = 0
def check(name, cond, extra=""):
    global N, F
    N += 1
    print(("PASS " if cond else "FAIL ") + name + ("" if cond or not extra else "  " + str(extra)[:600]))
    F += 0 if cond else 1

TMP = tempfile.mkdtemp(); DATA = os.path.join(TMP, "data"); os.makedirs(DATA)
os.environ.update(KIFU_DATA=DATA, KIFU_GOGOD_ALIAS=os.path.join(TMP, "alias.txt"), KIFU_DUPS=os.path.join(TMP, "dups.txt"))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "kifumaster"))
import colecciones as C
kg, H = C.kg, lambda c: c * 32
con = sqlite3.connect(kg.DB)
con.executescript("""CREATE TABLE ar_tournaments (slug TEXT PRIMARY KEY, name TEXT, kind TEXT); CREATE TABLE ar_editions (id INTEGER PRIMARY KEY, tournament_slug TEXT, slug TEXT);
CREATE TABLE ar_players (id INTEGER PRIMARY KEY, name TEXT UNIQUE, nationality TEXT); CREATE TABLE ar_player_aliases (alias TEXT, player_id INTEGER, script TEXT);
CREATE TABLE ar_games (id TEXT PRIMARY KEY, event_name TEXT, date TEXT, black_id INTEGER, white_id INTEGER, result TEXT, edition_id INTEGER, has_sgf INTEGER DEFAULT 0, sgf_path TEXT, visible INTEGER DEFAULT 1);
INSERT INTO ar_tournaments VALUES ('honinbo','Honinbo','kifumaster'); INSERT INTO ar_editions VALUES (1,'honinbo','67'); INSERT INTO ar_players VALUES (1,'Iyama Yuta','JP'),(2,'Takao Shinji','JP');""")
def game(c, date, vis=1):
    con.execute("INSERT INTO ar_games (id,date,black_id,white_id,result,edition_id,sgf_path,visible) VALUES (?,?,1,2,'B+R',1,?,?)", (H(c), date, f"honinbo/67/{H(c)}.sgf" if vis else None, vis)); con.commit()
def run(*a):
    o = io.StringIO()
    with contextlib.redirect_stdout(o):
        code = C.main(list(a))
    return code, o.getvalue()
sgf = lambda c: os.path.exists(os.path.join(kg.LISTS, "honinbo", "67", H(c) + ".sgf"))

game("a", "2012-05-01"); game("b", "2012-06-01", vis=0); game("c", "2012-07-01")
c, o = run(); check("sin colecciones en el PC: no hace nada y no falla", c == 0 and "no están" in o, o)
for f, d in (("aeb", "2012-05-01"), ("aeb", "2012-06-01")):
    os.makedirs(os.path.join(DATA, f), exist_ok=True)
    open(os.path.join(DATA, f, d + ".sgf"), "w").write(f"(;GM[1]FF[4]SZ[19]PB[Iyama Yuta]PW[Takao Shinji]DT[{d}]RE[B+R];B[pd];W[dd])")
c, o = run(); check("copia la que falta; la oculta no", c == 0 and sgf("a") and not sgf("b") and "Colecciones: 1 partidas copiadas" in o, o)
llamadas = []; real = kg.main; kg.main = lambda a: (llamadas.append(a), real(a))[1]
c, o = run(); check("sin nada nuevo, no abre las colecciones", c == 0 and not llamadas and "nada nuevo" in o, o)
game("d", __import__("datetime").date.today().isoformat()); c, o = run(); check("una partida de hoy no cuenta", not llamadas, o)
con.execute("UPDATE ar_games SET visible = 1, sgf_path = ? WHERE id = ?", (f"honinbo/67/{H('b')}.sgf", H("b"))); con.commit()
c, o = run(); check("la oculta pasa a visible: se rellena sola", llamadas and sgf("b"), o)
llamadas.clear(); open(os.environ["KIFU_GOGOD_ALIAS"], "w").write("# nuevo\n"); run(); check("alias nuevos: vuelve a buscar", len(llamadas) == 1); llamadas.clear(); run(); check("y una sola vez", not llamadas)
run("--siempre"); check("--siempre", len(llamadas) == 1)
game("e", "2012-08-01"); kg.main = lambda a: 1; c, o = run(); check("si falla, sale con error", c == 1); kg.main = lambda a: (llamadas.append(a), real(a))[1]
llamadas.clear(); run(); check("y al día siguiente lo intenta otra vez", len(llamadas) == 1)
open(C.ESTADO, "w").write("{roto"); check("estado dañado: busca de nuevo", run()[0] == 0 and len(llamadas) == 2)
con.close(); shutil.rmtree(TMP, ignore_errors=True)
print(f"\n{N - F}/{N} " + ("TODO OK" if not F else "CON FALLOS")); sys.exit(1 if F else 0)
