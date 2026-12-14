#!/usr/bin/env python3
"""FX1: rango de Fox (server/fox_api.py) y la ruta /fox/status del servidor.

1) Cálculo puro con respuestas reales de Fox (tests/fox_fixtures.json): rango, secuencia en el rango
   actual (comprobada contra el last_perf de un profesional) y lo que falta, reproduciendo además las
   dos subidas dobles reales de vidikgo (18k→16k el 1-nov y 16k→14k el 8-dic).
2) Ruta del servidor contra un Fox falso local: token, uid no válido, caché, Fox caído, «demasiadas
   peticiones» sin caché (502) y con caché caducada (lo último, marcado stale).

    python tests/test_fox_api.py
"""
import json, os, shutil, sqlite3, subprocess, sys, tempfile, threading, time, urllib.error, urllib.parse, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SERVER = os.path.join(ROOT, "server")
sys.path.insert(0, SERVER)
import fox_api as F  # noqa: E402

FAILS = []
PORT = 3491
TOKEN = "tok-fox"


def check(name, cond, extra=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  {extra}" if extra and not cond else ""))
    if not cond:
        FAILS.append(name)


FIX = json.load(open(os.path.join(HERE, "fox_fixtures.json"), encoding="utf-8"))
KEYS = ["blackuid", "blackdan", "whiteuid", "whitedan", "winner", "gametype", "starttime"]


def games(who):
    return [dict(zip(KEYS, r)) for r in FIX[who]["games"]]


V, P = FIX["vidikgo"], FIX["pro"]
VG, PG = games("vidikgo"), games("pro")
pm = lambda s: "".join("+" if r else "-" for r in s)

# ── códigos de rango ──
check("rango: 0=18k, 4=14k, 17=1k", (F.rank_label(0), F.rank_label(4), F.rank_label(17)) == ("18k", "14k", "1k"))
check("rango: 18=1d, 26=9d", (F.rank_label(18), F.rank_label(26)) == ("1d", "9d"))
check("rango: 100=1p, 107=8p, 108=9p (P9段 del perfil)", (F.rank_label(100), F.rank_label(107), F.rank_label(108)) == ("1p", "8p", "9p"))
check("rango: códigos desconocidos → None", F.rank_label(50) is None and F.rank_label("x") is None and F.rank_label(-1) is None)
check("tabla: 27 rangos (18k..9d) y 14k = ventana 12, 7/10 para subir, 8/10 para bajar", len(F.RULES) == 27 and F.RULES[4] == (12, 7, 10, 8, 10))

# ── profesional: la secuencia de tipo 1 ES su last_perf ──
ps = F.rank_sequence(PG, P["uid"], 108)
check("pro: 20 partidas de rango en el fixture (anti-vacuo)", len(ps) == 20, str(len(ps)))
check("pro: secuencia = last_perf del perfil (más antigua → más reciente)", pm(ps) == P["profile"]["data"]["last_perf"], pm(ps))
check("pro: las amistosas (tipo 2) y otros tipos no cuentan", sum(1 for g in PG if g["gametype"] != 1) > 30)
pst = F.build_status(P["profile"]["data"], PG, P["uid"])
check("pro: rango 9p, sin tabla de ventanas (need/window None)", pst["rank"] == "9p" and pst["need"] is None and pst["window"] is None)
check("pro: seq recortada a 20", pst["seq"] == P["profile"]["data"]["last_perf"])

# ── vidikgo hoy: 14k sin partidas en el rango ──
vst = F.build_status(V["profile"]["data"], VG, V["uid"])
check("vidikgo: 14k, 16-3, 0 partidas en el rango", (vst["rank"], vst["won"], vst["lost"], vst["games_at_rank"], vst["seq"]) == ("14k", 16, 3, 0, ""), json.dumps(vst))
check("vidikgo: faltan 7 para 13k, 10 para 12k; 8 para 15k, 10 para 16k", vst["need"] == {"up1": 7, "up2": 10, "down1": 8, "down2": 10}, json.dumps(vst["need"]))
check("vidikgo: siguientes rangos", vst["next"] == {"up1": "13k", "up2": "12k", "down1": "15k", "down2": "16k"})

# ── su historia real: dos subidas dobles ──
s16 = F.rank_sequence(VG, V["uid"], 2)
check("historia: como 16k, 9 partidas 8-1", len(s16) == 9 and sum(s16) == 8, pm(s16))
before = F.outlook(s16[:-1], F.RULES[2])
after = F.outlook(s16, F.RULES[2])
check("historia 16k: antes de la última le faltaba 1 para la doble (12k no: 14k)", before["up2"] == 1, json.dumps(before))
check("historia 16k: con la última, doble conseguida (0)", after["up2"] == 0, json.dumps(after))
s18 = F.rank_sequence(VG[9:], V["uid"], 0)
check("historia: como 18k, 10 partidas 8-2", len(s18) == 10 and sum(s18) == 8, pm(s18))
check("historia 18k: la doble llegó justo en la 10.ª", F.outlook(s18[:-1], F.RULES[0])["up2"] == 1 and F.outlook(s18, F.RULES[0])["up2"] == 0)
check("historia 18k: no se puede bajar de 18k (None)", F.outlook(s18, F.RULES[0])["down1"] is None)

# ── ventana deslizante y casos límite (14k: 12, 7, 10, 8, 10) ──
r14 = F.RULES[4]
o = F.outlook([True] * 6 + [False] * 6, r14)
check("ventana: 6 victorias viejas se caen al ganar → hacen falta 7 seguidas, no 1", o["up1"] == 7, json.dumps(o))
check("ventana: 12 jugadas → la doble ya no es posible", o["up2"] is None and o["down2"] is None)
check("ventana: bajar = 2 derrotas más (la 1.ª cae una victoria vieja)", o["down1"] == 2, json.dumps(o))
o = F.outlook([True] * 7, r14)
check("espera de la doble: subida simple ya ganada (0) y faltan 3 para la doble", o["up1"] == 0 and o["up2"] == 3, json.dumps(o))
o = F.outlook([False] * 3 + [True] * 7, r14)
check("doble imposible si no caben las victorias en las 12 primeras", o["up2"] is None and o["up1"] == 0, json.dumps(o))
check("9d: no hay subida (None) y sí bajada", F.outlook([], F.RULES[26])["up1"] is None and F.outlook([], F.RULES[26])["down1"] == 13)
check("8d: no hay subida doble", F.outlook([], F.RULES[25])["up2"] is None and F.outlook([], F.RULES[25])["up1"] == 15)
mixed = [dict(g) for g in VG]
mixed.insert(0, dict(mixed[0], gametype=2, winner=2))   # una amistosa reciente en 14k no corta ni cuenta
mixed[0]["blackdan"] = 4
check("rank_sequence: las amistosas se saltan, no cortan", F.rank_sequence(mixed, V["uid"], 2) == s16)
G = lambda dan, win: {"gametype": 1, "blackuid": V["uid"], "whiteuid": 1, "blackdan": dan, "whitedan": dan, "winner": 1 if win else 2}
check("rank_sequence: de vuelta a un rango, las partidas de la vez anterior no cuentan (corta en el primer cambio)",
      F.rank_sequence([G(4, True), G(3, False), G(4, False), G(4, False)], V["uid"], 4) == [True])
check("rank_sequence: partidas de otros jugadores se ignoran", F.rank_sequence([{"gametype": 1, "blackuid": 1, "whiteuid": 2, "blackdan": 4, "whitedan": 4, "winner": 1}], V["uid"], 4) == [])

# ── ruta del servidor contra un Fox falso ──
FOX = {"mode": "ok", "hits": 0}


class FakeFox(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        FOX["hits"] += 1
        u = urllib.parse.urlparse(self.path)
        q = urllib.parse.parse_qs(u.query)
        if FOX["mode"] == "down":
            self.send_response(500); self.end_headers(); return
        if FOX["mode"] == "limit" and u.path == "/profile":
            body = {"status": 0, "info": "请求过于频繁，请稍后再试", "data": None}
        elif u.path == "/profile":
            uid = q["uid"][0]
            who = next((k for k in ("vidikgo", "pro") if str(FIX[k]["uid"]) == uid), None)
            body = FIX[who]["profile"] if who else {"status": 0, "info": "没有这个用户", "data": None}
        else:
            uid = q["dstuid"][0]
            who = next(k for k in ("vidikgo", "pro") if str(FIX[k]["uid"]) == uid)
            body = {"result": 0, "resultstr": "", "dstuid": uid, "chesslist": games(who)}
        raw = json.dumps(body, ensure_ascii=False).encode()
        self.send_response(200); self.send_header("Content-Type", "application/json"); self.end_headers(); self.wfile.write(raw)


fake = ThreadingHTTPServer(("127.0.0.1", 0), FakeFox)
threading.Thread(target=fake.serve_forever, daemon=True).start()
FAKE = f"http://127.0.0.1:{fake.server_address[1]}"

TMP = tempfile.mkdtemp(prefix="fx1_")
SRV = os.path.join(TMP, "srv")
os.makedirs(SRV)
for f in ("tsumevault_server.py", "ai_engines.py", "archive_api.py", "archive_follow.py", "fox_api.py"):
    shutil.copy(os.path.join(SERVER, f), SRV)
con = sqlite3.connect(os.path.join(SRV, "tsumeVault.db"))
con.executescript(open(os.path.join(SERVER, "db_schema.sql"), encoding="utf-8", errors="replace").read().replace("CREATE TABLE sqlite_sequence(name,seq);", ""))
con.close()


def req(path, token=TOKEN):
    h = {"X-Auth-Token": token} if token else {}
    r = urllib.request.Request(f"http://127.0.0.1:{PORT}{path}", headers=h)
    try:
        with urllib.request.urlopen(r, timeout=15) as resp:
            return resp.status, json.loads(resp.read())
    except urllib.error.HTTPError as e:
        raw = e.read()
        return e.code, (json.loads(raw) if raw else {})


env = dict(os.environ, TSUMEVAULT_TOKEN=TOKEN, TSUMEVAULT_FOX_PROFILE_URL=FAKE + "/profile",
           TSUMEVAULT_FOX_GAMES_URL=FAKE + "/games", TSUMEVAULT_FOX_TTL="2", TSUMEVAULT_FOX_GAP="0")
p = subprocess.Popen([sys.executable, os.path.join(SRV, "tsumevault_server.py"), str(PORT)], cwd=SRV, env=env,
                     stdout=open(os.path.join(TMP, "srv.log"), "w"), stderr=subprocess.STDOUT)
try:
    for _ in range(60):
        try:
            req("/sync/static_version"); break
        except Exception:
            time.sleep(0.1)
    st, b = req("/fox/status?uid=533114086", token=None)
    check("ruta: sin token → 401", st == 401, str(st))
    st, b = req("/fox/status?uid=abc")
    check("ruta: uid no numérico → 400", st == 400, str(st))
    st, b = req("/fox/status")
    check("ruta: sin uid → 400", st == 400, str(st))
    st, b = req("/fox/status?uid=533114086")
    check("ruta: 200 con el estado de vidikgo", st == 200 and b.get("rank") == "14k" and b.get("need", {}).get("up1") == 7 and b.get("cached") is False, json.dumps(b)[:300])
    check("ruta: fetched_at presente", isinstance(b.get("fetched_at"), str) and b["fetched_at"].endswith("Z"))
    hits = FOX["hits"]
    check("ruta: una consulta = 2 peticiones a Fox (perfil + partidas)", hits == 2, str(hits))
    st, b = req("/fox/status?uid=533114086")
    check("caché: la segunda no llama a Fox", st == 200 and b.get("cached") is True and FOX["hits"] == hits, f"{FOX['hits']} {b.get('cached')}")
    st, b = req("/fox/status?uid=2518172")
    check("ruta: profesional → 9p con su last_perf", st == 200 and b.get("rank") == "9p" and b.get("seq") == P["profile"]["data"]["last_perf"], json.dumps(b)[:200])
    st, b = req("/fox/status?uid=999")
    check("ruta: usuario inexistente → 502 con el mensaje de Fox", st == 502 and "没有这个用户" in b.get("error", ""), json.dumps(b))
    FOX["mode"] = "limit"
    st, b = req("/fox/status?uid=998")
    check("demasiadas peticiones sin caché → 502 con el aviso de Fox", st == 502 and "频繁" in b.get("error", ""), json.dumps(b))
    time.sleep(2.2)   # caduca la caché de vidikgo
    st, b = req("/fox/status?uid=533114086")
    check("demasiadas peticiones con caché caducada → lo último (stale) y el motivo", st == 200 and b.get("stale") is True and b.get("rank") == "14k" and "频繁" in b.get("error", ""), json.dumps(b)[:300])
    FOX["mode"] = "down"
    st, b = req("/fox/status?uid=997")
    check("Fox caído → 502 'Fox no responde'", st == 502 and "Fox no responde" in b.get("error", ""), json.dumps(b))
    FOX["mode"] = "ok"
    st, b = req("/sync/static_version")
    check("el servidor sigue vivo tras los errores", st == 200)
finally:
    p.terminate(); p.wait(timeout=5)
    fake.shutdown()

# servidor sin fox_api.py: arranca y la ruta no existe (404)
os.remove(os.path.join(SRV, "fox_api.py"))
p = subprocess.Popen([sys.executable, os.path.join(SRV, "tsumevault_server.py"), str(PORT)], cwd=SRV, env=env,
                     stdout=open(os.path.join(TMP, "srv2.log"), "w"), stderr=subprocess.STDOUT)
try:
    ok = False
    for _ in range(60):
        try:
            req("/sync/static_version"); ok = True; break
        except Exception:
            time.sleep(0.1)
    st, b = req("/fox/status?uid=533114086")
    check("sin fox_api.py: el servidor arranca y /fox/status da 404", ok and st == 404, str(st))
finally:
    p.terminate(); p.wait(timeout=5)
shutil.rmtree(TMP, ignore_errors=True)

print(f"\n{'RESULTADO FOX: TODO OK' if not FAILS else 'RESULTADO FOX: ' + str(len(FAILS)) + ' FALLOS'}")
sys.exit(1 if FAILS else 0)
