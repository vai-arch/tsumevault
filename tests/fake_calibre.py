"""Bibliotecas de Calibre de mentira para las pruebas de los libros: las tablas que lee server/books_api.py, con PDF y
portadas de verdad, publicadas con server/books_store.py."""
import hashlib, io, json, os, sqlite3, struct, subprocess, sys, tarfile, zlib

STORE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "server", "books_store.py")
SCHEMA = """
CREATE TABLE books (id INTEGER PRIMARY KEY, title TEXT, sort TEXT, timestamp TEXT, pubdate TEXT, series_index REAL DEFAULT 1.0, author_sort TEXT, path TEXT, uuid TEXT, has_cover INT);
CREATE TABLE authors (id INTEGER PRIMARY KEY, name TEXT); CREATE TABLE books_authors_link (id INTEGER PRIMARY KEY, book INT, author INT);
CREATE TABLE tags (id INTEGER PRIMARY KEY, name TEXT); CREATE TABLE books_tags_link (id INTEGER PRIMARY KEY, book INT, tag INT);
CREATE TABLE series (id INTEGER PRIMARY KEY, name TEXT); CREATE TABLE books_series_link (id INTEGER PRIMARY KEY, book INT, series INT);
CREATE TABLE ratings (id INTEGER PRIMARY KEY, rating INT); CREATE TABLE books_ratings_link (id INTEGER PRIMARY KEY, book INT, rating INT);
CREATE TABLE publishers (id INTEGER PRIMARY KEY, name TEXT); CREATE TABLE books_publishers_link (id INTEGER PRIMARY KEY, book INT, publisher INT);
CREATE TABLE languages (id INTEGER PRIMARY KEY, lang_code TEXT); CREATE TABLE books_languages_link (id INTEGER PRIMARY KEY, book INT, lang_code INT, item_order INT DEFAULT 0);
CREATE TABLE comments (id INTEGER PRIMARY KEY, book INT, text TEXT); CREATE TABLE data (id INTEGER PRIMARY KEY, book INT, format TEXT, uncompressed_size INT, name TEXT);
CREATE TABLE custom_columns (id INTEGER PRIMARY KEY, label TEXT, name TEXT, datatype TEXT, normalized BOOL);
INSERT INTO custom_columns VALUES (1, 'leido', 'Leido', 'bool', 0), (5, 'nivel', 'Nivel', 'text', 1);
CREATE TABLE custom_column_1 (id INTEGER PRIMARY KEY, book INT, value BOOL);
CREATE TABLE custom_column_5 (id INTEGER PRIMARY KEY, value TEXT); CREATE TABLE books_custom_column_5_link (id INTEGER PRIMARY KEY, book INT, value INT);
"""


def pdf(n, name="Book", w=420, h=600, toc=False, pad=0):
    """Un PDF de n páginas con su número en grande (y un índice, si se pide). pad: bytes de relleno por página."""
    obj, kids = {}, []
    first = 10
    for i in range(n):
        p = first + 2 * i
        s = f"0.9 0.86 0.75 rg 0 0 {w} {h} re f 0 g BT /F1 120 Tf {w / 2 - 70} {h / 2 - 40} Td ({i + 1}) Tj ET BT /F1 16 Tf 30 {h - 40} Td ({name}) Tj ET\n%{'x' * pad}\n".encode()
        obj[p] = f"<</Type/Page/Parent 2 0 R/MediaBox[0 0 {w} {h}]/Contents {p + 1} 0 R/Resources<</Font<</F1 3 0 R>>>>>>".encode()
        obj[p + 1] = b"<</Length %d>>stream\n" % len(s) + s + b"\nendstream"
        kids.append(f"{p} 0 R")
    obj[1] = b"<</Type/Catalog/Pages 2 0 R" + (b"/Outlines 4 0 R" if toc else b"") + b">>"
    obj[2] = f"<</Type/Pages/Count {n}/Kids[{' '.join(kids)}]>>".encode()
    obj[3] = b"<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>"
    if toc:
        obj[4] = b"<</Type/Outlines/First 5 0 R/Last 6 0 R/Count 2>>"
        obj[5] = f"<</Title(Chapter 1)/Parent 4 0 R/Next 6 0 R/Dest[{kids[2]}/Fit]>>".encode()
        obj[6] = f"<</Title(Chapter 2)/Parent 4 0 R/Prev 5 0 R/Dest[{kids[6]}/Fit]>>".encode()
    out, off = io.BytesIO(), {}
    out.write(b"%PDF-1.4\n")
    for k in sorted(obj):
        off[k] = out.tell(); out.write(b"%d 0 obj\n" % k + obj[k] + b"\nendobj\n")
    x, top = out.tell(), max(obj) + 1
    out.write(b"xref\n0 %d\n" % top + b"".join(b"%010d %05d %c \n" % (off.get(i, 0), 0 if i in off else 65535, b"n" if i in off else b"f") for i in range(top)))
    out.write(b"trailer<</Size %d/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF\n" % (top, x))
    return out.getvalue()


def png(r, g, b, w=300, h=420):
    raw = b"".join(b"\0" + bytes((r, g, max(0, b - y // 6))) * w for y in range(h))
    ch = lambda t, d: struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d))  # noqa: E731
    return b"\x89PNG\r\n\x1a\n" + ch(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)) + ch(b"IDAT", zlib.compress(raw)) + ch(b"IEND", b"")


def library(books):
    """books: [dict(id, title, author, pdf=bytes, cover=bytes, tags, series, si, rating (estrellas), level, lang, year, text, read)] → {ruta: bytes}"""
    con, files = sqlite3.connect(":memory:"), {}
    con.executescript(SCHEMA)

    def link(table, col, link_table, book, value, vcol=None):
        r = con.execute(f"SELECT id FROM {table} WHERE {col}=?", (value,)).fetchone()
        i = r[0] if r else con.execute(f"INSERT INTO {table} ({col}) VALUES (?)", (value,)).lastrowid
        con.execute(f"INSERT INTO {link_table} (book, {vcol or col}) VALUES (?, ?)", (book, i))
    for b in books:
        i, path = b["id"], b.get("path") or f"{b['author']}/{b['title']} ({b['id']})"
        con.execute("INSERT INTO books VALUES (?,?,?,?,?,?,?,?,?,1)", (i, b["title"], b.get("sort", b["title"]), f"2026-12-{10 + i % 19:02d} 10:00:00+00:00", f"{b.get('year', 101):04d}-01-02 00:00:00+00:00",
                                                                       b.get("si", 1.0), b["author"], path, b.get("uuid", f"uuid-{i}")))
        link("authors", "name", "books_authors_link", i, b["author"], "author")
        for t in b.get("tags", []):
            link("tags", "name", "books_tags_link", i, t, "tag")
        if b.get("series"):
            link("series", "name", "books_series_link", i, b["series"], "series")
        if b.get("rating"):
            link("ratings", "rating", "books_ratings_link", i, int(b["rating"] * 2))
        if b.get("publisher"):
            link("publishers", "name", "books_publishers_link", i, b["publisher"], "publisher")
        link("languages", "lang_code", "books_languages_link", i, b.get("lang", "eng"))
        if b.get("level"):
            link("custom_column_5", "value", "books_custom_column_5_link", i, b["level"])
        if "read" in b:
            con.execute("INSERT INTO custom_column_1 (book, value) VALUES (?, ?)", (i, int(b["read"])))
        if b.get("text"):
            con.execute("INSERT INTO comments (book, text) VALUES (?, ?)", (i, b["text"]))
        if b.get("pdf"):
            con.execute("INSERT INTO data (book, format, uncompressed_size, name) VALUES (?, 'PDF', ?, ?)", (i, len(b["pdf"]), b["title"]))
            files[f"{b.get('disk', path)}/{b['title']}.pdf"] = b["pdf"]
        if b.get("cover"):
            files[f"{b.get('disk', path)}/cover.jpg"] = b["cover"]
    con.commit()
    files["metadata.db"] = con.serialize()
    return files


def publish(files, root, base=None):
    """Lo publica como lo haría biblioteca.bat. Devuelve la versión."""
    env = dict(os.environ, TSUMEVAULT_BOOKS_DIR=root)
    call = lambda cmd, data: json.loads(subprocess.run([sys.executable, STORE, cmd], input=data, env=env, capture_output=True, check=True).stdout or b"{}")  # noqa: E731
    sha = {k: hashlib.sha256(v).hexdigest() for k, v in files.items()}
    t = io.BytesIO()
    with tarfile.open(fileobj=t, mode="w") as tar:
        for h, v in {sha[k]: v for k, v in files.items()}.items():
            i = tarfile.TarInfo(h); i.size = len(v); tar.addfile(i, io.BytesIO(v))
    call("recibir", t.getvalue())
    if base is None:
        base = call("estado", b"")["version"]
    return call("publicar", json.dumps({"base": base, "host": "portatil", "files": {k: [len(v), sha[k]] for k, v in files.items()}}).encode())["version"]
