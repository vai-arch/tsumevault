"""Biblioteca de libros en la app (docs/WORKPLAN_BIBLIOTECA.md, entrega 2).

Lee la biblioteca de Calibre que publica books_store.py (books/current: metadata.db y los PDF) y nunca escribe en ella.
Lo propio de la app va aparte, en books/books.db: por qué página vas y si lo has leído, por el uuid del libro, que no
cambia aunque cambien el título o la carpeta.

    GET  /books/list                   catálogo entero con lo tuyo (son ~100 libros)
    GET  /books/book?id=<uuid>         un libro, con lo último que se sepa (al abrirlo: por dónde ibas en otro dispositivo)
    GET  /books/cover?id=<uuid>        portada (jpg)
    GET  /books/file?id=<uuid>         el PDF, también por trozos (Range)
    POST /books/state {id, page, pages, v, at} | {id, read: true|false, at} | {id, page: null, at}

Una versión publicada no cambia nunca (la siguiente es otra carpeta): por eso el catálogo se guarda en memoria mientras
«current» sea la misma y metadata.db se abre como inmutable.
"""
import json, logging, os, sqlite3, threading
from datetime import datetime, timezone

log = logging.getLogger("tsumevault")
DIR = os.environ.get("TSUMEVAULT_BOOKS_DIR") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "books")
_L = threading.Lock()
_CAT = {"key": None, "books": [], "error": None}

SCHEMA = """
CREATE TABLE state (            -- lo tuyo de cada libro
  uuid  TEXT PRIMARY KEY,
  page  INTEGER,                -- por la que vas (NULL: sin empezar)
  pages INTEGER,                -- las del PDF cuando se guardó
  v     TEXT,                   -- huella de ese PDF: si cambia, la página puede no ser la misma
  page_at TEXT,
  read  INTEGER,                -- 1 / 0: marcado en la app; NULL: lo que diga «Leído» en Calibre
  read_at TEXT
);
"""


class File:
    """Respuesta que es un fichero: la envía el servidor (tsumevault_server._send_file)."""

    def __init__(self, path, ctype):
        self.path, self.ctype = path, ctype


def db_path():
    return os.path.join(DIR, "books.db")


def current():
    return os.path.join(DIR, "current")


def connect():
    os.makedirs(DIR, exist_ok=True)
    con = sqlite3.connect(db_path(), timeout=15)
    con.row_factory = sqlite3.Row
    if con.execute("PRAGMA user_version").fetchone()[0] == 0:
        con.execute("PRAGMA journal_mode=WAL")
        con.executescript("BEGIN IMMEDIATE;" + SCHEMA.replace("CREATE TABLE", "CREATE TABLE IF NOT EXISTS") + "PRAGMA user_version=1;COMMIT;")
    return con


# ── Calibre ──
def _custom(con, label):
    """{id de libro: valor} de una columna propia, por su nombre interno; {} si no existe (se puede quitar en Calibre)."""
    c = con.execute("SELECT id, normalized FROM custom_columns WHERE label=?", (label,)).fetchone()
    if not c:
        return {}
    n = int(c[0])
    if c[1]:
        return dict(con.execute(f"SELECT l.book, v.value FROM books_custom_column_{n}_link l JOIN custom_column_{n} v ON v.id=l.value"))
    return dict(con.execute(f"SELECT book, value FROM custom_column_{n}"))


def _many(con, sql):
    out = {}
    for book, value in con.execute(sql):
        out.setdefault(book, []).append(value)
    return out


def read_calibre(root):
    con = sqlite3.connect(f"file:{os.path.join(root, 'metadata.db')}?mode=ro&immutable=1", uri=True)
    try:
        authors = _many(con, "SELECT l.book, a.name FROM books_authors_link l JOIN authors a ON a.id=l.author ORDER BY l.id")
        tags = _many(con, "SELECT l.book, t.name FROM books_tags_link l JOIN tags t ON t.id=l.tag ORDER BY t.name COLLATE NOCASE")
        langs = _many(con, "SELECT l.book, g.lang_code FROM books_languages_link l JOIN languages g ON g.id=l.lang_code ORDER BY l.item_order")
        one = lambda sql: dict(con.execute(sql))  # noqa: E731
        series = one("SELECT l.book, s.name FROM books_series_link l JOIN series s ON s.id=l.series")
        rating = one("SELECT l.book, r.rating FROM books_ratings_link l JOIN ratings r ON r.id=l.rating")
        publ = one("SELECT l.book, p.name FROM books_publishers_link l JOIN publishers p ON p.id=l.publisher")
        text = one("SELECT book, text FROM comments")
        files = {b: (n, s) for b, n, s in con.execute("SELECT book, name, uncompressed_size FROM data WHERE format='PDF'")}
        nivel, leido = _custom(con, "nivel"), _custom(con, "leido")
        out = []
        for i, uuid, title, sort, asort, si, pub, path, added in con.execute(
                "SELECT id, uuid, title, sort, author_sort, series_index, pubdate, path, timestamp FROM books"):
            if i not in files:
                continue                                    # sin PDF no hay nada que leer
            year = int(pub[:4]) if (pub or "")[:4].isdigit() else 0
            out.append({"id": uuid, "title": title, "sort": sort or title, "authors": [a.replace("|", ",") for a in authors.get(i, [])], "asort": asort or "",
                        "series": series.get(i), "si": si if i in series else None, "tags": tags.get(i, []), "rating": (rating.get(i) or 0) / 2,
                        "level": nivel.get(i), "lang": (langs.get(i) or [None])[0], "year": year if year > 101 else None, "publisher": publ.get(i),
                        "text": text.get(i) or "", "added": (added or "")[:10], "cal_read": bool(leido.get(i)),
                        "_pdf": f"{path}/{files[i][0]}.pdf", "_cover": f"{path}/cover.jpg"})
        return out
    finally:
        con.close()


def catalog():
    """El catálogo de la versión publicada. Si la nueva no se entiende, sigue la última buena (y lo dice)."""
    try:
        key = os.readlink(current())
    except FileNotFoundError:
        return [], None
    with _L:
        if _CAT["key"] != key:
            root = os.path.join(DIR, key)
            try:
                with open(os.path.join(DIR, "manifests", os.path.basename(key) + ".json"), encoding="utf-8") as f:
                    files = json.load(f)["files"]
                real = {k.lower(): k for k in files}         # Windows no distingue mayúsculas; aquí sí
                books = read_calibre(root)
                for b in books:
                    b["_pdf"], b["_cover"] = (real.get(b[k].lower(), b[k]) for k in ("_pdf", "_cover"))
                    pdf, cover = files.get(b["_pdf"]), files.get(b["_cover"])
                    b["size"], b["v"] = (pdf[0], pdf[1][:16]) if pdf else (0, None)
                    b["cover"] = cover[1][:16] if cover else None
                    b["_pdf"], b["_cover"] = os.path.join(root, b["_pdf"]), os.path.join(root, b["_cover"])
                _CAT.update(key=key, books=[b for b in books if b["v"]], error=None)
            except Exception as e:  # noqa: BLE001 — una biblioteca que no se entiende no puede dejar sin libros
                if _CAT["error"] is None or _CAT["error"][0] != key:
                    log.exception("[libros] no se puede leer %s", key)
                _CAT["error"] = (key, str(e))
        return _CAT["books"], _CAT["error"][1] if _CAT["error"] else None


# ── Lo tuyo ──
def _join(b, s):
    d = {k: v for k, v in b.items() if k[0] != "_" and k != "cal_read"}
    d.update(page=s["page"] if s else None, pages=s["pages"] if s else None, page_v=s["v"] if s else None, page_at=s["page_at"] if s else None,
             read=bool(s["read"]) if s and s["read"] is not None else b["cal_read"])
    return d


def _find(uuid):
    return next((b for b in catalog()[0] if b["id"] == uuid), None)


def _id(qs):
    return qs.get("id", [""])[0]


def handle_list(qs):
    books, error = catalog()
    con = connect()
    try:
        st = {r["uuid"]: r for r in con.execute("SELECT * FROM state")}
    finally:
        con.close()
    return {"books": [_join(b, st.get(b["id"])) for b in books], "error": error}


def handle_book(qs):
    b = _find(_id(qs))
    if not b:
        return {"error": "book not found"}, 404
    con = connect()
    try:
        return _join(b, con.execute("SELECT * FROM state WHERE uuid=?", (b["id"],)).fetchone())
    finally:
        con.close()


def _file(qs, key, ctype):
    b = _find(_id(qs))
    if not b or not os.path.isfile(b[key]):
        return {"error": "file not found"}, 404
    return File(b[key], ctype)


def handle_file(qs):
    return _file(qs, "_pdf", "application/pdf")


def handle_cover(qs):
    return _file(qs, "_cover", "image/jpeg")


def _at(body):
    """Cuándo pasó, según el dispositivo; nunca en el futuro (un reloj adelantado taparía lo que venga después)."""
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    at = body.get("at")
    if at is None:
        return now
    datetime.strptime(at, "%Y-%m-%dT%H:%M:%SZ")
    return min(at, now)


def handle_state(body):
    b = _find(str(body.get("id") or ""))
    if not b:
        return {"error": "book not found"}, 404
    at = _at(body)
    con = connect()
    try:
        with con:
            con.execute("INSERT OR IGNORE INTO state (uuid) VALUES (?)", (b["id"],))
            if "read" in body:
                if not isinstance(body["read"], bool):
                    raise ValueError("read")
                con.execute("UPDATE state SET read=?, read_at=? WHERE uuid=? AND COALESCE(read_at, '')<=?", (int(body["read"]), at, b["id"], at))
            if "page" in body:
                page, pages = body["page"], body.get("pages")
                if page is None:                             # volver a empezar
                    pages = v = None
                else:
                    v = str(body.get("v") or b["v"])[:16]
                    if isinstance(page, bool) or not isinstance(page, int) or not isinstance(pages, int) or not 1 <= page <= pages <= 20000:
                        raise ValueError("page")
                # lo leído después en otro dispositivo manda sobre algo que llega tarde
                con.execute("UPDATE state SET page=?, pages=?, v=?, page_at=? WHERE uuid=? AND COALESCE(page_at, '')<=?", (page, pages, v, at, b["id"], at))
        return _join(b, con.execute("SELECT * FROM state WHERE uuid=?", (b["id"],)).fetchone())
    finally:
        con.close()


def server_status():
    """Para ⚙ → Estado del servidor. None si aún no hay biblioteca."""
    books, error = catalog()
    if not books and not error:
        return None
    name = os.path.basename(os.readlink(current()))
    with open(os.path.join(DIR, "manifests", name + ".json"), encoding="utf-8") as f:
        m = json.load(f)
    return {"version": m["version"], "at": m["at"], "host": m["host"], "books": len(books), "bytes": sum(v[0] for v in m["files"].values()), "error": error}


GET_ROUTES = {"/books/list": handle_list, "/books/book": handle_book, "/books/cover": handle_cover, "/books/file": handle_file}
POST_ROUTES = {"/books/state": handle_state}
