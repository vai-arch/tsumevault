"""videos_api.py — VS1, VS3 y VS4 (docs/WORKPLAN_VIDEOS.md): biblioteca de vídeos de Go.

Base de datos propia (videos/videos.db), separada de tsumeVault.db: ni un fallo aquí ni una lectura larga de YouTube pueden
molestar a los problemas o a la sincronización. Se despacha SIN DB_LOCK, con su propio candado de escritura (_W); la red
nunca se usa con el candado tomado. La clave de YouTube está en videos/youtube_key.txt (fuera de git).

Rutas (con el mismo token que el resto):
    GET  /videos/library    la biblioteca, filtrada y por páginas (a medias primero)
    GET  /videos/video      ?id= un vídeo con su último estado
    GET  /videos/channels   canales con sus recuentos, y el estado de la lectura
    GET  /videos/catalog    ?channel= playlists de un canal · &set=none|all, o ?playlist= sus vídeos
    GET  /videos/news       lo nuevo de los canales, sin decidir
    GET  /videos/tags       etiquetas
    GET  /videos/copies     ?view=list copias y totales · ?view=pending&pc= lo que falta por copiar · ?view=pc&pc= lo que tiene un PC
    GET  /videos/status     avance de la lectura en marcha y cuántas novedades hay
    POST /videos/add        {url} canal, vídeo o playlist pegados
    POST /videos/channel    {id, follow|shorts|refresh}
    POST /videos/select     {add|remove|dismiss: [ids]} o {playlist, chosen}
    POST /videos/state      {id, seen} · {id, pos, at} · {id, copy}
    POST /videos/tags       {create|rename|delete|set}
    POST /videos/copy       resultado de una copia (lo manda tools/videos_copiar.py) o {id, status: 'retry'}

Reglas (sección 2 del plan):
    · library.removed_at: un vídeo quitado conserva su fila para que la revisión diaria no lo vuelva a meter.
    · Lo que se añade a una playlist elegida entera entra solo, si es de un canal que se sigue y no se quitó antes.
    · videos.news: 1 = novedad sin decidir, 2 = descartada. La primera lectura de un canal no crea novedades.
    · Un vídeo se da por desaparecido (state='gone') si falta en dos días distintos.
    · copies.mb_per_min la calcula SQLite: nunca se desfasa del tamaño y la duración."""
import logging
import os
import sqlite3
import threading
import time
from datetime import datetime, timedelta, timezone

import videos_yt as yt
from fox_api import daily_due, daily_slot

log = logging.getLogger("tsumevault")
DIR = os.environ.get("TSUMEVAULT_VIDEOS_DIR") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "videos")
DAILY_AT = os.environ.get("TSUMEVAULT_VIDEOS_DAILY", "05:05")      # UTC, entre Fox (04:30) y el archivo (05:37); 'off' la apaga
_W = threading.Lock()
MAX_LIMIT, MAX_IDS = 200, 3000
HALF_MIN_S = 15             # menos de esto no es «a medias»
SEEN_AT = 0.9               # a partir de aquí se marca visto solo
COPY_TRIES = 5
COPY_WAIT_D = (1, 1, 2, 4)  # días hasta el siguiente intento
KINDS = ("video", "short", "live")
START_TAGS = {"topic": ("Opening", "Joseki", "Middle game", "Endgame", "Tsumego", "Shape", "Pro game", "Review", "Other"),
              "level": ("DDK", "SDK", "Dan")}

SCHEMA = """
CREATE TABLE channels (
    id TEXT PRIMARY KEY, handle TEXT NOT NULL DEFAULT '', title TEXT NOT NULL, thumb TEXT NOT NULL DEFAULT '',
    followed INTEGER NOT NULL DEFAULT 1, shorts INTEGER NOT NULL DEFAULT 0, loaded INTEGER NOT NULL DEFAULT 0,
    added_at TEXT NOT NULL, try_at TEXT, ok_at TEXT, error TEXT, fails INTEGER NOT NULL DEFAULT 0);
CREATE TABLE playlists (
    id TEXT PRIMARY KEY, channel_id TEXT NOT NULL, title TEXT NOT NULL, pos INTEGER NOT NULL DEFAULT 0,
    lost INTEGER NOT NULL DEFAULT 0, chosen INTEGER NOT NULL DEFAULT 0, gone INTEGER NOT NULL DEFAULT 0);
CREATE INDEX playlists_channel ON playlists(channel_id);
CREATE TABLE videos (
    id TEXT PRIMARY KEY, channel_id TEXT NOT NULL, channel_title TEXT NOT NULL DEFAULT '', title TEXT NOT NULL,
    published_at TEXT NOT NULL DEFAULT '', duration_s INTEGER NOT NULL DEFAULT 0,
    kind TEXT NOT NULL DEFAULT 'video' CHECK (kind IN ('video', 'short', 'live')),
    members INTEGER NOT NULL DEFAULT 0, embeddable INTEGER NOT NULL DEFAULT 1,
    state TEXT NOT NULL DEFAULT 'ok' CHECK (state IN ('ok', 'gone')), miss_day TEXT,
    news INTEGER NOT NULL DEFAULT 0, first_seen TEXT NOT NULL);
CREATE INDEX videos_channel ON videos(channel_id, published_at);
CREATE INDEX videos_news ON videos(news) WHERE news = 1;
CREATE TABLE playlist_items (
    playlist_id TEXT NOT NULL, video_id TEXT NOT NULL, pos INTEGER NOT NULL, PRIMARY KEY (playlist_id, video_id)) WITHOUT ROWID;
CREATE INDEX playlist_items_video ON playlist_items(video_id);
CREATE TABLE library (
    video_id TEXT PRIMARY KEY, added_at TEXT NOT NULL, seen_at TEXT, pos_s REAL NOT NULL DEFAULT 0, pos_at TEXT,
    copy INTEGER NOT NULL DEFAULT 1, removed_at TEXT);
CREATE TABLE tags (id INTEGER PRIMARY KEY, grp TEXT NOT NULL CHECK (grp IN ('topic', 'level')), name TEXT NOT NULL COLLATE NOCASE, UNIQUE (grp, name));
CREATE TABLE video_tags (video_id TEXT NOT NULL, tag_id INTEGER NOT NULL, PRIMARY KEY (video_id, tag_id)) WITHOUT ROWID;
CREATE TABLE copies (
    video_id TEXT PRIMARY KEY, status TEXT NOT NULL CHECK (status IN ('ok', 'retry', 'failed', 'impossible')),
    file TEXT, size INTEGER, duration_s REAL, vcodec TEXT, acodec TEXT, width INTEGER, height INTEGER, language TEXT, pc TEXT, copied_at TEXT,
    tries INTEGER NOT NULL DEFAULT 0, next_try TEXT, error TEXT, old_size INTEGER, old_vcodec TEXT,
    mb_per_min REAL GENERATED ALWAYS AS (CASE WHEN size > 0 AND duration_s > 0 THEN size / 1048576.0 / (duration_s / 60.0) END) VIRTUAL);
CREATE TABLE meta (k TEXT PRIMARY KEY, v TEXT);
"""


def now():
    return datetime.now(timezone.utc)


def iso(d=None):
    return (d or now()).strftime("%Y-%m-%dT%H:%M:%SZ")


def db_path():
    return os.path.join(DIR, "videos.db")


def key_path():
    return os.path.join(DIR, "youtube_key.txt")


def connect():
    con = sqlite3.connect(db_path(), timeout=15)
    con.row_factory = sqlite3.Row
    return con


class _Db:
    """with _Db() as con: lectura. with _Db(True) as con: escritura, con el candado y en una transacción."""

    def __init__(self, write=False):
        self.write = write

    def __enter__(self):
        if self.write:
            _W.acquire()
        try:
            self.con = connect()
            if self.write:
                self.con.execute("BEGIN IMMEDIATE")
        except BaseException:
            if self.write:
                _W.release()
            raise
        return self.con

    def __exit__(self, et, e, tb):
        try:
            if self.write:
                self.con.rollback() if et else self.con.commit()
        finally:
            self.con.close()
            if self.write:
                _W.release()


def init():
    os.makedirs(DIR, exist_ok=True)
    with _W:
        con = connect()
        try:
            con.execute("PRAGMA journal_mode=WAL")
            if con.execute("PRAGMA user_version").fetchone()[0] == 0:
                con.executescript("BEGIN;" + SCHEMA + "PRAGMA user_version=1;COMMIT;")
                for g, names in START_TAGS.items():
                    con.executemany("INSERT INTO tags (grp, name) VALUES (?, ?)", [(g, n) for n in names])
                con.commit()
        finally:
            con.close()


# ── Guardar lo leído ──
def _add_library(con, ids, t, copy=None, again=False):
    """Mete vídeos en la biblioteca. Por defecto con copia, salvo directos (ocupan mucho) y solo para miembros (no se pueden bajar).
    again: también los que se quitaron (lo ha pedido el usuario); la revisión diaria nunca los devuelve."""
    n = 0
    for i in ids:
        v = con.execute("SELECT kind, members FROM videos WHERE id=?", (i,)).fetchone()
        if not v:
            continue
        r = con.execute("SELECT removed_at FROM library WHERE video_id=?", (i,)).fetchone()
        if r is None:
            c = int(v["kind"] != "live" and not v["members"]) if copy is None else int(bool(copy) and not v["members"])
            con.execute("INSERT INTO library (video_id, added_at, copy) VALUES (?, ?, ?)", (i, t, c))
        elif r["removed_at"] and again:
            con.execute("UPDATE library SET removed_at=NULL, added_at=? WHERE video_id=?", (t, i))
        else:
            continue
        con.execute("UPDATE videos SET news=0 WHERE id=?", (i,))
        n += 1
    return n


def _own_items(con, pid):
    """Vídeos de una playlist que son de canales que se siguen."""
    return [r[0] for r in con.execute(
        "SELECT i.video_id FROM playlist_items i JOIN videos v ON v.id=i.video_id JOIN channels c ON c.id=v.channel_id AND c.followed=1"
        " WHERE i.playlist_id=? AND v.state='ok' ORDER BY i.pos", (pid,))]


def _put_video(con, v, t, news):
    con.execute(
        "INSERT INTO videos (id, channel_id, channel_title, title, published_at, duration_s, kind, members, embeddable, news, first_seen)"
        " VALUES (?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET channel_id=excluded.channel_id, channel_title=excluded.channel_title,"
        " title=excluded.title, published_at=excluded.published_at, duration_s=excluded.duration_s, embeddable=excluded.embeddable,"
        " state='ok', miss_day=NULL" + (", kind=excluded.kind, members=excluded.members" if "own" in v else ""),
        (v["id"], v["channel"], v["channel_title"], v["title"], v["published"], v["duration"], v.get("kind", "video"),
         int(v.get("members", False)), int(v["embeddable"]), news, t))


def _missing(con, ids, t):
    day = t[:10]
    for i in ids:
        r = con.execute("SELECT miss_day FROM videos WHERE id=?", (i,)).fetchone()
        if r and not r["miss_day"]:
            con.execute("UPDATE videos SET miss_day=? WHERE id=?", (day, i))
        elif r and r["miss_day"] < day:
            con.execute("UPDATE videos SET state='gone', news=0 WHERE id=?", (i,))


def apply_channel(con, data, t):
    """Guarda la lectura entera de un canal (videos_yt.read_channel). Devuelve cuántas novedades y cuántos han entrado solos."""
    ch, cid = data["channel"], data["channel"]["id"]
    known = {r[0]: r[1] for r in con.execute("SELECT id, members FROM videos")}
    loaded = {r[0] for r in con.execute("SELECT id FROM channels WHERE followed=1 AND loaded=1")}
    news = 0
    for v in data["videos"].values():
        own = v["channel"] == cid
        new = v["id"] not in known and v["channel"] in loaded
        news += new and own
        # lo que es de otro canal conserva el tipo que le puso la lectura de su propio canal
        _put_video(con, dict(v, own=1) if own else v, t, int(new))
        if own and known.get(v["id"]) and not v["members"]:      # era solo para miembros y se ha abierto a todos: ya se puede copiar
            con.execute("UPDATE library SET copy=1 WHERE video_id=? AND ?<>'live'", (v["id"], v["kind"]))
            con.execute("DELETE FROM copies WHERE video_id=? AND status<>'ok'", (v["id"],))
    _missing(con, data["missing"], t)
    for n, p in enumerate(data["playlists"]):
        con.execute("INSERT INTO playlists (id, channel_id, title, pos, lost) VALUES (?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET"
                    " channel_id=excluded.channel_id, title=excluded.title, pos=excluded.pos, lost=excluded.lost, gone=0", (p["id"], cid, p["title"], n, p["lost"]))
        con.execute("DELETE FROM playlist_items WHERE playlist_id=?", (p["id"],))
        con.executemany("INSERT INTO playlist_items (playlist_id, video_id, pos) VALUES (?,?,?)", [(p["id"], i, pos) for i, pos in p["items"]])
    ids = [p["id"] for p in data["playlists"]]
    con.execute(f"UPDATE playlists SET gone=1 WHERE channel_id=? AND id NOT IN ({','.join('?' * len(ids))})", [cid] + ids)
    auto = 0
    for p in con.execute("SELECT id FROM playlists WHERE channel_id=? AND chosen=1", (cid,)).fetchall():
        auto += _add_library(con, _own_items(con, p["id"]), t)
    con.execute("UPDATE channels SET title=?, handle=?, thumb=?, loaded=1, ok_at=?, try_at=?, error=NULL, fails=0 WHERE id=?",
                (ch["title"], ch["handle"], ch["thumb"], t, t, cid))
    return {"news": news, "auto": auto}


# ── Lectura en segundo plano ──
LOOSE = "*"
_LOOSE = ("SELECT v.id FROM library l JOIN videos v ON v.id=l.video_id LEFT JOIN channels c ON c.id=v.channel_id AND c.followed=1"
          " WHERE l.removed_at IS NULL AND v.state='ok' AND c.id IS NULL")


class Reader:
    """Cola de canales por leer; un hilo que se acaba cuando no queda ninguno."""

    def __init__(self):
        self._l = threading.Lock()
        self._q, self._run, self._st = [], False, {"channel": None, "step": None}

    def status(self):
        with self._l:
            return {"running": self._run, "queued": len(self._q), **self._st}

    def add(self, cid):
        with self._l:
            if cid not in self._q:
                self._q.append(cid)
            if self._run:
                return
            self._run = True
        threading.Thread(target=self._loop, name="videos-read", daemon=True).start()

    def _loop(self):
        while True:
            with self._l:
                if not self._q:
                    self._run, self._st = False, {"channel": None, "step": None}
                    return
                cid = self._q.pop(0)
            try:
                stop = self._read_loose() if cid == LOOSE else self._read(cid)
            except Exception:  # noqa: BLE001 — un canal que falla no impide leer los demás
                log.exception("[videos] lectura de %s", cid)
                self._fail(cid, "Error interno al leer el canal")
                stop = False
            if stop:                               # sin cupo: los demás tampoco se podrían leer
                with self._l:
                    self._q.clear()

    def _fail(self, cid, msg):
        with _Db(True) as con:
            con.execute("UPDATE channels SET error=?, try_at=?, fails=fails+1 WHERE id=?", (msg, iso(), cid))

    def _read_loose(self):
        """Vídeos de la biblioteca de canales que no se siguen: ninguna otra lectura mira si continúan en YouTube."""
        with _Db(True) as con:
            con.execute("INSERT OR REPLACE INTO meta (k, v) VALUES ('loose_at', ?)", (iso(),))
            ids = [r[0] for r in con.execute(_LOOSE)]
        key = yt.read_key(key_path())
        if not ids or not key:
            return False
        try:
            got = yt.YouTube(key).videos(ids)
        except yt.YtError as e:
            log.warning("[videos] vídeos sueltos: %s", e)
            return isinstance(e, yt.QuotaError)
        with _Db(True) as con:
            for v in got.values():
                _put_video(con, v, iso(), 0)
            _missing(con, [i for i in ids if i not in got], iso())
        return False

    def _read(self, cid):
        with _Db() as con:
            c = con.execute("SELECT title FROM channels WHERE id=? AND followed=1", (cid,)).fetchone()
            known = [r[0] for r in con.execute("SELECT id FROM videos WHERE channel_id=? AND state='ok'", (cid,))]
        if not c:
            return False

        def step(s):
            with self._l:
                self._st = {"channel": c["title"], "step": s}
        step("vídeos")
        key = yt.read_key(key_path())
        if not key:
            self._fail(cid, "Falta la clave de YouTube en el servidor")
            return False
        y = yt.YouTube(key)
        try:
            data = yt.read_channel(y, cid, known, step)
            if known and len(data["missing"]) > max(20, len(known) // 2):   # YouTube a medias: mejor no tocar nada
                raise yt.YtError(f"YouTube ha devuelto muy pocos vídeos: faltan {len(data['missing'])} de {len(known)}")
        except yt.YtError as e:
            log.warning("[videos] %s: %s", c["title"], e)
            self._fail(cid, str(e))
            return isinstance(e, yt.QuotaError)
        with _Db(True) as con:
            if not con.execute("SELECT 1 FROM channels WHERE id=? AND followed=1", (cid,)).fetchone():
                return False                       # se dejó de seguir mientras se leía
            r = apply_channel(con, data, iso())
        log.info("[videos] %s: %d vídeos, %d nuevos, %d añadidos solos, %d unidades", c["title"], len(data["videos"]), r["news"], r["auto"], y.units)
        return False


READER = Reader()


def due_channels(con, t):
    """Canales a los que les toca la revisión diaria (los mismos plazos y reintentos que Fox)."""
    out = []
    for c in con.execute("SELECT id, ok_at, try_at, fails FROM channels WHERE followed=1 ORDER BY added_at"):
        fails = c["fails"] if c["try_at"] and c["try_at"] >= iso(daily_slot(t, DAILY_AT)) else 0
        if daily_due(t, c["ok_at"], c["try_at"], fails, DAILY_AT):
            out.append(c["id"])
    r = con.execute("SELECT v FROM meta WHERE k='loose_at'").fetchone()
    if (not r or r[0] < iso(daily_slot(t, DAILY_AT))) and con.execute(_LOOSE + " LIMIT 1").fetchone():
        out.append(LOOSE)
    return out


def daily_loop(tick_s=60):
    """En su propio hilo; nunca termina ni lanza."""
    while True:
        time.sleep(tick_s)
        try:
            if DAILY_AT == "off" or READER.status()["running"] or not os.path.isfile(key_path()):
                continue
            with _Db() as con:
                ids = due_channels(con, now())
            for i in ids:
                READER.add(i)
        except Exception:  # noqa: BLE001
            log.exception("[videos] revisión diaria")


# ── Consultas ──
def _one(qs, name, default=None):
    v = qs.get(name, [None])[0]
    return default if v in (None, "") else v


def _int(qs, name, default, lo, hi):
    return max(lo, min(hi, int(_one(qs, name, default))))


_ROW = """SELECT v.id, v.title, v.channel_id AS ch, COALESCE(c.title, v.channel_title) AS channel, v.published_at AS pub, v.duration_s AS dur, v.kind,
    v.members, v.embeddable AS embed, v.state, v.news, l.added_at, l.seen_at, l.pos_s AS pos, l.pos_at, l.copy, k.status AS cp, k.file AS cp_file, k.error AS cp_err,
    (l.video_id IS NOT NULL AND l.removed_at IS NULL) AS lib,
    (SELECT group_concat(tag_id) FROM video_tags t WHERE t.video_id=v.id) AS tags
    FROM videos v LEFT JOIN channels c ON c.id=v.channel_id LEFT JOIN library l ON l.video_id=v.id LEFT JOIN copies k ON k.video_id=v.id"""
_HALF = f"(l.seen_at IS NULL AND l.pos_s >= {HALF_MIN_S})"


def _rows(con, where, args, order, qs):
    lim, off = _int(qs, "limit", 100, 1, MAX_LIMIT), _int(qs, "offset", 0, 0, 10 ** 6)
    w = " WHERE " + " AND ".join(where) if where else ""
    total = con.execute("SELECT COUNT(*) FROM videos v LEFT JOIN channels c ON c.id=v.channel_id LEFT JOIN library l ON l.video_id=v.id"
                        " LEFT JOIN copies k ON k.video_id=v.id" + w, args).fetchone()[0]
    out = []
    for r in con.execute(f"{_ROW}{w} ORDER BY {order} LIMIT ? OFFSET ?", list(args) + [lim, off]):
        d = dict(r)
        d["tags"] = [int(x) for x in d["tags"].split(",")] if d["tags"] else []
        d["half"] = bool(d["lib"] and not d["seen_at"] and (d["pos"] or 0) >= HALF_MIN_S)
        out.append(d)
    return {"total": total, "offset": off, "videos": out}


def _text(qs, where, args):
    for w in (_one(qs, "q") or "").split()[:8]:      # todas las palabras, en cualquier orden
        where.append("(v.title LIKE ? ESCAPE '\\' OR COALESCE(c.title, v.channel_title) LIKE ? ESCAPE '\\')")
        p = "%" + w.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        args += [p, p]


def handle_library(qs):
    where, args, order = ["l.video_id IS NOT NULL", "l.removed_at IS NULL"], [], f"{_HALF} DESC, CASE WHEN {_HALF} THEN l.pos_at END DESC, l.added_at DESC, v.published_at DESC, v.id"
    seen = _one(qs, "seen", "0")
    if seen in ("0", "1"):
        where.append("l.seen_at IS " + ("NOT NULL" if seen == "1" else "NULL"))
    if seen == "1":
        order = "l.seen_at DESC, v.id"
    if _one(qs, "channel"):
        where.append("v.channel_id=?"); args.append(_one(qs, "channel"))
    if _one(qs, "playlist"):
        where.append("v.id IN (SELECT video_id FROM playlist_items WHERE playlist_id=?)"); args.append(_one(qs, "playlist"))
    for t in (_one(qs, "tags") or "").split(","):    # con varias etiquetas, las que las tengan todas
        if t:
            where.append("v.id IN (SELECT video_id FROM video_tags WHERE tag_id=?)"); args.append(int(t))
    _text(qs, where, args)
    with _Db() as con:
        if _one(qs, "playlist"):                     # lo que está a medias y, debajo, el orden de la playlist: es un curso
            half = "" if seen == "1" else f"{_HALF} DESC, CASE WHEN {_HALF} THEN l.pos_at END DESC, "
            r = _rows_ordered(con, where, args, half + "(SELECT pos FROM playlist_items WHERE playlist_id=? AND video_id=v.id)", [_one(qs, "playlist")], qs)
            pos = dict(con.execute("SELECT video_id, pos FROM playlist_items WHERE playlist_id=?", (_one(qs, "playlist"),)).fetchall())
            for v in r["videos"]:
                v["ord"] = pos.get(v["id"])          # «Next» sigue el curso aunque el vídeo esté arriba, en Continue
        else:
            r = _rows(con, where, args, order, qs)
        r["lists"] = [dict(x) for x in con.execute(      # solo las elegidas: un vídeo suyo puede estar en otras que no interesan
            "SELECT p.id, p.title, p.channel_id AS ch, COUNT(*) AS n FROM playlists p JOIN playlist_items i ON i.playlist_id=p.id"
            " JOIN library l ON l.video_id=i.video_id AND l.removed_at IS NULL WHERE p.chosen=1 GROUP BY p.id ORDER BY p.channel_id, p.pos")]
        r["channels"] = [dict(x) for x in con.execute(
            "SELECT v.channel_id AS id, COALESCE(c.title, v.channel_title) AS title, COUNT(*) AS n FROM library l JOIN videos v ON v.id=l.video_id"
            " LEFT JOIN channels c ON c.id=v.channel_id WHERE l.removed_at IS NULL GROUP BY v.channel_id ORDER BY title COLLATE NOCASE")]
    return r


def handle_video(qs):
    """Un vídeo, con lo último que se sepa de él: al abrirlo hay que seguir por donde se dejó en el otro dispositivo."""
    with _Db() as con:
        r = _rows(con, ["v.id=?"], [_one(qs, "id", "")], "v.id", {})
    return r["videos"][0] if r["videos"] else ({"error": "video not found"}, 404)


def _rows_ordered(con, where, args, order, order_args, qs):
    """Como _rows, con parámetros en el orden (van después de los del filtro)."""
    class C:
        @staticmethod
        def execute(sql, a):
            return con.execute(sql, list(a) if sql.startswith("SELECT COUNT") else list(a[:-2]) + order_args + list(a[-2:]))
    return _rows(C, where, args, order, qs)


_SHOWN = "(v.kind<>'short' OR c.shorts=1)"


def handle_channels(qs):
    with _Db() as con:
        rows = con.execute(
            "SELECT c.*, COUNT(v.id) AS n, SUM(v.kind='short') AS n_short, SUM(v.kind='live') AS n_live, SUM(v.members) AS n_members,"
            " SUM(l.video_id IS NOT NULL AND l.removed_at IS NULL) AS n_lib, SUM(v.news=1 AND " + _SHOWN + ") AS n_news"
            " FROM channels c LEFT JOIN videos v ON v.channel_id=c.id AND v.state='ok' LEFT JOIN library l ON l.video_id=v.id"
            " WHERE c.followed=1 GROUP BY c.id ORDER BY c.title COLLATE NOCASE").fetchall()
    return {"channels": [{k: (r[k] or 0 if k.startswith("n") else r[k]) for k in
                          ("id", "handle", "title", "thumb", "shorts", "loaded", "ok_at", "error", "n", "n_short", "n_live", "n_members", "n_lib", "n_news")} for r in rows],
            "key": os.path.isfile(key_path()), "reader": READER.status()}


def handle_catalog(qs):
    cid, pid, what = _one(qs, "channel"), _one(qs, "playlist"), _one(qs, "set")
    with _Db() as con:
        if pid:
            p = con.execute("SELECT * FROM playlists WHERE id=?", (pid,)).fetchone()
            if not p:
                return {"error": "playlist not found"}, 404
            where, args = ["v.id IN (SELECT video_id FROM playlist_items WHERE playlist_id=?)"], [pid]
            _text(qs, where, args)
            r = _rows_ordered(con, where, args, "(SELECT pos FROM playlist_items WHERE playlist_id=? AND video_id=v.id)", [pid], qs)
            for v in r["videos"]:
                v["other"] = not con.execute("SELECT 1 FROM channels WHERE id=? AND followed=1", (v["ch"],)).fetchone()
            r["playlist"] = {k: p[k] for k in ("id", "title", "channel_id", "chosen", "lost", "gone")}
            return r
        if not cid or not con.execute("SELECT 1 FROM channels WHERE id=?", (cid,)).fetchone():
            return {"error": "channel not found"}, 404
        none = "NOT EXISTS (SELECT 1 FROM playlist_items i JOIN playlists p ON p.id=i.playlist_id AND p.channel_id=v.channel_id WHERE i.video_id=v.id)"
        if what in ("none", "all"):
            where, args = ["v.channel_id=?", _SHOWN, "v.state='ok'"], [cid]
            if what == "none":
                where.append(none)
            _text(qs, where, args)
            return _rows(con, where, args, "v.published_at DESC, v.id", qs)
        pls = con.execute(
            "SELECT p.id, p.title, p.chosen, p.lost, p.gone, COUNT(v.id) AS n, COALESCE(SUM(l.video_id IS NOT NULL AND l.removed_at IS NULL), 0) AS n_lib,"
            " COALESCE(SUM(o.id IS NULL), 0) AS n_other, COALESCE(SUM(v.duration_s), 0) AS dur, COALESCE(SUM(v.members), 0) AS n_members"
            " FROM playlists p LEFT JOIN playlist_items i ON i.playlist_id=p.id LEFT JOIN videos v ON v.id=i.video_id"
            " LEFT JOIN library l ON l.video_id=v.id LEFT JOIN channels o ON o.id=v.channel_id AND o.followed=1"
            " WHERE p.channel_id=? GROUP BY p.id ORDER BY p.gone, p.pos", (cid,)).fetchall()
        base = f"SELECT COUNT(*) FROM videos v JOIN channels c ON c.id=v.channel_id WHERE v.channel_id=? AND v.state='ok' AND {_SHOWN}"
        return {"playlists": [dict(p) for p in pls], "n_all": con.execute(base, (cid,)).fetchone()[0],
                "n_none": con.execute(base + " AND " + none, (cid,)).fetchone()[0]}


_NEWS = ["v.news=1", "v.state='ok'", "c.followed=1", _SHOWN]


def handle_news(qs):
    with _Db() as con:
        return _rows(con, _NEWS, [], "v.published_at DESC, v.id", qs)


def _count_news(con):
    return con.execute("SELECT COUNT(*) FROM videos v JOIN channels c ON c.id=v.channel_id WHERE " + " AND ".join(_NEWS)).fetchone()[0]


def handle_status(qs):
    with _Db() as con:
        return {"reader": READER.status(), "news": _count_news(con)}


def _tags(con):
    return {"tags": [dict(r) for r in con.execute(
        "SELECT t.id, t.grp, t.name, COUNT(l.video_id) AS n FROM tags t LEFT JOIN video_tags x ON x.tag_id=t.id"
        " LEFT JOIN library l ON l.video_id=x.video_id AND l.removed_at IS NULL GROUP BY t.id ORDER BY t.grp DESC, t.id")]}


def handle_tags_get(qs):
    with _Db() as con:
        return _tags(con)


_WANTED = "l.copy=1 AND l.removed_at IS NULL AND v.state='ok' AND v.members=0"


def handle_copies(qs):
    view, t = _one(qs, "view", "list"), iso()
    with _Db() as con:
        if view == "pending":
            w = f"FROM library l JOIN videos v ON v.id=l.video_id LEFT JOIN copies k ON k.video_id=v.id WHERE {_WANTED}" \
                " AND (k.status IS NULL OR (k.status='retry' AND COALESCE(k.next_try, '')<=?))"
            rows = con.execute("SELECT v.id, v.title, v.channel_id AS ch, COALESCE((SELECT title FROM channels WHERE id=v.channel_id), v.channel_title) AS channel,"
                               f" v.published_at AS pub, v.duration_s AS dur {w} ORDER BY l.added_at, v.published_at, v.id LIMIT ?", (t, _int(qs, "limit", 50, 1, MAX_LIMIT))).fetchall()
            return {"total": con.execute("SELECT COUNT(*) " + w, (t,)).fetchone()[0], "videos": [dict(r) for r in rows]}
        if view == "pc":
            # y las playlists elegidas, en el orden del canal: el PC ordena las copias en una carpeta por playlist y hace sus listas .m3u8
            lists = [dict(p) for p in con.execute("SELECT p.id, p.title, p.channel_id AS ch, COALESCE(c.title, '') AS channel FROM playlists p LEFT JOIN channels c ON c.id=p.channel_id"
                                                  " WHERE p.chosen=1 ORDER BY p.channel_id, p.pos, p.id")]
            for p in lists:
                p["items"] = [r[0] for r in con.execute("SELECT video_id FROM playlist_items WHERE playlist_id=? ORDER BY pos", (p["id"],))]
            return {"copies": [dict(r) for r in con.execute("SELECT k.video_id AS id, k.file, k.size, v.channel_id AS ch, COALESCE(c.title, v.channel_title) AS channel, v.title, v.duration_s AS dur"
                                                            " FROM copies k JOIN videos v ON v.id=k.video_id LEFT JOIN channels c ON c.id=v.channel_id"
                                                            " WHERE k.status='ok' AND k.pc=?", (_one(qs, "pc", ""),))], "lists": lists}
        order = {"mbmin": "k.mb_per_min DESC", "size": "k.size DESC", "date": "k.copied_at DESC"}[_one(qs, "sort", "mbmin")]
        where, args = ["k.video_id IS NOT NULL"], []
        extra = "NOT (l.video_id IS NOT NULL AND l.removed_at IS NULL AND l.copy=1)"
        if _one(qs, "show") == "extra":
            where += ["k.status='ok'", extra]
        elif _one(qs, "show") == "errors":
            where.append("k.status<>'ok'")
        else:
            where.append("k.status='ok'")
        if _one(qs, "codec"):
            where.append("k.vcodec=?"); args.append(_one(qs, "codec"))
        r = _rows(con, where, args, order + ", v.id", qs)
        for v in r["videos"]:
            v["copy_info"] = dict(con.execute("SELECT status, file, size, duration_s, vcodec, acodec, width, height, language, pc, copied_at, tries, next_try,"
                                              " error, old_size, old_vcodec, ROUND(mb_per_min, 2) AS mb_per_min FROM copies WHERE video_id=?", (v["id"],)).fetchone())
        one = lambda sql: con.execute(sql).fetchone()  # noqa: E731
        j = "FROM copies k LEFT JOIN library l ON l.video_id=k.video_id WHERE k.status='ok'"
        n, size = one(f"SELECT COUNT(*), COALESCE(SUM(k.size), 0) {j}")
        n2, size2 = one(f"SELECT COUNT(*), COALESCE(SUM(k.size), 0) {j} AND {extra}")
        r["sum"] = {"n": n, "size": size, "n_extra": n2, "size_extra": size2,
                    "n_errors": one("SELECT COUNT(*) FROM copies WHERE status<>'ok'")[0],
                    "n_pending": one(f"SELECT COUNT(*) FROM library l JOIN videos v ON v.id=l.video_id LEFT JOIN copies k ON k.video_id=v.id WHERE {_WANTED}"
                                     " AND (k.status IS NULL OR k.status='retry')")[0],
                    "codecs": [dict(x) for x in con.execute("SELECT vcodec, COUNT(*) AS n, SUM(size) AS size FROM copies WHERE status='ok' GROUP BY vcodec ORDER BY n DESC")]}
        return r


# ── Cambios ──
def _ids(v):
    if not isinstance(v, list) or len(v) > MAX_IDS or not all(isinstance(x, str) and 1 <= len(x) <= 20 for x in v):
        raise ValueError("ids")
    return list(dict.fromkeys(v))


def _follow(info):
    with _Db(True) as con:
        con.execute("INSERT INTO channels (id, handle, title, thumb, added_at) VALUES (?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET followed=1, title=excluded.title",
                    (info["id"], info["handle"], info["title"], info["thumb"], iso()))
    READER.add(info["id"])


def handle_add(body):
    """Un enlace pegado: canal (se sigue), vídeo suelto (a la biblioteca) o playlist (se elige entera; su canal hay que seguirlo)."""
    what = yt.parse_url(str(body.get("url") or "")[:500])
    if not what:
        return {"error": "No reconozco el enlace: tiene que ser de un canal, una playlist o un vídeo de YouTube"}, 400
    key = yt.read_key(key_path())
    if not key:
        return {"error": "Falta la clave de YouTube en el servidor"}, 503
    y = yt.YouTube(key)
    try:
        if what[0] in ("handle", "channel"):
            ch = y.channel(*what)
            with _Db() as con:
                old = con.execute("SELECT 1 FROM channels WHERE id=? AND followed=1", (ch["id"],)).fetchone()
            if not old:
                _follow(ch)
            return {"kind": "channel", "id": ch["id"], "title": ch["title"], "already": bool(old)}
        if what[0] == "video":
            v = y.videos([what[1]]).get(what[1])
            if not v:
                return {"error": "Ese vídeo no existe, es privado o todavía no se ha emitido"}, 404
            with _Db(True) as con:
                if not con.execute("SELECT 1 FROM videos WHERE id=?", (v["id"],)).fetchone():
                    v["kind"] = yt.kind_of(v, {"video": (), "short": (), "live": ()})
                    _put_video(con, v, iso(), 0)
                n = _add_library(con, [v["id"]], iso(), again=True)
            return {"kind": "video", "id": v["id"], "title": v["title"], "already": n == 0}
        p = y.playlist(what[1])
        with _Db(True) as con:
            known = con.execute("SELECT 1 FROM playlists WHERE id=?", (p["id"],)).fetchone()
            if known and con.execute("SELECT 1 FROM channels WHERE id=? AND followed=1", (p["channel"],)).fetchone():
                return dict(_choose(con, p["id"], True), kind="playlist", id=p["id"], title=p["title"])
            followed = con.execute("SELECT 1 FROM channels WHERE id=? AND followed=1", (p["channel"],)).fetchone()
        if followed:
            return {"error": "Esa playlist aún no está leída: actualiza el canal y vuelve a probar"}, 409
        return {"error": f"Para añadir esa playlist, sigue antes su canal: {p['channel_title']}", "channel": p["channel"], "channel_title": p["channel_title"]}, 409
    except yt.NotFound as e:
        return {"error": str(e)}, 404
    except yt.YtError as e:
        return {"error": str(e)}, 502


def handle_channel(body):
    cid = str(body["id"])
    with _Db(True) as con:
        c = con.execute("SELECT * FROM channels WHERE id=?", (cid,)).fetchone()
        if not c:
            return {"error": "channel not found"}, 404
        if "shorts" in body:
            con.execute("UPDATE channels SET shorts=? WHERE id=?", (int(bool(body["shorts"])), cid))
        if body.get("follow") is False:             # la biblioteca no se toca
            con.execute("UPDATE channels SET followed=0, loaded=0 WHERE id=?", (cid,))   # al volver a seguirlo, su catálogo no es novedad
            con.execute("UPDATE videos SET news=0 WHERE channel_id=? AND news=1", (cid,))
            con.execute("UPDATE playlists SET chosen=0 WHERE channel_id=?", (cid,))
    if body.get("follow") is True and not c["followed"]:
        _follow(dict(c))
    elif body.get("refresh") and c["followed"]:
        READER.add(cid)
    return {"ok": True}


def _choose(con, pid, chosen):
    con.execute("UPDATE playlists SET chosen=? WHERE id=?", (int(chosen), pid))
    return {"ok": True, "added": _add_library(con, _own_items(con, pid), iso(), again=True) if chosen else 0}


def handle_select(body):
    t = iso()
    with _Db(True) as con:
        if "playlist" in body:
            if not con.execute("SELECT 1 FROM playlists WHERE id=?", (str(body["playlist"]),)).fetchone():
                return {"error": "playlist not found"}, 404
            return dict(_choose(con, str(body["playlist"]), bool(body["chosen"])), news=_count_news(con))
        added = _add_library(con, _ids(body.get("add") or []), t, again=True)
        removed = 0
        for i in _ids(body.get("remove") or []):
            removed += con.execute("UPDATE library SET removed_at=? WHERE video_id=? AND removed_at IS NULL", (t, i)).rowcount
        for i in _ids(body.get("dismiss") or []):
            con.execute("UPDATE videos SET news=2 WHERE id=? AND news=1", (i,))
        for i in _ids(body.get("undismiss") or []):
            con.execute("UPDATE videos SET news=1 WHERE id=? AND news=2", (i,))
        return {"ok": True, "added": added, "removed": removed, "news": _count_news(con)}


def handle_state(body):
    i, t = str(body["id"]), iso()
    with _Db(True) as con:
        r = con.execute("SELECT l.*, v.duration_s AS dur, v.members AS members FROM library l JOIN videos v ON v.id=l.video_id WHERE l.video_id=? AND l.removed_at IS NULL", (i,)).fetchone()
        if not r:
            return {"ok": False, "error": "not in library"}, 404
        if "seen" in body:                          # al marcar o desmarcar se empieza de cero
            con.execute("UPDATE library SET seen_at=?, pos_s=0, pos_at=? WHERE video_id=?", (t if body["seen"] else None, t, i))
        elif "pos" in body:
            pos, at = float(body["pos"]), str(body.get("at") or t)
            datetime.strptime(at, "%Y-%m-%dT%H:%M:%SZ")
            at = min(at, t)                         # un reloj adelantado no puede bloquear a los demás
            if not 0 <= pos < 10 ** 6:
                raise ValueError("pos")
            if not r["pos_at"] or at >= r["pos_at"]:       # gana lo último, venga del dispositivo que venga
                seen = r["seen_at"] or (t if r["dur"] and pos >= r["dur"] * SEEN_AT else None)
                con.execute("UPDATE library SET pos_s=?, pos_at=?, seen_at=? WHERE video_id=?", (min(pos, r["dur"] or pos), at, seen, i))
        elif "copy" in body:
            if body["copy"] and r["members"]:
                return {"ok": False, "error": "members only"}, 409
            con.execute("UPDATE library SET copy=? WHERE video_id=?", (int(bool(body["copy"])), i))
        else:
            raise ValueError("state")
        n = con.execute("SELECT seen_at, pos_s AS pos, pos_at, copy FROM library WHERE video_id=?", (i,)).fetchone()
        return dict(dict(n), ok=True)


def handle_tags_post(body):
    def name(v):
        s = " ".join(str(v).split())
        if not 1 <= len(s) <= 40:
            raise ValueError("name")
        return s
    with _Db(True) as con:
        try:
            if "create" in body:
                if body["create"]["grp"] not in START_TAGS:
                    raise ValueError("grp")
                con.execute("INSERT INTO tags (grp, name) VALUES (?, ?)", (body["create"]["grp"], name(body["create"]["name"])))
            elif "rename" in body:
                con.execute("UPDATE tags SET name=? WHERE id=?", (name(body["rename"]["name"]), int(body["rename"]["id"])))
            elif "delete" in body:
                con.execute("DELETE FROM video_tags WHERE tag_id=?", (int(body["delete"]),))
                con.execute("DELETE FROM tags WHERE id=?", (int(body["delete"]),))
            elif "set" in body:
                s, tag = body["set"], int(body["set"]["tag"])
                if not con.execute("SELECT 1 FROM tags WHERE id=?", (tag,)).fetchone():
                    return {"error": "tag not found"}, 404
                for i in _ids(s["ids"]):
                    if s["on"]:
                        con.execute("INSERT OR IGNORE INTO video_tags (video_id, tag_id) SELECT id, ? FROM videos WHERE id=?", (tag, i))
                    else:
                        con.execute("DELETE FROM video_tags WHERE video_id=? AND tag_id=?", (i, tag))
            else:
                raise ValueError("tags")
        except sqlite3.IntegrityError:
            return {"error": "Ya hay una etiqueta con ese nombre"}, 409
        return _tags(con)


def handle_copy(body):
    i, st, t = str(body["id"]), body["status"], iso()
    with _Db(True) as con:
        if not con.execute("SELECT 1 FROM videos WHERE id=?", (i,)).fetchone():
            return {"error": "video not found"}, 404
        k = con.execute("SELECT * FROM copies WHERE video_id=?", (i,)).fetchone()
        if st == "ok":
            size, dur = int(body["size"]), float(body["duration_s"])
            if size <= 0 or dur <= 0 or not str(body.get("file") or ""):
                raise ValueError("copy")
            conv = k is not None and k["status"] == "ok" and bool(body.get("converted"))      # comprimida con otro programa: se recuerda cómo se descargó
            old = (k["old_size"] or k["size"], k["old_vcodec"] or k["vcodec"]) if conv else (None, None)
            con.execute("INSERT OR REPLACE INTO copies (video_id, status, file, size, duration_s, vcodec, acodec, width, height, language, pc, copied_at, old_size, old_vcodec)"
                        " VALUES (?,'ok',?,?,?,?,?,?,?,?,?,?,?,?)",
                        (i, str(body["file"])[:500], size, dur, body.get("vcodec"), body.get("acodec"), body.get("width"), body.get("height"),
                         k["language"] if conv else body.get("language"), str(body.get("pc") or "")[:60], t) + old)
        elif st == "moved":                         # el mismo fichero en otra carpeta: lo demás no cambia
            if not str(body.get("file") or ""):
                raise ValueError("copy")
            if not con.execute("UPDATE copies SET file=? WHERE video_id=? AND status='ok' AND pc=?", (str(body["file"])[:500], i, str(body.get("pc") or ""))).rowcount:
                return {"error": "copy not found"}, 404
        elif st == "error":
            tries = (k["tries"] if k and k["status"] == "retry" else 0) + 1
            final = "impossible" if body.get("impossible") else "failed" if tries >= COPY_TRIES else "retry"
            nxt = iso(now() + timedelta(days=COPY_WAIT_D[tries - 1], hours=-2)) if final == "retry" else None   # -2 h: la pasada diaria no va al minuto
            con.execute("INSERT OR REPLACE INTO copies (video_id, status, tries, next_try, error, pc) VALUES (?,?,?,?,?,?)",
                        (i, final, tries, nxt, str(body.get("error") or "")[:300], str(body.get("pc") or "")[:60]))
        elif st in ("lost", "retry"):               # el fichero ya no está, o se quiere volver a probar: como si nunca se hubiera copiado
            if st == "retry" and k and k["status"] == "ok":
                return {"error": "already copied"}, 409
            con.execute("DELETE FROM copies WHERE video_id=?", (i,))
        else:
            raise ValueError("status")
        con.execute("INSERT OR REPLACE INTO meta (k, v) VALUES ('copy_at', ?)", (t,))
        return {"ok": True}


def server_status():
    """VS5: para ⚙ → Estado del servidor. None si no se usa."""
    if not os.path.isfile(db_path()):
        return None
    with _Db() as con:
        c = con.execute("SELECT COUNT(*) AS n, MIN(ok_at) AS ok_at, SUM(ok_at IS NULL) AS never FROM channels WHERE followed=1").fetchone()
        errs = [f"{r['title']}: {r['error']}" for r in con.execute("SELECT title, error FROM channels WHERE followed=1 AND error IS NOT NULL")]
        k = con.execute("SELECT COUNT(*), COALESCE(SUM(size), 0) FROM copies WHERE status='ok'").fetchone()
        at = con.execute("SELECT v FROM meta WHERE k='copy_at'").fetchone()
        return {"key": os.path.isfile(key_path()), "channels": c["n"], "ok_at": None if c["never"] else c["ok_at"], "errors": errs,
                "library": con.execute("SELECT COUNT(*) FROM library WHERE removed_at IS NULL").fetchone()[0], "copies": k[0], "copies_bytes": k[1],
                "pending": con.execute(f"SELECT COUNT(*) FROM library l JOIN videos v ON v.id=l.video_id LEFT JOIN copies k ON k.video_id=v.id WHERE {_WANTED}"
                                       " AND (k.status IS NULL OR k.status='retry')").fetchone()[0], "copy_at": at[0] if at else None}


GET_ROUTES = {"/videos/library": handle_library, "/videos/video": handle_video, "/videos/channels": handle_channels, "/videos/catalog": handle_catalog, "/videos/news": handle_news,
              "/videos/tags": handle_tags_get, "/videos/copies": handle_copies, "/videos/status": handle_status}
POST_ROUTES = {"/videos/add": handle_add, "/videos/channel": handle_channel, "/videos/select": handle_select, "/videos/state": handle_state,
               "/videos/tags": handle_tags_post, "/videos/copy": handle_copy}
init()
