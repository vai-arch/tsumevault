#!/usr/bin/env python3
"""FC21: la fila «focus» de los pendientes de Review, en Chrome (móvil y PC) con la app de verdad, sin servidor:
⭐ N (capítulos que esperan su Run) · ▶ N (Focus pendientes) · suma de problemas. El orden y el reparto se prueban en test_focus.js.
    python tests/test_focus_review.py [carpeta para capturas]        (sql.js en tests/node_modules; playwright y Chrome)"""
import http.server, os, sys, threading
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
try:
    from playwright.sync_api import sync_playwright
except ImportError:
    print("SALTADO: falta playwright\nRESULTADO FOCUS EN REVIEW: SALTADO"); sys.exit(0)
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
# Esquinas: Uno y Dos en ⅔. Laterales: Tres en ⅓. Parado: Cuatro llegó a ⭐ hace días. Nuevo: Cinco sin sesiones y Seis promocionado sin Run.
SEED = r"""(() => {
  const day = (n) => { const d = new Date(); d.setDate(d.getDate() + n); d.setHours(12, 0, 0, 0); return d.toISOString().replace(/\.\d+Z$/, 'Z'); };
  dbExec("INSERT INTO collections (source,set_id,name,folder) VALUES ('go_problems',1,'Básico','x'),('guo_juan',2,'Lecciones','y')", []);
  ['Uno', 'Dos', 'Tres', 'Cuatro', 'Cinco', 'Seis'].forEach((name, i) => {
    const id = i + 1, src = id === 4 ? 'guo_juan' : 'go_problems', set = id === 4 ? 2 : 1;
    dbExec('INSERT INTO chapters (id,source,set_id,chapter_num,mostrar,name) VALUES (?,?,?,?,0,?)', [id, src, set, id, name]);
    for (const l of 'ab') dbExec('INSERT INTO problems (source,problem_id,set_id,chapter_id,order_in_chapter,sgf_path) VALUES (?,?,?,?,1,?)', [src, l + id, set, id, l + id + '.sgf']);
  });
  for (const s of ['go_problems', 'guo_juan']) dbExec("INSERT INTO sm2_state (source,problem_id,due_date,updated_at) VALUES (?,'a1','2099-01-01','2026-01-01T00:00:00Z')", [s]);
  let k = 0;
  const focus = (name, chs, days) => {
    const f = localFocusCreate(name).uuid;
    for (const c of chs) localFocusAddChapter(f, c);
    dbExec('UPDATE focus_chapters SET updated_at=? WHERE focus_uuid=?', [day(-20), f]);
    for (const n of days) {
      const u = 'seed-' + (++k), t = day(n);
      dbExec('INSERT INTO focus_sessions (uuid,focus_uuid,started_at,ended_at,completed,updated_at,synced) VALUES (?,?,?,?,1,?,0)', [u, f, t, t, t]);
      for (const c of chs) for (const l of 'ab') localInsertAttempt(c === 4 ? 'guo_juan' : 'go_problems', l + c, null, 'correct', 100, u);
    }
    return f;
  };
  focus('Esquinas', [1, 2], [-2, -1]); focus('Laterales', [3], [-1]); focus('Parado', [4], [-6, -5, -4]);
  const n = focus('Nuevo', [5, 6], []); localFocusSetPromoted(n, 6, true);
})()"""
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
        p.evaluate("dbExec(\"INSERT INTO sm2_state (source,problem_id,due_date,updated_at) VALUES ('zz','a1','2099-01-01','2026-01-01T00:00:00Z')\", []); jdAdd('perday', null, { n: 0 }); renderGlobalPending()")   # sin la fila de josekis
        check(f"{w}: sin Focus ni conteo no hay fila ni separador", p.locator("#rv-focus-count").count() == 0 and p.evaluate("document.getElementById('rv-global-pending').lastChild.style.borderTopStyle") != "solid")
        p.evaluate("dbExec(\"DELETE FROM sm2_state\", [])"); p.evaluate(SEED); p.evaluate("changeSource('go_problems')"); p.wait_for_timeout(300)
        panel = lambda tab="review": (p.evaluate("if (typeof switchToPanel === 'function') switchToPanel()"), p.click(f'.tab[data-tab="{tab}"]'))
        # la sesión, con su primer problema ya en pantalla: en el móvil el tablero tapa el panel al terminar de cargar
        opened = lambda name: p.wait_for_function("(n) => focusSession && focusSession.name === n && currentProblem && allProblems.some(x => x.problem_id === currentProblem.problem_id) && (!isMobilePortrait() || document.getElementById('app').classList.contains('mob-board'))", arg=name)
        txt = lambda i: p.inner_text("#rv-focus-" + i).strip() if p.locator("#rv-focus-" + i).count() else None
        row = lambda: (txt("run"), txt("play"), txt("count"))
        shot = lambda n: SHOTS and (os.makedirs(SHOTS, exist_ok=True), p.wait_for_timeout(250), p.screenshot(path=os.path.join(SHOTS, f"{w}-{n}.png")))
        panel(); shot("1-review")
        check(f"{w}: fila: 2 para Run, 3 pendientes, 8 problemas", row() == ("2", "▶ 3", "8 pending"), row())
        check(f"{w}: no se desborda", p.evaluate("(() => { const b = document.getElementById('rv-global-pending'); return b.scrollWidth <= b.clientWidth + 1; })()"))
        check(f"{w}: el tooltip dice cuál toca y por qué", p.get_attribute("#rv-focus-play", "title") == "Esquinas · 4 problemas · 2 capítulos a un paso de ⭐", p.get_attribute("#rv-focus-play", "title"))
        check(f"{w}: la fila All no suma los de Focus", "✓ done" in p.inner_text("#rv-global-pending").split("\n")[1] or p.inner_text("#rv-global-pending").split("\n")[1] == "✓ done", p.inner_text("#rv-global-pending"))
        # pestaña Focus: mismo reparto
        panel("focus"); shot("2-focus"); cards = p.inner_text("#tab-focus")
        check(f"{w}: en la pestaña Focus, los mismos números en los ▶", all(x in cards for x in ("▶ 4", "▶ 2")) and p.evaluate("[...document.querySelectorAll('#tab-focus button')].filter(b => b.disabled && b.textContent === '▶').map(b => b.title).join()") == "Solo quedan capítulos para su Run", cards)
        # ▶: lanza el siguiente
        panel(); p.click("#rv-focus-play"); opened("Esquinas")
        check(f"{w}: ▶ abre la sesión del Focus con más capítulos en ⅔", p.evaluate("[focusSession.name, focusSession.total].join()") == "Esquinas,4")
        p.wait_for_timeout(300); shot("3-sesion"); p.evaluate(FINISH, "correct")
        check(f"{w}: al completarla la fila se actualiza sola (los dos llegan a ⭐)", row() == ("4", "▶ 2", "4 pending"), row())
        panel(); p.click("#rv-focus-count"); opened("Laterales"); check(f"{w}: tocar «N pending» lanza el siguiente", True)
        p.evaluate(FINISH, "wrong"); panel(); p.click("#rv-focus-play"); opened("Nuevo")
        check(f"{w}: el promocionado no entra en la sesión", p.evaluate("allProblems.every(x => x.chapter_id === 5)")); p.evaluate(FINISH, "wrong"); panel(); shot("4-solo-run")
        check(f"{w}: sesiones hechas, pero quedan Run: no pone done", row() == ("4", None, "4 to run"), row())
        # ⭐: Run
        yes[0] = False; p.click("#rv-focus-run"); check(f"{w}: pregunta antes; al decir que no, nada cambia", "Seis" in asks[-1] and "¿Lanzar su Run?" in asks[-1] and row()[0] == "4" and not p.evaluate("runMode"), asks)
        yes[0] = True
        left = 4
        while left and len(asks) < 9:
            p.click("#rv-focus-run"); p.wait_for_function("runMode && runItems.length === 2 && currentProblem"); ch = asks[-1]
            check(f"{w}: Run de «{ch.split('»')[0].split('· ')[-1]}», promocionado y visible", p.evaluate("(() => { const id = dbQueryOne('SELECT chapter_id AS c FROM runs WHERE id=?', [activeRunId]).c; const r = dbQueryOne('SELECT promoted FROM focus_chapters WHERE chapter_id=? AND active=1', [id]), m = dbQueryOne('SELECT mostrar FROM chapters WHERE id=?', [id]); return r.promoted === 1 && m.mostrar === 1; })()") and ("Promocionarlo" in ch) == (left < 4), ch)
            p.evaluate("(async () => { for (const it of localGetRunItems(activeRunId)) localInsertAttempt(it.source || currentSource, it.problem_id, activeRunId, 'correct', 100); await endRun(); })()")
            p.wait_for_timeout(200); panel(); left -= 1
            check(f"{w}: quedan {left}", row() == ((str(left), None, f"{left} to run") if left else (None, None, "✓ done")), row())
        shot("5-hecho")
        check(f"{w}: sin errores en la página", not errs, errs); c.close()
    br.close()
print(f"\nRESULTADO FOCUS EN REVIEW: {N - len(FAILS)}/{N} PASS" + ("" if not FAILS else f"  FALLOS: {FAILS}"))
sys.exit(1 if FAILS else 0)
