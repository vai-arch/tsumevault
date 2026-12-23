#!/usr/bin/env python3
"""VA1–VA5: recorrido de videos.html en Chrome, en PC y en móvil, con el servidor de verdad, un YouTube simulado y un
reproductor falso (el de verdad necesita internet).  python tests/test_videos_browser.py [carpeta de capturas]
Necesita playwright y Chrome; si faltan, se salta."""
import functools, http.server, json, os, shutil, sqlite3, subprocess, sys, tempfile, threading, time, urllib.error, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path[:0] = [HERE]
from fake_youtube import KEY, FakeYouTube  # noqa: E402
try:
    from playwright.sync_api import sync_playwright
except ImportError:
    print("SALTADO: falta playwright\nRESULTADO VIDEOS (Chrome): SALTADO"); sys.exit(0)
SHOTS = sys.argv[1] if len(sys.argv) > 1 else None
N, FAILS, PORT, PAGE = 0, [], 3493, []
TMP = tempfile.mkdtemp(prefix="vb_")


def check(name, cond, extra=""):
    global N
    N += 1
    print(("PASS " if cond else "FAIL ") + name + (f"  {extra}" if extra != "" and not cond else ""))
    if not cond:
        FAILS.append(name)


Y = FakeYouTube()
A, B = "UC" + "a" * 22, "UC" + "b" * 22
T = ["What To Look For in a Cross-Cut Fight", "Little Lessons — How To Handle This Deep Invasion", "SDK to Dan - Surrounding Wins the Game", "DDK to SDK - Letting Them Have It Is Sometimes the Right Answer in the Opening"]
Y.add_channel(A, "Triton Baduk", "@triton", [f"tritonvid{n:02d}" for n in range(75)], ["tritonshrt1"], ["tritonlive1"], ["tritonmemb1"])
Y.add_channel(B, "dwyrin", "@dwyrin", [f"dwyrinvid{n:02d}" for n in range(8)])
for n, v in enumerate(Y.videos.values()):
    v["title"] = f"{T[n % 4]} #{n}"
Y.videos["tritonvid03"]["embed"] = False
Y.channels[A]["playlists"] = [("PLsdktodan00", "SDK to Dan", [f"tritonvid{n:02d}" for n in (12, 10, 11)] + ["dwyrinvid00"]), ("PLbasics0000", "DDK to SDK Basics", ["tritonvid20", "privado1"])]
RUN = os.path.join(TMP, "server"); os.makedirs(os.path.join(RUN, "videos"))
for f in os.listdir(os.path.join(ROOT, "server")):
    if f.endswith((".py", ".json")):
        shutil.copy(os.path.join(ROOT, "server", f), RUN)
sqlite3.connect(os.path.join(RUN, "tsumeVault.db")).executescript(open(os.path.join(ROOT, "server", "db_schema.sql"), encoding="utf-8", errors="replace").read().replace("CREATE TABLE sqlite_sequence(name,seq);", ""))
open(os.path.join(RUN, "videos", "youtube_key.txt"), "w").write(KEY)
os.makedirs(os.path.join(TMP, "web")); os.symlink(ROOT, os.path.join(TMP, "web", "tsumevault"))


class Web(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


web = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Web, directory=os.path.join(TMP, "web")))
threading.Thread(target=web.serve_forever, daemon=True).start()
ORIGIN = f"http://127.0.0.1:{web.server_port}"
API = f"http://127.0.0.1:{PORT}"
srv = subprocess.Popen([sys.executable, "tsumevault_server.py", str(PORT)], cwd=RUN, stdout=subprocess.DEVNULL, stderr=open(os.path.join(TMP, "log"), "w"),
                       env={**os.environ, "TSUMEVAULT_TOKEN": "tok", "TSUMEVAULT_YT_API": Y.url, "TSUMEVAULT_YT_WAIT": "0", "TSUMEVAULT_ORIGINS": ORIGIN, "TSUMEVAULT_FOX_DAILY": "off", "TSUMEVAULT_VIDEOS_DAILY": "off"})


def api(path, body=None):
    with urllib.request.urlopen(urllib.request.Request(API + path, None if body is None else json.dumps(body).encode(), {"X-Auth-Token": "tok"}), timeout=10) as r:
        return json.load(r)


for _ in range(100):
    try:
        api("/videos/status"); break
    except OSError:
        time.sleep(0.1)

FAKE_YT = """window.YT = { Player: function (id, o) { const me = this; window.P = this; this.t = o.playerVars.start; this.vid = o.videoId; this.st = -1; this.log = [[o.videoId, o.playerVars.start]];
  const el = document.getElementById(id); el.style.cssText = 'background:#241c10;color:#a89880;display:flex;align-items:center;justify-content:center'; el.textContent = 'YouTube';
  me.getCurrentTime = () => me.t; me.set = (s) => { me.st = s; o.events.onStateChange({ data: s }); }; me.pauseVideo = () => { if (me.st === 1) me.set(2); }; me.stopVideo = () => me.set(5);
  me.loadVideoById = (x) => { me.vid = x.videoId; me.t = x.startSeconds; me.log.push([x.videoId, x.startSeconds]); me.set(1); }; me.seekTo = (s) => { me.seeks = (me.seeks || 0) + 1; me.t = s; }; me.getDuration = () => me.dur || 0; me.fail = (c) => o.events.onError({ data: c });
  setTimeout(() => { o.events.onReady({}); me.set(1); }, 30); } }; window.onYouTubeIframeAPIReady();"""


vdok = lambda p: p.evaluate("vdWant") == 0  # noqa: E731 — el vídeo ya está en su sitio


def new_page(br, mobile=False):
    c = br.new_context(viewport={"width": 390, "height": 800} if mobile else {"width": 1280, "height": 800}, has_touch=mobile, is_mobile=mobile, service_workers="block")
    c.add_init_script(f"localStorage.setItem('sync_server_url', '{API}'); localStorage.setItem('sync_token', 'tok');")
    c.route("https://www.youtube.com/iframe_api", lambda r: r.fulfill(body=FAKE_YT, content_type="text/javascript"))
    c.route(lambda u: "ytimg" in u or "https://x/" in u, lambda r: r.fulfill(body="<svg xmlns='http://www.w3.org/2000/svg' width='320' height='180'><rect width='320' height='180' fill='#b98b45'/><circle cx='120' cy='90' r='30'/><circle cx='190' cy='90' r='30' fill='#fff'/></svg>", content_type="image/svg+xml"))
    c.route("https://fonts.googleapis.com/**", lambda r: r.abort())
    p = c.new_page()
    p.errs = []
    PAGE.append(p)
    p.on("pageerror", lambda e: p.errs.append(str(e)))
    p.on("dialog", lambda d: d.accept())
    return p


def shot(p, name):
    if SHOTS:
        os.makedirs(SHOTS, exist_ok=True); p.wait_for_timeout(250); p.screenshot(path=os.path.join(SHOTS, name + ".png"))


titles = lambda p: p.eval_on_selector_all("#list .v", "e => e.map(x => x.dataset.id)")  # noqa: E731


def until(f, s=8):
    t = time.time() + s
    while time.time() < t:
        try:
            if f():
                return True
        except Exception:  # noqa: BLE001 — a mitad de un repintado
            pass
        PAGE[-1].wait_for_timeout(50)           # no time.sleep: las peticiones interceptadas (c.route) esperan a que se atienda a Playwright
    return False


try:
    with sync_playwright() as pw:
        br = pw.chromium.launch(channel="chrome")
        p = new_page(br)
        p.goto(ORIGIN + "/tsumevault/videos.html")
        check("biblioteca vacía: dice qué hacer", until(lambda: "Go to Channels" in p.inner_text("#list")), p.inner_text("#list"))
        # ── seguir un canal ──
        p.click("text=Channels"); p.fill("#add-url", "https://www.youtube.com/@triton"); p.keyboard.press("Enter")
        check("canal seguido y leído", until(lambda: "0 of 77" in p.inner_text("#list") or "0 of 78" in p.inner_text("#list")), p.inner_text("#list"))
        shot(p, "canales")
        p.click("#list .c"); until(lambda: p.is_visible("text=SDK to Dan"))
        t = p.inner_text("#list")
        check("canal: todos, sin playlist y sus playlists con avisos", "All videos" in t and "In no playlist" in t and "1 from other channels" in t and "1 private" in t, t)
        shot(p, "canal")
        p.click("#list .c:has-text('SDK to Dan') .btn")
        check("playlist entera", until(lambda: "3 videos added · 1 from other channels" in p.inner_text("#toast")) and until(lambda: "3 of 4" in p.inner_text("#list")), p.inner_text("#toast"))
        p.click("#list .c:has-text('SDK to Dan') .n")
        check("vídeos de la playlist en orden, con el de otro canal marcado", until(lambda: titles(p) == ["tritonvid12", "tritonvid10", "tritonvid11", "dwyrinvid00"]) and p.locator(".v", has_text="other channel").count() == 1, titles(p))
        p.click("#bar .btn >> nth=0"); until(lambda: p.is_visible("text=All videos")); p.click("text=All videos")
        until(lambda: len(titles(p)) == 60)
        check("catálogo por páginas", len(titles(p)) == 60 and "More (" in p.inner_text(".more"), len(titles(p)))
        p.click(".more")
        check("más", until(lambda: len(titles(p)) == 77 and p.locator(".more").count() == 0), len(titles(p)))
        p.locator("#q").press_sequentially("deep #1")
        check("buscar sin perder el cursor", until(lambda: 0 < len(titles(p)) < 20) and p.evaluate("document.activeElement.id") == "q" and p.input_value("#q") == "deep #1", (titles(p), p.input_value("#q")))
        n = len(titles(p))
        p.click("#list .v .ck >> nth=0"); p.click("#selbar >> text=all (")
        check("selección múltiple", until(lambda: f"{n} selected" in p.inner_text("#selbar")), p.inner_text("#selbar"))
        shot(p, "seleccion")
        p.click("#selbar [title='Add to your library']")
        check("añadir varios", until(lambda: f"{n} videos added" in p.inner_text("#toast")) and until(lambda: p.locator("#list .v .btn.ok").count() == n) and not p.is_visible("#selbar"), p.inner_text("#toast"))
        p.evaluate("vdS.tab = 'lib'; vdS.pl = 'PLbasics0000'; vdLoad()")     # filtro guardado de una playlist que no está elegida
        check("filtro de una playlist no elegida: se quita y sale la biblioteca", until(lambda: p.evaluate("vdS.pl") == "" and len(titles(p)) >= 3) and "SDK to Dan" in p.inner_text("#bar") and "Basics" not in p.inner_text("#bar"), p.inner_text("#bar"))
        # ── ver un vídeo ──
        p.click("#tabs >> text=Library"); until(lambda: len(titles(p)) == n + 3)
        first = titles(p)[0]
        p.click("#list .v .x >> nth=0")
        check("se abre y empieza desde el principio", until(lambda: p.evaluate("window.P && P.st === 1 && P.log[0]") == [first, 0]))
        p.evaluate("P.t = 300; P.pauseVideo()")
        check("al pausar se guarda por dónde ibas", until(lambda: api("/videos/video?id=" + first)["pos"] == 300))
        second = titles(p)[1]
        p.click("text=Next ▶")
        check("siguiente de la lista", until(lambda: p.evaluate("P.vid") == second) and until(lambda: second in (p.get_attribute("#list .v.cur", "data-id") or "")))
        p.evaluate("P.t = 40"); p.click(f"#list .v[data-id={first}] .x")
        check("al cambiar de vídeo se guarda el anterior y se sigue por donde ibas", until(lambda: api("/videos/video?id=" + second)["pos"] == 40) and until(lambda: p.evaluate("P.log.at(-1)") == [first, 297]), p.evaluate("P.log"))
        api("/videos/state", {"id": second, "pos": 700, "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time()))})
        p.click(f"#list .v[data-id={second}] .x")
        check("si se siguió en otro dispositivo, manda lo último", until(lambda: p.evaluate("P.log.at(-1)") == [second, 697]), p.evaluate("P.log"))
        until(lambda: p.evaluate("vdWant") == 0)
        # ── al reabrir: un anuncio o un arranque desde el principio no borran por dónde se iba ──
        pos = lambda i: api("/videos/video?id=" + i)["pos"]                                       # noqa: E731
        p.click(f"#list .v[data-id={first}] .x"); until(lambda: p.evaluate("P.vid") == first); p.evaluate("vdWant = 297; P.dur = 20; P.t = 3; P.set(1)"); p.wait_for_timeout(1800)
        p.evaluate("P.set(2)"); p.wait_for_timeout(400)
        check("cerrar durante el anuncio: no se guarda ni se toca el reproductor", pos(first) in (297, 300) and not p.evaluate("P.seeks") and p.evaluate("vdPos()") == 297, (pos(first), p.evaluate("P.seeks")))
        p.evaluate("P.dur = 1800; P.t = 297; P.set(1)"); until(lambda: p.evaluate("vdWant") == 0); p.evaluate("P.t = 320; P.set(2)")
        check("pasado el anuncio, se guarda como siempre", until(lambda: pos(first) == 320), pos(first))
        p.evaluate("P.dur = 15; P.t = 5; P.set(1); P.set(2)"); p.wait_for_timeout(400); check("anuncio a mitad: tampoco se guarda", pos(first) == 320, pos(first))
        p.evaluate("P.dur = 1800; vdWant = 317; vdTries = 0; P.t = 2; P.set(1)")
        check("si arranca desde el principio, se le lleva al sitio", until(lambda: p.evaluate("P.t") == 317 and p.evaluate("vdWant") == 0) and pos(first) == 320, (p.evaluate("P.t"), pos(first)))
        p.evaluate("P.t = 30; P.set(2)"); check("volver atrás a propósito se respeta", until(lambda: pos(first) == 30), pos(first))
        p.evaluate("P.t = 300; P.set(1); P.set(2)"); until(lambda: pos(first) == 300)
        p.evaluate("P.dur = 0"); p.click(f"#list .v[data-id={second}] .x"); until(lambda: p.evaluate("P.vid") == second and vdok(p))
        p.evaluate("P.t = 1700; P.set(2)")
        check("cerca del final se marca visto solo", until(lambda: p.locator("#acts .btn.ok", has_text="Seen").count() == 1))
        p.click("#tabs >> text=Library")
        check("la biblioteca separa lo que está a medias", until(lambda: p.inner_text("#list .sec >> nth=0").upper() == "CONTINUE" and titles(p)[0] == first and second not in titles(p)), titles(p)[:3])
        p.click("#info .chip:has-text('Joseki')"); until(lambda: p.locator("#info .chip.on").count() == 1)
        p.click(f"#list .v[data-id={first}] .x"); until(lambda: p.evaluate("P.vid") == first)
        p.click("#info .chip:has-text('Tsumego')"); until(lambda: p.locator("#info .chip.on", has_text="Tsumego").count() == 1)
        shot(p, "biblioteca")
        p.click("#bar .chip:has-text('Tsumego')")
        check("etiquetar y filtrar", until(lambda: titles(p) == [first]), titles(p))
        p.click("#bar .chip:has-text('Tsumego')"); until(lambda: len(titles(p)) > 3)
        p.click("#info .chip:has-text('…')"); p.fill("dialog .tr input[placeholder='new…'] >> nth=0", "Ko fights"); p.keyboard.press("Enter")
        check("crear una etiqueta", until(lambda: p.locator("#info .chip", has_text="Ko fights").count() == 1))
        shot(p, "etiquetas"); p.click("dialog >> text=Close")
        p.click(f"#list .v[data-id={first}] .a .btn")
        check("marcar visto desde la lista", until(lambda: first not in titles(p)) and api("/videos/video?id=" + first)["seen_at"])
        x = titles(p)[2]
        p.click(f"#list .v[data-id={x}] .ck"); p.click("#selbar [title^='Remove']")
        gone = until(lambda: x not in titles(p)); p.click("#toast >> text=Undo")
        check("quitar y deshacer", gone and until(lambda: x in titles(p)))
        # ── no se puede incrustar, desaparecido, error del reproductor ──
        api("/videos/select", {"add": ["tritonvid03", "tritonvid04", "tritonvid05"]})
        con = sqlite3.connect(os.path.join(RUN, "videos", "videos.db"), timeout=10)
        con.execute("UPDATE videos SET state='gone' WHERE id='tritonvid04'"); con.commit()
        api("/videos/copy", {"id": "tritonvid04", "status": "ok", "file": "Triton Baduk/2026 x [tritonvid04].mkv", "size": 90 * 2 ** 20, "duration_s": 1800, "vcodec": "av1", "acodec": "opus", "height": 720, "pc": "casa"})
        api("/videos/copy", {"id": "tritonvid05", "status": "ok", "file": "Triton Baduk/y [tritonvid05].mkv", "size": 300 * 2 ** 20, "duration_s": 1800, "vcodec": "h264", "acodec": "aac", "height": 720, "pc": "casa"})
        api("/videos/copy", {"id": "tritonvid10", "status": "error", "error": "Sign in to confirm your age", "impossible": True})
        p.reload(); until(lambda: len(titles(p)) > 3)
        p.click("#list .v[data-id=tritonvid03] .x")
        check("no incrustable: lo dice, con enlace", until(lambda: "does not allow" in p.inner_text("#nope")) and p.get_attribute("#nope a", "href").endswith("tritonvid03"))
        p.click("#list .v[data-id=tritonvid04] .x")
        check("desaparecido: dice dónde está la copia", until(lambda: "no longer on YouTube" in p.inner_text("#nope") and "[tritonvid04].mkv" in p.inner_text("#nope")), p.inner_text("#nope"))
        p.click("#list .v[data-id=tritonvid05] .x"); until(lambda: p.evaluate("window.P && P.vid") == "tritonvid05" and p.evaluate("P.st") == 1)
        check("al pasar a uno que sí, se quita el aviso", not p.is_visible("#nope"))
        p.evaluate("P.fail(150)")
        check("error del reproductor: enlace a YouTube", until(lambda: p.is_visible("#nope a")))
        # ── copias ──
        p.click("#tabs >> text=Copies"); until(lambda: len(titles(p)) == 2)
        check("copias: por MB/min y con el total", titles(p) == ["tritonvid05", "tritonvid04"] and "390 MB · 2 videos" in p.inner_text("#bar") and "10.0 MB/min" in p.inner_text("#list"), p.inner_text("#bar"))
        shot(p, "copias")
        p.select_option("#bar select >> nth=0", "errors")
        check("copias que no han salido, y reintentar", until(lambda: "Sign in to confirm your age" in p.inner_text("#list")) and (p.click("#list .v .a .btn") or until(lambda: "Nothing here" in p.inner_text("#list"))), p.inner_text("#list"))
        # ── novedades ──
        for i in ("nuevovideo1", "nuevovideo2", "nuevovideo3"):
            Y.videos[i] = dict(Y.videos["tritonvid00"], title="New " + i, pub="2026-12-31T00:00:00Z"); Y.channels[A]["lists"]["UULF"].insert(0, i)
        p.click("#tabs >> text=Channels"); until(lambda: len(titles(p)) > 0)
        check("Channels recuerda dónde estabas; otra pulsación vuelve al principio", len(titles(p)) > 0); p.click("#tabs >> text=Channels")
        p.click("#list .c"); until(lambda: p.is_visible("#bar >> text=↻")); p.click("#bar >> text=↻")
        check("leer el canal ahora: sale el contador", until(lambda: p.inner_text("#n-news") == "3"), p.inner_text("#n-news"))
        p.click("#tabs >> text=New"); until(lambda: len(titles(p)) == 3)
        shot(p, "novedades")
        p.click("#list .v[data-id=nuevovideo1] [title^='Add']"); a = until(lambda: p.inner_text("#n-news") == "2" and "nuevovideo1" not in titles(p))
        p.click("#list .v[data-id=nuevovideo2] [title^='Not']"); b = until(lambda: p.inner_text("#n-news") == "1")
        p.click("#toast >> text=Undo"); c = until(lambda: p.inner_text("#n-news") == "2" and "nuevovideo2" in titles(p))
        p.click("#bar >> text=✕ all")
        check("novedades: añadir, descartar, deshacer y todas", a and b and c and until(lambda: p.inner_text("#n-news") == "" and "Nothing new" in p.inner_text("#list")), (a, b, c))
        # ── sin conexión ──
        p.click("#tabs >> text=Library"); until(lambda: len(titles(p)) > 3); k = titles(p)
        p.context.set_offline(True); p.click("#tabs >> text=New"); p.click("#tabs >> text=Library")
        check("sin conexión: la última lista, y se avisa", until(lambda: titles(p) == k and p.is_visible("#off")))
        p.click("#list .v .a .btn >> nth=0")
        check("sin conexión: un cambio no se da por hecho", until(lambda: "No connection" in p.inner_text("#toast")) and titles(p) == k)
        p.context.set_offline(False)
        check("PC: sin errores de JavaScript", p.errs == [], p.errs)
        # ── móvil ──
        m = new_page(br, True)
        m.goto(ORIGIN + "/tsumevault/videos.html"); until(lambda: len(titles(m)) > 3)
        shot(m, "movil_lista")
        wide = lambda: m.evaluate("document.documentElement.scrollWidth - innerWidth")  # noqa: E731
        check("móvil: la lista cabe a lo ancho", wide() <= 0 and m.evaluate("Math.max(...[...document.querySelectorAll('#left *')].map(e => e.getBoundingClientRect().right))") <= 390.5)
        m.tap("#list .v .x >> nth=0"); until(lambda: m.evaluate("window.P && P.st === 1"))
        check("móvil: el vídeo es otra pantalla y cabe", m.is_visible("#view") and not m.is_visible("#left") and m.is_visible("#back") and wide() <= 0)
        shot(m, "movil_video")
        v0 = m.evaluate("P.vid"); m.evaluate("P.t = 500"); m.go_back()
        check("móvil: «atrás» vuelve a la lista, pausa y guarda", until(lambda: m.is_visible("#left") and not m.is_visible("#view")) and m.evaluate("P.st") == 2 and until(lambda: api("/videos/video?id=" + v0)["pos"] == 500))
        check("móvil: y el vídeo sube solo a Continue", until(lambda: titles(m)[0] == v0 and m.inner_text("#list .sec >> nth=0").upper() == "CONTINUE"), titles(m)[:3])
        # la copia: el botón dice cómo está, avisa al cambiar y se ve en la lista
        m.tap(f"#list .v[data-id={v0}] .x"); a = until(lambda: m.is_visible("#info >> text=Will be copied")); m.click("#info >> text=Will be copied")
        b = until(lambda: m.is_visible("#info >> text=No copy") and "will not be copied" in m.inner_text("#toast")) and not api("/videos/video?id=" + v0)["copy"]; ancho = wide(); shot(m, "movil_sin_copia")
        m.tap("#back"); until(lambda: m.is_visible("#left")); c = "no copy" in m.inner_text(f"#list .v[data-id={v0}]"); shot(m, "movil_sin_copia_lista")
        m.tap(f"#list .v[data-id={v0}] .x"); m.click("#info >> text=No copy"); d = until(lambda: "Your PC will copy" in m.inner_text("#toast")) and api("/videos/video?id=" + v0)["copy"] == 1
        m.tap("#back"); until(lambda: m.is_visible("#left"))
        check("copia: el botón dice cómo está, avisa y se marca en la lista", a and b and c and d and ancho <= 0 and "no copy" not in m.inner_text(f"#list .v[data-id={v0}]"), (a, b, c, d, ancho))
        # con la playlist: a medias arriba, el curso debajo, y «Next» sigue el curso
        api("/videos/state", {"id": "tritonvid11", "pos": 200}); m.evaluate("vdS.pl = 'PLsdktodan00'; vdS.seen = 'all'; vdLoad()")
        check("con playlist: lo que está a medias, arriba", until(lambda: titles(m)[0] == "tritonvid11") and "Continue".upper() in m.inner_text("#list").upper(), titles(m))
        shot(m, "movil_playlist"); m.evaluate("vdS.pl = ''; vdS.seen = '0'; vdLoad()")
        # fuera de la biblioteca: aviso y botón
        out = next(v["id"] for v in api("/videos/catalog?channel=" + A + "&set=all&limit=200")["videos"] if not v["lib"] and v["state"] == "ok" and v["embed"])
        m.evaluate(f"vdGet('/videos/video?id={out}').then(v => vdOpen(v))")
        check("fuera de la biblioteca: se avisa de que no se guarda", until(lambda: m.is_visible("#info .warn")) and "will not be saved" in m.inner_text("#info .warn") and wide() <= 0)
        until(lambda: m.evaluate("P.vid") == out); shot(m, "movil_aviso"); m.evaluate("P.t = 90; P.set(2)"); m.wait_for_timeout(400); x = api("/videos/video?id=" + out)["pos"]
        m.click("#info .warn .btn"); y = until(lambda: m.locator("#info .warn").count() == 0); m.evaluate("P.t = 120; P.set(1); P.set(2)")
        check("se añade con el botón, el aviso se va y desde ahí se guarda", not x and y and until(lambda: api("/videos/video?id=" + out)["pos"] == 120), (x, y))
        m.go_back(); until(lambda: m.is_visible("#left"))
        m.tap(f"#list .v[data-id={v0}] .x")
        check("móvil: se puede volver a abrir el mismo", until(lambda: m.is_visible("#view")))
        m.set_viewport_size({"width": 800, "height": 390}); m.wait_for_timeout(200)
        check("móvil tumbado: el vídeo ocupa la pantalla", m.evaluate("document.getElementById('frame').getBoundingClientRect().height") >= 385 and not m.is_visible("#hdr"))
        m.set_viewport_size({"width": 390, "height": 800}); m.tap("#back"); until(lambda: m.is_visible("#left"))
        m.tap("#tabs >> text=Channels"); until(lambda: m.locator("#list .c").count() > 0); m.tap("#list .c >> nth=0"); until(lambda: m.is_visible("text=All videos")); shot(m, "movil_canal")
        check("móvil: sin errores de JavaScript", m.errs == [] and wide() <= 0, m.errs)
        # ── clave mala ──
        q = new_page(br); q.add_init_script("localStorage.setItem('sync_token', 'mala')"); q.goto(ORIGIN + "/tsumevault/videos.html")
        check("token incorrecto: lo dice", until(lambda: "token" in q.inner_text("#list")), q.inner_text("#list"))
        h = new_page(br); h.goto(ORIGIN + "/tsumevault/tsumevault.html", wait_until="commit"); h.wait_for_selector("#videos-btn", timeout=20000, state="attached")
        check("botón en TsumeVault junto al del archivo", "videos.html" in h.get_attribute("#videos-btn", "onclick") and h.evaluate("document.getElementById('archive-btn').nextElementSibling.id") == "videos-btn")
        br.close()
finally:
    srv.terminate(); srv.wait(10); shutil.rmtree(TMP, ignore_errors=True)
print(f"\nRESULTADO VIDEOS (Chrome): {N - len(FAILS)}/{N} PASS" + ("" if not FAILS else "  FALLAN: " + "; ".join(FAILS)))
sys.exit(1 if FAILS else 0)
