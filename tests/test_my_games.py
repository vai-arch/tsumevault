#!/usr/bin/env python3
"""FP1–FP6 (WORKPLAN_PARTIDAS.md): mis partidas de Fox en el servidor.

1) Lectura pura (fox_api.build_game) con partidas reales (tests/fox_sgf_fixtures.json) y casos raros.
2) Bajada diaria: cuándo toca, reintentos.
3) Servidor contra un Fox falso y el KataGo falso: migración v8 → v9, rutas, bajar dos veces, corte a
   medias, borrada que no vuelve, análisis con komi 7,5, sync sin bloquear, bajada automática.

    python tests/test_my_games.py
"""
import json, os, shutil, sqlite3, subprocess, sys, tempfile, threading, time, urllib.error, urllib.parse, urllib.request
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
SERVER = os.path.join(os.path.dirname(HERE), "server")
sys.path.insert(0, SERVER)
import ai_engines as A  # noqa: E402
import fox_api as F  # noqa: E402

FAILS = []
PORT, TOKEN = 3493, "tok-fp"


def check(name, cond, extra=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  {extra}" if extra and not cond else ""))
    if not cond:
        FAILS.append(name)


FIX = json.load(open(os.path.join(HERE, "fox_sgf_fixtures.json"), encoding="utf-8"))
UID = FIX["uid"]
G = {g["name"]: g for g in FIX["games"]}


def build(name, sgf=None, **item):
    return F.build_game(dict(G[name]["item"], **item), sgf if sgf is not None else G[name]["sgf"], UID)


def raises(fn):
    try:
        fn()
    except ValueError:
        return True
    return False


# ── 1) lectura ──
a, h, s = build("abandono"), build("h1"), build("puntos")
check("komi: KM[375] → 7,5 en la fila y en el SGF guardado", a["komi"] == 7.5 and "KM[7.5]" in a["sgf"] and "375" not in a["sgf"].split(";B[")[0], a["sgf"][:200])
raw = A.sgf_to_position(G["abandono"]["sgf"])["komi"]
check("anti-vacuo: sin corregir, el análisis usaría komi 50", raw == 50.0, str(raw))
p = A.sgf_to_position(a["sgf"])
check("el análisis lee komi 7,5 y reglas chinas, con las mismas jugadas", p["komi"] == 7.5 and p["rules"] == "chinese" and p["moves"] == A.sgf_to_position(G["abandono"]["sgf"])["moves"] and len(p["moves"]) == 4)
check("solo cambia el KM: el resto del SGF queda igual", a["sgf"].replace("KM[7.5]", "KM[375]") == G["abandono"]["sgf"])
check("negras, ganada por abandono, sin puntos", (a["my_color"], a["won"], a["score"], a["end_type"]) == ("B", 1, None, "resign"), str(a))
check("fecha: epoch en UTC (22:24 del 7-dic, no las 06:24 de China)", a["played_at"] == "2026-12-07T22:24:23Z", a["played_at"])
check("sin gamestarttime se usa starttime como hora de China", build("abandono", gamestarttime="")["played_at"] == "2026-12-07T22:24:23Z")
check("duración, rangos y rival", (a["duration_s"], a["my_rank"], a["opp_rank"], a["opp_name"]) == (247, "16k", "16k", "V456861822"))
check("handicap 1: komi 0, sin piedras, se analiza y empiezan negras", (h["handicap"], h["komi"], h["analyze"]) == (1, 0, 1) and A.sgf_to_position(h["sgf"])["moves"][0][0] == "B" and A.sgf_to_position(h["sgf"])["komi"] == 0)
check("handicap 1: de blancas, ganada, 23 jugadas", (h["my_color"], h["won"], h["moves"], h["opp_rank"]) == ("W", 1, 23, "18k"), str(h))
check("puntos: B+38.75 zi → −77,5 para blancas", (s["my_color"], s["won"], s["score"], s["end_type"]) == ("W", 0, -77.5, "score"), str(s))
check("identificador y cuenta", a["id"] == "fox:1796682263030014117" and a["source"] == "fox" and a["account"] == str(UID))
check("de rango sí / amistosa no", a["ranked"] == 1 and build("abandono", gametype=2)["ranked"] == 0)

S = G["abandono"]["sgf"]
check("nombre con corchete y «KM[» dentro: se corrige el KM bueno", "PB[x KM\\[9\\]]" in build("abandono", S.replace("PB[vidikgo]", "PB[x KM\\[9\\]]"))["sgf"] and build("abandono", S.replace("PB[vidikgo]", "PB[x KM\\[9\\]]"))["komi"] == 7.5)
check("nombre chino intacto", build("abandono", whitenick="迷失的兔子")["opp_name"] == "迷失的兔子")
check("lista y SGF se contradicen: manda la lista, sin puntos", (lambda r: (r["won"], r["score"], r["end_type"]))(build("puntos", winner=2)) == (1, None, "other"))
check("sin ganador → won None", build("abandono", S.replace("RE[B+R]", "RE[0]"), winner=0)["won"] is None)
check("por tiempo", build("abandono", S.replace("RE[B+R]", "RE[B+T]"))["end_type"] == "time")
un = lambda sgf: build("abandono", sgf)["analyze"]
check("anti-vacuo: la partida normal se analiza", un(S) == 1)
check("no se analiza: komi desconocido", un(S.replace("KM[375]", "KM[333]")) == 0 and build("abandono", S.replace("KM[375]", "KM[333]"))["komi"] is None)
check("no se analiza: reglas desconocidas", un(S.replace("RU[Chinese]", "RU[Raras]")) == 0)
check("no se analiza: 13×13", un(S.replace("SZ[19]", "SZ[13]")) == 0)
check("no se analiza: handicap 2 sin sus piedras", un(S.replace("HA[0]", "HA[2]")) == 0)
check("handicap 2 con sus piedras sí", un(S.replace("HA[0]", "HA[2]AB[pd][dp]").replace("KM[375]", "KM[0]").replace(";B[pd];W[dp]", ";W[dd]")) == 1)
check("no se analiza: piedras blancas puestas", un(S.replace("HA[0]", "HA[0]AW[pd]")) == 0)
check("no se analiza: sin jugadas", un(S.split(";B[")[0] + ")") == 0)
check("komi japonés 650 → 6,5; otro japonés, no", F.norm_komi("650", "japanese") == 6.5 and F.norm_komi("375", "japanese") is None)
check("komi ya normal se respeta; basura → None", F.norm_komi("7.5", "chinese") == 7.5 and F.norm_komi("x", "chinese") is None and F.norm_komi("nan", "chinese") is None)
check("de otro usuario → ValueError", raises(lambda: F.build_game(G["abandono"]["item"], S, 1)))
check("SGF vacío o sin raíz → ValueError", raises(lambda: build("abandono", "")) and raises(lambda: build("abandono", "hola")))

# ── 2) bajada diaria ──
T = lambda x: datetime.strptime(x, "%Y-%m-%d %H:%M").replace(tzinfo=timezone.utc)
due = lambda now, ok=None, tr=None, f=0: F.daily_due(T(now), ok, tr, f, "04:30")
check("diaria: sin ninguna bajada, toca", due("2026-12-17 10:00"))
check("diaria: hecha después de las 04:30 de hoy, no", not due("2026-12-17 10:00", "2026-12-17T04:31:00Z", "2026-12-17T04:31:00Z"))
check("diaria: la de ayer por la noche no vale para hoy", due("2026-12-17 04:30", "2026-12-16T22:00:00Z", "2026-12-16T22:00:00Z"))
check("diaria: a las 04:29 todavía no", not due("2026-12-17 04:29", "2026-12-16T04:31:00Z", "2026-12-16T04:31:00Z"))
check("diaria: tras un fallo espera una hora", not due("2026-12-17 05:20", "2026-12-16T04:31:00Z", "2026-12-17T04:30:00Z", 1) and due("2026-12-17 05:30", "2026-12-16T04:31:00Z", "2026-12-17T04:30:00Z", 1))
check("diaria: tres reintentos y lo deja hasta mañana", due("2026-12-17 09:00", None, "2026-12-17T06:30:00Z", 3) and not due("2026-12-17 09:00", None, "2026-12-17T07:30:00Z", 4) and due("2026-12-18 04:30", None, "2026-12-17T07:30:00Z", 4))

# ── 3) servidor ──
FOX = {"items": [], "hits": [], "fail_after": None, "delay": 0, "list_down": False}


class FakeFox(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        u = urllib.parse.urlparse(self.path)
        q = urllib.parse.parse_qs(u.query)
        FOX["hits"].append(u.path)
        time.sleep(FOX["delay"])
        if u.path == "/games":
            body = {"result": 1, "resultstr": "请求过于频繁"} if FOX["list_down"] else {"result": 0, "resultstr": "", "chesslist": [g["item"] for g in FOX["items"]]}
        else:
            if FOX["fail_after"] is not None and FOX["hits"].count("/sgf") > FOX["fail_after"]:
                self.send_response(500); self.end_headers(); return
            g = next(g for g in FOX["items"] if g["item"]["chessid"] == q["chessid"][0])
            body = {"result": 0, "chessid": q["chessid"][0], "flag": 1, "chess": g["sgf"], "srcuid": "0", "trans": ""}
        raw = json.dumps(body, ensure_ascii=False).encode()
        self.send_response(200); self.end_headers(); self.wfile.write(raw)


fake = ThreadingHTTPServer(("127.0.0.1", 0), FakeFox)
threading.Thread(target=fake.serve_forever, daemon=True).start()
FAKE = f"http://127.0.0.1:{fake.server_address[1]}"
TMP = tempfile.mkdtemp(prefix="fp_")
SRV = os.path.join(TMP, "srv"); os.makedirs(SRV)
for f in ("tsumevault_server.py", "ai_engines.py", "fox_api.py"):
    shutil.copy(os.path.join(SERVER, f), SRV)
open(os.path.join(SRV, "server_version.txt"), "w").write("2026-12-17 11:26 (abc1234)\r\n")   # como la deja _subir_servidor.bat
DB = os.path.join(SRV, "tsumeVault.db")
con = sqlite3.connect(DB)
con.executescript(open(os.path.join(SERVER, "db_schema.sql"), encoding="utf-8", errors="replace").read().replace("CREATE TABLE sqlite_sequence(name,seq);", ""))
con.close()
GTP = os.path.join(HERE, "fake_gtp.py")
GTP_LOG = os.path.join(TMP, "gtp.log")
ENV = dict(os.environ, TSUMEVAULT_TOKEN=TOKEN, TSUMEVAULT_FOX_GAMES_URL=FAKE + "/games", TSUMEVAULT_FOX_SGF_URL=FAKE + "/sgf",
           TSUMEVAULT_FOX_GAP="0", TSUMEVAULT_FOX_DAILY="off", KATAGO_BIN=GTP, KATAGO_CFG=GTP, KATAGO_MODEL=GTP, KATAGO_HUMAN_MODEL=GTP,
           KATAGO_LOG=os.path.join(TMP, "kg.log"), FAKE_GTP_LOG=GTP_LOG)


def req(path, body=None, token=TOKEN, origin=None):
    hd = {"Content-Type": "application/json"}
    if token: hd["X-Auth-Token"] = token
    if origin: hd["Origin"] = origin
    r = urllib.request.Request(f"http://127.0.0.1:{PORT}{path}", headers=hd, data=None if body is None else json.dumps(body).encode(),
                               method="GET" if body is None else "POST")
    try:
        with urllib.request.urlopen(r, timeout=15) as resp:
            return resp.status, json.loads(resp.read())
    except urllib.error.HTTPError as e:
        rawb = e.read()
        return e.code, (json.loads(rawb) if rawb else {})


def start(**extra):
    pr = subprocess.Popen([sys.executable, os.path.join(SRV, "tsumevault_server.py"), str(PORT)], cwd=SRV, env=dict(ENV, **extra),
                          stdout=open(os.path.join(TMP, "srv.log"), "a"), stderr=subprocess.STDOUT)
    for _ in range(80):
        try:
            req("/sync/static_version"); break
        except Exception:
            time.sleep(0.1)
    return pr


def wait_until(fn, secs=20):
    end = time.time() + secs
    while time.time() < end:
        v = fn()
        if v:
            return v
        time.sleep(0.1)
    return None


idle = lambda: (lambda b: None if b.get("running") else b)(req("/fox/import")[1])
ids = lambda: [r["id"] for r in req("/sync/my_games/pull")[1]["my_games"]]


def sql(q, *a):
    c = sqlite3.connect(DB); r = c.execute(q, a).fetchall(); c.commit(); c.close(); return r


proc = start(); proc.terminate(); proc.wait(timeout=5)
# v8 real → v9: se quitan las tablas nuevas y se deja un dato previo
sql("DROP TABLE my_games"); sql("DROP TABLE game_accounts"); sql("PRAGMA user_version = 8")
sql("INSERT INTO ai_games VALUES ('prev','2026-11-13T18:00:00Z','B','katago:rank_15k','humanv0',0,'japanese',6.5,'passes',3.5,'(;SZ[19])',0,'2026-11-13T18:00:00Z','2026-11-13T18:00:00Z')")
proc = start()
try:
    tabs = {r[0] for r in sql("SELECT name FROM sqlite_master WHERE type='table'")}
    check("v8 → v9: crea las dos tablas, sella 12 (RP1 encadenada) y conserva lo anterior", {"my_games", "game_accounts"} <= tabs and sql("PRAGMA user_version")[0][0] == 12 and sql("SELECT COUNT(*) FROM ai_games")[0][0] == 1)
    check("rutas: sin token → 401", all(req(x, b, token=None)[0] == 401 for x, b in (("/fox/account", None), ("/fox/account", {"account": "1"}), ("/fox/import", None), ("/fox/import", {}), ("/sync/my_games/pull", None), ("/sync/my_games/push", {"my_games": []}))))
    check("rutas: origen ajeno → 403", req("/fox/import", {}, origin="https://evil.example")[0] == 403)
    check("bajar sin UID → 400", req("/fox/import", {})[0] == 400)
    check("UID no válido → 400", all(req("/fox/account", {"account": v})[0] == 400 for v in ("abc", "1" * 13, 5, None, "-1", "١٢")))
    st, b = req("/fox/account", {"account": f" {UID} "})
    check("guardar el UID y leerlo", st == 200 and req("/fox/account")[1]["account"] == str(UID) and b["last_ok_at"] is None, str(b))

    # corte a medias: Fox falla en el segundo SGF
    FOX["items"] = FIX["games"]; FOX["fail_after"] = 1
    check("lanzar la bajada", req("/fox/import", {})[1].get("started") is True)
    r = wait_until(idle)
    check("corte a medias: lo bajado se queda y hay aviso", r and r["new"] == 1 and "Fox no responde" in (r["error"] or "") and ids() == ["fox:1796682263030014117"], str(r))
    acc = req("/fox/account")[1]
    check("corte a medias: error guardado, sin fecha de bajada buena", "Fox" in (acc["last_error"] or "") and acc["last_ok_at"] is None and acc["last_try_at"], str(acc))
    FOX["fail_after"] = None; FOX["hits"].clear()
    req("/fox/import", {}); r = wait_until(idle)
    check("la siguiente baja solo el resto (2 SGF, no 3)", r["new"] == 2 and r["error"] is None and FOX["hits"].count("/sgf") == 2 and len(ids()) == 3, f"{r} {FOX['hits']}")
    acc = req("/fox/account")[1]
    check("bajada buena: fecha, nuevas y sin error", acc["last_ok_at"] and acc["last_error"] is None and acc["last_new"] == 2, str(acc))
    FOX["hits"].clear(); req("/fox/import", {}); r = wait_until(idle)
    check("repetir no duplica ni pide SGF", r["new"] == 0 and FOX["hits"] == ["/games"] and len(ids()) == 3, f"{r} {FOX['hits']}")
    row = next(x for x in req("/sync/my_games/pull")[1]["my_games"] if x["id"] == "fox:1796682263030014117")
    check("la fila llega a la app con todo", row["komi"] == 7.5 and row["won"] == 1 and row["deleted"] == 0 and "KM[7.5]" in row["sgf"] and row["server_at"], str(row)[:300])

    # análisis
    three = ids()
    done = wait_until(lambda: all(v.get("state") == "done" for v in req("/ai/analysis_status", {"uuids": three})[1]["status"].values()), 40)
    check("las tres se analizan solas (✓)", bool(done), str(req("/ai/analysis_status", {"uuids": three})[1]))
    komis = {ln.split()[1] for ln in open(GTP_LOG) if ln.startswith("komi ")}
    check("KataGo recibe komi 7,5 y 0, nunca 50", {7.5, 0.0} <= {float(k) for k in komis} <= {7.5, 0.0, 6.5}, str(komis))   # 6,5: la partida contra la IA de antes

    # borrado
    U = "2030-01-01T00:00:00Z"
    check("borrar desde la app", req("/sync/my_games/push", {"my_games": [{"id": three[0], "deleted": 1, "updated_at": U}]})[1].get("applied") == 1)
    req("/fox/import", {}); r = wait_until(idle)
    check("una borrada no vuelve", r["new"] == 0 and sql("SELECT deleted FROM my_games WHERE id=?", three[0]) == [(1,)])
    check("borrada: sin estado de análisis", req("/ai/analysis_status", {"uuids": [three[0]]})[1]["status"][three[0]] == {"state": "none"})
    check("un cambio más viejo no la recupera", req("/sync/my_games/push", {"my_games": [{"id": three[0], "deleted": 0, "updated_at": "2020-01-01T00:00:00Z"}]})[1].get("applied") == 0)
    check("la app no puede crear partidas", req("/sync/my_games/push", {"my_games": [{"id": "fox:9", "deleted": 0, "updated_at": U}]})[1].get("applied") == 0 and sql("SELECT COUNT(*) FROM my_games")[0][0] == 3)
    check("push no válido → 400 sin escribir nada", req("/sync/my_games/push", {"my_games": [{"id": three[1], "deleted": 1, "updated_at": U}, {"id": three[2], "deleted": 5, "updated_at": U}]})[0] == 400 and sql("SELECT SUM(deleted) FROM my_games")[0][0] == 1)

    # una partida rara y otra ilegible no paran a las demás
    odd = {"item": dict(G["abandono"]["item"], chessid="11"), "sgf": S.replace("KM[375]", "KM[333]")}
    bad = {"item": dict(G["abandono"]["item"], chessid="12"), "sgf": "basura"}
    good = {"item": dict(G["abandono"]["item"], chessid="13"), "sgf": S}
    FOX["items"] = [bad, odd, good] + FIX["games"]
    req("/fox/import", {}); r = wait_until(idle)
    check("ilegible descartada, rara guardada sin analizar, normal guardada", r["new"] == 2 and r["skipped"] == 1 and r["error"] is None
          and sql("SELECT id, analyze FROM my_games WHERE id IN ('fox:11','fox:12','fox:13') ORDER BY id") == [("fox:11", 0), ("fox:13", 1)], str(r))
    au = req("/db/audit")[1]
    txt = json.dumps(au, ensure_ascii=False)
    fp = {c.get("id"): c for c in au.get("checks", [])} if isinstance(au.get("checks"), list) else {}
    check("auditoría: sin errores de dominio y avisa de la que no se analiza", (fp["FP1a"]["count"], fp["FP1b"]["count"]) == (0, 1) if "FP1a" in fp else "fox:11" in txt, str(list(fp)[:5]) + txt[:200])

    # el sync no espera a Fox, y no hay dos bajadas a la vez
    FOX["items"] = [{"item": dict(G["abandono"]["item"], chessid=str(20 + i)), "sgf": S} for i in range(3)] + FOX["items"]
    FOX["delay"] = 0.6
    s1 = req("/fox/import", {})[1]["started"]; s2 = req("/fox/import", {})[1]["started"]
    check("una sola bajada a la vez", s1 is True and s2 is False)
    dts = []
    while req("/fox/import")[1]["done"] < 2 and len(dts) < 100:   # lista y SGF: con 0,6 s por consulta a Fox
        t0 = time.monotonic(); req("/sync/my_games/pull"); dts.append(time.monotonic() - t0); time.sleep(0.05)
    check("durante la bajada, la sincronización responde al momento", len(dts) > 10 and max(dts) < 0.3, f"{len(dts)} {max(dts):.2f}")
    mid = wait_until(lambda: (lambda b: b if 0 < b["done"] < b["total"] else None)(req("/fox/import")[1]))
    check("avance visible", bool(mid) and mid["total"] == 4, str(mid))   # 3 nuevas + la ilegible, que se reintenta
    wait_until(idle); FOX["delay"] = 0
    sb = req("/server/status")[1]
    check("⚙ estado del servidor: última bajada y número de partidas", sb["schema_version"] == 12 and sb["fox"]["last_ok_at"] and sb["fox"]["games"] == 7, str(sb.get("fox")))

    check("⚙ estado del servidor: versión del código desplegado", sb["server_version"] == "2026-12-17 11:26 (abc1234)", repr(sb.get("server_version")))

    # otro usuario
    b = req("/fox/account", {"account": "77"})[1]
    check("cambiar de usuario olvida la última bajada y conserva las partidas", b["account"] == "77" and b["last_ok_at"] is None and len(ids()) == 8, f"{b} {len(ids())}")
    check("quitar el UID", req("/fox/account", {"account": ""})[1]["account"] == "" and req("/server/status")[1]["fox"] is None)
finally:
    proc.terminate(); proc.wait(timeout=5)

# bajada diaria de verdad, con el reloj del servidor
sql("DELETE FROM my_games")
FOX["items"] = FIX["games"]
proc = start(TSUMEVAULT_FOX_DAILY="00:00", TSUMEVAULT_FOX_TICK="0.2")
try:
    time.sleep(0.8)
    check("diaria: sin UID no hace nada", sql("SELECT COUNT(*) FROM my_games")[0][0] == 0)
    FOX["list_down"] = True
    req("/fox/account", {"account": str(UID)})
    f = wait_until(lambda: sql("SELECT auto_fails, last_error FROM game_accounts WHERE auto_fails > 0"))
    time.sleep(0.8)
    check("diaria: un fallo cuenta uno y no insiste antes de una hora", f and sql("SELECT auto_fails FROM game_accounts") == [(1,)] and "频繁" in f[0][1], str(f))
    FOX["list_down"] = False
    sql("UPDATE game_accounts SET last_try_at='2020-01-01T00:00:00Z'")
    check("diaria: baja sola las partidas", bool(wait_until(lambda: sql("SELECT COUNT(*) FROM my_games")[0][0] == 3)))
    ok = wait_until(lambda: sql("SELECT auto_fails, last_error FROM game_accounts WHERE last_ok_at IS NOT NULL"))
    check("diaria: al ir bien se borran los fallos", ok == [(0, None)], str(ok))
    n = len(FOX["hits"]); time.sleep(0.8)
    check("diaria: hecha la de hoy, no repite", len(FOX["hits"]) == n)
finally:
    proc.terminate(); proc.wait(timeout=5)

# al arrancar se recuperan los análisis pendientes
sql("DELETE FROM ai_analysis_cache")
proc = start()
try:
    three = ids()
    check("al arrancar se encolan las partidas guardadas", len(three) == 3 and bool(wait_until(lambda: all(v.get("state") == "done" for v in req("/ai/analysis_status", {"uuids": three})[1]["status"].values()), 40)))
finally:
    proc.terminate(); proc.wait(timeout=5)

# sin fox_api.py: el servidor funciona y las partidas guardadas se siguen sincronizando
os.remove(os.path.join(SRV, "fox_api.py")); os.remove(os.path.join(SRV, "server_version.txt"))
proc = start()
try:
    check("sin fox_api.py: sin rutas de Fox, con sync y estado", req("/fox/account")[0] == 404 and len(ids()) == 3 and req("/server/status")[1]["fox"] is None)
    check("sin server_version.txt: versión None", req("/server/status")[1]["server_version"] is None)
finally:
    proc.terminate(); proc.wait(timeout=5)
    fake.shutdown()
if FAILS:
    print(open(os.path.join(TMP, "srv.log")).read()[-3000:])
shutil.rmtree(TMP, ignore_errors=True)
print(f"\n{'RESULTADO FP: TODO OK' if not FAILS else 'RESULTADO FP: ' + str(len(FAILS)) + ' FALLOS: ' + '; '.join(FAILS)}")
sys.exit(1 if FAILS else 0)
