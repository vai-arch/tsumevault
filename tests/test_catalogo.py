#!/usr/bin/env python3
"""Tests de kifumaster/catalogo.py (catálogo v2, C2) con un archivo pequeño, una página de GtE escrita a mano
y un índice de kifubara de mentira.   python tests/test_catalogo.py"""
import importlib.util, json, os, sqlite3, sys, tempfile

N = F = 0
def check(name, cond, extra=""):
    global N, F
    N += 1
    print(("PASS " if cond else "FAIL ") + name + ("" if cond or not extra else "  " + str(extra)[:900]))
    F += 0 if cond else 1

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TMP = tempfile.mkdtemp()
DATA, LISTS = os.path.join(TMP, "data"), os.path.join(TMP, "data", "lists")
for k, v in (("KIFU_DATA", DATA), ("KIFU_GOGOD_ALIAS", os.path.join(TMP, "no.txt"))):
    os.environ[k] = v
open(os.path.join(TMP, "gte_torneos.txt"), "w").write("jp/honinbo = honinbo\n")
open(os.path.join(TMP, "kb_torneos.txt"), "w").write("Honinbo = honinbo ; seguido\nWomen's League = wl ; seguido\nOtra cosa = ignorar\n")
open(os.path.join(TMP, "kb_fases.txt"), "w").write("\\b(title match|challenge)\\b => (título)\nFinal Preliminary => Final Preliminary\nPrelim => Preliminary\n")
os.environ.update(GTE_TORNEOS=os.path.join(TMP, "gte_torneos.txt"), KIFUBARA_TORNEOS=os.path.join(TMP, "kb_torneos.txt"),
                  KIFUBARA_FASES=os.path.join(TMP, "kb_fases.txt"))
sys.path.insert(0, os.path.join(ROOT, "kifumaster"))
spec = importlib.util.spec_from_file_location("kb_build", os.path.join(ROOT, "kifumaster", "kifu_build.py"))
kb = importlib.util.module_from_spec(spec); spec.loader.exec_module(kb)
import catalogo

R = lambda w, kifu, res, date: (f'<span class="tournament-result"><span class="tournament-result-item">{w}</span>'
                                + (f'<span class="tournament-result-item"><a href="/kifu/jp/{kifu}" type="application/x-go-sgf">{res}</a></span>'
                                   if kifu else f'<span class="tournament-result-item">{res}</span>')
                                + f'<span class="tournament-result-item">{date}</span></span>')
PAGE = f'''<html><main><article class="news-body"><h2>81st Honinbo</h2>
<section><h3>Title match</h3><div class="scrollable-content"><TABLE class="title-medium">
 <TR class="center"><TH>Players</TH>
  <TH><span class="tournament-result"><span class="tournament-result-item">1st round</span><span class="tournament-result-item">2026-05-13</span></span></TH></TR>
 <TR><TD class="back15">Ichiriki Ryo (Honinbo)</TD><TD class="center back0"></TD></TR>
 <TR><TD class="back6 bold">Otake Yu (9 dan)</TD><TD class="center back6"><a href="/kifu/jp/81_honinbo_tm_1" type="application/x-go-sgf">W+R</a></TD></TR>
</TABLE></div></section>
<section><h3>Tournament table</h3><div class="scrollable-content"><TABLE class="tournament-medium">
 <TR class="center"><TH>Players</TH><TH>1st round</TH><TH>Semifinals</TH><TH>Final</TH></TR>
 <TR><TD class="back0">Shibano Toramaru(K)</TD><TD rowspan="2" class="center">{R("Kono Rin","t_1_1","W+R","02-12")}</TD>
     <TD rowspan="3" class="center">{R("Kono Rin","t_sf_1","B+R","03-01")}</TD><TD rowspan="5" class="center">{R("Otake Yu","t_c","B+2.5","03-30")}</TD></TR>
 <TR><TD class="back1">Kono Rin(9d)</TD></TR>
 <TR><TD class="back0">Iyama Yuta(G)</TD></TR>
 <TR><TD class="back0">Otake Yu(9d)</TD><TD rowspan="2" class="center">{R("Otake Yu","","W+3.5","01-29")}</TD><TD rowspan="2" class="center"></TD></TR>
 <TR><TD class="back0">Wu Boyi(6d)</TD></TR>
</TABLE></div></section>
<section><h3>Last preliminary</h3><div class="table-wrap"><ul class="table-list"><li class="table-list_item"><div>
 <table class="inner-table"><thead class="inner-table_header"><tr><th>Players</th><th>Final</th></tr></thead><tbody>
 <tr><td>Hane Naoki(9d)</td><td rowspan="2">{R("Hane Naoki","","B+R","12-04")}</td></tr>
 <tr><td>Nyu Eiko(3d)</td></tr>
 </tbody></table></div></li></ul></div></section>
</article></main></html>'''

os.makedirs(os.path.join(DATA, "gte", "jp", "honinbo"))
open(os.path.join(DATA, "gte", "jp", "honinbo", "81.html"), "w", encoding="utf-8").write(PAGE)
json.dump({"jp/honinbo": {"en_curso": 81, "campeon": "Ichiriki Ryo", "edicion_campeon": 80, "ediciones": {"81": {"modificada": "2026-06-01T00:00:00", "leida": "2026-06-02T00:00:00"}}}},
          open(os.path.join(DATA, "gte", "estado.json"), "w"))
UU = "aaaaaaaa-bbbb-cccc-dddd-000000000001"
os.makedirs(os.path.join(DATA, "kifubara"))
rows = [("uuid", "negras", "blancas", "fecha", "torneo", "ronda", "resultado", "leida"),
        (UU, "Kono Rin", "Iyama Yuta", "2026-03-01", "Honinbo", "Semifinal", "B+R", ""),
        ("aaaaaaaa-bbbb-cccc-dddd-000000000002", "Ueno Asami", "Fujisawa Rina", "2026-11-05", "Women's League", "Round 3", "W+R", ""),
        ("aaaaaaaa-bbbb-cccc-dddd-000000000003", "Ueno Asami", "Nyu Eiko", "2026-10-05", "Women's League", "Prelim B", "B+R", ""),
        ("aaaaaaaa-bbbb-cccc-dddd-000000000004", "Ueno Asami", "Kato Chie", "2026-10-07", "Women's League", "Round 1", "B+R", ""),
        ("aaaaaaaa-bbbb-cccc-dddd-000000000005", "X", "Y", "2026-10-07", "Otra cosa", "", "B+R", ""),
        # Honinbo (con GtE, al día hasta el 2026-06-01): la 2.ª del título, jugada después, solo está en kifubara
        ("aaaaaaaa-bbbb-cccc-dddd-000000000006", "Ichiriki Ryo", "Otake Yu", "2026-06-10", "Honinbo", "Title Match Game 2", "W+R", ""),
        # …y la 3.ª, de antes de que GtE tocara la página pero después de la última partida que da: entra
        ("aaaaaaaa-bbbb-cccc-dddd-000000000009", "Otake Yu", "Ichiriki Ryo", "2026-05-20", "Honinbo", "Title Match Game 3", "B+R", ""),
        # …y una de antes de esa fecha que GtE no lista: manda GtE, no entra
        ("aaaaaaaa-bbbb-cccc-dddd-000000000007", "Kono Rin", "Otake Yu", "2026-04-20", "Honinbo", "Round 2", "B+R", ""),
        # …y una posterior con un jugador que no conocemos: no entra (cuando GtE la liste no casaría y se duplicaría)
        ("aaaaaaaa-bbbb-cccc-dddd-000000000008", "Kono Rin", "竹田和正", "2026-06-12", "Honinbo", "Round 3", "B+R", "")]
open(os.path.join(DATA, "kifubara", "games.tsv"), "w", encoding="utf-8").write("".join("\t".join(r) + "\n" for r in rows))
# el SGF de la partida de kifubara ya está en su sitio
os.makedirs(os.path.join(LISTS, "honinbo", "81"))
open(os.path.join(LISTS, "honinbo", "81", UU.replace("-", "") + ".sgf"), "w").write("(;GM[1])")

con = sqlite3.connect(":memory:")
con.executescript(kb.SCHEMA)
P = {}
for n in ("Kono Rin", "Shibano Toramaru", "Otake Yu", "Ichiriki Ryo", "Ueno Asami", "Fujisawa Rina", "Kato Chie"):
    P[n] = con.execute("INSERT INTO ar_players (name) VALUES (?)", (n,)).lastrowid
    con.execute("INSERT INTO ar_player_aliases VALUES (?,?,?)", (n, P[n], "canonical"))
con.execute("INSERT INTO ar_tournaments (slug, name, kind) VALUES ('honinbo', 'Honinbo', 'kifumaster')")
con.execute("INSERT INTO ar_tournaments (slug, name, kind) VALUES ('wl', 'Women League', 'promocionado')")
e81 = con.execute("INSERT INTO ar_editions (tournament_slug, slug, label, date_from, date_to, ord) VALUES ('honinbo','81','81st','2026-01-01','2026-06-30',0)").lastrowid
ewl = con.execute("INSERT INTO ar_editions (tournament_slug, slug, label, date_from, date_to, ord) VALUES ('wl','2026','2026','2026-10-01','2026-10-31',0)").lastrowid
s1 = con.execute("INSERT INTO ar_sections (edition_id, event_name, ord) VALUES (?, '81st Honinbo', 0)", (e81,)).lastrowid
s2 = con.execute("INSERT INTO ar_sections (edition_id, event_name, ord) VALUES (?, 'Women League', 0)", (ewl,)).lastrowid
ins = lambda gid, d, b, w, res, eid, sid, ph="": con.execute(
    "INSERT INTO ar_games (id, event_name, date, black_id, white_id, result, edition_id, section_id, phase, ord, has_sgf, visible, first_seen) "
    "VALUES (?,?,?,?,?,?,?,?,?,0,0,1,'x')", (gid, "e", d, b, w, res, eid, sid, ph))
ins("k" * 32, "2026-02-12", P["Shibano Toramaru"], P["Kono Rin"], "W+R", e81, s1)
ins("m" * 32, "2026-10-07", P["Ueno Asami"], P["Kato Chie"], "B+R", ewl, s2)        # la de kifubara 4 ya está

avisos = []
st = catalogo.ampliar(con, DATA, LISTS, avisos.append)
q = lambda sql, *a: con.execute(sql, a).fetchall()
nm = lambda i: q("SELECT name FROM ar_players WHERE id=?", i)[0][0]
games = {r[0]: r[1:] for r in q("SELECT g.id, s.event_name, g.phase, g.nivel, g.fuente, g.kifubara, g.gte, g.date, g.black_id, g.white_id, g.result, g.has_sgf, g.sgf_path FROM ar_games g JOIN ar_sections s ON s.id=g.section_id")}
check("sin avisos", avisos == [], avisos)
check("la que ya estaba: se anota nivel principal, kifu de GtE, fuente kifumaster", games["k" * 32][2:6] == ("principal", "kifumaster", None, "t_1_1"), games["k" * 32])
kid = UU.replace("-", "")
check("la que tiene kifubara: id = uuid sin guiones, fuente kifubara, con su SGF ya en su sitio",
      kid in games and games[kid][3:5] == ("kifubara", UU) and games[kid][10] == 1 and games[kid][11] == f"honinbo/81/{kid}.sgf", games.get(kid))
check("…en la sección del archivo donde está otra de su misma fase de GtE (no se parte el cuadro), con fecha del año de la edición",
      games[kid][0] == "81st Honinbo" and games[kid][1] == "" and games[kid][6] == "2026-03-01", games[kid])
gte = [v for v in games.values() if v[3] == "gte"]
check("4 partidas solo de GtE (título, final, 1.ª ronda, preliminar final)", len(gte) == 4, gte)
tit = [v for v in gte if v[2] == "titulo"]
check("título: nivel titulo, W+R → el ganador (Otake) lleva blancas", len(tit) == 1 and nm(tit[0][8]) == "Otake Yu" and tit[0][6] == "2026-05-13", tit)
fin = [v for v in gte if v[5] == "t_c"]
check("final B+2.5 → ganador con negras", len(fin) == 1 and nm(fin[0][7]) == "Otake Yu" and nm(fin[0][8]) == "Kono Rin")
lp = [v for v in gte if v[0] == "Last preliminary"]
check("preliminar final: fase Final Preliminary, fecha 12-04 del año anterior (es posterior a la edición)",
      len(lp) == 1 and lp[0][1:3] == ("Final Preliminary", "preliminar final") and lp[0][6] == "2025-12-04", lp)
check("jugador desconocido (Wu Boyi) creado", q("SELECT COUNT(*) FROM ar_players WHERE name='Wu Boyi'") == [(1,)])
wl = {v[4]: v for v in games.values() if v[4] and v[4].endswith(("02", "03"))}
check("liga sin GtE: entra la de kifubara en la edición por fecha (aunque sea posterior), sección kifubara",
      len(wl) == 2 and all(v[0] == "kifubara" and v[3] == "kifubara" for v in wl.values()), wl)
check("…con la fase de kifubara_fases", wl[UU[:-1] + "3"][1:3] == ("Preliminary", "preliminar") and wl[UU[:-1] + "2"][1:3] == ("", "principal"))
check("la de kifubara que ya estaba no se repite; ignorar no entra", st["kifubara_ya_en_archivo"] == 1 and not any(v[4] and v[4].endswith("05") for v in games.values()), dict(st))
k6, k7 = UU[:-1].replace("-", "") + "6", UU[:-1].replace("-", "") + "7"
check("con GtE: la de kifubara posterior a la última partida de GtE entra en la edición en curso",
      k6 in games and games[k6][3:5] == ("kifubara", UU[:-1] + "6") and q("SELECT edition_id FROM ar_games WHERE id=?", k6) == [(e81,)], games.get(k6))
check("…en la sección de su nivel (la del título), con nivel titulo y su ronda", games[k6][0] == "Title match" and games[k6][2] == "titulo"
      and q("SELECT ronda FROM ar_games WHERE id=?", k6) == [("Title Match Game 2",)] and nm(games[k6][8]) == "Otake Yu", games[k6])
check("…la anterior a esa fecha no entra (manda GtE)", k7 not in games and UU[:-1].replace("-", "") + "9" in games and st["kifubara_tras_gte"] == 2, dict(st))
check("…ni la de un jugador desconocido", UU[:-1].replace("-", "") + "8" not in games and st["kifubara_tras_gte_nombre_desconocido"] == 1, dict(st))
check("recuentos de la edición actualizados", q("SELECT game_count FROM ar_editions WHERE id=?", e81) == [(8,)], q("SELECT game_count FROM ar_editions"))
check("seguidos marcados (los de «; seguido»)", q("SELECT slug FROM ar_tournaments WHERE seguido = 1 ORDER BY slug") == [("honinbo",), ("wl",)])
check("edición en curso: la de GtE (sin terminar: el campeón es de la 80); sin GtE, la más reciente",
      q("SELECT slug, en_curso, gte_en_curso, gte_cerrada FROM ar_tournaments ORDER BY slug") == [("honinbo", e81, e81, 0), ("wl", ewl, None, None)], q("SELECT slug, en_curso, gte_en_curso, gte_cerrada FROM ar_tournaments"))
check("campeón de GtE guardado y resuelto a jugador", q("SELECT gte_campeon, gte_campeon_id, gte_edicion_campeon FROM ar_tournaments WHERE slug='honinbo'") == [("Ichiriki Ryo", P["Ichiriki Ryo"], "80")])
check("ronda de GtE en las nuevas y en la anotada", q("SELECT ronda FROM ar_games WHERE id=?", kid) == [("Semifinals",)] and q("SELECT ronda FROM ar_games WHERE id=?", "k" * 32) == [("1st round",)],
      q("SELECT id, ronda FROM ar_games"))
check("tipo de sección: nuevas por GtE (titulo, cuadro), la de kifumaster por votos, kifubara",
      dict(q("SELECT event_name, tipo FROM ar_sections")) == {"81st Honinbo": "cuadro", "Title match": "titulo", "Last preliminary": "cuadro",
                                                             "Women League": None, "kifubara": "kifubara"}, q("SELECT event_name, tipo FROM ar_sections"))
st2 = catalogo.ampliar(con, DATA, LISTS, avisos.append)
check("segunda pasada: no añade nada", not any(k.startswith("nuevas_") and v for k, v in st2.items()), dict(st2))
check("nivel_kifumaster", [catalogo.nivel_kifumaster(p, e) for p, e in (("", "Kisei Title Match"), ("", "Kisei"), ("Final Preliminary", ""), ("Preliminary B", ""))]
      == ["titulo", "principal", "preliminar final", "preliminar"])
# ── gte.txt: lo que hay que bajar de GtE ──
open(os.path.join(TMP, "gte_torneos.txt"), "w").write("jp/honinbo = honinbo\n")
os.makedirs(os.path.join(DATA, "kifubara"), exist_ok=True)
pend = catalogo.write_gte_lists(con, LISTS, DATA)
txt = open(os.path.join(LISTS, "honinbo", "81", "gte.txt"), encoding="utf-8").read().splitlines()[1:]
gte_ids = {l.split()[0] for l in txt}
solo_gte = {gid for gid, v in games.items() if v[5] and not v[4]}        # con kifu de GtE y sin uuid de kifubara (también la de kifumaster)
check("gte.txt: las que tienen kifu en GtE y no SGF (también una de kifumaster); no las que tiene kifubara ni las sin kifu",
      "k" * 32 in gte_ids and len(gte_ids) == 3 and gte_ids == solo_gte and kid not in gte_ids and pend == {"honinbo": len(solo_gte)} and all(l.split()[1].startswith("jp/") for l in txt), (txt, solo_gte))
os.remove(os.path.join(LISTS, "honinbo", "81", kid + ".sgf"))
with open(os.path.join(DATA, "kifubara", "descargas.tsv"), "w") as f:
    f.write("cuando\tid\tuuid\testado\n2026-12-15T10:00:00\t" + kid + "\t" + UU + "\thttp 404\n")
con.execute("UPDATE ar_games SET gte = 't_sf_1' WHERE id = ?", (kid,))
catalogo.write_gte_lists(con, LISTS, DATA)
check("gte.txt: la que kifubara no tiene (404) pasa a GtE", kid in open(os.path.join(LISTS, "honinbo", "81", "gte.txt")).read())
for gid in solo_gte | {kid}:
    rel = q("SELECT sgf_path FROM ar_games WHERE id=?", gid)[0][0] or f"honinbo/81/{gid}.sgf"
    os.makedirs(os.path.dirname(os.path.join(LISTS, rel)), exist_ok=True)
    open(os.path.join(LISTS, rel), "w").write("(;)")
check("gte.txt: sin nada pendiente, se borra", catalogo.write_gte_lists(con, LISTS, DATA) == {} and not os.path.exists(os.path.join(LISTS, "honinbo", "81", "gte.txt")))

# ── resultado desde el SGF ──
import collections as _c
G = lambda gid, bn, wn: con.execute("INSERT INTO ar_games (id, event_name, date, black_id, white_id, result, edition_id, section_id, phase, ord, has_sgf, sgf_path, visible, first_seen) "
                                     "VALUES (?,?,?,?,?,NULL,?,?,'',0,1,?,1,'x')", (gid, "e", "2026-04-01", P[bn], P[wn], e81, s1, f"honinbo/81/{gid}.sgf"))
cases = {"r" * 32: ("Kono Rin", "Otake Yu", "(;PB[Kono Rin]PW[Otake Yu]RE[B+R])"),            # mismos colores
         "s" * 32: ("Kono Rin", "Otake Yu", "(;PB[Otake Yu]PW[Kono Rin]RE[W+3.5])"),          # colores al revés en el SGF: gana Kono (negras nuestras)
         "t" * 32: ("Kono Rin", "Otake Yu", "(;PB[\u6cb3\u91ceKono Rin]PW[Nadie]RE[B+R])"),       # nombre con chino delante
         "u" * 32: ("Kono Rin", "Otake Yu", "(;PB[Fulano]PW[Mengano]RE[B+R])"),               # ninguno reconocido: no se toca
         "v" * 32: ("Kono Rin", "Otake Yu", "(;PB[Kono Rin]PW[Otake Yu]RE[Void])")}
for gid, (bn, wn, sgf) in cases.items():
    G(gid, bn, wn)
    open(os.path.join(LISTS, "honinbo", "81", gid + ".sgf"), "w", encoding="utf-8").write(sgf.encode().decode("unicode_escape"))
st3 = _c.Counter()
catalogo.results_from_sgf(con, LISTS, DATA, st3)
got = {gid: q("SELECT result FROM ar_games WHERE id=?", gid)[0][0] for gid in cases}
check("resultado del SGF: con nuestros colores (aunque el SGF los tenga al revés), nombre con chino, sin casar no se toca, Void tal cual",
      got == {"r" * 32: "B+R", "s" * 32: "B+3.5", "t" * 32: "B+R", "u" * 32: None, "v" * 32: "Void"}, (got, dict(st3)))

# ── resultado del texto largo, solo si no hay otro ──
txt = {"1" * 32: ("Black wins by resignation", None, "B+R"), "2" * 32: ("White wins by 1.5 points", None, "W+1.5"), "3" * 32: ("Black wins on time", None, "B+T"),
       "4" * 32: ("White wins by 0.25 stones", None, "W+0.25子"), "5" * 32: ("White wins", None, "W+"), "6" * 32: ("Black wins by forfeit", "", "B+F"),
       "7" * 32: ("Black wins by resignation", "W+R", "W+R"), "8" * 32: ("No result", None, None), "9" * 32: ("Black wins by 1 point", None, "B+1")}
for gid, (largo, corto, _) in txt.items():
    ins(gid, "2026-04-02", P["Kono Rin"], P["Otake Yu"], corto, e81, s1)
    con.execute("UPDATE ar_games SET result_text = ? WHERE id = ?", (largo, gid))
catalogo.results_from_text(con, _c.Counter())
got = {gid: q("SELECT result FROM ar_games WHERE id = ?", gid)[0][0] for gid in txt}
check("resultado del texto largo: cada forma, sin pisar el que hay", got == {k: v[2] for k, v in txt.items()}, got)
con.execute("DELETE FROM ar_games WHERE date = '2026-04-02'")

# ── final a tres partidas en días seguidos: cada partida de GtE casa con UNA del archivo ──
open(os.path.join(TMP, "gte_torneos.txt"), "w").write("jp/honinbo = honinbo\njp/kisei = kisei\n")
con.execute("INSERT INTO ar_tournaments (slug, name, kind) VALUES ('kisei', 'Kisei', 'kifumaster')")
ek = con.execute("INSERT INTO ar_editions (tournament_slug, slug, label, date_from, date_to, ord) VALUES ('kisei','50','50th','2026-12-01','2026-12-31',0)").lastrowid
sk = con.execute("INSERT INTO ar_sections (edition_id, event_name, ord) VALUES (?, '50th Kisei', 0)", (ek,)).lastrowid
for i, (d, b, w, r) in enumerate([("2026-12-08", "Kono Rin", "Otake Yu", "B+5.5"), ("2026-12-09", "Otake Yu", "Kono Rin", "B+R")]):
    con.execute("INSERT INTO ar_games (id, event_name, date, black_id, white_id, result, edition_id, section_id, phase, ord, has_sgf, visible, first_seen) "
                "VALUES (?,?,?,?,?,?,?,?,'',?,0,1,'x')", (f"f{i}" * 16, "e", d, P[b], P[w], r, ek, sk, i))
M3 = lambda rnd, w, k, res, d: (f'<span class="tournament-result match"><span class="tournament-result-item">{rnd}</span><span class="tournament-result-item">{w}</span>'
                               f'<span class="tournament-result-item"><a href="/kifu/jp/{k}" type="application/x-go-sgf">{res}</a></span><span class="tournament-result-item">{d}</span></span>')
PAGE2 = f'''<html><main><article class="news-body"><h2>50th Kisei</h2><section><h3>Tournament table</h3><div class="scrollable-content"><TABLE class="tournament-medium">
 <TR class="center"><TH>Players</TH><TH>Final</TH></TR>
 <TR><TD class="back0">Kono Rin(9d)</TD><TD rowspan="2" class="center">{M3("1st round", "Kono Rin", "50_k_f_1", "B+5.5", "2026-12-08")}{M3("2nd round", "Otake Yu", "50_k_f_2", "B+R", "2026-12-09")}{M3("3rd round", "Otake Yu", "50_k_f_3", "W+R", "2026-12-10")}</TD></TR>
 <TR><TD class="back0">Otake Yu(9d)</TD></TR>
</TABLE></div></section></article></main></html>'''
os.makedirs(os.path.join(DATA, "gte", "jp", "kisei"), exist_ok=True)
open(os.path.join(DATA, "gte", "jp", "kisei", "50.html"), "w", encoding="utf-8").write(PAGE2)
est = json.load(open(os.path.join(DATA, "gte", "estado.json")))
est["jp/kisei"] = {"en_curso": 50, "ediciones": {"50": {"modificada": "2026-12-11"}}}
json.dump(est, open(os.path.join(DATA, "gte", "estado.json"), "w"))
open(os.path.join(DATA, "kifubara", "games.tsv"), "w").write("uuid\tnegras\tblancas\tfecha\ttorneo\tronda\tresultado\tleida\n")
st4 = catalogo.ampliar(con, DATA, LISTS, avisos.append)
fin = q("SELECT date, ronda, gte, fuente FROM ar_games g JOIN ar_editions e ON e.id = g.edition_id WHERE e.tournament_slug = 'kisei' ORDER BY date")
check("final a tres en días seguidos: la 1.ª y la 2.ª casan con las suyas y la 3.ª entra nueva (no se queda con la del día anterior)",
      fin == [("2026-12-08", "Final 1st round", "50_k_f_1", "kifumaster"), ("2026-12-09", "Final 2nd round", "50_k_f_2", "kifumaster"), ("2026-12-10", "Final 3rd round", "50_k_f_3", "gte")], fin)

# ── calendario de GtE → ar_events (solo seguidos; edición por GtE o por número) ──
os.makedirs(os.path.join(DATA, "gte", "agenda"), exist_ok=True)
json.dump([{"date": "2026-12-20", "items": [{"name": "Kisei title match 1 (until 2026-12-21)", "link": "/news/jp/kisei/50/"},
                                              {"name": "Okan title match", "link": "/news/jp/okan/67/"}]},
           {"date": "2027-01-10", "items": [{"name": "Honinbo league", "link": "/news/jp/honinbo/81/"},
                                              {"name": "Kisei title match 2", "link": "/news/jp/kisei/52/"}]},
           {"date": "mal", "items": [{"name": "x", "link": "/news/jp/kisei/50/"}]}],
          open(os.path.join(DATA, "gte", "agenda", "2026-12.json"), "w"))
con.execute("UPDATE ar_tournaments SET seguido = 1 WHERE slug IN ('honinbo', 'kisei')")
con.execute("DELETE FROM ar_events")
st5 = catalogo.ampliar(con, DATA, LISTS, avisos.append)
ev = q("SELECT date, until, tournament_slug, edition_id, gte_edition, name FROM ar_events ORDER BY date, name")
check("calendario: solo seguidos, «until» aparte, edición de GtE → archivo (y la futura sin edición todavía)",
      ev == [("2026-12-20", "2026-12-21", "kisei", ek, "50", "Kisei title match 1"), ("2027-01-10", None, "honinbo", e81, "81", "Honinbo league"),
             ("2027-01-10", None, "kisei", None, "52", "Kisei title match 2")] and st5["agenda"] == 3, ev)

# ── el id no cambia si ya se bajó el SGF, y un ganador de GtE que contradice a la propia partida no se usa ──
import hashlib
est["jp/kisei"]["ediciones"] = {"51": {"modificada": "2027-01-20"}}
json.dump(est, open(os.path.join(DATA, "gte", "estado.json"), "w"))
open(os.path.join(DATA, "gte", "jp", "kisei", "51.html"), "w", encoding="utf-8").write(
    PAGE2.replace("50_k_f", "51_k_f").replace("2026-12-08", "2027-01-08").replace("2026-12-09", "2027-01-12").replace("2026-12-10", "2027-01-16"))
e51 = con.execute("INSERT INTO ar_editions (tournament_slug, slug, label, date_from, date_to, ord) VALUES ('kisei','51','51st','2027-01-01','2027-01-31',-1)").lastrowid
s51 = con.execute("INSERT INTO ar_sections (edition_id, event_name, ord) VALUES (?, '51st Kisei', 0)", (e51,)).lastrowid
ins("w" * 32, "2027-01-08", P["Kono Rin"], P["Otake Yu"], None, e51, s51)             # GtE: gana Kono (negras)
con.execute("UPDATE ar_games SET result_text = 'White wins by 5.5 points', sgf_path = 'kisei/51/w.sgf' WHERE id = ?", ("w" * 32,))
kbs = [("bbbbbbbb-0000-0000-0000-000000000002", "Otake Yu", "Kono Rin", "2027-01-12"), ("bbbbbbbb-0000-0000-0000-000000000003", "Kono Rin", "Otake Yu", "2027-01-16")]
open(os.path.join(DATA, "kifubara", "games.tsv"), "w").write("uuid\tnegras\tblancas\tfecha\ttorneo\tronda\tresultado\tleida\n"
    + "".join(f"{u}\t{b}\t{w}\t{d}\tKisei\tFinal\t\t\n" for u, b, w, d in kbs))
viejo = hashlib.md5(b"gte|jp/kisei|51|51_k_f_2").hexdigest()                          # la 2.ª ya se bajó de GtE; la 3.ª, no
os.makedirs(os.path.join(LISTS, "kisei", "51"), exist_ok=True)
open(os.path.join(LISTS, "kisei", "51", viejo + ".sgf"), "w").write("(;)")
SGFW = os.path.join(LISTS, "kisei", "51", "w.sgf")
open(SGFW, "w").write("(;PB[Kono Rin]PW[Otake Yu]RE[W+5.5])")
avisos.clear()
st6 = catalogo.ampliar(con, DATA, LISTS, avisos.append)
got = q("SELECT id, kifubara, has_sgf, result FROM ar_games WHERE edition_id = ? ORDER BY date", e51)
check("id estable: con SGF bajado conserva el de GtE (y gana el uuid de kifubara); sin SGF, el de kifubara",
      got[1][:3] == (viejo, kbs[0][0], 1) and got[2][:3] == (kbs[1][0].replace("-", ""), kbs[1][0], 0), got)
check("ganador contradictorio: el SGF no da la razón a GtE: no se usa, y avisa", got[0][3] is None and st6["ganador_distinto"] == 1 and any("w" * 32 in a for a in avisos), (got, avisos))
con.execute("DELETE FROM ar_games WHERE edition_id = ? AND id <> ?", (e51, "w" * 32))
viejo3 = os.path.join(LISTS, "kisei", "51", hashlib.md5(b"gte|jp/kisei|51|51_k_f_3").hexdigest() + ".sgf")
open(viejo3, "w").write("(;)")
guardado = dict(est["jp/kisei"])
est["jp/kisei"]["en_curso"] = "51"
open(catalogo.KB_TORNEOS, "a").write("Kisei = kisei ; seguido\n")
json.dump(est, open(os.path.join(DATA, "gte", "estado.json"), "w"))
catalogo.ampliar(con, DATA, LISTS, avisos.append)
check("la última de GtE, con su SGF ya bajado, no entra otra vez por kifubara", q("SELECT kifubara, COUNT(*) FROM ar_games WHERE edition_id = ? AND kifubara IS NOT NULL GROUP BY 1 ORDER BY 1", e51)
      == [(kbs[0][0], 1), (kbs[1][0], 1)], q("SELECT id, kifubara, date FROM ar_games WHERE edition_id = ?", e51))
os.remove(viejo3)
est["jp/kisei"] = guardado
json.dump(est, open(os.path.join(DATA, "gte", "estado.json"), "w"))
for name, sgf, exp in (("el SGF le da la razón: GtE", "(;PB[Kono Rin]PW[Otake Yu]RE[B+R])", "B+5.5"), ("…con los colores al revés en el SGF", "(;PB[Otake Yu]PW[Kono Rin]RE[W+R])", "B+5.5"),
                       ("…y en contra, al revés", "(;PB[Otake Yu]PW[Kono Rin]RE[B+R])", None), ("sin SGF: GtE", None, "B+5.5")):
    con.execute("UPDATE ar_games SET result = NULL WHERE id = ?", ("w" * 32,))
    os.remove(SGFW) if sgf is None else open(SGFW, "w").write(sgf)
    catalogo.ampliar(con, DATA, LISTS, avisos.append)
    check("ganador contradictorio, " + name, q("SELECT result FROM ar_games WHERE id = ?", "w" * 32) == [(exp,)], q("SELECT result FROM ar_games WHERE id = ?", "w" * 32))

# GtE con el año mal: la misma pareja, el mismo día y mes, en la misma edición
def con_fecha(d, label="81st"):
    c = sqlite3.connect(":memory:"); c.executescript(kb.SCHEMA)
    for i, n in enumerate(("Kono Rin", "Otake Yu"), 1):
        c.execute("INSERT INTO ar_players (id, name) VALUES (?,?)", (i, n))
    c.execute("INSERT INTO ar_tournaments (slug, name, kind) VALUES ('honinbo', 'Honinbo', 'kifumaster')")
    c.execute("INSERT INTO ar_editions (id, tournament_slug, slug, label, ord) VALUES (1, 'honinbo', ?, ?, 0)", (label[:2], label))
    c.execute("INSERT INTO ar_sections (id, edition_id, event_name, ord) VALUES (1, 1, 'x', 0)")
    c.execute("INSERT INTO ar_games (id, event_name, date, black_id, white_id, result, edition_id, section_id, phase, ord, has_sgf, visible, first_seen) VALUES ('f', 'e', ?, 2, 1, 'B+2.5', 1, 1, '', 0, 0, 1, 'x')", (d,))
    catalogo.ampliar(c, DATA, LISTS, lambda *a: None)
    return c.execute("SELECT id, date, kifubara FROM ar_games WHERE gte = 't_c'").fetchall()
check("año mal en GtE: es la nuestra, con nuestra fecha", con_fecha("2023-03-30") == [("f", "2023-03-30", None)], con_fecha("2023-03-30"))
check("…pero no si es otro día, ni si es de otra edición", con_fecha("2023-03-25")[0][0] != "f" and con_fecha("2023-03-30", "78th")[0][0] != "f")
kb_tsv = os.path.join(DATA, "kifubara", "games.tsv"); antes_tsv = open(kb_tsv, encoding="utf-8").read()
def en_kifubara(torneo):
    open(kb_tsv, "w", encoding="utf-8").write(antes_tsv + "\t".join(("aaaaaaaa-bbbb-cccc-dddd-0000000000f1", "Otake Yu", "Kono Rin", "2026-03-30", torneo, "Final", "B+2.5", "")) + "\n")
    try:
        return [r[2] is not None for r in con_fecha("2020-01-01")]
    finally:
        open(kb_tsv, "w", encoding="utf-8").write(antes_tsv)
check("la de kifubara es la misma si es del mismo torneo; si la pone en otro de los nuestros, no", (en_kifubara("Honinbo"), en_kifubara("Women's League")) == ([True], [False]))

# liga por equipos: GtE fecha la jornada y kifumaster, la partida
def liga(dias, res="B+R", tipo="equipos", nuestras=1, color=True, gte="B+3.5", con_db=False):
    c = sqlite3.connect(":memory:"); c.executescript(kb.SCHEMA)
    c.executemany("INSERT INTO ar_players (id, name) VALUES (?,?)", [(1, "Kono Rin"), (2, "Otake Yu")])
    c.execute("INSERT INTO ar_tournaments (slug, name, kind) VALUES ('honinbo', 'Honinbo', 'kifumaster')")
    c.execute("INSERT INTO ar_editions (id, tournament_slug, slug, label, ord) VALUES (1, 'honinbo', '81', '81st', 0)")
    c.execute("INSERT INTO ar_sections (id, edition_id, event_name, ord) VALUES (1, 1, 'x', 0)")
    for i in range(nuestras):
        d = str(__import__("datetime").date(2026, 1, 1) + __import__("datetime").timedelta(days=dias + i))
        c.execute("INSERT INTO ar_games (id, event_name, date, black_id, white_id, result, edition_id, section_id, phase, ord, has_sgf, visible, first_seen) VALUES (?, 'e', ?, ?, ?, ?, 1, 1, '', 0, 0, 1, 'x')",
                  (f"m{i}", d, *((1, 2) if color else (2, 1)), res))
    pp = catalogo.gp.parse_page
    catalogo.gp.parse_page = lambda h: (None, [dict(fase="League", ronda="1st round", ganador="Kono Rin", perdedor="Otake Yu", resultado=gte, fecha="2026-01-01", kifu="kl1", tipo=tipo)])
    try:
        catalogo.ampliar(c, DATA, LISTS, lambda *a: None)
    finally:
        catalogo.gp.parse_page = pp
    return c if con_db else c.execute("SELECT COUNT(*), SUM(gte = 'kl1' AND id LIKE 'm%') FROM ar_games").fetchone()
check("liga por equipos: a tres días o a un mes, es la misma partida", liga(3) == (1, 1) and liga(31) == (1, 1) and liga(3, res="W+R", color=False, gte="W+3.5") == (1, 1), (liga(3), liga(31)))
check("…no, si es la vuelta, si ganó el otro, si los colores van al revés, si hay dos posibles, o si no es una liga por equipos",
      [liga(50), liga(3, res="W+R"), liga(3, color=False), liga(3, nuestras=2)[1], liga(3, tipo="liga")] == [(2, 0), (2, 0), (2, 0), 0, (2, 0)], [liga(50), liga(3, res="W+R"), liga(3, color=False), liga(3, nuestras=2), liga(3, tipo="liga")])
def liga_kb(fecha, res="B+3.5"):
    open(kb_tsv, "w", encoding="utf-8").write(antes_tsv + "\t".join(("aaaaaaaa-bbbb-cccc-dddd-0000000000f3", "Kono Rin", "Otake Yu", fecha, "Honinbo", "League", res, "")) + "\n")
    try:
        return liga(0, nuestras=0, con_db=True).execute("SELECT date, kifubara LIKE '%f3' FROM ar_games WHERE gte = 'kl1'").fetchall()
    finally:
        open(kb_tsv, "w", encoding="utf-8").write(antes_tsv)
check("…y con la de kifubara, con su fecha; si ganó el otro, no", (liga_kb("2026-01-04"), liga_kb("2026-01-04", "W+R")) == ([("2026-01-04", 1)], [("2026-01-01", None)]), (liga_kb("2026-01-04"), liga_kb("2026-01-04", "W+R")))

# una errata que, al revés, es otro jugador
ce = sqlite3.connect(":memory:"); ce.executescript(kb.SCHEMA)
ce.executemany("INSERT INTO ar_players (id, name) VALUES (?,?)", [(1, "Li Xinchen"), (2, "Chen Linxin"), (3, "Ri Ishu"), (4, "Lee Ishu")])
quien_ = catalogo.kg.player_resolver(ce, {"Chen Linxin": {"Linxin Chen"}}, [("Li Xinchen", "Lin Xinchen"), ("Ri Ishu", "Lee Ishu")])
check("alias de una errata: es ese, y el otro sigue siendo el otro; entre dos que existen, los dos", [quien_(x) for x in ("Lin Xinchen", "Chen Linxin", "Li Xinchen", "Lee Ishu")] == [{1}, {2}, {1}, {3, 4}], [quien_(x) for x in ("Lin Xinchen", "Chen Linxin", "Li Xinchen", "Lee Ishu")])

# dos jugadores a los que lleva el mismo nombre: si uno se llama justo así, es ese
def de_quien(nombre):
    al = os.path.join(TMP, "no.txt"); open(al, "w").write("Kono Rin = Otake Yu\n")
    open(kb_tsv, "w", encoding="utf-8").write(antes_tsv + "\t".join(("aaaaaaaa-bbbb-cccc-dddd-0000000000f2", nombre, "Nyu Eiko", "2026-10-20", "Women's League", "Final", "B+R", "")) + "\n")
    try:
        c = sqlite3.connect(":memory:"); c.executescript(kb.SCHEMA)
        c.executemany("INSERT INTO ar_players (id, name) VALUES (?,?)", [(1, "Kono Rin"), (2, "Otake Yu"), (3, "Nyu Eiko")])
        c.execute("INSERT INTO ar_tournaments (slug, name, kind) VALUES ('wl', 'WL', 'promocionado')")
        c.execute("INSERT INTO ar_editions (id, tournament_slug, slug, label, date_from, date_to, ord) VALUES (1, 'wl', '2026', '2026', '2026-10-01', '2026-10-31', 0)")
        c.execute("INSERT INTO ar_games (id, event_name, date, black_id, white_id, result, edition_id, phase, ord, has_sgf, visible, first_seen) VALUES ('z', 'e', '2026-10-07', 1, 3, 'B+R', 1, '', 0, 0, 1, 'x')")
        catalogo.ampliar(c, DATA, LISTS, lambda *a: None)
        return c.execute("SELECT black_id FROM ar_games WHERE kifubara LIKE '%f2'").fetchall()
    finally:
        os.remove(al); open(kb_tsv, "w", encoding="utf-8").write(antes_tsv)
check("un alias no se lleva las partidas de quien se llama justo así", (de_quien("Otake Yu"), de_quien("Kono Rin")) == ([(2,)], [(1,)]), (de_quien("Otake Yu"), de_quien("Kono Rin")))

# correcciones de una partida que aún no existe: se devuelven para pasarlas después (competiciones trae finales de kifubara)
cc = sqlite3.connect(":memory:"); cc.executescript(kb.SCHEMA)
cc.execute("INSERT INTO ar_players (id, name) VALUES (1, 'Kono Rin'), (2, 'Otake Yu')")
av_ = []
faltan_ = catalogo.apply_corrections(cc, {"f" * 32: [("ocultar", "")]}, set(), av_.append, diferir=True)
cc.execute("INSERT INTO ar_games (id, date, black_id, white_id, result, edition_id, has_sgf, visible, first_seen, fuente) VALUES (?, '2026-01-01', 1, 2, 'B+R', 1, 0, 1, 'x', 'kifubara')", ("f" * 32,))
catalogo.apply_corrections(cc, faltan_, set(), av_.append)
check("correcciones: la que aún no existe no avisa, se devuelve y luego se aplica", av_ == [] and faltan_ == {"f" * 32: [("ocultar", "")]}
      and cc.execute("SELECT visible FROM ar_games").fetchone() == (0,), (av_, faltan_))

# GtE: la temporada del título de la página («2007 Korean Baduk League») dice la edición de una liga por temporadas
check("GtE: temporada del título de la página", [catalogo.TEMPORADA.search(x).group(1) if catalogo.TEMPORADA.search(x) else None for x in
      ("<h2>2007 Korean Baduk League</h2>", "<h2 class='t'> 2025-2026 Korea Baduk League</h2>", "<h2>5th Korea Baduk League</h2>")] == ["2007", "2025-2026", None])

# botón Fix: arreglos.json → correcciones (resultado, sin_sgf al final), fases y alias
import json as _json, arreglos
_af = os.path.join(tempfile.mkdtemp(), "arreglos.json")
_json.dump({"arreglos": [{"n": 1, "tipo": "resultado", "partida": "A" * 32, "valor": "W+R", "activo": True},
                         {"n": 2, "tipo": "sin_sgf", "partida": "b" * 32, "valor": "", "activo": True},
                         {"n": 3, "tipo": "ocultar", "partida": "c" * 32, "valor": "", "activo": False},
                         {"n": 4, "tipo": "fase", "partida": "d" * 32, "valor": "r8", "activo": True},
                         {"n": 5, "tipo": "edicion", "partida": "e" * 32, "valor": "kisei/50", "activo": True}]}, open(_af, "w"))
_l = arreglos.leer(_af)
check("arreglos: solo los activos; correcciones con las ops de siempre y las nuevas; fases aparte",
      arreglos.correcciones(_l) == {"a" * 32: [("resultado", "W+R")], "b" * 32: [("sin_sgf", "")], "e" * 32: [("->", "kisei/50")]}
      and arreglos.fases(_l) == {"d" * 32: "r8"}, arreglos.correcciones(_l))
cf = sqlite3.connect(":memory:"); cf.executescript(kb.SCHEMA)
cf.execute("INSERT INTO ar_games (id, result, has_sgf, visible, first_seen) VALUES (?, 'B+R', 1, 1, 'x'), (?, 'B+R', 1, 1, 'x')", ("a" * 32, "b" * 32))
catalogo.aplicar_finales(cf, arreglos.correcciones(_l))
check("arreglos: resultado y sin_sgf al final de la pasada", cf.execute("SELECT result, has_sgf FROM ar_games ORDER BY id").fetchall() == [("W+R", 1), ("B+R", 0)])

# jugadores_iguales.txt
def juntos(sgf1, sgf2, fecha2="2025-06-01", res2="B+R"):
    c = sqlite3.connect(":memory:"); c.executescript(kb.SCHEMA)
    for i, n in enumerate(("Ri Ishu", "Lee Ishu", "Kono Rin"), 1):
        c.execute("INSERT INTO ar_players (id, name) VALUES (?,?)", (i, n)); c.execute("INSERT INTO ar_player_aliases VALUES (?,?,'canonical')", (n, i))
    for i, (b, d, s, r) in enumerate(((1, "2025-06-01", sgf1, "B+R"), (2, fecha2, sgf2, res2))):
        c.execute("INSERT INTO ar_games (id, date, black_id, white_id, result, edition_id, has_sgf, visible, first_seen) VALUES (?,?,?,3,?,1,?,1,'x')", ("ab"[i], d, b, r, s))
    av = []
    n = catalogo.juntar_jugadores(c, IG, av.append)
    return n, c.execute("SELECT id, black_id, visible FROM ar_games ORDER BY id").fetchall(), c.execute("SELECT alias, player_id FROM ar_player_aliases ORDER BY 1").fetchall(), c.execute("SELECT COUNT(*) FROM ar_players").fetchone()[0], len(av)
IG = os.path.join(TMP, "iguales.txt"); open(IG, "w").write("Ri Ishu = Lee Ishu  # el mismo\nRi Ishu = No Existe\nNadie = Kono Rina\n")
check("jugadores iguales: partidas y nombres a una ficha; la repetida se oculta", juntos(0, 0) == (1, [("a", 1, 1), ("b", 1, 0)], [("Kono Rin", 3), ("Lee Ishu", 1), ("Ri Ishu", 1)], 2, 0), juntos(0, 0))
check("…se queda la que tiene SGF", juntos(0, 1)[1] == [("a", 1, 0), ("b", 1, 1)] and juntos(1, 0)[1] == [("a", 1, 1), ("b", 1, 0)])
check("…otro día u otro resultado: las dos", juntos(0, 0, "2025-06-02")[1][1][2] == 1 and juntos(0, 0, res2="W+R")[1][1][2] == 1)
open(IG, "w").write("No Esta = Lee Ishu\n")
check("…si no existe el que se queda, avisa y no toca nada", juntos(0, 0)[0] == 0 and juntos(0, 0)[4] == 1 and juntos(0, 0)[3] == 3)

D = __import__("datetime").date
for caso, args, exp in (("la final, después de la última nota y del año siguiente al de las semifinales", ("06-23", D(2025, 6, 23), D(2024, 1, 27)), "2025-06-23"),
                        ("la página va por detrás de las partidas", ("12-17", D(2026, 12, 4), D(2026, 10, 9)), "2026-12-17"),
                        ("las primeras partidas, antes de que se hiciera la tabla", ("06-19", D(2025, 9, 5), D(2025, 7, 7)), "2025-06-19"),
                        ("cabe en dos años: el que no pasa de la última fecha", ("10-20", D(2026, 10, 2), D(2025, 7, 25)), "2025-10-20"),
                        ("sin notas, el último que no es futuro", ("12-25", D(2026, 6, 1), None), "2025-12-25")):
    check("año de una partida de GtE: " + caso, catalogo._anios(*args)[0] == exp, catalogo._anios(*args))

print(f"\n{N - F}/{N}" + (" TODO OK" if not F else f"  {F} FALLOS"))
sys.exit(1 if F else 0)
