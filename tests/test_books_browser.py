#!/usr/bin/env python3
"""BB9–BB12: recorrido de books.html en Chrome, en PC y en móvil, con el servidor de verdad y una biblioteca de prueba.
    python tests/test_books_browser.py [carpeta de capturas]
Necesita playwright y Chrome; si faltan, se salta."""
import functools, http.server, json, os, shutil, sqlite3, subprocess, sys, tempfile, threading, time, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE); sys.path[:0] = [HERE]
import fake_calibre as fc  # noqa: E402
try:
    from playwright.sync_api import sync_playwright
except ImportError:
    print("SALTADO: falta playwright\nRESULTADO LIBROS (Chrome): SALTADO"); sys.exit(0)
SHOTS = sys.argv[1] if len(sys.argv) > 1 else None
N, FAILS, PORT = 0, [], 3495
TMP = tempfile.mkdtemp(prefix="bb_")


def check(name, cond, extra=""):
    global N
    N += 1
    print(("PASS " if cond else "FAIL ") + name + (f"  {str(extra)[:600]}" if extra != "" and not cond else ""))
    if not cond:
        FAILS.append(name)


RUN, BOOKS = os.path.join(TMP, "server"), os.path.join(TMP, "books"); os.makedirs(RUN)
for f in os.listdir(os.path.join(ROOT, "server")):
    if f.endswith((".py", ".json")):
        shutil.copy(os.path.join(ROOT, "server", f), RUN)
sqlite3.connect(os.path.join(RUN, "tsumeVault.db")).executescript(open(os.path.join(ROOT, "server", "db_schema.sql"), encoding="utf-8", errors="replace").read().replace("CREATE TABLE sqlite_sequence(name,seq);", ""))
LV = ["0-First", "1-Second Books", "2-Elementary Books", "3-Intermediate Books", "4-Advanced Books"]
BIG = fc.pdf(120, "Tesuji", toc=True, pad=50_000)      # 6 MB: hay que ver que no se baja entero
NAMES = ["Tesuji", "Life and Death", "Lessons in the Fundamentals of Go", "The Breakthrough to Shodan", "Attack and Defense", "38 Basic Joseki", "In the Beginning", "Invincible: The Games of Shusaku", "All About Thickness", "Making Good Shape", "Opening Theory Made Easy", "The Direction of Play"]
L = [dict(id=i + 1, title=t, author=["James Davies", "Toshiro Kageyama", "Otake Hideo"][i % 3], pdf=BIG if i == 0 else fc.pdf(20 + i, t), cover=fc.png(60 + 14 * i, 40 + 9 * i, 90), rating=5 - i % 4, level=LV[i % 5], tags=[["Tesuji"], ["Joseki", "Problems"]][i % 2], text=f"<p>About {t}.</p><p>Second &amp; last.</p>", year=1975 + i) for i, t in enumerate(NAMES)]
L += [dict(id=20 + i, title=f"Get Strong {i}", author="Richard Bozulich", pdf=fc.pdf(5), series="Get Strong", si=i, level=LV[3], lang="spa" if i == 2 else "eng") for i in (10, 2, 1)]
fc.publish(fc.library(L), BOOKS)
os.makedirs(os.path.join(TMP, "web")); os.symlink(ROOT, os.path.join(TMP, "web", "tsumevault"))


class Web(http.server.SimpleHTTPRequestHandler):
    extensions_map = {**http.server.SimpleHTTPRequestHandler.extensions_map, ".mjs": "text/javascript", ".wasm": "application/wasm"}

    def log_message(self, *a):
        pass


web = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Web, directory=os.path.join(TMP, "web")))
threading.Thread(target=web.serve_forever, daemon=True).start()
ORIGIN, API = f"http://127.0.0.1:{web.server_port}", f"http://127.0.0.1:{PORT}"
srv = subprocess.Popen([sys.executable, "tsumevault_server.py", str(PORT)], cwd=RUN, stdout=subprocess.DEVNULL, stderr=open(os.path.join(TMP, "log"), "w"),
                       env={**os.environ, "TSUMEVAULT_TOKEN": "tok", "TSUMEVAULT_ORIGINS": ORIGIN, "TSUMEVAULT_FOX_DAILY": "off", "TSUMEVAULT_VIDEOS_DAILY": "off", "TSUMEVAULT_BOOKS_DIR": BOOKS})


def api(path, body=None):
    with urllib.request.urlopen(urllib.request.Request(API + path, None if body is None else json.dumps(body).encode(), {"X-Auth-Token": "tok"}), timeout=10) as r:
        return json.load(r)


for _ in range(100):
    try:
        api("/books/list"); break
    except OSError:
        time.sleep(0.1)
BK = lambda i=1: api(f"/books/book?id=uuid-{i}")  # noqa: E731
ERR = []


def page(ctx):
    ctx.add_init_script(f"localStorage.setItem('sync_server_url','{API}');localStorage.setItem('sync_token','tok');")
    ctx.route("**/fonts.googleapis.com/**", lambda r: r.fulfill(body="", content_type="text/css"))
    p = ctx.new_page()
    p.on("pageerror", lambda e: ERR.append(str(e)))
    p.goto(ORIGIN + "/tsumevault/books.html"); p.wait_for_selector(".b")
    return p


def shot(p, name):
    if SHOTS:
        os.makedirs(SHOTS, exist_ok=True); p.wait_for_timeout(250); p.screenshot(path=os.path.join(SHOTS, name + ".png"))


def at(p, n, total=120):                                   # la página n, ya pintada
    try:
        p.wait_for_function(f"document.getElementById('rd-page').textContent === '{n} / {total}' && [...document.querySelectorAll('.pg')].length && [...document.querySelectorAll('.pg')].every(d => d.firstChild && d.firstChild.width > 1) && rd.pics.size && [...rd.pics.values()].some(x => x.done && x.c.isConnected)", timeout=8000)
        return True
    except Exception:
        return False


ink = "(() => { const c = document.querySelector('.pg canvas'), d = c.getContext('2d').getImageData(0, 0, c.width, c.height).data; let k = 0; for (let i = 0; i < d.length; i += 4) if (d[i] < 60) k++; return k / (d.length / 4); })()"
tap = lambda p, fx: p.evaluate(f"(() => {{ const r = document.getElementById('rd-stage').getBoundingClientRect(); return [r.left + r.width * {fx}, r.top + r.height / 2]; }})()")  # noqa: E731


CDP = {}


def touch(p, kind, pts):
    if p not in CDP:
        CDP[p] = p.context.new_cdp_session(p)
    CDP[p].send("Input.dispatchTouchEvent", {"type": kind, "touchPoints": [{"x": x, "y": y, "id": i} for i, (x, y) in enumerate(pts)]})


try:
    with sync_playwright() as pw:
        br = pw.chromium.launch()
        # ── PC ──
        ctx = br.new_context(viewport={"width": 1280, "height": 800}); p = page(ctx)
        reqs = []; p.on("request", lambda r: reqs.append((r.url, r.headers.get("range"))) if "/books/file" in r.url else None)
        def llegado():
            return sum(int(b) - int(a) + 1 for _, x in reqs if x for a, b in [x[6:].split("-")])
        check("lista: todos, por niveles", p.locator(".b").count() == 15 and p.locator(".sec").first.inner_text().lower() == "first" and p.inner_text("#count") == "15", p.locator(".sec").all_inner_texts())
        p.wait_for_function("document.querySelectorAll('.cv img[src]').length >= 8"); shot(p, "1_lista")
        check("portadas reducidas y guardadas en el dispositivo", p.evaluate("caches.open('tsumevault-books-data').then(c => c.keys()).then(k => k.filter(r => r.url.includes('cover')).length)") >= 8)
        p.fill("#q", "kageyama life"); check("buscar por autor y título", p.locator(".b .n").all_inner_texts() == ["Life and Death"], p.locator(".b .n").all_inner_texts()); p.fill("#q", "")
        p.select_option("select[title^=Series]", "Get Strong"); check("una serie, en su orden", p.locator(".b .n").all_inner_texts() == ["Get Strong 1", "Get Strong 2", "Get Strong 10"]); p.select_option("select[title^=Series]", "")
        p.click(".b[data-id=uuid-1] .n"); p.wait_for_selector("dialog[open]"); t = p.inner_text("dialog"); shot(p, "2_ficha")
        check("ficha: descripción, datos y botones", "About Tesuji." in t and "Second & last." in t and "1975" in t and "James Davies" in t and "★★★★★" in t, t)
        p.click("dialog .btn.on"); ok = at(p, 1); shot(p, "3_lector")
        check("se abre el libro y se pinta", ok and p.evaluate(ink) > 0.001, p.inner_text("#rd"))
        check("la hoja entera cabe", p.evaluate("(() => { const s = document.getElementById('rd-stage'); return s.scrollHeight <= s.clientHeight + 1 && s.scrollWidth <= s.clientWidth + 1; })()"))
        check("abrir un libro de 6 MB no lo baja entero", 0 < llegado() < 2_500_000, (llegado(), reqs[:5]))
        check("no se ha guardado nada por abrirlo", BK()["page"] is None)
        p.keyboard.press("ArrowRight"); a = at(p, 2); p.mouse.click(*tap(p, .9)); b = at(p, 3); p.mouse.click(*tap(p, .1)); check("pasar página: tecla y lados de la pantalla", a and b and at(p, 2))
        p.wait_for_timeout(1900); check("la página se guarda sola", BK()["page"] == 2 and BK()["pages"] == 120, BK())
        p.click("#rd-page"); p.fill("#rd-top input", "57"); p.keyboard.press("Enter"); check("ir a una página", at(p, 57))
        p.click("#rd-toc"); p.click("dialog .toc >> nth=1"); check("índice del PDF", at(p, 7))
        p.click("#rd-two"); check("dos páginas: 6-7", at(p, "6-7") and p.locator(".pg").count() == 2); shot(p, "4_dos")
        p.keyboard.press("ArrowRight"); check("y la siguiente pareja", at(p, "8-9")); p.click("#rd-two"); check("emparejadas al revés: 7-8", at(p, "7-8")); p.click("#rd-two"); check("de una en una otra vez", at(p, 8) or at(p, 7))
        w = p.evaluate("document.querySelector('.pg').offsetWidth"); p.click("#rd-in"); p.click("#rd-in"); p.wait_for_function(f"document.querySelector('.pg').offsetWidth > {w * 1.5}");
        check("ampliar: más nítida, no estirada", p.wait_for_function("(() => { const d = document.querySelector('.pg'); return Math.abs(d.firstChild.width - d.offsetWidth * devicePixelRatio) < 3; })()")); p.keyboard.press("0")
        p.click("#rd-width"); p.wait_for_function("(() => { const s = document.getElementById('rd-stage'); return s.scrollHeight > s.clientHeight + 50 && Math.abs(document.querySelector('.pg').offsetWidth - s.clientWidth) < 20; })()"); n0 = p.inner_text("#rd-page")
        p.keyboard.press(" "); p.wait_for_timeout(200); y = p.evaluate("document.getElementById('rd-stage').scrollTop"); check("al ancho: el espacio primero baja", y > 100 and p.inner_text("#rd-page") == n0, (y, n0)); shot(p, "5_ancho"); p.click("#rd-width")
        p.evaluate("rdGo(120)"); at(p, 120); p.keyboard.press("ArrowRight"); p.click("#toast button"); p.wait_for_function("document.getElementById('rd-read').classList.contains('ok')"); check("al acabar, ofrece marcarlo como leído", BK()["read"] is True)
        p.evaluate("rdGo(33)"); at(p, 33); p.keyboard.press("Escape"); p.wait_for_function("!document.getElementById('app').classList.contains('open')"); p.wait_for_timeout(300)
        check("al cerrar se guarda la página y se vuelve a la lista", BK()["page"] == 33 and p.locator("#rd").is_hidden(), BK())
        check("el PDF se pide por trozos y con la clave", reqs and all(r[0].count("tok") == 0 for r in reqs) and any(r[1] for r in reqs), reqs[:4])

        # ── seguir en el móvil ──
        api("/books/state", {"id": "uuid-1", "read": False}); time.sleep(1.1); api("/books/state", {"id": "uuid-3", "page": 4, "pages": 22})
        m = br.new_context(**{k: v for k, v in pw.devices["Galaxy S9+"].items() if k != "default_browser_type"}); q = page(m)
        check("móvil: a medias arriba, lo último primero", q.locator(".sec").first.inner_text().lower() == "continue" and q.locator(".b .n").all_inner_texts()[:2] == ["Lessons in the Fundamentals of Go", "Tesuji"], q.locator(".b .n").all_inner_texts()[:3])
        check("móvil: no se sale por los lados", q.evaluate("document.documentElement.scrollWidth <= innerWidth && document.getElementById('list').scrollWidth <= innerWidth")); shot(q, "6_movil")
        q.tap(".b[data-id=uuid-1] .n"); q.wait_for_selector("dialog[open]"); shot(q, "7_movil_ficha"); q.tap("dialog .btn >> text=✕")
        api("/books/state", {"id": "uuid-1", "page": 35, "pages": 120, "v": BK()["v"]})      # mientras, en el PC
        q.tap(".b[data-id=uuid-1] .btn"); check("móvil: sigue por la última página del otro dispositivo", at(q, 35), q.inner_text("#rd")); shot(q, "8_movil_lector")
        check("móvil: ocupa todo el ancho y se ve nítida", q.evaluate("(() => { const d = document.querySelector('.pg'); return Math.abs(d.offsetWidth - innerWidth) < 3 && d.firstChild.width > innerWidth * 2; })()"), q.evaluate("[document.querySelector('.pg').offsetWidth, innerWidth]"))
        x, y = tap(q, .5); q.touchscreen.tap(x, y); q.wait_for_timeout(300); check("tocar en el centro esconde las barras", q.locator("#rd-top").is_hidden() and at(q, 35)); q.wait_for_timeout(300); shot(q, "9_movil_limpio")
        q.touchscreen.tap(*tap(q, .9)); check("tocar a la derecha: siguiente", at(q, 36))
        W = q.evaluate("innerWidth")
        touch(q, "touchStart", [(W * .8, 400)]); [touch(q, "touchMove", [(W * f, 402)]) for f in (.6, .4, .2)]; touch(q, "touchEnd", []); check("deslizar a la izquierda: siguiente (una sola)", at(q, 37), q.inner_text("#rd-page"))
        q.wait_for_timeout(500); w0 = q.evaluate("document.querySelector('.pg').offsetWidth")
        touch(q, "touchStart", [(W / 2 - 40, 400), (W / 2 + 40, 400)]); [touch(q, "touchMove", [(W / 2 - d, 400), (W / 2 + d, 400)]) for d in (60, 80, 100)]; touch(q, "touchEnd", [])
        q.wait_for_function(f"document.querySelector('.pg').offsetWidth > {w0 * 2}"); z = q.evaluate("[document.querySelector('.pg').offsetWidth, document.getElementById('rd-stage').scrollLeft, document.getElementById('rd-pages').style.transform]")
        check("dos dedos: amplía donde se pellizca", abs(z[0] / w0 - 2.5) < .1 and abs(z[1] - .75 * W) < 12 and z[2] == "", (z, w0)); shot(q, "10_movil_zoom")
        touch(q, "touchStart", [(W * .8, 400)]); [touch(q, "touchMove", [(W * f, 402)]) for f in (.6, .4, .2)]; touch(q, "touchEnd", []); q.wait_for_timeout(300); check("ampliada, arrastrar mueve la hoja y no pasa página", q.inner_text("#rd-page") == "37 / 120")
        q.set_viewport_size({"width": 740, "height": 360}); q.evaluate("rdZoom(1)"); q.wait_for_function("Math.abs(document.querySelector('.pg').offsetWidth - document.getElementById('rd-stage').clientWidth) < 16"); check("tumbado: al ancho", True); shot(q, "11_movil_tumbado"); q.set_viewport_size({"width": W, "height": 658})
        q.go_back(); q.wait_for_timeout(400); check("«atrás» vuelve a la lista y guarda", q.locator("#rd").is_hidden() and BK()["page"] == 37 and "books.html" in q.url, BK())
        q.tap(".b[data-id=uuid-1] .btn"); at(q, 37); q.evaluate("rdTurn(1)"); at(q, 38); q.wait_for_timeout(1200); q.evaluate("rdTurn(1)"); at(q, 39); q.goto(ORIGIN + "/tsumevault/manifest.json"); q.goto(ORIGIN + "/tsumevault/books.html"); q.wait_for_selector(".b"); check("salir de golpe no pierde la página: se envía al volver", BK()["page"] == 39 and q.evaluate("localStorage.getItem('books_pending_v1')") == "{}" and "p. 39 of 120" in q.inner_text(".b[data-id=uuid-1]"), (BK()["page"], q.inner_text(".b[data-id=uuid-1]"))); check("y se empieza por la lista", q.locator("#rd").is_hidden())
        q.tap(".b[data-id=uuid-1] .btn"); at(q, 39); m.set_offline(True); q.evaluate("rdTurn(1)"); at(q, 40); q.wait_for_timeout(900); a = BK()["page"]; m.set_offline(False); q.wait_for_timeout(700); check("sin conexión un momento: se guarda al recuperarla", a == 39 and BK()["page"] == 40, (a, BK()["page"])); q.go_back(); q.wait_for_timeout(300)
        # se cambia el PDF en Calibre
        L[0]["pdf"] = fc.pdf(30, "Tesuji nuevo"); fc.publish(fc.library(L), BOOKS); q.reload(); q.wait_for_selector(".b"); q.tap(".b[data-id=uuid-1] .btn"); check("PDF cambiado y más corto: avisa y no se pasa", at(q, 30, 30) and "changed" in q.inner_text("#toast"), q.inner_text("#rd-page")); q.go_back(); q.wait_for_timeout(300)
        # sin conexión
        m.set_offline(True); q.evaluate("bkLoad()"); q.wait_for_function("document.getElementById('off').offsetWidth > 0"); check("sin conexión: la última lista, y lo dice", q.locator(".b").count() == 15)
        q.tap(".b[data-id=uuid-2] .btn"); q.wait_for_function("document.getElementById('rd-msg').textContent === 'No connection'"); check("sin conexión un libro no se abre, y lo dice", True); m.set_offline(False)
        check("sin errores en la página", ERR == [], ERR)
        br.close()
finally:
    srv.terminate(); srv.wait(); web.shutdown(); shutil.rmtree(TMP, ignore_errors=True)
print(f"\nRESULTADO LIBROS (Chrome): {N - len(FAILS)}/{N} PASS")
sys.exit(1 if FAILS else 0)
