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
KB_TORNEOS = os.environ.get("KIFUBARA_TORNEOS", os.path.join(HERE, "kifubara_torneos.txt"))
KB_FASES = os.environ.get("KIFUBARA_FASES", os.path.join(HERE, "kifubara_fases.txt"))
FULL = re.compile(r"^\d{4}-\d{2}-\d{2}$")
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


def ampliar(con, data_dir, lists_dir, warn, today=None):
    """Amplía el catálogo (la base abierta en con). Devuelve un diccionario de recuentos."""
    stats = collections.Counter()
    gte_dir = os.path.join(data_dir, "gte")
    kb_path = os.path.join(data_dir, "kifubara", "games.tsv")
    estado_p = os.path.join(gte_dir, "estado.json")
    if not os.path.exists(estado_p) and not os.path.exists(kb_path):
        return stats
    cur = con.execute("PRAGMA table_info(ar_games)")
    cols = {r[1] for r in cur}
    for c, t in (("nivel", "TEXT"), ("fuente", "TEXT"), ("kifubara", "TEXT"), ("gte", "TEXT")):
        if c not in cols:
            con.execute(f"ALTER TABLE ar_games ADD COLUMN {c} {t}")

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
        if r:
            return min(r)
        if name not in pid_by_name:
            pid_by_name[name] = con.execute("INSERT INTO ar_players (name) VALUES (?)", (name,)).lastrowid
            con.execute("INSERT OR IGNORE INTO ar_player_aliases VALUES (?,?,?)", (name, pid_by_name[name], "canonical"))
        return pid_by_name[name]

    # índices del archivo y de kifubara
    ar_pair, ar_one = collections.defaultdict(list), collections.defaultdict(list)
    for gid, d, b, w, slug in con.execute("""SELECT g.id, g.date, g.black_id, g.white_id, e.tournament_slug FROM ar_games g
                                             JOIN ar_editions e ON e.id = g.edition_id WHERE g.date IS NOT NULL"""):
        if b and w and d and len(d) >= 10:
            ar_pair[(frozenset((b, w)), d[:10])].append(gid)
            ar_one[(slug, b, d[:10])].append(gid); ar_one[(slug, w, d[:10])].append(gid)
    kb = []
    if os.path.exists(kb_path):
        with open(kb_path, encoding="utf-8") as f:
            for r in csv.DictReader(f, delimiter="\t"):
                if r.get("fecha") and r.get("negras") and r.get("blancas"):
                    kb.append(r)
    kb_pair = collections.defaultdict(list)
    for r in kb:
        for pk in pairs(r["negras"], r["blancas"]):
            kb_pair[(pk, r["fecha"][:10])].append(r)

    def near(d):
        dd = day(d)
        return [(dd + datetime.timedelta(days=k)).isoformat() for k in (0, -1, 1)] if dd else []

    def find_ar(slug, a, b, d):
        for ds in near(d):
            for pk in pairs(a, b):
                if ar_pair.get((pk, ds)):
                    return ar_pair[(pk, ds)][0]
        known = [x for x in (a, b) if ids(x)]
        if len(known) == 1:                                   # un nombre sin reconocer: el otro, ese día, en ese torneo
            for ds in near(d):
                for p in ids(known[0]):
                    hit = ar_one.get((slug, p, ds))
                    if hit and len(hit) == 1:
                        return hit[0]
        return None

    def find_kb(a, b, d):
        for ds in near(d):
            for pk in pairs(a, b):
                if kb_pair.get((pk, ds)):
                    return kb_pair[(pk, ds)][0]
        return None

    # ediciones del archivo por torneo
    eds_by_t = collections.defaultdict(list)
    for eid, slug, eslug, label, d0, d1, o in con.execute(
            "SELECT id, tournament_slug, slug, label, date_from, date_to, ord FROM ar_editions"):
        eds_by_t[slug].append(dict(id=eid, slug=eslug, label=label, d0=d0, d1=d1, ord=o))
    tname = dict(con.execute("SELECT slug, name FROM ar_tournaments"))
    sec_cache = {}

    def section(eid, name):
        k = (eid, name)
        if k not in sec_cache:
            row = con.execute("SELECT id FROM ar_sections WHERE edition_id = ? AND event_name = ?", (eid, name)).fetchone()
            if row:
                sec_cache[k] = row[0]
            else:
                o = con.execute("SELECT COALESCE(MAX(ord), -1) + 1 FROM ar_sections WHERE edition_id = ?", (eid,)).fetchone()[0]
                sec_cache[k] = con.execute("INSERT INTO ar_sections (edition_id, event_name, ord) VALUES (?,?,?)", (eid, name, o)).lastrowid
        return sec_cache[k]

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

    existing = {r[0] for r in con.execute("SELECT id FROM ar_games")}
    vis_slug = {r[0] for r in con.execute("SELECT slug FROM ar_tournaments WHERE kind <> 'otros'")}

    def add_game(gid, slug, e, sec_name, phase, nv, winner, loser, res, d, fuente, kb_uuid, gte_kifu, rnd):
        if gid in existing:
            return False
        black, white = (winner, loser) if not res or res.upper().startswith("B") else (loser, winner)
        rel = f"{slug}/{e['slug']}/{gid}.sgf"
        has = os.path.exists(os.path.join(lists_dir, *rel.split("/")))
        sid = section(e["id"], sec_name)
        o = con.execute("SELECT COALESCE(MAX(ord), -1) + 1 FROM ar_games WHERE section_id = ?", (sid,)).fetchone()[0]
        now = datetime.datetime.now().astimezone().isoformat(timespec="seconds")
        con.execute("""INSERT INTO ar_games (id, event_name, date, black_id, white_id, result, result_text, edition_id, section_id,
                       phase, ord, has_sgf, sgf_path, visible, first_seen, nivel, fuente, kifubara, gte)
                       VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (gid, f"{tname.get(slug, slug)} — {sec_name}" + (f" — {rnd}" if rnd else ""), d, player_id(black), player_id(white),
                     res or None, None, e["id"], sid, phase, o, int(has), rel, 1, now, nv, fuente, kb_uuid, gte_kifu))
        existing.add(gid)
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
    for torneo, st in sorted(estado.items()):
        slug = gte_map.get(torneo) or st.get("slug")
        if slug not in vis_slug:
            warn(f"GtE {torneo}: el torneo {slug!r} no está (o está oculto) en el archivo; se salta")
            continue
        cc, code = torneo.split("/", 1)
        for ed, info in sorted(st.get("ediciones", {}).items(), key=lambda x: int(x[0])):
            f = os.path.join(gte_dir, cc, code, f"{ed}.html")
            if not os.path.exists(f):
                continue
            _, games = gp.parse_page(open(f, encoding="utf-8", errors="replace").read())
            fulls = [g["fecha"] for g in games if FULL.match(g["fecha"])]
            ref = day(max(fulls)) if fulls else day(info.get("modificada") or info.get("leida", ""))
            ref = ref or (today or datetime.date.today())
            resolved = []
            for g in games:
                d, ar, kbr = g["fecha"], None, None
                if FULL.match(d):
                    ar, kbr = find_ar(slug, g["ganador"], g["perdedor"], d), find_kb(g["ganador"], g["perdedor"], d)
                elif re.match(r"^\d{2}-\d{2}$", d):
                    opts = []
                    for y in (ref.year, ref.year - 1):
                        try:
                            x = datetime.date(y, int(d[:2]), int(d[3:]))
                        except ValueError:
                            continue
                        if x <= ref + datetime.timedelta(days=1):
                            opts.append(x.isoformat())
                    d = opts[0] if opts else ""
                    for x in opts:
                        a_, k_ = find_ar(slug, g["ganador"], g["perdedor"], x), find_kb(g["ganador"], g["perdedor"], x)
                        if a_ or k_:
                            d, ar, kbr = x, a_, k_
                            break
                else:
                    d = ""
                resolved.append((g, d, ar, kbr))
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
            for g, d, ar, kbr in resolved:
                nv = nivel_gte(g["fase"])
                if ar:
                    con.execute("UPDATE ar_games SET nivel = ?, gte = COALESCE(gte, ?), kifubara = COALESCE(kifubara, ?) WHERE id = ?",
                                (nv, g["kifu"] or None, kbr["uuid"] if kbr else None, ar))
                    stats["anotadas"] += 1
                    continue
                if not g["ganador"] or not g["perdedor"] or not d:
                    stats["gte_incompletas"] += 1
                    continue
                if kbr:
                    gid, fuente = kbr["uuid"].replace("-", "").lower(), "kifubara"
                else:
                    gid = hashlib.md5(f"gte|{torneo}|{ed}|{g['kifu'] or (g['ganador'], g['perdedor'], d, g['fase'])}".encode()).hexdigest()
                    fuente = "gte"
                phase = g["fase"] if nv == "preliminar" else ("Final Preliminary" if nv == "preliminar final" else "")
                add_game(gid, slug, e, g["fase"], phase, nv, g["ganador"], g["perdedor"], g["resultado"], d, fuente,
                         kbr["uuid"] if kbr else None, g["kifu"] or None, g["ronda"])

    # ── 2) kifubara, en los seguidos sin GtE ──
    kbt = read_kb_torneos()
    with_gte = set(gte_map.values())
    rules = read_kb_fases()
    for r in kb:
        m = kbt.get(r["torneo"])
        if not m or not m[1] or m[0] in with_gte or m[0] not in vis_slug:
            continue
        slug, d = m[0], r["fecha"][:10]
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
        add_game(r["uuid"].replace("-", "").lower(), slug, e, "kifubara", phase, nv, w, l, res, d, "kifubara", r["uuid"], None, r.get("ronda", ""))

    # recuentos de las ediciones y torneos tocados
    con.execute("""UPDATE ar_editions SET game_count = (SELECT COUNT(*) FROM ar_games g WHERE g.edition_id = ar_editions.id),
                   date_from = (SELECT MIN(date) FROM ar_games g WHERE g.edition_id = ar_editions.id),
                   date_to = (SELECT MAX(date) FROM ar_games g WHERE g.edition_id = ar_editions.id)
                   WHERE id IN (SELECT DISTINCT edition_id FROM ar_games WHERE fuente IN ('gte', 'kifubara'))""")
    return stats
