#!/usr/bin/env python3
"""Vistas de seguimiento del archivo (server/archive_follow.py): campeones, ediciones, panel y auditoría,
con un archive.db pequeño hecho a mano con el esquema de kifu_build.   python tests/test_archive_follow.py"""
import datetime, importlib.util, os, sqlite3, sys, tempfile

N = F = 0
def check(name, cond, extra=""):
    global N, F
    N += 1
    print(("PASS " if cond else "FAIL ") + name + ("" if cond or not extra else "  " + str(extra)[:900]))
    F += 0 if cond else 1

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TMP = tempfile.mkdtemp()
os.environ["TSUMEVAULT_ARCHIVE_DIR"] = TMP
os.environ["KIFU_DATA"] = os.path.join(TMP, "data")
spec = importlib.util.spec_from_file_location("kb_build", os.path.join(ROOT, "kifumaster", "kifu_build.py"))
kb = importlib.util.module_from_spec(spec); spec.loader.exec_module(kb)
sys.path.insert(0, os.path.join(ROOT, "server"))
import archive_api as aa, archive_follow as af

TODAY = datetime.date.today()
D = lambda n: (TODAY - datetime.timedelta(days=n)).isoformat()
con = sqlite3.connect(os.path.join(TMP, "archive.db"))
con.executescript(kb.SCHEMA)
P = {}
for n in ("Iyama", "Ichiriki", "Shibano", "Kono", "Otake", "Team Korea"):
    P[n] = con.execute("INSERT INTO ar_players (name) VALUES (?)", (n,)).lastrowid
T = lambda slug, name, **kw: con.execute(
    "INSERT INTO ar_tournaments (slug, name, kind, country, seguido, gte_campeon, gte_campeon_id, gte_edicion_campeon) VALUES (?,?,'kifumaster','japan',?,?,?,?)",
    (slug, name, kw.get("seg", 1), kw.get("gc"), kw.get("gcid"), kw.get("ged")))
E = lambda slug, label, o: con.execute("INSERT INTO ar_editions (tournament_slug, slug, label, ord) VALUES (?,?,?,?)", (slug, label, label, o)).lastrowid
S = lambda eid, ev, tipo=None: con.execute("INSERT INTO ar_sections (edition_id, event_name, ord, tipo) VALUES (?,?,0,?)", (eid, ev, tipo)).lastrowid
GN = [0]
def G(eid, sid, d, b, w, res, nivel="principal", ronda=None, vis=1):
    GN[0] += 1
    gid = f"{GN[0]:032x}"
    con.execute("""INSERT INTO ar_games (id, event_name, date, black_id, white_id, result, edition_id, section_id, phase, ord, has_sgf, sgf_path,
                   visible, first_seen, nivel, fuente, ronda) VALUES (?,?,?,?,?,?,?,?,'',?,0,'x',?,'x',?,'kifumaster',?)""",
                (gid, "ev", d, P[b], P[w], res, eid, sid, GN[0], vis, nivel, ronda))
    return gid

# Meijin: 51 (título 4–1 Ichiriki sobre Iyama), 52 en curso según GtE, sin terminar (2–1), 53 con preliminares y 54 «mal puesta»
T("meijin", "Meijin", gc="Ichiriki (9 dan)", gcid=P["Ichiriki"], ged="51")
e51, e52, e53, e54 = E("meijin", "51st", 3), E("meijin", "52nd", 2), E("meijin", "53rd", 1), E("meijin", "54th", 0)
s51 = S(e51, "51st Meijin Title Match")
for i, (b, w, r) in enumerate([("Iyama", "Ichiriki", "W+R"), ("Ichiriki", "Iyama", "B+R"), ("Iyama", "Ichiriki", "B+R"), ("Ichiriki", "Iyama", "B+2.5"), ("Iyama", "Ichiriki", "W+0.5")]):
    G(e51, s51, D(400 - i), b, w, r, "titulo", f"{i + 1}")
G(e51, S(e51, "51st Meijin League", "liga"), D(500), "Kono", "Otake", "B+R")
s52 = S(e52, "52nd Meijin Title Match", "titulo")
for i, (b, w, r) in enumerate([("Shibano", "Ichiriki", "B+R"), ("Ichiriki", "Shibano", "W+R"), ("Shibano", "Ichiriki", "W+R")]):
    G(e52, s52, D(30 - i), b, w, r, "titulo", f"{i + 1}")
s53 = S(e53, "53rd Meijin")
for i in range(5):
    G(e53, s53, D(10 + i), "Kono", "Otake", "B+R", "preliminar", "Round 1")
G(e54, S(e54, "54th Meijin"), D(5), "Kono", "Otake", "B+R")                   # una sola: mal puesta
con.execute("UPDATE ar_tournaments SET en_curso = ?, gte_en_curso = ?, gte_cerrada = 0 WHERE slug = 'meijin'", (e53, e52))
# Copa: final a 3 (Shibano 2–1); la 2.ª edición, con la final empatada 1–1 y terminada
T("copa", "Copa", gc="Kono", gcid=P["Kono"], ged="2")
c1, c2 = E("copa", "1", 1), E("copa", "2", 0)
sc1 = S(c1, "1 Copa", "cuadro")
G(c1, sc1, D(700), "Kono", "Otake", "B+R", ronda="Semifinals")
for i, (b, w, r) in enumerate([("Shibano", "Kono", "B+R"), ("Kono", "Shibano", "B+R"), ("Kono", "Shibano", "W+R")]):
    G(c1, sc1, D(690 - i), b, w, r, ronda=f"Final {i + 1}st round")
sc2 = S(c2, "2 Copa", "cuadro")
G(c2, sc2, D(300), "Kono", "Shibano", "B+R", ronda="Final 1")
G(c2, sc2, D(299), "Kono", "Shibano", "W+R", ronda="Final 2")
con.execute("UPDATE ar_tournaments SET en_curso = ? WHERE slug = 'copa'", (c2,))
# Liga por equipos: GtE da un equipo de campeón
T("liga", "Baduk League", gc="Team Wonik")
l1 = E("liga", "2026", 0)
G(l1, S(l1, "2026 Baduk League", "equipos"), D(3), "Kono", "Otake", "B+R")
con.execute("UPDATE ar_tournaments SET en_curso = ? WHERE slug = 'liga'", (l1,))
# Un no seguido con problemas para la auditoría
T("viejo", "Viejo", seg=0)
v1 = E("viejo", "1", 0)
sv = S(v1, "1 Viejo")
G(v1, sv, "2001-01-01", "Kono", "Kono", "B+R")                               # P1
G(v1, sv, "2001-02-02", "Kono", "Otake", "B+R"); G(v1, sv, "2001-02-02", "Otake", "Kono", "W+R")   # P7
P2A = G(v1, sv, "2001-03-03", "Kono", "Otake", "B+R"); P2B = G(v1, sv, "2001-03-03", "Kono", "Otake", "B+R")   # P2
G(v1, sv, "2001-04-04", "Kono", "Otake", "Void"); G(v1, sv, "2001-04-04", "Kono", "Otake", "B+R")             # anulada y vuelta a jugar: no
G(v1, sv, "2001-05-05", "Kono", "Otake", "Draw"); G(v1, sv, "2001-05-05", "Kono", "Otake", "W+R")             # tablas y desempate: no
# calendario de GtE: una partida futura del Meijin, una pasada de la Copa que no está en el archivo y una de hoy
EV = lambda d, slug, eid, name, until=None: con.execute("INSERT INTO ar_events (date, until, tournament_slug, edition_id, gte_edition, name, link) VALUES (?,?,?,?,?,?,?)",
                                                         (d, until, slug, eid, "x", name, "/news/jp/x/1/"))
EV((TODAY + datetime.timedelta(days=20)).isoformat(), "meijin", e52, "Meijin title match 4", (TODAY + datetime.timedelta(days=21)).isoformat())
EV((TODAY + datetime.timedelta(days=40)).isoformat(), "meijin", e52, "Meijin title match 5")
EV(D(10), "copa", c2, "Copa final 3")
EV(D(3), "liga", l1, "Baduk League round 1")
con.commit()
os.makedirs(os.path.join(TMP, "sgf", "meijin", "51st"))
open(os.path.join(TMP, "sgf", "meijin", "51st", f"{1:032x}.sgf"), "w").write("(;GM[1])")

# ── campeón ──
f = af.handle_follow({})
row = {r["slug"]: r for r in f["tournaments"]}
check("panel: solo los seguidos", sorted(row) == ["copa", "liga", "meijin"], sorted(row))
m = row["meijin"]
check("en curso: la más nueva con preliminares (53rd), en juego", m["current"]["label"] == "53rd" and m["current"]["open"], m["current"])
check("…y la del título (52nd) sigue en juego: marcador 2–1, Shibano delante, sin campeón",
      m.get("also", {}).get("label") == "52nd" and m["also"]["score"] == "2–1" and m["also"]["leader"]["name"] == "Shibano", m.get("also"))
check("campeón vigente: el de la 51st (serie 4–1)", m["champion"]["name"] == "Ichiriki" and m["champion"]["edition"] == "51st"
      and m["champion"]["source"] == "titulo" and m["champion"]["score"] == "4–1", m["champion"])
check("copa: la 2 (final 1–1) no tiene campeón → vigente el de la 1, por la final (2–1)",
      row["copa"]["champion"]["name"] == "Shibano" and row["copa"]["champion"]["edition"] == "1" and row["copa"]["champion"]["source"] == "final", row["copa"]["champion"])
check("liga por equipos: sin campeón individual; el de GtE como equipo", row["liga"]["team"] and row["liga"]["champion"] is None and row["liga"]["team_champion"] == "Team Wonik")
check("recientes: las de los seguidos de los últimos 14 días, la más nueva primero",
      [g["date"] for g in f["recent"]] == sorted([D(3), D(5), D(10), D(11), D(12), D(13), D(14)], reverse=True), [g["date"] for g in f["recent"]])
check("SGF contados desde el disco", af.handle_edition({"id": [str(e51)]})["edition"]["sgf"] == 1)

check("panel: próxima partida anunciada de cada torneo (la más cercana)", m.get("next", {}).get("name") == "Meijin title match 4"
      and m["next"]["until"] == (TODAY + datetime.timedelta(days=21)).isoformat() and "next" not in row["copa"], m.get("next"))
check("fase: el título de la 52nd en juego → «Title match», rango 0", m["also"].get("phase") == {"text": "Title match", "rank": 0}, m["also"].get("phase"))
check("fase: la 53rd, por su última partida (previa)", m["current"]["phase"]["rank"] == 4 and m["current"]["phase"]["text"], m["current"].get("phase"))
CP = lambda **k: dict(dict(date="2026-01-01", sord=0, nivel="principal", ronda="", phase="", section="Main"), **k)
check("fase: final → 0; semis → 1; ronda normal → 2; previa final → 3",
      [af.current_phase([CP(ronda=r, nivel=n)], False)["rank"] for r, n in (("Final", "principal"), ("Semifinals", "principal"),
                                                                                ("2nd round", "principal"), ("", "preliminar final"))] == [0, 1, 2, 3])
check("fase: la última partida decide el texto", af.current_phase([CP(ronda="1st round"), CP(date="2026-02-01", ronda="Quarterfinals")], False)["text"] == "Quarterfinals")
check("fase: la próxima anunciada sube el rango (semis jugadas, la próxima es la final)",
      af.current_phase([CP(ronda="Semifinals")], False, {"name": "LG Cup final 1"}) == {"text": "Semifinals", "rank": 0})
check("fase: próxima partida de título tras la liga de aspirantes → «Title match»",
      af.current_phase([CP(ronda="League", nivel="principal")], False, {"name": "Kisei title match 1"}) == {"text": "Title match", "rank": 0})
check("fase: liga por equipos sin ronda → «League»", af.current_phase([CP()], True)["text"] == "League")
check("fase: la edición cerrada no lleva fase", "phase" not in (row["copa"]["current"] or {}) or row["copa"]["current"]["open"])
ag = af.handle_agenda({})
check("agenda: de hace 7 días a dentro de 60, con lo que ya hay de ese día", [v["name"] for v in ag["events"]] == ["Baduk League round 1", "Meijin title match 4", "Meijin title match 5"]
      and [v["games"] for v in ag["events"]] == [1, 0, 0], [(v["name"], v["games"]) for v in ag["events"]])
try:
    af.handle_agenda({"from": ["ayer"]}); bad = False
except ValueError:
    bad = True
check("agenda: fecha mal escrita → 400", bad)

# ── edición ──
ed = af.handle_edition({"id": [str(e51)]})
check("edición: bloques por sección, el título primero (una liga de una sola partida se pinta por rondas)", [b["tipo"] for b in ed["blocks"]] == ["titulo", "cuadro"], [(b["section"], b["tipo"]) for b in ed["blocks"]])
check("edición: rondas y partidas con ganador y SGF", ed["blocks"][0]["rounds"][0][0] == "1" and ed["blocks"][0]["rounds"][0][1][0]["winner_id"] == P["Ichiriki"]
      and ed["blocks"][0]["rounds"][0][1][0]["has_sgf"] is True)
check("edición: más nueva y más vieja", ed["newer"] == e52 and ed["older"] is None and ed["champion"]["name"] == "Ichiriki")
L = lambda b, w, win: dict(tipo="liga", section="League", nivel="principal", section_id=1, phase="", ronda="", date="2020", black_id=b, white_id=w,
                           black=f"P{b}", white=f"P{w}", winner_id=win)
two = [L(1, 2, 1), L(1, 3, 3), L(1, 9, 1), L(2, 3, 2), L(4, 5, 4), L(4, 6, 6), L(5, 6, 5), L(4, 10, 4), L(7, 8, 7)]
lay = af._layout(two)
check("liga mezclada: dos ligas de 3 llenas y lo suelto por rondas", [(b["tipo"], len(b["rounds"][0][1])) for b in lay] == [("liga", 4), ("liga", 4), ("cuadro", 1)]
      and lay[0]["group"].startswith("4 players"), [(b["tipo"], b.get("group")) for b in lay])
check("una sola liga: sin etiqueta de grupo", "group" not in af._layout(two[:4])[0])
check("3 jugadores con 2 partidas (un cuadro): por rondas", af._layout(two[:2])[0]["tipo"] == "cuadro")
check("sin tipo: por el nombre de la sección (League → liga)", af._layout([dict(g, tipo=None, section="X League") for g in two[:4]])[0]["tipo"] == "liga")
check("edición que no existe → 404", af.handle_edition({"id": ["99999"]})[1] == 404)
ch = af.handle_champions({"tournament": ["meijin"]})
check("campeones: por edición y títulos por jugador", [r["edition"] for r in ch["editions"]] == ["54th", "53rd", "52nd", "51st"]
      and ch["titles"] == [{"id": P["Ichiriki"], "name": "Ichiriki", "n": 1}], ch["titles"])

# ── ficha de jugador (archive_players.py) ──
con.commit()
import archive_players as apl
sys.path.insert(0, os.path.join(ROOT, "kifumaster"))
import jugadores
con.executescript(jugadores.SCHEMA)
con.execute("INSERT INTO ar_player_info (player_id, wikidata, goratings, birth, bio, rank, elo, rating_date, native, links) VALUES (?,?,?,?,?,?,?,?,?,?)",
            (P["Ichiriki"], "Q123", "1500", "1997-06-10", "Ichiriki Ryo is a Japanese professional Go player.", 8, 3550, "2026-12-21", "一力遼",
             '["https://www.nihonkiin.or.jp/player/htm/ki000123.htm", "https://example.org/x"]'))
con.executemany("INSERT INTO ar_player_ratings VALUES (?,?,?,?)", [(P["Ichiriki"], "2026-12-14", 9, 3540), (P["Ichiriki"], "2026-12-21", 8, 3550)])
con.commit()
jugadores.claves_foto(con, None, "2026-12-21")
con.commit()
os.makedirs(os.path.join(TMP, "fotos"))
open(os.path.join(TMP, "fotos", "ichiriki.PNG"), "wb").write(b"\x89PNG-ichiriki")
open(os.path.join(TMP, "fotos", "Iyama.jpg"), "wb").write(b"JPG-iyama")    # no es la clave (en mayúsculas): no vale
open(os.path.join(TMP, "fotos", "otake.gif"), "wb").write(b"no")
pc = aa.GET_ROUTES["/archive/player"]({"name": ["Ichiriki"]})
check("ficha: título con el rival y el marcador", [(t["tournament"], t["edition"], t["score"], t["rival"]) for t in pc["titles"]] == [("Meijin", "51st", "4–1", "Iyama")], pc["titles"])
pi = apl.handle_player({"id": [str(P["Iyama"])]})
check("ficha: la final perdida, en el otro", [(t["tournament"], t["rival"]) for t in pi["finals"]] == [("Meijin", "Ichiriki")] and not pi["titles"], pi)
check("ficha: enlaces de goratings con su nombre", [l["label"] for l in pc["info"]["links"]] == ["Nihon Ki-in", "example.org"], pc["info"]["links"])
check("ficha: datos, rating e historia", pc["info"]["wikidata_url"].endswith("/Q123") and pc["info"]["goratings_url"].endswith("/players/1500.html")
      and pc["info"]["native"] == ["一力遼"] and pc["ratings"] == [["2026-12-14", 3540, 9], ["2026-12-21", 3550, 8]], pc["info"])
import base64
check("ficha: la foto por su clave fija («ichiriki»), la extensión en mayúsculas vale", pc["photo"] is True and pc["photo_names"] == ["ichiriki.jpg"], pc)
check("ficha: un fichero que no es exactamente la clave no vale", pi["photo"] is False and pi["photo_names"] == ["iyama.jpg"], pi["photo_names"])
fi = apl.handle_foto({"id": [str(P["Ichiriki"])]})
check("foto: servida en base64 con su tipo", fi["mime"] == "image/png" and base64.b64decode(fi["data"]) == b"\x89PNG-ichiriki", fi)
check("foto: sin foto (o con una extensión que no vale) → 404", apl.handle_foto({"id": [str(P["Otake"])]})[1] == 404
      and apl.handle_foto({"id": [str(P["Iyama"])]})[1] == 404)
check("foto: una clave rara no sale de la carpeta", apl.foto_fichero("../x") is None and apl.foto_fichero("a/b") is None)
check("ficha: nuestras partidas y rivales", pc["stats"]["games"] == 8 and pc["opponents"][0]["name"] == "Iyama" and pc["opponents"][0]["games"] == 5
      and pc["stats"]["wins"] + pc["stats"]["losses"] == 8, (pc["stats"], pc["opponents"]))
check("ficha: sin info → info None", pi["info"] is None and pi["ratings"] == [])
check("ficha: jugador que no existe → 404", apl.handle_player({"name": ["Nadie"]})[1] == 404)
con.executemany("INSERT INTO ar_player_pending VALUES (?,?,?,?,?,?,?)", [("goratings", "Nuevo Chino", "77", "sin_jugador", None, 12, None),
    ("goratings", "Lejano", "78", "sin_jugador", None, 400, None), ("wikidata", "Wang Lei", "Q3", "ambiguo", "Wang Lei|Wang Lei (2)", None, None),
    ("ids", "No Existe", "Q9", "no_existe", None, None, None)])
con.commit()
con.executemany("INSERT INTO ar_ratings VALUES (?,?,?,?,?,?,?,?)", [
    ("2026-12-14", "1500", 9, "Ichiriki Ryo", "M", "jp", 3540, P["Ichiriki"]), ("2026-12-14", "1", 1, "Shin Jinseo", "M", "kr", 3900, None),
    ("2026-12-21", "1", 1, "Shin Jinseo", "M", "kr", 3912, None), ("2026-12-21", "1500", 8, "Ichiriki Ryo", "M", "jp", 3550, P["Ichiriki"]),
    ("2026-12-21", "77", 20, "Nueva", "F", "cn", 3300, None)])
con.commit()
rt = aa.GET_ROUTES["/archive/ratings"]({})
check("ratings: la última lista entera, por puesto, con el cambio y el enlace", rt["date"] == "2026-12-21" and rt["prev"] == "2026-12-14"
      and [(r["name"], r["delta"], r["id"], r["new"]) for r in rt["rows"]] == [("Shin Jinseo", 12, None, False), ("Ichiriki Ryo", 10, P["Ichiriki"], False), ("Nueva", None, None, True)]
      and rt["rows"][1]["games"] == 8, rt)
rt = aa.GET_ROUTES["/archive/ratings"]({"date": ["2026-12-14"]})
check("ratings: una semana anterior (sin la de antes, sin cambio)", [r["delta"] for r in rt["rows"]] == [None, None] and rt["dates"] == ["2026-12-21", "2026-12-14"])
_c = sqlite3.connect(os.path.join(TMP, "archive.db")); _c.row_factory = sqlite3.Row
au = {c["id"]: c for c in af.run_audit(_c, skip_integrity=True)}
_c.close()
check("auditoría J1: solo el top 100 de goratings", au["J1"]["count"] == 1 and au["J1"]["examples"][0]["nombre"] == "Nuevo Chino", au["J1"])
check("auditoría J2 y J3", au["J2"]["count"] == 1 and au["J3"]["count"] == 1 and au["J2"]["severity"] == "INFO")
check("auditoría J4: la lista de goratings, vieja", au["J4"]["severity"] == ("WARNING" if (TODAY - datetime.date(2026, 12, 21)).days > 14 else "PASS"), au["J4"])

# ── funciones ──
g = lambda b, w, r, nivel="titulo", ronda="": dict(black_id=P[b], black=b, white_id=P[w], white=w, result=r, nivel=nivel, ronda=ronda, tipo=None, date="2020", sord=0,
                                                 winner_id=P[b] if r[0] == "B" else P[w], winner=b if r[0] == "B" else w, id="x")
check("champion: serie empatada terminada → sin campeón", af.champion([g("Kono", "Otake", "B+R"), g("Kono", "Otake", "W+R")], False)["id"] if "id" in af.champion([g("Kono", "Otake", "B+R"), g("Kono", "Otake", "W+R")], False) else True)
inc = [g("Kono", "Otake", "B+R"), g("Kono", "Otake", "B+R"), g("Kono", "Otake", "W+R")]
check("champion: título incompleto (2–1 de 4): el de la última, como suposición; 2–1 de 2, campeón", (lambda c: (c["name"], c["source"]))(af.champion(inc, False, 4)) == ("Otake", "ultima")
      and (lambda c: (c["name"], c["source"]))(af.champion(inc, False, 2)) == ("Kono", "titulo") and "name" not in af.champion(inc, True, 4), af.champion(inc, False, 4))
check("champion: el título se juega aparte y no hay ninguna partida: no se sabe (la última es la del aspirante)", af.champion([g("Kono", "Otake", "B+R", "principal")] * 3, False, 2) is None)
lg = lambda b, w, r: dict(g(b, w, r, "principal"), tipo="liga")
check("champion: liga o suizo sin título ni final, quien más ganó; empatados, nadie", (lambda c: (c["name"], c["score"], c["source"]))(af.champion(
      [lg("Kono", "Otake", "B+R"), lg("Kono", "Ichiriki", "B+R"), lg("Otake", "Ichiriki", "B+R")], False)) == ("Kono", "2–0", "liga")
      and af.champion([lg("Kono", "Otake", "B+R"), lg("Otake", "Kono", "B+R")], False) is None)
rg = lambda i, b, w, r, nb, nw, d: dict(g(b, w, r, "principal"), id=i, tipo="relevo", nb=nb, nw=nw, date=d)
rel = [rg("r1", "Kono", "Otake", "B+R", "KR", "CN", "2020-01-01"), rg("r2", "Kono", "Ichiriki", "W+R", "KR", "JP", "2020-01-02")]
pasos, quedan = af.relay(rel)
check("relevo: quien pierde se va; el país campeón, el del ganador de la última", quedan == {"China": 4, "Japan": 5, "Korea": 4} and pasos[0]["left"]["China"] == 4
      and af.relay_champion(rel, False)["name"] == "Japan" and af.relay_champion(rel, True) is None, (pasos, quedan))
check("champion: semifinal no es final", af.champion([g("Kono", "Otake", "B+R", "principal", "Semifinals")] * 3, False)["source"] == "ultima")
check("champion: sin partidas → None", af.champion([], False) is None)
check("champion: menos de 3 partidas principales sueltas → no se adivina", af.champion([g("Kono", "Otake", "B+R", "principal")] * 2, False) is None
      and af.champion([g("Kono", "Otake", "B+R", "principal")] * 3, False)["name"] == "Kono")

# ── auditoría ──
rep = af.handle_audit({"skip_integrity": ["1"]})
by = {c["id"]: c for c in rep["checks"]}
check("auditoría: misma forma que /db/audit", set(rep) >= {"checks", "summary", "ok", "elapsed_ms"} and all({"id", "section", "title", "severity", "count", "examples", "note"} <= set(c) for c in rep["checks"]))
check("P3/P8: sin resultado, aviso solo si es del título o de la final", by["P3"]["count"] == 0 and by["P8"]["severity"] in ("PASS", "INFO"))
check("S5: anunciada hace más de 3 días y sin partidas en el archivo", [x["name"] for x in by["S5"]["examples"]] == ["Copa final 3"], by["S5"])
check("P1: negras = blancas", by["P1"]["severity"] == "ERROR" and by["P1"]["count"] == 1)
check("P7: misma pareja el mismo día con los colores cambiados (INFO); P2 solo con los mismos colores", by["P7"]["count"] == 1 and by["P7"]["severity"] == "INFO" and by["P2"]["count"] == 1
      and by["P2"]["examples"][0]["ids"] in (f"{P2A},{P2B}", f"{P2B},{P2A}"), by["P2"])
check("C1: nuestro campeón ≠ GtE (copa 2: GtE dice Kono, nosotros empate) → C2/C3, no C1", by["C1"]["count"] == 0 and by["C3"]["count"] == 1 and by["C2"]["count"] == 1, (by["C1"], by["C2"], by["C3"]))
check("S4: edición más nueva que la en curso (la 54th con 1 partida)", by["S4"]["count"] == 1 and by["S4"]["examples"][0]["edicion"] == "54th", by["S4"])
check("S3: lo que falta por bajar en la en curso", any(x["torneo"] == "meijin" for x in by["S3"]["examples"]))
con.execute("UPDATE ar_tournaments SET gte_campeon = 'Shibano', gte_campeon_id = ? WHERE slug = 'meijin'", (P["Shibano"],)); con.commit()
check("C1: campeón distinto del de GtE → ERROR", [c for c in af.handle_audit({"skip_integrity": ["1"], "check": ["C1"]})["checks"]][0]["count"] == 1)
cor = af.handle_audit({"skip_integrity": ["1"], "corte": ["2100"]})
cby = {c["id"]: c for c in cor["checks"]}
check("corte: guarda el año, oculta lo de antes (y lo cuenta) y deja los de estado actual", cor["corte"] == 2100 and af.audit_corte() == 2100
      and cby["P2"]["count"] == 0 and cby["P2"]["hidden"] == 1 and cby["P2"]["severity"] == "PASS" and cby["S3"]["count"] == by["S3"]["count"], cby["P2"])
check("corte: se queda entre llamadas y «» lo quita", af.handle_audit({"skip_integrity": ["1"]})["corte"] == 2100
      and af.handle_audit({"skip_integrity": ["1"], "corte": [""]})["corte"] is None and af.audit_corte() is None)
# avisos marcados (acknowledged)
p7 = af.handle_audit({"check": ["P7"]})["checks"][0]
k7 = p7["examples"][0]["_key"]
check("ack: cada ejemplo lleva su clave", p7["count"] == 1 and k7.startswith("P7:"), p7)
check("ack: no se marca la integridad de la base", af.handle_audit_ack({"check": ["A1"], "all": ["1"]})[1] == 400)
check("ack: se marca uno, con su nota", af.handle_audit_ack({"check": ["P7"], "key": [k7], "nota": ["no hay fuente"]}) == {"ok": True, "acked": 1})
m7 = af.handle_audit({"check": ["P7"], "show_acked": ["1"]})["checks"][0]
check("ack: lo marcado no cuenta, el check pasa a PASS y con show_acked se ve con su nota",
      m7["count"] == 0 and m7["acked"] == 1 and m7["severity"] == "PASS" and m7["acked_examples"][0]["_nota"] == "no hay fuente", m7)
check("ack: se desmarca", af.handle_audit_ack({"check": ["P7"], "key": [k7], "off": ["1"]})["ok"] and af.handle_audit({"check": ["P7"]})["checks"][0]["count"] == 1)
check("ack: all=1 marca todos los de ahora", af.handle_audit_ack({"check": ["P7"], "all": ["1"]})["acked"] == 1 and af.handle_audit({"check": ["P7"]})["checks"][0]["count"] == 0)
acks = af.leer_acks(); acks["P7:viejo"] = {"check": "P7"}; af.guardar_acks(acks)
af.handle_audit({})
check("ack: lo marcado que ya no sale se olvida", "P7:viejo" not in af.leer_acks() and k7 in af.leer_acks())
check("ack: si el aviso cambia, cambia su clave (vuelve a salir)", af.ack_key("K4", {"detail": "3 de 16"}) != af.ack_key("K4", {"detail": "5 de 16"}))
af.guardar_acks({})
# botón Fix (arreglos a mano)
op = af.handle_fix({"partida": [P2A]})
check("fix: opciones de una partida", op["game"]["id"] == P2A and "ocultar" in op["tipos"] and op["arreglos"] == [], op)
check("fix: resultado no válido, rechazado", af.handle_fix({"partida": [P2A], "tipo": ["resultado"], "valor": ["gana Kono"]})[1] == 400)
check("fix: jugador que no existe, rechazado (no se crean fichas por una errata)", af.handle_fix({"partida": [P2A], "tipo": ["negras"], "valor": ["Nadie Nunca"]})[1] == 400)
r = af.handle_fix({"partida": [P2A], "tipo": ["resultado"], "valor": ["W+1.5"], "nota": ["según la Nihon Ki-in"]})
leer = lambda: aa._connect().execute("SELECT result, visible FROM ar_games WHERE id = ?", (P2A,)).fetchone()
check("fix: el resultado se guarda y se nota al momento", r["ok"] and r["al_momento"] and tuple(leer()) == ("W+1.5", 1), (r, tuple(leer())))
af.handle_fix({"deshacer": [str(r["arreglo"]["n"])]})
check("fix: deshacer devuelve el resultado de antes", tuple(leer()) == ("B+R", 1))
r = af.handle_fix({"partida": [P2B], "tipo": ["ocultar"], "nota": ["repetida"]})
check("fix: ocultar, al momento", aa._connect().execute("SELECT visible FROM ar_games WHERE id = ?", (P2B,)).fetchone()[0] == 0)
af.handle_fix({"deshacer": [str(r["arreglo"]["n"])]})
check("fix: deshacer ocultar", aa._connect().execute("SELECT visible FROM ar_games WHERE id = ?", (P2B,)).fetchone()[0] == 1)
viejo = af._sgf_map_disco
af._sgf_map_disco = lambda: {P2A: "/x.sgf", P2B: "/y.sgf"}
r = af.handle_fix({"partida": [P2A], "tipo": ["sin_sgf"]})
check("fix: sin SGF, la página deja de darlo al momento", P2A not in aa.sgf_map() and P2B in aa.sgf_map(), aa.sgf_map())
af.handle_fix({"deshacer": [str(r["arreglo"]["n"])]})
check("fix: deshacer sin SGF", P2A in aa.sgf_map())
af._sgf_map_disco = viejo
check("fix: unir, solo dos jugadores que existan", af.handle_fix({"tipo": ["unir"], "valor": ["Kono = Nadie"]})[1] == 400
      and af.handle_fix({"tipo": ["unir"], "valor": ["Kono = Otake"]})["ok"])
check("fix: la lista los tiene todos, los deshechos marcados", [a["activo"] for a in af.handle_fix({"lista": ["1"]})["arreglos"]] == [False, False, False, True])
sys.path.insert(0, os.path.join(ROOT, "kifumaster"))
import arreglos
check("fix: kifu_build los lee (arreglos.py): unir → alias", arreglos.alias() == [("Kono", "Otake")] and arreglos.correcciones() == {})
check("?summary=1 vacía los ejemplos", all(not c["examples"] for c in af.handle_audit({"skip_integrity": ["1"], "summary": ["1"]})["checks"]))
check("rutas registradas en archive_api", {"/archive/follow", "/archive/edition", "/archive/champions", "/archive/audit", "/archive/agenda"} <= set(aa.GET_ROUTES))
# ── «New»: partidas que han conseguido su SGF en los últimos días ──
con.execute("UPDATE ar_games SET sgf_since = ? WHERE id = ?", (D(1) + "T10:00:00", f"{1:032x}"))
con.execute("UPDATE ar_games SET sgf_since = ? WHERE id = ?", (D(20) + "T10:00:00", f"{2:032x}"))
con.execute("UPDATE ar_games SET sgf_since = ?, visible = 0 WHERE id = ?", (D(2) + "T10:00:00", f"{3:032x}"))
con.commit()
nw = af.handle_new({})
check("New: solo las de los últimos 14 días y visibles, con has_sgf del disco", nw["ready"] and nw["total"] == 1
      and [g["id"] for g in nw["games"]] == [f"{1:032x}"] and nw["games"][0]["has_sgf"] and nw["games"][0]["sgf_since"].startswith(D(1)), nw)
nw30 = af.handle_new({"days": ["30"]})
check("New ?days=30: también la de hace 20 días, la más reciente primero", [g["id"] for g in nw30["games"]] == [f"{1:032x}", f"{2:032x}"], nw30)
check("New: ?days raro → 14", af.handle_new({"days": ["x"]})["days"] == 14)
check("ruta /archive/new registrada", "/archive/new" in aa.GET_ROUTES)
# ── campeón por la última partida: ni las de parejas ni una suelta de años después ──
U = lambda d, b, w, gana: {"nivel": "principal", "tipo": None, "ronda": None, "date": d, "sord": 0, "black": b, "white": w, "black_id": b, "white_id": w, "winner_id": gana, "winner": gana, "id": d}
base = [U("1995-02-03", "A", "B", "B"), U("1995-02-24", "B", "C", "B"), U("1995-02-25", "C", "B", "B")]
check("campeón por la última: no cuenta la de parejas ni la de años después", [af.champion(base + x, False)["name"] for x in
      ([], [U("1995-04-01", "A & C", "B & D", "A & C")], [U("2002-05-29", "E", "F", "E")], [U("1995-06-01", "C", "A", "C")])] == ["B", "B", "B", "C"])
mismo = [U("2020-05-01", "A", "B", "A"), U("2020-05-02", "A", "C", "A"), U("2020-05-02", "B", "D", "D")]
check("campeón por la última: el mismo día, la primera de la lista (la final va delante); sin fecha completa, también", af.champion(mismo, False)["name"] == "A"
      and af.champion([dict(g, date="1956") for g in mismo], False)["name"] == "A")
guarda = af.edition_games, af.is_open
editions_ = af._editions; af._editions = lambda c, s: [{"id": 1}]
af.edition_games, af.is_open = (lambda c, i: base), (lambda *x: False)
camp = lambda slug: (af.edition_champion(None, {"slug": "x", "team": False, "hacen": 3}, {"id": 1, "slug": slug})[0] or {}).get("name")
check("título aparte y sin sus partidas: en la primera edición nadie lo defiende y gana quien ganó la última; en las demás no se sabe", (camp("1"), camp("2"), camp("11")) == ("B", None, None), (camp("1"), camp("2")))
# título sin partidas (o a medias): lo defiende en la siguiente quien lo ganó
NV = lambda d, b, w, gana, nivel="titulo": dict(U(d, b, w, gana), nivel=nivel)
EDS = [{"id": 3, "slug": "3", "date_to": "2003"}, {"id": 2, "slug": "2", "date_to": "2002-12-01"}, {"id": 1, "slug": "1", "date_to": "2001"}]
af._editions = lambda c, s: EDS
af.is_open = lambda *x: False
def titular(suyas, siguientes):
    af.edition_games = lambda c, i: {2: suyas, 3: siguientes}[i]
    r = af.edition_champion(None, {"slug": "x", "team": False, "hacen": 3}, EDS[1])[0]
    return r and (r["source"], r["name"])
cuadro3 = [NV("2003-05-01", "C", "D", "C", "principal")]; tit3 = [NV("2003-09-01", "C", "A", "A")]
check("titular: gana el que defiende el título en la siguiente", titular(base, cuadro3 + tit3) == ("titular", "A"), titular(base, cuadro3 + tit3))
check("titular: también si la última que hay (2–2) la ganó el otro", titular([NV("2002-11-01", "A", "B", "A"), NV("2002-11-03", "A", "B", "B")], cuadro3 + tit3) == ("titular", "A"))
check("titular: si no jugó este título, o los dos salen del cuadro, no se usa", titular([NV("2002-11-01", "E", "B", "E")], cuadro3 + tit3) == ("ultima", "E") and titular(base, cuadro3 + [NV("2003-09-01", "C", "D", "D")]) is None)
check("titular: con el título completo no hace falta", titular([NV(f"2002-11-0{i}", "A", "B", "B") for i in (1, 2, 3)], cuadro3 + tit3) == ("titulo", "B"))
af._editions = editions_
af.edition_games, af.is_open = guarda
# F2: las mismas jugadas en dos partidas
import itertools
pts = [a + b for a, b in itertools.product("abcdefghijklmnopqrs", repeat=2)][3:200:3]
sg = lambda ps: "(;GM[1]" + "".join(f";{'BW'[i % 2]}[{p}]" for i, p in enumerate(ps)) + ")"
giro = lambda p: p[1] + chr(97 + 18 - (ord(p[0]) - 97))
check("jugadas: da igual girar el tablero; otra partida, no; una corta no se compara", af.moves_key(sg(pts)) == af.moves_key(sg([giro(p) for p in pts])) != af.moves_key(sg(pts[1:]))
      and af.moves_key(sg(pts[:50])) is None and len(af.moves_key(sg(pts))) == 60)
cf = aa._connect()
vis_ = [r[0] for r in cf.execute("SELECT g.id FROM ar_games g JOIN ar_editions e ON e.id = g.edition_id JOIN ar_tournaments t ON t.slug = e.tournament_slug WHERE g.visible = 1 AND t.seguido = 1 AND g.date >= ? ORDER BY g.date, g.id", (D(300),))][:3]
rutas = {}
for i, ps in zip(vis_, (pts, [giro(p) for p in pts], pts[1:])):
    rutas[i] = os.path.join(TMP, i + ".txt"); open(rutas[i], "w").write(sg(ps))
check("F2: salen las dos iguales, y la otra no; las viejas no se miran", [(x["id"], x["grupo"]) for x in af.same_moves(cf, rutas, D(300))] == [(vis_[0], 1), (vis_[1], 1)] and af.same_moves(cf, rutas, D(-900)) == [], vis_)
cf.close()
# catálogo viejo (sin columnas de seguimiento): no rompe
old = os.path.join(TMP, "old"); os.makedirs(old)
c2_ = sqlite3.connect(os.path.join(old, "archive.db"))
c2_.executescript("CREATE TABLE ar_tournaments (slug TEXT, name TEXT, kind TEXT); CREATE TABLE ar_games (id TEXT); CREATE TABLE ar_meta (key TEXT, value TEXT);"); c2_.commit(); c2_.close()
aa.ARCHIVE_DIR = old
check("catálogo sin sgf_since: New dice que no está listo", af.handle_new({})["ready"] is False)
check("catálogo sin esquema 7: follow vacío y A3 en la auditoría", af.handle_follow({}) == {"ready": False, "tournaments": [], "recent": []}
      and {c["id"]: c for c in af.handle_audit({"skip_integrity": ["1"]})["checks"]}["A3"]["severity"] == "ERROR")
print(f"\n{N - F}/{N}" + (" TODO OK" if not F else f"  {F} FALLOS"))
sys.exit(1 if F else 0)
