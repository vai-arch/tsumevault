#!/usr/bin/env python3
"""PC2 (WORKPLAN_PARTIDAS.md, sección 9): el servidor guarda y usa el análisis hecho en el PC.

1) PcAnalysis y el formato, sin motor. 2) AiService. 3) Servidor: migración v10 → v11, rutas y recorrido completo.

    python tests/test_pc_analysis.py
"""
import copy, json, os, shutil, sqlite3, subprocess, sys, tempfile, time, urllib.error, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
SERVER = os.path.join(os.path.dirname(HERE), "server")
sys.path.insert(0, SERVER)
import ai_engines as A  # noqa: E402

FAILS = []
PORT, TOKEN = 3493, "tok-pc"


def check(name, cond, extra=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  {str(extra)[:500]}" if extra and not cond else ""))
    if not cond:
        FAILS.append(name)


def code(fn):
    try:
        fn()
    except A.AiError as e:
        return e.code


SGF = "(;SZ[19]KM[7.5]RU[Chinese];B[aa];W[ba];B[ca];W[da];B[ea])"   # A19 B19 C19 D19 E19
POS = A.AiService._position(A.sgf_to_position(SGF))
LEADS = [0, 0, 0.24, 10, 10, 31]           # ventaja de blancas: negras pierden 10 en la 3.ª y 21 en la 5.ª


def turno(i):
    sg = 1 if A._to_play_at(POS, i) == "W" else -1
    return {"l": LEADS[i], "c": [["Q16", 300, 0.6, sg * LEADS[i] + 0.5, 0.4, "Q16 D4"], ["D4", 90, 0.5, sg * LEADS[i] - 1.5, 0.3, "D4"], ["Q4", 5, 0.5, sg * LEADS[i] - 0.1, 0.1, ""]]
            + [[v, 40, 0.5, sg * LEADS[i] - 9, 0.01, ""] for v in ("R3", "R4", "R5", "R6")]}


TURNS = [turno(i) for i in range(6)]
# ── 1) formato ──
check("formato correcto", A.pc_turns_ok(TURNS, 5))
malos = {"falta una posición": TURNS[:-1], "no es lista": {}, "nulo": None}
for nombre, f in {"ventaja texto": lambda t: t[2].update(l="0"), "ventaja infinita": lambda t: t[2].update(l=float("inf")), "ventaja NaN": lambda t: t[2].update(l=float("nan")),
                  "sin candidatas": lambda t: t[2].update(c=[]), "demasiadas": lambda t: t[2].update(c=t[2]["c"] * 3), "jugada rara": lambda t: t[2]["c"][0].__setitem__(0, "Z99"),
                  "secuencia rara": lambda t: t[2]["c"][0].__setitem__(5, "Q16 <b>"), "secuencia larga": lambda t: t[2]["c"][0].__setitem__(5, "Q16 " * 13), "porcentaje > 1": lambda t: t[2]["c"][0].__setitem__(2, 60),
                  "campo de más": lambda t: t[2].update(x=1), "booleano": lambda t: t[2].update(l=True)}.items():
    m = copy.deepcopy(TURNS); f(m); malos[nombre] = m
check("formato incorrecto: nada pasa", not [k for k, v in malos.items() if A.pc_turns_ok(v, 5)], [k for k, v in malos.items() if A.pc_turns_ok(v, 5)])
check("partidas que puede analizar el PC", A.pc_position_ok(POS) and not A.pc_position_ok(dict(POS, moves=[])) and not A.pc_position_ok(dict(POS, moves=[("B", "A1"), ("B", "A2")])))
check("la clave cambia con jugadas, komi o reglas, no con el orden del handicap", len({A.pc_game_key(x) for x in (POS, dict(POS, moves=POS["moves"][:4]), dict(POS, komi="6.5"), dict(POS, rules="japanese"))}) == 4
      and A.pc_game_key(dict(POS, handicap_stones=["D4", "Q16"])) == A.pc_game_key(dict(POS, handicap_stones=["Q16", "D4"])))


# ── 2) servicio ──
class Cache:
    def __init__(self): self.d = {}
    def get(self, k): return self.d.get(k)
    def get_many(self, ks): return {k: self.d[k] for k in ks if k in self.d}
    def put(self, k, kind, params, r): self.d[k] = r


class Eng:
    def __init__(self): self.cmds, self.last, self.leads = [], None, {}
    def command(self, c):
        self.cmds.append(c); self.last = c.split()[-1]; return True, ""
    def must(self, c, *_a):
        self.cmds.append(c)
        v = -self.leads.get(self.last, 0)
        return f"info move K10 visits 30 winrate 0.5 scoreLead {v} prior 0.2 order 0 pv K10 rootInfo visits 30 winrate 0.5 scoreLead {v}"


PC = A.PcAnalysis(POS, TURNS)
svc, eng = A.AiService(env={"KATAGO_BACKGROUND": "0"}, cache=Cache(), pc=lambda g: PC if g == "g1" else None), Eng()
svc._run = lambda name, fn, interactive=True: fn(eng)
svc._check_available = lambda name: None
B = lambda k=5, **x: dict({"rules": "chinese", "komi": 7.5, "handicap_stones": [], "moves": [list(m) for m in POS["moves"][:k]], "game": "g1"}, **x)
g = svc.graph(B(**{"from": 0, "to": 5, "cached_only": True}))
check("gráfica: la del PC, entera y a un decimal", g["white_leads"] == [0, 0, 0.2, 10, 10, 31] and g["complete"] and g["pc"], g)
check("gráfica por tramos", svc.graph(B(**{"from": 2, "to": 3}))["white_leads"] == [0.2, 10])
for txt, x in (("sin decir la partida", {"game": None}), ("otra partida", {"game": "zz"}), ("otro komi", {"komi": 6.5}), ("otras reglas", {"rules": "japanese"}), ("otra jugada (variante)", {"moves": [["B", "A19"], ["W", "T1"]]})):
    b = B(**x); n = len(b["moves"]); r = svc.graph(dict(b, **{"from": 0, "to": n, "cached_only": True}))
    check(f"{txt}: no se usa", "pc" not in r and not any(r["white_leads"]), r)
a = svc.analyze(B(4, to_play="B", played="E19"))
check("🔍 en un error: mejor, 5 alternativas y lo que costó", a["candidates"][0]["pv"] == ["Q16", "D4"] and len(a["candidates"]) == 5 and a["played"] == {"move": "E19", "scoreLead": -31.0, "loss": 21.5} and a["pc"] and a["root"]["scoreLead"] == -10, a)
check("🔍 desde el lado de blancas", svc.analyze(B(3, to_play="W", played="D19"))["played"] == {"move": "D19", "scoreLead": 10.0, "loss": 0.5})
check("🔍 en la última posición, sin jugada", svc.analyze(B(5, to_play="W"))["played"] is None)
PC2 = A.PcAnalysis(POS, [dict(t, c=[["A19"] + t["c"][0][1:]]) if i == 0 else t for i, t in enumerate(TURNS)])
check("jugué la mejor: pierde 0 aunque la posición siguiente varíe", PC2.analyze(0, "B", "A19")["played"]["loss"] == 0)
check("nada de esto usa el motor", eng.cmds == [])
check("🔍 con otra jugada o con otro turno: lo calcula el servidor", "pc" not in svc.analyze(B(4, to_play="B", played="K10")) and "pc" not in svc.analyze(B(4, to_play="W")) and eng.cmds)
check("jugada sugerida en cada error", svc.mistake_best(B(mistakes=[3, 5])) == {"best": {"3": "Q16", "5": "Q16"}})
r = svc.review(SGF, "B", pc=PC)
check("repaso: mis errores según el PC, aunque el servidor no la haya analizado", r["state"] == "ready" and svc.review(SGF, "B") == {"state": "pending"} and [(m["n"], m["loss"]) for m in r["mistakes"]] == [(5, 21.5)], r)   # 3 y 5: mismo punto seguido, cuenta el más caro
eng.cmds.clear(); mv = lambda v, n=5: svc.review_move(SGF, "B", n, v, pc=PC)
check("repaso: la mejor, una mirada a fondo y la mía, sin motor", (mv("Q16")["ok"], mv("D4")["loss"], mv("R6")["loss"], mv("E19")["loss"]) == (True, 2.0, 9.5, 21.5) and eng.cmds == [], [mv(v) for v in ("Q16", "D4", "R6", "E19")])
eng.leads = {"Q16": -14.0, "Q4": -15.0, "T1": -40.0}   # el modelo del servidor ve la posición 4 puntos peor que el del PC
x = mv("Q4")
check("jugada que el PC no miró: se comparan las dos con el modelo del servidor", x == {"move": "Q4", "loss": 1.0, "ok": True, "cached": False}, x)
n0 = len(eng.cmds); check("la siguiente solo calcula la nueva; repetida, ninguna", mv("T1")["loss"] == 26.0 and sum(c.startswith("kata-search") for c in eng.cmds[n0:]) == 1 and mv("T1")["cached"] is True)
check("sin análisis del PC, todo como antes", code(lambda: svc.review_move(SGF, "B", 5, "Q16")) == 409)

# ── 3) servidor ──
TMP = tempfile.mkdtemp(prefix="pc_")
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


def start(**env):
    p = subprocess.Popen([sys.executable, os.path.join(SRV, "tsumevault_server.py"), str(PORT)], cwd=SRV, env=dict(ENV, **env), stdout=open(os.path.join(TMP, "o.log"), "a"), stderr=subprocess.STDOUT)
    for _ in range(80):
        try:
            req("/sync/static_version"); break
        except Exception:
            time.sleep(0.1)
    return p


def sql(q, *a):
    c = sqlite3.connect(DB); r = c.execute(q, a).fetchall(); c.commit(); c.close(); return r


p = start(); p.terminate(); p.wait(timeout=5)
sql("DROP TABLE game_analysis"); sql("PRAGMA user_version = 10")
G = lambda u, at, **k: dict({"uuid": u, "played_at": at, "my_color": "B", "ai_level": "katago:rank_9k", "model": "humanv0", "handicap": 0, "rules": "chinese", "komi": 7.5,
                             "end_type": "passes", "score": 3.5, "sgf": SGF, "deleted": 0, "updated_at": at}, **k)
p = start(KATAGO_BACKGROUND="0")
try:
    check("v10 → v11: crea game_analysis y sella 11", sql("PRAGMA user_version")[0][0] == 11 and sql("SELECT COUNT(*) FROM game_analysis") == [(0,)])
    check("sin token → 401", req("/ai/pc/pending", None, None)[0] == 401 and req("/ai/pc/result", {}, None)[0] == 401)
    req("/sync/ai_games/push", {"ai_games": [G("g1", "2026-12-10T10:00:00Z"), G("g3", "2026-12-12T10:00:00Z", sgf=SGF.replace(";B[ea]", "")), G("del", "2026-12-13T10:00:00Z", deleted=1), G("raro", "2026-12-09T10:00:00Z", sgf="(;SZ[19];B[aa];B[bb])")]})
    cols = "id,source,account,played_at,my_color,my_rank,opp_name,opp_rank,handicap,komi,rules,end_type,moves,size,ranked,analyze,sgf,deleted,updated_at,server_at"
    for i, an in (("fox:1", 1), ("fox:2", 0)):
        sql(f"INSERT INTO my_games ({cols}) VALUES ({','.join('?' * 20)})", i, "fox", "1", "2026-12-11T10:00:00Z", "W", "18k", "rival", "18k", 0, 7.5, "chinese", "resign", 5, 19, 1, an, SGF, 0, "2026-12-11T10:00:00Z", "2026-12-11T10:00:00Z")
    st, pe = req("/ai/pc/pending")
    check("pendientes: Fox e IA, recientes primero; ni borradas ni las que no se pueden", [x["id"] for x in pe["games"]] == ["g3", "fox:1", "g1"] and pe["skipped"] == 1 and (pe["model"], pe["visits"]) == (A.PC_MODEL, A.PC_VISITS), pe)
    g1 = next(x for x in pe["games"] if x["id"] == "g1")
    check("cada una con su posición lista para KataGo", g1["pos"]["moves"][0] == ["B", "A19"] and g1["pos"]["komi"] == "7.5" and g1["label"].startswith("2026-12-10"), g1)
    R = lambda **k: dict({"id": "g1", "key": g1["key"], "model": A.PC_MODEL, "visits": A.PC_VISITS, "engine": "KataGo v1", "turns": TURNS}, **k)
    put = lambda **k: req("/ai/pc/result", R(**k))[0]
    check("rechaza otro modelo, otras visitas u otra partida", (put(model="b28"), put(visits=100), put(key="x"), put(id="g3")) == (409, 409, 409, 409))
    check("rechaza lo desconocido, lo borrado y lo mal formado", (put(id="nada"), put(id="del"), put(id="fox:2"), put(id=None), put(engine=""), put(turns=TURNS[:-1]), put(turns="x")) == (404, 404, 404, 400, 400, 400, 400) and sql("SELECT COUNT(*) FROM game_analysis") == [(0,)])
    check("antes: gráfica vacía y sin ✓", not any(req("/ai/graph", B(**{"from": 0, "to": 5, "cached_only": True}))[1]["white_leads"]) and req("/ai/analysis_status", {"uuids": ["g1"]})[1]["status"]["g1"] == {"state": "none"})
    check("guardar", put() == 200 and put() == 200 and sql("SELECT COUNT(*) FROM game_analysis") == [(1,)])
    check("ya no está pendiente", [x["id"] for x in req("/ai/pc/pending")[1]["games"]] == ["g3", "fox:1"])
    check("✓✓ en el histórico", req("/ai/analysis_status", {"uuids": ["g1", "g3"]})[1]["status"] == {"g1": {"state": "done", "pc": True}, "g3": {"state": "none"}})
    check("la gráfica y 🔍 salen del PC", req("/ai/graph", B(**{"from": 0, "to": 5, "cached_only": True}))[1]["pc"] and req("/ai/analyze", B(4, to_play="B", played="E19"))[1]["played"]["loss"] == 21.5)
    check("misma posición en otra partida: no se mezcla", "pc" not in req("/ai/graph", B(game="fox:1", **{"from": 0, "to": 5, "cached_only": True}))[1])
    rv = req("/ai/review", {"id": "g1"})[1]
    check("repaso con el análisis del PC, sin que el servidor la haya analizado", rv["state"] == "ready" and rv["pc"] and req("/ai/review_move", {"id": "g1", "n": 5, "move": "D4"})[1]["loss"] == 2.0, rv)
    sv = req("/server/status")[1]; check("⚙: cuántas van", (sv["pc"]["done"], sv["pc"]["total"]) == (1, 4) and sv["schema_version"] == 11, sv.get("pc"))
    sql("UPDATE game_analysis SET model='viejo'"); check("con un modelo anterior se sigue usando, pero vuelve a estar pendiente", req("/ai/review", {"id": "g1"})[1]["state"] == "ready" and len(req("/ai/pc/pending")[1]["games"]) == 3)
    sql("UPDATE ai_games SET sgf=? WHERE uuid='g1'", SGF.replace("ea", "fa")); check("si cambia el SGF, el análisis deja de valer", req("/ai/review", {"id": "g1"})[1] == {"state": "pending"})
    sql("UPDATE ai_games SET sgf=? WHERE uuid='g1'", SGF); sql("UPDATE game_analysis SET data=?", b"roto")
    check("datos rotos: se usa el servidor, sin error", req("/ai/review", {"id": "g1"}) == (200, {"state": "pending"}) and req("/ai/graph", B(**{"from": 0, "to": 5, "cached_only": True}))[0] == 200)
    put(); sql("INSERT INTO game_analysis SELECT 'huerfano', game_key, model, visits, engine, created_at, data FROM game_analysis")
    au = {c["id"]: c for c in req("/db/audit")[1]["checks"]}; check("auditoría: avisa del huérfano", au["PC2a"]["count"] == 1)
    # al arrancar, la cola del servidor salta las que ya hizo el PC
    p.terminate(); p.wait(timeout=5); p = start()
    end = time.time() + 30
    while time.time() < end and req("/ai/analysis_status", {"uuids": ["g3", "fox:1", "raro"]})[1]["status"] != {u: {"state": "done"} for u in ("g3", "fox:1", "raro")}:
        time.sleep(0.2)
    kinds = sql("SELECT COUNT(*) FROM ai_analysis_cache WHERE kind='graph_done'")[0][0]
    check("el servidor analiza las demás y no repite la del PC", kinds == 3 and "revisión al arrancar: 3 partidas" in open(os.path.join(TMP, "o.log")).read(), kinds)
finally:
    p.terminate(); p.wait(timeout=5)
if FAILS:
    print(open(os.path.join(TMP, "o.log")).read()[-2500:])
shutil.rmtree(TMP, ignore_errors=True)
print(f"\n{'RESULTADO PC: TODO OK' if not FAILS else 'RESULTADO PC: ' + str(len(FAILS)) + ' FALLOS: ' + '; '.join(FAILS)}")
sys.exit(1 if FAILS else 0)
