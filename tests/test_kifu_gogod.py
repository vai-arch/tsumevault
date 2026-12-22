#!/usr/bin/env python3
"""Tests de kifumaster/kifu_gogod.py (AR6): casar partidas de GoGoD con las de kifumaster y copiar los SGF.
Datos inventados en una carpeta temporal (archive.db mínima, GameData.txt, NamesXML.xml, SGF).
    python tests/test_kifu_gogod.py"""
import importlib.util, io, os, shutil, sqlite3, sys, tempfile, contextlib

N = F = 0
def check(name, cond, extra=""):
    global N, F
    N += 1
    print(("PASS " if cond else "FAIL ") + name + ("" if cond or not extra else "  " + str(extra)))
    if not cond:
        F += 1

TMP = tempfile.mkdtemp()
DATA = os.path.join(TMP, "data")
GG = os.path.join(DATA, "gogod")
os.makedirs(os.path.join(GG, "2025")); os.makedirs(os.path.join(GG, "1990"))
os.environ["KIFU_DATA"] = DATA
os.environ["KIFU_GOGOD_ALIAS"] = os.path.join(TMP, "gogod_alias.txt")
os.environ["KIFU_DUPS"] = os.path.join(TMP, "duplicados.txt")
spec = importlib.util.spec_from_file_location("kg", os.path.join(os.path.dirname(__file__), "..", "kifumaster", "kifu_gogod.py"))
kg = importlib.util.module_from_spec(spec); spec.loader.exec_module(kg)

# ── funciones puras ──
check("strip_marks quita (Sr.), (f), {m}, {1}", [kg.strip_marks(x) for x in ["Zhang Tao (Sr.)", "Tang Yi (f)", "Yi Chi-hyeon {m}", "Li Xiaoxi {1}"]] == ["Zhang Tao", "Tang Yi", "Yi Chi-hyeon", "Li Xiaoxi"])
check("norm: acentos, macrones, espacios, guiones, apóstrofos, vocales largas", kg.norm("Kōno Rin") == kg.norm("Kono Rin") and kg.norm("Kato Yuuki") == kg.norm("Kato Yuki")
      and kg.norm("Ch'oe Min-seo") == "choeminseo" and kg.norm("Lǐ Xiǎoxī") == "lixiaoxi" and kg.norm("Lu: Liyan") == kg.norm("Lü Liyan") == "luliyan")
check("norm: los caracteres CJK se conservan", kg.norm("申 真諝") == "申真諝")
check("winner", [kg.winner(x) for x in ["B+R", "w+0.5", "Jigo", "", None, "W+ (moves beyond 85 not known)"]] == ["B+", "W+", None, None, None, "W+"])

# ── base de kifumaster mínima ──
con = sqlite3.connect(os.path.join(DATA, "archive.db"))
con.executescript("""
CREATE TABLE ar_tournaments (slug TEXT PRIMARY KEY, name TEXT, kind TEXT);
CREATE TABLE ar_editions (id INTEGER PRIMARY KEY, tournament_slug TEXT, slug TEXT);
CREATE TABLE ar_players (id INTEGER PRIMARY KEY, name TEXT UNIQUE, nationality TEXT);
CREATE TABLE ar_player_aliases (alias TEXT, player_id INTEGER, script TEXT);
CREATE TABLE ar_games (id TEXT PRIMARY KEY, event_name TEXT, date TEXT, black_id INTEGER, white_id INTEGER, result TEXT,
  edition_id INTEGER, has_sgf INTEGER DEFAULT 0, sgf_path TEXT, visible INTEGER DEFAULT 1);
INSERT INTO ar_tournaments VALUES ('meijin','Meijin','kifumaster'), ('kbl','KBL','kifumaster'), ('otros-x','X','otros');
INSERT INTO ar_editions VALUES (1,'meijin','50'), (2,'kbl','2025'), (3,'otros-x','1');
INSERT INTO ar_players VALUES (1,'Iyama Yuta','JP'),(2,'Ichiriki Ryo','JP'),(3,'Shin Jinseo','KR'),(4,'Park Junghwan','KR'),
  (5,'Kato Yuuki','JP'),(6,'Zhang Tao','CN'),(7,'Kim Junghyun','KR'),(8,'Kōno Rin','JP'),(9,'Cho U','JP');
INSERT INTO ar_player_aliases VALUES ('박정환',4,'korean');
""")
def game(gid, date, b, w, res, ed, vis=1):
    t = {1: "meijin/50", 2: "kbl/2025", 3: None}[ed]
    con.execute("INSERT INTO ar_games (id,date,black_id,white_id,result,edition_id,sgf_path,visible) VALUES (?,?,?,?,?,?,?,?)",
                (gid, date, b, w, res, ed, f"{t}/{gid}.sgf" if t and vis else None, vis))
H = lambda c: c * 32
game(H("a"), "2025-09-01", 1, 2, "B+R", 1)      # exacta
game(H("b"), "2025-09-03", 2, 1, "W+R", 1)      # GoGoD la tiene un día después
game(H("c"), "2025-10-05", 3, 4, "B+1.5", 2)    # Shin Jinseo vía variante; Park vía hangeul
game(H("d"), "2025-10-06", 5, 6, "W+R", 2)      # Yuuki/Yuki y marca (Sr.)
game(H("e"), "2025-10-07", 7, 3, "B+R", 2)      # Kim Junghyun solo con gogod_alias.txt
game(H("f"), "2025-10-08", 1, 2, "B+R", 1)      # ganador distinto en GoGoD → no
game(H("g"), "2025-10-09", 1, 2, "B+R", 1)      # dos el mismo día con los colores cambiados → se distinguen
game(H("h"), "2025-10-09", 2, 1, "W+R", 1)
game(H("i"), "2025-10-10", 8, 9, "B+R", 3, vis=0)   # oculta
game(H("j"), "2025-10-11", 8, 9, "W+R", 1)      # ya tiene SGF a mano
game(H("k"), "2025-10-12", 8, 9, "B+R", 1)      # GoGoD sin fichero
game(H("m"), "2025-10-20", 1, 2, "B+R", 1)      # dos de GoGoD con la misma fecha exacta → ambigua
game(H("n"), "2025-10-25", 1, 2, "B+R", 1)      # una exacta y otra a un día: gana la exacta
con.commit(); con.close()

rows = [  # FN|PW|WR|WT|PB|BR|BT|EV|RO|DT|PC|HA|OH|KM|RU|TM|RE
    ("2025-09-01a", "Ichiriki Ryo", "Iyama Yuta", "2025-09-01", "B+R"),
    ("2025-09-04a", "Iyama Yuta", "Ichiriki Ryo", "2025-09-04", "W+R"),
    ("2025-10-05a", "Pak Cheong-hwan", "Sin Chin-seo", "2025-10-05", "B+1.5"),
    ("2025-10-06a", "Zhang Tao (Sr.)", "Kato Yuki", "2025-10-06", "W+R"),
    ("2025-10-07a", "Sin Chin-seo", "Kim Cheong-hyeon", "2025-10-07", "B+R"),
    ("2025-10-08a", "Ichiriki Ryo", "Iyama Yuta", "2025-10-08", "W+R"),
    ("2025-10-09a", "Ichiriki Ryo", "Iyama Yuta", "2025-10-09", "B+R"),
    ("2025-10-10a", "Cho U", "Kono Rin", "2025-10-10", "B+R"),
    ("2025-10-11a", "Cho U", "Kono Rin", "2025-10-11", "W+R"),
    ("2025-10-12a", "Cho U", "Kono Rin", "2025-10-12", "B+R"),
    ("2025-10-20a", "Ichiriki Ryo", "Iyama Yuta", "2025-10-20", "B+R"),
    ("2025-10-20b", "Ichiriki Ryo", "Iyama Yuta", "2025-10-20", "B+R"),
    ("2025-10-25a", "Ichiriki Ryo", "Iyama Yuta", "2025-10-26", "B+R"),
    ("2025-10-25b", "Ichiriki Ryo", "Iyama Yuta", "2025-10-25", "B+R"),
    ("2025-11-01a", "Nadie Nadie", "Iyama Yuta", "2025-11-01", "B+R"),
    ("1990-00-00a", "Ichiriki Ryo", "Iyama Yuta", "1990 approx.", "B+R"),
]
with open(os.path.join(GG, "GameData.txt"), "w", encoding="utf-8", newline="") as f:
    for fn, pw, pb, dt, re_ in rows:
        f.write("|".join([fn, pw, "-", "-", pb, "-", "-", "Ev", "-", dt, "-", "0", "-", "6.5", "-", "-", re_, "100", "-", "-"]) + "\r\n")
with open(os.path.join(GG, "NamesXML.xml"), "w", encoding="utf-8") as f:
    f.write("""<onomasticon>
<entry><tag id="GGD0001"><gogod>Sin Chin-seo</gogod><tagvariant>Shin Jinseo</tagvariant></tag><pref>KR</pref></entry>
<entry><tag id="GGD0002"><gogod>Pak Cheong-hwan</gogod></tag><pref>KR</pref>
 <surname><english>Pak</english><hangeul>박</hangeul></surname><given><english>Cheong-hwan</english><hangeul>정환</hangeul></given></entry>
</onomasticon>""")
for fn, *_ in rows:
    if fn != "2025-10-12a":
        y = fn[:4]
        with open(os.path.join(GG, y if os.path.isdir(os.path.join(GG, y)) else "2025", fn + ".sgf"), "w") as f:
            f.write(f"(;GM[1]FF[4]SZ[19]C[{fn}];B[pd])")
manual = os.path.join(DATA, "lists", "meijin", "50", H("j") + ".sgf")
os.makedirs(os.path.dirname(manual)); open(manual, "w").write("(;C[a mano])")

def run(*a):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        rc = kg.main(list(a))
    return rc, out.getvalue()
dst = lambda gid, t="meijin/50": os.path.join(DATA, "lists", *t.split("/"), gid + ".sgf")

# ── dudosas (match a secas) ──
check("resultado comparable", [kg.resultado(x) for x in ("b+1.50", "W + R", "B+3", "Void", "", None)] == ["B+1.5", "W+R", "B+3", None, None, None])
mc = sqlite3.connect(":memory:")
mc.executescript("CREATE TABLE ar_players (id INTEGER, name TEXT); CREATE TABLE ar_player_aliases (alias TEXT, player_id INTEGER, script TEXT);"
                 "CREATE TABLE ar_games (id TEXT, date TEXT, black_id INTEGER, white_id INTEGER, result TEXT, visible INTEGER, sgf_path TEXT);"
                 "INSERT INTO ar_players VALUES (1,'Won Sungjin'),(2,'Shin Jinseo');")
def casa(km, gd):
    mc.execute("DELETE FROM ar_games"); mc.executemany("INSERT INTO ar_games VALUES (?,'2024-01-18',?,?,?,?,'x')", km)
    n = {1: "Won Sungjin", 2: "Shin Jinseo"}
    m, rep = kg.match(mc, [{"fn": f, "pb": n[b], "pw": n[w], "date": "2024-01-18", "re": r} for f, b, w, r in gd], {}, [])
    return {k: v["fn"] for k, v in m.items()}
check("dos el mismo día en las dos fuentes: cada una con la suya", casa([("x", 1, 2, "W+R", 1), ("y", 2, 1, "B+R", 1)], [("1", 1, 2, "W+R"), ("2", 2, 1, "B+R")]) == {"x": "1", "y": "2"})
check("mismos colores: decide el resultado exacto", casa([("x", 1, 2, "B+2.5", 1)], [("1", 1, 2, "B+R"), ("2", 1, 2, "B+2.5")]) == {"x": "2"})
check("ninguna coincide del todo: sigue dudosa", casa([("x", 1, 2, "B+3.5", 1), ("y", 2, 1, "B+R", 1)], [("1", 2, 1, "B+2.5")]) == {})
check("dos iguales: sigue dudosa", casa([("x", 1, 2, "B+R", 1), ("y", 1, 2, "B+R", 1)], [("1", 1, 2, "B+R")]) == {})
check("dos iguales, una oculta: la visible", casa([("x", 1, 2, "B+R", 1), ("y", 1, 2, "B+R", 0)], [("1", 1, 2, "B+R")]) == {"x": "1"})
check("la versión VAR de GoGoD no compite", casa([("x", 1, 2, "W+R", 1)], [("1", 1, 2, "W+R"), ("1VAR", 1, 2, "W+R")]) == {"x": "1"})
check("sin resultado no se adivina", casa([("x", 1, 2, None, 1), ("y", 2, 1, None, 1)], [("1", 1, 2, "")]) == {})

# ── simulación ──
rc, out = run("--simular")
check("simulación: termina bien y no copia nada", rc == 0 and not os.path.exists(dst(H("a"))) and not os.path.exists(os.path.join(DATA, "gogod_origen.txt")), out)
check("simulación: deja informe", any(n.startswith("gogod_") for n in os.listdir(os.path.join(DATA, "logs"))))
check("simulación: cuenta las que se copiarían (a, b, c, d, g, n)", "nuevas que se copiarían: 6" in out, out)

# ── de verdad ──
rc, out = run()
read = lambda p: open(p).read()
check("fecha exacta → copiada a su edición", os.path.exists(dst(H("a"))) and "2025-09-01a" in read(dst(H("a"))))
check("un día de diferencia → copiada", os.path.exists(dst(H("b"))) and "2025-09-04a" in read(dst(H("b"))))
check("nombres por el diccionario de GoGoD (variante y hangeul)", os.path.exists(dst(H("c"), "kbl/2025")))
check("Yuuki/Yuki y marca (Sr.) → copiada", os.path.exists(dst(H("d"), "kbl/2025")))
check("sin gogod_alias.txt, Kim Cheong-hyeon no casa", not os.path.exists(dst(H("e"), "kbl/2025")))
check("ganador distinto → no se copia", not os.path.exists(dst(H("f"))))
check("dos de kifumaster el mismo día con los colores cambiados → la que coincide en colores y resultado", os.path.exists(dst(H("g"))) and not os.path.exists(dst(H("h"))))
check("dos de GoGoD con la misma fecha para la misma → ambigua, no se copia", not os.path.exists(dst(H("m"))))
check("una de GoGoD a fecha exacta y otra a un día para la misma → gana la exacta", os.path.exists(dst(H("n"))) and "2025-10-25b" in read(dst(H("n"))))
check("partida oculta (otros) → nada", not any(H("i") in n for _, _, fs in os.walk(os.path.join(DATA, "lists")) for n in fs))
check("SGF puesto a mano → no se toca", read(manual) == "(;C[a mano])")
check("GoGoD sin fichero → no se copia", not os.path.exists(dst(H("k"))))
orig = read(os.path.join(DATA, "gogod_origen.txt"))
check("gogod_origen.txt con las copiadas y su partida de GoGoD", all(f"{H(c)}\t{fn}" in orig for c, fn in [("a", "2025-09-01a"), ("b", "2025-09-04a"), ("c", "2025-10-05a"), ("d", "2025-10-06a")])
      and H("j") not in orig, orig)
log = read(os.path.join(DATA, "logs", sorted(n for n in os.listdir(os.path.join(DATA, "logs")))[-1]))
check("informe: jugadores sin equivalente, ganador distinto y ambiguas", "Kim Cheong-hyeon" in log and "Nadie Nadie" in log and "2025-10-08a" in log
      and H("m") in log and "ya tenía SGF puesto a mano (no se toca): 1" in log, log[-1500:])

# ── segunda pasada: no repite nada ──
rc, out2 = run()
check("segunda pasada: nada nuevo y reconoce las ya copiadas", "nuevas copiadas: 0" in out2 and "ya copiada de GoGoD: 6" in out2, out2)
check("segunda pasada: gogod_origen.txt no duplica líneas", read(os.path.join(DATA, "gogod_origen.txt")).count(H("a")) == 1)

# ── gogod_alias.txt ──
open(os.environ["KIFU_GOGOD_ALIAS"], "w", encoding="utf-8").write("# kifumaster = GoGoD\nKim Junghyun = Kim Cheong-hyeon\n")
rc, out3 = run()
check("con gogod_alias.txt, Kim Junghyun casa y se copia", os.path.exists(dst(H("e"), "kbl/2025")) and "nuevas copiadas: 1" in out3, out3)

# ── duplicados.txt: la entrada que sobra no compite, y la buena deja de ser ambigua ──
open(os.environ["KIFU_DUPS"], "w", encoding="utf-8").write(
    f"# comentario\n{H('h')} = {H('g')}   # misma fecha\nesto no vale\n{H('x')} = corto\n\n")
check("read_duplicates: lee «sobra = queda», ignora comentarios y líneas malas", kg.read_duplicates() == {H("h"): H("g")}, kg.read_duplicates())
rc, out4 = run()
check("con la duplicada fuera, la de 2025-10-09 ya no es ambigua y recibe su SGF", os.path.exists(dst(H("g"))) and "2025-10-09a" in read(dst(H("g"))) and not os.path.exists(dst(H("h"))), out4)

# ── fuente aeb (Brouwer): cabeceras de los SGF, sin GameData.txt ──
AEB = os.path.join(DATA, "aeb")
def aeb(rel, body):
    p = os.path.join(AEB, *rel.split("/")); os.makedirs(os.path.dirname(p), exist_ok=True)
    open(p, "w", encoding="utf-8").write(body)
aeb("Meijin/2025/k.sgf", "(;GM[1]FF[4]SZ[19]PB[Kono Rin]PW[Cho U]DT[2025-10-12,13]RE[B+R];B[pd];W[dp];B[pq])")
aeb("Players/ChoU/k-copia.sgf", "(;GM[1]FF[4]SZ[19]PB[Kono Rin]PW[Cho U]DT[2025-10-12]RE[B+R];B[pd];W[dp];B[pq])")   # la misma, repetida
aeb("Meijin/2025/f.sgf", "(;GM[1]PB[Iyama Yuta]PW[Ichiriki Ryo]DT[2025.10.08]RE[B+R];B[pd](;W[dd])(;W[dp]))")      # con variantes; ganador bien
aeb("Meijin/2025/a.sgf", "(;GM[1]PB[Iyama Yuta]PW[Ichiriki Ryo]DT[2025-09-01]RE[B+R];B[qd])")                       # ya de GoGoD
aeb("Meijin/2025/j.sgf", "(;GM[1]PB[Kono Rin]PW[Cho U]DT[2025-10-11]RE[W+R];B[qd])")                                # ya a mano
aeb("Coleccion/dos.sgf", "(;GM[1]PB[Kono Rin]PW[Cho U]DT[2025-10-12]RE[B+R];B[aa])(;GM[1]PB[X]PW[Y]DT[2025-01-01];B[bb])")
check("top_level_games: variantes no son colección; dos árboles sí; corchetes con paréntesis no cuentan",
      [kg.top_level_games(t) for t in ["(;B[aa](;W[bb])(;W[cc]))", "(;B[aa])(;B[bb])", "(;C[x)(y];B[aa])", "(\r\n;\r\nFF[4];B[pd])"]] == [1, 2, 1, 1])
gogod_before = read(os.path.join(DATA, "gogod_origen.txt"))
rc, outa = run("--fuente", "aeb", "--simular")
check("aeb simulación: no copia nada ni crea aeb_origen.txt", rc == 0 and not os.path.exists(dst(H("k"))) and not os.path.exists(os.path.join(DATA, "aeb_origen.txt")), outa)
rc, outa = run("--fuente", "aeb")
log = read(os.path.join(DATA, "logs", sorted(n for n in os.listdir(os.path.join(DATA, "logs")) if n.startswith("aeb_"))[-1]))
check("aeb: la que faltaba (k) se copia, desde la cabecera del SGF y con fecha de varios días", os.path.exists(dst(H("k"))) and "B[pq]" in read(dst(H("k"))))
check("aeb: la misma partida en dos ficheros se copia una vez (no es ambigua)", "ambiguas (varias de Brouwer (aeb) para una de kifumaster): 0" in log, log[:900])
check("aeb: fichero con variantes sí se usa; fecha con puntos (2025.10.08)", os.path.exists(dst(H("f"))) and "(;W[dd])" in read(dst(H("f"))))
check("aeb: no toca la de GoGoD ni la puesta a mano, y lo dice", read(dst(H("a"))).count("2025-09-01a") == 1 and read(manual) == "(;C[a mano])"
      and "ya tenía SGF de GoGoD (no se toca): 1" in log and "ya tenía SGF puesto a mano (no se toca): 1" in log, log[:1200])
check("aeb: el fichero con dos partidas se salta y sale en el informe", "ficheros con varias partidas (se saltan): 1" in log and "Coleccion/dos.sgf" in log)
ao = read(os.path.join(DATA, "aeb_origen.txt"))
check("aeb_origen.txt con las suyas; gogod_origen.txt sin cambios", f"{H('k')}\tMeijin/2025/k.sgf" in ao and H("f") in ao and H("a") not in ao
      and read(os.path.join(DATA, "gogod_origen.txt")) == gogod_before, ao)
rc, outa = run("--fuente", "aeb")
check("aeb segunda pasada: nada nuevo", "nuevas copiadas: 0" in outa and "ya copiada de Brouwer (aeb): 2" in outa, outa)
open(os.path.join(GG, "2025", "2025-10-12a.sgf"), "w").write("(;GM[1]C[gogod k])")     # ahora GoGoD sí trae la k
rc, outg = run()
check("gogod después de aeb: la que ya vino de Brouwer no se sobrescribe y lo dice", "B[pq]" in read(dst(H("k"))) and "gogod k" not in read(dst(H("k")))
      and "ya tenía SGF de Brouwer (aeb) (no se toca): 1" in read(os.path.join(DATA, "logs", sorted(n for n in os.listdir(os.path.join(DATA, "logs")) if n.startswith("gogod_"))[-1])), outg)

# ── errores ──
os.environ["KIFU_DATA"] = os.path.join(TMP, "vacio")
spec2 = importlib.util.spec_from_file_location("kg2", spec.origin); kg2 = importlib.util.module_from_spec(spec2); spec2.loader.exec_module(kg2)
out = io.StringIO()
with contextlib.redirect_stdout(out):
    rc = kg2.main([])
check("sin archive.db: avisa y no hace nada", rc == 1 and "kifu_build" in out.getvalue())

shutil.rmtree(TMP)
print(f"\n{N - F}/{N} PASS")
sys.exit(1 if F else 0)
