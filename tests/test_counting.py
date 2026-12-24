#!/usr/bin/env python3
"""CT (docs/WORKPLAN_CONTEO.md): entrenar el conteo.
1) server/counting.py con partidas reales (tests/counting_fixtures.json). 2) El hilo que prepara tableros, sin red ni motor.
3) Servidor de verdad con el KataGo falso: migración, preparación y sincronización. 4) La app en Chrome, móvil y PC.
    python tests/test_counting.py [carpeta para capturas]        (sql.js en tests/node_modules)"""
import http.server, json, os, shutil, sqlite3, subprocess, sys, tempfile, threading, time, urllib.error, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE); SERVER = os.path.join(ROOT, "server")
sys.path.insert(0, SERVER)
import ai_engines as A, counting as C  # noqa: E402,E401
SHOTS = sys.argv[1] if len(sys.argv) > 1 else None
N, FAILS = 0, []


def check(name, cond, extra=""):
    global N
    N += 1
    print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"  {str(extra)[:600]}"))
    if not cond:
        FAILS.append(name)


def why(fn):
    try:
        fn()
    except C.NotUsable as e:
        return str(e)
    return None


# ══ 1. zonas de partidas reales ══
FX = json.load(open(os.path.join(HERE, "counting_fixtures.json"), encoding="utf-8"))
def katago(b, dead):   # un KataGo perfecto: cada punto, del color vivo que lo rodea (+1 = blanco)
    own = [0] * 361
    for z in C.zones(b, dead):
        for p in z["p"]:
            own[p] = -z["c"]
    return [own[p] or (0 if p in dead else -b[p]) for p in range(361)]


built = {}
for g in FX:
    pos = A.sgf_to_position(g["sgf"]); b, caps = C.final_board(pos); own = katago(b, set(g["dead"]))
    res, komi = C.sgf_root(A._sgf_nodes(g["sgf"]))
    built[g["id"]] = d = C.build(pos, res, komi, own, lambda _b, o=own: [-x for x in o])
    check(f"{g['id']}: {res}, la suma da el resultado exacto", d["exact"] and abs(sum(z["c"] * z["v"] for z in d["zones"]) + d["caps"][0] - d["caps"][1] - d["komi"] - C.official(res)) < 0.01)
g = FX[0]; pos = A.sgf_to_position(g["sgf"]); b, caps = C.final_board(pos); own = katago(b, set(g["dead"])); res, komi = C.sgf_root(A._sgf_nodes(g["sgf"]))
dead2 = C.dead_stones(b, C.playouts_apart(b), 0)
check("los finales al azar (en otro proceso) encuentran las mismas piedras muertas", sorted(dead2) == g["dead"], (sorted(dead2), g["dead"]))
mk = lambda r=res, k=komi, o=own, s=None: why(lambda: C.build(pos, r, k, o, s or (lambda _b: [-x for x in own])))
check("otro resultado oficial → fuera", mk(r="B+8.5") == "la suma no da el resultado")
area = C.area_score(b, set(g["dead"]), C.zones(b, set(g["dead"])), komi); ar = f"{'B' if area > 0 else 'W'}+{abs(area):g}"
check("con reglas japonesas no vale que cuadre el recuento chino, y al revés sí", ar != res and mk(r=ar) == "la suma no da el resultado" and C.build(dict(pos, rules="chinese"), ar, komi, own, lambda _b: [-x for x in own])["exact"] is False, ar)
check("abandono → fuera", mk(r="B+R") == "sin resultado por puntos" and mk(r="") == "sin resultado por puntos")
check("KataGo duda de un grupo → fuera", mk(o=[x * 0.6 for x in own]) == "grupo dudoso")
check("los detectores no coinciden → fuera", mk(s=lambda _b: [float(x) for x in b]) == "los dos detectores no coinciden")
check("el segundo detector ni se llama si la suma no cuadra", mk(r="B+8.5", s=lambda _b: 1 / 0) == "la suma no da el resultado")
# zona a mano: esquina de 2×2 con una piedra blanca muerta → 3 vacíos + 2 = 5
h = [0] * 361
for p in (2, 21, 38, 39, 40): h[p] = 1
h[0] = -1
z = next(z for z in C.zones(h, {0}) if 0 in z["p"])
check("una piedra muerta vale 2", (z["c"], z["v"], z["p"], z["d"]) == (1, 5, [0, 1, 19, 20], [0]), z)
root = lambda s: C.sgf_root(A._sgf_nodes(s))
check("komi en piedras (3.75): komi y resultado por 2", root("(;KM[3.75]RE[W+0.75])") == ("W+1.5", 7.5) and root("(;KM[6.5]RE[B+2.5])") == ("B+2.5", 6.5) and root("(;RE[B+2])") == ("B+2", None))
sgf = "(;SZ[19]KM[0]RE[B+1];B[ba];W[aa];B[ab])"
check("capturas", C.final_board(A.sgf_to_position(sgf))[1] == [1, 0] and C.final_board(A.sgf_to_position(sgf))[0][0] == 0)

# ══ 2. el hilo ══
def maker(mine=(), arch=(), unused=0, own_fn=None):
    done = {}; mine, arch = list(mine), list(arch)
    nxt = lambda l: (lambda: next((x for x in l if x["id"] not in done), None))
    real = lambda s, k: (dict(A.sgf_to_position(s), komi=k), own)
    m = C.Maker(nxt(mine), nxt(arch), lambda: unused, A._sgf_nodes, own_fn or real, lambda i, s, st, d: done.update({i: (st, d)}), lambda _b: [-x for x in own])
    return m, done
G = lambda i, s=g["sgf"], **k: dict({"id": i, "source": "ai", "sgf": s}, **k)
m, done = maker([G("a"), G("b", "(;basura")], [G("c")], unused=C.RESERVE); steps = [m.step() for _ in range(3)]
check("primero las mías; con reserva de sobra, el archivo no se toca", steps == [True, True, False] and done["a"][0] == "ok" and done["b"][0] != "ok" and "c" not in done, {k: v[0] for k, v in done.items()})
m, done = maker([], [G("c", g["sgf"].replace("RE[" + res, "RE[B+R"))], unused=0, own_fn=lambda *_: 1 / 0); m.step()
check("una por abandono no llega al motor", done["c"][0] == "sin resultado por puntos")
m, done = maker([G("a", result="B+9999", komi=6.5)]); m.step(); check("resultado y komi de Fox mandan sobre el SGF", done["a"][0] == "la suma no da el resultado")
def busy(*_): raise A.AiError(503, "engine busy")
m, done = maker([G("a")], own_fn=busy)
try: m.step(); r = "no"
except A.AiError: r = "sí"
check("motor ocupado: la partida no se da por mirada", r == "sí" and not done)

# ══ 2b. valorar a mitad de partida ══
class First:   # "al azar": siempre los primeros
    def sample(self, r, n): return list(r)[:n]
def judge(leads, search=None, side=None, sgf=None, unused=99):
    """leads(n) = ventaja de blancas tras n jugadas."""
    done, seen = {}, []; s = sgf or max((g["sgf"] for g in FX), key=len)
    look = lambda pos, n: (seen.append(n) or leads(n), [0.5] * 361)
    nxt = lambda st, arch: None if ("a", st) in done or arch else {"id": "a", "source": "ai", "sgf": s, "side": side}
    m = C.JudgeMaker(nxt, lambda st: unused, A._sgf_nodes, lambda q, k: dict(A.sgf_to_position(q), komi=k), look, search or (lambda pos, n: leads(n)), lambda i, st, src, state, d: done.update({(i, st): (state, d)}), First())
    return m, done, seen
m, done, seen = judge(lambda n: 7.0, side="W"); r1 = m.step(), m.step(); d = done[("a", 150)][1]
check("una partida tranquila da un momento por etapa y no se repite", r1 == (True, False) and done[("a", 150)][0] == done[("a", 100)][0] == "ok" and d["n"] == 150 and done[("a", 100)][1]["n"] == 100, (r1, done.keys()))
check("ventaja desde negras, mapa, última jugada y quién mueve", d["lead"] == -7.0 and d["own"] == C.pack_map([-0.5] * 361) and d["side"] == "W" and d["board"][d["last"]] in "bw" and d["play"] in "BW" and len(d["board"]) == 361, {k: d[k] for k in ("lead", "last", "play", "side")})
m, done, seen = judge(lambda n: 9.0 * (n % 4)); m.step(); check("en plena pelea: fuera", done[("a", 150)] == ("sin un momento tranquilo e igualado", None))
m, done, seen = judge(lambda n: 80.0); m.step(); check("decidida por 80: fuera, y a la primera mirada", done[("a", 150)][0].startswith("sin un momento") and len(seen) == 2 * C.JUDGE_TRIES, len(seen))
m, done, seen = judge(lambda n: 3.0, search=lambda p_, n: 12.0); m.step(); check("la búsqueda no está de acuerdo: fuera", done[("a", 100)][0].startswith("sin un momento"))
m, done, seen = judge(lambda n: 0.0, sgf="(;SZ[19]KM[6.5];B[aa];W[bb])"); m.step(); check("partida corta", done[("a", 150)][0] == "partida corta")

# ══ 3. servidor ══
TMP = tempfile.mkdtemp(prefix="ct_"); SRV = os.path.join(TMP, "srv"); os.makedirs(SRV)
for f in ("tsumevault_server.py", "ai_engines.py", "counting.py", "archive_api.py", "archive_follow.py", "archive_players.py"):
    shutil.copy(os.path.join(SERVER, f), SRV)
DB = os.path.join(SRV, "tsumeVault.db"); con = sqlite3.connect(DB)
con.executescript(open(os.path.join(SERVER, "db_schema.sql"), encoding="utf-8", errors="replace").read().replace("CREATE TABLE sqlite_sequence(name,seq);", "")); con.close()
PORT, WEB = 3498, 3499; API, ORIGIN = f"http://127.0.0.1:{PORT}", f"http://127.0.0.1:{WEB}"
GTP = os.path.join(HERE, "fake_gtp.py")
ARCH = os.path.join(TMP, "archive"); os.makedirs(os.path.join(ARCH, "sgf", "t", "1"))
# tablero que encaja con el KataGo falso (negras a la izquierda de K, blancas a la derecha): 8×19 cada uno, komi 6,5
L = "abcdefghijklmnopqrs"
WALL = "".join(f";B[i{c}];W[k{c}]" for c in L)
SGF = f"(;GM[1]SZ[19]KM[6.5]RU[Japanese]RE[%s]{WALL};B[];W[])"
AID = "0" * 31 + "a"; open(os.path.join(ARCH, "sgf", "t", "1", AID + ".sgf"), "w").write(SGF % "W+6.5")
ENV = dict(os.environ, TSUMEVAULT_TOKEN="tok", TSUMEVAULT_ORIGINS=ORIGIN, KATAGO_BIN=GTP, KATAGO_CFG=GTP, KATAGO_MODEL=GTP, KATAGO_HUMAN_MODEL=GTP, KATAGO_LOG=os.path.join(TMP, "k.log"),
           TSUMEVAULT_ARCHIVE_DIR=ARCH, FAKE_GTP_LEAD="7", TSUMEVAULT_COUNT_PAUSE="0.05", TSUMEVAULT_COUNT_IDLE="0.3")


def api(path, body=None, tok="tok"):
    try:
        with urllib.request.urlopen(urllib.request.Request(API + path, None if body is None else json.dumps(body).encode(), {"X-Auth-Token": tok}), timeout=20) as x:
            return x.status, json.load(x)
    except urllib.error.HTTPError as e:
        return e.code, None


def sql(q, *a):
    c = sqlite3.connect(DB, timeout=10); r = c.execute(q, a).fetchall(); c.commit(); c.close(); return r


def start():
    p = subprocess.Popen([sys.executable, os.path.join(SRV, "tsumevault_server.py"), str(PORT)], cwd=SRV, env=ENV, stdout=open(os.path.join(TMP, "o.log"), "a"), stderr=subprocess.STDOUT)
    for _ in range(100):
        try: api("/sync/static_version"); break
        except Exception: time.sleep(0.1)
    return p


def until(fn, s=40):
    t = time.time()
    while time.time() - t < s:
        if fn(): return True
        time.sleep(0.2)
    return False


srv = start()
try:
    check("migración a v14", sql("PRAGMA user_version")[0][0] == 14)
    srv.terminate(); srv.wait(timeout=8)
    sql("DROP TABLE count_positions"); sql("DROP TABLE count_log"); sql("DROP TABLE count_judge"); sql("PRAGMA user_version = 12")
    srv = start(); check("v12 → v14 en una BD que ya existía", sql("PRAGMA user_version")[0][0] == 14 and sql("SELECT COUNT(*) FROM count_log")[0][0] == 0)
    check("sin partidas mías, sale una del archivo", until(lambda: sql("SELECT state FROM count_positions WHERE id=?", "ar:" + AID) == [("ok",)]), sql("SELECT id, state FROM count_positions"))
    game = {"uuid": "g1", "played_at": "2026-12-20T10:00:00Z", "my_color": "B", "ai_level": "katago:rank_10k", "model": "m", "handicap": 0, "rules": "japanese", "komi": 6.5, "end_type": "passes", "score": -6.5,
            "sgf": SGF % "W+6.5", "deleted": 0, "updated_at": "2026-12-20T10:00:00Z"}
    check("partida nueva desde la app", api("/sync/ai_games/push", {"ai_games": [game, dict(game, uuid="g2", sgf=SGF % "W+9.5"), dict(game, uuid="g3", end_type="resign_me")]})[0] == 200)
    check("se prepara sola; la que no cuadra queda descartada y el abandono ni se mira", until(lambda: len(sql("SELECT id FROM count_positions WHERE source='ai'")) == 2)
          and dict(sql("SELECT id, state FROM count_positions WHERE source='ai'")) == {"ai:g1": "ok", "ai:g2": "la suma no da el resultado"}, sql("SELECT id, state FROM count_positions"))
    pull = lambda q="": api("/sync/counting/pull" + q)[1]
    P = {p["id"]: json.loads(p["data"]) for p in pull()["positions"]}
    check("bajan solo las buenas, con sus dos zonas", set(P) == {"ai:g1", "ar:" + AID} and [(z["c"], z["v"]) for z in P["ai:g1"]["zones"]] == [(1, 152), (-1, 152)], P)
    row = {"uuid": "u1", "at": "2026-12-23T10:00:00.000Z", "day": "2026-12-23", "kind": "try", "position_id": "ai:g1", "level": 1, "data": json.dumps({"ok": True, "ans": 3, "truth": 3, "ms": 5})}
    push = lambda *r: api("/sync/counting/push", {"log": list(r)})
    check("guardar una respuesta", push(row)[1]["applied"] == 1 and pull()["log"][0]["uuid"] == "u1")
    check("solo se añade: repetirla no la cambia", push(dict(row, level=2))[1]["applied"] == 0 and pull()["log"][0]["level"] == 1)
    bad = [dict(row, uuid="x", **k) for k in ({"level": 8}, {"level": True}, {"kind": "otro"}, {"data": None}, {"data": "[1]"}, {"data": "{"}, {"day": "ayer"}, {"position_id": None}, {"at": None})]
    check("filas no válidas → 400 y no se guarda nada", all(push(dict(row, uuid="bien"), r)[0] == 400 for r in bad) and len(pull()["log"]) == 1)
    check("sin clave → 401", api("/sync/counting/pull", tok="no")[0] == 401 and api("/sync/counting/push", {"log": []}, "no")[0] == 401)
    check("estado del servidor", {k: v for k, v in api("/server/status")[1]["conteo"].items() if k != "judge"} == {"seen": 3, "ready": 2, "unused": 1}, api("/server/status")[1].get("conteo"))
    long_ = "(;GM[1]SZ[19]KM[6.5]RU[Japanese]RE[B+R]" + "".join(f";B[{L[i % 9]}{L[i // 9]}];W[{L[10 + i % 9]}{L[i // 9]}]" for i in range(120)) + ")"
    api("/sync/ai_games/push", {"ai_games": [dict(game, uuid="g9", end_type="resign_me", sgf=long_)]})
    check("valorar: una por abandono sirve; las cortas no", until(lambda: len(sql("SELECT id FROM count_judge WHERE id='ai:g9'")) == 2 and len(sql("SELECT id FROM count_judge WHERE id='ai:g1'")) == 2)
          and {s for s, in sql("SELECT state FROM count_judge WHERE id='ai:g9'")} == {"ok"} and {s for s, in sql("SELECT state FROM count_judge WHERE id='ai:g1'")} == {"partida corta"}, sql("SELECT id, stage, state FROM count_judge"))
    J = pull()["judge"]; jd = json.loads(J[0]["data"])
    check("baja con su etapa, mi color y la ventaja desde negras", sorted(j["id"] for j in J) == ["ai:g9@100", "ai:g9@150"] and jd["lead"] == -7 and jd["side"] == "B" and jd["own"][0] == "j" or jd["own"][0] in "pqr", (J[0]["id"], jd["lead"], jd["side"], jd["own"][:19]))
    check("una respuesta de L7 se guarda", push(dict(row, uuid="u7", level=7, position_id="ai:g9@100"))[1]["applied"] == 1)
    check("la auditoría no se queja de las tablas nuevas", api("/db/audit")[0] == 200)

    # ══ 4. la app en Chrome ══
    sql("DELETE FROM count_log"); srv.terminate(); srv.wait(timeout=8); ENV["KATAGO_BACKGROUND"] = "0"
    for i, (k, d) in enumerate(built.items()):
        sql("INSERT INTO count_positions VALUES (?,?,?,?,?)", "ai:" + k, "ai", "ok", json.dumps(d), "2026-12-23T00:00:00Z")
    sql("DELETE FROM count_positions WHERE id IN ('ai:g1', ?)", "ar:" + AID)
    sql("DELETE FROM count_judge"); long_fx = [g for g in FX if len(A.sgf_to_position(g["sgf"])["moves"]) > 180][:5]
    for i, lead in enumerate((-25.0, -10.0, 1.0, 9.0, 22.0)):   # una de cada escalón, siempre desde negras
        g = long_fx[i % len(long_fx)]; pos = A.sgf_to_position(g["sgf"])
        for st in (150, 100):
            bb, cc = C.final_board(dict(pos, moves=pos["moves"][:st + 5])); lastv = pos["moves"][st + 4][1]
            sql("INSERT INTO count_judge VALUES (?,?,?,?,?,?)", f"ai:j{i}", st, "ai", "ok", json.dumps({"board": "".join(".bw"[x] for x in bb), "caps": cc, "komi": 6.5, "n": st + 5, "lead": lead,
                "own": C.pack_map(C.playouts(bb, 12)), "last": None if lastv == "pass" else C._idx(lastv), "play": pos["moves"][st + 5][0], "side": "B"}), "2026-12-23T00:00:00Z")
    srv = start()

    class H(http.server.SimpleHTTPRequestHandler):
        def translate_path(self, p): return super().translate_path(p[len("/tsumevault"):] if p.startswith("/tsumevault") else p)
        def log_message(self, *a): pass
    web = http.server.ThreadingHTTPServer(("127.0.0.1", WEB), lambda *a: H(*a, directory=ROOT)); threading.Thread(target=web.serve_forever, daemon=True).start()
    from playwright.sync_api import sync_playwright
    dist = next((d for d in (os.path.join(HERE, "node_modules", "sql.js", "dist"), os.path.join(os.environ.get("NODE_PATH", ""), "sql.js", "dist")) if os.path.isdir(d)), "")
    with sync_playwright() as pw:
        br = pw.chromium.launch(channel="chrome")
        for w, mobile in (("móvil", True), ("PC", False)):
            sql("DELETE FROM count_log")
            c = br.new_context(viewport={"width": 390, "height": 780} if mobile else {"width": 1280, "height": 860}, has_touch=mobile, is_mobile=mobile, service_workers="block")
            c.add_init_script(f"localStorage.setItem('sync_server_url', '{API}'); localStorage.setItem('sync_token', 'tok');")
            c.route("https://fonts.googleapis.com/**", lambda r: r.abort())
            c.route("https://cdnjs.cloudflare.com/ajax/libs/sql.js/**", lambda r: r.fulfill(path=os.path.join(dist, r.request.url.rsplit("/", 1)[1])) if dist else r.continue_())
            p = c.new_page(); errs, asks = [], []; p.on("pageerror", lambda e: errs.append(str(e))); p.on("dialog", lambda d: (asks.append(d.message), d.accept()))
            p.goto(ORIGIN + "/tsumevault/tsumevault.html")
            p.wait_for_function("(() => { try { return dbQueryOne('SELECT COUNT(*) AS c FROM count_positions', []).c === 7 && dbQueryOne('SELECT COUNT(*) AS c FROM count_judge', []).c === 10; } catch (e) { return false; } })()", timeout=30000)
            p.evaluate("for (const s of ['101_weiqi', 'go_problems', 'guo_juan']) dbExec(\"INSERT OR IGNORE INTO sm2_state (source, problem_id, due_date, interval, easiness, repetitions, updated_at) VALUES (?, '1', '2099-01-01', 6, 2.5, 1, '2026-01-01T00:00:00Z')\", [s])")
            p.evaluate("switchTab('review'); if (typeof switchToPanel === 'function') switchToPanel()"); p.wait_for_selector("#ct-count")
            shot = lambda n: SHOTS and (os.makedirs(SHOTS, exist_ok=True), p.wait_for_timeout(250), p.screenshot(path=os.path.join(SHOTS, f"{w}-{n}.png")))
            row = lambda: p.inner_text("#ct-count")
            check(f"{w}: fila en Review con 3 pendientes", row() == "3 pending", row())
            p.click("#ct-count"); p.wait_for_selector("#ct-board canvas"); shot("1-ejercicio")
            check(f"{w}: L1, 1/3, sin ninguna suma a la vista", p.inner_text("#ct-head") == "L1" and p.inner_text("#ct-pos") == "1/3" and p.inner_text("#ct-res").strip() == "")
            blue = p.evaluate("""(() => { const z = ctSt.ex.zones[0], at = ctLabelAt(z, ctSt.ex.board), c = [...document.querySelectorAll('#ct-board canvas')], k = c[0].width / c[0].clientWidth, b = ctSt.board;
                let dark = 0, white = 0, solid = 0; for (const cv of c.slice(1)) { const r = b.stoneRadius, d = cv.getContext('2d').getImageData(b.getX(at % 19) - r * .8, b.getY(Math.floor(at / 19)) - r * .8, r * 1.6, r * 1.6).data;
                for (let i = 0; i < d.length; i += 4) if (d[i + 3] > 200) { solid += 1 / (d.length / 4); if (d[i] > 230 && d[i + 1] > 230) white++; else if ([d[i], d[i + 1], d[i + 2]].join() === (z.c > 0 ? '11,63,125' : '138,28,28')) dark++; } }
                return [dark, white, solid]; })()""")
            check(f"{w}: las zonas llevan su número pintado", blue[0] > 20 and blue[1] > 3, blue)
            check(f"{w}: y no parece una piedra: es solo la cifra, sin círculo", blue[2] < 0.6, blue)
            check(f"{w}: todo cabe sin desplazar", p.evaluate("(() => { const o = document.getElementById('ct-overlay'); return o.scrollHeight <= o.clientHeight + 1 && o.scrollWidth <= o.clientWidth + 1; })()"))
            ex = lambda: p.evaluate("({ truth: ctSt.ex.truth, zones: ctSt.ex.zones.map(z => z.c), id: ctSt.cur.id, cur: JSON.stringify(ctSt.cur) })")
            def answer(v):
                for k in str(int(abs(v))): p.click(f'[id="ct-k{k}"]')
                if v % 1: p.click("#ct-h")
                if v: p.click("#ct-b" if v > 0 else "#ct-w")
                p.click('[id="ct-k✓"]')
            e1 = ex(); check(f"{w}: 3 zonas de los dos colores", len(e1["zones"]) == 3 and len(set(e1["zones"])) == 2, e1)
            p.click('[id="ct-k✓"]'); check(f"{w}: sin número no se corrige", "falta" in p.inner_text("#ct-res") and not p.evaluate("ctSt.shown"))
            p.click('[id="ct-k7"]'); p.click('[id="ct-k✓"]'); check(f"{w}: sin color tampoco", "● o ○" in p.inner_text("#ct-res") and not p.evaluate("ctSt.shown")); p.click('[id="ct-k⌫"]')
            p.click("#ct-close"); p.click("#ct-count"); check(f"{w}: al salir y volver, el mismo tablero", ex()["cur"] == e1["cur"] and row() == "3 pending")
            answer(e1["truth"]); shot("2-acierto"); t = p.inner_text("#ct-res"); last = p.evaluate("ctSt.ex.steps.map(s => s.sum)")
            check(f"{w}: acierto, con lo que se debía llevar tras cada zona", t.startswith("✓") and p.locator("#ct-steps b").all_inner_texts() == [("−" if x < 0 else "") + str(abs(x)) for x in last], t)
            p.click("#ct-next"); e2 = ex(); check(f"{w}: el siguiente es otro tablero", e2["id"] != e1["id"] and p.inner_text("#ct-pos") == "2/3")
            answer(e2["truth"] + 6 if e2["truth"] + 6 else 1); shot("3-fallo"); check(f"{w}: fallo, con el desvío", p.inner_text("#ct-res").startswith("✗") and "te has ido por" in p.inner_text("#ct-res"))
            p.click("#ct-bad"); check(f"{w}: ✕ quita el tablero y no cuenta", "mal contado" in asks[-1] and p.inner_text("#ct-pos") == "2/3" and ex()["id"] != e2["id"], (asks, p.inner_text("#ct-pos")))
            answer(ex()["truth"]); p.click("#ct-next")
            if mobile: answer(ex()["truth"])
            else:
                v = ex()["truth"]; p.keyboard.type(str(abs(v))); v and p.keyboard.press("+" if v > 0 else "-"); p.keyboard.press("Enter")
            check(f"{w}: el tercero, acertado", p.inner_text("#ct-res").startswith("✓"))
            p.click("#ct-next"); check(f"{w}: al acabar vuelve a Review, hecho", p.locator("#ct-overlay").count() == 0 and row() == "✓ done")
            check(f"{w}: todo llega al servidor", until(lambda: sorted(k for k, in sql("SELECT kind FROM count_log")) == ["bad", "try", "try", "try", "try"], 15), sql("SELECT kind FROM count_log"))
            p.click("#ct-count"); check(f"{w}: con lo de hoy hecho se pueden hacer más", p.inner_text("#ct-pos") == "+1")
            answer(ex()["truth"]); check(f"{w}: y siguen saliendo hasta que sale", p.inner_text("#ct-next") == "→"); p.click("#ct-next"); check(f"{w}: +2", p.inner_text("#ct-pos") == "+2"); p.click("#ct-close")
            check(f"{w}: los de más no adelantan los de mañana", row() == "✓ done" and p.evaluate("(() => { const d = new Date(); d.setDate(d.getDate() + 1); return ctPending(ctLog(), localDateStr(d)); })()") == 3)
            check(f"{w}: pasar por otro nivel no borra la racha", p.evaluate("""(() => { const T = (level, ok) => ({ kind: 'try', level, uuid: Math.random(), data: { ok } }), L = level => ({ kind: 'level', level }), ten = [...Array(10)].map((_, i) => T(1, i > 1));
                return [ctStar(ten), ctStar([...ten, L(6), T(6, false), L(1)]), ctStar([...ten, L(6), T(6, true)]), ctStar([...ten, T(1, false)])]; })()""") == [True, True, False, True])
            # días sin hacer, ★ y niveles
            p.evaluate("dbExec(\"UPDATE count_log SET day = '2026-01-01' WHERE rowid = (SELECT MIN(rowid) FROM count_log)\"); renderGlobalPending()")
            days = p.evaluate("ctDayNum(localDateStr()) - ctDayNum('2026-01-01') + 1"); check(f"{w}: lo que no se hace se acumula", row() == f"{days * 3 - 3} pending", row())
            check(f"{w}: sin racha no hay ★", p.locator("#ct-star").count() == 0)
            p.evaluate("for (let i = 0; i < 8; i++) ctAdd('try', 1, 'ai:x' + i, { ans: 5, truth: 5, ok: true, ms: 9000 }); renderGlobalPending()")
            check(f"{w}: con 8 de 10 sale la ★", p.locator("#ct-star").count() == 1)
            p.click("#ct-name"); shot("4-evolucion"); check(f"{w}: evolución desplegada", "✓" in p.inner_text("#ct-fold") and "s" in p.inner_text("#ct-fold"))
            check(f"{w}: Review no se desborda", p.evaluate("(() => { const b = document.getElementById('rv-global-pending'); return b.scrollWidth <= b.clientWidth + 1; })()"))
            p.click("#ct-star"); check(f"{w}: la ★ sube de nivel, preguntando", "L2" in asks[-1] and p.evaluate("ctLevel(ctLog())") == 2 and p.locator("#ct-star").count() == 0)
            for lv in (2, 3, 4, 5):
                if lv > 2: p.click(f"#ct-fold button:has-text('L{lv}')")
                p.click("#ct-count"); e = ex(); shot(f"5-L{lv}")
                fits = p.evaluate("(() => { const o = document.getElementById('ct-overlay'); return o.scrollHeight <= o.clientHeight + 1; })()")
                answer(e["truth"] + (2 if lv > 2 else 0) if e["truth"] + 2 else e["truth"]); t = p.inner_text("#ct-res")
                check(f"{w}: L{lv}, {len(e['zones'])} zonas" + (", con el margen de 2" if lv > 2 else ""), fits and t.startswith("✓") and (len(e["zones"]) == 5 if lv == 2 else len(e["zones"]) >= 4), (fits, t, e))
                shot(f"6-L{lv}-corregido"); p.click("#ct-close")
            # valorar
            names = ["pierdo claro", "pierdo por poco", "igualada", "gano por poco", "gano claro"]
            for lv in (6, 7):
                p.click(f"#ct-fold button:has-text('L{lv}')"); p.click("#ct-count"); shot(f"7-L{lv}")
                j = lambda: p.evaluate("({ lead: ctSt.ex.lead, side: ctSt.cur.side, id: ctSt.cur.id, truth: ctBand(ctSt.ex.lead, ctSt.cuts) })")
                e = j(); check(f"{w}: L{lv}, cinco respuestas y ni rastro de la ventaja", p.locator("#ct-bands button:visible").count() == 5 and not p.locator("#ct-num").is_visible() and "eres ●" in p.inner_text("#ct-res") and "+" not in p.inner_text("#ct-res") and e["id"].endswith("@150" if lv == 6 else "@100"), (e, p.inner_text("#ct-res")))
                check(f"{w}: L{lv}, cabe sin desplazar", p.evaluate("(() => { const o = document.getElementById('ct-overlay'); return o.scrollHeight <= o.clientHeight + 1; })()"))
                p.click(f"#ct-j{e['truth']}") if mobile else p.keyboard.press(str(e["truth"] + 3)); t = p.inner_text("#ct-res"); shot(f"8-L{lv}-corregido")
                check(f"{w}: L{lv}, acierto con la ventaja y qué hacer", t.startswith("✓ " + names[e["truth"] + 2]) and str(abs(int(e["lead"]))) in t and len(t.split("\n")) == 2, t)
                p.click("#ct-board", position={"x": 30, "y": 30}); check(f"{w}: L{lv}, tocar el tablero quita el mapa", p.evaluate("ctSt.map") is False)
                p.click("#ct-next"); e2 = j(); wrong = -2 if e2["truth"] > 0 else 2; p.click(f"#ct-j{wrong}"); t = p.inner_text("#ct-res")
                check(f"{w}: L{lv}, otra posición; al revés es fallo", e2["id"] != e["id"] and t.startswith("✗") and "dijiste: " + names[wrong + 2] in t, t)
                p.click("#ct-close")
            check(f"{w}: las respuestas quedan guardadas con su escalón", p.evaluate("ctLog().filter(r => r.kind === 'try' && r.level > 5).every(r => Number.isInteger(r.data.ans) && Math.abs(r.data.truth) <= 2 && r.data.side === 'B')"))
            pure = p.evaluate("""(() => { const c = [5, 15], P = (id, lead, side, source) => ({ id, stage: 150, source: source || 'ai', data: { lead, side } }), seq = (...v) => () => v.length > 1 ? v.shift() : v[0];
                const many = [...Array(20).keys()].map(i => P('e' + i, 1, 'B')).concat(P('g', 30, 'B')); let g = 0; for (let k = 0; k < 400; k++) if (ctPickJudge(many, [], 6, c, Math.random).id === 'g') g++;
                return { b: [-15.1, -15, -5, -4.9, 0, 4.9, 5, 15, 15.1].map(v => ctBand(v, c)), ok: [ctBandOk(0, 6.5, c, 2), ctBandOk(0, 7.5, c, 2), ctBandOk(2, 13.5, c, 2), ctBandOk(-1, 6, c, 2)], g,
                    white: ctLead({ lead: 12 }, 'W'), sides: new Set([...Array(60)].map(() => ctPickJudge([P('a', 9, null, 'archive')], [], 6, c, Math.random).side)).size, stage: ctPickJudge([P('a', 9, 'B')], [], 7, c, Math.random),
                    cuts: [ctParseCuts('3,9'), ctParseCuts('9,3'), ctParseCuts(null)].join(';') }; })()""")
            check(f"{w}: escalones, margen junto al corte, lado y cortes", pure["b"] == [-2, -1, -1, 0, 0, 0, 1, 1, 2] and pure["ok"] == [True, False, True, False] and pure["white"] == -12 and pure["sides"] == 2 and pure["stage"] is None and pure["cuts"] == "3,9;5,15;5,15", pure)
            check(f"{w}: se reparte entre escalones aunque casi todas sean igualadas", 120 < pure["g"] < 280, pure["g"])
            check(f"{w}: cortes en ⚙; uno imposible no se guarda", p.evaluate("(() => { const i = document.querySelectorAll('.cfg-count-cut'), set = (k, v) => { i[k].value = v; i[k].dispatchEvent(new Event('change')); return [...i].map(e => e.value).join(); }; return [set(1, 20), set(0, 30), localStorage.count_cuts]; })()") == ["5,20"] * 3)
            check(f"{w}: margen en ⚙", p.evaluate("(() => { const i = document.querySelectorAll('.cfg-count-margin'); i[2].value = 7; i[2].dispatchEvent(new Event('change')); return [localStorage.count_margins, [...i].map(e => e.value).join()]; })()") == ["0,0,7,2,2,2,2"] * 2)
            check(f"{w}: sin errores en la página", not [e for e in errs if "google" not in e.lower()], errs)
            c.close()
        br.close()
finally:
    srv.kill(); SHOTS or shutil.rmtree(TMP, ignore_errors=True)
print(f"\nRESULTADO CONTEO: {N - len(FAILS)}/{N} PASS" + ("" if not FAILS else f"  FALLOS: {FAILS}"))
sys.exit(1 if FAILS else 0)
