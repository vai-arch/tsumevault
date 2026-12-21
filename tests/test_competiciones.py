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

# ── cuadro con entradas directas, aspirante y campeón que espera: la ronda se deduce de la final hacia atrás ──
T = {"fases": [{"id": "titulo", "nivel": "titulo", "al_mejor_de": 5}, {"id": "final", "nivel": "principal", "partidas": 1}, {"id": "r4", "nivel": "principal", "al_mejor_de": [1, 3]},
               {"id": "r8", "nivel": "principal", "partidas": [2, 4], "ventana": 7}, {"id": "tercero", "nivel": "principal"}, {"id": "pre", "nivel": "preliminar", "por_grupo": True}], "cuadro": 8}
for args, exp in [(("gte", "Title match", "1st round"), ("titulo", "")), (("gte", "Tournament table", "Challenger decision match"), ("final", "")), (("kifubara", "", "Challengers' Final"), ("final", "")),
                  (("kifubara", "", "Final, Game 1"), ("titulo", "")), (("kifubara", "", "Quarter-final"), ("r8", "")), (("gte", "Tournament table", "Semifinals"), ("r4", "")),
                  (("gte", "Preliminary tournament A", "Final"), ("pre", "A")), (("kifubara", "", "Preliminary B"), ("pre", "B")), (("kifubara", "", "A Preliminary, Group Final"), ("pre", "A")),
                  (("gte", "3rd place decision match", "Result"), ("tercero", ""))]:
    check(f"con título, clasificar {args}", comp.clasificar(T, *args)[:2] == exp, comp.clasificar(T, *args))
check("esperadas: a varias partidas por cruce, y lo que cambia con los años", [comp.esperadas(f) for f in T["fases"]] == [(3, 5), (1, 1), (2, 6), (2, 4), None, None]
      and [comp._toca(f) for f in T["fases"]] == ["3–5", "1", None, None, None, None] and comp.del_cuadro(T) == ["r8", "r4", "final", "titulo"])
def deduce(partidas, abierta=False, fases=T["fases"]):
    """partidas: (id, ganador, perdedor, fecha[, fase que dice GtE[, fase que dice otra fuente]]) → {fase: ids}."""
    gs = [dict(id=p[0], b=p[1], w=p[2], gana=None if p[0].endswith("?") else p[1], date=p[3], fase=p[4] if len(p) > 4 else None, dicen=p[5] if len(p) > 5 else None,
               pais="", nb="JP", nw="JP", visible=1) for p in partidas]
    comp._deducir(gs, comp.del_cuadro({"fases": fases}), {f["id"]: f for f in fases}, abierta)
    out = {}
    for g in gs:
        out.setdefault(g["fase"], []).append(g["id"])
    return out
def con_gte(gte, oculta=()):
    oculta = [dict(b=5, w=6, por_gte="r8")] if oculta else []
    gs = [dict(id=i, b=b, w=w, gana=b, date=d, fase=f, dicen=dc, por_gte=f if gte else None, pais="", nb="JP", nw="JP", visible=1)
          for i, b, w, d, f, dc in [("q1", 1, 2, "2026-02-03", "r8", None), ("q2", 3, 4, "2026-02-03", "r8", None), ("x", 7, 8, "2026-02-01", None, "r8"),
                                     ("s1", 1, 3, "2026-03-01", "r4", None), ("tt", 1, 9, "2026-06-01", "titulo", None)]]
    import collections as co
    t = co.Counter(f for f, _ in {(g["por_gte"], frozenset((g["b"], g["w"]))) for g in gs + oculta if g["por_gte"]})
    for g in gs: g["topes"] = t
    comp._deducir(gs, comp.del_cuadro(T), {f["id"]: f for f in T["fases"]}, False)
    return next(g["fase"] for g in gs if g["id"] == "x")
check("si GtE da la ronda, caben las suyas (también una suya oculta): lo que otra fuente pone de más no entra", (con_gte(True), con_gte(False), con_gte(True, True)) == ("pre", "r8", "r8"), (con_gte(True), con_gte(False), con_gte(True, True)))
PRE = [("p1", 1, 20, "2026-01-02"), ("p2", 5, 21, "2026-01-03"), ("p3", 22, 20, "2026-02-03")]
R8 = [("q1", 1, 2, "2026-02-01"), ("q2", 3, 4, "2026-02-02")]
R4 = [("s1", 5, 1, "2026-03-01"), ("s2", 3, 6, "2026-03-02")]                                   # 5 y 6 entran en semifinales
TIT = [("t1", 9, 3, "2026-06-01"), ("t2", 3, 9, "2026-06-02"), ("t3", 3, 9, "2026-06-03"), ("t4", 3, 9, "2026-06-04")]
check("sin ninguna etiqueta: título, aspirante, semifinales, primera ronda y preliminares (una victoria de preliminar no es la ronda de quien entra directo)",
      deduce(PRE + R8 + R4 + [("f", 3, 5, "2026-04-01")] + TIT) == {"pre": ["p1", "p2", "p3"], "r8": ["q1", "q2"], "r4": ["s1", "s2"], "final": ["f"], "titulo": ["t1", "t2", "t3", "t4"]},
      deduce(PRE + R8 + R4 + [("f", 3, 5, "2026-04-01")] + TIT))
check("primeras ediciones, sin campeón que espere: de las semifinales al título", deduce(R8 + R4 + [(a, b, {3: 5}.get(b, 3) if b == 3 else 3, d) for a, b, _, d in [("t1", 5, 0, "2026-06-01"), ("t2", 3, 0, "2026-06-02"), ("t3", 3, 0, "2026-06-03")]])
      == {"r8": ["q1", "q2"], "r4": ["s1", "s2"], "titulo": ["t1", "t2", "t3"]})
check("faltan las partidas del título: la última, si es una y los dos vienen del cuadro, es la del aspirante", deduce(R8 + R4 + [("f", 3, 5, "2026-04-01")])["final"] == ["f"])
check("a varias partidas, y la que se repite por empate, en el mismo cruce; otra de los mismos dos, no", deduce([("q0?", 1, 2, "2026-01-30"), ("qx", 2, 1, "2025-12-30")] + R8 + [("s0", 1, 5, "2026-02-27")] + R4 + [("f", 3, 5, "2026-04-01")] + TIT)
      == {"r8": ["q0?", "q1", "q2"], "pre": ["qx"], "r4": ["s0", "s1", "s2"], "final": ["f"], "titulo": ["t1", "t2", "t3", "t4"]})
check("terminada: el cuadro manda sobre otra fuente, que rellena huecos si caben", deduce([R8[0] + (None, "r4"), R8[1], ("q3", 7, 8, "2026-02-03", None, "r8"), ("q4", 7, 2, "2026-02-04", None, "r8")] + R4 + [("f", 3, 5, "2026-04-01")] + TIT)
      == {"r8": ["q1", "q2", "q3"], None: ["q4"], "r4": ["s1", "s2"], "final": ["f"], "titulo": ["t1", "t2", "t3", "t4"]})
lleno = deduce(R8 + [(f"z{i}", 30 + 2 * i, 31 + 2 * i, f"2026-02-0{4 + i}", None, "r8") for i in range(3)] + R4 + [("f", 3, 5, "2026-04-01")] + TIT)
check("terminada: ni una más de las que caben en la ronda", lleno["r8"] == ["q1", "q2", "z0", "z1"], lleno)
r4 = [("a1", 1, 7, "2026-02-25"), ("a2", 5, 8, "2026-02-25"), ("a3", 3, 11, "2026-02-25"), ("a4", 6, 10, "2026-02-25")]
F16 = T["fases"][:3] + [{"id": "r8", "nivel": "principal", "partidas": 4}, {"id": "r16", "nivel": "principal", "partidas": 8}, T["fases"][-1]]
suelta = [("z", 1, 20, "2026-01-02")] + r4 + R4 + [("f", 3, 5, "2026-04-01")] + TIT
check("empezó con menos jugadores: una victoria suelta de antes no hace una ronda más", deduce(suelta, fases=F16).get("r16") is None and deduce(suelta, fases=F16)["r8"] == ["a1", "a2", "a3", "a4"]
      and deduce([suelta[0] + (None, "r16")] + suelta[1:], fases=F16)["r16"] == ["z"], deduce(suelta, fases=F16))

# fechas sin día o mal puestas y un resultado mal apuntado (copa de 8, final a una partida)
K8 = [{"id": "final", "nivel": "titulo", "al_mejor_de": 1}, {"id": "r4", "nivel": "principal", "partidas": 2}, {"id": "r8", "nivel": "principal", "partidas": 4}]
copa = [("q1", 1, 2, "1997"), ("q2", 3, 4, "1997-04-02"), ("q3", 5, 6, "1997-04-03"), ("q4", 7, 8, "1997-12-04"), ("s1", 1, 3, "1997-05-01"), ("s2", 5, 7, "1997-05-02"), ("f", 1, 5, "1997")]
check("sin fiarse de la fecha: quién perdió y cuánto ganó cada rival bastan", deduce(copa, fases=K8) == {"r8": ["q1", "q2", "q3", "q4"], "r4": ["s1", "s2"], "final": ["f"]}, deduce(copa, fases=K8))

# ── ediciones con otro formato (una liga), y reglas por sección ──
L = dict(T, fases=T["fases"] + [{"id": "liga", "nivel": "principal", "formato": True, "patron": r"\bleague\b(?! qualif)"}, {"id": "otras", "nivel": "preliminar", "patron": "exhibition"}],
         traducciones=[{"fuente": "gte", "seccion": "1st tournament", "ronda": "1st round", "fase": "r8"}])
for args, exp in [(("gte", "League", ""), ("liga", "", "")), (("kifubara", "", "League, Round 7"), ("liga", "", "Round 7")), (("kifubara", "", "League Qualifier, Round 1"), ("pre", "", "League Qualifier, Round 1")),
                  (("kifubara", "", "Exhibition game"), ("otras", "", "game")), (("gte", "1st tournament", "1st round"), ("r8", "", "1st round")), (("gte", "2nd tournament", "Semifinals"), ("r4", "", "Semifinals")),
                  (("kifubara", "", "Main Draw Semifinal"), ("r4", "", "Semifinal")), (("kifubara", "", "Challengers' Semi-final"), ("r4", "", "Challengers' Semi-final")), (("kifubara", "", "Challenge Game 2/3"), ("titulo", "", "Challenge Game 2/3"))]:
    check(f"otro formato, clasificar {args}", comp.clasificar(L, *args) == exp, comp.clasificar(L, *args))
g0 = lambda i, b, w, fase=None, **k: dict(id=i, b=b, w=w, gana=b, date="2026-01-01", fase=fase, dicen=None, pais="", nb="JP", nw="JP", visible=1, **k)
gs = [g0("l1", 1, 2, "liga"), g0("l2", 3, 1, "liga"), g0("l3", 2, 3), g0("p", 1, 9), g0("x", 1, 2, None, bn="Ana & Bea", wn="Cho & Dai")]
comp._deducir(gs, comp.del_cuadro(L), {f["id"]: f for f in L["fases"]}, False, {"liga"})
def ronda_llena(n):
    d = lambda i, dia, b, w, f: dict(id=i, date=dia, b=b, w=w, gana=b, fase=f, dicen=None, pais="", nb="JP", nw="JP", visible=1)
    gs = [d(f"g{i}", "2026-02-01", i, 50 + i, "r8") for i in range(n)] + [d("pre9", "2026-01-30", 9, 60, None), d("s1", "2026-02-02", 9, 1, "r4")]
    comp._hacia_atras(gs, ["r8", "r4"], {"r8": {"id": "r8", "nivel": "principal", "partidas": 4}, "r4": {"id": "r4", "nivel": "principal", "partidas": 2}})
    return next(g["fase"] for g in gs if g["id"] == "pre9")
check("con la ronda completa, la última victoria de quien entra directo es de la preliminar", (ronda_llena(4), ronda_llena(3)) == (None, "r8"), (ronda_llena(4), ronda_llena(3)))
dias = [("2011-08-01", 21), ("2011-08-24", 16), ("2011-08-25", 24), ("2011-10-04", 8), ("2011-10-05", 4)]
tg = [dict(id=f"{d}-{i}", date=d, visible=1, fase=None, dicen="r32", pais="", rd="") for d, n in dias for i in range(n)]
comp._grupos(tg, "grupos")
check("fase de grupos: la última tanda grande de días seguidos, no las preliminares ni los octavos", {g["date"] for g in tg if g["fase"] == "grupos"} == {"2011-08-24", "2011-08-25"})
check("en una liga no se deduce cuadro: lo de dentro es liga, lo demás preliminar, y las parejas aparte", [g["fase"] for g in gs] == ["liga", "liga", "liga", "pre", "otras"], [g["fase"] for g in gs])
check("en juego: la última partida no es la final", deduce(R8 + R4, True) == {None: ["q1", "q2", "s1", "s2"]})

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
check("partida que no está en el archivo (y otro torneo no cuenta)", "En una fuente y no en el archivo: 1" in t and "u3" in t and "u4" not in t.replace(TMP, ""), t)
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

# ── aplicar(): el catálogo ordenado por fases ──
import catalogo, importlib
DB = os.path.join(TMP, "aplicar", "archive.db"); CONF = os.path.join(TMP, "conf"); DAT = os.path.join(TMP, "aplicar")
os.makedirs(CONF); os.makedirs(os.path.join(DAT, "kifubara")); os.makedirs(os.path.join(DAT, "playgo", "torneos")); os.makedirs(os.path.join(DAT, "gte", "wr", "copa"))
db = sqlite3.connect(DB); db.executescript(kifu_build.SCHEMA)
for sl, nm in (("copa", "Copa vieja"), ("otro", "Otro"), ("rota", "Rota")):
    db.execute("INSERT INTO ar_tournaments (slug, name, kind) VALUES (?,?,'kifumaster')", (sl, nm))
db.execute("INSERT INTO ar_editions (id, tournament_slug, slug, label, ord) VALUES (1,'copa','1','1st',0), (2,'otro','1','1st',0), (3,'rota','1','1st',0)")
db.execute("INSERT INTO ar_sections (id, edition_id, event_name, ord) VALUES (1,1,'1st Copa Banco',0), (2,2,'1st Otro',0), (3,1,'1st World Copa',1), (4,3,'1st Rota',0)")
J = ["Ana", "Bea", "Cho", "Dai", "Eva", "Fei", "Gil"]
for i, (n, c) in enumerate(zip(J, ("KR", "CN", "KR", "JP", "KR", "KR", None)), 1):
    db.execute("INSERT INTO ar_players VALUES (?,?,?)", (i, n, c))
db.execute("INSERT INTO ar_players VALUES (8, 'Geal', NULL), (9, 'Zoe Martinez', 'KR'), (10, 'Zoe Martines', NULL), (11, 'Ana (2)', 'CN')")
def put(gid, b, w, d, res, sid=1, ed=1, fuente="kifumaster", vis=1, ev="1st Copa Banco"):
    db.execute("""INSERT INTO ar_games (id, event_name, date, black_id, white_id, result, edition_id, section_id, phase, ord, has_sgf, visible, first_seen, nivel, fuente)
                  VALUES (?,?,?,?,?,?,?,?,'',0,0,?,'x','principal',?)""", (gid, ev, d, b, w, res, ed, sid, vis, fuente))
put("p1", 5, 6, "2026-01-01", "B+R")                                  # nadie dice su fase: antes del cuadro y los dos coreanos → preliminar de Corea
put("p2", 1, 5, "2026-01-02", "B+R")                                  # kifubara: «Korean qualifier»
put("s1", 1, 2, "2026-02-01", "B+R"); put("s2", 3, 4, "2026-02-01", "W+R", sid=3, ev="1st World Copa")
put("f1", 1, 4, "2026-03-01", "B+R")                                  # nadie dice su fase: los dos ganaron la semifinal → final
put("f2", 4, 1, "2026-03-02", "W+R")                                  # PlayGo: «Final Game 2»
put("xx", 2, 3, "2026-03-05", "B+R")                                  # ni las fuentes ni el cuadro lo aclaran
put("oc", 2, 3, "2026-01-05", "B+R", vis=0)                           # oculta
put("o1", 1, 3, "2026-04-01", "B+R", sid=2, ed=2, ev="1st Otro"); put("o2", 10, 3, "2026-04-02", "B+R", sid=2, ed=2, fuente="gte"); put("o3", 9, 3, "2026-04-03", "B+R", sid=2, ed=2)
put("r1", 1, 3, "2026-07-04", "B+R", sid=4, ed=3)
db.execute("INSERT INTO ar_player_aliases VALUES ('Ana', 11, 'canonical')")
db.execute("UPDATE ar_tournaments SET en_curso = 1, gte_cerrada = 1 WHERE slug = 'copa'")
conf = {"torneo": "copa", "nombre": "Copa", "nombre_local": "코파", "playgo": ["Copa Banco"], "buscar": "copa", "cuadro": 4, "otros_nombres": ["La Copa"], "historia": ["Una copa."],
        "ficha": [{"campo": "Time", "valor": "1 h", "fuente": "web", "fecha": "2026-01-01"}, {"campo": "Prizes", "valor": "10"}],
        "ediciones": {"1": [{"campo": "Prizes", "valor": "20"}]},
        "fases": [{"id": "final", "nombre": "Final", "nivel": "titulo", "al_mejor_de": 3}, {"id": "r4", "nombre": "Semifinals", "nivel": "principal", "partidas": 2},
                  {"id": "pre", "nombre": "Preliminary", "nivel": "preliminar", "por_pais": True}]}
json.dump(conf, open(os.path.join(CONF, "copa.json"), "w")); json.dump(dict(conf, torneo="rota", nombre="No", nombre_local=None, ediciones={"9": [{"campo": "x", "valor": "y"}]}), open(os.path.join(CONF, "rota.json"), "w"))   # falla a medias
db.execute("UPDATE ar_editions SET date_from = '2020-01-01', date_to = '2030-01-01'")
with open(os.path.join(DAT, "kifubara", "games.tsv"), "w", encoding="utf-8") as f:
    f.write("uuid\tnegras\tblancas\tfecha\ttorneo\tronda\tresultado\tleida\n")
    f.write("k1\tAna\tEva\t2026-01-03\tKB Copa\tKorean qualifier\tB+R\t\n")                          # un día de diferencia
    f.write("k2\tAna\tCho\t2026-04-03\tNational Squad Training\t\tB+R\t\nk3\tBea\tDai\t2026-04-03\tOpen Copa\t\tB+R\t\n")
pgt = lambda fn, en, ko, gs: json.dump({"tournament": {"slug": fn, "name_i18n": {"en": en, "ko": ko}}, "games": [
    {"played_on": d, "black": {"name": b}, "white": {"name": w}, "round_i18n": {"en": r}} for b, w, d, r in gs]}, open(os.path.join(DAT, "playgo", "torneos", fn + ".json"), "w"))
pgt("a", "2026 Copa Banco", "제1회 코파", [("Dai", "Ana", "2026-03-02", "Final Game 2")])
pgt("b", "Sin Parecido", "x", [("Ana", "Bea", "2026-02-01", "R1"), ("Cho", "Dai", "2026-02-01", "R1")])     # no se parece, pero trae dos partidas nuestras
pgt("c", "Torneo Ajeno", "x", [("Ana", "Bea", "2026-09-01", "R1")])
open(os.path.join(DAT, "gte", "wr", "copa", "1.html"), "w", encoding="utf-8").write('''<main><article><h2>1st Copa</h2><section><h3>Tournament table</h3>
<aside class="note"><div class="note-title bold">Tournament member;</div><div class="note-description"><span class="note-description-country">Korea;</span>
<span class="note-description-member">Ana(9d), Cho(9d)</span><span class="note-description-country">Vietnum;</span><span class="note-description-member">Bea(5d)</span></div></aside></section>
<section><h3>Preliminary tournament of Korea</h3><table class="inner-table"><tr><th>Players</th><th>1st round</th><th>Final</th></tr>
<tr><td>Ana(9d)</td><td rowspan="2"><span class="tournament-result"><span class="tournament-result-item">Ana</span></span></td>
<td rowspan="3"><span class="tournament-result"><span class="tournament-result-item">Ana</span><span class="tournament-result-item">2026-01-02</span></span></td></tr>
<tr><td>Fei(5d)</td></tr><tr><td>Eva(5d)</td><td></td></tr></table>
<aside class="note"><div class="note-title">Seeded players;</div><div class="note-description"><span class="note-description-history">Cho(9d), Dai(9d)</span></div>
<div class="note-title">History;</div><div class="note-description"><span class="note-description-history">2026-01-01 Table was created.</span></div></aside></section></article></main>''')
gp = importlib.reload(ci.gp)
check("GtE: participantes por país, quién avanza sin resultado y cabezas de serie", gp.parse_participantes(open(os.path.join(DAT, "gte", "wr", "copa", "1.html")).read())
      == {"Ana": {"pais": "Korea", "forma": "qualified"}, "Cho": {"pais": "Korea", "forma": "seed"}, "Bea": {"pais": "Vietnum", "forma": ""}, "Dai": {"pais": "", "forma": "seed"}})
av = []
usadas, sin_espiar = set(), {}
for f_ in ("_partir", "_mudar", "_dobles", "_completar", "_resultados", "_homonimos", "_quien_sigue"):
    sin_espiar[f_] = getattr(comp, f_)
    setattr(comp, f_, lambda *a, f_=f_: (usadas.add(f_), sin_espiar[f_](*a))[1])
n = comp.aplicar(db, DAT, av.append, {"etiquetas": {"s1": ("Tournament table", "1st round"), "s2": ("Tournament table", "Semifinals")}, "ediciones": {("wr/copa", "1"): 1},
                                      "avisos": [("ganador", None, None, "s1", "x")]}, {"KB Copa": ("copa", True)}, CONF)
db.commit()
q = lambda sql: db.execute(sql).fetchall()
secs = q("SELECT s.event_name, s.tipo, g.id, g.nivel, g.ronda FROM ar_sections s JOIN ar_games g ON g.section_id = s.id WHERE s.edition_id = 1 ORDER BY s.ord, g.ord")
for f_, g_ in sin_espiar.items():
    setattr(comp, f_, g_)
check("aplicar: pasa por todos los pasos", usadas == set(sin_espiar), set(sin_espiar) - usadas)
check("secciones por fase, de la final hacia abajo: GtE, otras fuentes, cuadro y país", secs == [
    ("Final", "titulo", "f1", "titulo", "Game 1"), ("Final", "titulo", "f2", "titulo", "Game 2"), ("Semifinals", "cuadro", "s1", "principal", "Semifinals"),
    ("Semifinals", "cuadro", "s2", "principal", "Semifinals"), ("Preliminary · Korea", "cuadro", "p1", "preliminar", None), ("Preliminary · Korea", "cuadro", "p2", "preliminar", None),
    ("Unsorted", "cuadro", "xx", "preliminar", None)], secs)
check("sin secciones viejas; la oculta, sin sección; el torneo sin configurar, igual", q("SELECT COUNT(*) FROM ar_sections WHERE edition_id = 1") == [(4,)]
      and q("SELECT section_id FROM ar_games WHERE id = 'oc'") == [(None,)] and q("SELECT section_id, nivel, ronda FROM ar_games WHERE id = 'o1'") == [(2, "principal", None)])
check("las fechas de la edición, de sus partidas visibles", q("SELECT date_from, date_to FROM ar_editions WHERE id = 1") == [("2026-01-01", "2026-03-05")])
check("configuración que falla a medias: se avisa y ese torneo se queda como estaba", q("SELECT name FROM ar_tournaments WHERE slug = 'rota'") == [("Rota",)]
      and q("SELECT COUNT(*) FROM ar_phases WHERE tournament_slug = 'rota'") == [(0,)] and n["configuradas"] == 1 and len(av) == 1 and "rota.json" in av[0] and q("SELECT section_id FROM ar_games WHERE id = 'r1'") == [(4,)], (n, av))
noms = {(a, b) for a, b in q("SELECT fuente, nombre FROM ar_tournament_names WHERE tournament_slug = 'copa'")}
check("nombres sin número de edición, de todas las fuentes", noms == {("kifumaster", "Copa Banco"), ("kifumaster", "World Copa"), ("kifubara", "KB Copa"), ("playgo", "Copa Banco"),
      ("playgo", "코파"), ("nuestro", "Copa"), ("nuestro", "코파"), ("otros", "La Copa")}, noms)
w = {}
for a, b, c_ in q("SELECT tipo, game_id, detalle FROM ar_warnings"):
    w.setdefault(a, []).append((b, c_))
check("avisos: sin fase, nombres nuevos (parecido y por sus partidas), entrenamiento, jugador parecido, ganador", [x[0] for x in w.get("sin_fase", [])] == ["xx"]
      and sorted(x[1].split("«")[1].split("»")[0] for x in w["nombre_nuevo"]) == ["Open Copa", "Sin Parecido"] and [x[0] for x in w["entrenamiento"]] == ["o1"]
      and [x[1] for x in w["jugador_parecido"]] == ["Zoe Martines (1 partidas) ¿es Zoe Martinez?"] and len(w["ganador"]) == 1 and set(w) == {"sin_fase", "nombre_nuevo", "entrenamiento", "jugador_parecido", "ganador", "config"}, w)
check("participantes: país de GtE (con su errata) o el nuestro; forma", q("SELECT player_id, pais, forma FROM ar_participants ORDER BY 1")
      == [(1, "Korea", "qualified"), (2, "Vietnam", None), (3, "Korea", "seed"), (4, "Japan", "seed")], q("SELECT * FROM ar_participants"))
check("fases esperadas en la base de datos", q("SELECT fase, min_partidas, max_partidas FROM ar_phases ORDER BY ord") == [("final", 2, 3), ("r4", 2, 2), ("pre", None, None)])
check("sin_edicion", [comp.sin_edicion(x) for x in ("2nd World Qixian Cup China", "2026 Shinhan Bank Cup", "제2회 신한은행배", "第2届新韩银行杯", "Samsung Cup")]
      == ["World Qixian Cup China", "Shinhan Bank Cup", "신한은행배", "新韩银行杯", "Samsung Cup"])

# cuadro incompleto o imposible
def otra_vez():
    for tb in ("ar_warnings", "ar_phases", "ar_tournament_info", "ar_participants", "ar_tournament_names"):
        db.execute("DELETE FROM " + tb)
    db.execute("UPDATE ar_games SET nivel = 'principal', ronda = NULL")
    comp.aplicar(db, DAT, av.append, {"etiquetas": {"s1": ("Tournament table", "1st round"), "s2": ("Tournament table", "Semifinals"), "f1": ("Tournament table", "Final 1st round")},
                                      "ediciones": {}}, {"KB Copa": ("copa", True)}, CONF)
    return {t_: d for t_, d in q("SELECT tipo, detalle FROM ar_warnings WHERE tournament_slug = 'copa'")}
json.dump(dict(conf, no_es=["2nd Open Copa", "Sin Parecido"]), open(os.path.join(CONF, "copa.json"), "w"))
nn_ = [(t_, d) for t_, d in q("SELECT tipo, detalle FROM ar_warnings WHERE tournament_slug = 'copa'") if t_ == "nombre_nuevo"] if otra_vez() is not None else None
json.dump(conf, open(os.path.join(CONF, "copa.json"), "w"))
check("no_es: los nombres ya mirados (sin el número de edición) no vuelven a avisar", nn_ == [] and len([1 for t_, d in q("SELECT tipo, detalle FROM ar_warnings WHERE tournament_slug = 'copa'") if t_ == "nombre_nuevo"]) == 0 and len([x for x in otra_vez() if x == "nombre_nuevo"]) == 1, nn_)
db.execute("UPDATE ar_games SET result = 'W+R' WHERE id = 's1'")
check("aviso: en la final sin ganar la semifinal", "en Final sin ganar" in otra_vez().get("cuadro", ""))
db.execute("UPDATE ar_games SET visible = 0 WHERE id = 's1'")
check("aviso: faltan partidas en una ronda ya pasada", otra_vez().get("faltan") == "Semifinals: 1 de 2")
db.execute("UPDATE ar_games SET visible = 1, result = 'B+R' WHERE id = 's1'"); db.commit()
otra_vez(); db.commit()

# ── huecos: partidas de kifubara que no tenemos, jugadores repartidos en dos y resultados al revés ──
hb = sqlite3.connect(":memory:")
hb.executescript("""CREATE TABLE ar_tournaments (slug TEXT, kind TEXT); CREATE TABLE ar_editions (id INTEGER, slug TEXT, label TEXT, tournament_slug TEXT);
CREATE TABLE ar_games (id TEXT PRIMARY KEY, event_name TEXT, date TEXT, black_id INT, white_id INT, result TEXT, edition_id INT, section_id INT, phase TEXT, ord INT, has_sgf INT, sgf_path TEXT,
 visible INT, first_seen TEXT, nivel TEXT, fuente TEXT, kifubara TEXT, ronda TEXT);
INSERT INTO ar_tournaments VALUES ('copa', 'individual'), ('otros-x', 'otros'), ('otra', 'individual');
INSERT INTO ar_editions VALUES (1, '1', '1st', 'copa'), (2, '2', '2nd', 'copa'), (9, 'x', 'x', 'otros-x'), (8, '1', '1st', 'otra');""")
NOM = dict(enumerate("Ana Bea Cho Dai Eva Fei Gil Hugo Iris".split(), 1))
class Ids:
    def __call__(self, n): return frozenset(i for i, x in NOM.items() if x == n)
    def parejas(self, a, b): return {frozenset((x, y)) for x in self(a) for y in self(b)}
def pon(i, d, b, w, r, e, vis=1, nivel="principal"):
    hb.execute("INSERT INTO ar_games (id, date, black_id, white_id, result, edition_id, visible, nivel, sgf_path, has_sgf) VALUES (?,?,?,?,?,?,?,?,'viejo',1)", (i, d, b, w, r, e, vis, nivel))
# 1.ª edición: termina en mayo; la 2.ª empieza en abril, cuando la 1.ª aún no ha jugado el título. Una fecha suelta de otro año en la 1.ª
for x in [("a1", "2025-02-01", 1, 2, "B+R", 1), ("a2", "2025-02-01", 3, 4, "B+R", 1), ("a3", "2025-05-01", 1, 3, "B+R", 1), ("a9", "2019-01-01", 6, 7, "B+R", 1),
          ("b1", "2025-04-20", 1, 5, "B+R", 2), ("b2", "2025-04-25", 3, 6, "B+R", 2), ("b3", "2025-04-28", 2, 4, "B+R", 2), ("b4", "2025-12-01", 1, 3, "B+R", 2),
          ("h1", "2025-03-02", 4, 1, "W+R", 9, 0), ("o1", "2025-03-03", 2, 3, "W+R", 8)]:
    pon(*x)
HC = {"torneo": "copa", "nombre": "Copa", "cuadro": 4, "fases": [{"id": "titulo", "nombre": "T", "nivel": "titulo", "al_mejor_de": 3}, {"id": "final", "nombre": "F", "nivel": "principal", "partidas": 1},
      {"id": "r4", "nombre": "S", "nivel": "principal", "partidas": 2}, {"id": "pre", "nombre": "P", "nivel": "preliminar"}], "traducciones": []}
def fila(u, d, b, w, rd, r="B+R"): return {"uuid": u, "fecha": d, "negras": NOM.get(b, b), "blancas": NOM.get(w, w), "ronda": rd, "resultado": r}
def jugadas(): return [dict(zip(("id", "date", "b", "w", "result", "eid", "kifubara", "nivel", "bn", "wn"), (*r, NOM[r[2]], NOM[r[3]]))) for r in
                       hb.execute("SELECT id, date, black_id, white_id, result, edition_id, kifubara, nivel FROM ar_games WHERE edition_id IN (1, 2) ORDER BY date, id")]
FILAS = [fila("k-a1", "2025-02-02", 1, 2, "Semi-final"), fila("k-t3", "2025-05-09", 3, 1, "Final, Game 3", "W+2.5"), fila("k-h1", "2025-03-02", 4, 1, "Semi-final"), fila("k-o1", "2025-03-03", 2, 3, "Semi-final"),
         fila("k-pre", "2025-03-04", 1, 4, "Preliminary"), fila("k-ene", "2026-01-01", 3, 5, "Semi-final"), fila("k-des", "2025-02-03", 1, "Zoe", "Semi-final"), fila("k-dob", "2025-02-05", 4, 2, "Losers' Section, Semi-final"),
         fila("k-lejos", "2019-01-20", 6, 1, "Semi-final")]
gm_ = jugadas()
par_ = comp._emparejar(FILAS, gm_, Ids())
check("emparejar: la misma pareja con un día de diferencia es la misma partida", par_["k-a1"] == "a1", par_)
check("emparejar: fechas lejanas de la misma temporada, en orden, y cada partida una vez", comp._emparejar([fila("u1", "2025-06-10", 1, 3, ""), fila("u2", "2025-02-10", 1, 2, ""), fila("u3", "2025-02-11", 1, 2, "")], gm_, Ids())
      == {"u1": "a3", "u2": "a1"}, comp._emparejar([fila("u1", "2025-06-10", 1, 3, ""), fila("u2", "2025-02-10", 1, 2, ""), fila("u3", "2025-02-11", 1, 2, "")], gm_, Ids()))
par_ = {"k-a1": "a1"}
nue, tra = comp._completar(hb, HC, gm_, FILAS, par_, Ids(), {}, TMP)
hay = dict(hb.execute("SELECT id, edition_id FROM ar_games WHERE id LIKE 'k%' OR id IN ('h1', 'o1')"))
check("completar: la del título va a la edición que acaba, no a la que está empezando", hay.get("kt3") == 1 and "kt3" in nue, (hay, nue))
check("completar: la que no se sabía de qué torneo era se trae, visible; la de otro torneo se queda", hay["h1"] == 1 and hay["o1"] == 8 and set(tra) == {"h1"}
      and hb.execute("SELECT visible, kifubara FROM ar_games WHERE id = 'h1'").fetchone() == (1, "k-h1") and tra["h1"][:3] == (9, None, 0), (hay, tra))
check("completar: ni preliminares, ni 1 de enero (sin fecha), ni jugadores desconocidos, ni cuadros de doble eliminación, ni cerca de una fecha suelta", set(hay) == {"kt3", "h1", "o1"}, hay)
check("completar: en una edición abierta, nada", comp._completar(hb, HC, jugadas(), [fila("k-n", "2025-05-20", 3, 1, "Final, Game 2")], {}, Ids(), {1, 2}, TMP) == (set(), {}))
pon("t1", "2025-05-12", 3, 1, "B+R", 1, nivel="titulo")
rep_ = lambda f, n, b: comp._completar(hb, HC, jugadas(), [fila("k-t1", "2025-05-11", n, b, "Title Match 1"), fila("k-rep", f, n, b, "Final, Game 1")], {"k-t1": "t1"}, Ids(), {}, TMP)[0]
check("completar: la misma final dos veces en kifubara, corrida un día: la del día que ya tenemos no entra; otro día, sí", (rep_("2025-05-12", 3, 1), rep_("2025-05-13", 3, 1)) == (set(), {"krep"}))
hb.execute("DELETE FROM ar_games WHERE id IN ('t1', 'krep')")
pon("c1", "2026-09-10", 7, 8, "B+R", 2, nivel="titulo"); pon("c2", "2026-09-08", 8, 7, None, 9, 0)
n3_, t3_ = comp._completar(hb, HC, jugadas(), [fila("k-c1", "2026-09-10", 7, 8, "Final, Game 2"), fila("k-c2", "2026-09-08", 8, 7, "Final, Game 1")], {"k-c1": "c1"}, Ids(), {}, TMP)
check("completar: la partida que falta de una final va con las otras de esos dos, aunque sea meses después del resto", set(t3_) == {"c2"} and hb.execute("SELECT edition_id FROM ar_games WHERE id = 'c2'").fetchone() == (2,), (n3_, t3_))
hb.execute("DELETE FROM ar_games WHERE id IN ('c1', 'c2')")
pon("t2", "2025-05-12", 3, 1, "B+R", 9, 0)
n2_, t2_ = comp._completar(hb, HC, jugadas(), [fila("k-t1", "2025-05-11", 3, 1, "Title Match 1"), fila("k-rep", "2025-05-12", 3, 1, "Final, Game 1")], {"k-t3": "kt3"}, Ids(), {}, TMP)
check("completar: …tampoco si la nuestra se acaba de traer de «otros»", (n2_, set(t2_)) == (set(), {"t2"}), (n2_, t2_))
hb.execute("DELETE FROM ar_games WHERE id IN ('t2', 'krep')")
pon("sr", "2025-02-07", 2, 5, None, 1)
gm_ = jugadas()
comp._resultados(hb, [fila("r1", "2025-02-07", 5, 2, "", "B+3.5")], {"r1": "sr"}, gm_, Ids())
check("resultado que falta, de kifubara, con los colores al revés", hb.execute("SELECT result FROM ar_games WHERE id = 'sr'").fetchone() == ("W+3.5",))
HC8 = dict(HC, cuadro=8, fases=HC["fases"][:3] + [{"id": "r8", "nombre": "Q", "nivel": "principal", "partidas": 4}] + HC["fases"][3:])
F8 = [fila("k-fin", "2025-05-01", 1, 3, "Challengers' Final"), fila("k-x8", "2025-04-15", 4, 5, "Semi-final")]
comp._completar(hb, HC8, jugadas(), F8, {"k-fin": "a3"}, Ids(), {}, TMP)
check("completar: una semifinal va a la edición cuya final viene después, aunque la siguiente tenga más partidas esos días", hb.execute("SELECT edition_id FROM ar_games WHERE id = 'kx8'").fetchone() == (1,))
comp._completar(hb, HC8, jugadas(), [F8[0], fila("k-nj", "2025-03-20", 7, 8, "Semi-final")], {"k-fin": "a3"}, Ids(), {}, TMP)
check("completar: si la fecha dice la edición, entra aunque ninguno de los dos salga aún en ella", hb.execute("SELECT edition_id FROM ar_games WHERE id = 'knj'").fetchone() == (1,))
comp._completar(hb, HC, jugadas(), [fila("k-t4", "2025-05-03", 3, 1, "Final, Game 4")], {"k-fin": "a3"}, Ids(), {}, TMP)
check("completar: la siguiente de la misma final entra aunque la anterior, ya emparejada, sea de dos días antes", hb.execute("SELECT edition_id FROM ar_games WHERE id = 'kt4'").fetchone() == (1,))
def jug(i, d, b, w, gana, fase=None, nom=None): return dict(id=i, date=d, b=b, w=w, gana=gana, fase=fase, visible=1, nivel="principal", result="B+R" if gana == b else "W+R", bn=(nom or {}).get(b, f"j{b}"), wn=(nom or {}).get(w, f"j{w}"))
LEE = {7: "Lee Jihyun", 8: "Lee Jihyun (m)"}
hg = [jug("x1", "2025-01-01", 7, 1, 7, nom=LEE), jug("x2", "2025-01-02", 8, 2, 8, nom=LEE), jug("x3", "2025-01-03", 3, 7, 3, nom=LEE)]
comp._homonimos(hb, hg, ["r8", "r4", "final"])
check("dos con el mismo nombre que entre los dos pierden una vez: es uno", hg[1]["b"] == hg[1]["gana"] == 7, hg)
hg = [jug("x1", "2025-01-01", 7, 1, 1, nom=LEE), jug("x2", "2025-01-02", 8, 2, 2, nom=LEE)]
comp._homonimos(hb, hg, ["r8", "r4", "final"])
check("si pierden los dos, son dos", hg[1]["b"] == 8)
def sigue(dicen, **k):
    gs = [jug("m1", "2025-01-01", 1, 2, 1, "r4"), jug("m2", "2025-01-01", 3, 4, 3, "r4"), jug("m3", "2025-01-09", 2, 3, 3, "final")]
    a, b = comp._quien_sigue(gs, ["r4", "final"], {"r4": k, "final": {}}, dicen)
    return [g["id"] for g in a], [g["id"] for g in b], gs[0]["result"], gs[0]["gana"]
check("quien pierde sigue y otra fuente dice que ganó: el resultado se da la vuelta", sigue({"m1": {2}}) == (["m1"], [], "W+R", 2), sigue({"m1": {2}}))
check("sin otra fuente, solo se avisa; y a varias partidas no dice nada", sigue({"m1": {1}}) == ([], ["m1"], "B+R", 1) and sigue({}, al_mejor_de=3)[:2] == ([], []))
check("encaja: cuenta quien viene de ganar; con una ronda vacía en medio, nada", comp._encaja([jug("a", "", 1, 2, 1, "r8"), jug("b", "", 1, 3, 1, "r4"), jug("c", "", 1, 5, 1, "final")], ["r8", "r4", "final"]) == (2, 3)
      and comp._encaja([jug("a", "", 1, 2, 1, "r8"), jug("c", "", 1, 5, 1, "final")], ["r8", "r4", "final"]) == (0, 0))
hb.close()

# ── ediciones vecinas, series partidas y dos partidas en la misma ronda ──
import datetime as dt
Dd = dt.date.fromisoformat
CI = [(Dd("2015-02-05"), 53), (Dd("2016-01-28"), 54), (Dd("2017-01-26"), 55)]
check("edición de una partida: la del cuadro que acaba después", comp._edicion_de(CI, Dd("2014-12-25"), False) == 53 and comp._edicion_de(CI, Dd("2015-10-01"), True) == 54)
check("edición: en la primera ronda, a menos de un mes de la final no está claro; en las demás, sí", comp._edicion_de(CI, Dd("2015-01-20"), True) is None and comp._edicion_de(CI, Dd("2015-01-22"), False) == 53)
check("edición: recién acabada una (fecha de grabación y de emisión), o a más de trece meses, no se sabe", comp._edicion_de(CI, Dd("2015-03-01"), False) is None and comp._edicion_de(CI, Dd("2013-10-01"), True) is None)
mb = sqlite3.connect(":memory:")
mb.execute("CREATE TABLE ar_games (id TEXT, edition_id INT, section_id INT)")
def mg(i, d, b, w, e, nivel="principal"):
    mb.execute("INSERT INTO ar_games VALUES (?, ?, 7)", (i, e)); return dict(id=i, date=d, b=b, w=w, eid=e, nivel=nivel, result="B+R", kifubara="u-" + i)
MG = [mg("s1", "2025-01-10", 1, 2, 1), mg("f1", "2025-02-05", 1, 3, 1), mg("s2", "2024-12-20", 3, 4, 2), mg("q2", "2025-10-01", 5, 6, 2), mg("f2", "2026-02-05", 5, 7, 2), mg("gte", "2024-12-20", 8, 9, 2),
      *[mg(f"p{i}", f"2024-0{i}-05", i, 9, 1, "preliminar") for i in range(5, 9)], *[mg(f"r{i}", f"2025-0{i}-05", i, 9, 2, "preliminar") for i in range(5, 9)], mg("vieja", "2024-06-01", 1, 9, 3, "preliminar"),
      *[mg(f"z{i}", f"2027-0{i}-05", i, 9, 3, "preliminar") for i in range(5, 9)]]
MF = [fila("u-" + i, next(g["date"] for g in MG if g["id"] == i), 1, 2, rd) for i, rd in (("s1", "Semi-final"), ("s2", "Semi-final"), ("gte", "Semi-final"), ("q2", "Semi-final"), ("f1", "Challengers' Final"), ("f2", "Challengers' Final"))]
mp = {r["uuid"]: r["uuid"][2:] for r in MF}
mc = comp._cierres(HC, MG, MF, mp)
check("cierres: la decisión del aspirante de cada edición", mc == [(Dd("2025-02-05"), 1), (Dd("2026-02-05"), 2)], mc)
comp._mudar(mb, HC, MG, MF, mp, mc, set(), {"gte": 1})
donde = dict(mb.execute("SELECT id, edition_id FROM ar_games"))
check("mudar: la semifinal archivada en la edición siguiente vuelve a la suya; lo de GtE y lo que está bien no se toca", (donde["s2"], donde["s1"], donde["q2"], donde["gte"]) == (1, 1, 2, 2), donde)
check("mudar: una preliminar de tres años antes, a la edición que las jugaba entonces", donde["vieja"] == 1 and donde["z5"] == 3 and donde["r5"] == 2, donde)
MG2 = [g for g in MG if g["id"] != "f1"]
check("cierres: si no tenemos la final, la que da kifubara", comp._cierres(HC, MG2, MF, {k: v for k, v in mp.items() if v != "f1"})[0] == (Dd("2025-02-05"), 1))
# ediciones sin ninguna fecha (o que la fuente no tiene): sus finales están en kifubara
VG = [dict(id="o1", date="2015-08-01", b=1, w=2, eid=28, nivel="titulo", kifubara=None), dict(id="o2", date="2019-09-22", b=1, w=3, eid=32, nivel="titulo", kifubara=None)]
VF = [fila("v1", "2017-01-12", 4, 5, "Challengers' Final"), fila("v1t", "2017-07-01", 5, 1, "Final, Game 1"), fila("v2", "2018-08-03", 4, 6, "Challengers' Final"), fila("v0", "2014-01-01", 4, 6, "Challengers' Final"), fila("v00", "2014-02-02", 4, 6, "Challengers' Final")]
cie = lambda orden: comp._cierres(HC, VG, VF, {}, orden)
check("cierres: tantas finales sueltas como ediciones sin fecha entre dos que la tienen, en orden (el título, con su aspirante)", cie([27, 28, 29, 31, 32])
      == [(Dd("2014-02-02"), 27), (Dd("2015-08-01"), 28), (Dd("2017-01-12"), 29), (Dd("2018-08-03"), 31), (Dd("2019-09-22"), 32)], cie([27, 28, 29, 31, 32]))
check("cierres: si no hay tantas, la final es de una edición que no tenemos, y sus partidas no se meten en la vecina", cie([28, 29, 32])[1:4] == [(Dd("2015-08-01"), 28), (Dd("2017-01-12"), None), (Dd("2018-08-03"), None)]
      and comp._edicion_de(cie([28, 29, 32]), Dd("2018-05-16"), False) is None)
check("edición nueva: el título, para la de su aspirante, solo si no teníamos nada de ella", (comp._edicion_nueva(cie([28, 29, 31, 32]), Dd("2017-03-06"), {29}), comp._edicion_nueva(cie([28, 29, 31, 32]), Dd("2017-03-06"), {31}),
      comp._edicion_nueva(cie([28, 29, 31, 32]), Dd("2018-01-06"), {29})) == (29, None, None))
pb = sqlite3.connect(":memory:")
pb.executescript("""CREATE TABLE ar_tournaments (slug TEXT, kind TEXT); CREATE TABLE ar_editions (id INTEGER PRIMARY KEY, tournament_slug TEXT, slug TEXT, label TEXT, ord INT, UNIQUE(tournament_slug, slug));
CREATE TABLE ar_games (id TEXT, edition_id INT, section_id INT, visible INT, nivel TEXT, date TEXT, sgf_path TEXT);
INSERT INTO ar_tournaments VALUES ('q', 'promocionado'), ('otros-q', 'otros'); INSERT INTO ar_editions VALUES (1, 'q', '3', '3', 0), (2, 'otros-q', '2', '2', 0);
INSERT INTO ar_games VALUES ('v', 1, 5, 1, 'titulo', '2001-07-01', 'q/3/v.sgf'), ('n', 1, 5, 1, 'titulo', '2018-11-13', 'q/3/n.sgf'), ('dup', 1, 5, 0, 'titulo', '2001-07-01', 'q/3/dup.sgf'), ('o', 2, 5, 0, NULL, '2014-09-23', NULL);""")
PC = {"torneo": "q", "partir": [{"de": ["q", "3"], "hasta": "2004-12-31", "a": "3-2001", "nombre": "3 (2001)"}, {"de": ["otros-q", "2"], "a": "2-2014", "nombre": "2 (2014)"}, {"a": "4", "nombre": "4th"}], "orden": ["4", "3", "2-2014", "3-2001"]}
comp._partir(pb, PC); comp._partir(pb, PC)
check("partir: cada serie en su edición, en orden; lo de «otros» se ve y lo oculto sigue oculto; repetirlo no cambia nada",
      pb.execute("SELECT g.id, e.slug, e.label, e.ord, g.visible FROM ar_games g JOIN ar_editions e ON e.id = g.edition_id ORDER BY g.id").fetchall()
      == [("dup", "3-2001", "3 (2001)", 3, 0), ("n", "3", "3", 1, 1), ("o", "2-2014", "2 (2014)", 2, 1), ("v", "3-2001", "3 (2001)", 3, 1)]
      and pb.execute("SELECT label, ord FROM ar_editions WHERE slug = '4'").fetchall() == [("4th", 0)], pb.execute("SELECT * FROM ar_games").fetchall())
check("partir: la que viene de un oculto de «otros» tiene ruta de SGF (en su edición nueva); las demás conservan la suya",
      pb.execute("SELECT id, sgf_path FROM ar_games ORDER BY id").fetchall() == [("dup", "q/3/dup.sgf"), ("n", "q/3/n.sgf"), ("o", "q/2-2014/o.sgf"), ("v", "q/3/v.sgf")])
def dobles(dia, **k):
    gs = [jug(f"d{i}", "2001-06-12", 10 + i, 20 + i, 10 + i, "r8") for i in range(4)] + [jug("x", dia, 10, 30, 30, "r8")]
    comp._dobles(gs, ["r8"], {"r8": k}); return gs[-1]["fase"], gs[0]["fase"]
check("nadie juega dos veces una ronda: la de tres meses después se queda sin fase; la del día siguiente, o al mejor de tres, no se toca",
      (dobles("2001-09-08"), dobles("2001-06-13"), dobles("2001-09-08", al_mejor_de=3)) == ((None, "r8"), ("r8", "r8"), ("r8", "r8")))

# ── liga + título (Kisei, Meijin) ──
def tg(i, d, b, w, res, fase="titulo", eid=1): return dict(id=i, date=d, b=b, w=w, result=res, fase=fase, visible=1, eid=eid)
FT = {"titulo": {"id": "titulo", "al_mejor_de": 7}, "liga": {"id": "liga"}}
rep = comp._repetidas([tg("a", "2025-09-23", 1, 2, "W+R"), tg("kb", "2025-09-22", 1, 2, "W+R"), tg("kb2", "2025-10-01", 1, 2, "W+R"), tg("kb3", "2025-09-24", 2, 1, "W+R")], FT, {"kb", "kb2", "kb3"})
check("serie: la de kifubara igual que una nuestra (colores y resultado) a una semana es la misma", [g["id"] for g in rep] == ["kb"], rep)
class _Con:
    def __init__(s): s.q = []
    def execute(s, *a): s.q.append(a)
ser = {1: [tg("v1", "2014-01-11", 1, 2, "B+R", eid=1), tg("v2", "2014-02-26", 2, 1, "B+R", eid=1)],
       2: [tg("s", "2014-03-12", 2, 1, "B+R", eid=2), tg("n1", "2015-01-15", 2, 1, "B+R", eid=2), tg("n2", "2015-02-20", 1, 2, "B+R", eid=2)]}
comp._series_sueltas(_Con(), {"fases": [{"id": "titulo", "al_mejor_de": 7}]}, ser)
check("serie: la partida suelta a dos semanas de la serie de la edición anterior es de esa", [g["id"] for g in ser[1]] == ["v1", "v2", "s"] and ser[2][0]["id"] == "n1", ser)
FL = {f["id"]: f for f in [{"id": "titulo"}, {"id": "liga", "formato": True}, {"id": "dan", "formato": True}, {"id": "pre"}]}
gs = [g0("d1", 1, 2, "dan"), g0("d2", 2, 3, "dan"), g0("u", 1, 3)]
comp._deducir(gs, ["titulo"], FL, False, {"liga", "dan"})
check("otro formato sin liga (Kisei antiguo): lo que nadie aclara es de la previa", gs[2]["fase"] == "pre", gs)
lg = [g0(f"l{a}{b}", a, b, "liga", de="kifubara") for a in range(1, 6) for b in range(a + 1, 6)] + [g0("x", 1, 9, "liga", de="archivo"), g0("y", 1, 2, "liga", de="archivo")]
comp._deducir(lg, ["titulo"], FL, False, {"liga"})
check("liga: la que solo pone kifumaster entre uno de la liga y otro que no juega más es de la previa", [g["fase"] for g in lg[-2:]] == ["pre", "liga"], lg[-2:])

FD = {f["id"]: f for f in [{"id": "titulo"}, {"id": "ganadores", "formato": True}, {"id": "perdedores", "formato": True}, {"id": "pre"}]}
dd = lambda i, d, b, w, fase=None: dict(g0(i, b, w, fase), date=d)
gs = [dd("w1", "2026-03-01", 1, 2), dd("w2", "2026-03-01", 3, 4), dd("l1", "2026-03-05", 2, 4, "perdedores"), dd("w3", "2026-03-06", 1, 3, "ganadores"), dd("l2", "2026-03-10", 2, 3), dd("x", "2026-03-11", 1, 2)]
comp._deducir(gs, ["titulo"], FD, False, {"ganadores", "perdedores"})
check("doble eliminación: hasta que pierde, en el de ganadores; si los dos ya perdieron, en el de perdedores", [g["fase"] for g in gs] == ["ganadores", "ganadores", "perdedores", "ganadores", "perdedores", "pre"], [g["fase"] for g in gs])

# ── la página lo recibe ──
os.environ["TSUMEVAULT_ARCHIVE_DIR"] = DAT
sys.path.insert(0, os.path.join(ROOT, "server"))
import archive_api as aa, archive_follow as af
ed = af.handle_edition({"id": ["1"]})
check("edición: bloques con lo esperado, preliminares plegadas, la ronda no repite el título", [(b["section"], b["expected"], b["fold"], [r for r, _ in b["rounds"]]) for b in ed["blocks"]]
      == [("Final", "2–3", False, ["Game 1", "Game 2"]), ("Semifinals", "2", False, [""]), ("Preliminary · Korea", None, True, [""]), ("Unsorted", None, True, [""])], ed["blocks"])
check("edición: ficha (lo de la edición pisa lo general), jugadores y campeón", ed["info"] == [["Time", "1 h"], ["Prizes", "20"]] and ed["players"][0][0] == "Korea" and ed["champion"]["name"] == "Ana"
      and ed["champion"]["score"] == "2–0", (ed["info"], ed["players"], ed["champion"]))
check("edición: rondas del cuadro, de la primera a la final", ed["bracket"] == [{"id": "r4", "name": "Semifinals", "slots": 2, "games": 2, "wins": 1}, {"id": "final", "name": "Final", "slots": 1, "games": 1, "wins": 2}], ed["bracket"])
check("torneo sin configurar: nada nuevo", "info" not in af.handle_edition({"id": ["2"]}) and "fold" not in af.handle_edition({"id": ["2"]})["blocks"][0])
tr = {t_["slug"]: t_ for t_ in aa.handle_tree({})["tournaments"]}
check("árbol: nombre nuestro y los otros, para buscar", tr["copa"]["name"] == "Copa" and "La Copa" in tr["copa"]["names"] and tr["otro"]["names"] == [])
au = {c_["id"]: c_ for c_ in af.run_audit(aa._connect(), limit=None, skip_integrity=True)}
check("árbol: ficha del torneo y de la edición, e historia", tr["copa"]["info"] == [["Time", "1 h"], ["Prizes", "10"]] and tr["copa"]["editions"][0]["info"] == [["Prizes", "20"]]
      and tr["copa"]["history"] == ["Una copa."] and "info" not in tr["otro"], tr["copa"])
check("auditoría: K2 sin fase y K1 fichero roto", au["K2"]["count"] == 1 and au["K2"]["examples"][0]["id"] == "xx" and au["K1"]["severity"] == "ERROR" and au["K3"]["severity"] == "PASS", au["K2"])
db.close()
shutil.rmtree(TMP)
print(f"\n{N - F}/{N} PASS")
sys.exit(1 if F else 0)
