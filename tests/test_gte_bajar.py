#!/usr/bin/env python3
"""gte_bajar.py (con un descargador de mentira: el de verdad no existe hasta tener permiso) y diario.py.
    python tests/test_gte_bajar.py"""
import datetime, json, os, sys, tempfile

N = F = 0
def check(name, cond, extra=""):
    global N, F
    N += 1
    print(("PASS " if cond else "FAIL ") + name + ("" if cond or not extra else "  " + str(extra)[:600]))
    F += 0 if cond else 1

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TMP = tempfile.mkdtemp()
os.environ["KIFU_DATA"] = os.path.join(TMP, "data")
sys.path.insert(0, os.path.join(ROOT, "kifumaster"))
import gte_bajar as gb, diario

LISTS, LED = os.path.join(TMP, "lists"), os.path.join(TMP, "gte", "descargas.tsv")
ids = [f"{i:032x}" for i in range(1, 6)]
os.makedirs(os.path.join(LISTS, "honinbo", "81")); os.makedirs(os.path.join(LISTS, "kisei", "50"))
open(os.path.join(LISTS, "honinbo", "81", "gte.txt"), "w").write("# cabecera\n" + "".join(f"{g} jp/81_honinbo_t_{i} 2026-0{i + 1}-01 A - B\n" for i, g in enumerate(ids[:3])))
open(os.path.join(LISTS, "kisei", "50", "gte.txt"), "w").write("".join(f"{g} jp/50_kisei_{i} 2026-01-0{i + 1} C - D\n" for i, g in enumerate(ids[3:])))
open(os.path.join(LISTS, "kisei", "50", ids[4] + ".sgf"), "w").write("(;GM[1])")            # ya está
prio = {ids[3]: (0, "a"), ids[0]: (0, "b")}                                                  # kisei 4 primero
out = []
calls = []
NOW = lambda: datetime.datetime(2026, 12, 15, 21, 0)

check("pendientes: las de los gte.txt", [p[1] for p in gb.pending(LISTS)] == [ids[0], ids[1], ids[2], ids[3], ids[4]] and gb.pending(LISTS)[0][2] == "jp/81_honinbo_t_0")
r = gb.run(LISTS, LED, log=out.append, now=NOW, prio=prio, fetch=lambda k: calls.append(k), permitted=False)
check("sin permiso: no pide nada, enseña lo pendiente y acaba bien", calls == [] and r["pendientes"] == 4 and not r["permitido"] and "sin permiso" in out[0] and not os.path.exists(LED), out[:2])
check("sin permiso: en orden de prioridad (la que ya tiene SGF no está)", "jp/50_kisei_0" in out[1] and "jp/50_kisei_1" not in "".join(out), out)
# descargar_sgf contra un servidor local: URL /kifu/<país>/<id>, User-Agent identificable, 404 → (404, b"")
import http.server, threading
seen = []
class H(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        seen.append((self.path, self.headers.get("User-Agent")))
        if self.path == "/kifu/jp/82_honinbo_t_1":
            self.send_response(200); self.send_header("Content-Type", "application/x-go-sgf"); self.end_headers(); self.wfile.write(b"(;GM[1]RE[B+R])")
        else:
            self.send_response(404); self.end_headers()
    def log_message(self, *a):
        pass
srv = http.server.HTTPServer(("127.0.0.1", 0), H)
threading.Thread(target=srv.serve_forever, daemon=True).start()
gb.BASE = f"http://127.0.0.1:{srv.server_port}"
check("descargar_sgf: pide /kifu/<país>/<id> con nuestro User-Agent", gb.descargar_sgf("jp/82_honinbo_t_1") == (200, b"(;GM[1]RE[B+R])")
      and seen[0][0] == "/kifu/jp/82_honinbo_t_1" and "TsumeVault-archive" in seen[0][1], seen)
check("descargar_sgf: 404 → (404, vacío)", gb.descargar_sgf("jp/no_existe") == (404, b""))
srv.shutdown()
check("permiso de GtE puesto, tope 100 al día", gb.GTE_SGF_PERMITIDO is True and gb.DAILY_MAX == 100)

resp = {"jp/50_kisei_0": (200, b"(;GM[1]FF[4])"), "jp/81_honinbo_t_0": (404, b""), "jp/81_honinbo_t_1": (200, b"<html>"), "jp/81_honinbo_t_2": (200, b"(;GM[1])")}
def fetch(k):
    calls.append(k); return resp[k]
out.clear()
r = gb.run(LISTS, LED, log=out.append, now=NOW, prio=prio, fetch=fetch, permitted=True, sleep=lambda s: None, max_now=3)
check("con permiso: baja por orden y como mucho --max", calls == ["jp/50_kisei_0", "jp/81_honinbo_t_0", "jp/81_honinbo_t_1"] and r["bajadas"] == 1 and r["fallidas"] == 2, (calls, r))
check("guarda el SGF en su carpeta; lo que no es SGF no se guarda", os.path.exists(os.path.join(LISTS, "kisei", "50", ids[3] + ".sgf"))
      and not os.path.exists(os.path.join(LISTS, "honinbo", "81", ids[1] + ".sgf")))
check("registro: una línea por petición", [l.split("\t")[3].strip() for l in open(LED)][1:] == ["ok", "http 404", "no es SGF"])
calls.clear()
r = gb.run(LISTS, LED, log=out.append, now=NOW, prio=prio, fetch=fetch, permitted=True, sleep=lambda s: None)
check("al día siguiente… no: mismo día cuenta el tope; la 404 no se repite", "jp/81_honinbo_t_0" not in calls and r["hoy_ya"] == 3, (calls, r))
gb.DAILY_MAX, old = 3, gb.DAILY_MAX
calls.clear(); out.clear()
r = gb.run(LISTS, LED, log=out.append, now=NOW, prio=prio, fetch=fetch, permitted=True, sleep=lambda s: None)
check("tope diario alcanzado: no pide nada", calls == [] and "tope diario" in out[0], out)
gb.DAILY_MAX = old
calls.clear(); out.clear()
r = gb.run(LISTS, LED, log=out.append, now=lambda: datetime.datetime(2026, 12, 16, 21), prio=prio, fetch=lambda k: (429, b""), permitted=True, sleep=lambda s: None)
check("429: se para (y la tarea diaria lo ve como fallo)", "parado" in r and gb.main is not None, r)

# ── diario: pasada del servidor y del PC ──
names = lambda plan: [st[0] for st in plan]
check("diario servidor: pasos en orden", names(diario.steps_servidor()) == ["gte_leer", "playgo_leer", "kifubara_crawl", "kifu_build", "playgo_cruce",
                                                                     "gte_bajar", "playgo_bajar", "jugadores_bajar", "kifu_build (2)", "publicar"])
check("diario servidor --solo-catalogo", names(diario.steps_servidor(True)) == ["kifu_build", "publicar"])
check("diario PC: pasos en orden", names(diario.steps_pc()) == ["bajar", "fotos_faltan", "descargar_fotos", "subir_fotos", "colecciones", "kifubara_cruce", "kifubara_bajar", "subir", "catálogo (servidor)", "marcar", "biblioteca"])
check("diario PC --sin-subir: solo bajar y kifubara", names(diario.steps_pc(upload=False)) == ["bajar", "fotos_faltan", "colecciones", "kifubara_cruce", "kifubara_bajar", "biblioteca"])
check("diario: todos los scripts existen", all(callable(st[1]) or os.path.exists(st[1][1]) for st in diario.steps_servidor() + diario.steps_pc()))
ran = []
fake = lambda fail: (lambda cmd, log: (ran.append(os.path.basename(cmd[1])), 1 if cmd[1].endswith(fail) else 0)[1])
plan = [(n, (lambda log, n=n: ran.append(n) or 0) if callable(c) else c, cr, dep) for n, c, cr, dep in diario.steps_servidor()]
res = diario.run(plan, lambda m: None, runner=fake("gte_bajar.py"))
check("diario: un paso que falla no para los demás", ran == ["gte_leer.py", "playgo_leer.py", "kifubara_crawl.py", "kifu_build.py", "playgo_cruce.py", "gte_bajar.py",
                                                         "playgo_bajar.py", "jugadores_bajar.py", "kifu_build.py", "publicar"]
      and dict((n, c) for n, c, _ in res)["gte_bajar"] == 1, ran)
ran.clear()
res = diario.run(plan, lambda m: None, runner=fake("kifu_build.py"))
check("diario: si kifu_build falla no se publica", dict((n, c) for n, c, _ in res)["publicar"] is None and "publicar" not in ran)
ran.clear()
logs = []
plan_pc = [("bajar", lambda log: (_ for _ in ()).throw(RuntimeError("sin red")), True, False)] + [st for st in diario.steps_pc()[5:7]] + \
          [("subir", lambda log: print("hola desde subir") or 0, False, False)]
res = diario.run(plan_pc, lambda m: (logs.append(m), print(m, file=sys.__stdout__)), runner=fake("nada"))   # como el log de verdad
check("diario PC: si bajar falla no se hace kifubara, pero sí se sube; los print de un paso van al registro",
      dict((n, c) for n, c, _ in res) == {"bajar": -1, "kifubara_cruce": None, "kifubara_bajar": None, "subir": 0} and "hola desde subir" in logs, (res, logs))
res = diario.run([("bajar", lambda log: {"archive_db": True, "estado": 72}, True, False)] + [st for st in diario.steps_pc()[5:6]],
                 lambda m: None, runner=fake("nada"))
check("diario PC: bajar devuelve un resumen (dict) → ok, y kifubara se hace", dict((n, c) for n, c, _ in res) == {"bajar": 0, "kifubara_cruce": 0}, res)
# publicar: copia atómica
pub_src, pub_dst = os.path.join(TMP, "pubsrc"), os.path.join(TMP, "pubdst")
os.makedirs(pub_src); open(os.path.join(pub_src, "archive.db"), "w").write("db1")
check("publicar: archive.db al servidor web, sin .new", diario.publicar(lambda m: None, pub_src, pub_dst) == 0
      and open(os.path.join(pub_dst, "archive.db")).read() == "db1" and not os.path.exists(os.path.join(pub_dst, "archive.db.new")))
est = diario.write_estado([("gte_leer", 0, 2.0), ("kifu_build", 1, 80.0), ("publicar", None, 0)], "2026-12-16T06:37:00+01:00", os.path.join(TMP, "estado.json"))
check("estado_diario.json: pasos, ok y GtE", json.load(open(os.path.join(TMP, "estado.json")))["ok"] is False and est["pasos"][1] == {"paso": "kifu_build", "codigo": 1, "segundos": 80})
# ── kifubara_bajar: con el tope del día gastado ni busca el Chrome ──
import kifubara_bajar as kbj
os.makedirs(os.path.join(TMP, "data", "lists", "x", "1")); os.makedirs(os.path.join(TMP, "data", "kifubara"))
open(os.path.join(TMP, "data", "lists", "x", "1", "kifubara.txt"), "w").write("a" * 32 + " https://kifubara.app/games/" + "11111111-2222-3333-4444-555555555555 X - Y\n")
hoy = datetime.date.today().isoformat()
with open(os.path.join(TMP, "data", "kifubara", "descargas.tsv"), "w") as f:
    f.write("cuando\tid\tuuid\testado\n" + "".join(f"{hoy}T01:00:00\t{i:032x}\tu\tok\n" for i in range(100)))
def boom(*a, **k):
    raise AssertionError("no debería buscar el Chrome")
kbj.chrome_fetcher = boom
try:
    rc = kbj.main([]); ok = rc == 0
except (AssertionError, SystemExit) as e:
    ok = False
check("kifubara_bajar: tope gastado → no se conecta al Chrome y acaba bien", ok)
check("diario: sin cupo de kifubara no hace falta abrir su Chrome", diario._kifubara_budget_left() is False)

print(f"\n{N - F}/{N}" + (" TODO OK" if not F else f"  {F} FALLOS"))
sys.exit(1 if F else 0)
