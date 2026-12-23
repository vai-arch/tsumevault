#!/usr/bin/env python3
"""Entrega 3: tools/videos_copiar.py con el servidor de verdad, ffmpeg de verdad y un yt-dlp falso.  python tests/test_videos_copiar.py"""
import json, os, shutil, socket, sqlite3, stat, subprocess, sys, tempfile, time, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path[:0] = [HERE, os.path.join(ROOT, "tools")]
from fake_youtube import KEY, FakeYouTube  # noqa: E402
if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
    print("SALTADO: falta ffmpeg\nRESULTADO VIDEOS (copias): SALTADO"); sys.exit(0)
import videos_copiar as vc  # noqa: E402
N, FAILS, PORT = 0, [], 3494
TMP = tempfile.mkdtemp(prefix="vc_")


def check(name, cond, extra=""):
    global N
    N += 1
    print(("PASS " if cond else "FAIL ") + name + (f"  {extra}" if extra != "" and not cond else ""))
    if not cond:
        FAILS.append(name)


# ══ Nombres ══
check("nombres válidos en Windows", [vc.limpio(x, 40) for x in ('¿Qué? a/b: "c" <d>|*', "Fin...  ", "con", "CON.txt", "", "a" * 60)] == ["¿Qué a b c d", "Fin", "_con", "_CON.txt", "sin nombre", "a" * 40],
      [vc.limpio(x, 40) for x in ('¿Qué? a/b: "c" <d>|*', "Fin...  ", "con", "CON.txt", "", "a" * 60)])
check("ruta de una copia", vc.destino({"id": "BFH8MiclSR4", "channel": "Triton Baduk", "title": "SDK to Dan: ¿Why?", "pub": "2026-09-14T21:05:12Z"}) == "Triton Baduk/2026-09-14 SDK to Dan ¿Why [BFH8MiclSR4].mkv")

# ══ Montaje ══
Y = FakeYouTube()
A = "UC" + "a" * 22
IDS = [f"copiavid{n:03d}" for n in range(12)]
Y.add_channel(A, "Triton: Baduk", "@triton", IDS, playlists=[("PLcurso00000", "DDK: to SDK?", [IDS[2], IDS[0], IDS[1]]), ("PLrepaso0000", "Repaso", [IDS[1], IDS[3], IDS[9]]), ("PLcurso20000", "DDK to SDK", [IDS[5]]), ("PLnoelegida0", "No elegida", [IDS[4]])])
for i in IDS:
    Y.videos[i]["dur"] = "PT12S"
RUN, BASE = os.path.join(TMP, "server"), os.path.join(TMP, "videos")
os.makedirs(os.path.join(RUN, "videos")); os.makedirs(BASE)
for f in os.listdir(os.path.join(ROOT, "server")):
    if f.endswith((".py", ".json")):
        shutil.copy(os.path.join(ROOT, "server", f), RUN)
sqlite3.connect(os.path.join(RUN, "tsumeVault.db")).executescript(open(os.path.join(ROOT, "server", "db_schema.sql"), encoding="utf-8", errors="replace").read().replace("CREATE TABLE sqlite_sequence(name,seq);", ""))
open(os.path.join(RUN, "videos", "youtube_key.txt"), "w").write(KEY)
MK = lambda name, *a: subprocess.run(["ffmpeg", "-v", "error", "-y", *a, os.path.join(TMP, name)], check=True)  # noqa: E731
SRC = ["-f", "lavfi", "-i", "testsrc=s=320x180:r=10:d={}", "-f", "lavfi", "-i", "sine=d={}"]
for name, d, extra in (("ok.mkv", 12, []), ("corto.mkv", 4, []), ("mudo.mkv", 12, ["-an"])):
    MK(name, *[x.format(d) for x in SRC], "-c:v", "libx264", "-c:a", "aac", *extra)
b = open(os.path.join(TMP, "ok.mkv"), "rb").read()
open(os.path.join(TMP, "roto.mkv"), "wb").write(b"no es un video")
# yt-dlp falso: la conducta de cada vídeo sale de plan.json; apunta cada llamada en llamadas.txt
FAKE = os.path.join(TMP, "yt-dlp")
open(FAKE, "w").write(f"""#!{sys.executable}
import json, os, shutil, sys, time
a = sys.argv[1:]; T = {TMP!r}; vid = a[-1].split('v=')[1]
open(T + '/llamadas.txt', 'a').write(vid + ' ' + a[a.index('-f') + 1] + '\\n')
do = json.load(open(T + '/plan.json')).get(vid, 'ok')
print('[youtube] Extracting', flush=True); print('[download]  50.0% of 1MiB', flush=True)
if do.startswith('ERROR'): print(do, file=sys.stderr); sys.exit(1)
if do == 'lento': time.sleep(30)
out = a[a.index('-o') + 1].replace('%(id)s', vid).replace('%(ext)s', 'mkv')
if do != 'nada': shutil.copy(T + '/' + (do if do in ('corto', 'mudo', 'roto') else 'ok') + '.mkv', out)
p = [i for i, x in enumerate(a) if x == '--print-to-file']
fid = '398+251-0' if do == 'doblado' else '398+251-20'
open(a[p[0] + 2], 'a').write(json.dumps(dict(id=vid, format_id=fid, language='es' if do == 'doblado' else 'en-US')) + '\\n')
open(a[p[1] + 2], 'a').write(json.dumps([dict(format_id='398', acodec='none'), dict(format_id='251-0', acodec='opus', language='es', language_preference=-1), dict(format_id='251-20', acodec='opus', language='en-US', language_preference=10)]) + '\\n')
""")
os.chmod(FAKE, os.stat(FAKE).st_mode | stat.S_IEXEC)
ENV = {**os.environ, "VIDEOS_BASE": BASE, "VIDEOS_PC": "casa", "VIDEOS_YTDLP": FAKE, "PYTHONIOENCODING": "utf-8",
       "TAREAS_URL": f"http://127.0.0.1:{PORT}", "TAREAS_ESPERA": "1", "TAREAS_INI": os.path.join(TMP, "no.ini")}      # los avisos, nunca al servidor de verdad
DEST = os.path.join(TMP, "disco", "Videos Go")


def ini(**k):
    d = {"max_dia": 20, "libre_gb": 0, "altura": 720, "pausa": 0, **k}
    canales = d.pop("canales", "")
    open(os.path.join(BASE, "videos_copiar.ini"), "w", encoding="utf-8-sig").write(
        f"[copias]\ncarpeta = {d.pop('carpeta', DEST)}\n" + "".join(f"{a} = {b}\n" for a, b in d.items()) + f"[servidor]\nurl = http://127.0.0.1:{PORT}\nclave = tok\n[canales]\n{canales}\n")


def plan(**k):
    json.dump(k, open(os.path.join(TMP, "plan.json"), "w"))


def run(*a, **env):
    r = subprocess.run([sys.executable, os.path.join(ROOT, "tools", "videos_copiar.py"), *a], env={**ENV, **env}, capture_output=True, text=True, encoding="utf-8", timeout=90)
    return r.returncode, r.stdout + r.stderr


def calls():
    p = os.path.join(TMP, "llamadas.txt")
    r = [x.split(" ") for x in open(p).read().split("\n") if x] if os.path.exists(p) else []
    if os.path.exists(p):
        os.remove(p)
    return r


def api(path, body=None):
    with urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{PORT}{path}", None if body is None else json.dumps(body).encode(), {"X-Auth-Token": "tok"}), timeout=10) as r:
        return json.load(r)


def row(i):
    return api("/videos/video?id=" + i)


def files():
    return sorted(os.path.relpath(os.path.join(d, f), DEST).replace("\\", "/") for d, _, fs in os.walk(DEST) for f in fs)


reset_day = lambda: os.path.exists(os.path.join(BASE, "videos_copiar_hoy.json")) and os.remove(os.path.join(BASE, "videos_copiar_hoy.json"))  # noqa: E731
srv = subprocess.Popen([sys.executable, "tsumevault_server.py", str(PORT)], cwd=RUN, stdout=subprocess.DEVNULL, stderr=open(os.path.join(TMP, "log"), "w"),
                       env={**os.environ, "TSUMEVAULT_TOKEN": "tok", "TSUMEVAULT_YT_API": Y.url, "TSUMEVAULT_YT_WAIT": "0", "TSUMEVAULT_FOX_DAILY": "off", "TSUMEVAULT_VIDEOS_DAILY": "off"})
try:
    for _ in range(100):
        try:
            api("/videos/status"); break
        except OSError:
            time.sleep(0.1)
    plan()
    c, o = run("--auto")
    check("tarea diaria sin configurar: lo dice", c == 1 and "a mano una vez" in o, o)
    c, o = run()
    check("la primera vez crea el .ini y no descarga", c == 0 and "He creado" in o and "max_dia = 20" in open(os.path.join(BASE, "videos_copiar.ini"), encoding="utf-8").read() and calls() == [], o)
    cfg0 = vc.configparser.ConfigParser(); cfg0.read(vc.EJEMPLO, encoding="utf-8")
    check("el ejemplo tiene las tres secciones y sin clave", cfg0.sections() == ["copias", "servidor", "canales"] and not cfg0["servidor"]["clave"])
    ini(max_dia="muchos")
    check("valor que no es un número", run()[0] == 1 and "número" in run()[1])
    ini()
    c, o = run()
    check("nada en la biblioteca", c == 0 and "Todo copiado" in o, o)
    api("/videos/add", {"url": "@triton"})
    while api("/videos/status")["reader"]["running"]:
        time.sleep(0.05)
    api("/videos/select", {"add": IDS[:4]})
    c, o = run("--ver")
    check("--ver no descarga", c == 0 and "Faltan 4 vídeos" in o and calls() == [], o)
    # ── copia normal ──
    c, o = run("--max", "2")
    k, fs = calls(), files()
    check("--max 2", c == 0 and len(k) == 2 and "Hecho: 2 copiados" in o and "Quedan 2" in o, o)
    check("fichero en su carpeta, con su nombre y sin restos", len(fs) == 3 and fs[0] == vc.MARCA and all(f.startswith("Triton Baduk/_Sueltos/2026-12-") and f.endswith("].mkv") for f in fs[1:]) and os.listdir(os.path.join(BASE, "temp")) == [], (fs, os.listdir(os.path.join(BASE, "temp"))))
    r = api("/videos/copies")["videos"][0]["copy_info"]
    check("el servidor sabe lo que se ha copiado", r["pc"] == "casa" and r["language"] == "en-US" and r["vcodec"] == "h264" and r["height"] == 180 and abs(r["duration_s"] - 12) < 1 and r["file"] in fs and r["size"] == os.path.getsize(os.path.join(DEST, r["file"])) and r["mb_per_min"] > 0, r)
    check("pide hasta 720p con el mejor sonido", k[0][1] == "bv[height<=720]+ba/b[height<=720]/bv+ba/b", k)
    ini(canales="triton: baduk = 480")
    run("--max", "1")
    check("otra resolución para un canal", calls()[0][1].startswith("bv[height<=480]"))
    ini(max_dia=3)
    c, o = run()
    check("tope del día: cuenta las pasadas anteriores", c == 0 and "tope del día" in o and calls() == [], o)
    reset_day(); run(); calls()
    check("al día siguiente sigue", api("/videos/copies")["sum"]["n"] == 4)
    # ── errores ──
    ini(); reset_day()
    api("/videos/select", {"add": IDS[4:10]})
    p = [v["id"] for v in api("/videos/copies?view=pending")["videos"]]
    plan(**{p[0]: "corto", p[1]: "ERROR: [youtube] x: Join this channel to get access to members-only content", p[2]: "mudo", p[3]: "ERROR: [youtube] x: Sign in to confirm your age. This video may be inappropriate", p[4]: "doblado"})
    c, o = run()
    e = {v["id"]: v["copy_info"] for v in api("/videos/copies?show=errors")["videos"]}
    check("dura menos: no se guarda y se reintenta", e[p[0]]["status"] == "retry" and "Dura 4 s" in e[p[0]]["error"], e)
    check("solo miembros y edad: imposible, sin reintento", [e[p[n]]["status"] for n in (1, 3)] == ["impossible"] * 2 and "miembros" in e[p[1]]["error"] and "edad" in e[p[3]]["error"], e)
    check("sin sonido, y doblaje en vez del original", "sin sonido" in e[p[2]]["error"] and "doblaje" in e[p[4]]["error"], e)
    check("los malos no dejan fichero, y los demás se copian", c == 1 and row(p[5])["cp"] == "ok" and len(files()) == 6 and "5 con problemas" in o, (files(), o))
    api("/videos/select", {"remove": p[:5]})
    api("/videos/select", {"add": IDS[10:]}); calls()
    a, b2 = [v["id"] for v in api("/videos/copies?view=pending")["videos"]]
    plan(**{a: "ERROR: [youtube] x: Sign in to confirm you’re not a bot. Use --cookies"})
    c, o = run()
    check("YouTube pide parar: se para y no se culpa al vídeo", c == 1 and "pide parar" in o and [x[0] for x in calls()] == [a] and row(a)["cp"] is None, o)
    c, o = run()
    check("y no se insiste hasta mañana", c == 1 and "ha pasado hoy" in o and calls() == [], o)
    reset_day(); plan(**{a: "ERROR: Unable to download webpage: <urlopen error [Errno 11001] getaddrinfo failed>"})
    c, o = run()
    check("sin internet: se para sin gastar intentos", c == 1 and "No hay conexión" in o and row(a)["cp"] is None and len(calls()) == 1, o)
    check("sin internet no bloquea el resto del día", vc.json.load(open(os.path.join(BASE, "videos_copiar_hoy.json")))["parar"] is None if os.path.exists(os.path.join(BASE, "videos_copiar_hoy.json")) else True)
    # tres fallos seguidos
    con = sqlite3.connect(os.path.join(RUN, "videos", "videos.db"), timeout=10)
    con.execute("DELETE FROM copies WHERE status<>'ok'"); con.commit(); api("/videos/select", {"add": p[:5]})
    q = [v["id"] for v in api("/videos/copies?view=pending")["videos"]]
    plan(**{i: "ERROR: [youtube] x: Requested format is not available" for i in q})
    c, o = run()
    check("tres fallos seguidos: para y dice que se actualice yt-dlp", c == 1 and "winget upgrade yt-dlp" in o and len(calls()) == 3, o)
    check("el motivo que se guarda es legible", api("/videos/copies?show=errors")["videos"][0]["copy_info"]["error"] == "Requested format is not available")
    plan(**{i: "roto" for i in q}); con.execute("DELETE FROM copies WHERE status<>'ok'"); con.commit()
    c, o = run("--max", "1")
    check("fichero que no se abre", "no se puede abrir" in o and row(q[0])["cp"] == "retry", o)
    con.execute("DELETE FROM copies WHERE status<>'ok'"); con.commit(); calls()
    # ── aviso perdido, copia borrada, disco sin conectar ──
    plan()
    done = next(v for v in api("/videos/copies")["videos"])
    con.execute("DELETE FROM copies WHERE video_id=?", (done["id"],)); con.commit()
    c, o = run("--max", "50")
    k = [x[0] for x in calls()]
    check("copia hecha cuyo aviso no llegó: no se descarga otra vez", "ya estaba en el disco" in o and done["id"] not in k and row(done["id"])["cp"] == "ok" and len(k) == len(q), (k, o))
    x = api("/videos/copies")["videos"][0]
    os.remove(os.path.join(DEST, x["copy_info"]["file"]))
    c, o = run()
    check("copia borrada a mano: avisa y la repone", "No está o no vale" in o and [i[0] for i in calls()] == [x["id"]] and os.path.isfile(os.path.join(DEST, x["copy_info"]["file"])), o)
    total = api("/videos/copies")["sum"]["n"]
    os.rename(DEST, DEST + " fuera"); os.makedirs(DEST)
    api("/videos/select", {"remove": [IDS[0]]}); api("/videos/select", {"add": [IDS[0]]})
    c, o = run()
    check("disco sin conectar: no toca nada", c == 1 and "conectar el disco" in o and api("/videos/copies")["sum"]["n"] == total and calls() == [] and os.listdir(DEST) == [], o)
    shutil.copy(os.path.join(DEST + " fuera", vc.MARCA), DEST)
    c, o = run()
    check("carpeta casi vacía: tampoco", c == 1 and "demasiadas" in o and api("/videos/copies")["sum"]["n"] == total, o)
    shutil.rmtree(DEST); os.rename(DEST + " fuera", DEST)
    # ── comprimir con otro programa, en el mismo sitio y con el mismo nombre ──
    antes = {v["id"]: v["copy_info"] for v in api("/videos/copies?limit=200")["videos"]}
    api("/videos/select", {"remove": [IDS[2]]})        # una sobrante también cuenta
    for k in antes.values():
        f = os.path.join(DEST, k["file"])
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", f, "-c:v", "libx265", "-x265-params", "log-level=error", "-crf", "40", "-c:a", "copy", f + ".tmp.mkv"], check=True); os.replace(f + ".tmp.mkv", f)
    c, o = run()
    ahora = {v["id"]: v["copy_info"] for v in api("/videos/copies?limit=200")["videos"]}
    check("comprimir toda la biblioteca: se apunta lo nuevo y no se descarga nada", c == 0 and calls() == [] and set(ahora) == set(antes) and o.count("Comprimido:") == len(antes)
          and all(k["vcodec"] == "hevc" and k["old_vcodec"] == "h264" and k["old_size"] == antes[i]["size"] and k["size"] == os.path.getsize(os.path.join(DEST, k["file"])) and k["language"] == antes[i]["language"] for i, k in ahora.items()), (o, ahora))
    c, o = run()
    check("y en la siguiente pasada ya no hay nada que decir", c == 0 and "Comprimido" not in o and calls() == [], o)
    f = os.path.join(DEST, ahora[IDS[3]]["file"])
    shutil.copy(f, os.path.join(TMP, "bueno.mkv")); shutil.copy(os.path.join(TMP, "corto.mkv"), f)
    c, o = run()
    check("a medio comprimir: no se toca", "otro programa" in o and calls() == [] and row(IDS[3])["cp"] == "ok", o)
    os.utime(f, (time.time() - 7200,) * 2)
    c, o = run()
    check("si quedó mal comprimido, se vuelve a descargar", "ya no vale" in o and [x[0] for x in calls()] == [IDS[3]] and vc.comprobar({"ffprobe": "ffprobe", "ffmpeg": "ffmpeg"}, f, {"dur": 12}), o)
    api("/videos/select", {"add": [IDS[2]]})
    # ── una carpeta por playlist elegida, y su lista ──
    fil = lambda i: row(i)["cp_file"]  # noqa: E731
    leer = lambda n: open(os.path.join(DEST, "Triton Baduk", n), encoding="utf-8").read().split("\n")  # noqa: E731
    check("sin playlists elegidas, todo en _Sueltos y sin listas", all("/_Sueltos/" in f for f in vc.en_disco(DEST).values()) and not any(f.endswith(".m3u8") for f in files()), files())
    viejo = "Triton Baduk/" + os.path.basename(fil(IDS[2])); os.rename(os.path.join(DEST, fil(IDS[2])), os.path.join(DEST, viejo))      # como estaban hasta ahora: en la raíz del canal
    con.execute("UPDATE copies SET file=? WHERE video_id=?", (viejo, IDS[2])); con.commit()
    info = {i: {k: v for k, v in next(x for x in api("/videos/copies?limit=200")["videos"] if x["id"] == i)["copy_info"].items() if k != "file"} for i in IDS[:4]}
    for i in ("PLcurso00000", "PLrepaso0000", "PLcurso20000"):
        api("/videos/select", {"playlist": i, "chosen": True})
    c, o = run("--max", "0")
    check("--max 0 solo ordena: cada uno en la primera de sus playlists", c == 0 and calls() == [] and [fil(IDS[n]).split("/")[1] for n in (0, 1, 2, 3, 5, 4)] == ["DDK to SDK"] * 3 + ["Repaso", "DDK to SDK (2)", "_Sueltos"], ([fil(i) for i in IDS[:6]], o))
    check("los ficheros están donde dice el servidor, y no queda ninguno en la raíz del canal", all(os.path.isfile(os.path.join(DEST, fil(i))) for i in IDS) and not any(f.endswith(".mkv") and f.count("/") == 1 for f in files()), files())
    check("al moverlo no se pierde nada de la copia", all({k: v for k, v in next(x for x in api("/videos/copies?limit=200")["videos"] if x["id"] == i)["copy_info"].items() if k != "file"} == info[i] for i in info))
    li = leer("DDK to SDK.m3u8")
    check("lista en el orden del curso", li[0] == "#EXTM3U" and [x.split("[")[1][:11] for x in li if x.startswith("./")] == [IDS[2], IDS[0], IDS[1]] and li[1].startswith("#EXTINF:12,"), li)
    li = [x for x in leer("Repaso.m3u8") if x.startswith("./")]
    check("uno que está en dos: la segunda lista lo coge de la carpeta de la primera, y todas las rutas existen", li[0].startswith("./DDK to SDK/") and len(li) == 3 and all(os.path.isfile(os.path.join(DEST, "Triton Baduk", x)) for x in li), li)
    check("sin lista de la que no se ha elegido", not any("No elegida" in f for f in files()))
    n = os.stat(os.path.join(DEST, "Triton Baduk", "Repaso.m3u8")).st_mtime_ns; c, o = run("--max", "0")
    check("la segunda vez no mueve ni reescribe nada", "Ordenados" not in o and os.stat(os.path.join(DEST, "Triton Baduk", "Repaso.m3u8")).st_mtime_ns == n, o)
    api("/videos/select", {"playlist": "PLnoelegida0", "chosen": True}); run("--max", "0")
    check("al elegir su playlist, sale de _Sueltos", fil(IDS[4]).split("/")[1] == "No elegida", fil(IDS[4]))
    api("/videos/select", {"playlist": "PLcurso00000", "chosen": False}); run("--max", "0")
    check("al dejar de elegirla, no se mueve de su carpeta", fil(IDS[0]).split("/")[1] == "DDK to SDK" and fil(IDS[1]).split("/")[1] == "DDK to SDK")
    api("/videos/select", {"playlist": "PLcurso00000", "chosen": True})
    con.execute("UPDATE playlists SET title='Nombre nuevo' WHERE id='PLcurso00000'"); con.commit()
    os.remove(os.path.join(DEST, fil(IDS[2]))); c, o = run("--max", "5"); calls()
    check("si YouTube le cambia el nombre, los nuevos van a la misma carpeta", fil(IDS[2]).split("/")[1] == "DDK to SDK" and not any("Nombre nuevo" in f for f in files()), (fil(IDS[2]), o))
    a = fil(IDS[3]); os.makedirs(os.path.join(DEST, "Mis favoritos")); os.rename(os.path.join(DEST, a), os.path.join(DEST, "Mis favoritos", os.path.basename(a))); c, o = run("--max", "0")
    check("movido a mano: se apunta dónde está, sin descargarlo otra vez, y su lista lo encuentra", calls() == [] and row(IDS[3])["cp"] == "ok" and fil(IDS[3]) == "Mis favoritos/" + os.path.basename(a) and os.path.isfile(os.path.join(DEST, fil(IDS[3]))) and all(os.path.isfile(os.path.join(DEST, "Triton Baduk", x)) for x in leer("Repaso.m3u8") if x.startswith(".")), (fil(IDS[3]), o))
    # ── disco, dos a la vez, corte ──
    api("/videos/channel", {"id": A, "refresh": True})
    con.execute("DELETE FROM copies WHERE video_id=?", (IDS[1],)); con.commit()
    f1 = vc.en_disco(DEST)[IDS[1]]; os.remove(os.path.join(DEST, f1))
    ini(libre_gb=9999999)
    c, o = run()
    check("poco sitio en el disco: no empieza", c == 1 and "libres en el disco" in o and calls() == [], o)
    ini()
    s = socket.socket(); s.bind(("127.0.0.1", vc.PUERTO_UNICO))
    c, o = run(); s.close()
    check("dos a la vez, no", c == 1 and "Ya se están copiando" in o, o)
    plan(**{IDS[1]: "lento"})
    pr = subprocess.Popen([sys.executable, os.path.join(ROOT, "tools", "videos_copiar.py")], env=ENV, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8")
    time.sleep(2.5); pr.send_signal(2); o = pr.communicate(timeout=20)[0]
    check("Ctrl+C: sale limpio y no apunta nada", pr.returncode == 1 and "Cancelado" in o and "Traceback" not in o and row(IDS[1])["cp"] is None, o)
    plan(); calls()
    c, o = run("--auto")
    check("tarea diaria: sigue y deja registro", c == 0 and row(IDS[1])["cp"] == "ok" and "Hecho: 1 copiados" in open(os.path.join(BASE, "videos_copiar.log"), encoding="utf-8").read(), o)
    # ── programas y servidor ──
    c, o = run(VIDEOS_YTDLP="", PATH="/nada")
    check("sin yt-dlp: cómo instalarlo", c == 1 and "winget install yt-dlp.yt-dlp" in o, o)
    txt = open(os.path.join(BASE, "videos_copiar.ini"), encoding="utf-8-sig").read()
    open(os.path.join(BASE, "videos_copiar.ini"), "w", encoding="utf-8").write(txt.replace("clave = tok", "clave = mala"))
    c, o = run()
    check("clave incorrecta", c == 1 and "clave" in o and "Traceback" not in o, o)
    ini(); srv.terminate(); srv.wait(10)
    c, o = run()
    check("servidor apagado", c == 1 and "No hay conexión con" in o and "Traceback" not in o, o)
    con.close()
finally:
    srv.terminate(); srv.wait(10)
check("nunca se borra una copia", len(vc.en_disco(DEST)) == len(IDS))
shutil.rmtree(TMP, ignore_errors=True)
print(f"\nRESULTADO VIDEOS (copias): {N - len(FAILS)}/{N} PASS" + ("" if not FAILS else "  FALLAN: " + "; ".join(FAILS)))
sys.exit(1 if FAILS else 0)
