#!/usr/bin/env python3
"""Sección 9 de docs/WORKPLAN_PARTIDAS.md: tools/mejorar_analisis.py (prueba de velocidad y calidad).
Servidor HTTP y KataGo de mentira; partida real de Fox.    python tests/test_mejorar_analisis.py"""
import contextlib
import io
import json
import os
import stat
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "tools"))
import mejorar_analisis as ma  # noqa: E402

fails = []


def check(name, cond, extra=""):
    print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"  {str(extra)[:600]}"))
    if not cond:
        fails.append(name)


FAKE = '''import json, sys
modo = open(sys.argv[0] + ".modo").read().strip()
print("2026-12-17 17:05:01+0100: KataGo v1.19.0\\nUsing OpenCL backend\\n2026-12-17 17:05:02+0100: Found OpenCL Device 0: NVIDIA GeForce RTX 5060 Ti (NVIDIA Corporation) (score 11000300)", file=sys.stderr, flush=True)
assert sys.argv[1] == "analysis"
for ln in sys.stdin:
    q = json.loads(ln)
    open(sys.argv[0] + ".log", "a").write(ln)
    if modo == "muere":
        print("No OpenCL devices were found", file=sys.stderr, flush=True); sys.exit(1)
    if modo == "error":
        print(json.dumps({"id": q["id"], "error": "komi raro"}), flush=True); continue
    for t in reversed(q["analyzeTurns"]):
        # error mio (B) de 10 en la jugada 11 con muchas visitas; con 100, ademas uno falso en la 15
        lead = (10 if t >= 11 else 0) + (8 if t >= 15 and q["maxVisits"] == 100 else 0)
        print(json.dumps({"id": q["id"], "turnNumber": t, "moveInfos": [{"order": 0, "move": "Q16", "visits": 5, "winrate": 0.25, "scoreLead": lead, "prior": 0.4, "pv": ["Q16", "pass"]}],
                          "rootInfo": {"scoreLead": lead, "visits": q["maxVisits"], "winrate": 0.25}}), flush=True)
'''


def main():
    with open(os.path.join(HERE, "fox_sgf_fixtures.json"), encoding="utf-8") as f:
        real = next(g for g in json.load(f)["games"] if g["name"] == "h1")
    sgf = next(v for v in real.values() if isinstance(v, str) and v.startswith("("))
    cab, coords = "(;SZ[19]KM[7.5]RU[Chinese]", "abcdefghijklmnopqrs"
    larga = cab + "".join(f";{'BW'[i % 2]}[{coords[i % 19]}{coords[i // 19]}]" for i in range(90)) + ")"
    juegos = [dict(id="fox:1", sgf=larga, my_color="B", played_at="2026-12-01", deleted=0),
              dict(id="fox:2", sgf=larga, my_color="B", played_at="2026-12-09", deleted=1),
              dict(id="fox:3", sgf=sgf, my_color="B", played_at="2026-12-08", deleted=0),
              dict(id="fox:4", sgf="(;SZ[13];B[aa])", my_color="B", played_at="2026-12-07", deleted=0)]
    srv = {"modo": "ok", "vistas": [], "pend": None, "res": [], "avisos": [], "fox": []}
    quieto = {"running": False, "done": 0, "total": 0, "new": 0, "skipped": 0, "error": None}

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a): pass

        def r(self, body):
            if self.path == "/tasks/report":          # TC
                srv["avisos"].append(body); self.send_response(200); self.end_headers(); self.wfile.write(b"{}"); return
            if self.path == "/sync/static_version":
                self.send_response(200); self.end_headers(); return
            srv["vistas"].append((self.path, self.headers.get("X-Auth-Token"), body))
            if srv["modo"] == "clave" and self.headers.get("X-Auth-Token") != "s3":
                self.send_response(401); self.end_headers(); return
            if self.path == "/fox/import":
                st = srv["fox"].pop(0) if srv["fox"] else quieto
                if isinstance(st, int):
                    self.send_response(st); self.end_headers(); self.wfile.write(b'{"error": "falta el UID de Fox"}'); return
                self.send_response(200); self.end_headers(); self.wfile.write(json.dumps(st if body is None else {"started": True, "import": st}).encode()); return
            if self.path == "/ai/pc/pending":
                if srv["pend"] is None:
                    self.send_response(404); self.end_headers(); return
                self.send_response(200); self.end_headers(); self.wfile.write(json.dumps(srv["pend"]).encode()); return
            if self.path == "/ai/pc/result":
                c = srv["res"].pop(0) if srv["res"] else 200
                if not 0 < len(body["engine"]) <= 64 or not 0 < len(body["id"]) <= 64:   # como _focus_str en el servidor
                    c = 400
                self.send_response(c); self.end_headers(); self.wfile.write(b'{"error": "motivo"}'); return
            out = {"my_games": juegos} if body is None else {"white_leads": [16.0 if i >= 13 else 0.0 for i in range(body["to"] + 1)]}
            self.send_response(200); self.end_headers(); self.wfile.write(json.dumps(out).encode())

        def do_GET(self): self.r(None)

        def do_POST(self): self.r(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))

    h = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=h.serve_forever, daemon=True).start()
    d = tempfile.mkdtemp()
    fake, modelo = os.path.join(d, "fake.py"), os.path.join(d, ma.MODELO)
    open(fake, "w").write(FAKE); open(modelo, "w").close()
    exe = os.path.join(d, "katago.bat" if os.name == "nt" else "katago")
    open(exe, "w").write(f'@"{sys.executable}" "{fake}" %*\n' if os.name == "nt" else f'#!/bin/sh\nexec "{sys.executable}" "{fake}" "$@"\n')
    os.chmod(exe, os.stat(exe).st_mode | stat.S_IEXEC)
    ma.INI = os.path.join(d, "m.ini")

    def modo(m):
        open(fake + ".modo", "w").write(m); open(fake + ".log", "w").close()

    def ini(clave="", exe_=exe, extra=""):
        with open(ma.INI, "w", encoding="utf-8-sig") as f:
            f.write(f"[katago]\nexe = \"{exe_}\"\nmodelo = {modelo}\n{extra}\n[servidor]\nurl = http://127.0.0.1:{h.server_port}/\nclave = {clave}\n[ejecucion]\na_la_vez = 4\n")

    def run(*a):
        sys.argv = ["x", *a]
        raw = io.BytesIO(); o = io.TextIOWrapper(raw, encoding="utf-8")
        with contextlib.redirect_stdout(o):
            c = ma.main(); o.flush()
        return c, raw.getvalue().decode("utf-8")
    qs = lambda: [json.loads(x) for x in open(fake + ".log")]  # noqa: E731

    # primera vez
    if not hasattr(os, "startfile"):
        c, o = run("--rapida")
        check("sin .ini: lo crea desde la plantilla y no hace nada más", c == 0 and os.path.isfile(ma.INI) and not srv["vistas"] and ma.MODELO in open(ma.INI).read(), o)
        c, o = run("--rapida"); check("sin rutas: dice qué falta", c == 1 and "Falta «exe»" in o, o)

    modo("ok"); ini()
    c, o = run("--rapida")
    q = qs()[-1]
    check("rápida: 8 posiciones a las visitas fijas", c == 0 and len(q["analyzeTurns"]) == 8 and q["maxVisits"] == ma.VISITAS and "visitas/s" in o, o)
    check("elige la última larga: ni borrada, ni corta, ni de otro tamaño", "fox:1 " in o, o)
    check("reglas y komi de la partida", q["komi"] == 7.5 and q["rules"] == "chinese" and q["initialPlayer"] == "B" and len(q["moves"]) == 90, q)
    check("la rápida no pide la gráfica al servidor", [v[0] for v in srv["vistas"]] == ["/sync/my_games/pull"], srv["vistas"])

    srv["vistas"].clear(); c, o = run("--prueba")
    check("completa: todas las posiciones con 100, 500 y 2000", c == 0 and [(len(x["analyzeTurns"]), x["maxVisits"]) for x in qs()[-5:]][-1] == (91, 2000), o)
    check("la gráfica se pide solo de lo ya calculado", srv["vistas"][1][2]["cached_only"] is True, srv["vistas"])
    check("compara los errores con la referencia", "mis errores: 2 (reales 1, 1 falsos, 0 sin ver)" in o and "mis errores: 1 (reales 1, 0 falsos, 0 sin ver)" in o, o)
    check("y los del servidor", "servidor     se desvía" in o and "mis errores: 1 (reales 1, 1 falsos, 1 sin ver)" in o, o)
    c, o = run("--rapida", "--partida", "fox:3"); check("una partida concreta, aunque sea corta", c == 0 and "fox:3" in o, o)
    c, o = run("--rapida", "--partida", "no"); check("partida que no existe", c == 1 and "No encuentro" in o, o)
    ini(extra=f"modelos_prueba = {modelo}"); c, o = run("--rapida"); check("compara varios modelos", o.count("visitas/s ·") == 2, o)

    srv["modo"] = "clave"; ini(); c, o = run("--rapida"); check("sin clave: lo explica", c == 1 and "pide la clave" in o, o)
    ini("s3"); c, o = run("--rapida"); check("con clave", c == 0, o)
    modo("muere"); c, o = run("--rapida"); check("KataGo no arranca: enseña lo que dijo", c == 1 and "No OpenCL devices" in o, o)
    modo("error"); c, o = run("--rapida"); check("KataGo rechaza la partida", c == 1 and "komi raro" in o, o)
    ini("s3", exe_=os.path.join(d, "nada.exe")); c, o = run("--rapida"); check("ruta mala", c == 1 and "No existe" in o, o)
    # ── pasada de verdad ──
    srv["modo"] = "ok"; modo("ok"); ini(); ma.time.sleep = lambda s: None; ma.REGISTRO = os.path.join(d, "r.log")
    ai = ma.ai_engines
    c, o = run(); check("servidor sin la parte nueva: lo dice", c == 1 and "desplegarlo" in o, o)
    pos = ai.AiService._position(ai.sgf_to_position(larga))
    P = lambda i, **k: dict({"id": i, "label": i, "key": "k" + i, "pos": dict(pos, moves=pos["moves"][:12 + len(i)])}, **k)  # noqa: E731
    srv["pend"] = {"model": ai.PC_MODEL, "visits": ai.PC_VISITS, "games": [P("a"), P("bb"), P("ccc")], "skipped": 0}
    subidas = lambda: [v[2] for v in srv["vistas"] if v[0] == "/ai/pc/result"]  # noqa: E731
    srv["vistas"].clear(); c, o = run(); u = subidas()
    check("sube cada partida en orden, con su clave, modelo y visitas", c == 0 and [(x["id"], x["key"], x["model"], x["visits"], x["engine"]) for x in u] == [(i, "k" + i, ai.PC_MODEL, 500, "KataGo v1.19.0 · NVIDIA GeForce RTX 5060 Ti") for i in ("a", "bb", "ccc")], (o, [x["engine"] for x in u]))
    check("el formato es el que exige el servidor", all(ai.pc_turns_ok(x["turns"], len(g["pos"]["moves"])) for x, g in zip(u, srv["pend"]["games"])) and len(u) == 3)
    check("las posiciones llegan desordenadas y se guardan en orden", [t["l"] for t in u[0]["turns"]] == [0] * 11 + [10] * 3, u[0]["turns"][:2])
    check("candidatas desde el lado de quien juega", u[0]["turns"][11]["c"][0] == ["Q16", 5, 0.25, 10, 0.4, "Q16 pass"] and u[0]["turns"][12]["c"][0][2:4] == [0.75, -10], u[0]["turns"][11:13])
    srv["vistas"].clear(); c, o = run("--max", "1"); check("--max 1: solo la más reciente, y dice cuántas quedan", [x["id"] for x in subidas()] == ["a"] and "Quedan 2" in o, o)
    with open(ma.INI, "a") as f: f.write("max_partidas = 2\n")
    srv["vistas"].clear(); c, o = run(); check("max_partidas del .ini", len(subidas()) == 2, o); ini()
    srv["res"] = [409, 404, 200]; c, o = run(); check("partida cambiada o borrada: la salta y sigue", c == 1 and o.count("La salto") == 2 and "Hecho: 1 de 3" in o, o)
    srv["res"] = [500, 502, 200]; c, o = run(); check("fallo pasajero del servidor: reintenta", c == 0 and o.count("Lo reintento") == 2, o)
    srv["res"] = [500, 500, 500]; srv["vistas"].clear(); c, o = run(); check("si no se recupera, para y lo explica", c == 1 and "motivo" in o and len(subidas()) == 3, o); srv["res"] = []
    modo("error"); srv["vistas"].clear(); c, o = run(); check("KataGo no acepta las partidas: las salta", c == 1 and not subidas() and o.count("La salto") == 3, o)
    modo("muere"); c, o = run(); check("KataGo muere: para", c == 1 and "se ha cerrado" in o and "Hecho" not in o, o); modo("ok")
    c, o = run("--auto"); check("--auto: queda el registro", c == 0 and "Hecho: 3 de 3" in open(ma.REGISTRO, encoding="utf-8").read(), o)
    av = srv["avisos"][-2:]; check("TC: avisa al servidor al empezar y al acabar", [x["phase"] for x in av] == ["start", "end"] and av[1]["task"] == "analisis" and av[1]["level"] == "ok" and av[1]["summary"] == "3 partidas", av)
    import socket
    with socket.socket() as otro:
        otro.bind(("127.0.0.1", ma.PUERTO_UNICO)); c, o = run(); check("no hay dos a la vez", c == 1 and "otro análisis en marcha" in o, o)
    # ── primero, las partidas nuevas de Fox ──
    baja, rutas = dict(quieto, running=True), lambda: [(v[0], v[2] is not None) for v in srv["vistas"][:4]]
    srv["fox"] = [baja, baja, dict(quieto, new=1)]; srv["vistas"].clear(); c, o = run()
    check("Fox: pide la bajada, espera a que acabe y luego pregunta qué falta", c == 0 and rutas() == [("/fox/import", True), ("/fox/import", False), ("/fox/import", False), ("/ai/pc/pending", False)] and "  1 nueva\n" in o, (o, rutas()))
    srv["fox"] = [baja, dict(quieto, new=2)]; c, o = run(); check("Fox: varias nuevas", "  2 nuevas\n" in o and "⚠" not in o, o)
    c, o = run(); check("Fox: ninguna nueva", c == 0 and "  ninguna nueva\n" in o, o)
    srv["fox"] = [baja, dict(quieto, error="Fox no responde")]; c, o = run(); check("Fox falla: avisa y analiza lo que hay", c == 0 and "⚠ Fox: Fox no responde" in o and "ninguna nueva" not in o and "Hecho: 3 de 3" in o, o)
    srv["fox"] = [baja, dict(quieto, new=1, error="cortado")]; c, o = run(); check("Fox se corta a medias: dice las dos cosas", c == 0 and "  1 nueva\n" in o and "⚠ Fox: cortado" in o, o)
    srv["fox"] = [400]; c, o = run(); check("sin UID de Fox: avisa y sigue", c == 0 and "falta el UID" in o and "Hecho: 3 de 3" in o, o)
    srv["vistas"].clear(); run("--rapida"); check("las pruebas no bajan nada de Fox", srv["vistas"] and "/fox/import" not in [v[0] for v in srv["vistas"]], srv["vistas"])
    srv["pend"]["visits"] = 900; c, o = run(); check("servidor más nuevo que el repo: git pull", c == 1 and "git pull" in o, o); srv["pend"]["visits"] = 500
    otro = os.path.join(d, "otro.bin.gz"); open(otro, "w").close(); t = open(ma.INI, encoding="utf-8-sig").read().replace(modelo, otro); open(ma.INI, "w").write(t)
    srv["vistas"].clear(); c, o = run(); check("con otro modelo no empieza", c == 1 and "El modelo tiene que ser" in o and not srv["vistas"], o); ini()
    srv["pend"]["games"] = []; c, o = run(); check("nada pendiente", c == 0 and "No hay partidas pendientes" in o, o)
    # ── qué KataGo elige ──
    kh = os.path.join(d, "home"); os.makedirs(os.path.join(kh, ".katrain")); viejo = {k: os.environ.get(k) for k in ("HOME", "USERPROFILE")}; os.environ.update(HOME=kh, USERPROFILE=kh)
    for f in ("1.13.0-eigen", "1.13.0-eigenavx2", "1.13.0-opencl", "1.16.0-eigen", "1.16.0-eigenavx2", "1.16.0-opencl-windows-x64+bs50", "1.16.0-opencl", "1.9.0-opencl"):
        open(os.path.join(kh, ".katrain", f"katago-v{f}.exe"), "w").close()
    check("de las de KaTrain, la de tarjeta gráfica más nueva", os.path.basename(ma.buscar_katago()[0]) == "katago-v1.16.0-opencl.exe", ma.buscar_katago())
    for k, v in viejo.items():
        os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)
    h.shutdown(); ini("s3"); h.server_close(); c, o = run("--rapida"); check("sin conexión", c == 1 and "No hay conexión" in o, o)
    print(f"\n{'FALLOS: ' + str(len(fails)) if fails else 'RESULTADO MEJORAR: TODO OK'}")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
