"""Competiciones configuradas (docs/WORKPLAN_COMPETICIONES.md): un JSON por torneo en kifumaster/competiciones/.

aplicar() la llama kifu_build después de ampliar el catálogo. En cada torneo configurado pone cada partida en su fase y
rehace sus secciones (una por fase y, en las preliminares, una por país); rellena ar_phases, ar_tournament_names,
ar_tournament_info y ar_participants; y deja en ar_warnings lo que hay que mirar (lo enseña Audit). Los torneos sin
configurar no se tocan. Si una competición falla, se queda como estaba y se avisa: no para la pasada diaria.

La fase de una partida, por orden: GtE, lo que digan las otras fuentes, el propio cuadro (quien ganó la ronda anterior
está en la siguiente) y, antes de que empiece el cuadro, la preliminar de su país. Si nada lo aclara, «Unsorted».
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
  min_partidas INTEGER, max_partidas INTEGER, PRIMARY KEY (tournament_slug, fase));
CREATE TABLE IF NOT EXISTS ar_participants (                          -- quién juega el cuadro: forma = qualified | seed | NULL
  edition_id INTEGER NOT NULL, player_id INTEGER NOT NULL, pais TEXT, forma TEXT, PRIMARY KEY (edition_id, player_id));
CREATE TABLE IF NOT EXISTS ar_warnings (                              -- lo que Audit enseña (los tipos, en AVISOS de server/archive_follow.py)
  tipo TEXT NOT NULL, tournament_slug TEXT, edition_id INTEGER, game_id TEXT, detalle TEXT NOT NULL);
"""


# ── configuración y reglas de nombres ──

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
    return conf


def pais(texto):
    return next((p for p, rx in PAISES if re.search(rx, texto or "", re.I)), "")


def sin_edicion(nombre):
    """«2nd Shinhan Bank Cup», «2026 Shinhan Bank Cup», «제2회 신한은행배» → el nombre sin el número ni el año."""
    return re.sub(r"\s+", " ", EDICION.sub("", nombre or "")).strip()


def _tamano(conf, n):
    """Fase del cuadro en la que quedan n jugadores."""
    f = "final" if n == 2 else f"r{n}"
    return f if f in {x["id"] for x in conf["fases"]} else None


def clasificar(conf, fuente, seccion, ronda):
    """(fase, país, ronda dentro de la fase), o (None, "", "") si no se sabe. Nunca se adivina: «Round 1» fuera de GtE
    puede ser del cuadro o de una preliminar."""
    seccion, ronda = (seccion or "").strip(), (ronda or "").strip()
    for t in conf.get("traducciones", []):                   # lo configurado a mano, antes que las reglas comunes
        if t.get("fuente", fuente) == fuente and t["ronda"].lower() == ronda.lower():
            return t["fase"], t.get("pais", "") or pais(seccion), ronda
    ids = {x["id"] for x in conf["fases"]}
    texto = f"{seccion} {ronda}"
    if PRELIMINAR.search(texto):
        return ("pre", pais(texto), ronda) if "pre" in ids else (None, "", "")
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
    """(mínimo, máximo) de partidas de una fase, o None si no se sabe (preliminares, ligas)."""
    if fase.get("al_mejor_de"):
        n = fase["al_mejor_de"]
        return n // 2 + 1, n
    return (fase["partidas"], fase["partidas"]) if fase.get("partidas") else None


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
    _jugadores_parecidos(con)
    n["avisos"] = con.execute("SELECT COUNT(*) FROM ar_warnings").fetchone()[0]
    return n


def _una(con, conf, data_dir, info, ids, kb, pg, kb_torneos):
    slug = conf["torneo"]
    aviso = lambda tipo, eid, gid, txt: con.execute("INSERT INTO ar_warnings VALUES (?,?,?,?,?)", (tipo, slug, eid, gid, txt))
    cols = ("id", "date", "b", "w", "result", "eid", "event", "phase", "ronda", "kifubara", "nb", "nw", "bn", "wn", "visible")
    games = [dict(zip(cols, r)) for r in con.execute("""SELECT g.id, substr(g.date, 1, 10), g.black_id, g.white_id, g.result, g.edition_id,
        g.event_name, g.phase, g.ronda, g.kifubara, pb.nationality, pw.nationality, pb.name, pw.name, g.visible
        FROM ar_games g JOIN ar_editions e ON e.id = g.edition_id LEFT JOIN ar_players pb ON pb.id = g.black_id
        LEFT JOIN ar_players pw ON pw.id = g.white_id WHERE e.tournament_slug = ? ORDER BY g.date, g.id""", (slug,))]
    etiquetas = _etiquetar(con, conf, games, info, ids, kb, pg, kb_torneos, aviso)
    fases = {f["id"]: f for f in conf["fases"]}
    cuadro = [f["id"] for f in reversed(conf["fases"]) if f["nivel"] != "preliminar"]          # de la primera ronda a la final
    for i, f in enumerate(conf["fases"]):
        lo, hi = esperadas(f) or (None, None)
        con.execute("INSERT INTO ar_phases VALUES (?,?,?,?,?,?,?)", (slug, f["id"], f["nombre"], f["nivel"], i, lo, hi))
    _ficha(con, conf)

    por_ed = collections.defaultdict(list)
    for g in games:
        g["gana"] = g["b"] if (g["result"] or "").upper().startswith("B+") else g["w"] if (g["result"] or "").upper().startswith("W+") else None
        g["fase"], g["pais"], g["rd"] = None, "", ""
        for fu, sec, rd in etiquetas[g["id"]]:
            fase, ps, r = clasificar(conf, fu, sec, rd)
            if fase:
                g.update(fase=fase, pais=ps, rd=r)
                break
        por_ed[g["eid"]].append(g)
    abiertas = {r[0] for r in con.execute("SELECT en_curso FROM ar_tournaments WHERE slug = ? AND COALESCE(gte_cerrada, 0) = 0", (slug,))}
    for eid, gs in por_ed.items():
        _deducir(gs, cuadro, fases)
        _secciones(con, conf, eid, gs, aviso)
        dias = [g["date"] for g in gs if g["visible"] and g["date"]]
        if dias:                                              # las fechas de kifumaster cuentan también las que hemos quitado
            con.execute("UPDATE ar_editions SET date_from = ?, date_to = ? WHERE id = ?", (min(dias), max(dias), eid))
        _participantes(con, eid, gs, cuadro, data_dir, info, ids)
        _comprobar(eid, [g for g in gs if g["visible"]], fases, cuadro, eid in abiertas, aviso)
    return len(games)


def _etiquetar(con, conf, games, info, ids, kb, pg, kb_torneos, aviso):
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
    por_uuid = {g["kifubara"]: g["id"] for g in games if g["kifubara"]}
    usadas, ajenos = set(por_uuid.values()), collections.Counter()
    fechas = {d for _, d in idx}
    for r in kb:
        if r["torneo"] in mios:
            gid = por_uuid.get(r["uuid"]) or casar([r["negras"]], [r["blancas"]], r["fecha"], usadas)
            if gid:
                out[gid].append(("kifubara", "", r.get("ronda") or ""))
        elif parecido and parecido.search(r["torneo"]):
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
            if iguales >= 2 or parecido and parecido.search(" ".join([en, *(str(x) for x in i18n.values())])):
                ajenos[("playgo", en)] += len(partidas)
    for (fu, n), k in sorted(ajenos.items()):
        aviso("nombre_nuevo", None, None, f"{fu}: «{n}» ({k} partidas) ¿es esta competición?")
    for g in games:
        out[g["id"]].append(("archivo", " ".join(x for x in (g["phase"], g["event"]) if x), g["ronda"] or ""))
        if " — " not in (g["event"] or ""):                   # los nuestros («World Go Immortal — Preliminary…») no son un nombre
            nombre("kifumaster", g["event"])
    nombre("nuestro", conf["nombre"], "en")
    nombre("nuestro", conf.get("nombre_local"))
    for n in conf.get("otros_nombres", []):
        nombre("otros", n)
    return out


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


def _deducir(gs, cuadro, fases):
    """Las que ninguna fuente aclara. Antes de que empiece el cuadro: preliminar, del país de los dos (si no coinciden, del
    único que ya tiene preliminar). Con el cuadro en marcha: si los dos ganaron la misma ronda, están en la siguiente."""
    ini = min((g["date"] for g in gs if g["fase"] in cuadro and g["date"]), default=None)
    con_pre = {g["pais"] for g in gs if g["fase"] == "pre" and g["pais"]}
    for g in gs:
        paises = {CODIGOS.get((x or "")[:2]) for x in (g["nb"], g["nw"])}
        comun = paises if len(paises) == 1 else paises & con_pre
        comun = next(iter(comun)) if len(comun) == 1 else None
        if g["fase"] is None and "pre" in fases and ini and g["date"] and g["date"] < ini and comun:
            g.update(fase="pre", pais=comun)
        elif g["fase"] == "pre" and not g["pais"] and comun:
            g["pais"] = comun
    for a, b in zip(cuadro, cuadro[1:]):
        gano = {g["gana"]: g["date"] for g in gs if g["fase"] == a and g["gana"]}
        for g in gs:
            if g["fase"] is None and g["b"] in gano and g["w"] in gano and (g["date"] or "") > max(gano[g["b"]] or "", gano[g["w"]] or ""):
                g["fase"] = b


def _secciones(con, conf, eid, gs, aviso):
    """Una sección por fase (por país en las preliminares), de la final hacia abajo, en lugar de las que traían las fuentes.
    Las ocultas (corregidas a mano, duplicadas) se quedan sin sección."""
    con.execute("UPDATE ar_games SET section_id = NULL WHERE edition_id = ?", (eid,))
    con.execute("DELETE FROM ar_sections WHERE edition_id = ?", (eid,))
    gs, grupos = [g for g in gs if g["visible"]], []
    for f in conf["fases"]:
        mias = [g for g in gs if g["fase"] == f["id"]]
        for ps in sorted({g["pais"] for g in mias}, key=lambda x: (x == "", x)) if f.get("por_pais") else [None]:
            grupos.append((f["nombre"] + (f" · {ps}" if ps else ""), f, [g for g in mias if ps is None or g["pais"] == ps]))
    grupos.append(("Unsorted", {"nivel": "preliminar"}, [g for g in gs if g["fase"] is None]))
    for o, (nombre, f, mias) in enumerate(grupos):
        if not mias:
            continue
        sid = con.execute("INSERT INTO ar_sections (edition_id, event_name, ord, tipo) VALUES (?,?,?,?)",
                          (eid, nombre, o, "titulo" if f["nivel"] == "titulo" else "cuadro")).lastrowid
        for i, g in enumerate(sorted(mias, key=lambda g: (g["date"] or "", g["id"]))):
            # la ronda: en el cuadro es la propia fase (la usan el campeón y el resumen «Now»); en una serie, el número de partida
            rd = f"Game {i + 1}" if f["nivel"] == "titulo" else nombre if f["nivel"] == "principal" else g["rd"]
            if f.get("por_pais") and (not rd or pais(rd) or rd.lower() in ("result", "prelim", "preliminary")):
                rd = None                                     # «Korean qualifier», «Result»: no dicen qué ronda es
            con.execute("UPDATE ar_games SET section_id = ?, phase = '', ord = ?, nivel = ?, ronda = ? WHERE id = ?", (sid, i, f["nivel"], rd or None, g["id"]))
            if nombre == "Unsorted":
                aviso("sin_fase", eid, g["id"], f"{g['date']} {g['bn']} – {g['wn']}: ninguna fuente dice su fase")


def _participantes(con, eid, gs, cuadro, data_dir, info, ids):
    """Los jugadores de la primera ronda y los que GtE da como participantes."""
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
    primera = [g for g in gs if cuadro and g["fase"] == cuadro[0] and g["visible"]]
    for g in primera:
        nat[g["b"]], nat[g["w"]] = g["nb"], g["nw"]
    for i in {i for i, v in gte.items() if v["pais"]} - set(nat):
        nat[i] = (con.execute("SELECT nationality FROM ar_players WHERE id = ?", (i,)).fetchone() or [None])[0]
    pre = {g["gana"] for g in gs if g["fase"] == "pre"}
    for i, code in nat.items():
        v = gte.get(i, {"pais": "", "forma": ""})
        forma = v["forma"] or ("qualified" if not gte and i in pre else None)
        con.execute("INSERT OR IGNORE INTO ar_participants VALUES (?,?,?,?)", (eid, i, v["pais"] or CODIGOS.get((code or "")[:2]), forma or None))


def _comprobar(eid, gs, fases, cuadro, abierta, aviso):
    """El cuadro: ni más partidas de las que caben, ni menos si ya se jugó la ronda siguiente, ni nadie que no ganara la anterior."""
    por = {f: [g for g in gs if g["fase"] == f] for f in cuadro}
    for k, f in enumerate(cuadro):
        esp = esperadas(fases[f])
        if not esp:
            continue
        n, nom = len(por[f]), fases[f]["nombre"]
        jugada = not abierta or any(por[x] for x in cuadro[k + 1:])
        if n > esp[1]:
            aviso("sobran", eid, None, f"{nom}: {n} partidas y caben {esp[1]}")
        elif n < esp[0] and jugada:
            aviso("faltan", eid, None, f"{nom}: {n} de {esp[0]}")
        if k and len(por[cuadro[k - 1]]) == (esperadas(fases[cuadro[k - 1]]) or (None,))[0]:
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
