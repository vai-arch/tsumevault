#!/usr/bin/env python3
"""AR1 (WORKPLAN_ARCHIVO.md): construye kifumaster/data/archive.db y las listas games.txt a partir de
lo que kifu_crawl.py dejó en kifumaster/data/raw/. No usa la red: se puede repetir cuando se quiera.

    python kifumaster/kifu_build.py

Estructura: torneo → edición → sección (evento: "8th Kisei Title Match", "8th Kisei"…) → fase
("" = tabla principal, "Preliminary B"…) → partida. Las fases salen del campo t de cada sección de
seo/ts: [[fase, nº de partidas], …]; esas partidas son bloques consecutivos al FINAL de la lista de la
sección, en ese orden, y las primeras son la tabla principal (comprobado con el Meijin 52: 30+16+39).

Carpeta por edición (decidido por Victor el 26-nov): data/lists/<torneo>/<edición>/ contiene games.txt
(un id por línea, en el orden de la página), games_pendientes.txt (los ids cuyo SGF aún no está) y los
propios SGF, guardados a mano como <id>.sgf en esa misma carpeta. Si un SGF aparece en otra carpeta (la
partida cambió de edición, o está en el antiguo archive/sgf/<xx>/), kifu_build lo mueve a la suya y avisa. Las partidas de eventos que kifumaster no organiza en torneos (~37 %) se agrupan en "otros eventos"
(kind='otros', slug otros-…) por la regla de otros_family: el número o año del principio es la edición.
"""
import collections, csv, datetime, hashlib, io, json, os, re, shutil, sqlite3, sys

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.environ.get("KIFU_DATA", os.path.join(HERE, "data"))
RAW = os.path.join(DATA, "raw")
REPO = os.environ.get("KIFU_REPO", os.path.dirname(HERE))      # raíz del repo: allí estaba el antiguo archive/sgf/
DB = os.path.join(DATA, "archive.db")
LISTS = os.path.join(DATA, "lists")
# SGF de partidas que ya no están en el catálogo (sobre todo copias de GtE de una partida que ahora es una sola): se apartan
# aquí, con la misma estructura, y vuelven solos a lists/ en la pasada siguiente, por si la partida reaparece. No se borra nada
SOBRANTES = os.path.join(DATA, "sgf_sobrantes")
SCHEMA_VERSION = 10

SCHEMA = """
CREATE TABLE ar_meta (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE ar_events (                                            -- calendario de GtE de los torneos seguidos (catalogo.py)
  date TEXT NOT NULL,                                               -- AAAA-MM-DD
  until TEXT,                                                       -- último día, si dura más de uno («until …»)
  tournament_slug TEXT NOT NULL,
  edition_id INTEGER,                                               -- la del archivo, si ya existe
  gte_edition TEXT,                                                 -- número de edición en GtE (del enlace)
  name TEXT NOT NULL,                                               -- «Kisei title match 1», como lo da GtE
  link TEXT                                                         -- /news/<país>/<torneo>/<edición>/
);
CREATE INDEX ar_events_date ON ar_events(date);
CREATE TABLE ar_tournaments (
  slug TEXT PRIMARY KEY, name TEXT NOT NULL, name_local TEXT, lang TEXT, years TEXT,
  game_count INTEGER NOT NULL DEFAULT 0, history TEXT,             -- JSON: lista de párrafos
  kind TEXT NOT NULL DEFAULT 'kifumaster',                         -- 'kifumaster' | 'otros' (ocultos) | 'promocionado' (de otros, ver promocionados.txt)
  country TEXT,                                                     -- japan | korea | china | taiwan | international | other (idioma + paises.txt)
  seguido INTEGER NOT NULL DEFAULT 0,                               -- 1 = torneo seguido (kifubara_torneos.txt, «; seguido»)
  en_curso INTEGER,                                                 -- id de la edición en curso (la de GtE o una más nueva que ya se juega)
  gte_en_curso INTEGER, gte_cerrada INTEGER,                        -- la edición en curso según GtE y si ya tiene campeón (1) o no (0)
  gte_campeon TEXT, gte_campeon_id INTEGER, gte_edicion_campeon TEXT  -- campeón vigente según GtE (solo para comprobar)
);
CREATE TABLE ar_editions (
  id INTEGER PRIMARY KEY, tournament_slug TEXT NOT NULL REFERENCES ar_tournaments(slug),
  slug TEXT NOT NULL, label TEXT, game_count INTEGER, player_count INTEGER,
  date_from TEXT, date_to TEXT, ord INTEGER NOT NULL,              -- ord: orden de kifumaster (la más reciente primero)
  UNIQUE (tournament_slug, slug)
);
CREATE TABLE ar_sections (
  id INTEGER PRIMARY KEY, edition_id INTEGER NOT NULL REFERENCES ar_editions(id),
  event_name TEXT NOT NULL, ord INTEGER NOT NULL,
  phases TEXT,                                                      -- JSON tal cual: [["Preliminary B",16],…] o NULL
  tipo TEXT                                                         -- titulo | cuadro | liga | equipos | eliminatoria | kifubara (catalogo.py); NULL = de kifumaster
);
CREATE TABLE ar_players (id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE, nationality TEXT);
CREATE TABLE ar_player_aliases (
  alias TEXT NOT NULL, player_id INTEGER NOT NULL REFERENCES ar_players(id), script TEXT,
  PRIMARY KEY (alias, player_id)
);
CREATE TABLE ar_event_aliases (alias TEXT NOT NULL, canonical TEXT NOT NULL, PRIMARY KEY (alias, canonical));
CREATE TABLE ar_rank_aliases (variant TEXT PRIMARY KEY, canonical TEXT NOT NULL);
CREATE TABLE ar_games (
  id TEXT PRIMARY KEY,                                              -- 32 hex de kifumaster
  event_name TEXT, date TEXT,
  black_id INTEGER REFERENCES ar_players(id), white_id INTEGER REFERENCES ar_players(id),
  result TEXT,                                                      -- corto (B+R), de seo/ts
  result_text TEXT,                                                 -- largo, de seo/g
  edition_id INTEGER REFERENCES ar_editions(id),
  section_id INTEGER REFERENCES ar_sections(id),
  phase TEXT,                                                       -- '' = tabla principal; NULL = sin sección
  ord INTEGER,                                                      -- posición dentro de la sección
  has_sgf INTEGER NOT NULL DEFAULT 0,
  sgf_path TEXT,                                                    -- <torneo>/<edición>/<id>.sgf (relativo a lists/ y al sgf/ del servidor); NULL si está oculta
  visible INTEGER NOT NULL DEFAULT 1,                               -- 0 = de un torneo 'otros' o duplicada (duplicados.txt): no se muestra
  first_seen TEXT NOT NULL,                                         -- se conserva entre reconstrucciones
  sgf_since TEXT,                                                   -- cuándo llegó su SGF (vista «New»); NULL = sin SGF o desde antes de saberlo
  nivel TEXT,                                                       -- titulo | principal | preliminar final | preliminar (catalogo.py)
  fuente TEXT,                                                      -- de dónde sale la partida: kifumaster | gte | kifubara
  kifubara TEXT,                                                    -- uuid de kifubara, si la tiene
  gte TEXT,                                                         -- id del kifu en Go to Everyone, si lo tiene
  ronda TEXT                                                        -- ronda según GtE o kifubara («Semifinals», «3rd round»…)
);
CREATE INDEX ix_g_edition ON ar_games(edition_id, section_id, ord);
CREATE INDEX ix_g_black ON ar_games(black_id, date);
CREATE INDEX ix_g_white ON ar_games(white_id, date);
CREATE INDEX ix_g_date ON ar_games(date, id);
CREATE INDEX ix_g_visible ON ar_games(visible, date, id);
CREATE INDEX ix_alias ON ar_player_aliases(alias);
"""


# "2nd Lanke Cup" → ("Lanke Cup", "2"); "2016 National League" → ("National League", "2016");
# "2017-2018 Pro-Ama League" → ("Pro-Ama League", "2017-2018"); sin número → (evento, ""); sin evento → ("Sin evento", año)
_ORD = re.compile(r"^(\d{1,3})(?:st|nd|rd|th)\s+(\S.*)$")
_YEAR = re.compile(r"^((?:1[89]|20)\d\d(?:[-–/](?:\d\d){1,2})?)\s+(\S.*)$")


def otros_family(event, date):
    """(torneo, edición, número para ordenar las ediciones) de un evento que kifumaster no organiza."""
    ev = (event or "").strip()
    if not ev:
        y = (date or "")[:4]
        return "Sin evento", y if y.isdigit() else "", int(y) if y.isdigit() else None
    m = _ORD.match(ev)
    if m:
        return m.group(2), m.group(1), int(m.group(1))
    m = _YEAR.match(ev)
    if m:
        return m.group(2), m.group(1), int(m.group(1)[:4])
    return ev, "", None


PROMO = os.environ.get("KIFU_PROMO", os.path.join(HERE, "promocionados.txt"))
COUNTRIES_FILE = os.environ.get("KIFU_PAISES", os.path.join(HERE, "paises.txt"))
DUPS_FILE = os.environ.get("KIFU_DUPS", os.path.join(HERE, "duplicados.txt"))
CORR_FILE = os.environ.get("KIFU_CORR", os.path.join(HERE, "correcciones.txt"))
NIVELES = ("titulo", "principal", "preliminar final", "preliminar")
COUNTRIES = ("japan", "korea", "china", "taiwan", "international", "other")
LANG_COUNTRY = {"ja": "japan", "ko": "korea", "zh-Hans": "china", "zh-Hant": "taiwan"}


def read_countries(warn):
    """paises.txt: "<torneo> <país>" por línea (# comenta). Solo las excepciones al idioma."""
    out = {}
    if not os.path.exists(COUNTRIES_FILE):
        return out
    with open(COUNTRIES_FILE, encoding="utf-8-sig") as f:
        for n, line in enumerate(f, 1):
            line = line.split("#", 1)[0].strip()
            if not line:
                continue
            parts = line.split()
            if len(parts) != 2 or parts[1] not in COUNTRIES:
                warn(f"paises.txt línea {n}: se espera '<torneo> <{'|'.join(COUNTRIES)}>'; se ignora"); continue
            out[parts[0]] = parts[1]
    return out


def read_duplicates(warn):
    """duplicados.txt: "<id que sobra> = <id que se queda>" por línea (# comenta). Ver el propio fichero."""
    out = {}
    if os.path.exists(DUPS_FILE):
        for n, line in enumerate(open(DUPS_FILE, encoding="utf-8-sig"), 1):
            line = line.split("#", 1)[0].strip()
            if not line:
                continue
            a, _, b = (x.strip().lower() for x in line.partition("="))
            if not (re.fullmatch(r"[0-9a-z]{32}", a) and re.fullmatch(r"[0-9a-z]{32}", b)) or a == b:
                warn(f"duplicados.txt línea {n}: se espera '<id> = <id>' (dos ids distintos de 32 hex); se ignora"); continue
            out[a] = b
    return out


def read_corrections(warn):
    """correcciones.txt: una corrección por línea (# comenta). Ver el propio fichero. Devuelve {id: [(op, valor)]}.
        <id> ocultar                  no se ve (como un duplicado)
        <id> -> <torneo>/<edición>    a otra edición (carpetas de lists); sección del mismo evento o la primera
        <id> negras <nombre>          otro jugador (homónimos, nombres mal escritos)
        <id> blancas <nombre>
        <id> nivel <titulo|principal|preliminar final|preliminar>"""
    out = {}
    if not os.path.exists(CORR_FILE):
        return out
    for n, line in enumerate(open(CORR_FILE, encoding="utf-8-sig"), 1):
        line = line.split("#", 1)[0].strip()
        if not line:
            continue
        m = re.fullmatch(r"([0-9a-z]{32})\s+(ocultar|->|negras|blancas|nivel)\s*(.*)", line, re.I)
        if not m:
            warn(f"correcciones.txt línea {n}: no la entiendo; se ignora"); continue
        gid, op, val = m.group(1).lower(), m.group(2).lower(), m.group(3).strip()
        if (op == "->" and not re.fullmatch(r"[^/\s]+/[^/\s]+", val)) or (op in ("negras", "blancas") and not val) \
                or (op == "nivel" and val not in NIVELES) or (op == "ocultar" and val):
            warn(f"correcciones.txt línea {n}: valor no válido para «{op}»; se ignora"); continue
        out.setdefault(gid, []).append((op, val))
    return out


def read_promotions(warn):
    """promocionados.txt: "<torneo-otros>[>=AAAA-MM-DD|<AAAA-MM-DD][[n-m]] [carpeta-nueva] [nombre]" por línea;
    # comenta. Sin carpeta nueva, se le quita el "otros-" del principio. Varias líneas con la misma carpeta nueva
    unen esos torneos en uno (ediciones por número; una sección por trozo). La condición de fecha y la de ediciones
    ([n-m], números de edición) parten un torneo: solo esas partidas van a la carpeta nueva; el resto se queda donde
    estaba. Devuelve una lista de reglas (torneo, operador, fecha, ediciones, carpeta, nombre), en el orden del fichero."""
    out = []
    if not os.path.exists(PROMO):
        return out
    with open(PROMO, encoding="utf-8-sig") as f:
        for n, line in enumerate(f, 1):
            line = line.split("#", 1)[0].strip()
            if not line:
                continue
            parts = line.split(None, 2)
            m = re.match(r"^([\w-]+?)(?:(>=|<)(\d{4}-\d{2}-\d{2}))?(?:\[(\d+)-(\d+)\])?$", parts[0], re.UNICODE)
            if not m:
                warn(f"promocionados.txt línea {n}: {parts[0]!r} no es '<torneo>', '<torneo>>=AAAA-MM-DD' ni '<torneo>[n-m]'; se ignora la línea"); continue
            old, op, date = m.group(1), m.group(2), m.group(3)
            eds = (int(m.group(4)), int(m.group(5))) if m.group(4) else None
            new = parts[1] if len(parts) > 1 else (old[6:] if old.startswith("otros-") else old)
            if not re.match(r"^[\w-]+$", new, re.UNICODE):
                warn(f"promocionados.txt línea {n}: carpeta {new!r} no válida (solo letras, números y -); se ignora la línea"); continue
            out.append((old, op, date, eds, new, parts[2].strip() if len(parts) > 2 else None))
    return out


def slugify(name):
    s = re.sub(r"[^\w]+", "-", name.lower(), flags=re.UNICODE).strip("-_")
    return s[:60] or hashlib.sha1(name.encode("utf-8")).hexdigest()[:10]


_IDRE = re.compile(r"^[0-9a-f]{32}$")


def edition_dir(tslug, eslug):
    return f"{tslug}/{eslug}"


def find_sgf():
    """id → [rutas] de todos los SGF que hay: en lists/<torneo>/<edición>/ y en el antiguo archive/sgf/<xx>/."""
    found, seen = {}, set()
    for root in (LISTS, os.path.join(REPO, "archive", "sgf")):
        # en el servidor lists ES archive/sgf (enlace): la misma carpeta no se recorre dos veces
        if not os.path.isdir(root) or os.path.realpath(root) in seen:
            continue
        seen.add(os.path.realpath(root))
        for d, _, files in os.walk(root):
            for n in files:
                if n.lower().endswith(".sgf") and _IDRE.match(n[:-4].lower()):
                    found.setdefault(n[:-4].lower(), []).append(os.path.join(d, n))
    return found


def load_family(fam, warn):
    """Une los 256 ficheros seo/<fam>/xx.json. Los que no existan (404) se saltan."""
    out, n = {}, 0
    d = os.path.join(RAW, "seo", fam)
    for i in range(256):
        p = os.path.join(d, f"{i:02x}.json")
        if not os.path.exists(p):
            continue
        n += 1
        with open(p, encoding="utf-8") as f:
            part = json.load(f)
        for k, v in part.items():
            if k in out and out[k] != v:
                warn(f"seo/{fam}: clave {k!r} repetida en dos repartos con valores distintos; me quedo con la primera")
                continue
            out[k] = v
    return out, n


def read_csv(name):
    p = os.path.join(RAW, "database", name)
    if not os.path.exists(p):
        return []
    with open(p, encoding="utf-8-sig", newline="") as f:
        return list(csv.reader(io.StringIO(f.read())))


def read_sgf_ledgers():
    """id → cuándo se bajó o copió su SGF, de los registros de cada fuente (kifubara, GtE, PlayGo, GoGoD, Brouwer).
    Si hay varios, el primero."""
    out = {}
    def put(gid, when):
        gid = (gid or "").strip().lower()
        if len(gid) == 32 and when and (gid not in out or when < out[gid]):
            out[gid] = when
    for rel in (os.path.join("kifubara", "descargas.tsv"), os.path.join("gte", "descargas.tsv"), os.path.join("playgo", "descargas.tsv")):
        p = os.path.join(DATA, rel)
        if os.path.exists(p):
            for line in open(p, encoding="utf-8", errors="replace"):
                f = line.rstrip("\n").split("\t")
                if len(f) >= 4 and f[3] == "ok" and re.match(r"\d{4}-\d{2}-\d{2}", f[0]):
                    put(f[1], f[0][:19])
    for name in ("gogod_origen.txt", "aeb_origen.txt"):
        p = os.path.join(DATA, name)
        if os.path.exists(p):
            for line in open(p, encoding="utf-8", errors="replace"):
                f = line.rstrip("\n").split("\t")
                m = re.match(r"(\d{4}-\d{2}-\d{2})[_T ]?(\d{2}):?(\d{2}):?(\d{2})?", f[2]) if len(f) >= 3 else None
                if m:
                    put(f[0], f"{m.group(1)}T{m.group(2)}:{m.group(3)}:{m.group(4) or '00'}")
    return out


def main():
    os.makedirs(os.path.join(DATA, "logs"), exist_ok=True)
    warnings = []
    warn = warnings.append
    g, ng = load_family("g", warn)
    te, nte = load_family("te", warn)
    t, nt = load_family("t", warn)
    ts, nts = load_family("ts", warn)
    if not g:
        print("No hay índice (seo/g) en data/raw/: ejecuta antes kifu_crawl.py.")
        return 1
    print(f"Leído: seo/g {ng} ficheros ({len(g)} partidas), seo/te {nte} ({len(te)} eventos), "
          f"seo/t {nt} ({len(t)} torneos), seo/ts {nts} ({len(ts)} ediciones)")

    # first_seen y sgf_since de la base anterior, para no perderlos al reconstruir
    first_seen, old_has, old_since = {}, None, {}
    if os.path.exists(DB):
        old = None
        try:   # ojo: usar connect() como gestor de contexto NO cierra la conexión, y en Windows un fichero abierto no se puede sustituir
            old = sqlite3.connect(DB)
            first_seen = dict(old.execute("SELECT id, first_seen FROM ar_games"))
            old_has = dict(old.execute("SELECT id, has_sgf FROM ar_games"))
            try:
                old_since = {k: v for k, v in old.execute("SELECT id, sgf_since FROM ar_games WHERE sgf_since IS NOT NULL")}
            except sqlite3.Error:
                pass                                   # base de antes de sgf_since (esquema 8)
        except sqlite3.Error:
            pass
        finally:
            if old is not None:
                old.close()
    now = datetime.datetime.now().astimezone().isoformat(timespec="seconds")
    ledger_since = read_sgf_ledgers()

    def sgf_since(gid, has):
        """Cuándo llegó el SGF: lo que ya se sabía; si no, la fecha de su descarga en los registros; si no, ahora si
        antes no lo tenía (acaba de llegar); si ya lo tenía antes de que se guardara esto, no se sabe (NULL)."""
        if not has:
            return None
        if old_since.get(gid):
            return old_since[gid]
        if ledger_since.get(gid):
            return ledger_since[gid]
        if old_has is not None and not old_has.get(gid):
            return now
        return None

    tmp = DB + ".tmp"
    if os.path.exists(tmp):
        os.remove(tmp)
    con = sqlite3.connect(tmp)
    con.executescript(SCHEMA)
    con.execute("INSERT INTO ar_meta VALUES ('schema_version', ?), ('built_at', ?)", (str(SCHEMA_VERSION), now))

    # ── alias (CSV) ──
    nat = {}
    alias_rows = read_csv("aliases.csv")[1:]
    for r in alias_rows:
        if len(r) >= 4 and r[3] not in ("", "0", "?") and r[0] not in nat:
            nat[r[0]] = r[3]
    for r in read_csv("aliasesevent.csv")[1:]:
        if len(r) >= 3 and r[0] and r[2]:
            con.execute("INSERT OR IGNORE INTO ar_event_aliases VALUES (?,?)", (r[2], r[0]))
    for r in read_csv("aliasesrank.csv")[1:]:
        if len(r) >= 2 and r[0] and r[1]:
            con.execute("INSERT OR IGNORE INTO ar_rank_aliases VALUES (?,?)", (r[0], r[1]))

    players = {}
    def pid(name):
        if not name:
            return None
        if name not in players:
            cur = con.execute("INSERT INTO ar_players (name, nationality) VALUES (?,?)", (name, nat.get(name)))
            players[name] = cur.lastrowid
        return players[name]

    # ── torneos y ediciones (seo/t) ──
    ed_id = {}
    sec_by_ev = {}                                         # (edición, evento) → primera sección con ese nombre
    for slug in sorted(t):
        v = t[slug]
        con.execute("INSERT INTO ar_tournaments (slug, name, name_local, lang, years, game_count, history, kind, country) VALUES (?,?,?,?,?,?,?,'kifumaster',NULL)",
                    (slug, v.get("n") or slug, v.get("l"), v.get("ll"), v.get("y"), v.get("g") or 0,
                     json.dumps(v.get("t") or [], ensure_ascii=False)))
        for o, s in enumerate(v.get("s") or []):
            cur = con.execute("INSERT INTO ar_editions (tournament_slug, slug, label, game_count, player_count, date_from, date_to, ord) "
                              "VALUES (?,?,?,?,?,?,?,?)", (slug, str(s.get("u")), s.get("k"), s.get("n"), s.get("p"), s.get("a"), s.get("z"), o))
            ed_id[f"{slug}/{s.get('u')}"] = cur.lastrowid

    # ── partidas: primero el índice completo (seo/g) ──
    games = {}
    for gid, v in g.items():
        games[gid] = {"event_name": v.get("e"), "date": v.get("d"), "b": v.get("b"), "w": v.get("w"),
                      "result": None, "result_text": v.get("r"), "edition_id": None, "section_id": None, "phase": None, "ord": None}

    # ── secciones y fases (seo/ts) ──
    for key in sorted(ts):
        e = ed_id.get(key)
        if e is None:
            slug = key.split("/")[0]
            if slug not in t:
                warn(f"seo/ts {key}: el torneo {slug!r} no está en seo/t; se crea sin datos")
                con.execute("INSERT OR IGNORE INTO ar_tournaments (slug, name) VALUES (?,?)", (slug, slug))
            cur = con.execute("INSERT INTO ar_editions (tournament_slug, slug, label, ord) VALUES (?,?,?,?)",
                              (slug, key.split("/", 1)[1], key.split("/", 1)[1], 9999))
            e = ed_id[key] = cur.lastrowid
            warn(f"seo/ts {key}: edición que no figura en la lista del torneo; añadida al final")
        for so, sec in enumerate(ts[key].get("c") or []):
            rows = sec.get("g") or []
            phases = sec.get("t")
            cur = con.execute("INSERT INTO ar_sections (edition_id, event_name, ord, phases) VALUES (?,?,?,?)",
                              (e, sec.get("a") or "", so, json.dumps(phases, ensure_ascii=False) if phases else None))
            sid = cur.lastrowid
            sec_by_ev.setdefault((e, sec.get("a") or ""), sid)
            # fase de cada posición: bloques al final, en el orden de t; el resto, tabla principal ("")
            labels = [""] * len(rows)
            if phases:
                total = sum(int(n) for _, n in phases)
                if total > len(rows):
                    warn(f"seo/ts {key} «{sec.get('a')}»: las fases suman {total} pero hay {len(rows)} partidas; sin fases")
                else:
                    pos = len(rows) - total
                    for name, n in phases:
                        for k in range(pos, pos + int(n)):
                            labels[k] = name
                        pos += int(n)
            for o, r in enumerate(rows):
                gid, b, w, d, res = (list(r) + [None] * 5)[:5]
                gm = games.get(gid)
                if gm is None:
                    gm = games[gid] = {"event_name": sec.get("a"), "date": d, "b": b, "w": w, "result_text": None}
                elif gm.get("section_id") is not None:
                    warn(f"partida {gid} en dos secciones ({key}); me quedo con la primera")
                    continue
                gm.update(result=res, edition_id=e, section_id=sid, phase=labels[o], ord=o)
                # manda la edición (es lo que pinta la página); el índice solo rellena lo que falte
                gm.update({k: val for k, val in (("b", b), ("w", w), ("date", d)) if val})
                if not gm.get("event_name"):
                    gm["event_name"] = sec.get("a")

    # partidas del índice que no están en ninguna sección: edición por el mapa evento → edición (seo/te) y, en ella,
    # la sección del mismo evento (o una nueva con su nombre), al final: una partida visible siempre tiene sección
    extra_ord = collections.Counter()
    for gid, gm in games.items():
        if gm.get("edition_id") is None and gm.get("event_name") in te:
            gm["edition_id"] = ed_id.get(te[gm["event_name"]])
            e = gm["edition_id"]
            if e is None or gm.get("section_id") is not None:
                continue
            ev = gm.get("event_name") or ""
            if (e, ev) not in sec_by_ev:
                o = con.execute("SELECT COALESCE(MAX(ord), -1) + 1 FROM ar_sections WHERE edition_id = ?", (e,)).fetchone()[0]
                sec_by_ev[(e, ev)] = con.execute("INSERT INTO ar_sections (edition_id, event_name, ord) VALUES (?,?,?)", (e, ev, o)).lastrowid
            sid = sec_by_ev[(e, ev)]
            if sid not in extra_ord:
                extra_ord[sid] = 1000
            extra_ord[sid] += 1
            gm.update(section_id=sid, phase="", ord=extra_ord[sid])

    # el resto (eventos que kifumaster no organiza en torneos): "otros eventos", agrupados por nombre
    otros = {}
    for gid, gm in games.items():
        if gm.get("edition_id") is None:
            fam, ed, num = otros_family(gm.get("event_name"), gm.get("date"))
            otros.setdefault(fam, {}).setdefault(ed, []).append(gid)
            gm["_otros"] = (fam, ed, num)
    used = set(r[0] for r in con.execute("SELECT slug FROM ar_tournaments"))
    # primero los slugs "otros-…" de todos (estables), y luego las promociones, que pueden renombrar
    fam_slug = {}
    for fam in sorted(otros):
        base = "otros-" + slugify(fam)
        slug, k = base, 2
        while slug in used:
            slug, k = f"{base}-{k}", k + 1
        used.add(slug)
        fam_slug[fam] = slug
    promo = read_promotions(warn)
    by_slug = {v: f for f, v in fam_slug.items()}
    rules = {}                                     # slug otros → [(op, fecha, ediciones, carpeta, nombre)]
    for old, op, date, eds_rng, new, name in promo:
        if old not in by_slug:
            warn(f"promocionados.txt: {old!r} no es ningún torneo de otros eventos; se ignora"); continue
        rules.setdefault(old, []).append((op, date, eds_rng, new, name))
    targets = {}                                   # carpeta → (nombre, kind)
    for old, rs in rules.items():
        for k_, (op, date, eds_rng, new, name) in enumerate(list(rs)):
            if new != old and new in used and new not in targets:
                warn(f"promocionados.txt: {old!r} → {new!r} choca con un torneo que ya existe; se promociona sin cambiar el nombre de carpeta")
                rs[k_] = (op, date, eds_rng, old, name)
                new = old
            if new not in targets or (name and not targets[new][0]):
                targets[new] = (name, "promocionado")
    # cada partida de «otros» va a su torneo: el de su regla (la primera que la cumpla) o el suyo
    groups = {}                                    # carpeta → {"name", "kind", "eds": {edición: {familia: [ids]}}}
    for fam in sorted(otros):
        slug0 = fam_slug[fam]
        for ed, ids in otros[fam].items():
            for gid in ids:
                d = games[gid].get("date") or ""
                tgt = None
                num = games[gid]["_otros"][2]
                for op, date, eds_rng, new, name in rules.get(slug0, []):
                    ok_d = op is None or (d and ((op == ">=" and d >= date) or (op == "<" and d < date)))
                    ok_e = eds_rng is None or (num is not None and eds_rng[0] <= num <= eds_rng[1])
                    if ok_d and ok_e:
                        tgt = new
                        break
                if tgt is None:
                    tgt = slug0
                    grp = groups.setdefault(tgt, {"name": fam, "kind": "otros", "eds": {}})
                else:
                    tname = targets[tgt][0]
                    grp = groups.setdefault(tgt, {"name": tname or fam, "kind": "promocionado", "eds": {}})
                grp["eds"].setdefault(ed, {}).setdefault(fam, []).append(gid)
    for tgt in groups:
        used.add(tgt)
    for tslug in sorted(groups):
        grp = groups[tslug]
        eds = grp["eds"]
        all_ids = [x for e in eds.values() for ids in e.values() for x in ids]
        dates = [games[x].get("date") for x in all_ids if games[x].get("date")]
        years = f"{min(dates)[:4]}-{max(dates)[:4]}" if dates else None
        con.execute("INSERT INTO ar_tournaments (slug, name, years, game_count, kind) VALUES (?,?,?,?,?)",
                    (tslug, grp["name"], years, len(all_ids), grp["kind"]))

        def num(ed):
            any_id = next(iter(next(iter(eds[ed].values()))))
            return games[any_id]["_otros"][2]
        # ediciones: la más reciente primero (como kifumaster); la edición sin número, al final
        order = sorted(eds, key=lambda e: (-num(e) if num(e) is not None else float("inf"), e))
        for o, ed in enumerate(order):
            ids_all = [x for ids in eds[ed].values() for x in ids]
            ds = [games[x].get("date") for x in ids_all if games[x].get("date")]
            cur = con.execute("INSERT INTO ar_editions (tournament_slug, slug, label, game_count, date_from, date_to, ord) VALUES (?,?,?,?,?,?,?)",
                              (tslug, ed or "unica", ed or None, len(ids_all), min(ds) if ds else None, max(ds) if ds else None, o))
            e = cur.lastrowid
            # una sección por trozo: primero la del título (como en las páginas de los títulos), luego por nombre
            fams = sorted(eds[ed], key=lambda f: (0 if "title match" in f.lower() else 1, f))
            for so, fam in enumerate(fams):
                ids = sorted(eds[ed][fam], key=lambda x: (games[x].get("date") or "", x), reverse=True)
                ev = games[ids[0]].get("event_name")
                sid = con.execute("INSERT INTO ar_sections (edition_id, event_name, ord) VALUES (?,?,?)", (e, ev or "", so)).lastrowid
                for k2, x in enumerate(ids):
                    games[x].update(edition_id=e, section_id=sid, phase="", ord=k2)

    # correcciones.txt (antes de colocar los SGF: una partida movida de edición se lleva su SGF a la nueva carpeta)
    corr = read_corrections(warn)
    import arreglos                                          # y los del botón Fix de la página (archive/arreglos.json)
    for gid, ops in arreglos.correcciones().items():
        corr.setdefault(gid, []).extend(ops)
    sin_sgf = {g for g, ops in corr.items() if any(o == "sin_sgf" for o, _ in ops)}
    hidden_corr, emptied = set(), set()
    for gid, ops in corr.items():
        gm = games.get(gid)
        if gm is None:
            continue                                          # puede ser una partida del catálogo v2: catalogo.py
        for op, val in ops:
            if op == "ocultar":
                hidden_corr.add(gid)
            elif op in ("negras", "blancas"):
                gm["b" if op == "negras" else "w"] = val
            elif op == "->":
                t_slug, e_slug = val.split("/", 1)
                row = con.execute("SELECT id FROM ar_editions WHERE tournament_slug = ? AND slug = ?", (t_slug, e_slug)).fetchone()
                if not row:
                    warn(f"correcciones.txt: {gid} -> {val}: esa edición no existe; no se mueve"); continue
                ev = gm.get("event_name") or ""
                is_tm = "title match" in ev.lower()           # una de la serie por el título va a la sección del título; las demás, no
                sec = con.execute("""SELECT id FROM ar_sections WHERE edition_id = ?
                                     ORDER BY (event_name = ?) DESC, ((instr(lower(event_name), 'title match') > 0) = ?) DESC, ord LIMIT 1""",
                                  (row[0], ev, int(is_tm))).fetchone()
                if not sec:
                    warn(f"correcciones.txt: {gid} -> {val}: la edición no tiene secciones; no se mueve"); continue
                emptied.add(gm.get("edition_id"))
                gm.update(edition_id=row[0], section_id=sec[0], phase="", ord=9000)

    # SGF: cada uno en la carpeta de su edición; los que estén en otro sitio se mueven
    # solo los torneos visibles tienen carpeta; los SGF de los ocultos se dejan donde estén
    ed_dir = {r[0]: edition_dir(r[1], r[2]) for r in con.execute(
        "SELECT e.id, e.tournament_slug, e.slug FROM ar_editions e JOIN ar_tournaments t ON t.slug = e.tournament_slug WHERE t.kind <> 'otros'")}
    hidden_ed = {r[0] for r in con.execute(
        "SELECT e.id FROM ar_editions e JOIN ar_tournaments t ON t.slug = e.tournament_slug WHERE t.kind = 'otros'")}
    for d, _, files in os.walk(SOBRANTES):                 # lo apartado vuelve a su sitio; al final se aparta otra vez lo que siga sobrando
        for n in files:
            src = os.path.join(d, n)
            dst = os.path.join(LISTS, os.path.relpath(src, SOBRANTES))
            if not os.path.exists(dst):
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                shutil.move(src, dst)
    found = find_sgf()
    n_sgf, moved = 0, []
    dups = read_duplicates(warn)
    for a, b in dups.items():
        if a not in games:
            warn(f"duplicados.txt: {a} no está en el catálogo; se ignora")
        elif b not in games:
            warn(f"duplicados.txt: {a} = {b}, pero {b} no está en el catálogo; {a} se oculta igualmente")
        elif b in dups:
            warn(f"duplicados.txt: {b} (la que se queda para {a}) también está marcada como duplicada")
    for gid, gm in games.items():
        rel = f"{ed_dir[gm['edition_id']]}/{gid}.sgf" if gm.get("edition_id") in ed_dir else None
        has = False
        if rel:
            want = os.path.join(LISTS, *rel.split("/"))
            here = [p for p in found.get(gid, []) if os.path.normcase(os.path.abspath(p)) != os.path.normcase(os.path.abspath(want))]
            if os.path.exists(want):
                has = True
                for p in here:
                    warn(f"SGF repetido de {gid}: se queda {rel}; sobra {p} (no lo borro)")
            elif here:
                os.makedirs(os.path.dirname(want), exist_ok=True)
                os.replace(here[0], want)
                moved.append((here[0], rel)); has = True
                for p in here[1:]:
                    warn(f"SGF repetido de {gid}: movido {here[0]} → {rel}; sobra {p} (no lo borro)")
        elif gm.get("edition_id") in hidden_ed and found.get(gid):
            has = True                                 # oculta: el SGF cuenta, pero no se mueve
        n_sgf += has
        con.execute("INSERT INTO ar_games (id, event_name, date, black_id, white_id, result, result_text, edition_id, section_id, "
                    "phase, ord, has_sgf, sgf_path, visible, first_seen, sgf_since) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (gid, gm.get("event_name"), gm.get("date"), pid(gm.get("b")), pid(gm.get("w")), gm.get("result"),
                     gm.get("result_text"), gm.get("edition_id"), gm.get("section_id"), gm.get("phase"), gm.get("ord"),
                     int(has), rel, int(gm.get("edition_id") not in hidden_ed and gid not in dups and gid not in hidden_corr),
                     first_seen.get(gid, now), sgf_since(gid, has)))
    for src, rel in moved:
        print(f"  movido: {src} → lists/{rel}")
    # ediciones que se quedan sin partidas porque correcciones.txt se las llevó todas (la «38th» de una sola partida
    # mal puesta): fuera, con sus secciones, para que no salgan vacías en la página ni en la auditoría
    for e in emptied - {None}:
        if not con.execute("SELECT 1 FROM ar_games WHERE edition_id = ? LIMIT 1", (e,)).fetchone():
            con.execute("DELETE FROM ar_sections WHERE edition_id = ?", (e,))
            con.execute("DELETE FROM ar_editions WHERE id = ?", (e,))

    # alias de los jugadores que aparecen en alguna partida
    for r in alias_rows:
        if len(r) >= 2 and r[0] in players and r[1]:
            con.execute("INSERT OR IGNORE INTO ar_player_aliases VALUES (?,?,?)", (r[1], players[r[0]], r[2] if len(r) > 2 else None))
    for name, p in players.items():
        con.execute("INSERT OR IGNORE INTO ar_player_aliases VALUES (?,?,?)", (name, p, "canonical"))

    # catálogo v2: partidas de Go to Everyone y kifubara en los torneos seguidos (catalogo.py)
    import catalogo, competiciones
    v2 = {}
    catalogo.juntar_jugadores(con, warn=warn)                    # los que kifumaster tiene en dos fichas (jugadores_iguales.txt)
    cat = catalogo.ampliar(con, DATA, LISTS, warn, info=v2)
    v2["a_mano"] = arreglos.fases()                              # fases puestas a mano desde la página
    corr_faltan = catalogo.apply_corrections(con, corr, set(games), warn, diferir=True)   # las de correcciones.txt que tocan al catálogo v2 o al nivel
    catalogo.results_from_sgf(con, LISTS, DATA, cat)             # resultados que faltan, del propio SGF
    catalogo.results_from_text(con, cat)                         # y si tampoco, del texto largo de kifumaster
    comp = competiciones.aplicar(con, DATA, warn, v2, catalogo.read_kb_torneos())   # fases, nombres y ficha de las configuradas
    catalogo.apply_corrections(con, corr_faltan, set(games), warn)   # las que aún no estaban: competiciones también trae partidas de kifubara
    catalogo.aplicar_finales(con, corr)                          # resultado y sin_sgf: lo último, que nada los pise
    # sgf_since también para las partidas que ha añadido el catálogo (GtE, kifubara): se insertan allí, sin él
    for (gid,) in con.execute("SELECT id FROM ar_games WHERE has_sgf = 1 AND sgf_since IS NULL").fetchall():
        v = sgf_since(gid, True)
        if v:
            con.execute("UPDATE ar_games SET sgf_since = ? WHERE id = ?", (v, gid))
    extra_ids = {r[0] for r in con.execute("SELECT id FROM ar_games WHERE fuente IN ('gte', 'kifubara')")} if cat else set()
    n_sgf += cat.get("nuevas_con_sgf", 0)
    apartados = 0
    for gid in found:
        if gid not in games and gid not in extra_ids or gid in sin_sgf:   # sin_sgf: el SGF era de otra partida
            for p in found[gid]:
                rel = os.path.relpath(p, LISTS)
                if rel.startswith(".."):                   # fuera de lists/ (el antiguo archive/sgf): no se toca
                    warn(f"SGF de una partida que no está en el catálogo: {p} (no lo toco)")
                    continue
                dst = os.path.join(SOBRANTES, rel)
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                shutil.move(p, dst)
                apartados += 1
    if apartados:
        open(os.path.join(LISTS, ".stamp"), "a").close()      # en el servidor lists es sgf/: que lo vea al momento
        os.utime(os.path.join(LISTS, ".stamp"))
        print(f"  {apartados} SGF de partidas que ya no están en el catálogo, apartados en {SOBRANTES} (vuelven solos si reaparecen)")

    # país de cada torneo visible: excepción de paises.txt o, si no, el idioma de su nombre original
    overrides = read_countries(warn)
    known = {r[0] for r in con.execute("SELECT slug FROM ar_tournaments")}
    for slug in overrides:
        if slug not in known:
            warn(f"paises.txt: {slug!r} no es ningún torneo; se ignora")
    for slug, lang, kind in con.execute("SELECT slug, lang, kind FROM ar_tournaments").fetchall():
        c = overrides.get(slug) or (LANG_COUNTRY.get(lang) if kind == "kifumaster" else None) or "other"
        con.execute("UPDATE ar_tournaments SET country=? WHERE slug=?", (c, slug))

    # fichas de jugadores: goratings, Wikidata y Wikipedia, si ya se han bajado (jugadores.py); un fallo aquí no para el catálogo
    try:
        import jugadores
        jugadores.aplicar(con, DATA, warn)
    except Exception as e:
        warn(f"fichas de jugadores: {type(e).__name__}: {e} (el catálogo sigue sin ellas)")
    try:                                                         # nombre fijo del fichero de la foto de cada jugador (no cambia nunca)
        import jugadores
        archivo = os.environ.get("TSUMEVAULT_ARCHIVE_DIR")       # solo en el servidor, donde están las fotos
        n = jugadores.claves_foto(con, DB, fotos_dir=archivo and os.path.join(archivo, "fotos"))
        if n:
            print(f"  fotos: {n} jugadores con clave nueva")
    except Exception as e:
        warn(f"claves de las fotos: {type(e).__name__}: {e}")

    # recuentos reales por torneo/edición (los de kifumaster se guardan aparte en game_count de seo/t)
    con.commit()
    stats = dict(
        torneos=con.execute("SELECT COUNT(*) FROM ar_tournaments WHERE kind='kifumaster'").fetchone()[0],
        promocionados=con.execute("SELECT COUNT(*) FROM ar_tournaments WHERE kind='promocionado'").fetchone()[0],
        otros_eventos=con.execute("SELECT COUNT(*) FROM ar_tournaments WHERE kind='otros'").fetchone()[0],
        partidas_visibles=con.execute("SELECT COUNT(*) FROM ar_games WHERE visible=1").fetchone()[0],
        duplicadas_ocultas=sum(1 for a in dups if a in games),
        partidas_en_otros=con.execute("SELECT COUNT(*) FROM ar_games g JOIN ar_editions e ON e.id=g.edition_id JOIN ar_tournaments t ON t.slug=e.tournament_slug WHERE t.kind='otros'").fetchone()[0],
        ediciones=con.execute("SELECT COUNT(*) FROM ar_editions e JOIN ar_tournaments t ON t.slug=e.tournament_slug WHERE t.kind='kifumaster'").fetchone()[0],
        secciones=con.execute("SELECT COUNT(*) FROM ar_sections").fetchone()[0],
        partidas=len(games),
        en_seccion=con.execute("SELECT COUNT(*) FROM ar_games WHERE section_id IS NOT NULL").fetchone()[0],
        con_fase=con.execute("SELECT COUNT(*) FROM ar_games WHERE phase <> ''").fetchone()[0],
        sin_edicion=con.execute("SELECT COUNT(*) FROM ar_games WHERE edition_id IS NULL").fetchone()[0],
        jugadores=len(players),
        con_sgf=n_sgf,
        sgf_movidos=len(moved),
        nuevas=sum(1 for gid in games if gid not in first_seen) if first_seen else 0,
        **{f"catalogo_{k}": v for k, v in sorted(cat.items())},
        **{f"competiciones_{k}": v for k, v in sorted(comp.items())},
    )
    write_lists(con, sin_sgf)
    gte_pend = catalogo.write_gte_lists(con, LISTS, DATA)
    if gte_pend:
        print(f"gte.txt: {sum(gte_pend.values())} partidas para bajar de GtE (gte_bajar)")
    con.close()
    try:
        os.replace(tmp, DB)
    except PermissionError:
        print(f"No puedo sustituir {DB}: otro programa lo tiene abierto (¿DB Browser, el servidor, otra consola?).\n"
              f"Ciérralo y vuelve a lanzar kifu_build. El catálogo nuevo está en {tmp}.")
        return 5

    lines = [f"{k}: {v}" for k, v in stats.items()] + [f"AVISO: {w}" for w in warnings]
    with open(os.path.join(DATA, "logs", "build_" + datetime.date.today().strftime("%Y%m%d") + ".log"), "a", encoding="utf-8") as f:
        f.write(f"── {now}\n" + "\n".join(lines) + "\n")
    print("\n".join(lines[:len(stats)]))
    if warnings:
        print(f"{len(warnings)} avisos (ver data/logs/). Primeros:")
        for w in warnings[:5]:
            print("  " + w)
    print(f"Catálogo: {DB}\nListas: {LISTS}")
    return 0


def write_lists(con, sin_sgf=()):
    """Una carpeta por edición con games.txt y games_pendientes.txt (un id por línea, en el orden de la
    página). NO se borra nada: en estas carpetas viven también los SGF. Las listas de carpetas que ya no
    son ediciones (torneo renombrado…) se quitan para que no confundan; sus SGF ya los movió main()."""
    current = set()
    q = """SELECT e.tournament_slug, e.slug, g.id, g.has_sgf OR COALESCE(g.fuente, 'kifumaster') <> 'kifumaster' FROM ar_games g
           JOIN ar_editions e ON e.id = g.edition_id
           LEFT JOIN ar_sections s ON s.id = g.section_id
           WHERE g.visible = 1
           ORDER BY e.tournament_slug, e.slug, COALESCE(s.ord, 999999), COALESCE(g.ord, 999999), g.date DESC, g.id"""
    groups = {}
    for tslug, eslug, gid, has in con.execute(q):
        groups.setdefault((tslug, eslug), []).append((gid, has))
    for (tslug, eslug), rows in groups.items():
        d = os.path.join(LISTS, tslug, eslug)
        current.add(os.path.normcase(os.path.abspath(d)))
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, "games.txt"), "w", encoding="utf-8", newline="\n") as f:
            f.writelines(f"{gid}\n" for gid, _ in rows)
        with open(os.path.join(d, "games_pendientes.txt"), "w", encoding="utf-8", newline="\n") as f:
            f.writelines(f"{gid}\n" for gid, has in rows if not has and gid not in sin_sgf)   # un SGF quitado a mano no se vuelve a pedir
    for d, _, files in os.walk(LISTS, topdown=False):
        if os.path.normcase(os.path.abspath(d)) not in current:
            for n in ("games.txt", "games_pendientes.txt"):
                if n in files:
                    os.remove(os.path.join(d, n))
            if d != LISTS and not os.listdir(d):
                os.rmdir(d)                            # solo carpetas que se han quedado vacías (sin SGF)


if __name__ == "__main__":
    sys.exit(main())
