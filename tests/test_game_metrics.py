#!/usr/bin/env python3
"""ES1 (WORKPLAN_PARTIDAS.md, sección 10): los números de cada partida para las estadísticas.

1) ai_engines.game_metrics contra los valores que da KaTrain 1.21 (core/ai.py, game_report) con las mismas partidas.
2) Servidor: migración v11 → v12, cálculo al guardar un análisis y al arrancar, y la bajada a la app.

    python tests/test_game_metrics.py
"""
import json, os, random, shutil, sqlite3, subprocess, sys, tempfile, time, urllib.error, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
SERVER = os.path.join(os.path.dirname(HERE), "server")
sys.path.insert(0, SERVER)
import ai_engines as A  # noqa: E402

FAILS = []
PORT, TOKEN = 3492, "tok-es"


def check(name, cond, extra=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  {str(extra)[:500]}" if extra and not cond else ""))
    if not cond:
        FAILS.append(name)


def partida(seed, n):
    """Partida inventada y siempre igual, con pérdidas de todos los tamaños."""
    r, ventaja, turns = random.Random(seed), 0, []
    vs = [c + str(k) for k in range(1, 20) for c in "ABCDEFGHJKLMNOPQRST"]; r.shuffle(vs)
    for i in range(n + 1):
        sg = 1 if i % 2 else -1
        turns.append({"l": round(ventaja, 2), "c": [[vs[(i + k * 7) % 361], 100, .5, round(sg * ventaja - r.random() * 6 * k + .2, 2), round(r.random() / (k + 1), 4), ""] for k in range(r.randint(1, 6))]})
        ventaja -= sg * max(-.5, r.expovariate(.5) if r.random() < .9 else 15 * r.random())
    return {"rules": "chinese", "komi": "7.5", "handicap_stones": [], "moves": [("BW"[i % 2], vs[i]) for i in range(n)]}, turns


# Accuracy y mean_ptloss por tramos que da game_report de KaTrain con estas partidas
KATRAIN = {(1, 260, "B"): (48.2, [3.157, 2.095, 2.074]), (1, 260, "W"): (42.0, [3.571, 2.364, 2.595]), (2, 120, "B"): (40.3, [2.531, 3.208, None]),
           (2, 120, "W"): (50.4, [2.073, 2.417, None]), (3, 40, "B"): (57.9, [1.733, None, None]), (3, 40, "W"): (46.8, [2.418, None, None])}
for (seed, n, c), (acc, loss) in KATRAIN.items():
    m = A.game_metrics(A.PcAnalysis(*partida(seed, n)), c)
    check(f"igual que KaTrain: partida {seed}, {'negras' if c == 'B' else 'blancas'}", (m["acc"], m["loss"]) == (acc, loss), m)
T = lambda *ls: [{"l": x, "c": [["Q16", 1, .5, (1 if i % 2 else -1) * x, 1.0, ""]]} for i, x in enumerate(ls)]
P = lambda n: {"rules": "chinese", "komi": "7.5", "handicap_stones": [], "moves": [("BW"[i % 2], "A1") for i in range(n)]}
X = lambda best, *ls: [{"l": x, "c": [[b, 1, .5, 0, 1.0, ""]]} for b, x in zip(best, ls)]
gm = lambda best, *ls: (lambda m: (m["bl"], m["rep"]))(A.game_metrics(A.PcAnalysis(P(len(ls) - 1), X(best, *ls)), "B"))
sierra = [0, 30] * 5 + [0]     # negras pierden 30 y blancas los devuelven, cinco veces
check("el mismo punto sin ver cinco jugadas: un despiste, visto cinco veces", gm(["Q16", "K10"] * 5 + ["A1"], *sierra) == (1, 5), gm(["Q16", "K10"] * 5 + ["A1"], *sierra))
check("si cambia la sugerencia, es otro", gm(["Q16", "K10", "Q16", "K10", "D4", "K10", "D4", "K10", "D4", "K10", "A1"], *sierra) == (2, 5))
check("si en medio juego bien, también", gm(["Q16", "K10"] * 3 + ["A1"], 0, 30, 0, 0, 0, 30, 0) == (2, 2))
check("los pases no se juntan", gm(["pass", "K10"] * 2 + ["A1"], 0, 30, 0, 30, 0) == (2, 2))
check("la cadena sigue con errores de 6 a 12; sin ninguno de 12 no es grave", gm(["Q16", "K10"] * 3 + ["A1"], 0, 8, 0, 20, 0, 7, 0) == (1, 3) and gm(["Q16", "K10"] * 2 + ["A1"], 0, 8, 0, 9, 0) == (0, 0))
m = A.game_metrics(A.PcAnalysis(P(10), X(["Q16", "K10"] * 5 + ["A1"], *sierra)), "B")
check("las pérdidas sí cuentan cada repetición", m["all"] == 30 and m["loss"][0] == 30, m)
check("error grave: 12 puntos a un decimal, como en la app", [A.game_metrics(A.PcAnalysis(P(1), T(0, x)), "B")["bl"] for x in (11.94, 11.96, 12)] == [0, 1, 1])
m = A.game_metrics(A.PcAnalysis(P(152), T(*[0] * 153)), "B")
check("cortes: hasta la 60, hasta la 150 y desde la 151", m["cnt"] == [30, 45, 1] and A.game_metrics(A.PcAnalysis(P(152), T(*[0] * 153)), "W")["cnt"] == [30, 45, 1] and m["acc"] == 100.0, m)
check("una jugada que mejora no resta pérdida", A.game_metrics(A.PcAnalysis(P(3), T(0, -5, -5, -5)), "B")["loss"][0] == 0)
m = A.game_metrics(A.PcAnalysis(P(3), T(0, 80, 80, 90)), "B")
check("tope de 30 por jugada en las medias, no en la Accuracy", m["loss"][0] == m["all"] == 20 and m["acc"] == 0.0 and m["bl"] == 1, m)
check("sin jugadas mías: nada", A.game_metrics(A.PcAnalysis(P(1), T(0, 0)), "W") is None)

# ── servidor ──
TMP = tempfile.mkdtemp(prefix="es_")
SRV = os.path.join(TMP, "srv"); os.makedirs(SRV)
for f in ("tsumevault_server.py", "ai_engines.py"):
    shutil.copy(os.path.join(SERVER, f), SRV)
DB = os.path.join(SRV, "tsumeVault.db")
con = sqlite3.connect(DB)
con.executescript(open(os.path.join(SERVER, "db_schema.sql"), encoding="utf-8", errors="replace").read().replace("CREATE TABLE sqlite_sequence(name,seq);", ""))
con.close()
ENV = dict({k: v for k, v in os.environ.items() if not k.startswith("KATAGO")}, TSUMEVAULT_TOKEN=TOKEN)   # sin KataGo: no hace falta


def req(path, body=None, token=TOKEN):
    r = urllib.request.Request(f"http://127.0.0.1:{PORT}{path}", headers={"Content-Type": "application/json", **({"X-Auth-Token": token} if token else {})},
                               data=None if body is None else json.dumps(body).encode(), method="GET" if body is None else "POST")
    try:
        with urllib.request.urlopen(r, timeout=15) as resp:
            return resp.status, json.loads(resp.read())
    except urllib.error.HTTPError as e:
        raw = e.read()
        return e.code, (json.loads(raw) if raw else {})


def start():
    p = subprocess.Popen([sys.executable, os.path.join(SRV, "tsumevault_server.py"), str(PORT)], cwd=SRV, env=ENV, stdout=open(os.path.join(TMP, "o.log"), "a"), stderr=subprocess.STDOUT)
    for _ in range(80):
        try:
            req("/sync/static_version"); break
        except Exception:
            time.sleep(0.1)
    return p


def stop(p):
    p.terminate(); p.wait(timeout=5)


def sql(q, *a):
    c = sqlite3.connect(DB); r = c.execute(q, a).fetchall(); c.commit(); c.close(); return r


def espera(f):
    end = time.time() + 10
    while time.time() < end and not f():
        time.sleep(0.1)
    return f()


p = start(); stop(p)
sql("DROP TABLE game_metrics"); sql("PRAGMA user_version = 11")
pos, turns = partida(2, 120)
xy = lambda v: "abcdefghijklmnopqrs"["ABCDEFGHJKLMNOPQRST".index(v[0])] + "abcdefghijklmnopqrs"[19 - int(v[1:])]
SGF = "(;SZ[19]KM[7.5]RU[Chinese]" + "".join(f";{c}[{xy(v)}]" for c, v in pos["moves"]) + ")"
G = lambda u, **k: dict({"uuid": u, "played_at": "2026-12-10T10:00:00Z", "my_color": "W", "ai_level": "katago:rank_9k", "model": "humanv0", "handicap": 0, "rules": "chinese", "komi": 7.5,
                         "end_type": "passes", "score": 3.5, "sgf": SGF, "deleted": 0, "updated_at": "2026-12-10T10:00:00Z"}, **k)
p = start()
try:
    check("v11 → v12: crea game_metrics y sella 14", sql("PRAGMA user_version")[0][0] == 14 and sql("SELECT COUNT(*) FROM game_metrics") == [(0,)])
    check("sin token → 401", req("/sync/game_metrics/pull", None, None)[0] == 401)
    req("/sync/ai_games/push", {"ai_games": [G("g1"), G("hum", ai_level="human:local")]})
    for g in req("/ai/pc/pending")[1]["games"]:
        check(f"guardar el análisis de {g['id']}", req("/ai/pc/result", {"id": g["id"], "key": g["key"], "model": A.PC_MODEL, "visits": A.PC_VISITS, "engine": "x", "turns": turns})[0] == 200)
    b = req("/sync/game_metrics/pull")[1]["game_metrics"]
    check("al guardar salen los números de mi color; contra otra persona, ninguno", [x["id"] for x in b] == ["g1"] and (json.loads(b[0]["data"])["acc"], json.loads(b[0]["data"])["n"]) == (50.4, 60), b)
    check("el cursor deja fuera lo ya bajado", req("/sync/game_metrics/pull?since=2999-01-01T00:00:00Z")[1]["game_metrics"] == [])
    stop(p); sql("DELETE FROM game_metrics"); p = start()
    check("al arrancar calcula los que faltan (análisis anteriores a esta versión)", espera(lambda: len(sql("SELECT id FROM game_metrics")) == 1))
    stop(p); sql("UPDATE game_metrics SET version=0, data='{}', server_at='2020-01-01T00:00:00Z'"); p = start()
    check("y rehace los de otra versión de la fórmula, que vuelven a bajar", espera(lambda: sql("SELECT version FROM game_metrics") == [(A.METRICS_VERSION,)]) and len(req("/sync/game_metrics/pull?since=2026-01-01T00:00:00Z")[1]["game_metrics"]) == 1)
    stop(p); sql("UPDATE game_analysis SET data=?", b"roto"); sql("DELETE FROM game_metrics"); p = start(); time.sleep(1)
    check("un análisis ilegible no impide arrancar", req("/server/status")[1]["schema_version"] == 14 and sql("SELECT COUNT(*) FROM game_metrics") == [(0,)])
finally:
    stop(p)
if FAILS:
    print(open(os.path.join(TMP, "o.log")).read()[-2500:])
shutil.rmtree(TMP, ignore_errors=True)
print(f"\n{'RESULTADO ES: TODO OK' if not FAILS else 'RESULTADO ES: ' + str(len(FAILS)) + ' FALLOS: ' + '; '.join(FAILS)}")
sys.exit(1 if FAILS else 0)
