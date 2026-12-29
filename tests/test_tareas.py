#!/usr/bin/env python3
"""TC: control de las tareas automáticas: server/tasks_api.py, tools/informe.py, la pasada del PC (kifumaster/diario.py) con el
servidor de verdad y, si hay Chrome, el cuadro de ⚙.  python tests/test_tareas.py [carpeta de capturas]"""
import datetime, functools, http.server, json, os, shutil, socket, sqlite3, subprocess, sys, tempfile, threading, time, urllib.error, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
N, FAILS, PORT = 0, [], 3496
TMP = tempfile.mkdtemp(prefix="tc_")
SHOTS = sys.argv[1] if len(sys.argv) > 1 else None


def check(name, cond, extra=""):
    global N
    N += 1
    print(("PASS " if cond else "FAIL ") + name + (f"  {str(extra)[:900]}" if extra != "" and not cond else ""))
    if not cond:
        FAILS.append(name)


# ══ 1. Las reglas, con el reloj en la mano ══
os.environ.update(TSUMEVAULT_TASKS=os.path.join(TMP, "t.json"), TSUMEVAULT_HEALTH_LOG=os.path.join(TMP, "h.log"), TSUMEVAULT_HEALTH_STAMP=os.path.join(TMP, "h.stamp"))
sys.path[:0] = [os.path.join(ROOT, "server"), os.path.join(ROOT, "tools")]
import tasks_api as T  # noqa: E402
T0 = datetime.datetime(2026, 12, 22, 21, 0, tzinfo=datetime.timezone.utc)
h = lambda n: T0 + datetime.timedelta(hours=n)  # noqa: E731
row = lambda tid, now: next((r for r in T.pc_rows(now) if r["id"] == tid), None)  # noqa: E731
end = lambda task="videos", pc="casa", now=T0, **k: T.report({"task": task, "pc": pc, "phase": "end", "level": "ok", "summary": "s", **k}, now)  # noqa: E731
r = row("videos", T0); check("nunca ejecutada: gris y, recién estrenado, sin aviso", r["state"] == "never" and not r["alert"], r)
check("nunca ejecutada a los 4 días: avisa", row("videos", h(96))["alert"])
T.report({"task": "videos", "pc": "casa", "phase": "start"}, T0); r = row("videos", h(1))
check("en marcha", r["running"] and not r["alert"] and r["pc"] == "casa", r)
r = row("videos", h(6)); check("a las 5 h sin acabar: se quedó a medias", r["state"] == "warn" and r["alert"] and "a medias" in r["summary"], r)
end(summary="20 vídeos", now=h(1)); r = row("videos", h(2)); check("acabó bien", (r["state"], r["alert"], r["running"], r["summary"], r["at"]) == ("ok", False, False, "20 vídeos", "2026-12-22T22:00:00Z"), r)
check("dos días apagado no molesta; más de tres, sí", not row("videos", h(1 + 60))["alert"] and "4 días" in row("videos", h(1 + 97))["summary"])
end(level="bad", summary="YouTube pide parar", detail="línea 1\nlínea 2", now=h(3)); r = row("videos", h(4)); check("falló: rojo con motivo y detalle", r["state"] == "bad" and r["alert"] and r["detail"] == "línea 1\nlínea 2", r)
T.report({"task": "videos", "pc": "casa", "phase": "start"}, h(5)); r = row("videos", h(5.5)); check("fallo anterior mientras corre otra: en marcha, y sigue avisando", r["running"] and r["alert"], r)
end(now=h(6), behind=3); r = row("videos", h(7)); check("código atrasado", r["state"] == "warn" and "git pull" in r["summary"], r)
end("diario", "portatil", h(1)); end("diario", "casa", h(2)); r = row("diario", h(3)); check("kifubara en dos ordenadores: avisa", r["alert"] and "dos ordenadores (casa y portatil)" in r["summary"], r)
check("el análisis en dos ordenadores no importa", (end("analisis", "a", h(1)), end("analisis", "b", h(2)), not row("analisis", h(3))["alert"])[-1])
check("pasado el plazo del otro, ya no avisa", not (end("diario", "casa", h(80)), row("diario", h(81)))[1]["alert"])
T.hide({"task": "copias"}); check("quitar de la lista", row("copias", T0) is None); end("copias"); check("si vuelve a avisar, vuelve a salir", row("copias", T0)["state"] == "ok")
for bad in ({"task": "x", "pc": "c", "phase": "end", "level": "ok"}, {"task": "videos", "pc": "", "phase": "start"}, {"task": "videos", "pc": "c", "phase": "end", "level": "raro"}):
    try:
        T.report(bad); check(f"rechaza {bad}", False)
    except ValueError:
        check(f"rechaza {bad}", True)
open(os.environ["TSUMEVAULT_TASKS"], "w").write("{roto"); check("fichero dañado: empieza de cero, no falla", row("videos", T0)["state"] == "never")
# servidor
BK, VDB = os.path.join(TMP, "bk"), os.path.join(TMP, "videos.db"); os.makedirs(os.path.join(BK, "daily"))


def bk(name, t):
    p = os.path.join(BK, "daily", name); open(p, "w").close(); os.utime(p, (t.timestamp(),) * 2)


srow = lambda tid, now, **k: next((x for x in T.server_rows(now, backup_dir=BK, videos_db=VDB, **k) if x["id"] == tid), None)  # noqa: E731
r = srow("backup", T0); check("sin copias: rojo", r["state"] == "bad" and r["alert"], r)
bk("tsumeVault_2026-12-22.db.gz", h(-18)); r = srow("backup", T0); check("copia de hoy: verde", r["state"] == "ok" and not r["alert"], r)
open(VDB, "w").close(); check("biblioteca recién estrenada sin copia: aún no avisa", not srow("backup", T0)["alert"])
json.dump({"tasks": {}, "since": T.iso(h(-100))}, open(os.environ["TSUMEVAULT_TASKS"], "w")); check("biblioteca sin copia pasados los días: rojo", srow("backup", T0)["state"] == "bad")
bk("videos_2026-12-22.db.gz", h(-18)); check("con las dos", srow("backup", T0)["summary"] == "problemas, repasos y vídeos")
r = srow("backup", h(60)); check("copia vieja: avisa con los días", r["state"] == "warn" and "3 días" in r["summary"], r)
r = srow("vigilante", T0); check("vigilante que no pasa: avisa", r["alert"], r)
open(os.environ["TSUMEVAULT_HEALTH_STAMP"], "w").close(); os.utime(os.environ["TSUMEVAULT_HEALTH_STAMP"], (T0.timestamp(),) * 2)
check("vigilante al día", not srow("vigilante", h(0.1))["alert"] and srow("vigilante", h(0.1))["summary"] == "sin reinicios en 7 días")
open(os.environ["TSUMEVAULT_HEALTH_LOG"], "w").write("2026-12-01 10:00:00 - tsumevault no responde, reiniciando\n2026-12-22 20:00:00 - tsumevault no responde, reiniciando\n")
r = srow("vigilante", h(0.1)); check("un reinicio suelto: se cuenta sin avisar", r["summary"] == "1 reinicio en 7 días" and not r["alert"], r)
open(os.environ["TSUMEVAULT_HEALTH_LOG"], "a").write("2026-12-22 20:30:00 - tsumevault no responde, reiniciando\n"); check("dos el mismo día: avisa", srow("vigilante", h(0.1))["alert"])
r = srow("fox", T0, fox={"last_ok_at": "2026-12-22T04:30:00Z", "last_error": "Fox no responde", "last_new": 0}); check("Fox con error: rojo y motivo", r["state"] == "bad" and r["summary"] == "Fox no responde", r)
check("sin usuario de Fox ni canales: sin línea", srow("fox", T0) is None and srow("canales", T0, videos={"channels": 0}) is None)
r = srow("archivo", T0, archivo={"pasada": {"fin": "2026-12-22T06:39:00+01:00", "ok": False, "fallos": ["gte_leer"]}}); check("archivo con fallo: dice el paso", r["state"] == "bad" and "gte_leer" in r["summary"], r)
r = srow("archivo", T0, archivo={"pasada": None}); check("archivo sin pasada: avisa", r["state"] == "never" and r["alert"], r)
for k in ("TSUMEVAULT_TASKS", "TSUMEVAULT_HEALTH_LOG", "TSUMEVAULT_HEALTH_STAMP"):
    del os.environ[k]

# ══ 2. Servidor de verdad y avisos de verdad ══
RUN = os.path.join(TMP, "server"); os.makedirs(RUN)
for f in os.listdir(os.path.join(ROOT, "server")):
    if f.endswith((".py", ".json")):
        shutil.copy(os.path.join(ROOT, "server", f), RUN)
sqlite3.connect(os.path.join(RUN, "tsumeVault.db")).executescript(open(os.path.join(ROOT, "server", "db_schema.sql"), encoding="utf-8", errors="replace").read().replace("CREATE TABLE sqlite_sequence(name,seq);", ""))
os.makedirs(os.path.join(TMP, "web")); os.symlink(ROOT, os.path.join(TMP, "web", "tsumevault"))


class Web(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


web = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Web, directory=os.path.join(TMP, "web")))
threading.Thread(target=web.serve_forever, daemon=True).start()
ORIGIN, API = f"http://127.0.0.1:{web.server_port}", f"http://127.0.0.1:{PORT}"
start = lambda: subprocess.Popen([sys.executable, "tsumevault_server.py", str(PORT)], cwd=RUN, stdout=subprocess.DEVNULL, stderr=open(os.path.join(TMP, "log"), "w"),  # noqa: E731
                                 env={**os.environ, "TSUMEVAULT_TOKEN": "tok", "TSUMEVAULT_ORIGINS": ORIGIN, "TSUMEVAULT_FOX_DAILY": "off", "TSUMEVAULT_VIDEOS_DAILY": "off"})


def api(path, body=None, tok="tok"):
    try:
        with urllib.request.urlopen(urllib.request.Request(API + path, None if body is None else json.dumps(body).encode(), {"X-Auth-Token": tok}), timeout=10) as x:
            return x.status, json.load(x)
    except urllib.error.HTTPError as e:
        return e.code, None


tareas = lambda: {t["id"]: t for t in api("/server/status")[1]["tareas"]}  # noqa: E731
INI = os.path.join(TMP, "m.ini"); open(INI, "w", encoding="utf-8-sig").write(f"[servidor]\nurl = {API}\nclave = tok\n[pc]\nnombre = PC de casa\n")
os.environ.update(TAREAS_INI=INI, TAREAS_ESPERA="20", TAREAS_URL=API)
import informe  # noqa: E402
informe.atrasado = lambda: 0
srv = None
try:
    threading.Timer(2, lambda: globals().update(srv=start())).start()
    t = time.time()
    with informe.Informe("videos", auto=True) as i:
        en = tareas()["videos"]
        i.bien("3 vídeos")
    check("automática: espera a que haya conexión y entonces empieza", time.time() - t > 1.5 and en["running"], en)
    t = tareas()["videos"]; check("el resultado llega, con el nombre del .ini", (t["state"], t["pc"], t["summary"], t["running"]) == ("ok", "PC de casa", "3 vídeos", False), t)
    try:
        with informe.Informe("videos"):
            raise RuntimeError("se ha roto\nmás")
    except RuntimeError:
        pass
    t = tareas()["videos"]; check("una excepción sale como fallo, con la traza en el detalle, y no se traga", t["state"] == "bad" and t["summary"] == "se ha roto" and "Traceback" in t["detail"], t)
    try:
        with informe.Informe("videos"):
            raise KeyboardInterrupt
    except KeyboardInterrupt:
        pass
    check("Ctrl+C: cortada a mano", tareas()["videos"]["summary"] == "cortada a mano")
    with informe.Informe("videos") as i:
        i.calla()
    check("si ya había otra en marcha, no pisa su resultado", tareas()["videos"]["running"] and tareas()["videos"]["summary"] == "cortada a mano")
    check("sin clave: 401", api("/tasks/report", {"task": "videos", "pc": "x", "phase": "start"}, "no")[0] == 401)
    check("aviso no válido: 400", api("/tasks/report", {"task": "nada", "pc": "x", "phase": "start"})[0] == 400)
    with informe.Informe("videos", clave="mala") as i:
        i.bien("x")
    check("con la clave mal, la tarea acaba igual", True)

    # la pasada del PC, con pasos de mentira
    DATA = os.path.join(TMP, "data"); os.makedirs(DATA); os.environ["KIFU_DATA"] = DATA
    sys.path.insert(0, os.path.join(ROOT, "kifumaster"))
    import diario
    diario._before = lambda n, log: None

    def pasos(kb):
        def bajar(log):
            log("SGF: 10 en el servidor, 7 en el PC; 3 por bajar, 0 por mover aquí\nCopias de seguridad: 90 en el servidor, 4 nuevas")

        def kifubara(log):
            log("Guardados 12 SGF. Quedan 88 en los kifubara.txt." if kb else "Parado: no se pudo pedir la partida: red\n\nGuardados 0 SGF. Quedan 100 en los kifubara.txt.")
            return 0 if kb else 1
        return lambda upload=True: [("bajar", bajar, True, False), ("kifubara_bajar", kifubara, False, True)]
    diario.steps_pc = pasos(True); c = diario.main([]); t = tareas()["diario"]
    check("diario bien: copias, partidas y kifubara", c == 0 and t["state"] == "ok" and t["summary"] == "4 copias nuevas, 3 partidas del servidor, kifubara 12 (quedan 88)", (c, t))
    diario.steps_pc = pasos(False); c = diario.main([]); t = tareas()["diario"]
    check("kifubara se para: rojo, con el motivo", c == 1 and t["state"] == "bad" and t["summary"] == "falló: kifubara_bajar" and "no se pudo pedir" in t["detail"] and "4 copias" in t["detail"], (c, t))
    def en_pausa(log):
        log("Parado: kifubara respondió 429 (demasiadas peticiones): sigue mañana. Dice: x\n\nGuardados 5 SGF. Quedan 48 en los kifubara.txt.")
        return diario.PAUSA
    diario.steps_pc = lambda upload=True: pasos(True)()[:1] + [("kifubara_bajar", en_pausa, False, True)]; c = diario.main([]); t = tareas()["diario"]
    check("kifubara pide parar: amarillo, no rojo, y la pasada cuenta como buena", c == 0 and t["state"] == "warn" and t["summary"] == "kifubara pidió parar, sigue mañana" and "Dice: x" in t["detail"] and "kifubara 5 (quedan 48)" in t["detail"], (c, t))
    diario.steps_pc = pasos(False); diario.main([])
    diario.steps_bajar = lambda: pasos(True)()[:1]; c = diario.main(["--solo-bajar", "--auto"]); t = tareas()["copias"]
    check("el ordenador de apoyo: otra tarea, solo bajar", c == 0 and t["state"] == "ok" and t["summary"] == "4 copias nuevas, 3 partidas del servidor", (c, t))
    def con_libros(linea):
        diario.steps_bajar = lambda: pasos(True)()[:1] + [("biblioteca", lambda log: log(linea), False, False)]
        diario.main(["--solo-bajar", "--auto"]); return tareas()["copias"]
    t = con_libros("Biblioteca: hay cambios sin subir en 1 libro (Tesuji)")
    check("biblioteca con cambios sin subir: amarillo", t["state"] == "warn" and "sin subir" in t["summary"] and "4 copias" in t["detail"], t)
    t = con_libros("Biblioteca: bajada la versión 7")
    check("biblioteca bajada: verde y en el resumen", t["state"] == "ok" and t["summary"].endswith("biblioteca al día"), t)
    t = con_libros("Biblioteca: al día (versión 7)")
    check("biblioteca al día: no dice nada", t["state"] == "ok" and "iblioteca" not in t["summary"], t)
    check("el candado se suelta", not os.path.exists(os.path.join(DATA, "diario.lock")))
    diario.steps_servidor = lambda solo=False: pasos(True)()[:1]; antes = tareas()["diario"]["at"]; diario.main(["--servidor"]); check("la pasada del servidor no avisa como si fuera un PC", tareas()["diario"]["at"] == antes and os.path.exists(os.path.join(DATA, "estado_diario.json")))

    # git: cuántos cambios faltan
    G = os.path.join(TMP, "g"); git = lambda d, *a: subprocess.run(["git", "-C", d, "-c", "user.name=x", "-c", "user.email=x@x", *a], check=True, capture_output=True)  # noqa: E731
    os.makedirs(G + "/o/tools"); git(G + "/o", "init", "-q", "-b", "main"); open(G + "/o/tools/a.py", "w").close(); git(G + "/o", "add", "."); git(G + "/o", "commit", "-qm", "1")
    subprocess.run(["git", "clone", "-q", G + "/o", G + "/c"], check=True)
    open(G + "/o/index.html", "w").close(); git(G + "/o", "add", "."); git(G + "/o", "commit", "-qm", "solo la app")
    import importlib; importlib.reload(informe); informe.ROOT = G + "/c"
    a = informe.atrasado(); open(G + "/o/x.bat", "w").close(); git(G + "/o", "add", "."); git(G + "/o", "commit", "-qm", "un bat"); b = informe.atrasado()
    informe.ROOT = TMP; check("código atrasado: solo cuentan los cambios que afectan a las tareas; sin git, no se sabe", (a, b, informe.atrasado()) == (0, 1, None), (a, b))

    # ══ 3. ⚙ en Chrome ══
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        sync_playwright = None
    if not sync_playwright:
        print("(sin playwright: el cuadro no se prueba)")
    else:
        with sync_playwright() as pw:
            br = pw.chromium.launch(channel="chrome")
            for mobile in (False, True):
                c = br.new_context(viewport={"width": 390, "height": 800} if mobile else {"width": 1280, "height": 900}, has_touch=mobile, is_mobile=mobile, service_workers="block")
                c.add_init_script(f"localStorage.setItem('sync_server_url', '{API}'); localStorage.setItem('sync_token', 'tok'); localStorage.setItem('srv_status_open', '1');")
                c.route("https://fonts.googleapis.com/**", lambda r: r.abort())
                dist = os.path.join(HERE, "node_modules", "sql.js", "dist")          # sin internet: el sql.js de las pruebas
                c.route("https://cdnjs.cloudflare.com/ajax/libs/sql.js/**", lambda r: r.fulfill(path=os.path.join(dist, r.request.url.rsplit("/", 1)[1])) if os.path.isdir(dist) else r.continue_())
                p = c.new_page(); errs = []; p.on("pageerror", lambda e: errs.append(str(e)))
                p.goto(ORIGIN + "/tsumevault/tsumevault.html"); w = "móvil" if mobile else "PC"
                p.wait_for_function("document.getElementById('tasks-dot').style.display === 'block'", timeout=20000)   # sola, al abrir la app
                check(f"{w}: punto sobre ⚙ con los motivos", "kifubara_bajar" in p.get_attribute("#tasks-dot", "title"))
                p.evaluate("openConfig()"); p.wait_for_selector("#cfg-tasks details"); txt = p.inner_text("#cfg-tasks")
                check(f"{w}: una línea por tarea", p.locator("#cfg-tasks details").count() == 6 and "🔴 Copias y kifubara · PC de casa · hoy" in txt and "falló: kifubara_bajar" in txt, txt)
                p.click("#cfg-tasks details:has-text('kifubara') summary"); check(f"{w}: al tocarla, el motivo", "no se pudo pedir la partida" in p.inner_text("#cfg-tasks"))
                check(f"{w}: no se sale de la ventana", p.evaluate("(() => { const b = document.getElementById('cfg-srv-status'); return b.scrollWidth <= b.clientWidth + 1; })()"))
                if SHOTS:
                    os.makedirs(SHOTS, exist_ok=True); p.locator("#cfg-tasks").scroll_into_view_if_needed(); p.wait_for_timeout(300); p.screenshot(path=os.path.join(SHOTS, w + ".png"))
                if mobile:
                    p.click("#cfg-tasks details:has-text('Análisis') summary"); p.click("#cfg-tasks details:has-text('Análisis') button")
                    p.wait_for_function("document.querySelectorAll('#cfg-tasks details').length === 5", timeout=8000); check("quitar una tarea de la lista", "analisis" not in tareas())
                check(f"{w}: sin errores en la página", not [e for e in errs if "google" not in e.lower()], errs)
                c.close()
            br.close()
finally:
    if srv:
        srv.kill()
    shutil.rmtree(TMP, ignore_errors=True)
print(f"\nRESULTADO TAREAS: {N - len(FAILS)}/{N} PASS" + ("" if not FAILS else f"  FALLOS: {FAILS}"))
sys.exit(1 if FAILS else 0)
