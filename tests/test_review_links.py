#!/usr/bin/env python3
"""Review: filas «video» y «play», desplegables y lo que se quitó (Collection y Start review), en Chrome (móvil y PC) con la
app de verdad y las respuestas del servidor simuladas; y videos.html#v=ID.
    python tests/test_review_links.py [carpeta para capturas]        (sql.js en tests/node_modules; playwright y Chrome)"""
import http.server, json, os, sys, threading
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs, urlparse
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
try:
    from playwright.sync_api import sync_playwright
except ImportError:
    print("SALTADO: falta playwright\nRESULTADO REVIEW, ENLACES: SALTADO"); sys.exit(0)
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
ORIGIN, API = f"http://127.0.0.1:{web.server_port}", "http://127.0.0.1:9"
dist = os.path.join(HERE, "node_modules", "sql.js", "dist")
iso = lambda **k: (datetime.now(timezone.utc) - timedelta(**k)).strftime("%Y-%m-%dT%H:%M:%SZ")  # noqa: E731
SEED = r"""(() => {
  dbExec("INSERT INTO collections (source,set_id,name,folder,difficulty_num) VALUES ('joseki',1,'4-4','x',1000)", []);
  dbExec("INSERT INTO chapters (id,source,set_id,chapter_num,mostrar,name) VALUES (1,'joseki',1,1,1,'K')", []);
  dbExec("INSERT INTO problems (source,problem_id,set_id,chapter_id,order_in_chapter,sgf_path) VALUES ('joseki','1',1,1,1,'1.sgf')", []);
  dbExec("INSERT INTO sm2_state (source,problem_id,due_date,updated_at) VALUES ('joseki','1','2026-01-01','2026-01-01T00:00:00Z')", []);
  jdAdd('perday', null, { n: 0 });
  lsSet(AI_STATS_KEY, JSON.stringify({ target: 'katago:rank_10k', rules: AI_CLOSE_RULES }));
  aiStrengths = { 'gnugo:10': '~7k' }; lsSet(AI_STRENGTHS_KEY, JSON.stringify(aiStrengths));
})()"""
GAME = """([level, h, score, at]) => dbExec("INSERT INTO ai_games (uuid,played_at,my_color,ai_level,model,handicap,rules,komi,end_type,score,sgf,deleted,updated_at) VALUES (?,?,'B',?,'m',?,'japanese',0.5,'score',?,'(;)',0,?)", [makeUUID(), at, level, h, score, at])"""

with sync_playwright() as pw:
    br = pw.chromium.launch(channel="chrome")
    for w, mobile in (("móvil", True), ("PC", False)):
        lib, seen, down = [], [], [False]     # biblioteca sin ver, vistos y servidor caído
        vid = lambda i, **k: dict({"id": i, "title": "Título " + i, "half": False, "state": "ok", "embed": 1, "seen_at": None, "pos": 0, "dur": 900, "channel": "C", "pub": "2026-01-01T00:00:00Z", "tags": [], "lib": 1, "copy": 0, "kind": "video", "members": 0}, **k)

        def api(r):
            u = urlparse(r.request.url); q = {k: v[0] for k, v in parse_qs(u.query).items()}
            h = {"Access-Control-Allow-Origin": "*", "Access-Control-Allow-Headers": "*"}
            if r.request.method == "OPTIONS":
                return r.fulfill(status=200, headers=h)
            if down[0] or not u.path.startswith("/videos/"):
                return r.abort()
            if u.path == "/videos/library":
                vs, o = (seen if q.get("seen") == "1" else lib), int(q.get("offset", 0))
                vs = sorted(vs, key=lambda v: not v["half"])
                body = {"total": len(vs), "offset": o, "videos": vs[o:o + int(q.get("limit", 100))], "lists": [], "channels": []}
            elif u.path == "/videos/video":
                body = next(v for v in lib + seen if v["id"] == q["id"])
            else:
                body = {"tags": [], "news": 0, "reader": {"running": False, "queued": 0}}
            return r.fulfill(status=200, headers=h, content_type="application/json", body=json.dumps(body))
        c = br.new_context(viewport={"width": 390, "height": 780} if mobile else {"width": 1280, "height": 860}, has_touch=mobile, is_mobile=mobile, service_workers="block")
        c.add_init_script(f"localStorage.setItem('sync_server_url', '{API}')")
        c.route("https://**", lambda r: r.abort())
        c.route("https://cdnjs.cloudflare.com/ajax/libs/sql.js/**", lambda r: r.fulfill(path=os.path.join(dist, r.request.url.rsplit("/", 1)[1])))
        c.route("**/server/tsumeVault.db", lambda r: r.fulfill(status=404))
        c.route("**/*.sgf*", lambda r: r.fulfill(body="(;GM[1]FF[4]SZ[19]AB[dd][cd][dc]AW[cc][bc][cb]PL[B];B[bb]C[RIGHT])"))
        c.route(API + "/**", api)
        p = c.new_page(); errs, asks, yes = [], [], [False]
        p.on("pageerror", lambda e: errs.append(str(e))); p.on("dialog", lambda d: (asks.append(d.message), d.accept() if yes[0] else d.dismiss()))

        def boot():
            p.goto(ORIGIN + "/tsumevault/tsumevault.html")
            p.wait_for_function("(() => { try { return !!dbQueryOne('SELECT 1 AS x', []); } catch (e) { return false; } })()", timeout=40000); p.wait_for_timeout(500)
            if not p.evaluate("dbQueryOne('SELECT COUNT(*) AS c FROM sm2_state', []).c"):
                p.evaluate(SEED)
            p.evaluate("changeSource('joseki')"); p.wait_for_timeout(300)

        def panel():
            p.evaluate("switchToPanel()"); p.click('.tab[data-tab="collections"]'); p.click('.tab[data-tab="review"]'); p.wait_for_timeout(350)
        btn = lambda i: p.evaluate("(i) => { const b = document.getElementById(i); return b && { t: b.textContent, tip: b.title, gray: b.style.opacity === '0.4' }; }", i)  # noqa: E731
        shot = lambda n: SHOTS and (os.makedirs(SHOTS, exist_ok=True), p.screenshot(path=os.path.join(SHOTS, f"{w}-{n}.png")))  # noqa: E731
        lib += [vid("gone1", state="gone"), vid("b"), vid("c")]; boot(); panel(); shot("1-review")
        # ── quitado y desplegables ──
        t = p.inner_text("#tab-review")
        check(f"{w}: sin Collection ni Start review", "COLLECTION" not in t.upper() and "START REVIEW" not in t.upper(), t)
        check(f"{w}: Source maturity y Scheduled ahead, a la vista y cerrados", p.is_visible("#rv-mat-label") and p.is_visible("#rv-fl-label") and not p.is_visible("#rv-mat-coverage") and not p.is_visible("#rv-fl-weekly"))
        p.click("#rv-fl-label"); p.wait_for_timeout(150)
        check(f"{w}: se abre uno sin el otro", p.is_visible("#rv-fl-weekly") and p.is_visible("#rv-fl-content") and not p.is_visible("#rv-mat-coverage"))
        p.click("#rv-fl-daily"); check(f"{w}: Weekly/Daily no lo cierra y cambia la vista", p.is_visible("#rv-fl-daily") and p.evaluate("rvFutureLoadMode") == "daily"); shot("2-abierto")
        # ── vídeo ──
        b = btn("rl-video"); check(f"{w}: fila de vídeo, sin ninguno a medias", b and b["t"] == "▶" and not b["gray"] and "al azar de los 3" in b["tip"], b)
        check(f"{w}: no cuenta como pendiente", p.evaluate("document.querySelector('#rv-global-pending > div > span:last-child').textContent") == "1 pending")
        seen.append(vid("s", seen_at=iso(days=1))); panel(); check(f"{w}: visto ayer: no está en gris", not btn("rl-video")["gray"])
        seen.insert(0, vid("s2", seen_at=iso(seconds=1))); panel(); b = btn("rl-video"); check(f"{w}: visto hoy: gris, y lo dice", b["gray"] and b["tip"].startswith("Hoy ya has visto uno"), b)
        got = p.evaluate("""async () => { const real = Math.random, out = []; for (const x of [0, .4, .9]) { let k = 0; Math.random = () => k++ ? .5 : x; out.push((await rlVideoPick()).id); } Math.random = real; return out.join(); }""")
        check(f"{w}: al azar; si toca uno que ya no está en YouTube, prueba con otro", got == "b,b,c", got)
        p.click("#rl-video"); p.wait_for_url("**/videos.html*"); p.wait_for_function("vdCur !== null"); check(f"{w}: en gris también abre uno, nunca el que ya no está en YouTube", p.evaluate("vdCur.id") in ("b", "c"), p.evaluate("vdCur.id"))
        check(f"{w}: la dirección queda limpia: al recargar sale la lista", "#" not in p.url, p.url)
        lib.append(vid("medio", half=True, pos=300)); boot(); panel(); b = btn("rl-video"); check(f"{w}: con uno a medias, el tooltip dice cuál", "Seguir: Título medio" in b["tip"], b)
        check(f"{w}: Scheduled ahead sigue abierto al recargar, y Source maturity cerrado", p.is_visible("#rv-fl-weekly") and not p.is_visible("#rv-mat-coverage"))
        p.click("#rl-video"); p.wait_for_url("**/videos.html*"); p.wait_for_function("vdCur !== null"); check(f"{w}: abre el que está a medias, por donde iba", p.evaluate("[vdCur.id, vdStart(vdCur)].join()") == "medio,297"); shot("3-video")
        down[0] = True; boot(); panel(); check(f"{w}: sin servidor no hay fila de vídeo, y la de play sigue", btn("rl-video") is None and btn("rl-play") is not None); down[0] = False
        # ── partida ──
        n0 = p.evaluate("rlPlayPending().pending.length"); b = btn("rl-play")
        check(f"{w}: fila de play con las que faltan (18 rangos + GNU Go + igualadas)", n0 == 20 and b["t"] == "▶ 20" and not b["gray"] and "10k" in b["tip"], (n0, b))
        p.evaluate(GAME, ["katago:rank_9k", 1, 5, iso(days=1)]); panel(); b = btn("rl-play"); check(f"{w}: ganada ayer: una menos y sin gris", b["t"] == "▶ 19" and not b["gray"], b)
        p.evaluate(GAME, ["human:local", 0, 5, iso(seconds=1)]); panel(); check(f"{w}: una contra un humano no cuenta", not btn("rl-play")["gray"])
        p.evaluate(GAME, ["katago:rank_5k", 0, -9, iso(seconds=1)]); panel(); b = btn("rl-play"); check(f"{w}: jugada hoy, aunque sea otra y perdida: gris", b["gray"] and b["t"] == "▶ 19" and b["tip"].startswith("Hoy ya has jugado una"), b); shot("4-gris")
        want = p.evaluate("rlPlayPending().pending.map(x => x.level + '|' + x.h)"); asks.clear()
        p.click("#rl-play"); check(f"{w}: pregunta antes de empezar; con «no», nada", len(asks) == 1 and asks[0].startswith("¿Empezar una partida contra") and p.evaluate("!aiLoad() || aiLoad().status === 'done'"), asks)
        yes[0] = True; p.click("#rl-play"); p.wait_for_function("aiActive && aiGame")
        st = p.evaluate("[aiGame.level, aiGame.handicap].join('|')")
        check(f"{w}: empieza una de las que faltan, con su handicap", st in want, (st, want))
        u = p.evaluate("aiGame.uuid"); asks.clear(); panel(); b = btn("rl-play"); check(f"{w}: con una a medias: sin gris y ofrece seguirla", not b["gray"] and "a medias" in b["tip"], b)
        p.click("#rl-play"); p.wait_for_function("aiActive"); check(f"{w}: vuelve a la misma, sin preguntar", p.evaluate("aiGame.uuid") == u and not [a for a in asks if "Empezar" in a], asks); shot("5-partida")
        # ── review ──
        p.evaluate("jsActive = false"); panel(); p.click("#rv-global-pending >> text=1 pending >> nth=1"); p.wait_for_function("allProblems.length === 1 && activeRunId"); check(f"{w}: «N pending» lanza el review", p.evaluate("dbQueryOne('SELECT type FROM runs WHERE id=?', [activeRunId]).type") == "review")
        check(f"{w}: sin errores en la página", not errs, errs); c.close()
    br.close()
print(f"\nRESULTADO REVIEW, ENLACES: {N - len(FAILS)}/{N} PASS" + ("" if not FAILS else f"  FALLOS: {FAILS}"))
sys.exit(1 if FAILS else 0)
