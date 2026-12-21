#!/usr/bin/env python3
"""Catálogo v2, C2 (docs/WORKPLAN_CATALOGO.md): amplía el catálogo de kifumaster con Go to Everyone y kifubara.

Lo llama kifu_build.py al final de cada reconstrucción (si hay páginas de GtE en data/gte o índice de kifubara).
No descarga nada: trabaja con lo que ya dejaron gte_leer.py y kifubara_leer.py.

Qué hace, solo en los torneos seguidos:
  1. Cada partida de GtE (edición, fase, ronda, ganador, perdedor, resultado, fecha) se busca en el archivo (misma
     pareja y fecha ±1 día; o, si un nombre no se reconoce, el otro jugador en esa fecha en el mismo torneo).
     - Si está: se le anota el nivel (título / principal / preliminar final / preliminar) y sus fuentes.
     - Si no está: entra como partida nueva, en su torneo y edición (la del número de GtE; en la KBL, por temporada)
       y en una sección por fase de GtE. Si kifubara la tiene, su id es el uuid de kifubara sin guiones y su fuente
       kifubara (el SGF lo baja kifubara_bajar); si no, fuente GtE (el SGF, cuando el autor dé permiso).
  2. En los torneos seguidos que GtE no tiene (las ligas femeninas coreana y china), las partidas de kifubara que no
     estén en el archivo entran por fechas: en la edición cuyo intervalo las contiene (o la más reciente, si son
     posteriores a su comienzo), en una sección «kifubara», con la fase de kifubara_fases.txt.
Los colores: si el resultado es «B+…», el ganador llevaba negras; sin resultado, quedan sin saber (negras = ganador).
"""
import collections, csv, datetime, glob, hashlib, json, os, re, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import kifu_gogod as kg                                     # noqa: E402
import gte_parse as gp                                      # noqa: E402

GTE_TORNEOS = os.environ.get("GTE_TORNEOS", os.path.join(HERE, "gte_torneos.txt"))
IGUALES = os.environ.get("KIFU_IGUALES", os.path.join(HERE, "jugadores_iguales.txt"))
KB_TORNEOS = os.environ.get("KIFUBARA_TORNEOS", os.path.join(HERE, "kifubara_torneos.txt"))
KB_FASES = os.environ.get("KIFUBARA_FASES", os.path.join(HERE, "kifubara_fases.txt"))
FULL = re.compile(r"^\d{4}-\d{2}-\d{2}$")
ANOTADA = re.compile(r"(20\d\d-\d\d-\d\d)[-~,\d]* ?(?:Updated|Table was created|Page was created)")
TEMPORADA = re.compile(r"<h[1-3][^>]*>\s*((?:19|20)\d\d(?:-(?:19|20)\d\d)?)\s+[^<]*</h[1-3]>", re.I)   # «2007 Korean Baduk League»
NIVELES = ("titulo", "principal", "preliminar final", "preliminar")


def nivel_gte(fase):
    f = fase.lower()
    if "last preliminary" in f:
        return "preliminar final"
    if "preliminary" in f:
        return "preliminar"
    if f.startswith("title match"):
        return "titulo"
    return "principal"


def nivel_kifumaster(phase, section_event):
    """Nivel de una partida de kifumaster: por la fase y el nombre de la sección («… Title Match»)."""
    p = (phase or "").lower()
    if not p:
        return "titulo" if "title match" in (section_event or "").lower() else "principal"
    if "final preliminary" in p:
        return "preliminar final"
    return "preliminar"


def read_kb_torneos(path=KB_TORNEOS):
    """kifubara_torneos.txt → {nombre en kifubara: (slug, seguido)} (solo los que van a un torneo)."""
    out = {}
    if not os.path.exists(path):
        return out
    for line in open(path, encoding="utf-8-sig"):
        line = line.split("#", 1)[0].rstrip()
        if " = " not in line:
            continue
        ev, act = (x.strip() for x in line.split(" = ", 1))
        seguido = act.endswith("; seguido")
        act = act.replace("; seguido", "").strip()
        if act in ("ignorar", "?") or act.startswith("nuevo:"):
            continue
        out[ev] = (act.replace("promover:", "").strip(), seguido)
    return out


def read_kb_fases(path=KB_FASES):
    rules = []
    if os.path.exists(path):
        for line in open(path, encoding="utf-8-sig"):
            if line.startswith("#") or "=>" not in line:
                continue
            a, b = line.rsplit("=>", 1)
            rules.append((re.compile(a.strip(), re.I), b.strip()))
    return rules


def kb_phase(rules, ronda):
    ph = next((b for a, b in rules if a.search(ronda or "")), "(principal)")
    if ph == "(principal)":
        return "", "principal"
    if ph == "(título)":
        return "", "titulo"
    return ph, ("preliminar final" if ph == "Final Preliminary" else "preliminar")


def day(s):
    try:
        return datetime.date.fromisoformat((s or "")[:10])
    except ValueError:
        return None


def ed_number(label):
    m = re.match(r"^(\d+)", label or "")
    return int(m.group(1)) if m else None


MIN_EN_CURSO = 5                     # partidas para que una edición más nueva que la de GtE cuente como en curso…
RECENT_EN_CURSO = 60                 # …o, con menos, si alguna es de los últimos 60 días (las primeras preliminares)


def _en_curso_por_defecto(con):
    """Edición en curso de los seguidos: la de GtE salvo que haya otra más nueva con al menos MIN_EN_CURSO partidas
    o con alguna de los últimos RECENT_EN_CURSO días (GtE pasa a la siguiente cuando acaba el título; las
    preliminares de la nueva ya se juegan); sin GtE, la más reciente que cumpla eso. Una más nueva con pocas partidas
    y antiguas suele ser una partida con la edición mal puesta: la auditoría lo avisa (S4)."""
    if "en_curso" not in {r[1] for r in con.execute("PRAGMA table_info(ar_tournaments)")}:
        return
    recent = (datetime.date.today() - datetime.timedelta(days=RECENT_EN_CURSO)).isoformat()
    for slug, cur in con.execute("SELECT slug, en_curso FROM ar_tournaments WHERE seguido = 1").fetchall():
        eds = con.execute("""SELECT e.id, (SELECT COUNT(*) FROM ar_games g WHERE g.edition_id = e.id AND g.visible = 1),
                                    (SELECT MAX(substr(g.date, 1, 10)) FROM ar_games g WHERE g.edition_id = e.id AND g.visible = 1)
                             FROM ar_editions e WHERE e.tournament_slug = ? ORDER BY e.ord""", (slug,)).fetchall()
        if not eds:
            continue
        pos = {eid: i for i, (eid, _, _) in enumerate(eds)}
        big = next((eid for eid, n, last in eds if n >= MIN_EN_CURSO or (n and last and last >= recent)), eds[0][0])
        if cur is None or pos.get(big, 99) < pos.get(cur, 99):
            con.execute("UPDATE ar_tournaments SET en_curso = ? WHERE slug = ?", (big, slug))


def _anios(mmdd, ref, creada):
    """«06-20» → sus fechas posibles, la mejor primero. ref: la última fecha que da la página; creada: cuándo se hizo la tabla. La
    página va unos días por detrás de las partidas, y la tabla se hace cuando ya se ha jugado alguna."""
    out = []
    for y in (ref.year + 1, ref.year, ref.year - 1):
        x = day(f"{y}-{mmdd}")
        if x:
            out.append(x)
    cabe = [x for x in out if creada and creada - datetime.timedelta(days=60) <= x <= ref + datetime.timedelta(days=31)]
    antes = [x for x in out if x <= ref + datetime.timedelta(days=1)]
    orden = [x for x in cabe if x in antes] + cabe + antes
    return [x.isoformat() for x in dict.fromkeys(orden)]


def juntar_jugadores(con, path=IGUALES, warn=print):
    """jugadores_iguales.txt: «<el que se queda> = <el que sobra>». kifumaster tiene a algunos jugadores en dos fichas, escritos de dos
    formas. Sus partidas y alias pasan a una; si con eso una partida sale dos veces, se oculta la que sobra (la que no tiene SGF)."""
    n, tocadas = 0, set()
    pid = lambda x: (con.execute("SELECT id FROM ar_players WHERE name = ?", (x,)).fetchone() or (None,))[0]
    for bueno, sobra in kg.read_alias_file(path):
        a, b = pid(bueno), pid(sobra)
        if not b:
            continue                                          # la fuente ya lo ha arreglado, o ya no sale
        if not a:
            warn(f"{os.path.basename(path)}: no hay ningún {bueno}")
            continue
        tocadas |= {r[0] for r in con.execute("SELECT id FROM ar_games WHERE ? IN (black_id, white_id)", (b,))}
        for c in ("black_id", "white_id"):
            con.execute(f"UPDATE ar_games SET {c} = ? WHERE {c} = ?", (a, b))
        con.execute("INSERT OR IGNORE INTO ar_player_aliases SELECT alias, ?, script FROM ar_player_aliases WHERE player_id = ?", (a, b))
        con.execute("DELETE FROM ar_player_aliases WHERE player_id = ?", (b,))
        con.execute("DELETE FROM ar_players WHERE id = ?", (b,))
        n += 1
    for g in sorted(tocadas):
        otra = con.execute("""SELECT o.id, o.has_sgf, g.has_sgf FROM ar_games g JOIN ar_games o ON o.id <> g.id AND o.edition_id = g.edition_id AND o.date = g.date
            AND o.black_id = g.black_id AND o.white_id = g.white_id AND COALESCE(o.result, '') = COALESCE(g.result, '') AND o.visible = 1
            WHERE g.id = ? AND g.visible = 1 AND length(g.date) = 10""", (g,)).fetchone()
        if otra:
            con.execute("UPDATE ar_games SET visible = 0 WHERE id = ?", (otra[0] if otra[2] and not otra[1] else g,))
    return n


def ampliar(con, data_dir, lists_dir, warn, today=None, info=None):
    """Amplía el catálogo (la base abierta en con). Devuelve un diccionario de recuentos. Si se pasa info (un dict), deja en
    él lo que necesita competiciones.py: «etiquetas» {partida: (fase, ronda) de GtE}, «ganadores» {partida: el de GtE}, «ediciones» {(torneo de GtE, edición):
    edición del archivo} y «avisos» [(tipo, torneo, edición, partida, detalle)] para la auditoría."""
    stats = collections.Counter()
    info = {} if info is None else info
    etiquetas, ganadores, avisos = info.setdefault("etiquetas", {}), info.setdefault("ganadores", {}), info.setdefault("avisos", [])
    gte_dir = os.path.join(data_dir, "gte")
    kb_path = os.path.join(data_dir, "kifubara", "games.tsv")
    estado_p = os.path.join(gte_dir, "estado.json")
    kbt = read_kb_torneos()
    tcols = {r[1] for r in con.execute("PRAGMA table_info(ar_tournaments)")}
    if "seguido" in tcols:                                    # torneos seguidos (kifubara_torneos.txt, «; seguido»)
        for slug in {v[0] for v in kbt.values() if v[1]}:
            stats["seguidos"] += con.execute("UPDATE ar_tournaments SET seguido = 1 WHERE slug = ? AND kind <> 'otros'", (slug,)).rowcount
    if not os.path.exists(estado_p) and not os.path.exists(kb_path):
        _en_curso_por_defecto(con)
        return stats
    cur = con.execute("PRAGMA table_info(ar_games)")
    cols = {r[1] for r in cur}
    for c, t in (("nivel", "TEXT"), ("fuente", "TEXT"), ("kifubara", "TEXT"), ("gte", "TEXT"), ("ronda", "TEXT")):
        if c not in cols:
            con.execute(f"ALTER TABLE ar_games ADD COLUMN {c} {t}")
    if "tipo" not in {r[1] for r in con.execute("PRAGMA table_info(ar_sections)")}:
        con.execute("ALTER TABLE ar_sections ADD COLUMN tipo TEXT")

    # nivel de todas las partidas de kifumaster
    for gid, ph, ev in con.execute("SELECT g.id, g.phase, s.event_name FROM ar_games g LEFT JOIN ar_sections s ON s.id = g.section_id").fetchall():
        con.execute("UPDATE ar_games SET nivel = ?, fuente = COALESCE(fuente, 'kifumaster') WHERE id = ?", (nivel_kifumaster(ph, ev), gid))

    nx = [os.path.join(data_dir, "gogod", "NamesXML.xml")] + sorted(glob.glob(os.path.join(data_dir, "gogod", "*", "NamesXML.xml")))
    cands = kg.read_names_xml(next((x for x in nx if os.path.exists(x)), nx[0]))
    resolve = kg.player_resolver(con, cands, kg.read_alias_file(kg.ALIAS_FILE))
    pid_by_name = dict((n, i) for i, n in con.execute("SELECT id, name FROM ar_players"))
    cache = {}

    def ids(name):
        if name not in cache:
            cache[name] = frozenset(resolve(name)) if name else frozenset()
        return cache[name]

    def key(name):
        r = ids(name)
        return r if r else frozenset({"n:" + kg.norm(kg.strip_marks(name or ""))})

    def pairs(a, b):
        return {frozenset((x, y)) for x in key(a) for y in key(b)}

    def player_id(name):
        r = ids(name)
        if pid_by_name.get(name) in r:                       # «Lin Xinchen» (errata) no puede llevarse las partidas del Chen Linxin de verdad
            return pid_by_name[name]
        if r:
            return min(r)
        if name not in pid_by_name:
            pid_by_name[name] = con.execute("INSERT INTO ar_players (name) VALUES (?)", (name,)).lastrowid
            con.execute("INSERT OR IGNORE INTO ar_player_aliases VALUES (?,?,?)", (name, pid_by_name[name], "canonical"))
        return pid_by_name[name]

    # índices del archivo y de kifubara
    ar_pair, ar_one = collections.defaultdict(list), collections.defaultdict(list)
    ar_dia = collections.defaultdict(list)                    # lo mismo sin el año: (pareja, «MM-DD», torneo, edición) → (id, fecha)
    ar_ed = {}                                                # id → (torneo, número de edición) para elegir el año de «MM-DD»
    for gid, d, b, w, slug, lab in con.execute("""SELECT g.id, g.date, g.black_id, g.white_id, e.tournament_slug, e.label FROM ar_games g
                                             JOIN ar_editions e ON e.id = g.edition_id WHERE g.date IS NOT NULL"""):
        if b and w and d and len(d) >= 10:
            ar_ed[gid] = (slug, ed_number(lab))
            ar_pair[(frozenset((b, w)), d[:10])].append(gid)
            ar_dia[(frozenset((b, w)), d[5:10]) + ar_ed[gid]].append((gid, d[:10]))
            ar_one[(slug, b, d[:10])].append(gid); ar_one[(slug, w, d[:10])].append(gid)
    kb = []
    if os.path.exists(kb_path):
        with open(kb_path, encoding="utf-8") as f:
            for r in csv.DictReader(f, delimiter="\t"):
                if r.get("fecha") and r.get("negras") and r.get("blancas"):
                    kb.append(r)
    kb_pair, kb_torneo = collections.defaultdict(list), collections.defaultdict(list)
    for r in kb:
        for pk in pairs(r["negras"], r["blancas"]):
            kb_pair[(pk, r["fecha"][:10])].append(r)
            if r["torneo"] in kbt:
                kb_torneo[(kbt[r["torneo"]][0], pk)].append(r)

    def near(d, ks=(0, -1, 1)):
        dd = day(d)
        return [(dd + datetime.timedelta(days=k)).isoformat() for k in ks] if dd else []

    claimed_ar, claimed_kb = set(), set()                     # una partida del archivo o de kifubara casa con UNA de GtE

    def find_ar(slug, a, b, d, ks=(0, -1, 1)):
        for ds in near(d, ks):
            for pk in pairs(a, b):
                for gid in ar_pair.get((pk, ds), ()):
                    if gid not in claimed_ar:
                        return gid
        known = [x for x in (a, b) if ids(x)]
        if len(known) == 1:                                   # un nombre sin reconocer: el otro, ese día, en ese torneo
            for ds in near(d, ks):
                for p in ids(known[0]):
                    hit = [x for x in ar_one.get((slug, p, ds), ()) if x not in claimed_ar]
                    if len(hit) == 1:
                        return hit[0]
        return None

    def find_kb(a, b, d, ks=(0, -1, 1), slug=None):
        """slug: si kifubara la pone en otro de nuestros torneos, no es esta (los mismos dos, un año después, en el Judan)."""
        for ds in near(d, ks):
            for pk in pairs(a, b):
                for r in kb_pair.get((pk, ds), ()):
                    if r["uuid"] not in claimed_kb and (not slug or kbt.get(r["torneo"], (slug,))[0] == slug):
                        return r
        return None

    # ediciones del archivo por torneo
    eds_by_t = collections.defaultdict(list)
    for eid, slug, eslug, label, d0, d1, o in con.execute(
            "SELECT id, tournament_slug, slug, label, date_from, date_to, ord FROM ar_editions"):
        eds_by_t[slug].append(dict(id=eid, slug=eslug, label=label, d0=d0, d1=d1, ord=o))
    tname = dict(con.execute("SELECT slug, name FROM ar_tournaments"))
    sec_cache = {}

    def section(eid, name, tipo=None):
        k = (eid, name)
        if k not in sec_cache:
            row = con.execute("SELECT id FROM ar_sections WHERE edition_id = ? AND event_name = ?", (eid, name)).fetchone()
            if row:
                sec_cache[k] = row[0]
            else:
                o = con.execute("SELECT COALESCE(MAX(ord), -1) + 1 FROM ar_sections WHERE edition_id = ?", (eid,)).fetchone()[0]
                sec_cache[k] = con.execute("INSERT INTO ar_sections (edition_id, event_name, ord, tipo) VALUES (?,?,?,?)", (eid, name, o, tipo)).lastrowid
        return sec_cache[k]
    tipo_votes = collections.defaultdict(collections.Counter)   # sección de kifumaster → tipos de GtE de sus partidas

    def new_edition(slug, number, d):
        eslug = str(number)
        e = next((x for x in eds_by_t[slug] if x["slug"] == eslug), None)
        if e:
            return e
        o = min([x["ord"] for x in eds_by_t[slug]], default=0) - 1   # la más reciente, la primera
        eid = con.execute("INSERT INTO ar_editions (tournament_slug, slug, label, game_count, date_from, date_to, ord) VALUES (?,?,?,?,?,?,?)",
                          (slug, eslug, eslug, 0, d, d, o)).lastrowid
        e = dict(id=eid, slug=eslug, label=eslug, d0=d, d1=d, ord=o)
        eds_by_t[slug].append(e)
        stats["ediciones_nuevas"] += 1
        return e

    def fill_result(gid, winner_name, res):
        """Resultado que falta (los de «otros» no lo traen): ganador por nombre, color el nuestro, el resto («R», «3.5») de la fuente."""
        r = (res or "").strip()
        if not re.match(r"^[BW]\+", r, re.I):
            return
        row = con.execute("SELECT black_id, white_id, result, result_text, sgf_path FROM ar_games WHERE id = ?", (gid,)).fetchone()
        if not row or (row[2] or "").strip():
            return
        w = ids(winner_name)
        side = "B" if row[0] in w and row[1] not in w else "W" if row[1] in w and row[0] not in w else None
        if side is None:
            stats["resultado_sin_casar_ganador"] += 1
            return
        m = re.match(r"\s*(black|white) wins", row[3] or "", re.I)
        if m and m.group(1)[0].upper() != side:               # el catálogo dice otro ganador: decide el SGF; sin él, la fuente
            h = _sgf_head(os.path.join(lists_dir, *row[4].split("/"))) if row[4] else {}
            s = re.match(r"\s*([BW])\+", h.get("RE", ""), re.I)
            s = s.group(1).upper() if s else None
            if s and (row[1] in ids(h.get("PB"))) and row[0] not in ids(h.get("PB")):
                s = "W" if s == "B" else "B"                  # el SGF tiene los colores al revés que nosotros
            stats["ganador_distinto"] += 1
            warn(f"{gid}: ganador distinto: {res} gana {winner_name}, catálogo «{row[3]}», SGF {h.get('RE') or 'no hay'}"
                 f" → {'el del SGF' if s and s != side else 'la fuente'}")
            avisos.append(("ganador", None, None, gid, f"fuente {res} {winner_name} · catálogo «{row[3]}» · SGF {h.get('RE') or 'no hay'}"))
            if s and s != side:
                return                                        # el resultado lo pone results_from_sgf
        con.execute("UPDATE ar_games SET result = ? WHERE id = ?", (side + "+" + r[2:], gid))
        stats["resultados_completados"] += 1

    existing = {r[0] for r in con.execute("SELECT id FROM ar_games")}
    vis_slug = {r[0] for r in con.execute("SELECT slug FROM ar_tournaments WHERE kind <> 'otros'")}

    uuids = set()

    def add_game(gid, slug, e, sec_name, phase, nv, winner, loser, res, d, fuente, kb_uuid, gte_kifu, rnd, tipo=None, sid=None):
        if gid in existing or kb_uuid and kb_uuid in uuids:    # la de GtE que ya tenía SGF conserva su id: por el uuid se ve que es la misma
            return False
        black, white = (winner, loser) if not res or res.upper().startswith("B") else (loser, winner)
        rel = f"{slug}/{e['slug']}/{gid}.sgf"
        has = os.path.exists(os.path.join(lists_dir, *rel.split("/")))
        sid = sid or section(e["id"], sec_name, tipo)
        o = con.execute("SELECT COALESCE(MAX(ord), -1) + 1 FROM ar_games WHERE section_id = ?", (sid,)).fetchone()[0]
        now = datetime.datetime.now().astimezone().isoformat(timespec="seconds")
        con.execute("""INSERT INTO ar_games (id, event_name, date, black_id, white_id, result, result_text, edition_id, section_id,
                       phase, ord, has_sgf, sgf_path, visible, first_seen, nivel, fuente, kifubara, gte, ronda)
                       VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (gid, f"{tname.get(slug, slug)} — {sec_name}" + (f" — {rnd}" if rnd else ""), d, player_id(black), player_id(white),
                     res or None, None, e["id"], sid, phase, o, int(has), rel, 1, now, nv, fuente, kb_uuid, gte_kifu, rnd or None))
        existing.add(gid)
        uuids.add(kb_uuid)
        stats["nuevas_" + fuente] += 1
        stats["nuevas_con_sgf"] += has
        return True

    # ── 1) Go to Everyone ──
    gte_map = {}
    if os.path.exists(GTE_TORNEOS):
        for line in open(GTE_TORNEOS, encoding="utf-8-sig"):
            line = line.split("#", 1)[0].strip()
            if "=" in line:
                a, b = (x.strip() for x in line.split("=", 1))
                gte_map[a] = b
    estado = json.load(open(estado_p, encoding="utf-8")) if os.path.exists(estado_p) else {}
    ed_map = {}                                               # (país/torneo de GtE, edición de GtE) → edición del archivo
    gte_cur = {}                                              # torneo del archivo → (edición en curso, fecha de la última partida que da GtE)
    for torneo, st in sorted(estado.items()):
        slug = gte_map.get(torneo) or st.get("slug")
        if slug not in vis_slug:
            warn(f"GtE {torneo}: el torneo {slug!r} no está (o está oculto) en el archivo; se salta")
            continue
        cc, code = torneo.split("/", 1)
        for ed, ficha in sorted(st.get("ediciones", {}).items(), key=lambda x: int(x[0])):
            f = os.path.join(gte_dir, cc, code, f"{ed}.html")
            if not os.path.exists(f):
                continue
            pagina = open(f, encoding="utf-8", errors="replace").read()
            _, games = gp.parse_page(pagina)
            fulls = [g["fecha"] for g in games if FULL.match(g["fecha"])]
            notas = [day(x) for x in ANOTADA.findall(pagina) if day(x)]          # «2025-10-01 Table was created.», «2025-12-04,05 Updated.»
            ref = max([*map(day, fulls), *notas], default=None) or day(ficha.get("modificada") or ficha.get("leida", ""))
            ref = ref or (today or datetime.date.today())
            resolved = []
            for g in games:
                d, ar, kbr = g["fecha"], None, None
                if FULL.match(d):
                    pass
                elif re.match(r"^\d{2}-\d{2}$", d):
                    opts = _anios(d, ref, min(notas) if notas else None)
                    d = opts[0] if opts else ""
                    # el año: el de una partida de la pareja ese día (±1) en la edición del archivo con el mismo número;
                    # si no, el primero en el que la jugaron (una liga se repite cada año con los mismos jugadores)
                    hits = [x for x in opts if find_ar(slug, g["ganador"], g["perdedor"], x) or find_kb(g["ganador"], g["perdedor"], x, slug=slug)]
                    same = [x for x in hits if ar_ed.get(find_ar(slug, g["ganador"], g["perdedor"], x)) == (slug, int(ed))]
                    if same or hits:
                        d = (same or hits)[0]
                else:
                    d = ""
                resolved.append([g, d, None, None])
            # casar: primero las de la misma fecha exacta y luego ±1 día, sin repetir partida (en una final a tres
            # partidas en días seguidos, la del día 10 no puede quedarse con la del 9)
            for ks in ((0,), (-1, 1)):
                for item in resolved:
                    g, d = item[0], item[1]
                    if not d:
                        continue
                    if item[2] is None:
                        item[2] = find_ar(slug, g["ganador"], g["perdedor"], d, ks)
                        if item[2]:
                            claimed_ar.add(item[2])
                    if item[3] is None:
                        item[3] = find_kb(g["ganador"], g["perdedor"], d, ks, slug)
                        if item[3]:
                            claimed_kb.add(item[3]["uuid"])
            # GtE se equivoca a veces de año (la previa de la Ing 9, en 2023 y fue en 2020): la misma pareja el mismo día y mes, en esta
            # edición del archivo, es la misma partida
            for item in resolved:
                g, d = item[0], item[1]
                if d and item[2] is None and not item[3]:
                    otra = [(x, f) for pk in pairs(g["ganador"], g["perdedor"]) for x, f in ar_dia.get((pk, d[5:10], slug, int(ed)), ()) if x not in claimed_ar]
                    if len(otra) == 1:
                        item[1], item[2] = otra[0][1], otra[0][0]
                        claimed_ar.add(otra[0][0])
            resolved = [tuple(x) for x in resolved]
            # edición del archivo para esta edición de GtE: la de sus partidas ya conocidas; si no, la del mismo número
            votes = collections.Counter()
            for g, d, ar, kbr in resolved:
                if ar:
                    row = con.execute("SELECT e.id FROM ar_games g JOIN ar_editions e ON e.id = g.edition_id WHERE g.id = ? AND e.tournament_slug = ?", (ar, slug)).fetchone()
                    if row:
                        votes[row[0]] += 1
            e = None
            if votes:
                eid = votes.most_common(1)[0][0]
                e = next(x for x in eds_by_t[slug] if x["id"] == eid)
            else:
                e = next((x for x in eds_by_t[slug] if ed_number(x["label"]) == int(ed) or ed_number(x["slug"]) == int(ed)), None)
                tmp = TEMPORADA.search(pagina)                 # las ligas con nombre de temporada: «2007», «2025-2026», como en el archivo
                if tmp and any(x["label"] == tmp.group(1) for x in eds_by_t[slug]):
                    e = next(x for x in eds_by_t[slug] if x["label"] == tmp.group(1))
                dates = sorted(d for _, d, _, _ in resolved if d)
                seasons = eds_by_t[slug] and re.match(r"^\d{4}-\d{4}$", eds_by_t[slug][0]["label"] or "")
                if e is None and seasons and dates:            # ligas por temporada (KBL): «2026-2027»
                    y = int(dates[0][:4]) - (int(dates[0][5:7]) < 9)
                    lab = f"{y}-{y + 1}"
                    e = next((x for x in eds_by_t[slug] if x["label"] == lab), None) or new_edition(slug, lab, dates[0])
                elif e is None and not seasons:
                    e = new_edition(slug, int(ed), dates[0] if dates else None)
            if e is None:
                warn(f"GtE {torneo} {ed}: no sé a qué edición del archivo corresponde; se salta")
                continue
            # liga por equipos: GtE pone a toda la jornada la fecha en que empieza (o la prevista, si se aplazó) y kifumaster la de
            # cada partida. La misma pareja, con los mismos colores y ganador, a menos de cinco semanas, es la misma (la vuelta es más tarde)
            if any(g["tipo"] == "equipos" for g, *_ in resolved):
                libres = collections.defaultdict(list)
                for x, f, b, w, r in con.execute("SELECT id, substr(date, 1, 10), black_id, white_id, result FROM ar_games WHERE edition_id = ? AND visible = 1 AND length(date) >= 10", (e["id"],)):
                    if x not in claimed_ar and re.match(r"[BW]\+", r or ""):
                        libres[(b, w, r[0])].append((x, f))
                for i, (g, d, ar, kbr) in enumerate(resolved):
                    if ar or kbr or g["tipo"] != "equipos" or not d or not re.match(r"[BW]\+", g["resultado"] or ""):
                        continue
                    c = g["resultado"][0]
                    otra = {y for a in ids(g["ganador"]) for b in ids(g["perdedor"]) for y in libres.get((a, b, c) if c == "B" else (b, a, c), ())
                            if y[0] not in claimed_ar and abs((day(y[1]) - day(d)).days) <= 35}
                    if len(otra) == 1:
                        x, f = otra.pop()
                        claimed_ar.add(x)
                        resolved[i] = (g, f, x, None)
                    elif not otra:                            # lo mismo con kifubara, en la temporada en curso
                        n, b = (g["ganador"], g["perdedor"]) if c == "B" else (g["perdedor"], g["ganador"])
                        otra = {r["uuid"]: r for pk in pairs(n, b) for r in kb_torneo.get((slug, pk), ()) if r["uuid"] not in claimed_kb and (r["resultado"] or "")[:1] == c
                                and day(r["fecha"]) and abs((day(r["fecha"]) - day(d)).days) <= 35 and key(r["negras"]) & key(n) and key(r["blancas"]) & key(b)}
                        if len(otra) == 1:
                            uuid, r = otra.popitem()
                            claimed_kb.add(uuid)
                            resolved[i] = (g, r["fecha"][:10], None, r)
            ed_map[(torneo, str(ed))] = e["id"]
            if str(ed) == str(st.get("en_curso", "")):
                gte_cur[slug] = (e, max((x[1] for x in resolved if x[1]), default=(ficha.get("modificada") or ficha.get("leida") or "")[:10]))
                cerrada = 1 if str(st.get("edicion_campeon", "")) == str(ed) else 0
                con.execute("UPDATE ar_tournaments SET en_curso = ?, gte_en_curso = ?, gte_cerrada = ? WHERE slug = ?", (e["id"], e["id"], cerrada, slug))
            fase_sec = collections.defaultdict(collections.Counter)   # fase de GtE → (sección, fase) de sus partidas ya en el archivo
            for g, d, ar, kbr in resolved:
                nv = nivel_gte(g["fase"])
                if ar:
                    etiquetas[ar] = (g["fase"], g["ronda"])
                    ganadores[ar] = g["ganador"]
                    con.execute("UPDATE ar_games SET nivel = ?, gte = COALESCE(gte, ?), kifubara = COALESCE(kifubara, ?), ronda = COALESCE(ronda, ?) WHERE id = ?",
                                (nv, g["kifu"] or None, kbr["uuid"] if kbr else None, g["ronda"] or None, ar))
                    fill_result(ar, g["ganador"], g["resultado"])
                    sid, ph, eid_ = con.execute("SELECT section_id, phase, edition_id FROM ar_games WHERE id = ?", (ar,)).fetchone()
                    if sid is not None:
                        tipo_votes[sid][g["tipo"]] += 1
                        if eid_ == e["id"]:
                            fase_sec[g["fase"]][(sid, ph)] += 1
                    stats["anotadas"] += 1
            # las nuevas van a la sección (y fase) del archivo donde están las de su misma fase de GtE; si no hay, a una
            # sección nueva con el nombre de la fase de GtE (así la serie por el título no se parte en dos)
            for g, d, ar, kbr in resolved:
                if ar:
                    continue
                nv = nivel_gte(g["fase"])
                if not g["ganador"] or not g["perdedor"] or not d:
                    stats["gte_incompletas"] += 1
                    continue
                gid, fuente = hashlib.md5(f"gte|{torneo}|{ed}|{g['kifu'] or (g['ganador'], g['perdedor'], d, g['fase'])}".encode()).hexdigest(), "gte"
                if kbr:
                    # si ya se bajó con el id de GtE (kifubara la publicó o se reconoció su nombre después), lo conserva:
                    # con el id nuevo, su SGF quedaría suelto y se volvería a bajar
                    kid, fuente = kbr["uuid"].replace("-", "").lower(), "kifubara"
                    sgf = lambda x: os.path.exists(os.path.join(lists_dir, slug, e["slug"], x + ".sgf"))
                    if sgf(kid) or not sgf(gid):
                        gid = kid
                phase = g["fase"] if nv == "preliminar" else ("Final Preliminary" if nv == "preliminar final" else "")
                to = fase_sec[g["fase"]].most_common(1)[0][0] if fase_sec[g["fase"]] else None
                if to:
                    phase = to[1] if to[1] is not None else phase
                add_game(gid, slug, e, g["fase"], phase, nv, g["ganador"], g["perdedor"], g["resultado"], d, fuente,
                         kbr["uuid"] if kbr else None, g["kifu"] or None, g["ronda"], g["tipo"], sid=to[0] if to else None)
                etiquetas[gid] = (g["fase"], g["ronda"])
        # campeón vigente según GtE (solo para comprobar el nuestro: /archive/audit)
        if st.get("campeon"):
            cid = min(ids(st["campeon"])) if ids(st["campeon"]) else None
            con.execute("UPDATE ar_tournaments SET gte_campeon = ?, gte_campeon_id = ?, gte_edicion_campeon = ? WHERE slug = ?",
                        (st["campeon"], cid, str(st.get("edicion_campeon") or ""), slug))

    info["ediciones"] = ed_map
    claimed_ar.clear(); claimed_kb.clear()                   # lo de «una con una» es solo para casar GtE
    stats["agenda"] = load_agenda(con, gte_dir, gte_map, ed_map, warn)

    # ── 2) kifubara, en los seguidos sin GtE; y en los que tienen GtE, desde su última partida ──
    # (GtE va por detrás, y la fecha en que tocó la página no dice hasta dónde llega: la World Go Immortal 2, «2026-12-18»
    # sin ninguna partida del cuadro. Por eso se mira la fecha de la última partida que da). Esas
    # van a la edición en curso de GtE, a la sección con partidas de su mismo nivel (la del título, por ejemplo);
    # cuando GtE se ponga al día, la suya casa con esta por fecha y jugadores y no se duplica.
    with_gte = set(gte_map.values())
    rules = read_kb_fases()

    def sec_of_level(eid, nv):
        row = con.execute("""SELECT section_id, phase FROM ar_games WHERE edition_id = ? AND nivel = ? AND section_id IS NOT NULL
                             GROUP BY section_id, phase ORDER BY COUNT(*) DESC, MAX(date) DESC LIMIT 1""", (eid, nv)).fetchone()
        return row
    for r in kb:
        m = kbt.get(r["torneo"])
        if not m or not m[1] or m[0] not in vis_slug:
            continue
        slug, d = m[0], r["fecha"][:10]
        if m[0] in with_gte:
            cur = gte_cur.get(slug)
            if not cur or not cur[1] or d < cur[1]:
                continue                                      # GtE ya llega a esa fecha: manda GtE
            if find_ar(slug, r["negras"], r["blancas"], d):
                stats["kifubara_ya_en_archivo"] += 1
                continue
            if not ids(r["negras"]) or not ids(r["blancas"]):
                stats["kifubara_tras_gte_nombre_desconocido"] += 1   # cuando GtE la liste no casaría con esta: se duplicaría
                avisos.append(("jugador_desconocido", slug, cur[0]["id"], None, f"{d} {r['negras']} – {r['blancas']} (kifubara): falta un alias"))
                continue
            e = cur[0]
            phase, nv = kb_phase(rules, r.get("ronda", ""))
            to = sec_of_level(e["id"], nv)
            res = r.get("resultado", "")
            w, l = (r["negras"], r["blancas"]) if res.upper().startswith("B") or not res else (r["blancas"], r["negras"])
            if add_game(r["uuid"].replace("-", "").lower(), slug, e, "kifubara", to[1] if to and to[1] is not None else phase,
                        nv, w, l, res, d, "kifubara", r["uuid"], None, r.get("ronda", ""), "kifubara", sid=to[0] if to else None):
                stats["kifubara_tras_gte"] += 1
            continue
        if find_ar(slug, r["negras"], r["blancas"], d):
            stats["kifubara_ya_en_archivo"] += 1
            continue
        eds = [x for x in eds_by_t[slug] if x["d0"]]
        inside = [x for x in eds if x["d0"] <= d <= (x["d1"] or x["d0"])]
        if inside:
            e = min(inside, key=lambda x: x["ord"])
        else:
            later = [x for x in eds if x["d0"] <= d]
            e = min(later, key=lambda x: x["ord"]) if later else None
            if e and e["d1"] and day(d) and day(e["d1"]) and (day(d) - day(e["d1"])).days > 200:
                e = None                                      # demasiado lejos: probablemente una temporada nueva
        if e is None:
            stats["kifubara_sin_edicion"] += 1
            continue
        phase, nv = kb_phase(rules, r.get("ronda", ""))
        res = r.get("resultado", "")
        w, l = (r["negras"], r["blancas"]) if res.upper().startswith("B") or not res else (r["blancas"], r["negras"])
        add_game(r["uuid"].replace("-", "").lower(), slug, e, "kifubara", phase, nv, w, l, res, d, "kifubara", r["uuid"], None,
                 r.get("ronda", ""), "kifubara")

    # resultados que faltan en los seguidos (los de «otros» no traen resultado): de kifubara
    for gid, d, bn, wn in con.execute("""SELECT g.id, g.date, pb.name, pw.name FROM ar_games g JOIN ar_editions e ON e.id = g.edition_id
            JOIN ar_tournaments t ON t.slug = e.tournament_slug JOIN ar_players pb ON pb.id = g.black_id JOIN ar_players pw ON pw.id = g.white_id
            WHERE t.seguido = 1 AND g.visible = 1 AND COALESCE(g.result, '') = '' AND g.date IS NOT NULL""").fetchall():
        kbr = find_kb(bn, wn, d[:10])
        if kbr:
            res = (kbr.get("resultado") or "").strip()
            fill_result(gid, kbr["negras"] if res.upper().startswith("B") else kbr["blancas"], res)

    # tipo de las secciones de kifumaster: el que más dan las partidas de GtE que casan con ellas
    for sid, votes in tipo_votes.items():
        con.execute("UPDATE ar_sections SET tipo = ? WHERE id = ? AND tipo IS NULL", (votes.most_common(1)[0][0], sid))
    _en_curso_por_defecto(con)

    # recuentos de las ediciones y torneos tocados
    con.execute("""UPDATE ar_editions SET game_count = (SELECT COUNT(*) FROM ar_games g WHERE g.edition_id = ar_editions.id),
                   date_from = (SELECT MIN(date) FROM ar_games g WHERE g.edition_id = ar_editions.id),
                   date_to = (SELECT MAX(date) FROM ar_games g WHERE g.edition_id = ar_editions.id)
                   WHERE id IN (SELECT DISTINCT edition_id FROM ar_games WHERE fuente IN ('gte', 'kifubara'))""")
    return stats


PERMANENT_KB = {"http 400", "http 404", "http 410", "no es SGF"}   # kifubara no la tiene de verdad


def kifubara_fallidas(data_dir):
    """uuids que kifubara_bajar no pudo bajar porque kifubara no las tiene (404, no es SGF…): pasan a GtE."""
    path = os.path.join(data_dir, "kifubara", "descargas.tsv")
    last = {}
    if os.path.exists(path):
        for line in open(path, encoding="utf-8"):
            p = line.rstrip("\n").split("\t")
            if len(p) >= 4 and p[0] != "cuando":
                last[p[2].lower()] = p[3]
    return {u for u, st in last.items() if st in PERMANENT_KB}


def write_gte_lists(con, lists_dir, data_dir):
    """gte.txt en cada carpeta de edición: lo que hay que bajar de Go to Everyone (lo lee gte_bajar.py).
    Entra una partida si tiene kifu en GtE, no tiene SGF y kifubara no la va a dar: sin uuid de kifubara, o con uno
    que kifubara_bajar ya pidió y kifubara no tiene. Kifubara primero, GtE para lo que falte (decisión de Victor).
    Línea: <id> <país/kifu de GtE> <fecha> <negras> - <blancas>. Los gte.txt que se quedan vacíos se borran.
    Devuelve {torneo: partidas}."""
    if "gte" not in {r[1] for r in con.execute("PRAGMA table_info(ar_games)")}:
        return {}
    cc_by_slug = {}
    if os.path.exists(GTE_TORNEOS):
        for line in open(GTE_TORNEOS, encoding="utf-8-sig"):
            line = line.split("#", 1)[0].strip()
            if "=" in line:
                a, b = (x.strip() for x in line.split("=", 1))
                cc_by_slug.setdefault(b, a.split("/", 1)[0])
    failed = kifubara_fallidas(data_dir)
    rows = con.execute("""SELECT g.id, g.gte, g.kifubara, g.date, pb.name, pw.name, e.tournament_slug, e.slug, g.sgf_path
                          FROM ar_games g JOIN ar_editions e ON e.id = g.edition_id
                          LEFT JOIN ar_players pb ON pb.id = g.black_id LEFT JOIN ar_players pw ON pw.id = g.white_id
                          WHERE g.visible = 1 AND g.gte IS NOT NULL AND g.gte <> ''
                          ORDER BY e.tournament_slug, e.slug, g.date, g.id""").fetchall()
    by_dir = collections.defaultdict(list)
    count = collections.Counter()
    for gid, kifu, kbu, d, bn, wn, slug, eslug, rel in rows:
        rel = rel or f"{slug}/{eslug}/{gid}.sgf"
        if os.path.exists(os.path.join(lists_dir, *rel.split("/"))):
            continue
        if kbu and kbu.lower() not in failed:
            continue
        cc = cc_by_slug.get(slug)
        if not cc:
            continue
        by_dir[os.path.join(lists_dir, slug, eslug)].append(f"{gid} {cc}/{kifu} {d or '-'} {bn or '?'} - {wn or '?'}")
        count[slug] += 1
    for d, dirs, files in os.walk(lists_dir):
        if "gte.txt" in files and d not in by_dir:
            os.remove(os.path.join(d, "gte.txt"))
    for d, lines in by_dir.items():
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, "gte.txt"), "w", encoding="utf-8", newline="\n") as f:
            f.write("# partidas para bajar de Go to Everyone (gte_bajar.py); lo rehace kifu_build en cada pasada\n")
            f.write("\n".join(lines) + "\n")
    return dict(count)


RE_TAG = re.compile(rb"\b(RE|PB|PW)\[((?:\\.|[^\]])*)\]")
NO_WINNER = re.compile(r"^(void|0|draw|jigo|\?)", re.I)


def _sgf_head(path, size=6000):
    try:
        with open(path, "rb") as f:
            head = f.read(size)
    except OSError:
        return {}
    out = {}
    for k, v in RE_TAG.findall(head):
        k = k.decode()
        if k not in out:
            for enc in ("utf-8", "gb18030", "latin-1"):
                try:
                    out[k] = v.decode(enc).strip()
                    break
                except UnicodeDecodeError:
                    continue
    return out


def results_from_sgf(con, lists_dir, data_dir, stats):
    """Resultado que falta, sacado del propio SGF (RE[]): las partidas de «otros» y las que GtE/kifubara no casaron.
    El ganador se busca por nombre (PB/PW; si el nombre trae chino delante, también la parte latina) y el color es el
    nuestro; si no se reconoce a ninguno de los dos, no se toca. «Void», empate («0», «Draw», «Jigo») se guardan tal cual."""
    rows = con.execute("""SELECT g.id, g.sgf_path, g.black_id, g.white_id FROM ar_games g
                          WHERE g.visible = 1 AND COALESCE(g.result, '') = '' AND g.sgf_path IS NOT NULL""").fetchall()
    if not rows:
        return
    nx = [os.path.join(data_dir, "gogod", "NamesXML.xml")] + sorted(glob.glob(os.path.join(data_dir, "gogod", "*", "NamesXML.xml")))
    resolve = kg.player_resolver(con, kg.read_names_xml(next((x for x in nx if os.path.exists(x)), nx[0])), kg.read_alias_file(kg.ALIAS_FILE))
    cache = {}

    def ids(name):
        if name not in cache:
            got = set(resolve(name)) if name else set()
            latin = re.sub(r"^[^A-Za-z]+", "", name or "")
            if latin and latin != name:
                got |= set(resolve(latin))
            cache[name] = got
        return cache[name]

    for gid, rel, b, w in rows:
        path = os.path.join(lists_dir, *rel.split("/"))
        if not os.path.exists(path):
            continue
        h = _sgf_head(path)
        r = h.get("RE", "")
        if not r:
            continue
        if NO_WINNER.match(r):
            con.execute("UPDATE ar_games SET result = ? WHERE id = ?", (r, gid))
            stats["resultados_sgf_sin_ganador"] += 1
            continue
        m = re.match(r"^([BW])\+(.*)$", r, re.I)
        if not m:
            stats["resultados_sgf_raros"] += 1
            continue
        win_sgf = h.get("PB") if m.group(1).upper() == "B" else h.get("PW")
        lose_sgf = h.get("PW") if m.group(1).upper() == "B" else h.get("PB")
        wi, li = ids(win_sgf), ids(lose_sgf)
        if (b in wi and w not in wi) or (w in li and b not in li):
            side = "B"
        elif (w in wi and b not in wi) or (b in li and w not in li):
            side = "W"
        else:
            stats["resultados_sgf_sin_casar"] += 1
            continue
        con.execute("UPDATE ar_games SET result = ? WHERE id = ?", (side + "+" + m.group(2).strip(), gid))
        stats["resultados_sgf"] += 1


def results_from_text(con, stats):
    """Lo último que queda para el resultado: el texto largo de kifumaster («Black wins by 2.5 points»). Los torneos que
    eran de «otros» solo traen ese. Donde hay los dos, el ganador coincide casi siempre (5 distintos de 115.691, 20-dic)."""
    for gid, txt in con.execute("SELECT id, result_text FROM ar_games WHERE COALESCE(result, '') = '' AND result_text <> ''").fetchall():
        m = re.match(r"(black|white) wins(?: (?:by|on) (?:(resignation)|(time)|(forfeit)|([\d.]+) (point|stone)s?))?$", txt.strip(), re.I)
        if not m:
            continue
        fin = "R" if m.group(2) else "T" if m.group(3) else "F" if m.group(4) else (m.group(5) or "") + ("子" if (m.group(6) or "").lower() == "stone" else "")
        con.execute("UPDATE ar_games SET result = ? WHERE id = ?", (m.group(1)[0].upper() + "+" + fin, gid))
        stats["resultados_texto"] += 1


def aplicar_finales(con, corr):
    """Lo último de la pasada, que nada lo pise: «resultado» (el resultado puesto a mano) y «sin_sgf» (el SGF era de otra partida:
    la partida se queda sin él; kifu_build aparta el fichero y no lo vuelve a pedir). Vienen del botón Fix (arreglos.py)."""
    for gid, ops in corr.items():
        for op, val in ops:
            if op == "resultado" and val:
                con.execute("UPDATE ar_games SET result = ? WHERE id = ?", (val, gid))
            elif op == "sin_sgf":
                con.execute("UPDATE ar_games SET has_sgf = 0 WHERE id = ?", (gid,))


def apply_corrections(con, corr, kifumaster_ids, warn, diferir=False):
    """La parte de correcciones.txt que va después de ampliar: el nivel (de cualquier partida) y, para las partidas que
    creó este módulo (GtE, kifubara), ocultar y cambiar jugador. Mover de edición solo vale para las de kifumaster.
    Devuelve las que aún no existen: competiciones puede traerlas después (una final de kifubara), y entonces se vuelven a pasar."""
    faltan = {}
    def pid(name):
        row = con.execute("SELECT player_id FROM ar_player_aliases WHERE alias = ?", (name,)).fetchone() or \
            con.execute("SELECT id FROM ar_players WHERE name = ?", (name,)).fetchone()
        if row:
            return row[0]
        p = con.execute("INSERT INTO ar_players (name) VALUES (?)", (name,)).lastrowid
        con.execute("INSERT OR IGNORE INTO ar_player_aliases VALUES (?,?,?)", (name, p, "canonical"))
        return p
    for gid, ops in corr.items():
        if not con.execute("SELECT 1 FROM ar_games WHERE id = ?", (gid,)).fetchone():
            if not diferir:
                warn(f"correcciones.txt: {gid} no está en el catálogo; se ignora")
            faltan[gid] = ops
            continue
        mine = gid not in kifumaster_ids
        for op, val in ops:
            if op == "nivel":
                con.execute("UPDATE ar_games SET nivel = ? WHERE id = ?", (val, gid))
            elif not mine:
                continue                                       # ya lo hizo kifu_build
            elif op == "ocultar":
                con.execute("UPDATE ar_games SET visible = 0 WHERE id = ?", (gid,))
            elif op in ("negras", "blancas"):
                con.execute(f"UPDATE ar_games SET {'black_id' if op == 'negras' else 'white_id'} = ? WHERE id = ?", (pid(val), gid))
            elif op == "->":
                warn(f"correcciones.txt: {gid} es del catálogo v2 (GtE/kifubara): no se puede mover de edición")
    return faltan


UNTIL = re.compile(r"\s*\(until (\d{4}-\d{2}-\d{2})\)\s*$", re.I)
LINK = re.compile(r"^/news/([a-z]{2})/([^/]+)/(\d+)/?$", re.I)


def load_agenda(con, gte_dir, gte_map, ed_map, warn):
    """data/gte/agenda/*.json (lo lee gte_leer) → ar_events, solo de los torneos seguidos. La edición del archivo: la
    que casó con esa edición de GtE al leer sus páginas; si no (una edición futura), la del mismo número, si existe."""
    if "ar_events" not in {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}:
        return 0
    seg = {r[0] for r in con.execute("SELECT slug FROM ar_tournaments WHERE seguido = 1")}
    by_num = {}
    for eid, slug, lab, eslug in con.execute("SELECT id, tournament_slug, label, slug FROM ar_editions"):
        for x in (ed_number(lab), ed_number(eslug)):
            if x is not None:
                by_num.setdefault((slug, x), eid)
    seen, n = set(), 0
    for f in sorted(glob.glob(os.path.join(gte_dir, "agenda", "*.json"))):
        try:
            days = json.load(open(f, encoding="utf-8"))
        except ValueError:
            warn(f"calendario de GtE ilegible: {f}")
            continue
        for day_ in days if isinstance(days, list) else []:
            d = str(day_.get("date") or "")[:10]
            if not FULL.match(d):
                continue
            for it in day_.get("items") or []:
                m = LINK.match(str(it.get("link") or ""))
                if not m:
                    continue
                torneo, ed = f"{m.group(1).lower()}/{m.group(2)}", m.group(3)
                slug = gte_map.get(torneo)
                if slug not in seg:
                    continue
                name = str(it.get("name") or "").strip()
                u = UNTIL.search(name)
                key = (d, slug, name)
                if key in seen:
                    continue
                seen.add(key)
                con.execute("INSERT INTO ar_events (date, until, tournament_slug, edition_id, gte_edition, name, link) VALUES (?,?,?,?,?,?,?)",
                            (d, u.group(1) if u else None, slug, ed_map.get((torneo, ed)) or by_num.get((slug, int(ed))), ed,
                             UNTIL.sub("", name), it.get("link")))
                n += 1
    return n
