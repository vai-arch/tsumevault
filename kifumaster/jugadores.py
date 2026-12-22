#!/usr/bin/env python3
"""Fichas de jugadores (docs/WORKPLAN_JUGADORES.md): ratings de goratings, datos de Wikidata y resumen de Wikipedia.

Lo baja jugadores_bajar.py (en el servidor, una vez por semana) a kifudata:
    goratings/lista_AAAA-MM-DD.html     la lista de ratings de esa semana (no se puede volver a bajar: va al backup)
    goratings/descargas.tsv             registro de lo bajado
    goratings/fotos_url.tsv             dirección de la foto en cada ficha de baduk.or.kr (solo el texto, no la foto)
    wikidata/jugadores_AAAA-MM-DD.json  jugadores de Go de Wikidata (una consulta SPARQL)
    wikipedia/Q<n>.json                 resumen de su artículo de la Wikipedia en inglés (texto, sin imágenes)

Y la reconstrucción (kifu_build) lo enlaza con nuestros jugadores y lo deja en archive.db:
    ar_player_info      una fila por jugador enlazado: Wikidata, goratings, nacimiento, biografía…
    ar_player_ratings   Elo y puesto de cada lista semanal guardada (historia)
    ar_player_pending   lo que no se pudo enlazar (la auditoría lo enseña)

Cómo se enlaza (en este orden):
  1. jugadores_ids.txt (a mano, en git): «Nombre = Q123», «Nombre = goratings:1313», «Nombre = -» (sin Wikidata),
     «Nombre = goratings:-» (sin goratings).
  2. Wikidata: por el nombre en su escritura (井山裕太, 신진서…) contra nuestros alias; si no, por el nombre latino
     (sin importar el orden ni guiones: «Yuta Iyama» = «Iyama Yuta», «Shin Jin-seo» = «Shin Jinseo»). Si sale más de un
     candidato, no se enlaza (queda pendiente).
  3. goratings: por su id en Wikidata si lo tiene; si no, por el nombre latino, y la bandera para desempatar.
No se baja ninguna foto (solo se apunta su dirección, photo_url): Victor puede poner las suyas en fotos_jugadores.txt (en el servidor, junto a arreglos.json).
"""
import csv
import glob
import html
import html.parser
import json
import os
import re
import unicodedata
import urllib.parse

HERE = os.path.dirname(os.path.abspath(__file__))
IDS_FILE = os.environ.get("KIFU_JUGADORES_IDS", os.path.join(HERE, "jugadores_ids.txt"))
LISTA_RE = re.compile(r"lista_(\d{4}-\d\d-\d\d)\.html$")
WD_RE = re.compile(r"jugadores_(\d{4}-\d\d-\d\d)\.json$")

SCHEMA = """
CREATE TABLE IF NOT EXISTS ar_player_info (
  player_id INTEGER PRIMARY KEY REFERENCES ar_players(id),
  wikidata TEXT, goratings TEXT,                                   -- Q123 | id de goratings («1313», «cwa_CWA000704»)
  name_en TEXT, native TEXT,                                       -- como lo da Wikidata; native: nombres en su escritura, con «|»
  birth TEXT, death TEXT, birthplace TEXT, citizenship TEXT, sex TEXT,
  wiki_title TEXT, wiki_url TEXT, bio TEXT, bio_date TEXT,         -- resumen de la Wikipedia en inglés (CC BY-SA)
  rank INTEGER, elo INTEGER, rating_date TEXT,                     -- de la última lista de goratings en la que sale
  links TEXT,                                                      -- JSON: enlaces de su página de goratings a otras webs (baduk.or.kr…)
  photo_url TEXT,                                                  -- dirección de su foto en su ficha de baduk.or.kr (la foto no se baja)
  manual INTEGER NOT NULL DEFAULT 0                                -- 1 = enlazado a mano (jugadores_ids.txt)
);
CREATE TABLE IF NOT EXISTS ar_player_ratings (
  player_id INTEGER NOT NULL REFERENCES ar_players(id), date TEXT NOT NULL, rank INTEGER, elo INTEGER,
  PRIMARY KEY (player_id, date)
);
CREATE TABLE IF NOT EXISTS ar_photo_keys (                         -- nombre del fichero de la foto de cada jugador (sin extensión)
  key TEXT PRIMARY KEY,                                            -- «fujisawa-shuko»: solo a-z, 0-9 y guiones. No cambia nunca
  name TEXT NOT NULL,                                              -- el nombre del jugador cuando se le dio
  player_id INTEGER,                                               -- el de esta reconstrucción; NULL si ya no está (la clave se guarda)
  since TEXT NOT NULL,
  has_photo INTEGER NOT NULL DEFAULT 0                             -- 1 = su foto está en archive/fotos (al reconstruir el catálogo)
);
CREATE TABLE IF NOT EXISTS ar_ratings (                            -- las listas de goratings enteras (también quien no es nuestro)
  date TEXT NOT NULL, gid TEXT NOT NULL, rank INTEGER, name TEXT, sex TEXT, cc TEXT, elo INTEGER,
  player_id INTEGER,                                               -- el nuestro, si está enlazado
  PRIMARY KEY (date, gid)
);
CREATE TABLE IF NOT EXISTS ar_player_pending (                     -- lo que no se pudo enlazar
  fuente TEXT NOT NULL,                                            -- goratings | wikidata | ids
  nombre TEXT NOT NULL, ref TEXT, motivo TEXT NOT NULL,            -- motivo: sin_jugador | ambiguo | repetido | no_existe
  candidatos TEXT, rank INTEGER, games INTEGER
);
"""


# ── nombres ──
def _sin_acentos(s):
    return "".join(c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c))


def es_latino(s):
    return bool(s) and all(ord(c) < 0x250 or not c.isalpha() for c in s)


def clave_latina(nombre):
    """«Shin Jin-seo» y «Jinseo Shin» → «jinseo shin»: sin acentos, sin guiones ni puntos, palabras ordenadas."""
    s = _sin_acentos(re.sub(r"\(.*?\)", " ", nombre or "")).lower()
    s = re.sub(r"[-'’.]", "", s)
    t = sorted(w for w in re.split(r"[^a-z0-9]+", s) if w)
    return " ".join(t)


def clave_nativa(nombre):
    """井山 裕太 → 井山裕太; 申眞諝 y 申真諝 quedan distintos (son alias distintos nuestros: los dos están)."""
    s = re.sub(r"[\(（].*?[\)）]", "", nombre or "")
    return re.sub(r"[\s·・,.]", "", unicodedata.normalize("NFKC", s))


# ── goratings ──
class _Lista(html.parser.HTMLParser):
    """Filas de la tabla de ratings: Rank | Name (enlace players/<id>.html) | ♂♀ | Flag (flags/<cc>.svg) | Elo.
    Va por celdas y no por columnas fijas, para aguantar cambios pequeños de la página."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.filas, self._tr, self._td, self._a = [], None, None, False

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "tr":
            self._tr = {"celdas": [], "id": None, "nombre": "", "cc": None}
        elif self._tr is None:
            return
        elif tag in ("td", "th"):
            self._td = []
        elif tag == "a":
            m = re.search(r"players/([^/\"']+?)\.html", a.get("href") or "")
            if m and not self._tr["id"]:
                self._tr["id"], self._a = m.group(1), True
        elif tag == "img":
            m = re.search(r"flags/([a-z]{2,3})\.(?:svg|png|gif)", (a.get("src") or "").lower())
            if m:
                self._tr["cc"] = m.group(1)

    def handle_endtag(self, tag):
        if tag == "a":
            self._a = False
        elif tag in ("td", "th") and self._tr is not None and self._td is not None:
            self._tr["celdas"].append(" ".join("".join(self._td).split()))
            self._td = None
        elif tag == "tr" and self._tr is not None:
            r, self._tr = self._tr, None
            nums = [int(c) for c in r["celdas"] if re.fullmatch(r"-?\d+", c)]
            if r["id"] and r["nombre"].strip() and len(nums) >= 2:
                sexo = next((("F" if "♀" in c else "M") for c in r["celdas"] if c in ("♂", "♀")), None)
                self.filas.append({"rank": nums[0], "id": r["id"], "name": " ".join(r["nombre"].split()),
                                   "sex": sexo, "cc": r["cc"], "elo": nums[-1]})

    def handle_data(self, data):
        if self._td is not None:
            self._td.append(data)
        if self._a and self._tr is not None:
            self._tr["nombre"] += data


def parse_goratings(texto):
    """[{rank, id, name, sex, cc, elo}] de la página principal de goratings (/en/)."""
    p = _Lista()
    p.feed(texto)
    vistos, out = set(), []
    for f in p.filas:                     # la misma persona no sale dos veces en una lista
        if f["id"] not in vistos:
            vistos.add(f["id"])
            out.append(f)
    return out


# enlaces de la página de cada jugador en goratings que se guardan: solo los de estos dominios (decisión de Victor, 21-dic:
# por ahora, la ficha de la asociación coreana; para añadir otro, se pone aquí)
ENLACES_DOMINIOS = ("baduk.or.kr",)
ENLACES_TSV = "enlaces.tsv"


def enlaces_externos(texto):
    """[url] de los enlaces de una página de jugador de goratings a los dominios de ENLACES_DOMINIOS (sin repetir, en orden)."""
    out = []
    for href in re.findall(r"""<a\b[^>]*\bhref\s*=\s*["']([^"']+)["']""", texto or "", re.I):
        href = html.unescape(href).strip()
        m = re.match(r"https?://([^/:?#]+)", href, re.I)
        if not m:
            continue
        host = m.group(1).lower()
        if not any(host == d or host.endswith("." + d) for d in ENLACES_DOMINIOS) or href in out:
            continue
        out.append(href)
    return out


def leer_enlaces(data_dir):
    """{id de goratings: (fecha, [url])} de goratings/enlaces.tsv (lo último de cada uno)."""
    p = os.path.join(data_dir, "goratings", ENLACES_TSV)
    out = {}
    if not os.path.exists(p):
        return out
    with open(p, encoding="utf-8") as f:
        for linea in f:
            c = linea.rstrip("\n").split("\t")
            if len(c) >= 3 and c[0] != "id":
                try:
                    out[c[0]] = (c[1], json.loads(c[2]))
                except ValueError:
                    pass
    return out


# ── dirección de la foto en la ficha de baduk.or.kr ──
FOTOS_URL_TSV = "fotos_url.tsv"
FICHA_TITULO = "기사정보 상세"            # la cabecera de los datos del jugador: su foto va justo después
FICHA_PARTIDAS = ("최근뉴스", "최근대국", "최근기보")   # lo que viene detrás; ahí salen también las fotos de sus rivales
FOTO_RE = re.compile(r"""<img\b[^>]*?\bsrc\s*=\s*["']([^"']*/FileUpDown/player/[^"']*)["']""", re.I)


def es_ficha_baduk(url):
    host = (urllib.parse.urlsplit(url).hostname or "").lower()
    return host == "baduk.or.kr" or host.endswith(".baduk.or.kr")


def url_foto(texto, pagina):
    """La dirección completa de la foto del jugador en su ficha de baduk.or.kr; None si no tiene. ValueError si la página no
    es una ficha (mantenimiento, cambio de diseño…): así no se apunta como «sin foto»."""
    t = re.sub(r"<!--.*?-->", "", texto or "", flags=re.S)
    m = FOTO_RE.search(t)
    ini = t.rfind(FICHA_TITULO, 0, m.start() if m else len(t))
    if ini < 0:
        raise ValueError("no parece una ficha de jugador")
    if not m or any(x in t[ini:m.start()] for x in FICHA_PARTIDAS):
        return None                       # la primera foto ya es de la lista de partidas: él no tiene
    u = urllib.parse.urlsplit(urllib.parse.urljoin(pagina, html.unescape(m.group(1)).strip()))
    if u.path.endswith("/"):              # sin foto, la web deja la carpeta sola
        return None
    return urllib.parse.urlunsplit(u._replace(path=urllib.parse.quote(u.path, safe="/%()")))


def leer_fotos_url(data_dir):
    """{url de la ficha: (fecha, url de la foto o None)} de goratings/fotos_url.tsv (lo último de cada una)."""
    p = os.path.join(data_dir, "goratings", FOTOS_URL_TSV)
    out = {}
    if os.path.exists(p):
        with open(p, encoding="utf-8") as f:
            for linea in f:
                c = linea.rstrip("\n").split("\t")
                if len(c) == 3 and c[0] != "ficha":
                    out[c[0]] = (c[1], c[2] or None)
    return out


def listas_goratings(data_dir):
    """[(fecha, ruta)] de las listas guardadas, de la más antigua a la más nueva."""
    out = []
    for p in glob.glob(os.path.join(data_dir, "goratings", "lista_*.html")):
        m = LISTA_RE.search(p)
        if m:
            out.append((m.group(1), p))
    return sorted(out)


# ── Wikidata y Wikipedia ──
def ultimo_wikidata(data_dir):
    fs = sorted((m.group(1), p) for p in glob.glob(os.path.join(data_dir, "wikidata", "jugadores_*.json")) if (m := WD_RE.search(p)))
    return fs[-1] if fs else (None, None)


def leer_wikidata(ruta):
    """[{q, en, alts[], natives[], birth, death, birthplace, citizenship, sex, wiki, goratings}] de lo que guardó jugadores_bajar."""
    if not ruta:
        return []
    with open(ruta, encoding="utf-8") as f:
        d = json.load(f)
    return d.get("jugadores", d) if isinstance(d, dict) else d


def leer_wikipedia(data_dir, q):
    p = os.path.join(data_dir, "wikipedia", f"{q}.json")
    if not os.path.exists(p):
        return None
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


# ── enlaces a mano ──
def leer_ids(warn=print, ruta=None):
    """jugadores_ids.txt → {nombre: {"wikidata": "Q1"|"-", "goratings": "1313"|"-"}}"""
    ruta = ruta or IDS_FILE
    out = {}
    if not os.path.exists(ruta):
        return out
    with open(ruta, encoding="utf-8-sig") as f:
        for n, linea in enumerate(f, 1):
            linea = linea.split("#", 1)[0].strip()
            if not linea:
                continue
            if "=" not in linea:
                warn(f"jugadores_ids.txt:{n}: falta «=»: {linea!r}")
                continue
            nombre, val = (x.strip() for x in linea.split("=", 1))
            d = out.setdefault(nombre, {})
            for v in val.split():
                if v == "-" or re.fullmatch(r"Q\d+", v):
                    d["wikidata"] = v
                elif v.startswith("goratings:") and v[10:]:
                    d["goratings"] = v[10:]
                else:
                    warn(f"jugadores_ids.txt:{n}: no entiendo {v!r} (Q123, goratings:1313, - o goratings:-)")
    return out


# ── fotos: nombre de fichero fijo ──
def clave_foto(nombre):
    """«Fujisawa Shūko» → «fujisawa-shuko»: sin acentos, en minúsculas, solo a-z, 0-9 y guiones (igual en Windows y Linux)."""
    s = unicodedata.normalize("NFKD", nombre or "")
    return re.sub(r"[^a-z0-9]+", "-", "".join(c for c in s if not unicodedata.combining(c)).lower()).strip("-") or "jugador"


FOTO_EXT = (".jpg", ".jpeg", ".png", ".webp")          # las mismas que server/archive_players.py


def claves_de(ficheros):
    """{clave} de una lista de nombres de fichero: el nombre sin extensión de los que son una foto."""
    return {b for b, ext in map(os.path.splitext, ficheros) if ext.lower() in FOTO_EXT}


def fotos_puestas(fotos_dir):
    """{clave} de las fotos que hay en la carpeta (el nombre sin extensión); vacío si la carpeta no está."""
    if not fotos_dir or not os.path.isdir(fotos_dir):
        return set()
    return claves_de(e.name for e in os.scandir(fotos_dir) if e.is_file(follow_symlinks=False))


FOTO_MAX = 3 * 1024 * 1024          # lo mismo que server/archive_players.py: una mayor no se enseña


def fotos_por_subir(con, carpeta, puestas):
    """([ruta], [aviso]) de las fotos de una carpeta del PC que faltan en el servidor. Solo las que se llaman como la clave de un
    jugador; las que no valen se avisan. puestas: {clave} de las que ya están allí."""
    claves = {k for (k,) in con.execute("SELECT key FROM ar_photo_keys")}
    rutas, avisos, vistas = [], [], set(puestas)
    for e in sorted(os.scandir(carpeta), key=lambda e: e.name):
        key, ext = os.path.splitext(e.name)
        if not e.is_file() or e.name.lower() in ("thumbs.db", "desktop.ini"):
            continue
        if ext.lower() not in FOTO_EXT:
            avisos.append(f"{e.name}: no es .jpg, .jpeg, .png ni .webp")
        elif key not in claves:
            avisos.append(f"{e.name}: ningún jugador tiene ese nombre de fichero")
        elif key in vistas:
            continue
        elif not 0 < e.stat().st_size <= FOTO_MAX:
            avisos.append(f"{e.name}: está vacía o pasa de 3 MB")
        else:
            vistas.add(key)
            rutas.append(e.path)
    return rutas, avisos


def escribir_fotos_faltan(con, puestas, ruta):
    """CSV (con «;» y BOM, para Excel) de los jugadores con dirección de foto que aún no la tienen en la carpeta: el nombre que
    hay que ponerle y la dirección, por orden de ranking. puestas: {clave} de las que ya están. Devuelve cuántas faltan."""
    filas = []
    for key, url, ficha, nombre, puesto in con.execute("""SELECT k.key, i.photo_url, i.links, p.name, i.rank FROM ar_player_info i
            JOIN ar_players p ON p.id = i.player_id JOIN ar_photo_keys k ON k.player_id = p.id
            WHERE i.photo_url IS NOT NULL ORDER BY i.rank IS NULL, i.rank, p.name"""):
        if key in puestas:
            continue
        ext = os.path.splitext(urllib.parse.urlsplit(url).path)[1].lower()
        ficha = next((u for u in json.loads(ficha or "[]") if es_ficha_baduk(u)), "")
        filas.append((key + (ext if ext in FOTO_EXT else ".jpg"), url, nombre, "" if puesto is None else puesto, ficha))
    tmp = ruta + ".tmp"
    with open(tmp, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(("nombre_fichero", "url_foto", "jugador", "puesto", "ficha"))
        w.writerows(filas)
    os.replace(tmp, ruta)
    return len(filas)


def claves_foto(con, anterior=None, hoy=None, fotos_dir=None):
    """Da a cada jugador una clave para el fichero de su foto (fotos/<clave>.jpg) y la conserva para siempre: se lee de la
    archive.db anterior y se copia tal cual. Un jugador nuevo la recibe de su nombre; si su nombre (o un alias suyo) es el de
    un jugador que ya la tenía (porque se ha unificado o renombrado), hereda esa. Las de jugadores que ya no están se guardan
    sin jugador, para que nadie más use su foto y para devolvérsela si vuelven. has_photo dice si la foto está en fotos_dir. Devuelve cuántas se han creado."""
    import datetime
    hoy = hoy or datetime.date.today().isoformat()
    con.executescript(SCHEMA)
    con.execute("DELETE FROM ar_photo_keys")
    viejas = []                                        # (key, name, since)
    if anterior and os.path.exists(anterior):
        import sqlite3
        old = None
        try:
            old = sqlite3.connect(f"file:{anterior}?mode=ro", uri=True)
            viejas = old.execute("SELECT key, name, since FROM ar_photo_keys").fetchall()
        except sqlite3.Error:
            viejas = []
        finally:
            if old is not None:
                old.close()
    jugadores = con.execute("SELECT id, name FROM ar_players ORDER BY id").fetchall()
    alias = {}
    for a, pid in con.execute("SELECT alias, player_id FROM ar_player_aliases"):
        alias.setdefault(pid, set()).add(a)
    por_nombre = {n: pid for pid, n in jugadores}
    dueño = {}                                         # key → player_id
    usadas = set()
    for key, name, since in viejas:
        usadas.add(key)
        pid = por_nombre.get(name)
        dueño[key] = pid
    tiene = {pid for pid in dueño.values() if pid is not None}
    # renombrados: la clave vieja sin dueño cuyo nombre es ahora un alias de un jugador que aún no tiene clave
    for key, name, since in viejas:
        if dueño[key] is None:
            pid = next((p for p, als in alias.items() if name in als and p not in tiene), None)
            if pid is not None:
                dueño[key] = pid
                tiene.add(pid)
    nuevas = 0
    filas = {key: (name, since) for key, name, since in viejas}
    for pid, n in jugadores:
        if pid in tiene:
            continue
        base = clave_foto(n)
        key, k = base, 1
        while key in usadas:
            k += 1
            key = f"{base}-{k}"
        usadas.add(key)
        dueño[key] = pid
        filas[key] = (n, hoy)
        nuevas += 1
    puestas = fotos_puestas(fotos_dir)
    con.executemany("INSERT INTO ar_photo_keys (key, name, player_id, since, has_photo) VALUES (?,?,?,?,?)",
                    [(k, filas[k][0], dueño.get(k), filas[k][1], int(k in puestas)) for k in filas])
    return nuevas


# ── enlazar ──
def _indices(con):
    """Nuestros jugadores con partidas visibles: por clave latina y por clave nativa → {clave: {player_id}}."""
    juegan = {pid: n for pid, n in con.execute("""SELECT p, COUNT(*) FROM (SELECT black_id p FROM ar_games WHERE visible = 1
                                                  UNION ALL SELECT white_id FROM ar_games WHERE visible = 1) WHERE p IS NOT NULL GROUP BY p""")}
    nombres = {pid: (n, nat) for pid, n, nat in con.execute("SELECT id, name, nationality FROM ar_players") if pid in juegan}
    lat, nat = {}, {}
    alias = [(pid, n) for pid, (n, _) in nombres.items()]
    alias += [(pid, a) for a, pid in con.execute("SELECT alias, player_id FROM ar_player_aliases") if pid in nombres]
    for pid, a in alias:
        if es_latino(a):
            k = clave_latina(a)
            if " " in k:                               # un nombre de una sola palabra no basta para saber quién es
                lat.setdefault(k, set()).add(pid)
        else:
            k = clave_nativa(a)
            if len(k) >= 2:
                nat.setdefault(k, set()).add(pid)
    return nombres, juegan, lat, nat


def _por_nacionalidad(cands, cc, nombres):
    if len(cands) <= 1 or not cc:
        return cands
    mismos = {p for p in cands if cc.upper() in (nombres[p][1] or "").split("/")}
    return mismos or cands


def enlazar_wikidata(wd, nombres, lat, nat, ids):
    """{player_id: jugador de Wikidata}, [pendientes]"""
    por_q = {j["q"]: j for j in wd}
    out, pend, usados = {}, [], {}
    a_mano = {}
    nombre_pid = {n: pid for pid, (n, _) in nombres.items()}
    for nombre, d in ids.items():
        q = d.get("wikidata")
        if not q:
            continue
        pid = nombre_pid.get(nombre)
        if pid is None:
            pend.append({"fuente": "ids", "nombre": nombre, "ref": q, "motivo": "no_existe"})
            continue
        a_mano[pid] = q
        if q != "-" and q in por_q:
            out[pid] = por_q[q]
    fijos = set(a_mano.values())
    for j in wd:
        if j["q"] in fijos:
            continue
        cn = set()
        for n in j.get("natives") or []:
            cn |= nat.get(clave_nativa(n), set())
        cl = set()
        for n in [j.get("en")] + list(j.get("alts") or []):
            if n and es_latino(n):
                cl |= lat.get(clave_latina(n), set())
        cands = (cn & cl) or cn or cl
        cands = {p for p in cands if p not in a_mano}
        if not cands:
            continue
        if len(cands) > 1:
            pend.append({"fuente": "wikidata", "nombre": j.get("en") or j["q"], "ref": j["q"], "motivo": "ambiguo",
                         "candidatos": "|".join(sorted(nombres[p][0] for p in cands))})
            continue
        pid = cands.pop()
        usados.setdefault(pid, []).append(j)
    for pid, js in usados.items():
        if len(js) == 1:
            out[pid] = js[0]
        else:                                          # dos fichas de Wikidata para el mismo jugador nuestro
            pend.append({"fuente": "wikidata", "nombre": nombres[pid][0], "ref": "|".join(x["q"] for x in js), "motivo": "repetido"})
    return out, pend


def enlazar_goratings(filas, nombres, lat, ids, wd_de):
    """{player_id: fila}, [pendientes]. wd_de: {player_id: jugador de Wikidata} (por si trae el id de goratings)."""
    por_id = {f["id"]: f for f in filas}
    out, pend, tomados = {}, [], set()
    nombre_pid = {n: pid for pid, (n, _) in nombres.items()}
    vetados = set()
    for nombre, d in ids.items():
        g = d.get("goratings")
        pid = nombre_pid.get(nombre)
        if not g or pid is None:
            continue
        vetados.add(pid)
        if g != "-" and g in por_id:
            out[pid] = por_id[g]
            tomados.add(g)
    for pid, j in wd_de.items():
        g = j.get("goratings")
        if pid not in vetados and pid not in out and g in por_id and g not in tomados:
            out[pid] = por_id[g]
            tomados.add(g)
    for f in filas:
        if f["id"] in tomados:
            continue
        cands = {p for p in lat.get(clave_latina(f["name"]), set()) if p not in vetados and p not in out}
        cands = _por_nacionalidad(cands, f.get("cc"), nombres)
        if len(cands) == 1:
            out[cands.pop()] = f
        else:
            pend.append({"fuente": "goratings", "nombre": f["name"], "ref": f["id"], "rank": f["rank"],
                         "motivo": "ambiguo" if cands else "sin_jugador",
                         "candidatos": "|".join(sorted(nombres[p][0] for p in cands)) or None})
    return out, pend


def aplicar(con, data_dir, warn=print):
    """Rehace ar_player_info, ar_player_ratings y ar_player_pending con lo bajado. Devuelve un resumen."""
    con.executescript(SCHEMA)
    for t in ("ar_player_info", "ar_player_ratings", "ar_player_pending", "ar_ratings"):
        con.execute(f"DELETE FROM {t}")
    listas = listas_goratings(data_dir)
    fecha_wd, ruta_wd = ultimo_wikidata(data_dir)
    if not listas and not ruta_wd:
        return {"listas": 0, "wikidata": 0}
    ids = leer_ids(warn)
    nombres, juegan, lat, nat = _indices(con)
    wd = leer_wikidata(ruta_wd)
    wd_de, pend = enlazar_wikidata(wd, nombres, lat, nat, ids)
    manual = {pid for pid, (n, _) in nombres.items() if n in ids}
    gr_de, ult = {}, None
    hist = {}
    for fecha, ruta in listas:                         # historia: cada lista, con el enlace de la última (los ids no cambian)
        with open(ruta, encoding="utf-8", errors="replace") as f:
            filas = parse_goratings(f.read())
        if not filas:
            warn(f"goratings: {os.path.basename(ruta)} sin filas: ¿ha cambiado la página?")
            continue
        hist[fecha] = filas
        ult = fecha
    if ult:
        gr_de, p2 = enlazar_goratings(hist[ult], nombres, lat, ids, wd_de)
        pend += p2
        pid_de_gid = {f["id"]: pid for pid, f in gr_de.items()}
        for fecha, filas in hist.items():
            for f in filas:
                pid = pid_de_gid.get(f["id"])
                con.execute("INSERT OR REPLACE INTO ar_ratings VALUES (?,?,?,?,?,?,?,?)",
                            (fecha, f["id"], f["rank"], f["name"], f["sex"], f["cc"], f["elo"], pid))
                if pid is not None:
                    con.execute("INSERT OR REPLACE INTO ar_player_ratings VALUES (?,?,?,?)", (pid, fecha, f["rank"], f["elo"]))
    enlaces = leer_enlaces(data_dir)
    fotos = leer_fotos_url(data_dir)
    # goratings guarda a quien ya no juega con su id de siempre: si no está en la última lista, el de su última aparición
    for pid in set(wd_de) | set(gr_de):
        j, g = wd_de.get(pid) or {}, gr_de.get(pid)
        wp = leer_wikipedia(data_dir, j["q"]) if j else None
        gid = g["id"] if g else j.get("goratings")
        con.execute("""INSERT INTO ar_player_info (player_id, wikidata, goratings, name_en, native, birth, death, birthplace, citizenship, sex,
                       wiki_title, wiki_url, bio, bio_date, rank, elo, rating_date, manual, links, photo_url) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (pid, j.get("q"), gid, j.get("en") or (g or {}).get("name"), "|".join(j.get("natives") or []) or None,
                     j.get("birth"), j.get("death"), j.get("birthplace"), j.get("citizenship"), j.get("sex") or (g or {}).get("sex"),
                     j.get("wiki"), (wp or {}).get("url") or (f"https://en.wikipedia.org/wiki/{j['wiki'].replace(' ', '_')}" if j.get("wiki") else None),
                     (wp or {}).get("extract"), (wp or {}).get("fetched"), g["rank"] if g else None, g["elo"] if g else None,
                     ult if g else None, int(pid in manual),
                     json.dumps(enlaces[gid][1]) if gid in enlaces and enlaces[gid][1] else None,
                     next((fotos[u][1] for u in (enlaces[gid][1] if gid in enlaces else []) if u in fotos and fotos[u][1]), None)))
    for p in pend:
        con.execute("INSERT INTO ar_player_pending VALUES (?,?,?,?,?,?,?)",
                    (p["fuente"], p["nombre"], p.get("ref"), p["motivo"], p.get("candidatos"), p.get("rank"),
                     juegan.get(next((pid for pid, (n, _) in nombres.items() if n == p["nombre"]), None))))
    res = {"listas": len(hist), "wikidata": len(wd), "con_wikidata": len(wd_de), "con_goratings": len(gr_de),
           "pendientes": len(pend), "ultima_lista": ult, "fecha_wikidata": fecha_wd}
    print(f"  fichas de jugadores: {res['con_wikidata']} con Wikidata (de {len(wd)}), {res['con_goratings']} con goratings "
          f"(lista {ult or '—'}, {len(hist)} semanas), {len(pend)} sin enlazar")
    return res


def a_enlazar_wikipedia(con, data_dir, min_partidas=10):
    """[(q, título)] de los jugadores enlazados con artículo en inglés y al menos min_partidas: los que jugadores_bajar
    debe tener en wikipedia/."""
    fecha, ruta = ultimo_wikidata(data_dir)
    wd = leer_wikidata(ruta)
    if not wd:
        return []
    nombres, juegan, lat, nat = _indices(con)
    wd_de, _ = enlazar_wikidata(wd, nombres, lat, nat, leer_ids(lambda *a: None))
    out = [(j["q"], j["wiki"], juegan.get(pid, 0)) for pid, j in wd_de.items() if j.get("wiki") and juegan.get(pid, 0) >= min_partidas]
    return [(q, t) for q, t, _ in sorted(out, key=lambda x: -x[2])]
