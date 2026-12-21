"""archive_players.py — ficha de un jugador del archivo (docs/WORKPLAN_JUGADORES.md). Solo lectura de archive.db.

    /archive/player?id=<n> | ?name=<nombre>
        datos (Wikidata, biografía de la Wikipedia, rating de goratings y su historia), palmarés (títulos y finales
        perdidas de las competiciones seguidas, con nuestro campeón), estadísticas con nuestras partidas y rivales.
    /archive/ratings[?date=AAAA-MM-DD]
        la lista de goratings de esa semana entera, con el cambio de Elo y el enlace a nuestro jugador.
        La foto solo si Victor la pone en archive/fotos/ (junto a archive.db): <Q de Wikidata>.jpg o <nombre>.jpg, escrito
        como sea (mayúsculas, acentos y espacios dan igual: «fujisawa-shuko.jpg» vale para Fujisawa Shūko)
        (o .png, .webp). Se sirve con el token, como todo el archivo: /archive/foto?id=<n> (base64 en JSON).

Se registra solo en archive_api.GET_ROUTES al importarlo (archive_api lo importa).
"""
import base64
import collections
import os
import re
import unicodedata
import threading

import archive_api as aa
import archive_follow as af

_PAL = {"clave": None, "datos": None}
_PAL_LOCK = threading.Lock()


FOTO_EXT = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp"}
FOTO_MAX = 3 * 1024 * 1024


def _fotos_dir():
    return os.path.join(os.path.dirname(aa.db_path()), "fotos")


def foto_clave(texto):
    """«Fujisawa Shūko», «fujisawa-shuko», «FUJISAWA_SHUKO» → «fujisawashuko»: sin acentos, mayúsculas, espacios ni signos.
    Así el nombre del fichero no da problemas entre Windows y Linux (acentos, mayúsculas, espacios en scp)."""
    s = unicodedata.normalize("NFKD", texto or "")
    return re.sub(r"[^a-z0-9]", "", "".join(c for c in s if not unicodedata.combining(c)).lower())


def foto_nombres(nombre, q):
    """Nombres de fichero sencillos (solo a-z, 0-9 y guiones) que la ficha propone, en orden: el Q de Wikidata (no cambia
    nunca) y el nombre del jugador: «Q1234567», «fujisawa-shuko»."""
    out = [q] if q and re.fullmatch(r"Q\d+", q) else []
    s = unicodedata.normalize("NFKD", nombre or "")
    s = re.sub(r"[^a-z0-9]+", "-", "".join(c for c in s if not unicodedata.combining(c)).lower()).strip("-")
    if s:
        out.append(s)
    return out


def foto_fichero(nombre, q):
    """Ruta de la foto que Victor ha puesto en archive/fotos/, o None. Vale cualquier forma de escribir el Q o el nombre
    (mayúsculas, acentos, espacios o guiones dan igual) con .jpg, .jpeg, .png o .webp."""
    d = _fotos_dir()
    try:
        ficheros = sorted(os.listdir(d))
    except OSError:
        return None
    por_clave = {}
    for f in ficheros:
        base, ext = os.path.splitext(f)
        p = os.path.join(d, f)
        if ext.lower() in FOTO_EXT and os.path.isfile(p) and not os.path.islink(p):
            por_clave.setdefault(foto_clave(base), p)
    for k in ([foto_clave(q)] if q and re.fullmatch(r"Q\d+", q) else []) + [foto_clave(nombre)]:
        if k and k in por_clave:
            return por_clave[k]
    return None


def _tiene(con, tabla):
    return con.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (tabla,)).fetchone() is not None


def palmares(con):
    """{player_id: {"titulos": [...], "finales": [...]}} de las competiciones seguidas, con nuestro campeón. Se calcula una vez
    por archive.db (tarda unos segundos)."""
    try:
        clave = os.stat(aa.db_path()).st_mtime_ns
    except OSError:
        clave = None
    with _PAL_LOCK:
        if _PAL["clave"] == clave and _PAL["datos"] is not None:
            return _PAL["datos"]
        out = collections.defaultdict(lambda: {"titulos": [], "finales": []})
        if af._ready(con):
            for t in af._tournaments(con, True):
                t["team"] = af.is_team(con, t)
                if t["team"]:
                    continue                                       # el campeón es un equipo o un país, no un jugador
                for e in af._editions(con, t["slug"]):
                    ch, op, games = af.edition_champion(con, t, e)
                    if not ch or op or ch.get("id") is None:
                        continue
                    base = {"slug": t["slug"], "tournament": t["name"], "edition_id": e["id"], "edition": e["label"] or e["slug"],
                            "year": (e["date_to"] or e["date_from"] or "")[:4] or None, "score": ch.get("score") or "", "source": ch["source"]}
                    out[ch["id"]]["titulos"].append(dict(base, rival=None))
                    rival = _rival(games, ch)
                    if rival:
                        out[ch["id"]]["titulos"][-1]["rival"] = rival[1]
                        out[rival[0]]["finales"].append(dict(base, rival=ch["name"]))
        _PAL.update(clave=clave, datos=dict(out))
        return _PAL["datos"]


def _rival(games, ch):
    """(id, nombre) de quien perdió la serie por el título o la final, si eran dos."""
    if ch["source"] == "titulo":
        gs = [g for g in games if g["nivel"] == "titulo" and g["winner_id"] is not None]
    elif ch["source"] == "final":
        gs = [g for g in games if g["nivel"] == "principal" and g["winner_id"] is not None and g["ronda"]
              and af.FINAL_RE.search(g["ronda"]) and not af.NOT_FINAL_RE.search(g["ronda"])]
    else:
        return None
    quien = {p: n for g in gs for p, n in ((g["black_id"], g["black"]), (g["white_id"], g["white"])) if p is not None}
    if len(quien) != 2 or ch["id"] not in quien:
        return None
    return next((p, n) for p, n in quien.items() if p != ch["id"])


def estadisticas(con, pid):
    rows = con.execute("""SELECT g.date, g.result, g.black_id, g.white_id, pb.name, pw.name FROM ar_games g
                          LEFT JOIN ar_players pb ON pb.id = g.black_id LEFT JOIN ar_players pw ON pw.id = g.white_id
                          WHERE g.visible = 1 AND (g.black_id = ? OR g.white_id = ?)""", (pid, pid)).fetchall()
    tot = {"games": len(rows), "wins": 0, "losses": 0, "black": [0, 0], "white": [0, 0]}
    anios = collections.defaultdict(lambda: [0, 0])
    rivales = {}
    fechas = []
    for fecha, res, b, w, nb, nw in rows:
        soy_b = b == pid
        lado = af.winner_side(res)
        rid, rnom = (w, nw) if soy_b else (b, nb)
        r = rivales.setdefault(rid, {"id": rid, "name": rnom, "games": 0, "wins": 0, "losses": 0})
        r["games"] += 1
        if fecha:
            fechas.append(fecha)
        if lado is None:
            continue
        gana = (lado == "b") == soy_b
        k = 0 if gana else 1
        tot["wins" if gana else "losses"] += 1
        tot["black" if soy_b else "white"][k] += 1
        r["wins" if gana else "losses"] += 1
        if fecha and fecha[:4].isdigit():
            anios[fecha[:4]][k] += 1
    tot["first"] = min(fechas) if fechas else None
    tot["last"] = max(fechas) if fechas else None
    tot["years"] = [[y, a[0], a[1]] for y, a in sorted(anios.items())]
    top = sorted((r for r in rivales.values() if r["id"] is not None), key=lambda r: (-r["games"], r["name"] or ""))[:12]
    return tot, top


def handle_player(qs):
    pid, nombre = aa._one(qs, "id"), aa._one(qs, "name")
    con = aa._connect()
    try:
        if pid and str(pid).isdigit():
            p = con.execute("SELECT id, name, nationality FROM ar_players WHERE id = ?", (int(pid),)).fetchone()
        elif nombre:
            p = con.execute("SELECT id, name, nationality FROM ar_players WHERE name = ?", (nombre,)).fetchone()
        else:
            raise ValueError("falta id o name")
        if p is None:
            return {"error": "not found"}, 404
        pid = p["id"]
        d = {"id": pid, "name": p["name"], "nationality": p["nationality"]}
        d["aliases"] = sorted({a for (a,) in con.execute("SELECT alias FROM ar_player_aliases WHERE player_id = ?", (pid,)) if a != p["name"]})
        d["info"], d["ratings"] = None, []
        if _tiene(con, "ar_player_info"):
            r = con.execute("SELECT * FROM ar_player_info WHERE player_id = ?", (pid,)).fetchone()
            if r:
                i = dict(r)
                i["native"] = [x for x in (i.get("native") or "").split("|") if x]
                i["wikidata_url"] = f"https://www.wikidata.org/wiki/{i['wikidata']}" if i.get("wikidata") else None
                i["goratings_url"] = f"https://www.goratings.org/en/players/{i['goratings']}.html" if i.get("goratings") else None
                d["info"] = i
            d["ratings"] = [list(x) for x in con.execute("SELECT date, elo, rank FROM ar_player_ratings WHERE player_id = ? ORDER BY date", (pid,))]
        q = (d["info"] or {}).get("wikidata")
        d["photo"] = foto_fichero(p["name"], q) is not None
        d["photo_names"] = [n + ".jpg" for n in foto_nombres(p["name"], q)]
        d["stats"], d["opponents"] = estadisticas(con, pid)
        pal = palmares(con).get(pid) or {"titulos": [], "finales": []}
        d["titles"] = sorted(pal["titulos"], key=lambda x: (x["year"] or "", x["tournament"]), reverse=True)
        d["finals"] = sorted(pal["finales"], key=lambda x: (x["year"] or "", x["tournament"]), reverse=True)
        return d
    finally:
        con.close()


def handle_ratings(qs):
    """La lista de goratings de una semana (la última si no se dice), entera: puesto, nombre, sexo, país, Elo, cambio
    respecto a la lista anterior, y el jugador nuestro con sus partidas si está enlazado."""
    con = aa._connect()
    try:
        if not _tiene(con, "ar_ratings"):
            return {"ready": False, "dates": [], "rows": []}
        fechas = [f for (f,) in con.execute("SELECT DISTINCT date FROM ar_ratings ORDER BY date DESC")]
        fecha = aa._one(qs, "date") or (fechas[0] if fechas else None)
        if fecha not in fechas:
            return {"ready": True, "dates": fechas, "date": None, "rows": []}
        prev = next((f for f in fechas if f < fecha), None)
        antes = dict(con.execute("SELECT gid, elo FROM ar_ratings WHERE date = ?", (prev,))) if prev else {}
        juegan = dict(con.execute("""SELECT p, COUNT(*) FROM (SELECT black_id p FROM ar_games WHERE visible = 1
                                     UNION ALL SELECT white_id FROM ar_games WHERE visible = 1) WHERE p IS NOT NULL GROUP BY p"""))
        rows = []
        for gid, rank, name, sex, cc, elo, pid in con.execute(
                "SELECT gid, rank, name, sex, cc, elo, player_id FROM ar_ratings WHERE date = ? ORDER BY rank", (fecha,)):
            rows.append({"rank": rank, "gid": gid, "name": name, "sex": sex, "cc": cc, "elo": elo,
                         "delta": elo - antes[gid] if gid in antes and elo is not None and antes[gid] is not None else None,
                         "new": bool(prev) and gid not in antes, "id": pid, "games": juegan.get(pid, 0) if pid else 0})
        return {"ready": True, "dates": fechas, "date": fecha, "prev": prev, "rows": rows}
    finally:
        con.close()


def handle_foto(qs):
    """La foto de un jugador, en base64 dentro de JSON (así va con el token y se guarda para verla sin conexión)."""
    pid = aa._one(qs, "id")
    if not pid or not str(pid).isdigit():
        raise ValueError("falta id")
    con = aa._connect()
    try:
        p = con.execute("SELECT name FROM ar_players WHERE id = ?", (int(pid),)).fetchone()
        if p is None:
            return {"error": "not found"}, 404
        q = None
        if _tiene(con, "ar_player_info"):
            r = con.execute("SELECT wikidata FROM ar_player_info WHERE player_id = ?", (int(pid),)).fetchone()
            q = r[0] if r else None
    finally:
        con.close()
    f = foto_fichero(p["name"], q)
    if not f:
        return {"error": "no photo"}, 404
    if os.path.getsize(f) > FOTO_MAX:
        return {"error": "photo too big (max 3 MB)"}, 413
    with open(f, "rb") as fh:
        datos = base64.b64encode(fh.read()).decode("ascii")
    return {"mime": FOTO_EXT[os.path.splitext(f)[1].lower()], "data": datos, "file": os.path.basename(f)}


aa.GET_ROUTES["/archive/player"] = aa.guarded(handle_player)
aa.GET_ROUTES["/archive/foto"] = aa.guarded(handle_foto)
aa.GET_ROUTES["/archive/ratings"] = aa.guarded(handle_ratings)
