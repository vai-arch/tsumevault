"""Competiciones configuradas (docs/WORKPLAN_COMPETICIONES.md): un JSON por torneo en kifumaster/competiciones/.

aplicar() la llama kifu_build después de ampliar el catálogo. En cada torneo configurado pone cada partida en su fase y
rehace sus secciones (una por fase y, en las preliminares, una por país); rellena ar_phases, ar_tournament_names,
ar_tournament_info y ar_participants; y deja en ar_warnings lo que hay que mirar (lo enseña Audit). Los torneos sin
configurar no se tocan. Si una competición falla, se queda como estaba y se avisa: no para la pasada diaria.

La fase de una partida, por orden: GtE, lo que digan las otras fuentes, el propio cuadro (quien ganó la ronda anterior está
en la siguiente) y, antes de que empiece, la preliminar. En una edición terminada se va de la final hacia atrás y el cuadro
manda sobre las otras fuentes, que a veces llaman mal a la ronda. Si nada lo aclara, «Unsorted».

Fases del cuadro, por su id: «rN» (quedan N jugadores), «final» y, si el ganador reta al campeón, «titulo» (entonces «final»
es la decisión del aspirante). Las demás llevan el id que se quiera y un «patron» (regex sobre la sección y la ronda) que las
reconoce; con «formato»: true (una liga, un cuadro de perdedores), las ediciones que la tienen no son una eliminatoria y en
ellas no se deduce ningún cuadro. Con "en_lugar_de": "r32" y "en": [ediciones], esas sustituyeron la primera ronda por grupos.
"a_mano": {partida: fase} pone una partida en una fase aunque las fuentes digan otra cosa.
"""
import collections, csv, datetime, difflib, glob, json, os, re

import gte_parse as gp
import kifu_gogod as kg

HERE = os.path.dirname(os.path.abspath(__file__))
DIR = os.environ.get("KIFU_COMPETICIONES", os.path.join(HERE, "competiciones"))

PAISES = [("Korea", r"\bkorean?\b|한국|국내|韓国|韩国"), ("Taiwan", r"\btaiwan(ese)?\b|\bchinese taipei\b|대만|台湾|中華台北"),
          ("China", r"\bchin(a|ese)\b|중국|中国"), ("Japan", r"\bjapan(ese)?\b|일본|日本"), ("Vietnam", r"\bvietn[au]m(ese)?\b|베트남|越南")]
CODIGOS = {"KR": "Korea", "CN": "China", "JP": "Japan", "TW": "Taiwan", "VN": "Vietnam"}
PRELIMINAR = re.compile(r"prelim|qualif|예선|선발|予選|预选|选拔", re.I)
SEMIS = re.compile(r"semi-?\s*final|준결승|準決勝|半决赛", re.I)
CUARTOS = re.compile(r"quarter-?\s*final|준준결승|準々決勝", re.I)
FINAL = re.compile(r"\bfinals?\b|결승|決勝|决赛", re.I)
ASPIRANTE = re.compile(r"\bchall[ae]nger|challenge deciding|挑戦者決定", re.I)
TITULO = re.compile(r"\btitle (?:match|challenge)\b|\bchallenge game\b|挑戦手合|도전기", re.I)
TERCERO = re.compile(r"\b(?:3rd|third)\b.{0,6}\bplace\b|3.?4위|3위|3位決定", re.I)
PRINCIPAL = re.compile(r"^main (?:draw|knockout|tournament)[\s,]*", re.I)
GRUPO = re.compile(r"\b(?:prelim\w*|tournament)\s+([A-E])\b|\b([A-E])\s+prelim", re.I)
TAMANO = re.compile(r"\b(?:round of|last|best|top)\s*(\d+)\b|(\d+)\s*(?:강|强|強)", re.I)
ORDINAL = re.compile(r"\b(\d+)(?:st|nd|rd|th)\s+round\b|\bround\s+(\d+)\b", re.I)
EDICION = re.compile(r"^\s*(?:\d+(?:st|nd|rd|th)\s+|(?:19|20)\d\d\s*|제?\s*\d+\s*회\s*|第\s*\d+\s*[届屆回]\s*)", re.I)
ENTRENAMIENTO = re.compile(r"\btraining\b", re.I)

SCHEMA = """
CREATE TABLE IF NOT EXISTS ar_tournament_names (                      -- cómo se llama en cada fuente, sin el número de edición
  tournament_slug TEXT NOT NULL, fuente TEXT NOT NULL, nombre TEXT NOT NULL, idioma TEXT, PRIMARY KEY (tournament_slug, fuente, nombre));
CREATE TABLE IF NOT EXISTS ar_tournament_info (                       -- ficha: un dato por fila; edition_id NULL = de todas
  tournament_slug TEXT NOT NULL, edition_id INTEGER, campo TEXT NOT NULL, valor TEXT NOT NULL, fuente TEXT, fecha TEXT, ord INTEGER);
CREATE TABLE IF NOT EXISTS ar_phases (                                -- fases de las competiciones configuradas, de la final hacia abajo
  tournament_slug TEXT NOT NULL, fase TEXT NOT NULL, nombre TEXT NOT NULL, nivel TEXT NOT NULL, ord INTEGER NOT NULL,
  min_partidas INTEGER, max_partidas INTEGER, mejor_de INTEGER,     -- mejor_de: si cada cruce es a varias partidas, a cuántas
  toca TEXT, PRIMARY KEY (tournament_slug, fase));                  -- toca: cuántas partidas tocan, para enseñarlo («16», «2–3»); NULL si cambia según la edición
CREATE TABLE IF NOT EXISTS ar_participants (                          -- quién juega el cuadro: forma = qualified | seed | NULL
  edition_id INTEGER NOT NULL, player_id INTEGER NOT NULL, pais TEXT, forma TEXT, PRIMARY KEY (edition_id, player_id));
CREATE TABLE IF NOT EXISTS ar_teams (                                -- ligas por equipos (GtE): equipos, puesto y campeón de cada edición
  edition_id INTEGER NOT NULL, team TEXT NOT NULL, rank INTEGER, campeon INTEGER NOT NULL DEFAULT 0, PRIMARY KEY (edition_id, team));
CREATE TABLE IF NOT EXISTS ar_team_members (                         -- quién jugó en cada equipo; player_id NULL si el nombre no es de nadie seguro
  edition_id INTEGER NOT NULL, team TEXT NOT NULL, ord INTEGER NOT NULL, player_id INTEGER, name TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS ar_warnings (                              -- lo que Audit enseña (los tipos, en AVISOS de server/archive_follow.py)
  tipo TEXT NOT NULL, tournament_slug TEXT, edition_id INTEGER, game_id TEXT, detalle TEXT NOT NULL);
"""


# ── configuración y reglas de nombres ──

DOBLE = re.compile(r"(?:winners|losers)['’]?s?\s+(?:section|bracket)", re.I)


def configuradas(carpeta=DIR):
    return sorted(os.path.basename(f)[:-5] for f in glob.glob(os.path.join(carpeta, "*.json")))


def cargar(slug, carpeta=DIR):
    with open(os.path.join(carpeta, slug + ".json"), encoding="utf-8") as f:
        conf = json.load(f)
    ids = [x["id"] for x in conf["fases"]]
    if len(ids) != len(set(ids)):
        raise ValueError(f"{slug}: fases repetidas")
    for t in conf.get("traducciones", []):
        if t["fase"] not in ids:
            raise ValueError(f"{slug}: traducción a una fase que no existe: {t['fase']}")
    for gid, f in conf.get("a_mano", {}).items():
        if f not in ids:
            raise ValueError(f"{slug}: {gid} a mano en una fase que no existe: {f}")
    return conf


def pais(texto):
    return next((p for p, rx in PAISES if re.search(rx, texto or "", re.I)), "")


def sin_edicion(nombre):
    """«2nd Shinhan Bank Cup», «2026 Shinhan Bank Cup», «제2회 신한은행배» → el nombre sin el número ni el año."""
    for _ in range(2):                                       # «2025 5th Bay Area Cup»: lleva los dos
        nombre = EDICION.sub("", nombre or "")
    return re.sub(r"\s+", " ", nombre).strip()


def del_cuadro(conf):
    """Ids de las fases del cuadro, de la primera ronda a la final o al título."""
    return [f["id"] for f in reversed(conf["fases"]) if re.fullmatch(r"titulo|final|r\d+", f["id"])]


def cruces(fase_id):
    return int(fase_id[1:]) // 2 if fase_id[0] == "r" else 1


def _tamano(conf, n):
    """Fase del cuadro en la que quedan n jugadores."""
    f = "final" if n == 2 else f"r{n}"
    return f if f in {x["id"] for x in conf["fases"]} else None


def clasificar(conf, fuente, seccion, ronda):
    """(fase, país, ronda dentro de la fase), o (None, "", "") si no se sabe. Nunca se adivina: «Round 1» fuera de GtE
    puede ser del cuadro o de una preliminar."""
    seccion, ronda = (seccion or "").strip(), PRINCIPAL.sub("", (ronda or "").strip())
    for t in conf.get("traducciones", []):                   # lo configurado a mano, antes que las reglas comunes
        if t.get("fuente", fuente) == fuente and t["ronda"].lower() == ronda.lower() and re.search(t.get("seccion", ""), seccion, re.I):
            return t["fase"], t.get("pais", "") or pais(seccion), ronda
    ids = {x["id"] for x in conf["fases"]}
    texto = f"{seccion} {ronda}"
    if TERCERO.search(texto):
        return ("tercero", "", ronda) if "tercero" in ids else (None, "", "")
    if PRELIMINAR.search(texto):
        m = GRUPO.search(texto)
        return ("pre", pais(texto) or (m and (m.group(1) or m.group(2)).upper()) or "", ronda) if "pre" in ids else (None, "", "")
    for f in conf["fases"]:
        if f.get("patron") and re.search(f["patron"], texto, re.I):
            return f["id"], "", re.sub(f["patron"], "", ronda, flags=re.I).strip(" ,")
    if "titulo" in ids and not SEMIS.search(ronda) and not CUARTOS.search(ronda):                     # el cuadro decide al aspirante; la «Final» a secas es ya el título
        if ASPIRANTE.search(ronda):
            return "final", "", ronda
        if TITULO.search(texto) or FINAL.search(ronda):
            return "titulo", "", ronda
    for rx, n in ((CUARTOS, 8), (SEMIS, 4), (FINAL, 2)):      # «준준결승» contiene «결승»: de más concreto a menos
        if rx.search(ronda):
            return _tamano(conf, n), "", ronda
    m = TAMANO.search(ronda)
    if m:
        return _tamano(conf, int(m.group(1) or m.group(2))), "", ronda
    m = ORDINAL.search(ronda)
    if m and fuente == "gte" and conf.get("cuadro"):          # GtE separa el cuadro de las preliminares: «1st round» es la primera del cuadro
        n = conf["cuadro"] >> (int(m.group(1) or m.group(2)) - 1)
        return _tamano(conf, n), "", ronda
    return None, "", ""


def esperadas(fase):
    """(mínimo, máximo) de partidas de una fase, o None si no se sabe (preliminares, ligas). Los dos datos pueden ser una
    lista, si han cambiado con los años: "partidas": [8, 16], "al_mejor_de": [3, 5]."""
    lista = lambda x: x if isinstance(x, list) else [x]
    if fase.get("al_mejor_de"):
        n, c = lista(fase["al_mejor_de"]), cruces(fase["id"])
        return c * (min(n) // 2 + 1), c * max(n)
    return (min(lista(fase["partidas"])), max(lista(fase["partidas"]))) if fase.get("partidas") else None


def _toca(fase):
    """Cuántas partidas tocan, como texto; None si depende de la edición."""
    e = esperadas(fase)
    cambia = any(isinstance(fase.get(k), list) for k in ("partidas", "al_mejor_de"))
    return None if cambia or not e else str(e[0]) if e[0] == e[1] else f"{e[0]}–{e[1]}"


# ── fuentes ──

def _dia(s):
    try:
        return datetime.date.fromisoformat((s or "")[:10])
    except ValueError:
        return None


class Nombres:
    """Nombre de una fuente → ids de jugador del archivo (los mismos alias que el resto del catálogo)."""
    def __init__(self, con, data_dir):
        nx = [os.path.join(data_dir, "gogod", "NamesXML.xml")] + sorted(glob.glob(os.path.join(data_dir, "gogod", "*", "NamesXML.xml")))
        self._r = kg.player_resolver(con, kg.read_names_xml(next((x for x in nx if os.path.exists(x)), nx[0])), kg.read_alias_file(kg.ALIAS_FILE))
        self._c = {}

    def __call__(self, name):
        if name not in self._c:
            self._c[name] = frozenset(self._r(name)) if name else frozenset()
        return self._c[name]

    def parejas(self, a, b):
        return {frozenset((x, y)) for x in self(a) for y in self(b)}


def leer_kifubara(data_dir):
    p = os.path.join(data_dir, "kifubara", "games.tsv")
    if not os.path.exists(p):
        return []
    with open(p, encoding="utf-8") as f:
        return [r for r in csv.DictReader(f, delimiter="\t") if r.get("fecha") and r.get("negras") and r.get("blancas")]


def leer_playgo(data_dir):
    """[(nombre en inglés, {idioma: nombre}, partidas)] de los torneos de PlayGo."""
    out = []
    for p in sorted(glob.glob(os.path.join(data_dir, "playgo", "torneos", "*.json"))):
        try:
            with open(p, encoding="utf-8") as f:
                j = json.load(f)
        except ValueError:
            continue
        t = j.get("tournament") or {}
        i18n = t.get("name_i18n") or {}
        out.append((i18n.get("en") or t.get("slug") or "", i18n, j.get("games") or []))
    return out


def _nombres_playgo(p):
    i18n = (p or {}).get("name_i18n") or {}
    return [n for n in (i18n.get("en"), (p or {}).get("name"), i18n.get("ko"), i18n.get("zh"), i18n.get("ja")) if n]


# ── aplicar ──

def aplicar(con, data_dir, warn, info, kb_torneos, carpeta=DIR):
    """Ver la cabecera. info: lo que dejó catalogo.ampliar. kb_torneos: catalogo.read_kb_torneos()."""
    con.executescript(SCHEMA)
    for a in info.get("avisos", []):
        con.execute("INSERT INTO ar_warnings VALUES (?,?,?,?,?)", a)
    ids = Nombres(con, data_dir)
    kb, pg = leer_kifubara(data_dir), leer_playgo(data_dir)
    n = collections.Counter()
    for slug in configuradas(carpeta):
        con.execute("SAVEPOINT competicion")
        try:
            conf = cargar(slug, carpeta)
            if conf["torneo"] != slug:
                raise ValueError(f"el fichero se llama {slug} y dentro dice {conf['torneo']}")
            if not con.execute("SELECT 1 FROM ar_tournaments WHERE slug = ?", (slug,)).fetchone():
                raise ValueError("ese torneo no está en el catálogo")
            n["partidas"] += _una(con, conf, data_dir, info, ids, kb, pg, kb_torneos)
            n["configuradas"] += 1
            con.execute("RELEASE competicion")
        except Exception as e:                                # noqa: BLE001  (un JSON mal escrito no puede parar la pasada diaria)
            con.execute("ROLLBACK TO competicion"); con.execute("RELEASE competicion")
            warn(f"competiciones/{slug}.json: {type(e).__name__}: {e}; se queda sin ordenar")
            con.execute("INSERT INTO ar_warnings VALUES ('config', ?, NULL, NULL, ?)", (slug, f"{type(e).__name__}: {e}"))
    _entrenamientos(con, ids, kb, kb_torneos)
    _equipos(con, data_dir, info, ids)
    _jugadores_parecidos(con)
    n["avisos"] = con.execute("SELECT COUNT(*) FROM ar_warnings").fetchone()[0]
    return n


def _emparejar(filas, games, ids):
    """{uuid de kifubara: partida nuestra}: por uuid, por pareja y fecha (±1 día) y, lo que quede, por pareja en la misma
    temporada y en orden: las fuentes fechan distinto (en el NHK una da la grabación y otra la emisión)."""
    out = {g["kifubara"]: g["id"] for g in games if g["kifubara"]}
    libres, por_pareja = {g["id"] for g in games} - set(out.values()), collections.defaultdict(list)
    for g in games:
        if g["date"]:
            por_pareja[frozenset((g["b"], g["w"]))].append(g)
    for margen in (0, 1, 180):
        for r in sorted(filas, key=lambda r: r["fecha"]):
            d = _dia(r["fecha"])
            if r["uuid"] in out or not d:
                continue
            cerca = [(abs((_dia(g["date"]) - d).days), g["id"]) if _dia(g["date"]) else (180 if g["date"][:4] == r["fecha"][:4] else 999, g["id"])
                     for p in ids.parejas(r["negras"], r["blancas"]) for g in por_pareja.get(p, ()) if g["id"] in libres]
            cerca = sorted(x for x in cerca if x[0] <= margen)
            if cerca:
                out[r["uuid"]] = cerca[0][1]
                libres.discard(cerca[0][1])
    return out


def _juntas(dias, hueco=240):
    """Las fechas sin las sueltas: la tanda más larga sin un hueco de ocho meses (una sola de otro año es una mal puesta)."""
    tandas = []
    for d in sorted(dias):
        if not tandas or (d - tandas[-1][-1]).days > hueco:
            tandas.append([])
        tandas[-1].append(d)
    return max(reversed(tandas), key=len, default=[])


def _partir(con, conf):
    """Ediciones que en el catálogo van juntas y son de dos series distintas (la Qisheng de 1998–2004 y la de 2013), o que están en
    un torneo de los de «otros»: {"de": [torneo, edición], "hasta": fecha (opcional), "a": edición, "nombre": lo que se ve}. Sin «de», la crea vacía. El SGF
    no se mueve: su ruta va en cada partida. «orden»: las ediciones, de la más nueva a la más antigua."""
    slug = conf["torneo"]
    for p in conf.get("partir", []):
        con.execute("INSERT INTO ar_editions (tournament_slug, slug, label, ord) SELECT ?, ?, ?, 0 WHERE NOT EXISTS (SELECT 1 FROM ar_editions WHERE tournament_slug = ? AND slug = ?)",
                    (slug, p["a"], p["nombre"], slug, p["a"]))
        nueva = con.execute("SELECT id FROM ar_editions WHERE tournament_slug = ? AND slug = ?", (slug, p["a"])).fetchone()[0]
        con.execute("UPDATE ar_editions SET label = ? WHERE id = ?", (p["nombre"], nueva))
        if "de" not in p:                                     # una edición que la fuente no tiene: la llena _completar
            continue
        con.execute("""UPDATE ar_games SET edition_id = ?, section_id = NULL, visible = CASE WHEN edition_id IN (SELECT e.id FROM ar_editions e JOIN ar_tournaments t
                       ON t.slug = e.tournament_slug WHERE t.kind = 'otros') THEN 1 ELSE visible END, nivel = COALESCE(nivel, 'principal'),
                       sgf_path = COALESCE(sgf_path, ? || '/' || id || '.sgf')     -- las de un oculto de «otros» no tenían ruta
                       WHERE edition_id = (SELECT id FROM ar_editions WHERE tournament_slug = ? AND slug = ?) AND edition_id <> ? AND COALESCE(date, '9') <= ?""",
                    (nueva, f"{slug}/{p['a']}", *p["de"], nueva, p.get("hasta", "9999")))
    for i, e in enumerate(conf.get("orden", [])):
        con.execute("UPDATE ar_editions SET ord = ? WHERE tournament_slug = ? AND slug = ?", (i, slug, e))


def _cierres(conf, games, filas, pareja, orden=()):
    """[(día, edición)]: cuándo acabó el cuadro de cada edición (la decisión del aspirante; si no se sabe, el principio del título).
    orden: las ediciones, de la más antigua a la más nueva. Una final de kifubara que no es de ninguna va con edición None."""
    eid, fin, tit, sueltas = {g["id"]: g["eid"] for g in games}, {}, {}, []
    for r in filas:
        d, e = _dia(r["fecha"]), eid.get(pareja.get(r["uuid"]))
        if d and r["fecha"][5:10] != "01-01":
            f = clasificar(conf, "kifubara", "", r.get("ronda"))[0]
            if not e:
                sueltas += [(d, f)] if f in ("final", "titulo") else []
            elif f == "final":
                fin.setdefault(e, []).append(d)
            elif f == "titulo":
                tit.setdefault(e, []).append(d)
    for g in games:
        if g["nivel"] == "titulo" and _dia(g["date"]) and g["date"][5:] != "01-01":
            tit.setdefault(g["eid"], []).append(_dia(g["date"]))
    juntas = lambda xs: _juntas(xs, 120)                      # una fecha suelta de otro año no cuenta; con dos iguales, la última
    out = {e: juntas(fin[e])[-1] if e in fin else juntas(tit[e])[0] for e in {*fin, *tit}}
    por_ed = collections.defaultdict(list)
    for g in games:
        if _dia(g["date"]) and g["date"][5:] != "01-01" and g["eid"] not in out:
            por_ed[g["eid"]].append(_dia(g["date"]))
    for e, l in por_ed.items():                               # no tenemos su final, pero kifubara sí: la primera que hay después
        ultima = _juntas(l)[-1]
        d = min((d for d, _ in sueltas if -30 <= (d - ultima).days <= 200), default=None)
        if d:
            out[e] = d
    # finales que no son de ninguna: si entre dos ediciones con fecha hay tantas como ediciones sin ella, van en orden
    tandas = []
    for d, f in sorted((d, f) for d, f in sueltas if not any(-100 <= (d - x).days <= 250 for x in out.values())):
        if not tandas or (d - tandas[-1][-1]).days > (250 if f == "titulo" else 100):        # el título va meses después de su aspirante
            tandas.append([])
        tandas[-1].append(d)
    con_fecha, libres = [e for e in orden if e in out], {t[0]: None for t in tandas}
    for ant, sig in zip([None] + con_fecha, con_fecha):
        entre = [t[0] for t in tandas if (not ant or out[ant] < t[0]) and t[0] < out[sig]]
        sin = orden[orden.index(ant) + 1 if ant else 0:orden.index(sig)]
        if len(entre) == len(sin):
            libres.update(zip(entre, sin))
    return sorted([(d, e) for e, d in out.items()] + list(libres.items()), key=lambda x: x[0])


def _edicion_de(cierres, d, primera):
    """La edición cuyo cuadro se estaba jugando ese día: la primera que acaba después. None si no está claro: en la primera ronda,
    si falta menos de un mes (la siguiente puede haber empezado ya); en las demás, si otra acaba de terminar (el NHK se graba antes
    de emitirse y las fuentes mezclan las dos fechas); o si faltan más de trece meses."""
    c = next(((x, e) for x, e in cierres if x >= d), None)
    if not c or (c[0] - d).days > 400 or primera and (c[0] - d).days < 30:
        return None
    return None if not primera and any(0 < (d - x).days <= 60 for x, _ in cierres) else c[1]


def _edicion_nueva(cierres, d, vacias):
    """La final o el título de una edición de la que no teníamos ninguna fecha: la última decisión del aspirante, hasta ocho meses antes."""
    c = next(((x, e) for x, e in reversed(cierres) if x <= d), None)
    return c[1] if c and c[1] in vacias and (d - c[0]).days <= 250 else None


def _mudar(con, conf, games, filas, pareja, cierres, abiertas, de_gte):
    """Partidas archivadas en la edición vecina. Las del cuadro, por la fecha en que acabó cada uno; las de las preliminares, solo las
    que están a más de veinte meses de las demás: a la edición que las jugaba con esa antelación. Lo que dice GtE no se toca."""
    ronda = {pareja[r["uuid"]]: clasificar(conf, "kifubara", "", r.get("ronda"))[0] for r in filas if r["uuid"] in pareja}
    cuadro = {*del_cuadro(conf), *(f["id"] for f in conf["fases"] if f.get("formato"))} - {"final", "titulo"}
    cierre, por_ed, n = {e: x for x, e in cierres if e}, collections.defaultdict(list), 0
    for g in games:
        d = _dia(g["date"])
        if d and g["date"][5:] != "01-01":
            por_ed[g["eid"]].append((d, g))
    mitad = {e: sorted(d for d, _ in l)[len(l) // 2] for e, l in por_ed.items()}
    antes = sorted((cierre[e] - d).days for e, l in por_ed.items() if e in cierre for d, g in l if g["nivel"] == "preliminar")
    antes = antes[len(antes) // 2] if antes else None
    for e, l in por_ed.items():
        for d, g in l:
            a = None
            if g["id"] in de_gte or e in abiertas or g["nivel"] == "titulo":
                continue
            if ronda.get(g["id"]) in cuadro:
                a = _edicion_de(cierres, d, ronda[g["id"]] == (del_cuadro(conf) or [None])[0])
            elif g["id"] not in ronda and len(l) >= 5 and abs((d - mitad[e]).days) > 600 and antes is not None and cierre:
                a = min(((x, e_) for e_, x in cierre.items()), key=lambda c: abs((c[0] - d).days - antes))
                a = a[1] if abs((a[0] - d).days - antes) <= 200 else None
            if a and a != e and a not in abiertas:
                con.execute("UPDATE ar_games SET edition_id = ?, section_id = NULL WHERE id = ?", (a, g["id"]))
                g["eid"], n = a, n + 1
    return n


def _dobles(gs, cuadro, fases):
    """En una ronda a una partida nadie juega contra dos. Si una de las dos se jugó a más de mes y medio de las demás de la ronda, es
    de otra cosa (una fase mal puesta en la fuente): se queda sin fase."""
    for f in cuadro:
        suyas = [g for g in gs if g["fase"] == f and g["visible"]]
        dias = sorted(_dia(g["date"]) for g in suyas if _dia(g["date"]))
        if fases[f].get("al_mejor_de") or len(dias) < 4:
            continue
        medio, rivales = dias[len(dias) // 2], collections.defaultdict(list)
        for g in suyas:
            for p in (g["b"], g["w"]):
                rivales[p].append(g)
        for l in rivales.values():
            if len({frozenset((g["b"], g["w"])) for g in l}) == 2 and all(_dia(g["date"]) for g in l):
                cerca, lejos = sorted(l, key=lambda g: abs((_dia(g["date"]) - medio).days))[::len(l) - 1]
                if abs((_dia(lejos["date"]) - medio).days) > 45 >= abs((_dia(cerca["date"]) - medio).days):
                    lejos["fase"] = None


def _completar(con, conf, games, filas, pareja, ids, abiertas, data_dir, orden=()):
    """Las partidas del cuadro (o de la liga) que kifubara pone en este torneo y nosotros no, en ediciones terminadas. Las de las
    preliminares no. Si kifumaster la tiene entre las que no sabe de qué torneo son, se trae de allí. Solo si los dos jugadores son
    seguros y alguno juega ya esa edición. Devuelve los ids de las añadidas y, de las traídas, cómo estaban."""
    slug, formato = conf["torneo"], {f["id"] for f in conf["fases"] if f.get("formato")}
    quiero = set(del_cuadro(conf)) | formato
    por_ed = collections.defaultdict(list)
    for g in games:
        por_ed[g["eid"]].append(g)
    eds = {e: (s, l) for e, s, l in con.execute("SELECT id, slug, label FROM ar_editions WHERE tournament_slug = ?", (slug,))}
    for e in orden:
        por_ed.setdefault(e, [])
    vacias = {e for e, gs in por_ed.items() if not any(_dia(g["date"]) and g["date"][5:] != "01-01" for g in gs)}
    varias = {f["id"]: bool(f.get("al_mejor_de") or f.get("formato")) for f in conf["fases"]}
    veces = collections.Counter(x for r in con.execute("SELECT black_id, white_id FROM ar_games") for x in r)

    def quien(nombre):
        """El jugador, si es seguro: el único, o el que tiene diez veces más partidas que los que se llaman igual."""
        xs = sorted(ids(nombre), key=lambda x: -veces[x])
        return xs[0] if xs and (len(xs) == 1 or veces[xs[0]] >= 10 * max(1, veces[xs[1]])) else None
    nuevas, traidas, cierres, casadas = set(), {}, _cierres(conf, games, filas, pareja, orden), set(pareja.values())
    for r in sorted(filas, key=lambda r: r["fecha"]):         # por fecha: quien juega el título ya ha salido en las rondas anteriores
        d = _dia(r["fecha"])
        if r["uuid"] in pareja or not d or r["fecha"][5:10] == "01-01":
            continue
        fase = clasificar(conf, "kifubara", "", r.get("ronda"))[0]
        if DOBLE.search(r.get("ronda") or "") and fase not in formato:
            continue                                          # «Losers' Section Semi-final» de un torneo a doble eliminación: no es la semifinal del cuadro
        # la que tengamos de esos dos esos días, en cualquier torneo: dice también quiénes son, si el nombre es de varios
        cerca = [(d + datetime.timedelta(days=k)).isoformat() for k in (-2, -1, 0, 1, 2)]
        b, w = None, None
        nuestra = [x for p in ids.parejas(r["negras"], r["blancas"]) if len(p) == 2 for x in con.execute(f"""SELECT g.id, t.kind, substr(g.date, 1, 10), g.black_id, g.white_id
            FROM ar_games g JOIN ar_editions e ON e.id = g.edition_id JOIN ar_tournaments t ON t.slug = e.tournament_slug
            WHERE substr(g.date, 1, 10) IN ({','.join('?' * 5)}) AND ((black_id = ? AND white_id = ?) OR (black_id = ? AND white_id = ?))""", (*cerca, *p, *reversed(list(p)))).fetchall()]
        if any((x[0] in casadas or x[0] in traidas) and x[2] == r["fecha"][:10] and x[3] in ids(r["negras"]) and x[4] in ids(r["blancas"]) for x in nuestra):
            continue                                          # kifubara da dos veces la misma final, con las fechas corridas un día: la del mismo día ya está
        nuestra = [x for x in nuestra if x[0] not in traidas and x[0] not in casadas]     # las otras partidas de la misma final
        nuestra.sort(key=lambda x: abs((_dia(x[2]) - d).days))
        if nuestra:
            b, w = nuestra[0][3:]
        else:
            b, w = quien(r["negras"]), quien(r["blancas"])
        if fase not in quiero or not b or not w or b == w:
            continue
        suya = _edicion_de(cierres, d, fase == (del_cuadro(conf) or [None])[0]) if fase not in ("final", "titulo") else _edicion_nueva(cierres, d, vacias)
        cand = []
        for e, gs in por_ed.items():
            if suya and e != suya:
                continue
            dias = _juntas([_dia(g["date"]) for g in gs if _dia(g["date"])])
            suyas = [g for g in gs if {b, w} & {g["b"], g["w"]}]
            otro = lambda g: (g["wn"] if g["b"] in (b, w) else g["bn"]) or ""
            if any(difflib.SequenceMatcher(None, otro(g), r["blancas"] if b in (g["b"], g["w"]) else r["negras"]).ratio() >= 0.8 for g in suyas if g.get("bn")
                   and {g["b"], g["w"]} != {b, w}):           # el mismo rival con otro nombre («Kim En», «Kin En»): ya está
                continue
            # la final a medias: la partida que falta va con las otras de esos dos, aunque se jugara meses después del resto
            junto = fase in ("final", "titulo") and any({g["b"], g["w"]} == {b, w} and _dia(g["date"]) and abs((_dia(g["date"]) - d).days) <= 30 for g in suyas)
            # si la fecha dice la edición, basta; si no, alguno de los dos tiene que jugarla ya
            if e not in abiertas and (suya or junto or dias and suyas and min(dias) - datetime.timedelta(days=15) <= d <= max(dias) + datetime.timedelta(days=150)) \
                    and not any(_dia(g["date"]) == d or {g["b"], g["w"]} == {b, w} and not varias[fase] for g in suyas):
                # la que se estaba jugando esos días; una final, la de la edición que acaba: la siguiente ya ha empezado sus primeras rondas
                dias = dias or [d]
                cand.append((1 if junto else -abs((max(dias) - d).days) if fase in ("final", "titulo") else sum(abs((x - d).days) <= 60 for x in dias),
                             -min(abs((x - d).days) for x in dias), e))
        if not cand:
            continue
        eid, gid = max(cand)[2], nuestra[0][0] if nuestra else r["uuid"].replace("-", "").lower()
        rel = f"{slug}/{eds[eid][0]}/{gid}.sgf"
        has = int(os.path.exists(os.path.join(data_dir, "lists", rel)))
        if nuestra:
            if all(x[1] == "otros" for x in nuestra) and (len(nuestra) == 1 or _dia(nuestra[0][2]) == d):
                traidas[gid] = con.execute("SELECT edition_id, section_id, visible, nivel, sgf_path, has_sgf FROM ar_games WHERE id = ?", (gid,)).fetchone()
                con.execute("UPDATE ar_games SET edition_id = ?, section_id = NULL, visible = 1, nivel = 'principal', phase = '', kifubara = ?, ronda = ?, sgf_path = ?, has_sgf = ?, event_name = COALESCE(event_name, ?) WHERE id = ?",
                            (eid, r["uuid"], r.get("ronda") or None, rel, has, f"{conf['nombre']} — kifubara — {r.get('ronda') or ''}", gid))
                por_ed[eid].append({"date": r["fecha"][:10], "b": b, "w": w})
            continue                                          # si está en otro torneo conocido, es de ese
        con.execute("""INSERT OR IGNORE INTO ar_games (id, event_name, date, black_id, white_id, result, edition_id, phase, ord, has_sgf, sgf_path, visible,
                       first_seen, nivel, fuente, kifubara, ronda) VALUES (?,?,?,?,?,?,?,'',0,?,?,1,?,'principal','kifubara',?,?)""",
                    (gid, f"{conf['nombre']} — kifubara — {r.get('ronda') or ''}", r["fecha"][:10], b, w, r.get("resultado") or None, eid,
                     has, rel, r["fecha"][:10], r["uuid"], r.get("ronda") or None))
        por_ed[eid].append({"date": r["fecha"][:10], "b": b, "w": w})
        nuevas.add(gid)
    return nuevas, traidas


def _resultados(con, filas, pareja, games, ids):
    """El resultado que falta, del que da kifubara para esa partida (si allí los colores van al revés, se le da la vuelta)."""
    de = {g["id"]: g for g in games}
    for r in filas:
        g, res = de.get(pareja.get(r["uuid"])), (r.get("resultado") or "").strip()
        if not g or g["result"] or not re.match(r"[BW]\+", res):
            continue
        if g["b"] not in ids(r["negras"]):
            res = {"B": "W", "W": "B"}[res[0]] + res[1:]
        con.execute("UPDATE ar_games SET result = ? WHERE id = ? AND COALESCE(result, '') = ''", (res, g["id"]))
        g["result"] = res


def _una(con, conf, data_dir, info, ids, kb, pg, kb_torneos):
    slug = conf["torneo"]
    _partir(con, conf)
    aviso = lambda tipo, eid, gid, txt: con.execute("INSERT INTO ar_warnings VALUES (?,?,?,?,?)", (tipo, slug, eid, gid, txt))
    abiertas = {r[0] for r in con.execute("""SELECT en_curso FROM ar_tournaments WHERE slug = ?
        AND (COALESCE(gte_cerrada, 0) = 0 OR en_curso != COALESCE(gte_en_curso, en_curso))""", (slug,))}
    filas = [r for r in kb if (kb_torneos.get(r["torneo"]) or ("",))[0] == slug]
    cols = ("id", "date", "b", "w", "result", "eid", "event", "phase", "ronda", "kifubara", "nb", "nw", "bn", "wn", "visible", "nivel")
    leer = lambda: [dict(zip(cols, r)) for r in con.execute("""SELECT g.id, substr(g.date, 1, 10), g.black_id, g.white_id, g.result, g.edition_id,
        g.event_name, g.phase, g.ronda, g.kifubara, pb.nationality, pw.nationality, pb.name, pw.name, g.visible, g.nivel
        FROM ar_games g JOIN ar_editions e ON e.id = g.edition_id LEFT JOIN ar_players pb ON pb.id = g.black_id
        LEFT JOIN ar_players pw ON pw.id = g.white_id WHERE e.tournament_slug = ? ORDER BY g.date, g.id""", (slug,))]
    games = leer()
    pareja = _emparejar(filas, games, ids)
    orden = [r[0] for r in con.execute("SELECT id FROM ar_editions WHERE tournament_slug = ? ORDER BY ord DESC", (slug,))]
    _mudar(con, conf, games, filas, pareja, _cierres(conf, games, filas, pareja, orden), abiertas, info.get("etiquetas", {}))
    nuevas_kb, traidas = _completar(con, conf, games, filas, pareja, ids, abiertas, data_dir, orden)
    de_kb = nuevas_kb | set(traidas)
    if de_kb:
        games = leer()
        pareja = _emparejar(filas, games, ids)
    _resultados(con, filas, pareja, games, ids)
    gana_segun = collections.defaultdict(set)                 # quién ganó según las otras fuentes
    de = {g["id"]: g for g in games}
    for gid, nombre in [(pareja[r["uuid"]], r["negras"] if r["resultado"][0] == "B" else r["blancas"]) for r in filas
                        if r["uuid"] in pareja and re.match(r"[BW]\+", r.get("resultado") or "")] + list(info.get("ganadores", {}).items()):
        if gid in de:
            gana_segun[gid] |= set(ids(nombre)) & {de[gid]["b"], de[gid]["w"]}
    etiquetas = _etiquetar(con, conf, games, info, ids, kb, pg, kb_torneos, aviso, pareja)
    fases = {f["id"]: f for f in conf["fases"]}
    cuadro = del_cuadro(conf)
    for i, f in enumerate(conf["fases"]):
        lo, hi = esperadas(f) or (None, None)
        md = f.get("al_mejor_de")
        con.execute("INSERT INTO ar_phases VALUES (?,?,?,?,?,?,?,?,?)",
                    (slug, f["id"], f["nombre"], f["nivel"], i, lo, hi, min(md) if isinstance(md, list) else md, _toca(f)))
    _ficha(con, conf)

    por_slug = conf.get("cuadro_por_edicion", {})             # ediciones que empezaron con otro número de jugadores
    slug_de = dict(con.execute("SELECT id, slug FROM ar_editions WHERE tournament_slug = ?", (slug,)))
    tamanos = {e: por_slug[s] for e, s in slug_de.items() if s in por_slug}
    formato = {f["id"] for f in conf["fases"] if f.get("formato")}
    n = collections.Counter(g["eid"] for g in games if formato and g["visible"]
                            and next((x for x in (clasificar(conf, *e)[0] for e in etiquetas[g["id"]]) if x), None) in formato)
    otro_formato = {e for e, k in n.items() if k >= 2}
    if formato and not del_cuadro(conf):                      # sin cuadro ni título (los relevos): todas son de su formato
        otro_formato = {g["eid"] for g in games}
    de_doble = {g["eid"] for g in games if g["visible"] and any(clasificar(conf, *e)[0] in ("ganadores", "perdedores") for e in etiquetas[g["id"]])}
    por_ed = collections.defaultdict(list)
    a_mano = dict(conf.get("a_mano", {}))                     # {partida: fase}: lo que ninguna fuente dice bien
    a_mano.update({g: f for g, f in info.get("a_mano", {}).items() if f in fases})      # y lo puesto con el botón Fix de la página
    for g in games:
        g["gana"] = g["b"] if (g["result"] or "").upper().startswith("B+") else g["w"] if (g["result"] or "").upper().startswith("W+") else None
        g["fase"], g["pais"], g["rd"], g["dicen"], g["por_gte"], g["de"] = None, "", "", None, None, None
        g["formato"] = g["eid"] in otro_formato
        for fu, sec, rd in [("a mano", "", "")] if g["id"] in a_mano else etiquetas[g["id"]]:
            fase, ps, r = (a_mano[g["id"]], "", "") if fu == "a mano" else clasificar(dict(conf, cuadro=tamanos.get(g["eid"], conf.get("cuadro"))), fu, sec, rd)
            traducida = any(t.get("fuente", fu) == fu and t["ronda"].lower() == (rd or "").strip().lower() for t in conf.get("traducciones", []))
            if g["formato"] and fu not in ("gte", "a mano") and not traducida and (fase and fase[0] == "r" and fase in cuadro or fase == "titulo" and g["nivel"] != "titulo" and "game" not in (rd or "").lower() and not TITULO.search(rd or "")):
                # en un año de liga, la «Semi-final» o la «Final» son las de un grupo de clasificación; en uno de doble eliminación, las del de ganadores
                fase = "ganadores" if g["eid"] in de_doble and fase[0] == "r" and not DOBLE.search(rd or "") else "pre" if "pre" in fases else None
            if fase in cuadro and fu not in ("gte", "a mano") and g["eid"] not in abiertas and not g["formato"]:
                g["dicen"] = g["dicen"] or fase               # edición terminada: primero el cuadro, y esto para los huecos
            elif fase:
                g.update(fase=fase, pais=ps, rd=r, por_gte=fase if fu == "gte" else None, de=fu)
                break
        if g["fase"] is None and g["nivel"] == "titulo" and "titulo" in fases:      # kifumaster separa las partidas del título
            g["fase"] = "titulo"
        por_ed[g["eid"]].append(g)
    _series_sueltas(con, conf, por_ed)
    nuevas = {r[0] for r in con.execute("SELECT id FROM ar_editions WHERE tournament_slug = ? ORDER BY COALESCE(date_to, '') DESC LIMIT 3", (slug,))}
    for eid, gs in por_ed.items():
        topes = collections.Counter(f for f, _ in {(g["por_gte"], frozenset((g["b"], g["w"]))) for g in gs if g["por_gte"]})
        for g in gs:                                          # también las ocultas: el hueco está, aunque la partida de GtE estuviera mal
            g["topes"] = topes
        if eid not in otro_formato:
            _homonimos(con, gs, cuadro)
        grupos = next((f for f in conf["fases"] if slug_de.get(eid) in f.get("en", ())), None)
        suyo = [f for f in cuadro if not grupos or f != grupos["en_lugar_de"]]
        if grupos:
            _grupos(gs, grupos["id"])
        _deducir(gs, suyo, fases, eid in abiertas, formato if eid in otro_formato else ())
        if eid not in abiertas and eid not in otro_formato:
            _dobles(gs, suyo, fases)
        bien, duda = _quien_sigue(gs, suyo, fases, gana_segun) if eid not in otro_formato else ((), ())
        for g in bien:
            con.execute("UPDATE ar_games SET result = ? WHERE id = ?", (g["result"], g["id"]))
        for g in duda:
            aviso("resultado_dudoso", eid, g["id"], f"{g['date']} {g['bn']} – {g['wn']} {g['result']}: quien pierde juega la ronda siguiente")
        cruces_de = {f: len({frozenset((g["b"], g["w"])) for g in gs if g["fase"] == f and g["visible"]}) for f in cuadro}
        llenas = {f for f in cuadro if cruces_de[f] > cruces(f) or not fases[f].get("al_mejor_de") and cruces_de[f] > (esperadas(fases[f]) or (0, 999))[1]}
        sobran = {g["id"] for g in gs if g["id"] in de_kb and (g["fase"] not in {*cuadro, *formato} or g["fase"] in llenas)}      # no encajan: quizá ya estaban
        sobran |= {g["id"] for g in _repetidas(gs, fases, de_kb)}
        con.executemany("DELETE FROM ar_games WHERE id = ?", [(x,) for x in sobran & nuevas_kb])
        con.executemany("UPDATE ar_games SET edition_id = ?, section_id = ?, visible = ?, nivel = ?, sgf_path = ?, has_sgf = ?, kifubara = NULL, ronda = NULL WHERE id = ?",
                        [(*traidas[x], x) for x in sobran & set(traidas)])
        gs[:] = [g for g in gs if g["id"] not in sobran]
        _secciones(con, conf, eid, gs, aviso, eid in nuevas and any(g["fase"] in cuadro for g in gs))
        dias = [g["date"] for g in gs if g["visible"] and g["date"]]
        if dias:                                              # las fechas de kifumaster cuentan también las que hemos quitado
            con.execute("UPDATE ar_editions SET date_from = ?, date_to = ? WHERE id = ?", (min(dias), max(dias), eid))
        _participantes(con, eid, gs, cuadro, data_dir, info, ids)
        if eid in nuevas and eid not in otro_formato:                                     # a las antiguas les faltan partidas que ya no van a aparecer: no se avisa
            suyo = [f for f in suyo if f[0] != "r" or int(f[1:]) <= tamanos.get(eid, 999)]
            _comprobar(eid, [g for g in gs if g["visible"]], fases, suyo, eid in abiertas, aviso)
    con.execute("UPDATE ar_editions SET game_count = (SELECT COUNT(*) FROM ar_games g WHERE g.edition_id = ar_editions.id) WHERE tournament_slug = ?", (slug,))
    return len(games)


def _etiquetar(con, conf, games, info, ids, kb, pg, kb_torneos, aviso, pareja):
    """{partida: [(fuente, sección, ronda)]} por orden de confianza, y los nombres de la competición en cada fuente."""
    slug = conf["torneo"]
    nombre = lambda fu, n, idioma=None: n and con.execute("INSERT OR IGNORE INTO ar_tournament_names VALUES (?,?,?,?)", (slug, fu, sin_edicion(n), idioma))
    out = {g["id"]: [] for g in games}
    for gid, (fase, ronda) in info.get("etiquetas", {}).items():
        if gid in out:
            out[gid].append(("gte", fase, ronda))
    idx = collections.defaultdict(list)
    for g in games:
        if g["date"] and g["b"] and g["w"]:
            idx[(frozenset((g["b"], g["w"])), g["date"])].append(g["id"])

    def casar(negras, blancas, fecha, usadas):
        """La partida nuestra de esa pareja ese día (o ±1), una con una. negras/blancas: nombres posibles."""
        d = _dia(fecha)
        for k in (0, -1, 1) if d else ():
            ds = (d + datetime.timedelta(days=k)).isoformat()
            for a in negras:
                for b in blancas:
                    for pk in ids.parejas(a, b):
                        for gid in idx.get((pk, ds), ()):
                            if gid not in usadas:
                                usadas.add(gid)
                                return gid
        return None

    parecido = re.compile(conf["buscar"], re.I) if conf.get("buscar") else None
    mios = {k for k, v in kb_torneos.items() if v[0] == slug}
    ajenos = collections.Counter()
    no_es = {sin_edicion(x).lower() for x in conf.get("no_es", [])}      # nombres de otras fuentes que ya se miraron y no son esta
    fechas = {d for _, d in idx}
    for r in kb:
        if r["torneo"] in mios:
            gid = pareja.get(r["uuid"])
            if gid in out:
                out[gid].append(("kifubara", "", r.get("ronda") or ""))
        elif parecido and parecido.search(r["torneo"]) and sin_edicion(r["torneo"]).lower() not in no_es:
            ajenos[("kifubara", r["torneo"])] += 1
    for m in mios:
        nombre("kifubara", m, "en")
    conocidos = {sin_edicion(x).lower() for x in conf.get("playgo", [])}
    usadas = set()
    for en, i18n, partidas in pg:
        if sin_edicion(en).lower() in conocidos:
            for idioma in ("en", "ko", "zh", "ja"):
                nombre("playgo", i18n.get(idioma), idioma)
            for p in partidas:
                gid = casar(_nombres_playgo(p.get("black")), _nombres_playgo(p.get("white")), p.get("played_on"), usadas)
                if gid:
                    out[gid].append(("playgo", en, (p.get("round_i18n") or {}).get("en") or ""))
        else:                                                 # ¿otro nombre de esta competición? se parece, o trae partidas nuestras
            iguales = sum(bool(casar(_nombres_playgo(p.get("black")), _nombres_playgo(p.get("white")), p.get("played_on"), set()))
                          for p in partidas if (p.get("played_on") or "")[:10] in fechas)
            if sin_edicion(en).lower() not in no_es and (iguales >= 2 or parecido and parecido.search(" ".join([en, *(str(x) for x in i18n.values())]))):
                ajenos[("playgo", en)] += len(partidas)
    for (fu, n), k in sorted(ajenos.items()):
        aviso("nombre_nuevo", None, None, f"{fu}: «{n}» ({k} partidas) ¿es esta competición?")
    for g in games:
        previa = "Preliminary" if (g["nivel"] or "").startswith("prelim") and not PRELIMINAR.search(g["phase"] or "") else None
        out[g["id"]].append(("archivo", " ".join(x for x in (previa, g["phase"], g["event"]) if x), g["ronda"] or ""))
        if " — " not in (g["event"] or ""):                   # los nuestros («World Go Immortal — Preliminary…») no son un nombre
            nombre("kifumaster", g["event"])
    nombre("nuestro", conf["nombre"], "en")
    nombre("nuestro", conf.get("nombre_local"))
    for n in conf.get("otros_nombres", []):
        nombre("otros", n)
    return out


def _series_sueltas(con, conf, por_ed):
    """Una partida de una serie (título, decisión del aspirante) que kifumaster pone en la edición de al lado: si en la suya no
    hay otra a menos de cuatro meses y la serie de esos dos en otra edición está a un mes, es de esa (Kisei 38: su 6.ª partida
    estaba en la 39.ª)."""
    for f in [f["id"] for f in conf["fases"] if f.get("al_mejor_de") and f["id"] in ("titulo", "final")]:
        por = {e: [g for g in gs if g["fase"] == f and g["visible"] and _dia(g["date"])] for e, gs in por_ed.items()}
        for e, xs in list(por.items()):
            for g in list(xs):
                d = _dia(g["date"])
                if any(h is not g and abs((_dia(h["date"]) - d).days) <= 120 for h in xs):
                    continue
                cand = [(min(abs((_dia(h["date"]) - d).days) for h in ys if {h["b"], h["w"]} == {g["b"], g["w"]}), e2) for e2, ys in por.items()
                        if e2 != e and any({h["b"], h["w"]} == {g["b"], g["w"]} for h in ys)]
                cand = [c for c in cand if c[0] <= 30]
                if not cand:
                    continue
                e2 = min(cand)[1]
                xs.remove(g); por[e2].append(g); por_ed[e].remove(g); por_ed[e2].append(g)
                g["eid"] = e2
                con.execute("UPDATE ar_games SET edition_id = ? WHERE id = ?", (e2, g["id"]))


def _repetidas(gs, fases, de_kb):
    """Las que trae kifubara a una serie y ya teníamos con otra fecha: los mismos dos con los mismos colores y el mismo
    resultado, a una semana o menos (Meijin 50: la 4.ª partida un día antes; Kisei 50: dos partidas, cinco y seis días después)."""
    serie = {f for f, x in fases.items() if x.get("al_mejor_de")}
    nuestras = [g for g in gs if g["id"] not in de_kb and g["visible"] and g["fase"] in serie and _dia(g["date"])]
    return [g for g in gs if g["id"] in de_kb and g["fase"] in serie and _dia(g["date"]) and g["result"] and any(
        (h["b"], h["w"], h["fase"], (h["result"] or "").upper()) == (g["b"], g["w"], g["fase"], g["result"].upper())
        and abs((_dia(h["date"]) - _dia(g["date"])).days) <= 7 for h in nuestras)]


def _ficha(con, conf):
    slug = conf["torneo"]
    con.execute("UPDATE ar_tournaments SET name = ?, name_local = COALESCE(?, name_local) WHERE slug = ?", (conf["nombre"], conf.get("nombre_local"), slug))
    if conf.get("historia"):                                  # los párrafos de la ficha, en lugar de los de kifumaster
        con.execute("UPDATE ar_tournaments SET history = ? WHERE slug = ?", (json.dumps(conf["historia"], ensure_ascii=False), slug))
    eds = {m.group(1): i for i, l in con.execute("SELECT id, label FROM ar_editions WHERE tournament_slug = ?", (slug,))
           if (m := re.match(r"(\d+)", l or ""))}
    for ed, datos in [(None, conf.get("ficha", []))] + sorted((conf.get("ediciones") or {}).items()):
        if ed is not None and ed not in eds:
            raise ValueError(f"ficha de una edición que no existe: {ed}")
        for i, d in enumerate(datos):
            con.execute("INSERT INTO ar_tournament_info VALUES (?,?,?,?,?,?,?)", (slug, eds.get(ed), d["campo"], d["valor"], d.get("fuente"), d.get("fecha"), i))


def _cuentas(gs):
    """Victorias y derrotas de cada jugador fuera de las preliminares."""
    gano, perdio = collections.Counter(), collections.Counter()
    for g in gs:
        if g["fase"] != "pre" and g["gana"]:
            gano[g["gana"]] += 1
            perdio[g["w"] if g["gana"] == g["b"] else g["b"]] += 1
    return gano, perdio


def _ultima(gs, cuadro, fases, invicto=False):
    """La serie que decide una edición terminada, si GtE no la dice: la que otra fuente llama así o, si ninguna, las últimas
    partidas, todas de los mismos dos. invicto: sin mirar la fecha, la del que no ha perdido nunca contra el que más ganó."""
    gs = sorted((g for g in gs if g["fase"] is None and g["date"]), key=lambda g: g["date"])
    if not gs:
        return
    dicen = [frozenset((g["b"], g["w"])) for g in gs if g["dicen"] == cuadro[-1]]
    par = collections.Counter(dicen).most_common(1)[0][0] if dicen else {gs[-1]["b"], gs[-1]["w"]}
    if invicto:
        gano, perdio = _cuentas(gs)
        campeon = max((p for p in gano if not perdio[p] and gano[p] > 1), key=lambda p: gano[p], default=None)
        suyas = [g for g in gs if g["gana"] == campeon]
        if suyas:
            x = max(suyas, key=lambda g: gano[g["w"] if g["gana"] == g["b"] else g["b"]])
            par = {x["b"], x["w"]}
    serie = [g for g in gs if {g["b"], g["w"]} == par]
    # con título: una sola partida y los dos vienen del cuadro → es la decisión del aspirante, y faltan las del título
    del_torneo = all(any(g["gana"] == p and {g["b"], g["w"]} != par for g in gs) for p in par)
    for g in serie:
        g["fase"] = "titulo" if "titulo" in fases and (len(serie) > 1 or not del_torneo or esperadas(fases["titulo"])[0] == 1) else "final"


def _homonimos(con, gs, cuadro):
    """Un jugador repartido entre dos que se llaman igual («Lee Jihyun» y «Lee Jihyun (m)»): en una eliminatoria se pierde una
    vez, así que si entre los dos solo pierden una, son el mismo, y se queda el que más partidas tiene en la edición."""
    mias = [g for g in gs if g["visible"] and g["nivel"] != "titulo" and (g["fase"] is None or g["fase"] in cuadro and g["fase"] != "titulo")]
    n, por_nombre = collections.Counter(), collections.defaultdict(set)
    for g in mias:
        for i, nom in ((g["b"], g["bn"]), (g["w"], g["wn"])):
            n[i] += 1
            if nom and " & " not in nom:
                por_nombre[kg.norm(nom)].add(i)
    for nom, xs in por_nombre.items():
        suyas = [g for g in mias if {g["b"], g["w"]} & xs]
        if len(xs) != 2 or any({g["b"], g["w"]} == xs for g in suyas) or sum(g["gana"] is not None and g["gana"] not in xs for g in suyas) > 1 \
                or len({g["date"] for g in suyas}) < len(suyas):
            continue
        sobra, queda = sorted(xs, key=lambda i: (n[i], -i))
        for g in gs:
            for k, col in (("b", "black_id"), ("w", "white_id")):
                if g[k] == sobra:
                    g[k] = queda
                    g["gana"] = queda if g["gana"] == sobra else g["gana"]
                    con.execute(f"UPDATE ar_games SET {col} = ? WHERE id = ?", (queda, g["id"]))


def _dias(g, x):
    a, b = _dia(g["date"]), _dia(x["date"])
    return abs((a - b).days) if a and b else 9999


def _caben(gs, f, fases):
    """Cruces que caben en una ronda. Si Go to Everyone la da, los suyos: su página trae la ronda entera (con kifu o sin él), y
    lo que otra fuente ponga de más en ella es de otro torneo o de la previa."""
    gte = next((g["topes"] for g in gs if g.get("topes")), {}).get(f)
    return gte or min(cruces(f), (esperadas(fases[f]) or (0, 999))[1])


def _hacia_atras(gs, cuadro, fases, modo="fecha"):
    """De la final a la primera ronda: cada jugador de una ronda ganó la anterior, así que su última victoria antes de ella es
    esa partida (con las demás de los mismos dos, si era a varias o hubo que repetirla). Quien no la tiene entró directo, o
    falta la partida. La última se busca por fecha; pero quien pierde una sola vez ganó antes todas las demás, y el rival de la
    última es el que más ganó. modo: con qué partidas se usa eso, «dudosas» (sin día o con una fecha imposible), «jugador» (las de quien
    tiene alguna dudosa) o «rival» (todas)."""
    gano, perdio = _cuentas(gs)
    rival = lambda g, p: g["w"] if g["b"] == p else g["b"]
    for g in gs:
        g["deducida"] = g["fase"] is None
    arriba = [g for g in gs if cuadro and g["fase"] == cuadro[-1]]
    for g in gs:                                              # la serie final, entera: alguna puede venir sin decirlo
        if g["fase"] is None and any({g["b"], g["w"]} == {x["b"], x["w"]} and _dias(g, x) <= 120 for x in arriba):
            g["fase"] = cuadro[-1]
    for k in range(len(cuadro) - 1, 0, -1):
        arriba, abajo = [g for g in gs if g["fase"] == cuadro[k]], cuadro[k - 1]
        if cuadro[k] == "titulo" and len({p for g in arriba for p in (g["b"], g["w"]) if any(
                x["gana"] == p and x["fase"] not in ("titulo", "pre") for x in gs)}) == 2 and not any(g["fase"] == "final" for g in gs):
            continue                                          # sin campeón que espere (primeras ediciones): al título se llega desde las semifinales
        if cuadro[k] == "final" and not arriba:
            arriba = [g for g in gs if g["fase"] == "titulo"]
        ini = {}
        for g in arriba:
            for p in (g["b"], g["w"]):
                ini[p] = min(ini.get(p, "9"), g["date"] or "9")
        pasan = {g["gana"] for g in gs if g["fase"] == abajo}
        nuevas = []
        for p, d in ini.items():
            todas = [g for g in gs if g["gana"] == p and g["fase"] is None and g["date"]]
            mias = [g for g in todas if g["date"] <= d and (modo == "fecha" or len(g["date"]) == 10)]
            x = max(mias, key=lambda g: g["date"], default=None)
            if modo != "fecha" and perdio[p] <= 1:
                for g in todas if modo == "rival" or modo == "jugador" and len(mias) < len(todas) else [g for g in todas if g not in mias]:
                    if x is None or gano[rival(g, p)] > gano[rival(x, p)]:
                        x = g
            if p in pasan or x is None:
                continue
            nuevas += [x] + [g for g in gs if g is not x and g["fase"] is None and {g["b"], g["w"]} == {x["b"], x["w"]} and g["date"] and g["date"] <= d
                             and _dias(g, x) <= 30 and (g["gana"] is None or fases[abajo].get("al_mejor_de"))]
        # si en la ronda siguiente entra gente directa, su última victoria puede ser de la preliminar. En los torneos que juegan cada
        # ronda en un día se nota en que está lejos de las demás («ventana»: cuántos días como mucho)
        dias = sorted(_dia(g["date"]) for g in nuevas + [g for g in gs if g["fase"] == abajo] if _dia(g["date"]))
        ventana, caben = fases[abajo].get("ventana"), _caben(gs, abajo, fases)
        if len({frozenset((g["b"], g["w"])) for g in gs if g["fase"] == abajo}) >= caben:
            nuevas = []                                       # ya están todas: la última victoria de los demás es de la preliminar
        for g in nuevas:
            if not ventana or not _dia(g["date"]) or (dias[-1] - _dia(g["date"])).days <= ventana:
                g["fase"] = abajo
        for g in gs:                                          # los huecos, con lo que digan las otras fuentes si caben
            ya = {frozenset((x["b"], x["w"])) for x in gs if x["fase"] == abajo}
            par = frozenset((g["b"], g["w"]))
            if g["fase"] is None and g["dicen"] == abajo and (par in ya or len(ya) < caben and not any(par & x for x in ya)):
                g["fase"] = abajo
    # una edición que empezó con menos jugadores: un par de victorias sueltas antes de su primera ronda son de la preliminar
    primera = [g for g in gs if cuadro and g["fase"] == cuadro[0]]
    if len(primera) * 4 <= (esperadas(fases[cuadro[0]]) or (0,))[0] if cuadro else False:
        for g in primera:
            if g["deducida"] and g["dicen"] != cuadro[0]:
                g["fase"] = None


def _como_dicen(gs, cuadro, fases):
    """Cada partida donde dice su otra fuente, si cabe en la ronda."""
    ya = {f: collections.Counter(frozenset((g["b"], g["w"])) for g in gs if g["fase"] == f) for f in cuadro}
    for g in sorted(gs, key=lambda g: g["date"] or ""):
        f, par = g["dicen"], frozenset((g["b"], g["w"]))
        if g["fase"] is None and f in ya and (par in ya[f] and fases[f].get("al_mejor_de") or len(ya[f]) < _caben(gs, f, fases)
                                        and not any(par & x for x in ya[f])):
            g["fase"] = f
            ya[f][par] += 1


def _encaja(gs, cuadro):
    """Lo bien que queda un cuadro: (jugadores que vienen de ganar la ronda anterior, partidas colocadas). Con una ronda vacía en
    medio, nada."""
    por = [[g for g in gs if g["fase"] == f] for f in cuadro if f != "titulo"]
    llenas = [bool(x) for x in por]
    if True in llenas and not all(llenas[llenas.index(True):]):
        return 0, 0
    return (sum(len({p for g in b for p in (g["b"], g["w"])} & {g["gana"] for g in a}) for a, b in zip(por, por[1:])), sum(map(len, por)))


def _deducir(gs, cuadro, fases, abierta, formato=()):
    """Las que ninguna fuente aclara. Antes de que empiece el cuadro: preliminar, del país de los dos (si no coinciden, del
    único que ya tiene preliminar). Con el cuadro en marcha: si los dos ganaron la misma ronda, están en la siguiente. Y en
    una edición terminada, de la final hacia atrás; las que sobran de jugadores que no están en el cuadro, preliminares.
    formato: si la edición no es una eliminatoria, sus fases propias; solo se separan las preliminares y, en una liga, las
    partidas entre dos de la liga."""
    for g in gs:                                              # las exhibiciones por parejas no son del torneo
        if " & " in f"{g.get('bn')}{g.get('wn')}" and "otras" in fases:
            g["fase"] = "otras"
    vis = [g for g in gs if g["visible"]]
    if formato:
        dentro = {p for g in vis if g["fase"] in formato for p in (g["b"], g["w"])}
        if "relevo" in formato:                               # relevos entre países: los de dos países distintos son del relevo; los de uno, su previa
            for g in gs:
                if g["fase"] is None:
                    pb, pw = ((x or "")[:2] for x in (g["nb"], g["nw"]))
                    g["fase"] = "relevo" if pb and pw and pb != pw else "pre" if "pre" in fases else None
                if g["fase"] == "pre" and not g["pais"]:
                    g["pais"] = CODIGOS.get((g["nb"] or "")[:2]) if (g["nb"] or "")[:2] == (g["nw"] or "")[:2] else ""
        doble = [g for g in vis if g["fase"] in ("ganadores", "perdedores") and g["date"]]
        if doble:                                             # doble eliminación: hasta que pierde, uno juega en el de ganadores
            perdio = collections.Counter()                     # (dos de la previa no llegan los dos al cuadro)
            for g in sorted((g for g in vis if g["date"]), key=lambda g: g["date"]):
                if g["fase"] is None and {g["b"], g["w"]} <= dentro:
                    k = {perdio[g["b"]] > 0, perdio[g["w"]] > 0}
                    g["fase"] = "ganadores" if k == {False} else "perdedores" if k == {True} else None
                if g["fase"] in ("ganadores", "perdedores") and g["gana"]:
                    perdio[g["w"] if g["gana"] == g["b"] else g["b"]] += 1
        liga = any(g["fase"] == "liga" for g in vis)           # el Kisei antiguo no tenía liga: sus secciones por dan son la previa
        for g in gs:
            if g["fase"] is None and (not {g["b"], g["w"]} <= dentro or not liga):
                g["fase"] = "pre" if "pre" in fases else None
            elif g["fase"] is None and liga:
                g["fase"] = "liga"
        # lo que solo pone kifumaster («45th Meijin») trae también partidas de la previa: quien no es de la liga juega una o dos
        n = collections.Counter(x for g in vis if g["fase"] == "liga" for x in (g["b"], g["w"]))
        tope = max(n.values(), default=0)
        for g in gs if tope >= 4 else ():
            if g["fase"] == "liga" and g.get("de") in (None, "archivo") and min(n[g["b"]], n[g["w"]]) * 3 < tope:
                g["fase"] = "pre" if "pre" in fases else None
        return
    sin_final = not abierta and cuadro and not any(g["fase"] in cuadro[-2:] and g["fase"] != "r4" for g in vis)
    antes, mejor, formas = [g["fase"] for g in vis], None, [("fecha", False)]
    if not abierta and "titulo" not in fases:                 # hay fechas y resultados mal apuntados: de todas las formas, la que más partidas coloca
        una = sin_final and esperadas(fases["final"]) == (1, 1)
        formas = [(m, i) for i in ((False, True) if una else (False,)) for m in ("fecha", "dudosas", "jugador", "rival")] + [("dicen", False)]
    for modo, invicto in formas:
        for g, f in zip(vis, antes):
            g["fase"] = f
        if modo == "dicen":                                   # fiarse antes de lo que dicen las otras fuentes
            _como_dicen(vis, cuadro, fases)
        if sin_final and not any(g["fase"] == cuadro[-1] for g in vis):
            _ultima(vis, cuadro, fases, invicto)
        _hacia_atras(vis, cuadro, fases, modo)
        n = _encaja(vis, cuadro)
        if mejor is None or n > mejor[0]:
            mejor = n, [g["fase"] for g in vis]
    for g, f in zip(vis, mejor[1]):
        g["fase"] = f
    ini = min((g["date"] for g in gs if g["fase"] in cuadro and g["date"]), default=None)
    con_pre = {g["pais"] for g in gs if g["fase"] == "pre" and g["pais"]}
    for g in gs if "pre" in fases else ():
        paises = {CODIGOS.get((x or "")[:2]) for x in (g["nb"], g["nw"])}
        comun = paises if len(paises) == 1 else paises & con_pre
        comun = next(iter(comun)) if len(comun) == 1 else None
        if g["fase"] is None and ini and g["date"] and g["date"] < ini and comun:
            g["fase"] = "pre"
        if g["fase"] == "pre" and not g["pais"] and comun and fases["pre"].get("por_pais"):
            g["pais"] = comun
    for a, b in zip(cuadro, cuadro[1:]):
        if not abierta and any(g["fase"] in cuadro[cuadro.index(b) + 1:] for g in gs):
            continue                                          # ya se ha reconstruido desde la final
        gano = {g["gana"]: g["date"] for g in gs if g["fase"] == a and g["gana"]}
        for g in gs:
            if g["fase"] is None and g["b"] in gano and g["w"] in gano and (g["date"] or "") > max(gano[g["b"]] or "", gano[g["w"]] or ""):
                g["fase"] = b
    dentro = {p for g in gs if g["fase"] in cuadro for p in (g["b"], g["w"])}
    if not abierta and "pre" in fases and dentro:
        for g in gs:
            if g["fase"] is None and not {g["b"], g["w"]} <= dentro:
                g["fase"] = "pre"


def _secciones(con, conf, eid, gs, aviso, avisar):
    """Una sección por fase (por país o por grupo en las preliminares), de la final hacia abajo, en lugar de las que traían las fuentes.
    Las ocultas (corregidas a mano, duplicadas) se quedan sin sección. avisar: si lo que quede sin ordenar va a Audit (no en
    las ediciones antiguas ni antes de que empiece el cuadro)."""
    con.execute("UPDATE ar_games SET section_id = NULL WHERE edition_id = ?", (eid,))
    con.execute("DELETE FROM ar_sections WHERE edition_id = ?", (eid,))
    gs, grupos = [g for g in gs if g["visible"]], []
    for f in conf["fases"]:
        mias = [g for g in gs if g["fase"] == f["id"]]
        for ps in sorted({g["pais"] for g in mias}, key=lambda x: (x == "", x)) if f.get("por_pais") or f.get("por_grupo") else [None]:
            grupos.append((f["nombre"] + (f" · {ps}" if ps else ""), f, [g for g in mias if ps is None or g["pais"] == ps]))
    grupos.append(("Unsorted", {"nivel": "preliminar"}, [g for g in gs if g["fase"] is None]))
    for o, (nombre, f, mias) in enumerate(grupos):
        if not mias:
            continue
        sid = con.execute("INSERT INTO ar_sections (edition_id, event_name, ord, tipo) VALUES (?,?,?,?)",
                          (eid, nombre, o, "titulo" if f["nivel"] == "titulo" else f.get("tipo") or "cuadro")).lastrowid
        for i, g in enumerate(sorted(mias, key=lambda g: (g["date"] or "", g["id"]))):
            # la ronda: en el cuadro es la propia fase (la usan el campeón y el resumen «Now»); en una serie, el número de partida
            rd = f"Game {i + 1}" if f["nivel"] == "titulo" else g["rd"] or nombre if f.get("patron") else nombre if f["nivel"] == "principal" else g["rd"]
            if f.get("por_pais") and (not rd or pais(rd) or rd.lower() in ("result", "prelim", "preliminary")):
                rd = None                                     # «Korean qualifier», «Result»: no dicen qué ronda es
            con.execute("UPDATE ar_games SET section_id = ?, phase = '', ord = ?, nivel = ?, ronda = ? WHERE id = ?", (sid, i, f["nivel"], rd or None, g["id"]))
            if nombre == "Unsorted" and avisar:
                aviso("sin_fase", eid, g["id"], f"{g['date']} {g['bn']} – {g['wn']}: ninguna fuente dice su fase")


def _equipos(con, data_dir, info, ids):
    """Ligas por equipos: de la página de GtE de cada edición, sus equipos con sus jugadores, el puesto y el campeón (ar_teams,
    ar_team_members). Vale para cualquier torneo con «Team & Member», configurado o no."""
    con.execute("DELETE FROM ar_teams"); con.execute("DELETE FROM ar_team_members")
    for (torneo, ed), eid in info.get("ediciones", {}).items():
        p = os.path.join(data_dir, "gte", *torneo.split("/"), f"{ed}.html")
        if not os.path.exists(p):
            continue
        with open(p, encoding="utf-8", errors="replace") as f:
            d = gp.parse_equipos(f.read())
        if not d["equipos"]:
            continue
        juegan = {x for r in con.execute("SELECT black_id, white_id FROM ar_games WHERE edition_id = ?", (eid,)) for x in r}
        puesto = {t: i + 1 for i, t in enumerate(d["orden"])}
        for team, nombres in d["equipos"].items():
            con.execute("INSERT OR REPLACE INTO ar_teams VALUES (?,?,?,?)", (eid, team, puesto.get(team), int(team == d["campeon"])))
            for i, nom in enumerate(nombres):
                quien = ids(nom) & juegan or ids(nom)
                con.execute("INSERT INTO ar_team_members VALUES (?,?,?,?,?)", (eid, team, i, min(quien) if len(quien) == 1 else None, nom))


def _participantes(con, eid, gs, cuadro, data_dir, info, ids):
    """Los jugadores del cuadro (sin el campeón que espera) y los que GtE da como participantes."""
    gte = {}
    for (torneo, ed), e in info.get("ediciones", {}).items():
        p = os.path.join(data_dir, "gte", *torneo.split("/"), f"{ed}.html")
        if e == eid and os.path.exists(p):
            with open(p, encoding="utf-8", errors="replace") as f:
                datos = gp.parse_participantes(f.read())
            juegan = {x for g in gs for x in (g["b"], g["w"])}
            for nom, v in datos.items():
                quien = ids(nom) & juegan or ids(nom)         # homónimos: el que juega esta edición
                if len(quien) == 1:
                    gte[min(quien)] = dict(v, pais=pais(v["pais"]))
    nat = {}
    for g in [g for g in gs if g["fase"] in cuadro and g["fase"] != "titulo" and g["visible"]]:
        nat[g["b"]], nat[g["w"]] = g["nb"], g["nw"]
    for i in {i for i, v in gte.items() if v["pais"]} - set(nat):
        nat[i] = (con.execute("SELECT nationality FROM ar_players WHERE id = ?", (i,)).fetchone() or [None])[0]
    pre = {g["gana"] for g in gs if g["fase"] == "pre"}
    for i, code in nat.items():
        v = gte.get(i, {"pais": "", "forma": ""})
        forma = v["forma"] or ("qualified" if not gte and i in pre else None)
        con.execute("INSERT OR IGNORE INTO ar_participants VALUES (?,?,?,?)", (eid, i, v["pais"] or CODIGOS.get((code or "")[:2]), forma or None))


def _quien_sigue(gs, cuadro, fases, gana_segun):
    """Quien pierde una eliminatoria no juega la ronda siguiente. Si el que pierde sigue y el que gana no, el resultado está al
    revés: se le da la vuelta cuando además otra fuente dice que ganó el otro; si no, se devuelve como dudosa.
    gana_segun: {partida: ganadores según las otras fuentes}. Devuelve (corregidas, dudosas)."""
    orden, corregidas, dudosas = {f: i for i, f in enumerate(cuadro)}, [], []
    vis = [g for g in gs if g["visible"] and g["fase"] in orden]
    hasta = collections.defaultdict(int)
    for g in vis:
        for p in (g["b"], g["w"]):
            hasta[p] = max(hasta[p], orden[g["fase"]])
    veces = collections.Counter(frozenset((g["b"], g["w"])) for g in vis)
    for g in vis:
        if not g["gana"] or fases[g["fase"]].get("al_mejor_de") or veces[frozenset((g["b"], g["w"]))] > 1:
            continue
        pierde = g["w"] if g["gana"] == g["b"] else g["b"]
        if hasta[pierde] > orden[g["fase"]] >= hasta[g["gana"]]:
            if pierde in gana_segun.get(g["id"], ()):
                g["gana"], g["result"] = pierde, ("B" if pierde == g["b"] else "W") + g["result"][1:]
                corregidas.append(g)
            else:
                dudosas.append(g)
    return corregidas, dudosas


def _grupos(gs, fase):
    """La fase de grupos que sustituyó a la primera ronda: la última tanda de días seguidos con veinte partidas o más (los octavos
    y lo que sigue son muchas menos)."""
    con_dia = sorted((g for g in gs if g["visible"] and _dia(g["date"])), key=lambda g: g["date"])
    tandas = []
    for g in con_dia:
        if not tandas or (_dia(g["date"]) - _dia(tandas[-1][-1]["date"])).days > 3:
            tandas.append([])
        tandas[-1].append(g)
    for g in next((t for t in reversed(tandas) if len(t) >= 20), ()):
        g.update(fase=fase, dicen=None, pais="", rd="")


def _comprobar(eid, gs, fases, cuadro, abierta, aviso):
    """El cuadro: ni más partidas de las que caben, ni menos si ya se jugó la ronda siguiente, ni nadie que no ganara la anterior."""
    por = {f: [g for g in gs if g["fase"] == f] for f in cuadro}
    for k, f in enumerate(cuadro):
        esp = esperadas(fases[f])
        if not esp:
            continue
        n, nom = len(por[f]), fases[f]["nombre"]
        if f == "final" and not n and por.get("titulo") and {p for g in por["titulo"] for p in (g["b"], g["w"])} <= {g["gana"] for g in por.get("r4", ())}:
            continue                                          # sin campeón que espere: al título se llega desde las semifinales
        jugada = not abierta or any(por[x] for x in cuadro[k + 1:])
        if n > esp[1]:
            aviso("sobran", eid, None, f"{nom}: {n} partidas y caben {esp[1]}")
        elif n < esp[0] and jugada:
            aviso("faltan", eid, None, f"{nom}: {n} de {esp[0]}")
        if k and f != "titulo" and len(por[cuadro[k - 1]]) == cruces(cuadro[k - 1]):           # entera y sin nadie que entre después
            gano = {g["gana"] for g in por[cuadro[k - 1]]}
            for g in por[f]:
                if None not in gano and not {g["b"], g["w"]} <= gano:
                    aviso("cuadro", eid, g["id"], f"{g['date']} {g['bn']} – {g['wn']}, en {nom} sin ganar la ronda anterior")


def _entrenamientos(con, ids, kb, kb_torneos):
    """Partidas visibles que kifubara tiene como entrenamiento (mismos colores y ganador, ±7 días) y en ningún torneo oficial ±2 días."""
    ent = [r for r in kb if ENTRENAMIENTO.search(r["torneo"]) and r["torneo"] not in kb_torneos]
    if not ent:
        return
    oficial = collections.defaultdict(list)
    parejas = {pk for r in ent for pk in ids.parejas(r["negras"], r["blancas"])}
    for r in kb:
        if not ENTRENAMIENTO.search(r["torneo"]):
            for pk in ids.parejas(r["negras"], r["blancas"]) & parejas:
                oficial[pk].append(_dia(r["fecha"]))
    vistas = set()
    for r in ent:
        d, lado = _dia(r["fecha"]), (r.get("resultado") or "")[:1].upper()
        if not d or lado not in ("B", "W"):
            continue
        a, z = ((d + datetime.timedelta(days=k)).isoformat() for k in (-7, 7))
        for b in ids(r["negras"]):
            for w in ids(r["blancas"]):
                for gid, gd, eid, slug in con.execute("""SELECT g.id, substr(g.date, 1, 10), g.edition_id, e.tournament_slug FROM ar_games g
                        JOIN ar_editions e ON e.id = g.edition_id WHERE g.black_id = ? AND g.white_id = ? AND substr(g.date, 1, 10) BETWEEN ? AND ?
                        AND g.visible = 1 AND substr(UPPER(COALESCE(NULLIF(g.result, ''), g.result_text)), 1, 1) = ?""", (b, w, a, z, lado)).fetchall():
                    if gid in vistas or any(x and abs((x - _dia(gd)).days) <= 2 for x in oficial[frozenset((b, w))]):
                        continue
                    vistas.add(gid)
                    con.execute("INSERT INTO ar_warnings VALUES ('entrenamiento', ?, ?, ?, ?)", (slug, eid, gid, f"{gd} {r['negras']} – {r['blancas']}: kifubara, «{r['torneo']}»"))


def _jugadores_parecidos(con):
    """Jugadores que solo existen por GtE o kifubara y se escriben casi como uno que ya estaba."""
    n = collections.Counter()
    viejos = set()
    for b, w, f in con.execute("SELECT black_id, white_id, fuente FROM ar_games"):
        for p in (b, w):
            n[p] += 1
            if f not in ("gte", "kifubara"):
                viejos.add(p)
    nombres = dict(con.execute("SELECT id, name FROM ar_players"))
    conocidos = {}
    for p in viejos:
        if nombres.get(p):
            conocidos.setdefault(kg.norm(nombres[p]), nombres[p])
    lista = list(conocidos)
    for p in sorted(set(n) - viejos - {None}, key=lambda p: -n[p]):
        if re.search(r"\(\d+\)$", nombres[p]):                # «Shin Minjun (2)»: homónimo ya separado a mano
            continue
        cerca = difflib.get_close_matches(kg.norm(nombres[p]), lista, n=1, cutoff=0.85)
        if cerca:
            con.execute("INSERT INTO ar_warnings VALUES ('jugador_parecido', NULL, NULL, NULL, ?)", (f"{nombres[p]} ({n[p]} partidas) ¿es {conocidos[cerca[0]]}?",))
