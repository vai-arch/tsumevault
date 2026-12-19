#!/usr/bin/env python3
"""Tests de kifumaster/competiciones.py y competicion_informe.py con un archivo pequeño hecho a mano.
    python tests/test_competiciones.py"""
import contextlib, io, json, os, shutil, sqlite3, sys, tempfile

N = F = 0
def check(name, cond, extra=""):
    global N, F
    N += 1
    print(("PASS " if cond else "FAIL ") + name + ("" if cond or not extra else "  " + str(extra)[:3000]))
    F += 0 if cond else 1

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TMP = tempfile.mkdtemp()
DATA = os.path.join(TMP, "data")
os.environ["KIFU_DATA"] = DATA
os.environ["KIFU_GOGOD_ALIAS"] = os.path.join(TMP, "no.txt")
sys.path.insert(0, os.path.join(ROOT, "kifumaster"))
import competiciones as comp, kifu_build, competicion_informe as ci

# ── traducciones ──
C = comp.cargar("world-go-immortal")
K = lambda *a: comp.clasificar(C, *a)[:2]
for args, exp in [
        (("gte", "Tournament table", "1st round"), ("r32", "")), (("gte", "Tournament table", "2nd round"), ("r16", "")),
        (("gte", "Tournament table", "3rd round"), ("r8", "")), (("gte", "Tournament table", "Semifinals"), ("r4", "")),
        (("gte", "Tournament table", "Final 1st round"), ("final", "")),
        (("gte", "Preliminary tournament of Korea", "1st round"), ("pre", "Korea")),
        (("gte", "Preliminary tournament of Taiwan", "Final"), ("pre", "Taiwan")),
        (("kifubara", "", "Chinese Qualifier"), ("pre", "China")), (("kifubara", "", "Chinese Taipei Qualifier"), ("pre", "Taiwan")),
        (("kifubara", "", "Preliminary, Final"), ("pre", "")), (("kifubara", "", "Round of 16"), ("r16", "")),
        (("playgo", "x", "준준결승"), ("r8", "")), (("playgo", "x", "준결승"), ("r4", "")), (("playgo", "x", "결승 1국"), ("final", "")),
        (("playgo", "x", "32강"), ("r32", "")), (("playgo", "x", "Best 8"), ("r8", "")),
        (("kifubara", "", "Round 1"), (None, "")), (("kifubara", "", ""), (None, "")), (("kifubara", "", "Round of 64"), (None, ""))]:
    check(f"clasificar {args}", K(*args) == exp, K(*args))
C2 = dict(C, traducciones=[{"fuente": "kifubara", "ronda": "Round 1", "fase": "r32"}])
check("la traducción configurada manda, solo en su fuente", comp.clasificar(C2, "kifubara", "", "round 1")[0] == "r32"
      and comp.clasificar(C2, "playgo", "", "Round 1")[0] is None)
check("partidas esperadas", [comp.esperadas(f) for f in C["fases"]] == [(2, 3), (2, 2), (4, 4), (8, 8), (16, 16), None])

# ── informe: 32 jugadores, la edición 1 entera en GtE menos una semifinal; archivo con el esquema de verdad ──
os.makedirs(os.path.join(DATA, "gte", "wr", "world-go-immortal")); os.makedirs(os.path.join(DATA, "kifubara"))
db = sqlite3.connect(os.path.join(DATA, "archive.db")); db.executescript(kifu_build.SCHEMA)
db.execute("INSERT INTO ar_tournaments (slug, name) VALUES ('world-go-immortal', 'WGI')")
db.execute("INSERT INTO ar_editions (id, tournament_slug, slug, label, ord) VALUES (1, 'world-go-immortal', '1st', '1st', 0)")
db.execute("INSERT INTO ar_sections (id, edition_id, event_name, ord) VALUES (1, 1, '1st Shinhan Bank Cup', 0)")
P = [f"Player {chr(65 + i // 26)}{chr(65 + i % 26)}" for i in range(33)]
for i, n in enumerate(P, 1):
    db.execute("INSERT INTO ar_players VALUES (?,?,?)", (i, n, "Korea" if i % 2 else "China"))
nid = [0]
def ar(b, w_, d, res="B+R", ronda=None, sgf=1):
    nid[0] += 1
    gid = f"{nid[0]:032x}"
    db.execute("""INSERT INTO ar_games (id, event_name, date, black_id, white_id, result, edition_id, section_id, phase, ord, has_sgf, visible,
                  first_seen, nivel, fuente, ronda) VALUES (?,?,?,?,?,?,1,1,'',?,?,1,'x','principal','kifumaster',?)""",
               (gid, "1st Shinhan Bank Cup", d, b, w_, res, nid[0], sgf, ronda))
    return gid
G = lambda w_, l, rd, d, res="B+R", fase="Tournament table": dict(fase=fase, ronda=rd, ganador=P[w_ - 1], perdedor=P[l - 1], resultado=res, fecha=d, kifu="", tipo="cuadro")
gte = []
vivos, rondas = list(range(1, 33)), [("1st round", "2025-12-24"), ("2nd round", "2025-12-26"), ("3rd round", "2025-12-28"), ("Semifinals", "12-29")]
for rd, d in rondas:
    sig = []
    for a, b in zip(vivos[::2], vivos[1::2]):
        ar(a, b, d if len(d) > 5 else "2025-" + d, sgf=0 if rd == "Semifinals" else 1)
        if not (rd == "Semifinals" and a == 17):
            gte.append(G(a, b, rd, d))
        sig.append(a)
    vivos = sig
for k, d in enumerate(("2026-02-25", "2026-02-26", "2026-02-27"), 1):
    gan = (1, 17, 1)[k - 1]
    ar(1, 17, d, "B+R" if gan == 1 else "W+1.5"); gte.append(G(gan, 18 - gan, f"Final {k}{'st' if k == 1 else 'nd' if k == 2 else 'rd'} round", d, "B+R" if gan == 1 else "W+1.5"))
ar(2, 33, "2025-10-27", "B+R"); gte.append(G(33, 2, "1st round", "2025-10-27", "W+R", "Preliminary tournament of Korea"))   # ganador distinto
ar(3, 33, "2025-10-28"); raro = ar(5, 33, "2025-11-01")                                  # una solo en kifubara y otra en ninguna
db.commit(); db.close()
with open(os.path.join(DATA, "kifubara", "games.tsv"), "w", encoding="utf-8") as f:
    f.write("uuid\tnegras\tblancas\tfecha\ttorneo\tronda\tresultado\tleida\n")
    f.write(f"u1\t{P[2]}\t{P[32]}\t2025-10-28\tShinhan Bank World Baduk Immortal\tPreliminary\tB+R\t\n")
    f.write(f"u2\t{P[16]}\t{P[24]}\t2025-12-29\tShinhan Bank World Baduk Immortal\tSemifinal\tB+R\t\n")
    f.write(f"u3\t{P[6]}\t{P[32]}\t2026-10-28\tShinhan Bank World Baduk Immortal\tChinese Qualifier\tB+R\t\n")
    f.write(f"u4\t{P[6]}\t{P[32]}\t2026-10-28\tOtro torneo\tFinal\tB+R\t\n")
    f.write(f"u5\t{P[6]}\t{P[32]}\t2026-10-29\t2nd World Qixian\tFinal\tB+R\t\n")
    f.write(f"u6\t{P[0]}\t{P[1]}\t2025-12-24\tNombre Raro\tR32\tB+R\t\n")
json.dump({"wr/world-go-immortal": {"slug": "world-go-immortal", "ediciones": {"1": {"modificada": "2026-02-27"}}}},
          open(os.path.join(DATA, "gte", "estado.json"), "w"))
open(os.path.join(DATA, "gte", "wr", "world-go-immortal", "1.html"), "w").write("<main></main>")
ci.gp.parse_page = lambda text: ("1st", [dict(g) for g in gte])
antes = open(os.path.join(DATA, "archive.db"), "rb").read()
out = io.StringIO()
with contextlib.redirect_stdout(out):
    rc = ci.main(["world-go-immortal"])
t = out.getvalue()
check("termina, lo guarda y no toca archive.db", rc == 0 and os.path.exists(os.path.join(DATA, "competiciones", "world-go-immortal.txt"))
      and open(os.path.join(DATA, "archive.db"), "rb").read() == antes)
for s in ("Round of 32: 16/16", "Round of 16: 8/8", "Quarterfinals: 4/4", "Semifinals: 2/2", "Final: 3/2-3", "Preliminary: 2 "):
    check("recuento «" + s + "»", s in t, t)
check("la semifinal que no está en GtE entra por kifubara; las fechas sin año casan", "1 por gte, 1 por kifubara" in t, t)
check("preliminar sin país en el nombre: por nacionalidad de los dos", "    Korea · Preliminary: 1" in t, t)
check("la que nadie conoce queda sin clasificar", "Sin clasificar: 1" in t and raro in t.split("Sin clasificar: 1")[1].split("Ganador distinto")[0], t)
check("ganador distinto", "Ganador distinto en otra fuente: 1" in t, t)
check("partida que no está en el archivo (y otro torneo no cuenta)", "En una fuente y no en el archivo: 1" in t and "u3" in t and "u4" not in t, t)
check("el cuadro cuadra: sin avisos de fases", "Fases: sin avisos" in t, t)
check("participantes y clasificados", "Participantes: 32" in t and P[2] + " (clasificado)" in t and P[0] + " (clasificado)" not in t, t)

check("nombres: el conocido, sin aviso", "kifubara | Shinhan Bank World Baduk Immortal | 3 partidas, 2025-10-28 a 2026-10-28 | 2 también en el archivo\n" in t, t)
check("nombres: uno parecido que no tenemos", "2nd World Qixian | 1 partidas, 2026-10-29 a 2026-10-29 | 0 también en el archivo | NOMBRE NUEVO" in t, t)
check("nombres: uno que no se parece, por sus partidas", "Nombre Raro | 1 partidas, 2025-12-24 a 2025-12-24 | 1 también en el archivo | NOMBRE NUEVO" in t, t)
check("nombres: otro torneo no sale; Kiseong no es Kiseon", "Otro torneo" not in t and not ci.re.search(C["buscar"], "Women's Kiseong", ci.re.I))

# el cuadro detecta a alguien que no ganó la ronda anterior
db = sqlite3.connect(os.path.join(DATA, "archive.db"))
db.execute("UPDATE ar_games SET result = 'W+R' WHERE date = '2025-12-24' AND black_id = 1"); db.commit(); db.close()
check("cuadro: avisa si juega quien no ganó", "en r16 juega alguien que no ganó en r32" in ci.informe("world-go-immortal"))
with contextlib.redirect_stdout(io.StringIO()):
    check("torneo mal escrito: uso", ci.main(["../x"]) == 2)
shutil.rmtree(TMP)
print(f"\n{N - F}/{N} PASS")
sys.exit(1 if F else 0)
