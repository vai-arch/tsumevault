#!/usr/bin/env python3
"""JD: josekis del día con el servidor de verdad y la app en Chrome (móvil y PC), con los josekis del repo.
    python tests/test_joseki_daily.py [carpeta para capturas]        (sql.js en tests/node_modules; playwright y Chrome)"""
import http.server, json, os, shutil, sqlite3, subprocess, sys, tempfile, threading, time, urllib.error, urllib.request
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE); SERVER = os.path.join(ROOT, "server")
SHOTS = sys.argv[1] if len(sys.argv) > 1 else None
N, FAILS = 0, []


def check(name, cond, extra=""):
    global N
    N += 1
    print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"  {str(extra)[:600]}"))
    if not cond:
        FAILS.append(name)


TMP = tempfile.mkdtemp(prefix="jd_"); SRV = os.path.join(TMP, "srv"); os.makedirs(SRV)
for f in os.listdir(SERVER):
    if f.endswith((".py", ".json")): shutil.copy(os.path.join(SERVER, f), SRV)
DB = os.path.join(SRV, "tsumeVault.db"); con = sqlite3.connect(DB)
con.executescript(open(os.path.join(SERVER, "db_schema.sql"), encoding="utf-8", errors="replace").read().replace("CREATE TABLE sqlite_sequence(name,seq);", "")); con.close()


class H(http.server.SimpleHTTPRequestHandler):
    def translate_path(self, p): return super().translate_path(p[len("/tsumevault"):] if p.startswith("/tsumevault") else p)
    def log_message(self, *a): pass


web = http.server.ThreadingHTTPServer(("127.0.0.1", 0), lambda *a: H(*a, directory=ROOT)); threading.Thread(target=web.serve_forever, daemon=True).start()
ORIGIN, PORT = f"http://127.0.0.1:{web.server_port}", 3489; API = f"http://127.0.0.1:{PORT}"
ENV = dict(os.environ, TSUMEVAULT_TOKEN="tok", TSUMEVAULT_ORIGINS=ORIGIN, TSUMEVAULT_FOX_DAILY="off", KATAGO_BIN="/no", TSUMEVAULT_ARCHIVE_DIR=os.path.join(TMP, "a"))


def api(path, body=None, tok="tok"):
    try:
        with urllib.request.urlopen(urllib.request.Request(API + path, None if body is None else json.dumps(body).encode(), {"X-Auth-Token": tok}), timeout=20) as x: return x.status, json.load(x)
    except urllib.error.HTTPError as e: return e.code, None


def sql(q, *a):
    c = sqlite3.connect(DB, timeout=10); r = c.execute(q, a).fetchall(); c.commit(); c.close(); return r


def start():
    p = subprocess.Popen([sys.executable, "tsumevault_server.py", str(PORT)], cwd=SRV, env=ENV, stdout=open(os.path.join(TMP, "o.log"), "a"), stderr=subprocess.STDOUT)
    for _ in range(100):
        try: api("/sync/static_version"); break
        except Exception: time.sleep(0.1)
    return p


def until(fn, s=15):
    t = time.time()
    while time.time() - t < s:
        if fn(): return True
        time.sleep(0.2)
    return False


srv = start()
try:
    check("BD nueva: v15 con joseki_log", sql("PRAGMA user_version")[0][0] == 15 and sql("SELECT COUNT(*) FROM joseki_log")[0][0] == 0)
    srv.terminate(); srv.wait(timeout=8); sql("DROP TABLE joseki_log"); sql("INSERT INTO count_log VALUES ('c1','2026-12-28T00:00:00Z','2026-12-28','level',NULL,2,NULL,'x')"); sql("PRAGMA user_version = 14")
    srv = start(); check("v14 → v15: crea la tabla y no toca lo demás", sql("PRAGMA user_version")[0][0] == 15 and sql("SELECT COUNT(*) FROM joseki_log")[0][0] == 0 and sql("SELECT uuid FROM count_log") == [("c1",)]); sql("DELETE FROM count_log")
    row = {"uuid": "u1", "at": "2026-12-28T10:00:00.000Z", "day": "2026-12-28", "kind": "try", "branch": "Bpd Wnc", "data": json.dumps({"ok": True})}
    push = lambda *r: api("/sync/joseki_log/push", {"log": list(r)}); log = lambda: api("/sync/joseki_log/pull")[1]["log"]
    check("guardar y bajar", push(row)[1]["applied"] == 1 and log()[0]["branch"] == "Bpd Wnc")
    check("solo se añade: repetirla no la cambia", push(dict(row, branch="otra"))[1]["applied"] == 0 and log()[0]["branch"] == "Bpd Wnc")
    pd = dict(row, uuid="p1", kind="perday", branch=None, data='{"n": 5}'); check("cambio del número al día", push(pd)[1]["applied"] == 1)
    bad = [dict(row, uuid="x", **k) for k in ({"kind": "otro"}, {"branch": None}, {"branch": ""}, {"data": None}, {"data": "[1]"}, {"data": "{"}, {"data": '{"ok": 1}'}, {"day": "ayer"}, {"at": None})] + [dict(pd, uuid="x", **k) for k in ({"data": '{"n": 100}'}, {"data": '{"n": true}'}, {"data": '{"n": -1}'}, {"branch": "a"})]
    check("filas no válidas → 400 y no se guarda nada", all(push(dict(row, uuid="bien"), r)[0] == 400 for r in bad) and len(log()) == 2)
    check("sin clave → 401", api("/sync/joseki_log/pull", tok="no")[0] == 401 and api("/sync/joseki_log/push", {"log": []}, "no")[0] == 401)
    sql("DELETE FROM joseki_log")
    try: from playwright.sync_api import sync_playwright
    except ImportError: print("SALTADO: falta playwright"); raise SystemExit(1 if FAILS else 0)
    dist = os.path.join(HERE, "node_modules", "sql.js", "dist")
    # toca en el tablero la jugada que va (other = por el otro lado; k = cuántas más adelante)
    TAP = """(o) => { const pr = jsPr, i = pr.idx + (o.k || 0), n = pr.stack[i]; if (n.m === 'pass') { document.getElementById('js-pr-pass').click(); return 'pass'; }
        const tp = jsPrSym(), p = jsXy(jsXform(n.m, o.other ? jsMirrorSym(tp, pr.stack) : tp)); window._boardClickHandler(p.x, p.y); return n.m; }"""
    with sync_playwright() as pw:
        br = pw.chromium.launch(channel="chrome")

        def device(mobile):
            c = br.new_context(viewport={"width": 390, "height": 780} if mobile else {"width": 1280, "height": 860}, has_touch=mobile, is_mobile=mobile, service_workers="block")
            c.add_init_script(f"localStorage.setItem('sync_server_url', '{API}'); localStorage.setItem('sync_token', 'tok');")
            c.route("https://**", lambda r: r.abort())
            c.route("https://cdnjs.cloudflare.com/ajax/libs/sql.js/**", lambda r: r.fulfill(path=os.path.join(dist, r.request.url.rsplit("/", 1)[1])))
            p = c.new_page(); errs = []; p.on("pageerror", lambda e: errs.append(str(e))); p.on("dialog", lambda d: (errs.append("aviso: " + d.message), d.accept()))
            p.goto(ORIGIN + "/tsumevault/tsumevault.html")
            p.wait_for_function("(() => { try { return !!dbQueryOne('SELECT 1 AS x', []); } catch (e) { return false; } })()", timeout=40000); p.wait_for_timeout(600)
            p.evaluate("dbExec(\"INSERT OR IGNORE INTO sm2_state (source,problem_id,due_date,updated_at) VALUES ('joseki','a1','2099-01-01','2026-01-01T00:00:00Z')\", [])")
            return c, p, errs
        for w, mobile in (("móvil", True), ("PC", False)):
            sql("DELETE FROM joseki_log"); c, p, errs = device(mobile)
            shot = lambda n: SHOTS and (os.makedirs(SHOTS, exist_ok=True), p.wait_for_timeout(250), p.screenshot(path=os.path.join(SHOTS, f"{w}-{n}.png")))
            panel = lambda: (p.evaluate("if (typeof switchToPanel === 'function') switchToPanel()"), p.click('.tab[data-tab="review"]'))
            row = lambda: p.inner_text("#jd-count"); st = lambda: p.evaluate("({ id: jdSt && jdSt.id, idx: jsPr && jsPr.idx, done: jsPr && jsPr.done, miss: jsPr && jsPr.miss, flip: jsPr && jsPr.flip, n: jsPr && jsPr.stack.length, mode: jsMode, sym: jsSym })")
            cnt = lambda: p.inner_text("#js-pr-count"); hint = lambda: p.evaluate("document.getElementById('board-hint').textContent")
            def play(other=False):   # completa la rama: la primera jugada que se sale de la diagonal, por el otro lado si other
                for _ in range(60):
                    if st()["done"]: return
                    p.evaluate(TAP, {"other": other and not st()["flip"] and p.evaluate("jsSymmetricUntil(jsPr.stack, jsPr.idx)")})
            panel(); shot("1-review"); check(f"{w}: 3 pendientes, en su fila y sin desbordar", row() == "3 pending" and p.evaluate("(() => { const b = document.getElementById('rv-global-pending'); return b.scrollWidth <= b.clientWidth + 1; })()"), row())
            # estado previo del visor de la pestaña
            p.evaluate("(async () => { const m = await (await fetch('joseki/manifest.json')).json(); await jsOpenFile(m.files[0]); jsStack = [jsData.root.ch[0]]; jsSym = 5; })()"); p.wait_for_timeout(400); panel()
            p.evaluate("jsPrMode = 'W'")   # el color elegido en la pestaña no influye
            p.click("#jd-count"); p.wait_for_function("jsPr && jsPr.from === 'review' && wgoBoard"); a = st(); shot("2-foto")
            check(f"{w}: abre la práctica con la foto, 1/3, sin selector de color ni ▶", a["mode"] == "practice" and cnt() == "1/3" and not p.is_visible("#js-pr-mode") and not p.is_visible("#js-pr-next") and p.is_visible("#js-pr-hint") and p.is_visible("#js-pr-exit"), (a, cnt()))
            check(f"{w}: se juegan los dos colores", p.evaluate("!jsPr.busy && jsPrMine('B') && jsPrMine('W')"))
            play(); shot("3-limpio"); check(f"{w}: por el lado de siempre, limpio", st()["done"] and not st()["miss"] and not st()["flip"] and "limpio" in hint(), (st(), hint()))
            check(f"{w}: anotado una vez y en el servidor", until(lambda: [json.loads(d) for d, in sql("SELECT data FROM joseki_log")] == [{"ok": True}]), sql("SELECT * FROM joseki_log"))
            p.click("#js-pr-repeat"); check(f"{w}: repetirla empieza de nuevo", st()["idx"] == 0 and not st()["done"]); play(); p.wait_for_timeout(300); check(f"{w}: y no se anota otra vez", p.evaluate("jdLog().length") == 1 and cnt() == "1/3")
            p.click("#js-pr-next"); b = st(); check(f"{w}: ▶ pasa a otra", b["id"] != a["id"] and b["idx"] == 0 and cnt() == "2/3", (a, b))
            # orientación al azar: las 8 salen, y por el otro lado funciona en todas
            ok = p.evaluate("""() => { const seen = new Set(), bad = []; const id = jdSt.id;
                for (let k = 0; k < 200; k++) { jdPut(); seen.add(jsSym); if (jdSt.id !== id) bad.push('otra'); }
                for (const b of jdSt.branches) for (let t = 0; t < 8; t++) { jsSym = t; jsPrSet(b.stack, 'view'); jsPrMode = 'BW'; jsMode = 'practice'; let first = !b.stack.some(n => n.ctx); const pick = first;
                    for (let k = 0; k < 60 && !jsPr.done; k++) { const n = jsPr.stack[jsPr.idx]; if (n.ctx) { jsPrRun(null); continue; } if (n.m === 'pass') { jsPrMove('pass', null); continue; }
                        const tp = jsPrSym(), other = first && jsXform(n.m, tp) !== jsXform(n.m, jsMirrorSym(tp, b.stack)); if (other) first = false;
                        const s = jsXform(n.m, other ? jsMirrorSym(tp, b.stack) : tp); jsPrMove(jsXformInv(s, tp), null); }
                    if (!jsPr.done || jsPr.miss || jsPr.flip !== pick) bad.push(b.id + ' @' + t); }
                jsPrMode = 'W'; jdPut(); jsShowBar(); jsRedraw(); return [seen.size, bad.slice(0, 5), jdSt.branches.length]; }""")
            check(f"{w}: 8 orientaciones, y todas las ramas se completan por el otro lado", ok[0] == 8 and not ok[1] and ok[2] > 20, ok)
            # por el otro lado; después, el lado queda fijado
            p.evaluate("for (let k = 0; k < 9 && jsSymmetricUntil(jsPr.stack, jsPr.idx); k++) (" + TAP + ")({ other: true })"); s = st(); check(f"{w}: empezar por el otro lado vale", s["flip"] and not s["miss"], s); shot("4-otro-lado")
            i = s["idx"]; can = p.evaluate("jsPr.stack[jsPr.idx] && jsPr.stack[jsPr.idx].m !== 'pass' && jsXform(jsPr.stack[jsPr.idx].m, jsPrSym()) !== jsXform(jsPr.stack[jsPr.idx].m, jsMirrorSym(jsPrSym(), jsPr.stack))")
            if can: p.evaluate(TAP, {"other": True}); check(f"{w}: pero luego hay que seguir por él: es fallo", st()["idx"] == i and st()["miss"], st())
            else: p.click("#js-pr-hint")
            i = st()["idx"]; vp = p.viewport_size; p.set_viewport_size({"width": vp["height"], "height": vp["width"]}); p.wait_for_timeout(300); p.set_viewport_size(vp); p.wait_for_timeout(300)
            check(f"{w}: girar el móvil no saca de la práctica", "jsPrMove" in p.evaluate("String(window._boardClickHandler)") and st()["idx"] == i)
            p.click("#js-pr-repeat"); check(f"{w}: empezar de nuevo no borra el fallo", st()["miss"] and st()["idx"] == 0 and not st()["flip"])
            play(); shot("5-fallos"); check(f"{w}: con fallos", "con fallos" in hint() and until(lambda: sorted(json.loads(d)["ok"] for d, in sql("SELECT data FROM joseki_log")) == [False, True]), hint())
            # aviso de tenuki en la barra
            tk = p.evaluate("jdSt.branches.map(b => { jsPrSet(b.stack, 'review'); jsPrUpdateControls(); const e = document.getElementById('js-pr-tenuki'); return [jsTenukis(b.stack).join(''), e.style.display === 'none' ? '' : e.textContent]; })")
            check(f"{w}: ⤳● / ⤳○ solo en las ramas con tenuki, con su color", all(b == {"": "", "B": "⤳●", "W": "⤳○"}[a] for a, b in tk) and {"B", "W", ""} == {a for a, _ in tk}, tk)
            p.evaluate("(() => { const b = jdSt.branches.find(b => jsTenukis(b.stack).length); jsPrSet(b.stack, 'review'); jsPrRun(null); })()"); shot("7-tenuki")
            check(f"{w}: con el aviso la barra cabe", p.is_visible("#js-pr-tenuki") and p.evaluate("(() => { const e = document.getElementById('js-pr-controls'); return e.scrollWidth <= e.clientWidth + 1; })()"))
            p.evaluate("jdPut(); jsPr.done = jsPr.saved = true; jsShowBar(); jsPrRender(null)")
            # a medias: cambiar de pestaña y volver
            p.click("#js-pr-next"); d3 = st(); p.evaluate(TAP, {"k": 1}); m3 = st(); check(f"{w}: una piedra antes de tiempo cuenta como fallo y no avanza", m3["miss"] and m3["idx"] == 0, m3)
            panel(); check(f"{w}: al irse sigue pendiente", row() == "1 pending"); p.click("#jd-count"); p.wait_for_timeout(200); check(f"{w}: y vuelve donde estaba", st()["id"] == d3["id"] and st()["miss"] and cnt() == "3/3", st())
            p.click("#js-pr-exit"); s = p.evaluate("[jsMode, jsPr, jsStack.length, jsSym, document.querySelector('.tab.active').dataset.tab]"); check(f"{w}: ✕ vuelve a Review sin anotar, y el visor queda como estaba", s == ["view", None, 1, 5, "review"] and row() == "1 pending" and p.evaluate("jdLog().length") == 2, s)
            p.click("#jd-count"); p.wait_for_function("jsPr && jsPr.from === 'review'"); check(f"{w}: la misma, sin fallos", st()["id"] == d3["id"] and not st()["miss"])
            p.click("#js-pr-hint"); check(f"{w}: pedir pista cuenta como fallo", st()["miss"]); play(True); p.click("#js-pr-next"); check(f"{w}: tras la última, a Review: hecho", row() == "✓ done" and p.is_visible("#jd-count")); shot("6-hecho")
            # de más
            p.click("#jd-count"); p.wait_for_function("jsPr && jsPr.from === 'review'"); check(f"{w}: con las de hoy hechas, de más", cnt() == "+1"); play(); p.click("#js-pr-next"); check(f"{w}: y siguen", cnt() == "+2"); p.click("#js-pr-exit")
            check(f"{w}: no adelantan las de mañana", row() == "✓ done" and p.evaluate("(() => { const d = new Date(); d.setDate(d.getDate() + 1); return jdPending(jdLog(), localDateStr(d)); })()") == 3)
            # ⚙
            setn = lambda v: p.evaluate("(v) => { const i = document.getElementById('cfg-joseki-day'); i.value = v; i.dispatchEvent(new Event('change')); return i.value; }", v)
            check(f"{w}: ⚙ enseña 3; subir a 5 suma 2 hoy", p.evaluate("document.getElementById('cfg-joseki-day').value") == "3" and setn(5) == "5" and row() == "2 pending", row())
            check(f"{w}: un valor imposible no se guarda", setn(100) == "5" and setn(-1) == "5" and setn("") == "5" and p.evaluate("jdLog().filter(r => r.kind === 'perday').length") == 1)
            check(f"{w}: el cambio llega al servidor", until(lambda: sql("SELECT COUNT(*) FROM joseki_log WHERE kind='perday'")[0][0] == 1))
            c2, p2, e2 = device(not mobile); p2.evaluate("tryAutoSync(true)"); ok2 = until(lambda: p2.evaluate("jdLog().length") == p.evaluate("jdLog().length")); p2.click('.tab[data-tab="review"]')
            check(f"{w}: otro dispositivo ve lo mismo", ok2 and p2.inner_text("#jd-count") == "2 pending" and p2.evaluate("document.getElementById('cfg-joseki-day').value") == "5", p2.inner_text("#jd-count")); c2.close()
            check(f"{w}: con 0 la fila desaparece", setn(0) == "0" and p.locator("#jd-count").count() == 0); setn(3)
            # la práctica de la pestaña, como siempre
            p.click('.tab[data-tab="josekis"]'); p.evaluate("jsPrMode = 'BW'; jsPrStart(jsCleanLeaves(jsData.root, [])[0], 'view'); switchToBoard()")
            check(f"{w}: en la pestaña siguen el selector y «Practice»", p.is_visible("#js-pr-mode") and not p.is_visible("#js-pr-count") and "Practice" in hint()); n0 = p.evaluate("jdLog().length"); play(True)
            check(f"{w}: también vale por los dos lados, y no se anota", "Completed" in hint() and st()["flip"] and p.evaluate("jdLog().length") == n0); p.click("#js-pr-exit"); check(f"{w}: y al salir, el visor", st()["mode"] == "view")
            check(f"{w}: sin errores en la página", not errs + e2, errs + e2); c.close()
        br.close()
finally:
    srv.kill(); shutil.rmtree(TMP, ignore_errors=True)
print(f"\nRESULTADO JOSEKIS DEL DÍA: {N - len(FAILS)}/{N} PASS" + ("" if not FAILS else f"  FALLOS: {FAILS}"))
sys.exit(1 if FAILS else 0)
