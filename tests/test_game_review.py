#!/usr/bin/env python3
"""RP1–RP3 (WORKPLAN_PARTIDAS.md, sección 8): repaso de los 3 errores más caros, en el servidor.

1) Elección de los errores (pick_review_mistakes), sin motor.
2) AiService con una caché y un motor de mentira: qué sale de la caché y qué pregunta al motor.
3) Servidor: migración v9 → v10, rutas, sincronización y el recorrido completo con el KataGo falso.

    python tests/test_game_review.py
"""
import json, os, shutil, sqlite3, subprocess, sys, tempfile, time, urllib.error, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
SERVER = os.path.join(os.path.dirname(HERE), "server")
sys.path.insert(0, SERVER)
import ai_engines as A  # noqa: E402

FAILS = []
PORT, TOKEN = 3494, "tok-rp"


def check(name, cond, extra=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  {extra}" if extra and not cond else ""))
    if not cond:
        FAILS.append(name)


# ── 1) elección ──
def an(loss, best="Q16", played="A1"):
    return {"candidates": [{"move": best, "scoreLead": 10.0, "visits": 60}], "played": {"move": played, "scoreLead": 10.0 - loss, "loss": loss}}


def pick(d):
    return [(m["n"], m["loss"]) for m in A.pick_review_mistakes(list(d), d, "B")]


check("los 3 más caros, en el orden de la partida", pick({1: an(7, "A2"), 11: an(20, "A3"), 21: an(9, "A4"), 31: an(8, "A5"), 41: an(30, "A6")}) == [(11, 20), (21, 9), (41, 30)])
check("a igual coste, los primeros", pick({1: an(8, "A2"), 11: an(8, "A3"), 21: an(8, "A4"), 31: an(8, "A5")}) == [(1, 8), (11, 8), (21, 8)])
check("menos de tres: los que haya; ninguno: lista vacía", pick({5: an(6)}) == [(5, 6)] and pick({}) == [])
check("pico falso de la gráfica: con menos de 6 al mirarlo a fondo no entra", pick({5: an(5.9), 15: an(6.0, "A2")}) == [(15, 6.0)])
check("mismo punto en jugadas seguidas: solo el más caro", pick({5: an(7), 7: an(12), 9: an(9)}) == [(7, 12)])
check("misma sugerencia pero no seguidas: son dos", pick({5: an(7), 11: an(12)}) == [(5, 7), (11, 12)])
check("seguidas con sugerencia distinta: son dos", pick({5: an(7), 7: an(12, "D4")}) == [(5, 7), (7, 12)])
check("una cadena de pases no se junta", pick({5: an(7, "pass"), 7: an(12, "pass")}) == [(5, 7), (7, 12)])
check("una cadena no ocupa las tres plazas", pick({1: an(30), 3: an(29), 5: an(28), 15: an(7, "A2"), 25: an(8, "A3")}) == [(1, 30), (15, 7), (25, 8)])
m = A.pick_review_mistakes([5], {5: an(7, "Q16", "C3")}, "W")[0]
check("cada error lleva jugada, color y alternativas", (m["played"], m["color"], m["candidates"][0]["move"]) == ("C3", "W", "Q16"))


# ── 2) servicio ──
class Cache:
    def __init__(self): self.d = {}
    def get(self, k): return self.d.get(k)
    def get_many(self, ks): return {k: self.d[k] for k in ks if k in self.d}
    def put(self, k, kind, params, r): self.d[k] = r


class Eng:
    """Motor de mentira: cada búsqueda del rival dice que él gana por 'lead_opp'."""
    def __init__(self): self.cmds, self.lead_opp, self.illegal = [], 0.0, set()
    def command(self, c):
        self.cmds.append(c)
        return (c.split()[-1] not in self.illegal), ""
    def must(self, c, *_a):
        self.cmds.append(c)
        if c.startswith("kata-search_analyze"):
            return f"info move K10 visits 30 winrate 0.5 scoreLead {self.lead_opp} prior 0.2 order 0 pv K10 rootInfo visits 30 winrate 0.5 scoreLead {self.lead_opp}"
        return ""


svc, eng, cache = A.AiService(env={"KATAGO_BACKGROUND": "0"}, cache=Cache()), Eng(), None
cache = svc.cache
svc._run = lambda name, fn, interactive=True: fn(eng)
svc._check_available = lambda name: None
SGF = "(;SZ[19]KM[7.5]RU[Chinese];B[aa];W[ba];B[ca];W[da];B[ea])"   # negras: A19, C19, E19
pos = svc._position(A.sgf_to_position(SGF))
check("sin gráfica → pendiente", svc.review(SGF, "B") == {"state": "pending"})
for i, v in enumerate([0, 0, 0, 10, 10, 30]):    # ventaja de blancas: la 3.ª pierde 10 y la 5.ª, 20
    cache.put(A.cache_key(svc._model_id(), "pos_eval", pos, pos["moves"][:i], {"visits": A.AN_GRAPH_VISITS}), "", {}, {"white_lead": v})
check("gráfica sin los errores a fondo → pendiente", svc.review(SGF, "B") == {"state": "pending"})
CANDS = [{"move": "Q16", "scoreLead": 5.0, "visits": 60, "pv": ["Q16", "D4"]}, {"move": "D4", "scoreLead": 3.0, "visits": 30, "pv": ["D4"]}, {"move": "Q4", "scoreLead": 4.9, "visits": 3, "pv": ["Q4"]}]
for n, loss in ((3, 10.0), (5, 20.0)):
    cache.put(svc._mistake_key(pos, n)[1], "", {}, {"candidates": CANDS if n == 3 else [dict(CANDS[0], move="K10")], "played": {"move": pos["moves"][n - 1][1], "scoreLead": 5.0 - loss, "loss": loss}})
r = svc.review(SGF, "B")
check("lista: mis dos errores con su coste", r["state"] == "ready" and [(m["n"], m["played"], m["loss"]) for m in r["mistakes"]] == [(3, "C19", 10.0), (5, "E19", 20.0)] and r["ok_loss"] == 2.0, str(r))
check("las blancas no tienen errores: lista vacía, no pendiente", svc.review(SGF, "W") == {"state": "ready", "ok_loss": 2.0, "mistakes": []})
check("la lista nunca usa el motor", eng.cmds == [])
mv = lambda v, n=3: svc.review_move(SGF, "B", n, v)
check("la mejor: 0 y acierto, sin motor", mv("Q16") == {"move": "Q16", "loss": 0.0, "ok": True, "cached": True} and eng.cmds == [])
check("justo 2 puntos: acierto", mv("D4") == {"move": "D4", "loss": 2.0, "ok": True, "cached": True})
check("repetir la jugada de la partida: su coste, sin motor", mv("C19")["loss"] == 10.0 and mv("C19")["ok"] is False and eng.cmds == [])
eng.lead_opp = -2.9   # tras Q4 voy 2,9 por delante: pierde 2,1
a = mv("Q4")
check("candidata con pocas visitas: se pregunta al motor", a == {"move": "Q4", "loss": 2.1, "ok": False, "cached": False}, str(a))
check("se evalúa en la posición anterior a mi jugada", [c for c in eng.cmds if c.startswith("play")] == ["play B A19", "play W B19", "play B Q4"], str(eng.cmds))
check("el modo humano queda apagado", "kata-set-param humanSLChosenMoveProp 0" in eng.cmds and f"kata-set-param maxVisits {A.AN_PLAYED_VISITS}" in eng.cmds)
n0 = len(eng.cmds)
check("la segunda vez sale de la caché", mv("Q4") == dict(a, cached=True) and len(eng.cmds) == n0)
eng.lead_opp = -9.0
check("si la búsqueda corta sale mejor que la mejor: 0, no negativo", mv("R16")["loss"] == 0.0 and mv("R16")["ok"])
eng.illegal = {"B19"}


def code(fn):
    try:
        fn()
    except A.AiError as e:
        return e.code
    return None


eng.illegal = {"T1"}
check("jugada ilegal → 400 y no se guarda", code(lambda: mv("T1")) == 400 and code(lambda: mv("T1")) == 400)
check("entradas no válidas → 400", [code(lambda: mv("Z9")), code(lambda: mv(None)), code(lambda: mv("Q16", 2)), code(lambda: mv("Q16", 9)), code(lambda: mv("Q16", True)), code(lambda: mv("Q16", "3"))] == [400] * 6)
check("una jugada mía que no es error → 409", code(lambda: mv("Q16", 1)) == 409)
check("SGF que no se puede analizar → 400", code(lambda: svc.review("(;SZ[13];B[aa])", "B")) == 400)

# ── 3) servidor ──
TMP = tempfile.mkdtemp(prefix="rp_")
SRV = os.path.join(TMP, "srv"); os.makedirs(SRV)
for f in ("tsumevault_server.py", "ai_engines.py"):
    shutil.copy(os.path.join(SERVER, f), SRV)
DB = os.path.join(SRV, "tsumeVault.db")
con = sqlite3.connect(DB)
con.executescript(open(os.path.join(SERVER, "db_schema.sql"), encoding="utf-8", errors="replace").read().replace("CREATE TABLE sqlite_sequence(name,seq);", ""))
con.close()
GTP, GLOG = os.path.join(HERE, "fake_gtp.py"), os.path.join(TMP, "gtp.log")
ENV = dict(os.environ, TSUMEVAULT_TOKEN=TOKEN, KATAGO_BIN=GTP, KATAGO_CFG=GTP, KATAGO_MODEL=GTP, KATAGO_HUMAN_MODEL=GTP, KATAGO_LOG=os.path.join(TMP, "k.log"), FAKE_GTP_LOG=GLOG)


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


def sql(q, *a):
    c = sqlite3.connect(DB); r = c.execute(q, a).fetchall(); c.commit(); c.close(); return r


p = start(); p.terminate(); p.wait(timeout=5)
sql("DROP TABLE game_reviews"); sql("PRAGMA user_version = 9")
G = lambda **k: dict({"uuid": "g1", "played_at": "2026-12-10T10:00:00Z", "my_color": "B", "ai_level": "katago:rank_9k", "model": "humanv0", "handicap": 0, "rules": "japanese", "komi": 6.5,
                      "end_type": "passes", "score": 3.5, "sgf": "(;GM[1]SZ[19]KM[6.5]RU[Japanese];B[pd];W[dp];B[aa];W[dd];B[cc])", "deleted": 0, "updated_at": "2026-12-10T10:00:00Z"}, **k)
p = start()
try:
    check("v9 → v10: crea game_reviews y sella 14", sql("PRAGMA user_version")[0][0] == 14 and sql("SELECT COUNT(*) FROM game_reviews") == [(0,)])
    check("sin token → 401", all(req(x, b, None)[0] == 401 for x, b in (("/ai/review", {}), ("/ai/review_move", {}), ("/sync/game_reviews/pull", None), ("/sync/game_reviews/push", {}))))
    req("/sync/ai_games/push", {"ai_games": [G(), G(uuid="hum", ai_level="human:local", sgf="(;SZ[19]KM[6.5];B[dd];W[pp])"), G(uuid="del", deleted=1)]})
    check("partida desconocida, borrada, contra otra persona o sin id → 404", [req("/ai/review", {"id": i})[0] for i in ("nada", "del", "hum", None, 5)] == [404] * 5)
    end = time.time() + 30
    while time.time() < end and req("/ai/review", {"id": "g1"})[1].get("state") != "ready":
        time.sleep(0.2)
    st, b = req("/ai/review", {"id": "g1"})
    ns = [m["n"] for m in b.get("mistakes", [])]
    check("recorrido real: lista lista tras el análisis, solo jugadas mías", st == 200 and b.get("state") == "ready" and 1 <= len(ns) <= 3 and all(n % 2 == 1 for n in ns), str(b)[:300])
    time.sleep(0.5); n0 = len(open(GLOG).readlines())
    req("/ai/review", {"id": "g1"}); best = b["mistakes"][0]["candidates"][0]["move"]
    st, x = req("/ai/review_move", {"id": "g1", "n": ns[0], "move": best})
    check("la mejor jugada acierta sin tocar el motor", st == 200 and x["ok"] and x["loss"] == 0 and len(open(GLOG).readlines()) == n0, str(x))
    st, x = req("/ai/review_move", {"id": "g1", "n": ns[0], "move": "T1"})
    check("una jugada nueva pregunta al motor y queda guardada", st == 200 and x["cached"] is False and req("/ai/review_move", {"id": "g1", "n": ns[0], "move": "T1"})[1]["cached"] is True, str(x))
    check("jugada no válida → 400", req("/ai/review_move", {"id": "g1", "n": ns[0], "move": "Z99"})[0] == 400)
    # sincronización
    R = lambda **k: dict({"id": "g1", "reviewed_at": "2026-12-17T12:00:00Z", "result": '[{"n":3,"ok":true,"tries":2}]', "updated_at": "2026-12-17T12:00:00Z"}, **k)
    push = lambda *r: req("/sync/game_reviews/push", {"game_reviews": list(r)})
    check("guardar un repaso", push(R())[1].get("applied") == 1 and req("/sync/game_reviews/pull")[1]["game_reviews"][0]["result"] == R()["result"])
    check("gana el más reciente; uno viejo o igual no", push(R(result="[]", updated_at="2026-12-16T00:00:00Z"))[1]["applied"] == 0 and push(R(result="[]"))[1]["applied"] == 0 and push(R(result="[]", updated_at="2026-12-18T00:00:00Z"))[1]["applied"] == 1 and sql("SELECT result FROM game_reviews") == [("[]",)])
    bad = ["x", "{}", '[{"n":1}]', '[{"n":0,"ok":true,"tries":1}]', '[{"n":1,"ok":1,"tries":1}]', '[{"n":1,"ok":true,"tries":3}]', json.dumps([{"n": 1, "ok": True, "tries": 1}] * 4), None]
    check("resultado no válido → 400 sin escribir nada", all(push(R(id="bien"), R(id="mal", result=v))[0] == 400 for v in bad) and sql("SELECT COUNT(*) FROM game_reviews") == [(1,)])
    push(R(id="huerfano"))
    au = {c["id"]: c for c in req("/db/audit")[1]["checks"]}
    check("auditoría: avisa del repaso sin partida", au["RP1a"]["count"] == 1 and au["RP1a"]["severity"] == "WARNING")
finally:
    p.terminate(); p.wait(timeout=5)
if FAILS:
    print(open(os.path.join(TMP, "o.log")).read()[-2500:])
shutil.rmtree(TMP, ignore_errors=True)
print(f"\n{'RESULTADO RP: TODO OK' if not FAILS else 'RESULTADO RP: ' + str(len(FAILS)) + ' FALLOS: ' + '; '.join(FAILS)}")
sys.exit(1 if FAILS else 0)
