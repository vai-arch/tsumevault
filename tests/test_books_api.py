#!/usr/bin/env python3
"""BB8: server/books_api.py con el servidor de verdad y una biblioteca publicada con books_store.py.
    python tests/test_books_api.py"""
import json, os, shutil, sqlite3, subprocess, sys, tempfile, threading, time, urllib.error, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE); sys.path[:0] = [HERE]
import fake_calibre as fc  # noqa: E402
N, FAILS, PORT = 0, [], 3494


def check(name, cond, extra=""):
    global N
    N += 1
    print(("PASS " if cond else "FAIL ") + name + (f"  {str(extra)[:900]}" if extra != "" and not cond else ""))
    if not cond:
        FAILS.append(name)


TMP = tempfile.mkdtemp(prefix="ba_"); RUN, BOOKS = os.path.join(TMP, "server"), os.path.join(TMP, "books"); os.makedirs(RUN)
for f in os.listdir(os.path.join(ROOT, "server")):
    if f.endswith((".py", ".json")):
        shutil.copy(os.path.join(ROOT, "server", f), RUN)
sqlite3.connect(os.path.join(RUN, "tsumeVault.db")).executescript(open(os.path.join(ROOT, "server", "db_schema.sql"), encoding="utf-8", errors="replace").read().replace("CREATE TABLE sqlite_sequence(name,seq);", ""))
ENV = {**os.environ, "TSUMEVAULT_TOKEN": "tok", "TSUMEVAULT_ORIGINS": "https://mia.example", "TSUMEVAULT_FOX_DAILY": "off", "TSUMEVAULT_VIDEOS_DAILY": "off", "TSUMEVAULT_BOOKS_DIR": BOOKS}
LOG = open(os.path.join(TMP, "log"), "w")
srv = subprocess.Popen([sys.executable, "tsumevault_server.py", str(PORT)], cwd=RUN, stdout=subprocess.DEVNULL, stderr=LOG, env=ENV)


def raw(path, body=None, token="tok", origin=None, **h):
    h = {k.replace("_", "-"): v for k, v in h.items()}
    if token: h["X-Auth-Token"] = token
    if origin: h["Origin"] = origin
    q = urllib.request.Request(f"http://127.0.0.1:{PORT}{path}", None if body is None else json.dumps(body).encode(), h)
    try:
        with urllib.request.urlopen(q, timeout=10) as r:
            return r.status, r.read(), r.headers
    except urllib.error.HTTPError as e:
        return e.code, e.read(), e.headers


def req(path, body=None, **k):
    s, b, _ = raw(path, body, **k)
    return s, json.loads(b)


def books():
    return {b["title"]: b for b in req("/books/list")[1]["books"]}


try:
    for _ in range(100):
        try:
            req("/server/status"); break
        except OSError:
            time.sleep(0.1)
    check("sin biblioteca: lista vacía y sin línea en el estado", req("/books/list") == (200, {"books": [], "error": None}) and req("/server/status")[1]["libros"] is None)

    P1, P2, C = fc.pdf(30, "Tesuji"), fc.pdf(12, "Otro"), fc.png(120, 60, 20)
    L = [dict(id=10, title="Tesuji", author="James Davies", pdf=P1, cover=C, tags=["Tesuji", "Problems"], series="Elementary Go", si=3.0, rating=5, level="2-Elementary Books", year=1975, publisher="Kiseido", text="<p>Bueno &amp; claro</p>", read=1),
         dict(id=7, title="Historias", author="Pernía| Horacio", pdf=P2, cover=fc.png(9, 9, 9), lang="spa", path="Pernia/HISTORIAS (7)", disk="Pernia/Historias (7)"),
         dict(id=9, title="Sin PDF", author="X", cover=C)]
    fc.publish(fc.library(L), BOOKS)
    b = books()
    check("lista: los que tienen PDF, con todo lo de Calibre", set(b) == {"Tesuji", "Historias"} and {k: b["Tesuji"][k] for k in ("id", "authors", "tags", "series", "si", "rating", "level", "lang", "year", "publisher", "text", "size", "read", "page")}
          == {"id": "uuid-10", "authors": ["James Davies"], "tags": ["Problems", "Tesuji"], "series": "Elementary Go", "si": 3.0, "rating": 5.0, "level": "2-Elementary Books", "lang": "eng", "year": 1975, "publisher": "Kiseido",
              "text": "<p>Bueno &amp; claro</p>", "size": len(P1), "read": True, "page": None}, b.get("Tesuji"))
    check("lo que falta va vacío; coma del autor; carpeta con otras mayúsculas", b["Historias"]["year"] is None and b["Historias"]["series"] is None and b["Historias"]["si"] is None and b["Historias"]["rating"] == 0 and b["Historias"]["level"] is None
          and b["Historias"]["authors"] == ["Pernía, Horacio"] and raw("/books/file?id=uuid-7")[1] == P2, b["Historias"])
    check("no salen rutas del servidor", TMP not in json.dumps(req("/books/list")[1]) and not any(k.startswith("_") for k in b["Tesuji"]))
    st = req("/server/status")[1]["libros"]
    check("estado del servidor", st["version"] == 1 and st["books"] == 2 and st["host"] == "portatil" and st["bytes"] > len(P1) and st["error"] is None, st)

    # ── ficheros ──
    s, body, h = raw("/books/file?id=uuid-10", origin="https://mia.example")
    check("el PDF entero, con lo que PDF.js necesita ver desde la web", s == 200 and body == P1 and h["Content-Type"] == "application/pdf" and h["Accept-Ranges"] == "bytes" and "Content-Range" in h["Access-Control-Expose-Headers"]
          and h["Access-Control-Allow-Origin"] == "https://mia.example" and h["Content-Encoding"] is None, dict(h))
    n = len(P1); R = lambda r: raw("/books/file?id=uuid-10", Range=r)  # noqa: E731
    s, body, h = R("bytes=100-199"); check("un trozo", s == 206 and body == P1[100:200] and h["Content-Range"] == f"bytes 100-199/{n}" and h["Content-Length"] == "100", (s, dict(h)))
    check("hasta el final, los últimos y pasándose", R(f"bytes={n - 5}-")[1] == P1[-5:] and R("bytes=-7")[1] == P1[-7:] and R(f"bytes=10-{n + 999}")[1] == P1[10:] and R(f"bytes=-{n + 9}")[1] == P1)
    s, body, h = R(f"bytes={n}-"); check("fuera del fichero: 416", s == 416 and body == b"" and h["Content-Range"] == f"bytes */{n}", (s, dict(h)))
    check("un Range raro se ignora", all(R(x)[0] == 200 for x in ("bytes=5-1,9-10", "páginas".encode().decode("latin1"), "bytes=-", "bytes=a-b")))
    q = urllib.request.Request(f"http://127.0.0.1:{PORT}/books/file", method="OPTIONS", headers={"Origin": "https://mia.example"})
    with urllib.request.urlopen(q) as r: check("permiso para pedir trozos desde la web", "Range" in r.headers["Access-Control-Allow-Headers"])
    check("portada", raw("/books/cover?id=uuid-10")[1] == C)
    check("sin clave, nada", all(raw(p, token=None)[0] == 401 for p in ("/books/list", "/books/file?id=uuid-10", "/books/cover?id=uuid-10", "/books/book?id=uuid-10")) and raw("/books/state", {"id": "uuid-10"}, token=None)[0] == 401)
    check("un libro que no existe o una ruta: 404", all(raw(f"/books/file?id={x}")[0] == 404 for x in ("nada", "../metadata.db", "", "uuid-9")) and req("/books/book?id=x")[0] == 404)

    # ── por dónde vas ──
    v = b["Tesuji"]["v"]; S = lambda **k: req("/books/state", {"id": "uuid-10", **k})  # noqa: E731
    r = S(page=12, pages=30, v=v, at="2026-12-20T10:00:00Z"); check("se guarda la página", r[0] == 200 and (r[1]["page"], r[1]["pages"], r[1]["page_v"]) == (12, 30, v) and req("/books/book?id=uuid-10")[1]["page"] == 12, r)
    S(page=3, pages=30, v=v, at="2026-12-20T09:00:00Z"); check("lo que llega tarde de otro dispositivo no pisa lo último", books()["Tesuji"]["page"] == 12)
    S(page=20, pages=30, v=v, at="2099-01-01T00:00:00Z"); S(page=21, pages=30, v=v); check("un reloj adelantado no bloquea lo siguiente", books()["Tesuji"]["page"] == 21, books()["Tesuji"])
    r = S(read=False); check("desmarcar en la app un «Leído» de Calibre", r[1]["read"] is False and r[1]["page"] == 21, r)
    r = S(read=True); check("y volver a marcarlo", r[1]["read"] is True)
    r = S(page=None); check("volver a empezar", r[0] == 200 and r[1]["page"] is None and r[1]["read"] is True, r)
    malos = [dict(page=0, pages=5), dict(page=6, pages=5), dict(page="3", pages=5), dict(page=True, pages=5), dict(page=2), dict(read=1), dict(page=1, pages=5, at="ayer"), dict(page=1, pages=5, at=5)]
    check("datos mal hechos: 400 y no cambian nada", [S(**m)[0] for m in malos] == [400] * len(malos) and books()["Tesuji"]["page"] is None, [S(**m)[0] for m in malos])
    check("escribir desde otra web, no", req("/books/state", {"id": "uuid-10", "page": 1, "pages": 2}, origin="https://evil.example")[0] == 403)
    ts = [threading.Thread(target=S, kwargs=dict(page=i, pages=30, at=f"2026-12-21T10:00:{i:02d}Z")) for i in range(1, 21)]
    S(page=None, at="2026-12-29T00:00:00Z"); req("/books/state", {"id": "uuid-7", "read": True}); [t.start() for t in ts]; [t.join() for t in ts]
    check("muchos a la vez: sin errores", books()["Historias"]["read"] is True)

    # ── se publica otra versión ──
    S(page=9, pages=30, v=v); L[0].update(title="Tesuji (2ª ed.)", pdf=P2, read=0); del L[1]; fc.publish(fc.library(L), BOOKS)
    b = books(); t = b.get("Tesuji (2ª ed.)", {})
    check("cambiar el título y el PDF en Calibre no pierde la página, y se sabe que el PDF es otro", set(b) == {"Tesuji (2ª ed.)"} and t["page"] == 9 and t["v"] != v == t["page_v"] and raw("/books/file?id=uuid-10")[1] == P2, b)
    check("la biblioteca publicada no se toca", not [f for f in os.listdir(os.path.join(BOOKS, "current")) if f.startswith("metadata.db-")])
    malo = fc.library(L); malo["metadata.db"] = b"esto no es una base de datos" * 99; fc.publish(malo, BOOKS)
    d = req("/books/list")[1]; check("un catálogo que no se entiende: sigue el anterior, y lo dice", [x["title"] for x in d["books"]] == ["Tesuji (2ª ed.)"] and d["error"] and raw("/books/file?id=uuid-10")[1] == P2 and req("/server/status")[1]["libros"]["error"], d["error"])
    fc.publish(fc.library(L), BOOKS); d = req("/books/list")[1]; check("y al arreglarse, el nuevo", d["error"] is None and len(d["books"]) == 1)

    if shutil.which("calibredb"):                          # con el Calibre de verdad, si está
        lib, env = os.path.join(TMP, "cal"), dict(os.environ, CALIBRE_CONFIG_DIRECTORY=os.path.join(TMP, "cfg")); os.makedirs(lib)
        open(os.path.join(TMP, "x.pdf"), "wb").write(P1)
        db = lambda *a: subprocess.run(["calibredb", *a, "--with-library", lib], env=env, capture_output=True, text=True)  # noqa: E731
        db("add_custom_column", "nivel", "Nivel", "text"); db("add_custom_column", "leido", "Leido", "bool")
        db("add", os.path.join(TMP, "x.pdf"), "--title", "Real", "--authors", "Ana Ruiz & Bo Li", "--tags", "Joseki", "--series", "Serie", "--series-index", "2", "--languages", "spa")
        db("set_custom", "nivel", "1", "4-Advanced Books"); db("set_custom", "leido", "1", "true"); db("set_metadata", "1", "--field", "rating:4", "--field", "pubdate:1999-01-02", "--field", "comments:Hola", "--field", "publisher:Ishi")
        files = {}
        for dd, _, fs in os.walk(lib):
            for f in fs:
                files[os.path.relpath(os.path.join(dd, f), lib)] = open(os.path.join(dd, f), "rb").read()
        fc.publish(files, BOOKS); x = books().get("Real", {})
        check("biblioteca hecha con Calibre de verdad", (x.get("authors"), x.get("tags"), x.get("series"), x.get("si"), x.get("lang"), x.get("level"), x.get("read"), x.get("rating"), x.get("year"), x.get("publisher")) ==
              (["Ana Ruiz", "Bo Li"], ["Joseki"], "Serie", 2.0, "spa", "4-Advanced Books", True, 4.0, 1999, "Ishi") and "Hola" in x["text"] and raw(f"/books/file?id={x['id']}")[1] == P1, x)
    check("nada raro en el registro del servidor", "Traceback" not in open(os.path.join(TMP, "log")).read().replace("[libros] no se puede leer", "", 1).split("[libros]")[-1] or open(os.path.join(TMP, "log")).read().count("Traceback") == 1, open(os.path.join(TMP, "log")).read()[-1500:])
finally:
    srv.terminate(); srv.wait(); shutil.rmtree(TMP, ignore_errors=True)
print(f"\nRESULTADO LIBROS (servidor): {N - len(FAILS)}/{N} PASS")
sys.exit(1 if FAILS else 0)
