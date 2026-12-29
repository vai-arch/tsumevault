#!/usr/bin/env python3
"""VS1–VS5: biblioteca de vídeos en el servidor (server/videos_api.py y videos_yt.py), con el servidor de verdad y un
YouTube simulado.  python tests/test_videos_api.py"""
import hashlib, json, os, re, shutil, sqlite3, subprocess, sys, tempfile, time, urllib.error, urllib.request
from datetime import datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
SERVER = os.path.join(os.path.dirname(HERE), "server")
sys.path[:0] = [HERE, SERVER]
from fake_youtube import KEY, FakeYouTube  # noqa: E402
PORT, TOKEN, N, FAILS = 3491, "tok-videos", 0, []
TMP = tempfile.mkdtemp(prefix="vs_")


def check(name, cond, extra=""):
    global N
    N += 1
    print(("PASS " if cond else "FAIL ") + name + (f"  {extra}" if extra != "" and not cond else ""))
    if not cond:
        FAILS.append(name)


Y = FakeYouTube()
A, B, C = "UC" + "a" * 22, "UC" + "b" * 22, "UC" + "c" * 22
AV = [f"a{n:03d}" for n in range(120)]
Y.add_channel(A, "Alfa Baduk", "@alfa", AV, ["as1", "as2"], ["al1"], ["am1", "am2"], a000="PT10M", a001="PT2M59S")
Y.add_channel(B, "Beta Go", "@beta", [f"b{n}" for n in range(6)], ["bs1"])
Y.add_channel(C, "Gamma", "@gamma", ["c1", "c2"])
Y.channels[A]["playlists"] = [("PLcurso00000", "Curso", ["a010", "a005", "b1", "a020", "a005", "privado1", "as1"]),
                              ("PLmiembros00", "Miembros", ["am1", "a030", "al1"]), ("PLvacia00000", "Vacía", [])]
VDIR = os.path.join(TMP, "videos")
os.environ.update(TSUMEVAULT_YT_API=Y.url, TSUMEVAULT_YT_WAIT="0", TSUMEVAULT_VIDEOS_DIR=os.path.join(TMP, "mod"), TSUMEVAULT_VIDEOS_DAILY="05:05")
import videos_api as va  # noqa: E402
import videos_yt as yt  # noqa: E402

# ══ Lectura (sin servidor) ══
check("duración", [yt.seconds(x) for x in ("PT1H2M3S", "PT45S", "P1DT1S", "P0D", "", None)] == [3723, 45, 86401, 0, 0, 0])
U = {"https://www.youtube.com/@TritonBaduk": ("handle", "@TritonBaduk"), "https://www.youtube.com/@dwyrin/playlists?x=1": ("handle", "@dwyrin"), "@alfa": ("handle", "@alfa"),
     "youtube.com/channel/" + A: ("channel", A), A: ("channel", A), "https://youtu.be/BFH8MiclSR4?si=abc": ("video", "BFH8MiclSR4"),
     "https://www.youtube.com/watch?v=BFH8MiclSR4&list=PLGg1KdyCllq8&index=2": ("video", "BFH8MiclSR4"), "https://www.youtube.com/shorts/BFH8MiclSR4": ("video", "BFH8MiclSR4"),
     "https://m.youtube.com/watch?v=BFH8MiclSR4": ("video", "BFH8MiclSR4"), "https://www.youtube.com/live/BFH8MiclSR4": ("video", "BFH8MiclSR4"),
     "https://www.youtube.com/playlist?list=PLGg1KdyCllq8": ("playlist", "PLGg1KdyCllq8"), "https://evil.com/@alfa": None, "https://youtube.com.evil.com/@alfa": None, "hola": None, "": None, "https://www.youtube.com/": None}
bad = {k: yt.parse_url(k) for k in U if yt.parse_url(k) != U[k]}
check("enlaces que se pegan", not bad, bad)
FX = json.load(open(os.path.join(HERE, "videos_fixtures.json"), encoding="utf-8"))
cl = {h: {v["id"]: yt.clean_video(v) for v in c["videos"]} for h, c in FX.items()}
check("respuestas reales: se leen todas", all(v is None or (v["title"] and v["duration"] > 0 and v["channel"] == FX[h]["canal"]["id"]) for h, c in cl.items() for v in c.values()))
check("respuestas reales: el directo anunciado que nunca se emitió no entra", cl["@TritonBaduk"]["gj8rRlRFuAY"] is None and sum(v is None for c in cl.values() for v in c.values()) == 1)
no = {"video": (), "short": (), "live": ()}
raw = next(v for v in FX["@dwyrin"]["videos"] if v["id"] == "qz3TSeOGbRc")
check("un estreno anunciado con su duración ya puesta tampoco entra", yt.clean_video(raw) and yt.clean_video(dict(raw, snippet=dict(raw["snippet"], liveBroadcastContent="upcoming"))) is None)
prem = cl["@AwesomeBaduk"]["xGyTNW30AGY"]
check("un estreno trae datos de directo, pero manda su lista", prem["was_live"] and yt.kind_of(prem, dict(no, video={"xGyTNW30AGY"})) == "video")
check("sin listas ocultas: directo, short y, en la duda, vídeo", [yt.kind_of(dict(prem, was_live=w, duration=d, title=t), no) for w, d, t in
      ((True, 900, "x"), (False, 50, "x"), (False, 170, "x #Shorts"), (False, 170, "x"))] == ["live", "short", "short", "video"])
y = yt.YouTube(KEY)
d = yt.read_channel(y, A)
kinds = {k: sum(v["kind"] == k and v["channel"] == A for v in d["videos"].values()) for k in va.KINDS}
check("canal entero: páginas, tipos y miembros", kinds == {"video": 122, "short": 2, "live": 1} and sorted(i for i, v in d["videos"].items() if v["members"]) == ["am1", "am2"], kinds)
check("playlist: sin repetidos, con los privados contados", d["playlists"][0]["items"] == [("a010", 0), ("a005", 1), ("b1", 2), ("a020", 3), ("as1", 6)] and d["playlists"][0]["lost"] == 1, d["playlists"][0])
check("título original, no el traducido", d["videos"]["a000"]["title"] == "Alfa Baduk a000")
check("la clave va en la cabecera y no en la URL", Y.keys == {KEY} and not any(KEY in u for u in Y.urls))
Y.hidden_ok = False
d2 = yt.read_channel(yt.YouTube(KEY), A)
check("sin listas ocultas no se pierde ninguna subida", len([v for v in d2["videos"].values() if v["channel"] == A and not v["id"].startswith("am")]) == 123 and d2["videos"]["as1"]["kind"] == "short")
Y.hidden_ok = True


def raises(f, cls):
    try:
        f()
    except cls as e:
        return str(e) or True
    return False


Y.fail = 2
check("dos errores pasajeros: reintenta", len(yt.YouTube(KEY).videos(["a000"])) == 1)
Y.fail = 3
check("tres: lo dice", "HTTP 503" in str(raises(lambda: yt.YouTube(KEY).videos(["a000"]), yt.YtError)))
Y.quota_after = Y.calls
check("cupo agotado: error propio y sin insistir", raises(lambda: yt.YouTube(KEY).videos(["a000"]), yt.QuotaError) and Y.calls == Y.quota_after + 1)
Y.quota_after = None
kf = os.path.join(TMP, "k.txt")
open(kf, "w", encoding="utf-8-sig").write(KEY + "\r\n")
check("clave guardada con el Bloc de notas", yt.read_key(kf) == KEY and yt.read_key(kf + "no") is None)

# ══ Reglas de guardado (sin servidor) ══
def q(sql, *a):
    with va._Db() as con:
        return con.execute(sql, a).fetchall()


def store(cid, t, known=True):
    ids = [r[0] for r in q("SELECT id FROM videos WHERE channel_id=? AND state='ok'", cid)] if known else []
    data = yt.read_channel(yt.YouTube(KEY), cid, ids)
    with va._Db(True) as con:
        return va.apply_channel(con, data, t)


def follow(cid):
    with va._Db(True) as con:
        con.execute("INSERT INTO channels (id, title, added_at) VALUES (?, 'x', '2026-01-01T00:00:00Z') ON CONFLICT(id) DO UPDATE SET followed=1", (cid,))


follow(A)
r = store(A, "2026-12-22T05:05:00Z")
check("primera lectura: nada es novedad", r == {"news": 0, "auto": 0} and not q("SELECT 1 FROM videos WHERE news<>0"))
Y.add_channel(A, "Alfa Baduk", "@alfa", ["nuevo1"] + AV[:-1], ["as1", "as2", "snuevo"], ["al1"], ["am1", "am2"], playlists=Y.channels[A]["playlists"])
last = Y.videos.pop("a119")                                     # borrado de YouTube
Y.channels[A]["lists"]["UULF"].append("am1")                    # deja de ser solo para miembros
with va._Db(True) as con:
    va._add_library(con, ["am1", "a119", "al1", "a003"], "2026-12-22T06:00:00Z")
check("al añadir: copia sí en vídeos, no en directos ni miembros", {x[0]: x[1] for x in q("SELECT video_id, copy FROM library")} == {"am1": 0, "a119": 1, "al1": 0, "a003": 1})
r = store(A, "2026-12-22T07:00:00Z")
check("segunda lectura: lo nuevo es novedad", r["news"] == 2 and [x[0] for x in q("SELECT id FROM videos WHERE news=1 ORDER BY id")] == ["nuevo1", "snuevo"], r)
check("de solo miembros a público: ya se puede copiar", tuple(q("SELECT l.copy, v.members FROM library l JOIN videos v ON v.id=l.video_id WHERE v.id='am1'")[0]) == (1, 0))
st = lambda i: q("SELECT state FROM videos WHERE id=?", i)[0][0]  # noqa: E731
store(A, "2026-12-22T09:00:00Z")
check("falta dos veces el mismo día: todavía no", st("a119") == "ok")
store(A, "2026-12-23T05:05:00Z")
check("falta en dos días: desaparecido, pero sigue en la biblioteca", st("a119") == "gone" and len(q("SELECT 1 FROM library WHERE video_id='a119' AND removed_at IS NULL")) == 1)
Y.videos["a119"] = last; Y.channels[A]["lists"]["UULF"].append("a119")
store(A, "2026-12-24T05:05:00Z")
check("si vuelve, vuelve", st("a119") == "ok")
Y.videos["b_nuevo"] = {"channel": B, "title": "Beta nuevo", "dur": "PT9M", "live": False, "pub": "2026-12-24T00:00:00Z"}
follow(B); store(B, "2026-12-24T05:06:00Z")
Y.channels[B]["lists"]["UULF"].append("b_nuevo"); Y.channels[A]["playlists"][2][2].append("b_nuevo")
store(A, "2026-12-25T05:05:00Z")
check("nuevo de otro canal seguido, visto antes en una playlist ajena: también es novedad", q("SELECT news FROM videos WHERE id='b_nuevo'")[0][0] == 1)
t0 = datetime(2026, 12, 25, 6, 0, tzinfo=timezone.utc)
with va._Db(True) as con:
    con.execute("UPDATE channels SET ok_at='2026-12-25T05:06:00Z', try_at='2026-12-25T05:06:00Z' WHERE id=?", (A,))
    con.execute("UPDATE channels SET ok_at='2026-12-24T05:06:00Z', try_at='2026-12-24T05:06:00Z', fails=9 WHERE id=?", (B,))
    due = [va.due_channels(con, t0)]
    con.execute("UPDATE channels SET try_at='2026-12-25T05:30:00Z', fails=1 WHERE id=?", (B,))
    due += [va.due_channels(con, t0), va.due_channels(con, t0 + timedelta(hours=1))]
    con.execute("UPDATE channels SET fails=4 WHERE id=?", (B,))
    due += [va.due_channels(con, t0 + timedelta(hours=3)), va.due_channels(con, t0 + timedelta(days=1))]
check("revisión diaria: a quién le toca, reintentos y tope", due == [[B], [], [B], [], [A, B]], due)

# ══ Servidor (una copia: la BD de los problemas va junto al .py y no se puede tocar la del repositorio) ══
RUN = os.path.join(TMP, "server")
os.makedirs(RUN)
for f in os.listdir(SERVER):
    if f.endswith((".py", ".json")):
        shutil.copy(os.path.join(SERVER, f), RUN)
sqlite3.connect(os.path.join(RUN, "tsumeVault.db")).executescript(open(os.path.join(SERVER, "db_schema.sql"), encoding="utf-8", errors="replace").read()
                                                                   .replace("CREATE TABLE sqlite_sequence(name,seq);", ""))


def start(**env):
    p = subprocess.Popen([sys.executable, "tsumevault_server.py", str(PORT)], cwd=RUN, stdout=subprocess.DEVNULL, stderr=open(os.path.join(TMP, "log"), "a"),
                         env={**os.environ, "TSUMEVAULT_TOKEN": TOKEN, "TSUMEVAULT_VIDEOS_DIR": VDIR,
                                  "TSUMEVAULT_FOX_DAILY": "off", "TSUMEVAULT_VIDEOS_DAILY": "off", **env})
    for _ in range(100):
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{PORT}/nada", timeout=1)
        except urllib.error.HTTPError:
            return p
        except OSError:
            time.sleep(0.1)
    raise SystemExit("el servidor no arranca: " + open(os.path.join(TMP, "log")).read()[-1500:])


def req(path, body=None, token=TOKEN, origin=None):
    h = {"Content-Type": "application/json", **({"X-Auth-Token": token} if token else {}), **({"Origin": origin} if origin else {})}
    try:
        with urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{PORT}{path}", None if body is None else json.dumps(body).encode(), h), timeout=20) as x:
            return x.status, json.load(x)
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")


def wait():
    for _ in range(200):
        s = req("/videos/status")[1]
        if not s["reader"]["running"] and not s["reader"]["queued"]:
            return s
        time.sleep(0.05)
    raise SystemExit("la lectura no acaba")


ids = lambda r: [v["id"] for v in r[1]["videos"]]  # noqa: E731
srv = start()
try:
    check("sin token, nada", req("/videos/library", token=None)[0] == 401 and req("/videos/select", {"add": ["a000"]}, token=None)[0] == 401)
    check("escribir desde otra web, no", req("/videos/select", {"add": []}, origin="https://evil.example")[0] == 403 and req("/videos/select", {"add": []}, origin="https://vai-arch.github.io")[0] == 200)
    r = req("/videos/add", {"url": "@alfa"})
    check("sin clave: lo dice", r[0] == 503 and "clave" in r[1]["error"] and req("/videos/channels")[1]["key"] is False)
    shutil.copy(kf, os.path.join(VDIR, "youtube_key.txt"))
    check("canal que no existe", req("/videos/add", {"url": "@nadie"})[0] == 404 and req("/videos/add", {"url": "https://example.com"})[0] == 400)
    r = req("/videos/add", {"url": "https://www.youtube.com/@Alfa"})
    check("seguir un canal", r == (200, {"kind": "channel", "id": A, "title": "Alfa Baduk", "already": False}), r)
    wait()
    c = req("/videos/channels")[1]["channels"][0]
    n_all = len(Y.channels[A]["lists"]["UULF"])
    check("canal: recuentos", (c["n"], c["n_short"], c["n_live"], c["n_members"], c["n_lib"], c["n_news"], c["loaded"], c["error"]) == (n_all + 3 + 1 + 1, 3, 1, 1, 0, 0, 1, None), c)
    check("seguirlo otra vez no repite nada", req("/videos/add", {"url": A})[1]["already"] is True)
    # ── catálogo ──
    cat = req(f"/videos/catalog?channel={A}")[1]
    pl = {p["id"]: p for p in cat["playlists"]}
    check("playlists en su orden, con otros canales y perdidos", [p["title"] for p in cat["playlists"]] == ["Curso", "Miembros", "Vacía"]
          and (pl["PLcurso00000"]["n"], pl["PLcurso00000"]["n_other"], pl["PLcurso00000"]["lost"]) == (5, 1, 1) and pl["PLmiembros00"]["n_members"] == 0, cat["playlists"])
    a = req(f"/videos/catalog?channel={A}&set=all&limit=200")
    check("catálogo sin shorts por defecto", a[1]["total"] == cat["n_all"] == n_all + 2 and not any(v["kind"] == "short" for v in a[1]["videos"]), (a[1]["total"], cat["n_all"]))
    none = ids(req(f"/videos/catalog?channel={A}&set=none&limit=200"))
    check("los que no están en ninguna playlist", len(none) == cat["n_none"] and not {"a010", "a005", "a020", "a030", "al1"} & set(none) and "a000" in none)
    p1, p2 = req(f"/videos/catalog?channel={A}&set=all&limit=60"), req(f"/videos/catalog?channel={A}&set=all&limit=60&offset=60")
    check("páginas sin repetir", len(set(ids(p1) + ids(p2))) == 120)
    check("buscar por palabras", set(ids(req(f"/videos/catalog?channel={A}&set=all&q=a01%20alfa"))) == {f"a01{n}" for n in range(10)} and ids(req(f"/videos/catalog?channel={A}&set=all&q=%25")) == [])
    req("/videos/channel", {"id": A, "shorts": True})
    check("con shorts activados", req(f"/videos/catalog?channel={A}")[1]["n_all"] == n_all + 5)
    req("/videos/channel", {"id": A, "shorts": False})
    v = req("/videos/catalog?playlist=PLcurso00000")
    check("vídeos de una playlist en su orden, con su short, y se sabe cuál es de otro canal", ids(v) == ["a010", "a005", "b1", "a020", "as1"] and [x["other"] for x in v[1]["videos"]] == [False, False, True, False, False], ids(v))
    # ── elegir ──
    r = req("/videos/select", {"playlist": "PLcurso00000", "chosen": True})
    check("playlist entera: todo menos lo de otros canales", r[1]["added"] == 4 and sorted(ids(req("/videos/library"))) == ["a005", "a010", "a020", "as1"], r)
    check("la biblioteca filtrada por playlist va en el orden del curso", ids(req("/videos/library?playlist=PLcurso00000")) == ["a010", "a005", "a020", "as1"])
    req("/videos/state", {"id": "a020", "pos": 100}); r = req("/videos/library?playlist=PLcurso00000")
    check("con playlist: primero lo que está a medias, debajo el curso, y cada uno con su puesto", ids(r) == ["a020", "a010", "a005", "as1"] and [v["ord"] for v in r[1]["videos"]] == [3, 0, 1, 6], [(v["id"], v["ord"]) for v in r[1]["videos"]])
    req("/videos/state", {"id": "a020", "seen": False})
    con = sqlite3.connect(os.path.join(VDIR, "videos.db"), timeout=10)      # otra playlist, sin elegir, con vídeos que ya están en la biblioteca
    con.execute("INSERT INTO playlists (id, channel_id, title, pos) VALUES ('PLotra000000', ?, 'Otra', 9)", (A,))
    con.executemany("INSERT INTO playlist_items (playlist_id, video_id, pos) VALUES ('PLotra000000',?,?)", [("a010", 0), ("a020", 1)]); con.commit()
    ls = req("/videos/library")[1]["lists"]
    check("filtro de playlists: solo las elegidas, aunque sus vídeos estén también en otras", [(x["id"], x["n"]) for x in ls] == [("PLcurso00000", 4)], ls)
    con.execute("DELETE FROM playlist_items WHERE playlist_id='PLotra000000'"); con.execute("DELETE FROM playlists WHERE id='PLotra000000'"); con.commit(); con.close()
    req("/videos/select", {"add": ["b1", "a000", "noexiste"]})
    check("añadir sueltos, también el de otro canal", len(ids(req("/videos/library"))) == 6)
    req("/videos/select", {"remove": ["a005"]})
    Y.channels[A]["playlists"][0][2].append("a050")
    Y.channels[A]["lists"]["UULF"].insert(0, "nuevo2"); Y.videos["nuevo2"] = dict(Y.videos["a000"], title="Recién salido", pub="2026-12-30T00:00:00Z")
    Y.channels[A]["playlists"][0][2].append("nuevo2")
    Y.channels[A]["lists"]["UULF"].insert(0, "nuevo3"); Y.videos["nuevo3"] = dict(Y.videos["a000"], title="Otro nuevo", pub="2026-12-31T00:00:00Z")
    Y.channels[A]["lists"]["UUSH"].insert(0, "snuevo3"); Y.videos["snuevo3"] = dict(Y.videos["as1"], title="Short nuevo")
    req("/videos/channel", {"id": A, "refresh": True})
    s = wait()
    lib = set(ids(req("/videos/library")))
    check("lo que se añade a una playlist elegida entra solo; lo quitado no vuelve", {"a050", "nuevo2"} <= lib and "a005" not in lib, lib)
    check("novedades: solo lo que no ha entrado ya, y sin shorts", ids(req("/videos/news")) == ["nuevo3"] and s["news"] == 1, ids(req("/videos/news")))
    req("/videos/channel", {"id": A, "shorts": True})
    check("con shorts, también los nuevos", req("/videos/status")[1]["news"] == 2)
    req("/videos/channel", {"id": A, "shorts": False})
    check("descartar", req("/videos/select", {"dismiss": ["nuevo3"]})[1]["news"] == 0)
    req("/videos/channel", {"id": A, "refresh": True}); wait()
    check("lo descartado no vuelve a salir", req("/videos/status")[1]["news"] == 0)
    check("deshacer el descarte", req("/videos/select", {"undismiss": ["nuevo3"]})[1]["news"] == 1)
    check("pedir otra vez la playlist devuelve lo quitado", req("/videos/select", {"playlist": "PLcurso00000", "chosen": True})[1]["added"] == 1)
    req("/videos/select", {"playlist": "PLcurso00000", "chosen": False})
    check("dejar de elegirla no quita nada", "a010" in ids(req("/videos/library")))
    # ── visto y posición ──
    P = lambda i, pos, at=None: req("/videos/state", {"id": i, "pos": pos, **({"at": at} if at else {})})[1]  # noqa: E731
    P("a010", 300, "2026-12-01T10:00:00Z"); P("a020", 5, "2026-12-01T11:00:00Z"); P("b1", 60, "2026-12-01T12:00:00Z")
    L = req("/videos/library")[1]["videos"]
    check("a medias arriba, del último visto al más antiguo; 5 segundos no cuentan", [v["id"] for v in L if v["half"]] == ["b1", "a010"] == [v["id"] for v in L[:2]], [(v["id"], v["pos"]) for v in L])
    check("dos dispositivos: gana lo último", P("a010", 100, "2026-12-01T09:00:00Z")["pos"] == 300 and P("a010", 400, "2026-12-01T13:00:00Z")["pos"] == 400)
    v1 = req("/videos/video?id=a010")
    check("un vídeo con su último estado", v1[1]["pos"] == 400 and v1[1]["half"] is True and req("/videos/video?id=zz")[0] == 404 and req("/videos/video")[0] == 404)
    P("a010", 500, "2099-01-01T00:00:00Z")
    time.sleep(1.1)
    check("un reloj adelantado no bloquea a los demás", P("a010", 510)["pos"] == 510)
    check("al 90 % se marca visto solo", P("a010", 1619)["seen_at"] is None and P("a010", 1620)["seen_at"] is not None)
    check("lo visto sale de los pendientes y se puede ver aparte", "a010" not in ids(req("/videos/library")) and ids(req("/videos/library?seen=1")) == ["a010"] and "a010" in ids(req("/videos/library?seen=all")))
    r = req("/videos/state", {"id": "a010", "seen": False})[1]
    check("desmarcar: pendiente y desde el principio", r["seen_at"] is None and r["pos"] == 0 and "a010" in ids(req("/videos/library")))
    check("estado de uno que no está en la biblioteca", req("/videos/state", {"id": "a099", "seen": True})[0] == 404)
    check("datos raros: 400 y el servidor sigue", [req("/videos/state", b)[0] for b in ({"id": "a010", "pos": -1}, {"id": "a010", "pos": "x"}, {"id": "a010", "pos": 1, "at": "ayer"}, {"id": "a010"}, {})] == [400] * 5
          and req("/videos/select", {"add": "a000"})[0] == 400 and req("/videos/library?limit=x")[0] == 400)
    # ── etiquetas ──
    T = req("/videos/tags")[1]["tags"]
    tid = {t["name"]: t["id"] for t in T}
    check("etiquetas de inicio, tema y nivel", {t["grp"] for t in T} == {"topic", "level"} and {"Joseki", "SDK"} <= set(tid))
    req("/videos/tags", {"set": {"ids": ["a010", "a020"], "tag": tid["Joseki"], "on": True}}); req("/videos/tags", {"set": {"ids": ["a010"], "tag": tid["SDK"], "on": True}})
    check("filtrar por etiquetas: todas a la vez", sorted(ids(req(f"/videos/library?tags={tid['Joseki']}"))) == ["a010", "a020"] and ids(req(f"/videos/library?tags={tid['Joseki']},{tid['SDK']}")) == ["a010"])
    check("cada vídeo lleva las suyas", sorted(next(v for v in req("/videos/library")[1]["videos"] if v["id"] == "a010")["tags"]) == sorted([tid["Joseki"], tid["SDK"]]))
    check("crear, repetida, renombrar", req("/videos/tags", {"create": {"grp": "topic", "name": " Ko  fights "}})[0] == 200 and req("/videos/tags", {"create": {"grp": "topic", "name": "ko FIGHTS"}})[0] == 409
          and any(t["name"] == "Kos" for t in req("/videos/tags", {"rename": {"id": next(t["id"] for t in req("/videos/tags")[1]["tags"] if t["name"] == "Ko fights"), "name": "Kos"}})[1]["tags"]))
    check("nombre vacío o grupo raro", req("/videos/tags", {"create": {"grp": "topic", "name": " "}})[0] == 400 and req("/videos/tags", {"create": {"grp": "x", "name": "y"}})[0] == 400)
    req("/videos/tags", {"delete": tid["Joseki"]})
    check("borrar una etiqueta la quita de los vídeos", next(v for v in req("/videos/library")[1]["videos"] if v["id"] == "a020")["tags"] == [])
    # ── copias ──
    pend = req("/videos/copies?view=pending&pc=casa")[1]
    want = {i for i in ids(req("/videos/library?seen=all"))}
    check("pendientes de copiar: toda la biblioteca", pend["total"] == len(want) and {v["id"] for v in pend["videos"]} == want, pend["total"])
    req("/videos/state", {"id": "a000", "copy": False}); req("/videos/select", {"add": ["al1", "am2"]})
    p = {v["id"] for v in req("/videos/copies?view=pending")[1]["videos"]}
    check("sin copia: la quitada a mano, el directo y el de miembros", p == want - {"a000"})
    check("activar la copia de un directo sí; de uno de miembros, no", req("/videos/state", {"id": "al1", "copy": True})[0] == 200 and req("/videos/state", {"id": "am2", "copy": True})[0] == 409)
    ok = {"id": "a010", "status": "ok", "file": "Alfa Baduk/x [a010].mkv", "size": 90 * 1048576, "duration_s": 1800.0, "vcodec": "av1", "acodec": "opus", "width": 1280, "height": 720, "language": "en-US", "pc": "casa"}
    req("/videos/copy", ok); req("/videos/copy", dict(ok, id="a020", vcodec="h264", size=300 * 1048576))
    L = req("/videos/copies")[1]
    check("MB por minuto calculados y ordenados", [(v["id"], v["copy_info"]["mb_per_min"]) for v in L["videos"]] == [("a020", 10.0), ("a010", 3.0)], L)
    check("filtro por códec y totales", ids(req("/videos/copies?codec=h264")) == ["a020"] and (L["sum"]["n"], L["sum"]["size"]) == (2, 390 * 1048576))
    req("/videos/copy", dict(ok, id="a020", size=60 * 1048576, vcodec="av1", converted=True))
    x = next(v for v in req("/videos/copies")[1]["videos"] if v["id"] == "a020")["copy_info"]
    check("al convertir: MB/min nuevo y se guarda lo de antes", (x["mb_per_min"], x["old_size"], x["old_vcodec"]) == (2.0, 300 * 1048576, "h264"), x)
    req("/videos/copy", {k: v for k, v in dict(ok, id="a020", size=30 * 1048576, vcodec="av1", converted=True).items() if k != "language"})
    x = next(v for v in req("/videos/copies")[1]["videos"] if v["id"] == "a020")["copy_info"]
    check("si se comprime otra vez, se recuerda la descarga original y el idioma", (x["mb_per_min"], x["old_size"], x["old_vcodec"], x["language"]) == (1.0, 300 * 1048576, "h264", "en-US"), x)
    check("la biblioteca sabe qué tiene copia", next(v for v in req("/videos/library")[1]["videos"] if v["id"] == "a010")["cp"] == "ok")
    req("/videos/select", {"remove": ["a010"]})
    L = req("/videos/copies?show=extra")
    check("quitar un vídeo no borra su copia: es una sobrante", ids(L) == ["a010"] and L[1]["sum"]["n_extra"] == 1)
    check("copias de un PC", {c["id"] for c in req("/videos/copies?view=pc&pc=casa")[1]["copies"]} == {"a010", "a020"} and req("/videos/copies?view=pc&pc=otro")[1]["copies"] == [])
    E = lambda **k: req("/videos/copy", {"id": "b1", "status": "error", "error": "se cortó", "pc": "casa", **k})  # noqa: E731
    con = sqlite3.connect(os.path.join(VDIR, "videos.db"), timeout=10)
    seen = []
    for _ in range(5):
        E(); seen.append(con.execute("SELECT status, tries FROM copies WHERE video_id='b1'").fetchone())
    check("fallo pasajero: cinco intentos y para", seen == [("retry", 1), ("retry", 2), ("retry", 3), ("retry", 4), ("failed", 5)], seen)
    check("mientras espera no está pendiente", "b1" not in {v["id"] for v in req("/videos/copies?view=pending")[1]["videos"]})
    req("/videos/copy", {"id": "b1", "status": "retry"}); E()
    con.execute("UPDATE copies SET next_try='2020-01-01T00:00:00Z' WHERE video_id='b1'"); con.commit()
    check("cuando le toca, vuelve", "b1" in {v["id"] for v in req("/videos/copies?view=pending")[1]["videos"]})
    E(impossible=True)
    check("imposible: a la lista de errores, sin reintento", con.execute("SELECT status, next_try FROM copies WHERE video_id='b1'").fetchone() == ("impossible", None) and ids(req("/videos/copies?show=errors")) == ["b1"])
    req("/videos/copy", {"id": "a020", "status": "lost"})
    check("si el fichero se pierde, se vuelve a pedir", "a020" in {v["id"] for v in req("/videos/copies?view=pending")[1]["videos"]})
    check("copia con datos imposibles", req("/videos/copy", dict(ok, size=0))[0] == 400 and req("/videos/copy", dict(ok, id="zz"))[0] == 404)
    # ── vídeo suelto, playlist y dejar de seguir ──
    Y.videos["c_suelto123"] = {"channel": C, "title": "Suelto", "dur": "PT8M", "live": False, "pub": "2026-05-05T00:00:00Z"}
    r = req("/videos/add", {"url": "https://youtu.be/c_suelto123"})
    check("vídeo suelto de un canal que no se sigue", r[0] == 200 and "c_suelto123" in ids(req("/videos/library")) and len(req("/videos/channels")[1]["channels"]) == 1, r)
    Y.channels[C]["playlists"] = [("PLgamma00000", "De Gamma", ["c1"])]
    r = req("/videos/add", {"url": "https://www.youtube.com/playlist?list=PLgamma00000"})
    check("playlist de un canal que no se sigue: dice cuál seguir", r[0] == 409 and r[1]["channel"] == C and "Gamma" in r[1]["error"], r)
    check("playlist de un canal seguido", req("/videos/add", {"url": "https://www.youtube.com/playlist?list=PLmiembros00"})[1].get("kind") == "playlist")
    n = len(ids(req("/videos/library?seen=all")))
    req("/videos/channel", {"id": A, "follow": False})
    check("dejar de seguir no toca la biblioteca", len(ids(req("/videos/library?seen=all"))) == n and req("/videos/channels")[1]["channels"] == [] and req("/videos/status")[1]["news"] == 0)
    Y.channels[A]["lists"]["UULF"].insert(0, "ausente1"); Y.videos["ausente1"] = dict(Y.videos["a000"], title="Salió mientras no lo seguía")
    req("/videos/channel", {"id": A, "follow": True}); wait()
    check("volver a seguirlo no llena las novedades", req("/videos/status")[1]["news"] == 0 and req("/videos/channels")[1]["channels"][0]["n_lib"] > 0)
    # ── fallos de YouTube ──
    before = req("/videos/channels")[1]["channels"][0]
    Y.quota_after = Y.calls + 5
    req("/videos/channel", {"id": A, "refresh": True}); wait()
    c = req("/videos/channels")[1]["channels"][0]
    check("cupo agotado a mitad: aviso y no se pierde nada", "Cupo" in c["error"] and c["n"] == before["n"] and c["ok_at"] == before["ok_at"], c)
    Y.quota_after = None
    saved, Y.channels[A]["lists"] = Y.channels[A]["lists"], {"UULF": ["a000"], "UUSH": [], "UULV": [], "UUMO": []}
    gone = {i: Y.videos.pop(i) for i in list(Y.videos) if i.startswith("a") and i != "a000"}
    req("/videos/channel", {"id": A, "refresh": True}); wait()
    c = req("/videos/channels")[1]["channels"][0]
    check("YouTube devuelve casi nada: se desconfía y no se toca", "muy pocos" in (c["error"] or "") and c["n"] == before["n"], c)
    Y.videos.update(gone); Y.channels[A]["lists"] = saved
    req("/videos/channel", {"id": A, "refresh": True}); wait()
    con.execute("UPDATE videos SET members=1 WHERE id='a050'"); con.commit()
    check("un vídeo que pasa a ser solo para miembros deja de pedirse", "a050" not in {v["id"] for v in req("/videos/copies?view=pending")[1]["videos"]} and "a030" in {v["id"] for v in req("/videos/copies?view=pending")[1]["videos"]})
    req("/videos/add", {"url": "@beta"}); wait()
    Y.quota_after = Y.calls + 1
    con.execute("UPDATE channels SET ok_at='2026-01-01T00:00:00Z'"); con.commit()
    for x in (A, B):
        req("/videos/channel", {"id": x, "refresh": True})
    wait()
    check("sin cupo no se insiste con los demás canales", sum(bool(c["error"]) for c in req("/videos/channels")[1]["channels"]) == 1)
    Y.quota_after = None
    for x in (A, B):
        req("/videos/channel", {"id": x, "refresh": True})
    wait()
    req("/videos/channel", {"id": B, "follow": False})
    check("al ir bien se borra el aviso", req("/videos/channels")[1]["channels"][0]["error"] is None)
    s = req("/server/status")[1]
    check("estado del servidor", s["ok"] and s["videos"]["channels"] == 1 and s["videos"]["key"] and s["videos"]["copies"] == 1 and s["videos"]["errors"] == [], s.get("videos"))
    # ── revisión diaria de verdad ──
    con.execute("UPDATE channels SET ok_at='2020-01-01T00:00:00Z', try_at='2020-01-01T00:00:00Z'"); con.commit()
    srv.terminate(); srv.wait(10)
    Y.videos.pop("c_suelto123")
    srv = start(TSUMEVAULT_VIDEOS_DAILY="05:05", TSUMEVAULT_VIDEOS_TICK="0.2")
    for _ in range(100):
        if con.execute("SELECT MIN(ok_at) FROM channels WHERE followed=1").fetchone()[0] > "2026" and con.execute("SELECT miss_day FROM videos WHERE id='c_suelto123'").fetchone()[0]:
            break
        time.sleep(0.1)
    check("la revisión diaria lee los canales y mira los sueltos", con.execute("SELECT MIN(ok_at) FROM channels WHERE followed=1").fetchone()[0] > "2026" and con.execute("SELECT miss_day FROM videos WHERE id='c_suelto123'").fetchone()[0] is not None)
    time.sleep(0.6); n = Y.calls; time.sleep(0.8)
    check("y no la repite", Y.calls == n)
    con.close()
finally:
    srv.terminate(); srv.wait(10)
check("la clave no sale en los registros", KEY not in open(os.path.join(TMP, "log")).read())
# un fallo en los vídeos no tumba lo demás
bad = os.path.join(TMP, "roto"); open(bad, "w").write("x")
srv = start(TSUMEVAULT_VIDEOS_DIR=bad)
try:
    s = req("/server/status")
    check("si los vídeos no cargan, el servidor sigue", s[0] == 200 and s[1]["ok"] and s[1]["videos"] is None and req("/videos/library")[0] == 404)
finally:
    srv.terminate(); srv.wait(10)
# ninguna clave de Google en el repositorio, salvo la de la web de Awesome Baduk (_sources_scripts/awesome_baduk): es la de su
# aplicación Firebase, que la propia web entrega a cualquiera que la visita. Se reconoce por su huella, así que otra clave en esos ficheros sí salta
PUBLIC_KEYS = {"1f067549deba7d78cb6566f0ce272e35d936f8f63c97041e5ced85ddd083b355"}
root = os.path.dirname(HERE)
files = subprocess.run(["git", "ls-files", "*.py", "*.js", "*.html", "*.bat", "*.md", "*.sh", "*.ini", "*.txt"], cwd=root, capture_output=True, text=True).stdout.split("\n")
hits = [f for f in files if f and os.path.isfile(os.path.join(root, f)) and any(
    hashlib.sha256(k.encode()).hexdigest() not in PUBLIC_KEYS for k in re.findall(r"AIza(?!PRUEBA)[0-9A-Za-z_-]{35}", open(os.path.join(root, f), encoding="utf-8", errors="replace").read()))]
check("ninguna clave de Google en git", not hits, hits)
shutil.rmtree(TMP, ignore_errors=True)
print(f"\nRESULTADO VIDEOS: {N - len(FAILS)}/{N} PASS" + ("" if not FAILS else "  FALLAN: " + "; ".join(FAILS)))
sys.exit(1 if FAILS else 0)
