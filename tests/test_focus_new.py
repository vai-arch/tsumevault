#!/usr/bin/env python3
"""FC22: problemas nuevos en capítulos ya dominados, en Chrome (móvil y PC) con la app de verdad, sin servidor: vuelta a Focus,
sesión, ⭐, Run corto y Collections. Los datos (qué es nuevo, niveles, sesiones) se prueban en test_focus.js.
    python tests/test_focus_new.py [carpeta para capturas]        (sql.js en tests/node_modules; playwright y Chrome)"""
import http.server, os, sys, threading
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
try:
    from playwright.sync_api import sync_playwright
except ImportError:
    print("SALTADO: falta playwright\nRESULTADO FOCUS, NUEVOS: SALTADO"); sys.exit(0)
SHOTS = sys.argv[1] if len(sys.argv) > 1 else None
N, FAILS = 0, []


def check(name, cond, extra=""):
    global N
    N += 1
    print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"  {str(extra)[:600]}"))
    if not cond:
        FAILS.append(name)


class H(http.server.SimpleHTTPRequestHandler):
    def translate_path(self, p): return super().translate_path(p[len("/tsumevault"):] if p.startswith("/tsumevault") else p)
    def log_message(self, *a): pass


web = http.server.ThreadingHTTPServer(("127.0.0.1", 0), lambda *a: H(*a, directory=ROOT)); threading.Thread(target=web.serve_forever, daemon=True).start()
ORIGIN = f"http://127.0.0.1:{web.server_port}"
SGF = "(;GM[1]FF[4]SZ[19]AB[dd][cd][dc]AW[cc][bc][cb]PL[B];B[bb]C[RIGHT])"
# Keima: dominado en el Focus «Josekis», con 6 problemas y 2 nuevos. Suelto: dominado sin Focus, con 1 nuevo. Verde: dominado sin nuevos.
SEED = r"""(() => {
  const day = (n) => { const d = new Date(); d.setDate(d.getDate() + n); d.setHours(12, 0, 0, 0); return d.toISOString().replace(/\.\d+Z$/, 'Z'); };
  dbExec("INSERT INTO collections (source,set_id,name,folder,difficulty_num) VALUES ('joseki',1,'4-4 Joseki','x',1000)", []);
  const chap = (id, name, n, fresh) => {
    dbExec("INSERT INTO chapters (id,source,set_id,chapter_num,mostrar,name) VALUES (?,'joseki',1,?,1,?)", [id, id, name]);
    dbExec("INSERT INTO runs (source,set_id,chapter_id,type,status,total,done,started_at,closed_at,uuid,synced) VALUES ('joseki',1,?,'chapter','closed',?,?,?,?,?,1)", [id, n, n, day(-20), day(-20), 'r' + id]);
    const run = dbQueryOne('SELECT id FROM runs WHERE uuid=?', ['r' + id]).id;
    for (let i = 1; i <= n + fresh; i++) {
      dbExec("INSERT INTO problems (source,problem_id,set_id,chapter_id,order_in_chapter,sgf_path) VALUES ('joseki',?,1,?,?,?)", [id + '-' + i, id, i, id + '-' + i + '.sgf']);
      if (i <= n) { dbExec("INSERT INTO run_items (run_id,source,problem_id,order_in_run,result) VALUES (?,'joseki',?,?,'correct')", [run, id + '-' + i, i]);
        dbExec("INSERT INTO sm2_state (source,problem_id,due_date,updated_at) VALUES ('joseki',?,'2099-01-01','2026-01-01T00:00:00Z')", [id + '-' + i]); }
    }
  };
  chap(1, 'Keima', 6, 2); chap(2, 'Suelto', 3, 1); chap(3, 'Verde', 2, 0);
  const f = localFocusCreate('Josekis').uuid; localFocusAddChapter(f, 1);
  dbExec('UPDATE focus_chapters SET promoted=1, updated_at=? WHERE focus_uuid=?', [day(-21), f]);
  jdAdd('perday', null, { n: 0 });
})()"""
# dos días buenos antes de hoy con los nuevos de Keima
DAYS = r"""(() => { const f = localFocusList(false)[0].uuid; for (const n of [-2, -1]) { const d = new Date(); d.setDate(d.getDate() + n); d.setHours(12, 0, 0, 0); const t = d.toISOString().replace(/\.\d+Z$/, 'Z'), u = 'd' + n;
  dbExec('INSERT INTO focus_sessions (uuid,focus_uuid,started_at,ended_at,completed,updated_at,synced) VALUES (?,?,?,?,1,?,0)', [u, f, t, t, t]); for (const p of ['1-7', '1-8']) localInsertAttempt('joseki', p, null, 'correct', 100, u); } renderGlobalPending(); })()"""
FINISH = "(res) => { const u = focusSession.uuid; for (const p of [...allProblems]) { localInsertAttempt(p.source, p.problem_id, null, res, 100, u); focusOnAttempt(p); } }"
dist = os.path.join(HERE, "node_modules", "sql.js", "dist")
with sync_playwright() as pw:
    br = pw.chromium.launch(channel="chrome")
    for w, mobile in (("móvil", True), ("PC", False)):
        c = br.new_context(viewport={"width": 390, "height": 780} if mobile else {"width": 1280, "height": 860}, has_touch=mobile, is_mobile=mobile, service_workers="block")
        c.add_init_script("localStorage.setItem('sync_server_url', 'http://127.0.0.1:9')")   # nunca el servidor de verdad
        c.route("https://**", lambda r: r.abort())
        c.route("https://cdnjs.cloudflare.com/ajax/libs/sql.js/**", lambda r: r.fulfill(path=os.path.join(dist, r.request.url.rsplit("/", 1)[1])))
        c.route("**/server/tsumeVault.db", lambda r: r.fulfill(status=404))
        c.route("**/*.sgf*", lambda r: r.fulfill(body=SGF))
        p = c.new_page(); errs, asks, yes = [], [], [True]
        p.on("pageerror", lambda e: errs.append(str(e))); p.on("dialog", lambda d: (asks.append(d.message), d.accept() if yes[0] else d.dismiss()))
        p.goto(ORIGIN + "/tsumevault/tsumevault.html")
        p.wait_for_function("(() => { try { return !!dbQueryOne('SELECT 1 AS x', []); } catch (e) { return false; } })()", timeout=40000); p.wait_for_timeout(500)
        p.evaluate(SEED); p.evaluate("changeSource('joseki')"); p.wait_for_timeout(300)
        panel = lambda tab="review": (p.evaluate("if (typeof switchToPanel === 'function') switchToPanel()"), p.click(f'.tab[data-tab="{tab}"]'))
        txt = lambda i: p.inner_text("#rv-focus-" + i).strip() if p.locator("#rv-focus-" + i).count() else None
        row = lambda: (txt("run"), txt("play"), txt("count"))
        shot = lambda n: SHOTS and (os.makedirs(SHOTS, exist_ok=True), p.wait_for_timeout(250), p.screenshot(path=os.path.join(SHOTS, f"{w}-{n}.png")))
        panel(); shot("1-review"); check(f"{w}: el Focus vuelve a estar pendiente, solo con los 2 nuevos", row() == (None, "▶ 1", "2 pending"), row())
        panel("focus"); p.click("#tab-focus >> text=Josekis"); shot("2-focus"); t = p.inner_text("#tab-focus")
        check(f"{w}: pestaña Focus: capítulo En trabajo con +2", "+2" in t and "En trabajo (1)" in t and "8p" in t and "▶ 2" in t, t)
        # Collections, con Needs work
        chaps = lambda: p.evaluate("[...document.querySelectorAll('.chap-item')].filter(c => c.offsetParent).map(c => c.querySelector('.chap-name').textContent.trim().split(' ')[0] + c.querySelector('.chap-new').textContent.trim())")
        panel("collections"); p.evaluate("document.getElementById('cf-needs-work').checked || document.getElementById('cf-needs-work').click()"); p.wait_for_function("document.querySelectorAll('.chap-item').length === 3"); p.wait_for_timeout(200); shot("3-needs-work")
        check(f"{w}: Needs work: solo el que no está en un Focus, con +1", chaps() == ["Suelto+1"], chaps())
        p.evaluate("document.getElementById('cf-needs-work').click()"); p.wait_for_timeout(300); check(f"{w}: sin el filtro, los tres, y los nuevos a la vista", chaps() == ["Keima+2", "Suelto+1", "Verde"], chaps())
        p.click('.chap-focus-btn[data-chapid="2"]'); p.click("#focus-pop >> text=Josekis"); panel(); check(f"{w}: 🎯 lo mete en el Focus solo con el suyo", row() == (None, "▶ 1", "3 pending"), row())
        p.evaluate("localFocusRemoveChapter(localFocusList(false)[0].uuid, 2)")
        # tercer día bueno → ⭐ → Run corto
        p.evaluate(DAYS); p.click("#rv-focus-play"); p.wait_for_function("currentProblem && focusSession")
        check(f"{w}: la sesión lleva los nuevos", p.evaluate("allProblems.map(x => x.problem_id).sort().join()") == "1-7,1-8"); p.evaluate(FINISH, "correct"); panel()
        check(f"{w}: con ⭐, a la espera de su Run", row() == ("1", None, "1 to run"), row())
        yes[0] = False; p.click("#rv-focus-run"); check(f"{w}: pregunta por los nuevos; con «no», nada cambia", "2 problemas nuevos" in asks[-1] and "¿Lanzar su Run?" in asks[-1] and not p.evaluate("runMode") and row()[0] == "1", asks); yes[0] = True
        p.click("#rv-focus-run"); p.wait_for_function("runMode && currentProblem"); shot("4-run"); check(f"{w}: Run corto de 2", p.evaluate("[runItems.length, dbQueryOne('SELECT type FROM runs WHERE id=?', [activeRunId]).type].join()") == "2,new")
        p.evaluate("(async () => { localInsertAttempt('joseki', '1-7', activeRunId, 'wrong', 100); localInsertAttempt('joseki', '1-8', activeRunId, 'correct', 100); await endRun(); })()"); p.wait_for_timeout(300); panel()
        check(f"{w}: hecho: fuera de los pendientes, y en el SM-2", p.locator("#rv-focus-count").count() == 0 and p.evaluate("dbQueryOne(\"SELECT COUNT(*) AS c FROM sm2_state WHERE problem_id IN ('1-7','1-8')\", []).c") == 2, row())
        panel("focus"); t = p.inner_text("#tab-focus"); check(f"{w}: Promocionado otra vez", "Promocionados (1)" in t and "+2" not in t, t)
        panel("collections"); p.wait_for_timeout(300); pct = p.evaluate("[...document.querySelectorAll('.chap-item')].map(c => c.querySelector('.chap-pct').textContent.split(' ')[0] + c.querySelector('.chap-new').textContent.trim()).join()")
        check(f"{w}: el % del capítulo sigue igual pese al fallo", pct == "100%,100%+1,100%", pct)
        check(f"{w}: en la lista de Runs sale como «nuevos», y no como flojo", p.evaluate("[localRunsPage({ source: '', type: 'runs' })[0].label, localRunsPage({ source: '', type: 'runs', weak: true }).length].join('|')") == "4-4 Joseki · Keima · nuevos|0")
        check(f"{w}: sin errores en la página", not errs, errs); c.close()
    br.close()
print(f"\nRESULTADO FOCUS, NUEVOS: {N - len(FAILS)}/{N} PASS" + ("" if not FAILS else f"  FALLOS: {FAILS}"))
sys.exit(1 if FAILS else 0)
