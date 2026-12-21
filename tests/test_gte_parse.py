#!/usr/bin/env python3
"""Tests de kifumaster/gte_parse.py con páginas pequeñas escritas a mano que imitan cada tipo de tabla de GtE
(no se suben páginas de GtE al repositorio). Si existe data/gte con páginas reales, comprueba además que no se
pierde ningún kifu y que toda partida tiene ganador y perdedor.
    python tests/test_gte_parse.py"""
import glob, importlib.util, os, re, sys

N = F = 0
def check(name, cond, extra=""):
    global N, F
    N += 1
    print(("PASS " if cond else "FAIL ") + name + ("" if cond or not extra else "  " + str(extra)[:900]))
    F += 0 if cond else 1

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
spec = importlib.util.spec_from_file_location("gp", os.path.join(ROOT, "kifumaster", "gte_parse.py"))
gp = importlib.util.module_from_spec(spec); spec.loader.exec_module(gp)
R = lambda w, kifu, res, date: (f'<span class="tournament-result"><span class="tournament-result-item">{w}</span>'
                                + (f'<span class="tournament-result-item"><a href="/kifu/jp/{kifu}" type="application/x-go-sgf">{res}</a></span>'
                                   if kifu else f'<span class="tournament-result-item">{res}</span>')
                                + f'<span class="tournament-result-item">{date}</span></span>')
G = lambda games: [(g["fase"], g["ronda"], g["ganador"], g["perdedor"], g["resultado"], g["fecha"], g["kifu"], g["tipo"]) for g in games]

# ── 1) título + cuadro con pase directo + preliminar (inner-table) ──
PAGE = f'''<html><main><article class="news-body"><h2>81st Honinbo</h2>
<section><h3>Title match</h3><div class="scrollable-content"><TABLE class="title-medium">
 <TR class="center"><TH>Players</TH>
  <TH><span class="tournament-result"><span class="tournament-result-item">1st round</span><span class="tournament-result-item">2026-05-13</span><span class="tournament-result-item">Shiga</span></span></TH>
  <TH><span class="tournament-result"><span class="tournament-result-item">2nd round</span><span class="tournament-result-item">2026-05-20</span></span></TH>
  <TH><span class="tournament-result"><span class="tournament-result-item">3rd round</span><span class="tournament-result-item">2026-06-03</span></span></TH></TR>
 <TR><TD class="back15">Ichiriki Ryo (Honinbo)</TD><TD class="center back0"></TD>
  <TD class="center back15"><a href="/kifu/jp/81_honinbo_tm_2" type="application/x-go-sgf">W+1.5</a></TD><TD class="center back0"></TD></TR>
 <TR><TD class="back6 bold">Fukuoka Kotaro (7 dan)</TD>
  <TD class="center back6"><a href="/kifu/jp/81_honinbo_tm_1" type="application/x-go-sgf">W+R</a></TD><TD class="center back0"></TD>
  <TD class="center back6"><a href="/kifu/jp/81_honinbo_tm_3" type="application/x-go-sgf">B+R</a></TD></TR>
</TABLE></div></section>
<section><h3>Tournament table</h3><div class="scrollable-content"><TABLE class="tournament-medium">
 <TR class="center"><TH>Players</TH><TH>1st round</TH><TH>Semifinals</TH><TH>Challenger<br/>decision<br/>match</TH></TR>
 <TR><TD class="back0">Shibano Toramaru(K)</TD><TD rowspan="2" class="center">{R("Kono Rin","t_1_1","W+R","02-12")}</TD>
     <TD rowspan="3" class="center">{R("Kono Rin","t_sf_1","B+R","03-01")}</TD><TD rowspan="5" class="center">{R("Otake Yu","t_c","B+2.5","03-30")}</TD></TR>
 <TR><TD class="back1">Kono Rin(9d)</TD></TR>
 <TR><TD class="back0">Iyama Yuta(G)</TD></TR>
 <TR><TD class="back0">Otake Yu(9d)</TD><TD rowspan="2" class="center">{R("Otake Yu","","W+3.5","01-29")}</TD><TD rowspan="2" class="center"></TD></TR>
 <TR><TD class="back0"><span class="text-japan">(jp)</span>Wu Boyi(6d)</TD></TR>
</TABLE></div></section>
<section><h3>Preliminary tournament A</h3><div class="table-wrap"><ul class="table-list"><li class="table-list_item"><div>
 <table class="inner-table"><thead class="inner-table_header"><tr><th>Players</th><th>1st round</th><th>Final</th></tr></thead><tbody>
 <tr><td>Ishikure Ikuro(9d)</td><td rowspan="2">{R("Ishikure Ikuro","","B+5.5","09-04")}</td><td rowspan="4">{R("Terayama Rei","pa_f_6","W+R","10-23")}</td></tr>
 <tr><td>Nakaonoda Tomomi(4d)</td></tr>
 <tr><td>Terayama Rei(7d)</td><td rowspan="2">{R("Terayama Rei","pa_13","W+R","10-16")}</td></tr>
 <tr><td>Nyu Eiko(3d)</td></tr>
 <tr><td>Solo Jugador(5d)</td><td rowspan="2"><span class="tournament-result"><span class="tournament-result-item"></span><span class="tournament-result-item"></span><span class="tournament-result-item">12-17</span></span></td><td></td></tr>
 <tr><td>Otro Jugador(5d)</td></tr>
 </tbody></table></div></li></ul></div></section>
</article></main></html>'''
h2, games = gp.parse_page(PAGE)
g = G(games)
check("título de la edición", h2 == "81st Honinbo", h2)
check("título: 3 partidas con ganador en su fila, perdedor el otro y fecha completa de la cabecera",
      g[:3] == [("Title match", "1st round", "Fukuoka Kotaro", "Ichiriki Ryo", "W+R", "2026-05-13", "81_honinbo_tm_1", "titulo"),
                ("Title match", "2nd round", "Ichiriki Ryo", "Fukuoka Kotaro", "W+1.5", "2026-05-20", "81_honinbo_tm_2", "titulo"),
                ("Title match", "3rd round", "Fukuoka Kotaro", "Ichiriki Ryo", "B+R", "2026-06-03", "81_honinbo_tm_3", "titulo")], g[:3])
cuadro = [x for x in g if x[0] == "Tournament table"]
check("cuadro: primera ronda (Kono Rin gana a Shibano; rango «(K)» fuera)", ("Tournament table", "1st round", "Kono Rin", "Shibano Toramaru", "W+R", "02-12", "t_1_1", "cuadro") in cuadro, cuadro)
check("cuadro: pase directo (Iyama, sin partida en 1.ª ronda) es el rival de la semifinal", ("Tournament table", "Semifinals", "Kono Rin", "Iyama Yuta", "B+R", "03-01", "t_sf_1", "cuadro") in cuadro, cuadro)
check("cuadro: partida sin kifu pero con resultado; prefijo de país «(jp)» fuera", ("Tournament table", "1st round", "Otake Yu", "Wu Boyi", "W+3.5", "01-29", "", "cuadro") in cuadro, cuadro)
check("cuadro: la final cruza a los ganadores de cada lado; <br> de la cabecera como espacio",
      ("Tournament table", "Challenger decision match", "Otake Yu", "Kono Rin", "B+2.5", "03-30", "t_c", "cuadro") in cuadro, cuadro)
check("cuadro: 4 partidas (la casilla vacía no cuenta)", len(cuadro) == 4, cuadro)
pre = [x for x in g if x[0] == "Preliminary tournament A"]
check("preliminar: 3 partidas; la que solo tiene fecha (sin jugar) no cuenta",
      sorted(x[2:5] for x in pre) == sorted([("Ishikure Ikuro", "Nakaonoda Tomomi", "B+5.5"), ("Terayama Rei", "Nyu Eiko", "W+R"), ("Terayama Rei", "Ishikure Ikuro", "W+R")]), pre)

# ── 2) liga cruzada (formato a: columna = rival) y (b: la casilla nombra al rival) ──
LIGA = f'''<main><article><h2>51st Kisei</h2><section><h3>League S</h3><TABLE class="league-narrow">
 <TR><TH>Rank</TH><TH>Players</TH><TD>I.R</TD><TD>K.K</TD><TD>I.Y</TD><TH colspan="2">Result</TH></TR>
 <TR class="league-row"><TD>1</TD><TD>Ichiriki Ryo(M)</TD><TD>-</TD>
  <TD><span class="tournament-result"><span class="tournament-result-item"><a href="/kifu/jp/51_kisei_ls_06">B+R</a></span><span class="tournament-result-item">06-25</span></span></TD>
  <TD><span class="tournament-result"><span class="tournament-result-item">X</span><span class="tournament-result-item">05-28</span></span></TD><TD>1-1</TD><TD>1</TD></TR>
 <TR class="league-row"><TD>2</TD><TD>Kyo Kagen(9d)</TD>
  <TD><span class="tournament-result"><span class="tournament-result-item">X</span><span class="tournament-result-item">06-25</span></span></TD><TD>-</TD>
  <TD><span class="tournament-result"><span class="tournament-result-item">X</span><span class="tournament-result-item">09-03</span></span></TD><TD>0-2</TD><TD>3</TD></TR>
 <TR class="league-row"><TD>3</TD><TD>Iyama Yuta(G)</TD>
  <TD><span class="tournament-result"><span class="tournament-result-item"><a href="/kifu/jp/51_kisei_ls_02">W+R</a></span><span class="tournament-result-item">05-28</span></span></TD>
  <TD><span class="tournament-result"><span class="tournament-result-item">O</span><span class="tournament-result-item">09-03</span></span></TD><TD>-</TD><TD>2-0</TD><TD>2</TD></TR>
</TABLE></section>
<section><h3>League C</h3><TABLE class="league-wide"><TR><TH>No</TH><TH>Players</TH><TH>1</TH><TH>2</TH><TH>Result</TH></TR>
 <TR><TD>25</TD><TD>Sotoyanagi Sebun(5d)</TD>
  <TD><span class="tournament-result"><span class="tournament-result-item">Shida Tatsuya</span><span class="tournament-result-item">X</span><span class="tournament-result-item">05-28</span></span></TD>
  <TD><span class="tournament-result"><span class="tournament-result-item">Terayama Rei</span><span class="tournament-result-item"><a href="/kifu/jp/51_kisei_lc_2_1">W+R</a></span><span class="tournament-result-item">06-22</span></span></TD><TD>1-1</TD></TR>
 <TR><TD>26</TD><TD>Shida Tatsuya(8d)</TD>
  <TD><span class="tournament-result"><span class="tournament-result-item">Sotoyanagi Sebun</span><span class="tournament-result-item"><a href="/kifu/jp/51_kisei_lc_1_1">W+R</a></span><span class="tournament-result-item">05-28</span></span></TD>
  <TD><span class="tournament-result"><span class="tournament-result-item">-</span></span></TD><TD>1-0</TD></TR>
</TABLE></section></article></main>'''
h2, games = gp.parse_page(LIGA)
g = G(games)
check("liga (a): Ichiriki gana a Kyo con kifu", ("League S", "", "Ichiriki Ryo", "Kyo Kagen", "B+R", "06-25", "51_kisei_ls_06", "liga") in g, g)
check("liga (a): Iyama gana a Ichiriki; «O» sin kifu también cuenta (sin resultado)",
      ("League S", "", "Iyama Yuta", "Ichiriki Ryo", "W+R", "05-28", "51_kisei_ls_02", "liga") in g and ("League S", "", "Iyama Yuta", "Kyo Kagen", "", "09-03", "", "liga") in g, g)
check("liga (a): las «X» no cuentan (3 partidas en la S)", len([x for x in g if x[0] == "League S"]) == 3, g)
check("liga (b): la casilla nombra al rival", ("League C", "", "Sotoyanagi Sebun", "Terayama Rei", "W+R", "06-22", "51_kisei_lc_2_1", "liga") in g
      and ("League C", "", "Shida Tatsuya", "Sotoyanagi Sebun", "W+R", "05-28", "51_kisei_lc_1_1", "liga") in g and len([x for x in g if x[0] == "League C"]) == 2, g)

# ── 3) final a varias partidas en una casilla; tabla antigua sin spans (texto con <br>) ──
FINAL = f'''<main><article><h2>31st GS Caltex Cup</h2><section><h3>Tournament table</h3><TABLE class="tournament-wide">
 <TR class="center"><TH>Players</TH><TH>Final</TH></TR>
 <TR><TD>Shin Minjun(9d)</TD><TD rowspan="2">
   <span class="tournament-result match"><span class="tournament-result-item">1st round</span><span class="tournament-result-item">Shin Minjun</span><span class="tournament-result-item"><a href="/kifu/kr/31_gs_t_f_1">B+0.5</a></span><span class="tournament-result-item">06-20</span></span>
   <span class="tournament-result match"><span class="tournament-result-item">2nd round</span><span class="tournament-result-item">Park Junghwan</span><span class="tournament-result-item"><a href="/kifu/kr/31_gs_t_f_2">W+R</a></span><span class="tournament-result-item">06-21</span></span>
   <span class="tournament-result match"><span class="tournament-result-item">3rd round</span><span class="tournament-result-item">Shin Minjun</span><span class="tournament-result-item"><a href="/kifu/kr/31_gs_t_f_3">B+R</a></span><span class="tournament-result-item">07-04</span></span>
   <span class="tournament-result match"><span class="tournament-result-item">Shin Minjun</span><span class="tournament-result-item">won by 2-1</span></span></TD></TR>
 <TR><TD>Park Junghwan(9d)</TD></TR></TABLE></section>
<section><h3>Preliminary tournament</h3><table class="inner-table"><thead><tr><th>Players</th><th>1st round<br/>12-28</th><th>Final<br/>12-30</th></tr></thead><tbody>
 <TR><TD>Tang Weixing(9d)</TD><TD rowspan="2">Li Qincheng<br/>B+R</TD><TD rowspan="4">Zhao Chenyu<br/><a href="/kifu/cn/5qspf1">W+R</a></TD></TR>
 <TR><TD>Li Qincheng(9d)</TD></TR>
 <TR><TD>Zhao Chenyu(8d)</TD><TD rowspan="2">Zhao Chenyu<br/></TD></TR>
 <TR><TD>Li Yuang(3d)</TD></TR></tbody></table></section></article></main>'''
h2, games = gp.parse_page(FINAL)
g = G(games)
check("final a 3 partidas: una por partida, con su ronda; el resumen «won by» no cuenta",
      [x[1:7] for x in g if x[0] == "Tournament table"] == [("Final 1st round", "Shin Minjun", "Park Junghwan", "B+0.5", "06-20", "31_gs_t_f_1"),
                                                            ("Final 2nd round", "Park Junghwan", "Shin Minjun", "W+R", "06-21", "31_gs_t_f_2"),
                                                            ("Final 3rd round", "Shin Minjun", "Park Junghwan", "B+R", "07-04", "31_gs_t_f_3")], g)
pre = [x for x in g if x[0] == "Preliminary tournament"]
check("tabla antigua: ganador y resultado por <br>, fecha de la cabecera; el pase sin resultado no es partida pero sí lleva al ganador",
      pre == [("Preliminary tournament", "1st round", "Li Qincheng", "Tang Weixing", "B+R", "12-28", "", "cuadro"),
              ("Preliminary tournament", "Final", "Zhao Chenyu", "Li Qincheng", "W+R", "12-30", "5qspf1", "cuadro")], pre)

# ── 4) liga por equipos y eliminatoria tipo Nongshim ──
EQ = '''<main><article><h2>28th Chinese A League</h2><section><h3>League competition schedule</h3>
<div id="round-15" class="table-wrap"><h4>15th round at 2026-09-21.</h4><ul class="table-list"><li class="table-list_item">
<ul class="table-list_item_table-wrap inner-table al_winloss">
 <li class="table-row table-row-header"><div class="table-column al_category"></div><div class="table-column al_name">Home Ground</div><div class="table-column al_result">Result</div><div class="table-column al_name">Visitor</div></li>
 <li class="table-row"><div class="table-column al_category"></div><div class="table-column al_name back11">Team Guizhou</div><div class="table-column al_result">1-3</div><div class="table-column al_name back14">Team Hangzhou</div></li>
 <li class="table-row"><div class="table-column al_category"></div><div class="table-column al_name back0"> Chen Zijian(8d) </div><div class="table-column al_result score back14"> W+2.5 </div><div class="table-column al_name back14"> Duan Boyao(8d) </div></li>
 <li class="table-row"><div class="table-column al_category">C</div><div class="table-column al_name back11"> Jiang Weijie(9d) </div><div class="table-column al_result score back11"><a href="/kifu/cn/28_al_15_1">W+R</a></div><div class="table-column al_name back0"> Han Moyang(7d) </div></li>
 <li class="table-row"><div class="table-column al_category"></div><div class="table-column al_name back0"></div><div class="table-column al_result score back0"></div><div class="table-column al_name back0"></div></li>
</ul></li></ul></div></section>
<section><h3>Knockout competition tournament</h3><div class="table-wrap"><ul class="table table-box">
 <li class="table-row table-row-header"><div class="knockout_player">Players</div><div class="knockout_result">Result</div><div class="knockout_player">Players</div><div class="knockout_date">Date</div></li>
 <li class="table-row"><div class="knockout_player back1"><span class="text-china">(cn)</span>Yang Dingxin(9d)</div><div class="knockout_result score back1"><a href="/kifu/wr/28_nc_01">B+R</a></div><div class="knockout_player back0"><span class="text-japan">(jp)</span>Fukuoka Kotaro(8d)</div><div class="knockout_date back0">2026-09-09</div></li>
 <li class="table-row"><div class="knockout_player back0">Yang Dingxin(9d)</div><div class="knockout_result score back2"><a href="/kifu/wr/28_nc_04">W+R</a></div><div class="knockout_player back2">Byun Sangil(9d)</div><div class="knockout_date back0">2026-09-12</div></li>
</ul></div></section></article></main>'''
h2, games = gp.parse_page(EQ)
g = G(games)
check("liga por equipos: ganador por el color del resultado, ronda y fecha del <h4>; filas vacías y marcador fuera",
      [x for x in g if x[7] == "equipos"] == [("League competition schedule", "15th round", "Duan Boyao", "Chen Zijian", "W+2.5", "2026-09-21", "", "equipos"),
                                             ("League competition schedule", "15th round", "Jiang Weijie", "Han Moyang", "W+R", "2026-09-21", "28_al_15_1", "equipos")], g)
check("eliminatoria Nongshim: ganador por color, prefijo de país fuera, fecha completa",
      [x for x in g if x[7] == "eliminatoria"] == [("Knockout competition tournament", "", "Yang Dingxin", "Fukuoka Kotaro", "B+R", "2026-09-09", "28_nc_01", "eliminatoria"),
                                                  ("Knockout competition tournament", "", "Byun Sangil", "Yang Dingxin", "W+R", "2026-09-12", "28_nc_04", "eliminatoria")], g)

# ── 5) nombres ──
check("clean_name", [gp.clean_name(x) for x in ("Shibano Toramaru(K)", "Ichiriki Ryo (Honinbo)", "(jp)Fujisawa Rina(7d)", "  Lee  Sedol ", "(sa)Stephanie Lu", "Kim Seongjae(9d")]
      == ["Shibano Toramaru", "Ichiriki Ryo", "Fujisawa Rina", "Lee Sedol", "Stephanie Lu", "Kim Seongjae"])

# ── 6) páginas reales, si las hay (no están en el repositorio) ──
real = sorted(glob.glob(os.path.join(os.environ.get("KIFU_DATA", os.path.join(ROOT, "kifumaster", "data")), "gte", "*", "*", "*.html")))
EQ = """<article><h3>Post season</h3><table><tr><th>Players</th><th>Final</th></tr><tr><td>Team A(9-5)</td><td rowspan="2">
<span class="tournament-result match"><span class="tournament-result-item">1st round</span><span class="tournament-result-item">Team B</span></span>
<span class="tournament-result match"><span class="tournament-result-item">Team B</span><span class="tournament-result-item">won by 2-1</span></span></td></tr>
<tr><td>Team B(8-6)</td></tr></table>
<h3>Final rank</h3><table><tr><th>Rank</th><th>Players</th></tr><tr><td>1</td><td>Team A</td></tr><tr><td>2</td><td>Team B</td></tr></table>
<section id="members"><h3>Team &amp; Member</h3><ul><li><span class="table-column teamname back1">Team A</span></li>
<li><span class="table-column player"> Shin Jinseo(9d) </span></li><li><span class="table-column player">Park Junghwan(9d)</span></li>
<li><span class="table-column teamname back2">Team B</span></li><li><span class="table-column player">Byun Sangil(9d)</span></li></ul></section></article>"""
eq = gp.parse_equipos(EQ)
check("equipos: jugadores, clasificación y campeón (la final de los playoffs, no el primero de la liga)",
      eq == {"equipos": {"Team A": ["Shin Jinseo", "Park Junghwan"], "Team B": ["Byun Sangil"]}, "orden": ["Team A", "Team B"], "campeon": "Team B"}, eq)
eq2 = gp.parse_equipos(EQ.split("<h3>Final rank")[0].replace("Post season", "League") + "</article>")
check("equipos: sin playoffs ni clasificación, sin campeón", eq2["campeon"] == "" , eq2)
VIEJA = """<article><h2>2007 Korean Baduk League</h2><B>Post season</B><table><tr><th>Players</th><th>Final</th></tr>
<tr><td>Team A(9-5)</td><td rowspan="2">1st round<br/>Team<br/>B<br/>3-2<br/>&nbsp;<br/>Team<br/>B<br/>won by 2-0</td></tr><tr><td>Team B</td></tr></table>
<B>Final rank</B><br/><table><tr><th>Rank</th><th>Players</th></tr><tr><td>01</td><td>Team A</td></tr><tr><td>02</td><td>Team B</td></tr></table>
<h3>Team &amp; Member</h3><table><tr><th>&nbsp;</th><th class="back1">Team<br/>A</th><th>Result</th></tr><tr><th>Captain</th><td><span class="blue">Lee Sedol(GS)</span></td><td>9-5</td></tr>
<tr><th>&nbsp;</th><th class="back2">Team B</th><th>Result</th></tr><tr><th>Captain</th><td>Lee Changho(W)</td><td>9-4</td></tr><tr><th>2nd</th><td>&nbsp;</td><td></td></tr></table></article>"""
ev = gp.parse_equipos(VIEJA)
check("equipos, maqueta antigua (tablas, títulos en negrita, el nombre partido por <br>)",
      ev == {"equipos": {"Team A": ["Lee Sedol"], "Team B": ["Lee Changho"]}, "orden": ["Team A", "Team B"], "campeon": "Team B"}, ev)
ev3 = gp.parse_equipos(VIEJA.replace("<B>", '<SPAN class="bold">').replace("</B>", "</SPAN>").replace("<h3>Team &amp; Member</h3>", '<SPAN class="bold">Team &amp; Member</SPAN>'))
check("equipos, maqueta intermedia (títulos en <span class=bold>)", ev3 == ev, ev3)
if real:
    bad = []
    for f in real:
        h = open(f, encoding="utf-8", errors="replace").read()
        links = set(re.findall(r'href="/kifu/[^"]*?/([^"/]+)"', h))
        _, gs = gp.parse_page(h)
        got = {x["kifu"] for x in gs if x["kifu"]}
        if links != got or any(not x["ganador"] for x in gs):
            bad.append((os.path.basename(os.path.dirname(f)) + "/" + os.path.basename(f), len(links - got)))
    check(f"páginas reales ({len(real)}): ningún kifu perdido y todas con ganador", not bad, bad)
else:
    print("(sin páginas reales en data/gte: se salta esa comprobación)")

print(f"\n{N - F}/{N} PASS" if not F else f"\n{F} FAIL de {N}")
sys.exit(1 if F else 0)
