"""archive_follow.py — vistas de seguimiento del archivo (docs/WORKPLAN_CATALOGO.md, «Vistas de seguimiento»).

Solo lectura de archive.db, como archive_api.py (que registra estas rutas):
    /archive/follow                   torneos seguidos: edición en curso, estado, campeón vigente, SGF; y resultados recientes
    /archive/edition?id=<n>           una edición por fases: serie por el título, ligas, rondas; con su campeón
    /archive/champions?tournament=s   campeón de cada edición y títulos por jugador
    /archive/agenda[?from=…&to=…]     calendario de GtE de los seguidos (por defecto, de hace 7 días a dentro de 60)
    /archive/fix?partida=ID[&tipo=…&valor=…&nota=…] | ?deshacer=N | ?lista=1   arreglos a mano (arreglos.json)
    /archive/audit_ack?check=ID&key=K[&nota=…][&off=1] | ?check=ID&all=1   marca avisos ya sabidos (audit_ack.json)
    /archive/audit[?summary=1][&check=ID,…][&verbose=1][&skip_integrity=1][&corte=AAAA]   corte: guarda el año de corte («» lo quita)
                                      comprobaciones de coherencia, con la misma forma que /db/audit de la app

El campeón es SIEMPRE el nuestro, calculado con nuestras partidas (decisión de Victor, 14-dic-2026):
  1. la serie por el título (nivel «titulo»): quien gana más partidas;
  2. si no hay, la final (ronda con «final», sin semi/cuarto): quien gana más partidas de la final;
  3. si tampoco, la última partida principal de la edición, si tiene al menos 3 (fuente «última partida»: la auditoría lo avisa).
Una edición en curso no tiene campeón todavía (se da quién va por delante). El campeón de GtE solo se usa en la
auditoría, para detectar diferencias.
"""
import collections
import datetime
import hashlib
import json
import os
import re
import sqlite3
import time

import archive_api as aa

RECENT_DAYS = 14
OPEN_DAYS = 60                       # sin datos de GtE, una edición en curso «está en juego» si jugó hace menos de esto
FAR_DAYS = 300                       # una partida tan lejos de las demás de su edición está mal puesta
FINAL_RE = re.compile(r"\bfinal", re.I)
NOT_FINAL_RE = re.compile(r"semi|quarter|preliminary|1/\d|cuart", re.I)


def _cols(con, table):
    return {r[1] for r in con.execute(f"PRAGMA table_info({table})")}


def _ready(con):
    return "seguido" in _cols(con, "ar_tournaments") and "nivel" in _cols(con, "ar_games")


def _today():
    return datetime.date.today()


def winner_side(result):
    r = (result or "").strip().upper()
    return "b" if r.startswith("B+") else "w" if r.startswith("W+") else None


_EG_SQL = """SELECT g.id, g.date, g.result, g.black_id, pb.name AS black, g.white_id, pw.name AS white, g.nivel, g.ronda, pb.nationality AS nb, pw.nationality AS nw,
                    g.phase, g.section_id, g.fuente, s.event_name AS section, s.tipo AS tipo, s.ord AS sord
             FROM ar_games g JOIN ar_sections s ON s.id = g.section_id
             LEFT JOIN ar_players pb ON pb.id = g.black_id LEFT JOIN ar_players pw ON pw.id = g.white_id
             WHERE g.edition_id = ? AND g.visible = 1"""


def edition_games(con, eid):
    out = []
    for r in con.execute(_EG_SQL + " ORDER BY s.ord, g.date, g.ord", (eid,)):
        d = dict(r)
        side = winner_side(d["result"])
        d["winner_id"] = d["black_id"] if side == "b" else d["white_id"] if side == "w" else None
        d["winner"] = d["black"] if side == "b" else d["white"] if side == "w" else None
        out.append(d)
    return out


PAISES = {"KR": "Korea", "CN": "China", "JP": "Japan", "TW": "Taiwan"}
RELEVO_EQUIPO = 5                                              # jugadores por país en la Nongshim


def relay(games):
    """Relevos (Nongshim): las partidas en orden y, tras cada una, cuántos jugadores le quedan a cada país; quien pierde se va.
    ([{id, b, w, left}], {país: quedan}). Sin país conocido, la partida no cuenta."""
    rel = sorted((g for g in games if g.get("tipo") == "relevo"), key=lambda g: (g["date"] or "", g["sord"] or 0))
    pais = lambda n: PAISES.get((n or "")[:2])
    jugadores = collections.defaultdict(set)
    for g in rel:
        for pid, n in ((g["black_id"], g.get("nb")), (g["white_id"], g.get("nw"))):
            if pais(n):
                jugadores[pais(n)].add(pid)
    left = {k: max(len(v), RELEVO_EQUIPO) for k, v in sorted(jugadores.items())}   # nos faltan partidas: al menos los cinco de cada equipo
    out = []
    for g in rel:
        pb, pw = pais(g.get("nb")), pais(g.get("nw"))
        if g["winner_id"] is not None and pb and pw and pb != pw:
            pierde = pw if g["winner_id"] == g["black_id"] else pb
            left[pierde] = max(0, left[pierde] - 1)
        out.append({"id": g["id"], "b": pb, "w": pw, "left": dict(left)})
    return out, left


def relay_champion(games, open_):
    """El país campeón de un relevo terminado: el del ganador de la última partida. None si no hay relevo o no se sabe."""
    rel, left = relay(games)
    if not rel or open_:
        return None
    last = max((g for g in games if g.get("tipo") == "relevo"), key=lambda g: (g["date"] or "", g["sord"] or 0))
    who = rel[-1]["b"] if last["winner_id"] == last["black_id"] else rel[-1]["w"] if last["winner_id"] is not None else None
    if not who:
        return None
    return {"source": "relevo", "id": who, "name": who, "score": f"{left.get(who, 0)} left", "open": False, "players": len(left), "leader": None, "team": True}


def teams(con, eid):
    """Equipos de una liga por equipos (GtE, kifumaster/competiciones._equipos): [{team, rank, champion, players: [{id, name}]}]."""
    if not _cols(con, "ar_teams"):
        return []
    out = []
    for team, rank, camp in con.execute("SELECT team, rank, campeon FROM ar_teams WHERE edition_id = ? ORDER BY rank IS NULL, rank, team", (eid,)):
        ps = [{"id": p, "name": n} for p, n in con.execute("SELECT player_id, name FROM ar_team_members WHERE edition_id = ? AND team = ? ORDER BY ord", (eid, team))]
        out.append({"team": team, "rank": rank, "champion": bool(camp), "players": ps})
    return out


def team_champion(con, eid, open_):
    """El equipo campeón de una edición terminada, según GtE; None si no se sabe."""
    if open_ or not _cols(con, "ar_teams"):
        return None
    r = con.execute("SELECT team FROM ar_teams WHERE edition_id = ? AND campeon = 1", (eid,)).fetchone()
    return {"source": "equipos", "id": r[0], "name": r[0], "score": "", "open": False, "players": 0, "leader": None, "team": True} if r else None


def series(games):
    """Marcador de una serie: [(jugador_id, nombre, victorias)] de más a menos, sin partidas sin ganador."""
    wins, names = collections.Counter(), {}
    for g in games:
        for pid, nm in ((g["black_id"], g["black"]), (g["white_id"], g["white"])):
            wins[pid] += 0
            names[pid] = nm
        if g["winner_id"] is not None:
            wins[g["winner_id"]] += 1
    return sorted(((p, names[p], n) for p, n in wins.items()), key=lambda x: (-x[2], x[1] or ""))


def is_open(con, t, eid, games, today=None):
    """¿La edición sigue en juego? La en curso según GtE, si GtE aún no le da campeón; la en curso nuestra (la de GtE o una
    más nueva cuyas preliminares ya se juegan), si ha jugado hace menos de OPEN_DAYS días. Las demás, terminadas."""
    if t["gte_en_curso"] == eid and t["gte_cerrada"] is not None:
        return not t["gte_cerrada"]
    if t["en_curso"] != eid:
        return False
    last = max((g["date"] or "" for g in games), default="")
    try:
        return (today or _today()) - datetime.date.fromisoformat(last[:10]) <= datetime.timedelta(days=OPEN_DAYS)
    except ValueError:
        return False


def _sin_sueltas(games):
    """Las mismas partidas, en el mismo orden, sin las del final que no son de esta edición: las que se jugaron más de
    FAR_DAYS días después de la anterior (una de 2002 en la edición de 1995)."""
    dias = sorted({_date(g) for g in games} - {None})
    while len(dias) > 1 and (dias[-1] - dias[-2]).days > FAR_DAYS:
        dias.pop()
    return [g for g in games if not _date(g) or _date(g) <= dias[-1]]


def _date(g):
    try:
        return datetime.date.fromisoformat((g["date"] or "")[:10])
    except ValueError:
        return None


def champion(games, open_, hacen=0):
    """{'id','name','score','source','open','leader'} o None si no hay manera de saberlo.
    source: 'titulo' | 'final' | 'ultima' (y 'titular', de _titular_siguiente; 'liga', quien más ganó en una liga o un suizo sin título ni final). Con la edición abierta no hay campeón: 'leader' es quien va delante.
    hacen: victorias que deciden el título, si se sabe. Si no llega nadie faltan partidas, y lo más probable es que ganara quien
    ganó la última; si no hay ninguna del título, no se sabe."""
    played = [g for g in games if g["winner_id"] is not None]
    tit = [g for g in played if g["nivel"] == "titulo"]
    fin = [g for g in played if g["nivel"] == "principal" and g["ronda"] and FINAL_RE.search(g["ronda"]) and not NOT_FINAL_RE.search(g["ronda"])]
    for src, gs in (("titulo", tit), ("final", fin)):
        if gs:
            sc = series(gs)
            score = "–".join(str(x[2]) for x in sc[:2])
            lead = sc[0] if len(sc) == 1 or sc[0][2] > sc[1][2] else None
            res = {"source": src, "score": score, "open": open_, "players": len(sc),
                   "leader": {"id": lead[0], "name": lead[1]} if lead else None}
            if src == "titulo" and not open_ and sc[0][2] < hacen or not open_ and hacen and not lead:
                last = max(enumerate(gs), key=lambda x: (x[1]["date"] or "", x[0]))[1]
                return {"source": "ultima", "score": "", "open": False, "players": len(sc), "id": last["winner_id"], "name": last["winner"], "leader": None, "game": last["id"]}
            if not open_ and lead:
                res.update(id=lead[0], name=lead[1])
            return res
    liga = [g for g in played if g["tipo"] == "liga" and " & " not in f"{g['black']}{g['white']}"]
    if liga and not open_:                                # sin título ni final (Women's Meijin 1: un suizo): quien más ganó, si es uno solo
        n = collections.Counter((g["winner_id"], g["winner"]) for g in liga)
        (top, k), *resto = n.most_common() or [((None, None), 0)]
        if top[0] is not None and (not resto or resto[0][1] < k):
            perdidas = sum(1 for g in liga if top[0] in (g["black_id"], g["white_id"]) and g["winner_id"] != top[0])
            return {"source": "liga", "score": f"{k}–{perdidas}", "open": False, "players": len({p for g in liga for p in (g["black_id"], g["white_id"])}),
                    "id": top[0], "name": top[1], "leader": None}
    # ni partidas por parejas (exhibiciones: «Choi Jung & Kim Eunji») ni las sueltas de otra edición
    main = _sin_sueltas([g for g in played if g["nivel"] == "principal" and g["tipo"] in (None, "cuadro", "eliminatoria") and " & " not in f"{g['black']}{g['white']}"])
    if len(main) >= 3 and not open_ and not hacen:      # si el título se juega aparte, la última que hay es la del aspirante. Con una o dos partidas sueltas no se adivina nada
        last = max(main, key=lambda g: (g["date"] or "", g["sord"]))   # el mismo día, la primera: kifumaster pone la final delante
        return {"source": "ultima", "score": "", "open": False, "players": 2, "id": last["winner_id"], "name": last["winner"], "leader": None,
                "game": last["id"]}
    return {"source": None, "open": open_, "leader": None} if open_ else None


SEMI_RE = re.compile(r"semi|quarter|best\s*4|best\s*8|4强|8强|4강|8강|ベスト", re.I)
TITLE_EV_RE = re.compile(r"title\s*match|挑戦手合|決定戦|番棋", re.I)
FINAL_EV_RE = re.compile(r"\bfinal\b|決勝|决赛|결승", re.I)


def _with_round(base, rd):
    return f"{base} · {rd}" if rd and rd.lower() not in base.lower() else base


def current_phase(games, team, nxt=None):
    """Fase en la que va una edición abierta, para el resumen «Now»: {'text', 'rank'}.
    rank (menor = más importante): 0 título/final, 1 semis/cuartos, 2 fase principal o liga, 3 previa final, 4 previa.
    Texto: la ronda/fase de la última partida jugada (o su sección); la próxima anunciada sube el rango si es una final
    o una partida de título."""
    last = max(games, key=lambda g: (g["date"] or "", g["sord"] or 0)) if games else None
    text, rank = "", 2
    if last:
        rd, ph, niv = (last["ronda"] or "").strip(), (last["phase"] or "").strip(), last["nivel"]
        if niv == "titulo":
            text, rank = "Title match", 0
        elif niv == "principal":
            text = rd or ph or ("League" if last.get("tipo") == "liga" else "Main tournament")
            if rd and FINAL_RE.search(rd) and not NOT_FINAL_RE.search(rd):
                rank = 0
            elif SEMI_RE.search(rd):
                rank = 1
            if team and not rd:
                text = "League"
        elif niv == "preliminar final":
            text, rank = _with_round(ph or "Final preliminary", rd), 3
        else:
            text, rank = _with_round(ph or "Preliminaries", rd), 4
    if nxt and nxt.get("name"):
        nm = nxt["name"]
        if TITLE_EV_RE.search(nm):
            rank = 0
            if not text or (last and last["nivel"] != "titulo"):
                text = "Title match"
        elif FINAL_EV_RE.search(nm) and not NOT_FINAL_RE.search(nm) and not SEMI_RE.search(nm):
            rank = min(rank, 0)
        elif SEMI_RE.search(nm):
            rank = min(rank, 1)
    return {"text": text or "In progress", "rank": rank}


def is_team(con, t):
    """Torneo por equipos (el campeón es un equipo, no un jugador): GtE da un campeón que no es jugador, alguna sección
    es de equipos, o es una «League» sin partidas de título (las ligas femeninas coreana y china)."""
    if t.get("gte_campeon") and t.get("gte_campeon_id") is None:
        return True
    q = """SELECT 1 FROM ar_sections s JOIN ar_editions e ON e.id = s.edition_id WHERE e.tournament_slug = ? AND s.tipo IN ('equipos', 'eliminatoria') LIMIT 1"""
    if con.execute(q, (t["slug"],)).fetchone():
        return True
    if "league" in (t["name"] or "").lower():
        return not con.execute("""SELECT 1 FROM ar_games g JOIN ar_editions e ON e.id = g.edition_id
                                  WHERE e.tournament_slug = ? AND g.nivel = 'titulo' LIMIT 1""", (t["slug"],)).fetchone()
    return False


def _tournaments(con, seguidos_only=True):
    w = "WHERE seguido = 1" if seguidos_only else "WHERE kind <> 'otros'"
    return [dict(r) for r in con.execute(f"""SELECT slug, name, name_local, country, kind, seguido, en_curso, gte_en_curso, gte_cerrada,
                                               gte_campeon, gte_campeon_id, gte_edicion_campeon FROM ar_tournaments {w}""")]


def _editions(con, slug):
    return [dict(r) for r in con.execute("SELECT id, slug, label, date_from, date_to, ord FROM ar_editions WHERE tournament_slug = ? ORDER BY ord", (slug,))]


def edition_champion(con, t, e, today=None):
    games = edition_games(con, e["id"])
    op = is_open(con, t, e["id"], games, today)
    if t.get("team") is None:
        t["team"] = is_team(con, t)
    if "hacen" not in t:
        r = con.execute("SELECT mejor_de FROM ar_phases WHERE tournament_slug = ? AND nivel = 'titulo'", (t["slug"],)).fetchone() if "mejor_de" in _cols(con, "ar_phases") else None
        t["hacen"] = r[0] // 2 + 1 if r and r[0] else 0
    # la primera edición no tiene campeón que defienda el título: la final es la del cuadro
    sin_titular = re.sub(r"\D", "", str(e["slug"])) == "1" and not any(g["nivel"] == "titulo" for g in games)
    ch = (relay_champion(games, op) or team_champion(con, e["id"], op)) if t["team"] else champion(games, op, 0 if sin_titular else t["hacen"])
    if t["hacen"] and not t["team"] and not op and (ch is None or ch["source"] in ("ultima", "liga")):
        ch = _titular_siguiente(con, t, e, games) or ch
    return ch, op, games


def _titular_siguiente(con, t, e, games):
    """Faltan partidas del título, pero quien lo ganó lo defiende en la edición siguiente: es el que juega allí la serie por el título
    sin haber jugado el cuadro. None si no está claro."""
    eds = _editions(con, t["slug"])
    i = next((k for k, x in enumerate(eds) if x["id"] == e["id"]), 0)
    if not i or not e["date_to"]:
        return None
    sig = edition_games(con, eds[i - 1]["id"])
    tit = [g for g in sig if g["nivel"] == "titulo" and " & " not in f"{g['black']}{g['white']}"]
    quien = {p: n for g in tit for p, n in ((g["black_id"], g["black"]), (g["white_id"], g["white"]))}
    en_cuadro = {p for g in sig if g["nivel"] == "principal" for p in (g["black_id"], g["white_id"])}
    libres = [p for p in quien if p not in en_cuadro]
    anio = lambda d: int((d or "0")[:4])
    if len(quien) != 2 or len(libres) != 1 or anio(min(g["date"] or "9" for g in tit)) - anio(e["date_to"]) > 2:
        return None
    mios = {p for g in games if g["nivel"] == "titulo" for p in (g["black_id"], g["white_id"])}
    if mios and libres[0] not in mios:
        return None
    return {"source": "titular", "score": "", "open": False, "players": 2, "id": libres[0], "name": quien[libres[0]], "leader": None}


def current_champion(con, t, eds, today=None):
    """Campeón vigente: el de la edición más reciente que ya tiene campeón (la en curso, si ya terminó)."""
    start = next((i for i, e in enumerate(eds) if e["id"] == t["en_curso"]), 0)
    for e in eds[start:start + 4]:
        ch, op, _ = edition_champion(con, t, e, today)
        if ch and ch.get("id") is not None:
            return dict(ch, edition=e["label"] or e["slug"], edition_id=e["id"])
    return None


def _has_events(con):
    return bool(con.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'ar_events'").fetchone())


def events(con, since, until):
    """Partidas anunciadas en el calendario de GtE entre dos fechas (incluidas), de los torneos seguidos, con lo que
    ya tenemos de ese día: partidas en el archivo y cuántas con SGF."""
    if not _has_events(con):
        return []
    have = aa.sgf_ids()
    out = []
    for r in con.execute("""SELECT v.date, v.until, v.tournament_slug, t.name AS tournament_name, v.edition_id, e.label AS edition,
                                   v.gte_edition, v.name, v.link
                            FROM ar_events v JOIN ar_tournaments t ON t.slug = v.tournament_slug
                            LEFT JOIN ar_editions e ON e.id = v.edition_id
                            WHERE COALESCE(v.until, v.date) >= ? AND v.date <= ? ORDER BY v.date, t.name, v.name""", (since, until)):
        d = dict(r)
        ids = [x[0] for x in con.execute("""SELECT g.id FROM ar_games g JOIN ar_editions e ON e.id = g.edition_id
                                            WHERE e.tournament_slug = ? AND g.visible = 1 AND substr(g.date, 1, 10) BETWEEN ? AND ?""",
                                         (d["tournament_slug"], d["date"], d["until"] or d["date"]))]
        d["games"], d["sgf"] = len(ids), sum(1 for i in ids if i in have)
        out.append(d)
    return out


def handle_agenda(qs):
    """/archive/agenda[?from=AAAA-MM-DD&to=AAAA-MM-DD]: por defecto, de hace 7 días a dentro de 60."""
    today = _today()
    f = aa._one(qs, "from") or (today - datetime.timedelta(days=7)).isoformat()
    t = aa._one(qs, "to") or (today + datetime.timedelta(days=60)).isoformat()
    for x in (f, t):
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", x):
            raise ValueError("fechas AAAA-MM-DD")
    con = aa._connect()
    try:
        return {"ready": _ready(con) and _has_events(con), "today": today.isoformat(), "from": f, "to": t, "events": events(con, f, t)}
    finally:
        con.close()


# ── /archive/follow ──
def handle_follow(qs):
    con = aa._connect()
    try:
        if not _ready(con):
            return {"ready": False, "tournaments": [], "recent": []}
        have = aa.sgf_ids()
        out = []
        today = _today()
        upcoming = events(con, today.isoformat(), (today + datetime.timedelta(days=400)).isoformat())
        for t in _tournaments(con):
            eds = _editions(con, t["slug"])
            cur = next((e for e in eds if e["id"] == t["en_curso"]), eds[0] if eds else None)
            t["team"] = is_team(con, t)
            row = {"slug": t["slug"], "name": t["name"], "local": t["name_local"], "country": t["country"] or "other", "team": t["team"],
                   "team_champion": t["gte_campeon"] if t["team"] else None,
                   "current": None, "champion": current_champion(con, t, eds, today)}
            if cur:
                ch, op, games = edition_champion(con, t, cur, today)
                row["current"] = {"id": cur["id"], "label": cur["label"] or cur["slug"], "from": cur["date_from"], "to": cur["date_to"],
                                  "open": op, "games": len(games), "sgf": sum(1 for g in games if g["id"] in have),
                                  "last": max((g["date"] or "" for g in games), default="") or None,
                                  "leader": (ch or {}).get("leader"), "score": (ch or {}).get("score") if op else None}
            nxt = [v for v in upcoming if v["tournament_slug"] == t["slug"]]
            if nxt:
                row["next"] = {k: nxt[0][k] for k in ("date", "until", "name", "edition_id", "edition")}
                if row["current"] and not row["current"]["open"] and nxt[0]["date"] <= (today + datetime.timedelta(days=OPEN_DAYS)).isoformat():
                    row["current"]["open"] = True              # tiene partidas anunciadas: está en juego aunque lleve días sin jugar
            if row["current"] and row["current"]["open"]:
                nx = row.get("next")
                same = nx if nx and (nx.get("edition_id") in (None, cur["id"])) else None
                row["current"]["phase"] = current_phase(games, t["team"], same)
            g2 = next((e for e in eds if e["id"] == t["gte_en_curso"]), None) if t["gte_en_curso"] != t["en_curso"] else None
            if g2:                                       # la del título sigue en juego mientras empiezan las preliminares de la nueva
                ch, op, games = edition_champion(con, t, g2, today)
                if op:
                    row["also"] = {"id": g2["id"], "label": g2["label"] or g2["slug"], "games": len(games),
                                   "phase": current_phase(games, t["team"]),
                                   "sgf": sum(1 for g in games if g["id"] in have), "leader": (ch or {}).get("leader"), "score": (ch or {}).get("score")}
            out.append(row)
        order = {c: i for i, c in enumerate(aa.COUNTRY_ORDER)}
        out.sort(key=lambda r: (order.get(r["country"], len(order)), r["name"].lower()))
        since = (today - datetime.timedelta(days=RECENT_DAYS)).isoformat()
        rec = []
        for r in con.execute(f"""SELECT {aa._GAME_COLS}, g.nivel, g.ronda {aa._GAME_FROM}
                                 WHERE g.visible = 1 AND t.seguido = 1 AND g.date >= ? ORDER BY g.date DESC, g.id DESC LIMIT 300""", (since,)):
            d = dict(r)
            d["has_sgf"] = d["id"] in have
            rec.append(d)
        return {"ready": True, "today": today.isoformat(), "recent_days": RECENT_DAYS, "tournaments": out, "recent": rec}
    finally:
        con.close()


def _layout(games):
    """Agrupa las partidas de una edición en bloques para pintar: [{section, tipo, nivel, rounds: [[ronda, [games]]]}].
    El tipo: el de la sección (catalogo.py) o, para las de kifumaster, por el nombre (Title Match → titulo; League → liga)."""
    blocks = collections.OrderedDict()
    for g in games:
        tipo = g["tipo"]
        if tipo is None:
            ev = (g["section"] or "").lower()
            tipo = "titulo" if g["nivel"] == "titulo" or "title match" in ev else "liga" if "league" in ev else "cuadro"
        if tipo == "kifubara":
            tipo = "cuadro"
        key = (g["section_id"], g["phase"] or "")
        b = blocks.setdefault(key, {"section_id": g["section_id"], "section": g["section"], "phase": g["phase"] or "", "tipo": tipo,
                                    "nivel": g["nivel"], "rounds": collections.OrderedDict()})
        b["rounds"].setdefault(g["ronda"] or "", []).append(g)
    nivel_ord = {"titulo": 0, "principal": 1, "preliminar final": 2, "preliminar": 3}
    out = []
    for b in blocks.values():
        b["rounds"] = [[k, v] for k, v in b["rounds"].items()]
        out.extend(_split_league(b) if b["tipo"] == "liga" else [b])
    out.sort(key=lambda b: (nivel_ord.get(b["nivel"], 9), ))   # sort estable: dentro de cada nivel, el orden de las secciones
    return out


def _competition(con, slug, eid, blocks):
    """Lo de los torneos configurados (kifumaster/competiciones.py): ficha, participantes por país, rondas del cuadro y, en cada bloque, cuántas
    partidas tocan («expected») y si se pliega (las preliminares). {} si no está configurado."""
    if not _cols(con, "ar_phases"):
        return {}
    if "toca" not in _cols(con, "ar_phases"):                # catálogo de antes de este código: hasta la próxima pasada, la lista
        return {}
    fases = con.execute("SELECT nombre, fase, min_partidas, mejor_de, toca FROM ar_phases WHERE tournament_slug = ? ORDER BY ord DESC", (slug,)).fetchall()
    if not fases:
        return {}
    toca = {f[0]: f[4] for f in fases}
    for b in blocks:
        b["expected"] = toca.get(b["section"])
        b["fold"] = b["nivel"] == "preliminar"
        if len(b["rounds"]) == 1 and b["rounds"][0][0] == b["section"]:
            b["rounds"][0][0] = ""                            # la ronda es la propia fase: no se repite
    # cuadro: las rondas de la primera a la final (o al título). slots: cruces que caben; games: los que se juegan (menos si en la
    # ronda siguiente entra gente directa); wins: partidas que hay que ganar para pasar
    bracket = []
    for nombre, fase, lo, mejor, _ in fases:
        if re.fullmatch(r"titulo|final|r\d+", fase):
            n = int(fase[1:]) // 2 if fase[0] == "r" else 1
            bracket.append({"id": fase, "name": nombre, "slots": n, "games": n if mejor else min(lo or n, n), "wins": mejor // 2 + 1 if mejor else 1})
    if len(bracket) < 2:
        bracket = None
    info = {}
    for campo, valor, ed in con.execute("""SELECT campo, valor, edition_id FROM ar_tournament_info WHERE tournament_slug = ? AND (edition_id IS NULL OR edition_id = ?)
                                           ORDER BY edition_id IS NOT NULL, ord""", (slug, eid)):
        info[campo] = valor                                   # lo de la edición pisa lo general
    players = {}
    for pais, pid, name, forma in con.execute("""SELECT COALESCE(p.pais, '?'), p.player_id, pl.name, p.forma FROM ar_participants p
                                                 JOIN ar_players pl ON pl.id = p.player_id WHERE p.edition_id = ? ORDER BY pl.name""", (eid,)):
        players.setdefault(pais, []).append({"id": pid, "name": name, "how": forma})
    return {"bracket": bracket, "info": [[k, v] for k, v in info.items()], "players": sorted(([k, v] for k, v in players.items()), key=lambda x: (-len(x[1]), x[0]))}


def _split_league(b):
    """Una sección de liga de kifumaster puede traer varias ligas a la vez (Kisei: S, A, B-1, B-2, C) y alguna
    eliminatoria: cada grupo de jugadores que juegan entre sí es una liga si está bastante lleno (al menos la mitad de
    los cruces posibles, de 4 a 20 jugadores); si no, se pinta por rondas."""
    games = [g for _, gs in b["rounds"] for g in gs]
    parent = {}
    def find(x):
        while parent.setdefault(x, x) != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x
    for g in games:
        parent[find(g["black_id"])] = find(g["white_id"])
    comps = collections.OrderedDict()
    for g in sorted(games, key=lambda g: g["date"] or ""):
        comps.setdefault(find(g["black_id"]), []).append(g)
    out, rest = [], []
    for gs in comps.values():
        players = {p for g in gs for p in (g["black_id"], g["white_id"])}
        pairs = {frozenset((g["black_id"], g["white_id"])) for g in gs}
        n = len(players)
        if 4 <= n <= 20 and len(pairs) >= 0.5 * n * (n - 1) / 2:
            wins = collections.Counter(g["winner_id"] for g in gs if g["winner_id"] is not None)
            names = {}
            for g in gs:
                names[g["black_id"]], names[g["white_id"]] = g["black"], g["white"]
            top = [names[p] for p, _ in wins.most_common(2)]
            out.append(dict(b, rounds=[["", gs]], group=f"{n} players" + (f" · {', '.join(top)}" if top else "")))
        else:
            rest.extend(gs)
    if len(out) == 1 and not rest:
        out[0].pop("group")
    if rest:
        rounds = collections.OrderedDict()
        for g in rest:
            rounds.setdefault(g["ronda"] or "", []).append(g)
        out.append(dict(b, tipo="cuadro", rounds=[[k, v] for k, v in rounds.items()]))
    return out


# ── /archive/edition ──
def handle_edition(qs):
    eid = aa._int(qs, "id")
    if eid is None:
        raise ValueError("falta id")
    con = aa._connect()
    try:
        if not _ready(con):
            return {"ready": False}
        e = con.execute("SELECT id, tournament_slug, slug, label, date_from, date_to, ord FROM ar_editions WHERE id = ?", (eid,)).fetchone()
        if e is None:
            return {"error": "not found"}, 404
        e = dict(e)
        t = next((x for x in _tournaments(con, False) if x["slug"] == e["tournament_slug"]), None)
        if t is None:
            return {"error": "not found"}, 404
        t["team"] = is_team(con, t)
        ch, op, games = edition_champion(con, t, e)
        have = aa.sgf_ids()
        keep = ("id", "date", "result", "black_id", "black", "white_id", "white", "winner_id", "nivel", "ronda", "fuente")
        blocks = _layout(games)
        for b in blocks:
            if b["tipo"] == "relevo":
                b["relevo"] = relay([g for _, gs in b["rounds"] for g in gs])[0]
            b["rounds"] = [[r, [dict({k: g[k] for k in keep}, has_sgf=g["id"] in have) for g in gs]] for r, gs in b["rounds"]]
        eds = _editions(con, t["slug"])
        i = next(k for k, x in enumerate(eds) if x["id"] == eid)
        return {"ready": True, "tournament": {"slug": t["slug"], "name": t["name"], "local": t["name_local"], "seguido": bool(t["seguido"]), "team": t["team"]},
                "edition": {"id": eid, "label": e["label"] or e["slug"], "from": e["date_from"], "to": e["date_to"], "current": t["en_curso"] == eid,
                            "open": op, "games": len(games), "sgf": sum(1 for g in games if g["id"] in have)},
                "newer": eds[i - 1]["id"] if i > 0 else None, "older": eds[i + 1]["id"] if i + 1 < len(eds) else None,
                "champion": ch, "blocks": blocks, "teams": teams(con, eid) if t["team"] else [], **_competition(con, t["slug"], eid, blocks),
                "events": [v for v in events(con, "0000-00-00", "9999-99-99") if v["edition_id"] == eid
                           and (v["until"] or v["date"]) >= _today().isoformat()]}
    finally:
        con.close()


# ── /archive/champions ──
def tournament_champions(con, t, today=None):
    rows = []
    for e in _editions(con, t["slug"]):
        ch, op, games = edition_champion(con, t, e, today)
        rows.append({"edition_id": e["id"], "edition": e["label"] or e["slug"], "from": e["date_from"], "to": e["date_to"],
                     "open": op, "games": len(games), "champion": ch})
    return rows


def handle_champions(qs):
    slug = aa._one(qs, "tournament")
    if not slug:
        raise ValueError("falta tournament")
    con = aa._connect()
    try:
        if not _ready(con):
            return {"ready": False}
        t = next((x for x in _tournaments(con, False) if x["slug"] == slug), None)
        if t is None:
            return {"error": "not found"}, 404
        t["team"] = is_team(con, t)
        rows = tournament_champions(con, t)
        tally = collections.Counter()
        names = {}
        for r in rows:
            c = r["champion"]
            if c and c.get("id") is not None:
                tally[c["id"]] += 1
                names[c["id"]] = c["name"]
        return {"ready": True, "tournament": {"slug": t["slug"], "name": t["name"], "team": t["team"]}, "editions": rows,
                "titles": [{"id": p, "name": names[p], "n": n} for p, n in sorted(tally.items(), key=lambda x: (-x[1], names[x[0]] or ""))]}
    finally:
        con.close()


# ── /archive/audit ──
def _num(label):
    m = re.match(r"^(\d+)", label or "")
    return int(m.group(1)) if m else None


MOVE_RE = re.compile(r";\s*[BW]\[([a-s]{2})\]")


def moves_key(sgf, n=60):
    """Las primeras n jugadas, iguales aunque el tablero esté girado o en espejo. None si la partida es más corta."""
    m = [(ord(x[0]) - 97, ord(x[1]) - 97) for x in MOVE_RE.findall(sgf)[:n]]
    if len(m) < n:
        return None
    giros = []
    for k in range(8):
        g = [((18 - x if k & 1 else x), (18 - y if k & 2 else y)) for x, y in m]
        giros.append(tuple((y, x) for x, y in g) if k & 4 else tuple(g))
    return min(giros)


def same_moves(con, sgfs, desde):
    """Partidas visibles de los seguidos, de esa fecha en adelante, con las mismas 60 primeras jugadas: o es una partida que sale dos
    veces (con otro nombre u otra fecha, y por eso no la ve P2), o una de las dos tiene el SGF de la otra."""
    grupos = collections.defaultdict(list)
    for r in con.execute("""SELECT g.id, g.date, b.name AS negras, w.name AS blancas, g.result, e.tournament_slug AS torneo, e.label AS edicion
            FROM ar_games g JOIN ar_editions e ON e.id = g.edition_id JOIN ar_tournaments t ON t.slug = e.tournament_slug
            LEFT JOIN ar_players b ON b.id = g.black_id LEFT JOIN ar_players w ON w.id = g.white_id
            WHERE g.visible = 1 AND t.seguido = 1 AND g.date >= ? ORDER BY g.date, g.id""", (desde,)):
        try:
            with open(sgfs[r["id"]], encoding="utf-8", errors="replace") as f:
                k = moves_key(f.read())
        except (KeyError, OSError):
            continue
        if k:
            grupos[k].append(dict(r))
    return [dict(x, grupo=i + 1) for i, v in enumerate(v for v in grupos.values() if len(v) > 1) for x in v]


def run_audit(con, limit=20, skip_integrity=False, today=None):
    """Comprobaciones del archivo. Misma forma que run_audit de la app (/db/audit): checks con id, section, title,
    severity (ERROR / WARNING / INFO / PASS / SKIP), count, examples y note."""
    t_all = time.perf_counter()
    today = today or _today()
    checks = []

    def add(cid, section, title, findings, severity, note="", t0=None, skipped=False):
        checks.append({"id": cid, "section": section, "title": title,
                       "severity": "SKIP" if skipped else (severity if findings else "PASS"),
                       "count": len(findings), "examples": findings if limit is None else findings[:limit], "note": note,
                       "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 1) if t0 else 0.0})

    def q(sql, params=()):
        return [dict(r) for r in con.execute(sql, params).fetchall()]

    t0 = time.perf_counter()
    if skip_integrity:
        add("A1", "DB", "PRAGMA integrity_check", [], "ERROR", "omitido (skip_integrity=1)", t0, skipped=True)
    else:
        rows = [r[0] for r in con.execute("PRAGMA integrity_check").fetchall()]
        add("A1", "DB", "PRAGMA integrity_check", [] if rows == ["ok"] else [{"detail": r} for r in rows], "ERROR",
            "corrupción física del fichero", t0)
    t0 = time.perf_counter()
    add("A2", "DB", "PRAGMA foreign_key_check", q("PRAGMA foreign_key_check"), "ERROR", "referencias rotas entre tablas", t0)
    ready = _ready(con)
    add("A3", "DB", "catálogo sin columnas de seguimiento (esquema < 7)", [] if ready else [{"detail": "vuelve a lanzar kifu_build y _subir_archivo"}],
        "ERROR", "sin ellas no hay seguimiento ni campeones", time.perf_counter())
    if not ready:
        return checks

    # ── [PARTIDAS] ──
    t0 = time.perf_counter()
    add("P1", "PARTIDAS", "partida con el mismo jugador en negras y blancas",
        q("SELECT id, date, event_name FROM ar_games WHERE visible = 1 AND black_id = white_id"), "ERROR", "", t0)
    t0 = time.perf_counter()
    same_day = q("""SELECT substr(date, 1, 10) AS date, MIN(black_id, white_id) AS p1, MAX(black_id, white_id) AS p2, COUNT(*) AS n,
                           GROUP_CONCAT(id) AS ids, COUNT(DISTINCT black_id) AS colores
                    FROM ar_games WHERE visible = 1 AND date IS NOT NULL AND length(date) >= 10
                      AND NOT (UPPER(TRIM(COALESCE(result, ''))) IN ('VOID', 'DRAW', 'JIGO', '0') OR result LIKE '%void%')     -- anulada o tablas: se repite el mismo día
                    GROUP BY substr(date, 1, 10), MIN(black_id, white_id), MAX(black_id, white_id) HAVING n > 1 ORDER BY date DESC""")
    add("P2", "PARTIDAS", "misma pareja, mismo día y mismos colores, dos veces (visibles)", [x for x in same_day if x["colores"] == 1],
        "WARNING", "si los dos SGF tienen las mismas jugadas es un duplicado (duplicados.txt); si no, o es otra partida o un SGF está "
        "mal puesto", t0)
    add("P7", "PARTIDAS", "misma pareja, mismo día, con los colores cambiados", [x for x in same_day if x["colores"] > 1], "INFO",
        "normal en ligas que juegan dos partidas el mismo día y en desempates", t0)
    t0 = time.perf_counter()
    nores = q("""SELECT g.id, g.date, e.tournament_slug AS torneo, e.label AS edicion, g.nivel, g.ronda, g.result FROM ar_games g
             JOIN ar_editions e ON e.id = g.edition_id JOIN ar_tournaments t ON t.slug = e.tournament_slug
             WHERE g.visible = 1 AND t.seguido = 1 AND NOT (UPPER(COALESCE(g.result, '')) LIKE 'B+%' OR UPPER(COALESCE(g.result, '')) LIKE 'W+%')
               AND NOT (LOWER(COALESCE(g.result, '')) IN ('0', 'draw', 'jigo') OR LOWER(COALESCE(g.result, '')) LIKE 'void%')
             ORDER BY g.date DESC""")
    decides = lambda x: x["nivel"] == "titulo" or (x["nivel"] == "principal" and bool(x["ronda"] and FINAL_RE.search(x["ronda"])
                                                                                       and not NOT_FINAL_RE.search(x["ronda"])))   # como champion()
    add("P3", "PARTIDAS", "partida de la serie por el título o de la final sin resultado", [x for x in nores if decides(x)], "WARNING",
        "sin resultado no cuenta para el campeón; se rellena sola al bajar su SGF (kifu_build lee el RE[])", t0)
    add("P8", "PARTIDAS", "otra partida de un seguido sin resultado", [x for x in nores if not decides(x)], "INFO",
        "casi todas son del índice de kifumaster sin SGF en ninguna fuente (los torneos que eran de «otros»); "
        "las que tengan SGF se rellenarán solas. Las anuladas (Void) y los empates no salen aquí", t0)
    t0 = time.perf_counter()
    add("P4", "PARTIDAS", "partida con fecha futura",
        q("SELECT id, date, event_name FROM ar_games WHERE visible = 1 AND substr(date, 1, 10) > ?", (today.isoformat(),)), "WARNING", "", t0)
    t0 = time.perf_counter()
    add("P5", "PARTIDAS", "partida visible sin sección o sin ruta de SGF",
        q("SELECT id, date, event_name FROM ar_games WHERE visible = 1 AND (section_id IS NULL OR sgf_path IS NULL)"), "ERROR", "", t0)
    t0 = time.perf_counter()
    add("P6", "PARTIDAS", "partida de un seguido sin nivel",
        q("""SELECT g.id, g.date, e.tournament_slug AS torneo FROM ar_games g JOIN ar_editions e ON e.id = g.edition_id
             JOIN ar_tournaments t ON t.slug = e.tournament_slug WHERE g.visible = 1 AND t.seguido = 1 AND g.nivel IS NULL"""), "INFO", "", t0)

    # ── [SGF] ──
    t0 = time.perf_counter()
    have = set(aa.sgf_ids())
    known = {r[0] for r in con.execute("SELECT id FROM ar_games")}
    add("F1", "SGF", "SGF en el servidor sin partida en el catálogo", [{"id": x} for x in sorted(have - known)], "WARNING",
        "la pasada siguiente de kifu_build los aparta en kifudata/sgf_sobrantes (y los devuelve si su partida reaparece); si siguen, el catálogo subido es viejo", t0)
    t0 = time.perf_counter()
    add("F2", "SGF", "partidas del último año con las mismas 60 primeras jugadas",
        same_moves(con, aa.sgf_map(), (today - datetime.timedelta(days=400)).isoformat()), "WARNING",
        "o es la misma dos veces (dos nombres del mismo jugador: jugadores_iguales.txt; si no, duplicados.txt), o una tiene el SGF de la otra", t0)

    # ── [SEGUIMIENTO] y [CAMPEONES] ──
    nofix, stale, sinsgf, newer = [], [], [], []
    diff, nogte, tied, many, missing_recent, missing_old, guessed, short, sin_equipo = [], [], [], [], [], [], [], [], []
    t0 = time.perf_counter()
    for t in _tournaments(con):
        eds = _editions(con, t["slug"])
        if not eds or t["en_curso"] is None:
            nofix.append({"torneo": t["slug"]})
            continue
        last = con.execute("""SELECT MAX(substr(g.date, 1, 10)) FROM ar_games g JOIN ar_editions e ON e.id = g.edition_id
                              WHERE e.tournament_slug = ? AND g.visible = 1""", (t["slug"],)).fetchone()[0]
        starts = sorted(e["date_from"] for e in eds if e["date_from"])
        gaps = sorted((datetime.date.fromisoformat(b[:10]) - datetime.date.fromisoformat(a[:10])).days
                      for a, b in zip(starts, starts[1:]) if len(a) >= 10 and len(b) >= 10)
        cadence = gaps[len(gaps) // 2] if gaps else 365            # cada cuánto se juega (Ing Cup: cada 4 años)
        if not last or (today - datetime.date.fromisoformat(last)).days > max(365, int(cadence * 1.5)):
            stale.append({"torneo": t["slug"], "ultima": last, "cada_dias": cadence})
        team = t["team"] = is_team(con, t)                                  # por equipos: no hay campeón individual
        start = next((i for i, e in enumerate(eds) if e["id"] == t["en_curso"]), 0)
        for e in eds[:start]:                                               # no debe haber ediciones más nuevas que la en curso
            n = con.execute("SELECT COUNT(*) FROM ar_games WHERE edition_id = ? AND visible = 1", (e["id"],)).fetchone()[0]
            newer.append({"torneo": t["slug"], "edicion": e["label"] or e["slug"], "partidas": n,
                          "en_curso": eds[start]["label"] or eds[start]["slug"]})
        for k, e in enumerate(eds):
            ch, op, games = edition_champion(con, t, e, today)
            lab = e["label"] or e["slug"]
            if e["id"] == t["en_curso"]:
                n = sum(1 for g in games if g["id"] not in have)
                if n:
                    sinsgf.append({"torneo": t["slug"], "edicion": lab, "sin_sgf": n, "partidas": len(games)})
            if ch and not op and ch.get("id") is not None and ch["source"] in ("titulo", "final") and ch["score"].startswith("1–") and t.get("hacen") != 1:   # final a una partida (NHK): 1–0 es lo normal
                short.append({"torneo": t["slug"], "edicion": lab, "campeon": ch["name"], "marcador": ch["score"], "fuente": ch["source"]})
            if ch and ch.get("players", 0) > 2 and ch["source"] == "titulo":
                many.append({"torneo": t["slug"], "edicion": lab, "jugadores": ch["players"], "marcador": ch["score"]})
            if team and ch and not op and ch["source"] != "equipos" and t["gte_campeon"] and t["gte_edicion_campeon"] and _num(lab) == _num(t["gte_edicion_campeon"]) \
                    and t["gte_campeon"].lower() not in (ch["name"].lower(), f"team {ch['name'].lower()}"):
                diff.append({"torneo": t["slug"], "edicion": lab, "nuestro": ch["name"], "gte": t["gte_campeon"], "fuente": ch["source"]})
            if team and not op and not ch and games:
                sin_equipo.append({"torneo": t["slug"], "edicion": lab, "partidas": len(games)})
            if op or team:
                continue
            if ch and ch["source"] in ("titulo", "final") and ch.get("id") is None:
                tied.append({"torneo": t["slug"], "edicion": lab, "fuente": ch["source"], "marcador": ch["score"]})
            elif ch and ch["source"] == "ultima":
                guessed.append({"torneo": t["slug"], "edicion": lab, "campeon": ch["name"], "partida": ch.get("game")})
            elif not ch:
                (missing_recent if k < start + 3 else missing_old).append({"torneo": t["slug"], "edicion": lab, "partidas": len(games)})
            if t["gte_campeon_id"] is not None and t["gte_edicion_campeon"] and _num(lab) == _num(t["gte_edicion_campeon"]):
                mine = ch.get("id") if ch else None
                if mine is None:
                    nogte.append({"torneo": t["slug"], "edicion": lab, "gte": t["gte_campeon"]})
                elif mine != t["gte_campeon_id"]:
                    diff.append({"torneo": t["slug"], "edicion": lab, "nuestro": ch["name"], "gte": t["gte_campeon"], "fuente": ch["source"]})
    add("S1", "SEGUIMIENTO", "torneo seguido sin ediciones o sin edición en curso", nofix, "WARNING", "", t0)
    add("S2", "SEGUIMIENTO", "torneo seguido sin partidas desde hace más de lo normal", stale, "WARNING",
        "más de un año, o de vez y media lo que suele pasar entre ediciones: ¿la fuente se ha parado o el torneo ha desaparecido?", t0)
    add("S4", "SEGUIMIENTO", "edición más nueva que la en curso (con menos de 5 partidas)", newer, "WARNING",
        "suele ser una partida con la edición mal puesta en kifumaster (número o fecha)", t0)
    if _has_events(con):
        t5 = time.perf_counter()
        past = [v for v in events(con, (today - datetime.timedelta(days=30)).isoformat(), (today - datetime.timedelta(days=3)).isoformat())
                if (v["until"] or v["date"]) <= (today - datetime.timedelta(days=3)).isoformat() and v["games"] == 0]
        add("S5", "SEGUIMIENTO", "partida anunciada en el calendario de GtE (últimos 30 días) que no está en el archivo",
            [{k: v[k] for k in ("date", "tournament_slug", "edition", "name")} for v in past], "WARNING",
            "GtE aún no ha puesto el resultado en su página, no casó con la que tenemos o nos falta: mira la edición", t5)
    add("S3", "SEGUIMIENTO", "partidas sin SGF en la edición en curso", sinsgf, "INFO", "lo que queda por bajar (kifubara_bajar o, con permiso, GtE)", t0)
    add("C1", "CAMPEONES", "nuestro campeón no coincide con el de Go to Everyone", diff, "ERROR",
        "falta o sobra alguna partida de la serie, o un resultado está mal", t0)
    add("C2", "CAMPEONES", "GtE da campeón y nosotros no sabemos sacarlo", nogte, "WARNING", "", t0)
    add("C3", "CAMPEONES", "serie por el título o final terminada en empate", tied, "WARNING", "faltan partidas o hay alguna sin resultado", t0)
    add("C4", "CAMPEONES", "serie por el título con más de dos jugadores", many, "WARNING", "partidas mal marcadas como de título", t0)
    add("C5", "CAMPEONES", "edición reciente terminada sin campeón (las 3 últimas)", missing_recent, "WARNING", "", t0)
    add("C6", "CAMPEONES", "campeón deducido por la última partida (sin título ni final)", guessed, "INFO",
        "comprobar a mano: la última partida principal no siempre es la final", t0)
    add("C7", "CAMPEONES", "ediciones antiguas sin campeón", missing_old, "INFO", "suele ser que faltan las partidas de la final", t0)
    add("C9", "CAMPEONES", "liga por equipos o relevo terminado sin campeón", sin_equipo, "INFO",
        "falta la página de GtE de esa temporada (gte_leer.py --solo <torneo> --historico) o GtE no da plantillas; las ligas femeninas no están en GtE", t0)
    add("C8", "CAMPEONES", "campeón con una sola victoria en la serie o la final", short, "INFO",
        "si el formato es a más partidas, faltan las otras: el campeón puede estar mal", t0)
    if _cols(con, "ar_player_pending"):                       # fichas de jugadores (kifumaster/jugadores.py)
        t0 = time.perf_counter()
        pend = q("SELECT fuente, nombre, ref, motivo, candidatos, rank, games FROM ar_player_pending ORDER BY rank, nombre")
        limpio = lambda r: {k: v for k, v in r.items() if v is not None}
        add("J1", "JUGADORES", "jugador del top 100 de goratings sin ficha nuestra", [limpio(r) for r in pend if r["fuente"] == "goratings" and (r["rank"] or 999) <= 100],
            "WARNING", "sin_jugador: no tenemos ese nombre (alias en gogod_alias.txt); ambiguo: varios nuestros se llaman así (jugadores_ids.txt)", t0)
        add("J2", "JUGADORES", "jugador de Wikidata que no se enlaza (varios candidatos o dos fichas)", [limpio(r) for r in pend if r["fuente"] == "wikidata"],
            "INFO", "si importa, decidirlo en kifumaster/jugadores_ids.txt («Nombre = Q123» o «Nombre = -»)", t0)
        add("J3", "JUGADORES", "jugadores_ids.txt con un nombre que no existe", [limpio(r) for r in pend if r["fuente"] == "ids"], "WARNING",
            "el nombre tiene que ser exactamente el nuestro", t0)
        ult = con.execute("SELECT MAX(date) FROM ar_player_ratings").fetchone()[0]
        hoy = today if isinstance(today, datetime.date) else datetime.date.fromisoformat(str(today)[:10])
        viejo = ult and (hoy - datetime.date.fromisoformat(ult)).days > 14
        add("J4", "JUGADORES", "la última lista de goratings tiene más de dos semanas", [{"detail": f"última lista: {ult}"}] if viejo else [], "WARNING",
            "mirar el registro de jugadores_bajar en la pasada diaria del servidor", t0)
    if _cols(con, "ar_warnings"):
        for tipo, (cid, sev, title, note) in AVISOS.items():
            t0 = time.perf_counter()
            add(cid, "COMPETICIONES", title, [{k: v for k, v in r.items() if v} for r in q("""SELECT w.tournament_slug AS torneo, e.label AS edicion, w.game_id AS id,
                w.detalle AS detail FROM ar_warnings w LEFT JOIN ar_editions e ON e.id = w.edition_id WHERE w.tipo = ? ORDER BY w.rowid""", (tipo,))], sev, note, t0)
    checks.append({"id": "T", "section": "_", "title": "_", "severity": "_", "elapsed_ms": round((time.perf_counter() - t_all) * 1000.0, 1)})
    return checks


# avisos que deja kifu_build en ar_warnings (competiciones.py y catalogo.py): tipo → (id, gravedad, título, nota)
AVISOS = collections.OrderedDict([
    ("config", ("K1", "ERROR", "fichero de una competición con errores", "kifumaster/competiciones/<torneo>.json: mientras tanto, el torneo se queda sin ordenar")),
    ("sin_fase", ("K2", "WARNING", "partida sin fase («Unsorted»)", "ninguna fuente dice de qué ronda es: añadir la traducción al fichero de la competición")),
    ("sobran", ("K3", "WARNING", "fase con más partidas de las que caben", "una repetida, una de otro torneo o un cambio de formato")),
    ("faltan", ("K4", "WARNING", "fase a la que le faltan partidas", "ya se ha jugado la ronda siguiente, o la edición ha terminado")),
    ("cuadro", ("K5", "WARNING", "juega una ronda sin haber ganado la anterior", "un resultado o una fase mal puestos")),
    ("nombre_nuevo", ("K6", "WARNING", "torneo de otra fuente que parece una competición configurada", "si lo es, añadir el nombre a su fichero")),
    ("entrenamiento", ("K7", "WARNING", "partida de entrenamiento dentro de un torneo", "kifubara la tiene como entrenamiento y en ningún torneo: correcciones.txt, «ocultar»")),
    ("ganador", ("K8", "INFO", "ganador distinto en dos fuentes", "decide el SGF; si no hay, Go to Everyone")),
    ("jugador_desconocido", ("K9", "WARNING", "partida que no entra por un nombre que no conocemos", "añadir el alias a gogod_alias.txt")),
    ("jugador_parecido", ("K10", "INFO", "jugador que solo da GtE o kifubara, con un nombre casi igual a otro", "si es el mismo, añadir el alias a gogod_alias.txt")),
    ("resultado_dudoso", ("K11", "WARNING", "resultado que no cuadra con el cuadro", "quien pierde juega la ronda siguiente: el resultado está al revés o la partida es de otra ronda")),
])


_AUDIT_CACHE = {"key": None, "checks": None}


SIN_CORTE = ("A", "S", "T", "J")                                   # integridad y estado actual: no tienen año


def _corte_path():
    return os.path.join(os.path.dirname(aa.db_path()), "audit_corte.json")


def audit_corte(nuevo=None):
    """Año de corte del Audit, guardado junto a archive.db (la pasada diaria solo sustituye archive.db). nuevo: "" o "0"
    lo quita; un año lo pone. Devuelve el que queda (int o None)."""
    p = _corte_path()
    if nuevo is not None:
        anio = int(nuevo) if str(nuevo).strip().isdigit() and int(nuevo) > 0 else None
        tmp = p + ".new"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"corte": anio}, f)
        os.replace(tmp, p)
        return anio
    try:
        with open(p, encoding="utf-8") as f:
            v = json.load(f).get("corte")
        return int(v) if v else None
    except (OSError, ValueError, TypeError):
        return None


def _anio_ejemplo(e, ediciones, fechas):
    """Año de un ejemplo del Audit: el de fin de su edición si la nombra; si no, el de su partida o su fecha. None: sin año."""
    if e.get("torneo") and e.get("edicion") is not None:
        y = ediciones.get((e["torneo"], str(e["edicion"])))
        if y:
            return y
    if isinstance(e.get("date"), str) and e["date"][:4].isdigit():
        return int(e["date"][:4])
    gid = e.get("id") or (e.get("ids") or "").split(",")[0]
    return fechas.get(gid) if isinstance(gid, str) else None


def aplicar_corte(con, checks, corte):
    """Quita de cada check los ejemplos de antes del año de corte; hidden: cuántos. Sin corte, igual."""
    if not corte:
        return checks
    ediciones = {}
    for slug, sl, lab, a, b in con.execute("SELECT tournament_slug, slug, label, date_from, date_to FROM ar_editions"):
        y = (b or a or "")[:4]
        if y.isdigit():
            ediciones[(slug, str(sl))] = ediciones[(slug, str(lab or sl))] = int(y)
    ids = {x for c in checks for e in c.get("examples", []) for x in [e.get("id") or (e.get("ids") or "").split(",")[0]] if isinstance(x, str) and x}
    fechas = {}
    for i in range(0, len(ids), 500):
        lote = list(ids)[i:i + 500]
        for gid, d in con.execute(f"SELECT id, date FROM ar_games WHERE id IN ({','.join('?' * len(lote))})", lote):
            if (d or "")[:4].isdigit():
                fechas[gid] = int(d[:4])
    out = []
    for c in checks:
        if str(c["id"]).startswith(SIN_CORTE) or not c.get("examples"):
            out.append(c); continue
        quedan = [e for e in c["examples"] if (_anio_ejemplo(e, ediciones, fechas) or corte) >= corte]
        oculto = c["count"] - len(quedan) if len(c["examples"]) == c["count"] else len(c["examples"]) - len(quedan)
        c = dict(c, examples=quedan, count=c["count"] - oculto, hidden=oculto)
        if not c["count"] and c["severity"] not in ("SKIP",):
            c["severity"] = "PASS"
        out.append(c)
    return out


def _audit_completo(skip):
    """La auditoría entera, guardada mientras no cambien archive.db ni los SGF del servidor."""
    con = aa._connect()
    try:
        key = (os.stat(aa.db_path()).st_mtime_ns, len(aa.sgf_ids()), skip, _today().isoformat())
        if _AUDIT_CACHE["key"] != key:
            _AUDIT_CACHE.update(key=key, checks=run_audit(con, limit=None, skip_integrity=skip))
        return _AUDIT_CACHE["checks"]
    finally:
        con.close()


# ── avisos marcados («acknowledged»): ya sabemos que están y no tienen arreglo por ahora ──
SIN_ACK = ("A", "T")                                          # la integridad de la base no se marca: se arregla


def _ack_path():
    return os.path.join(os.path.dirname(aa.db_path()), "audit_ack.json")


def ack_key(cid, ejemplo):
    """La marca va con el contenido del aviso: si cambia («3 de 16» → «5 de 16»), vuelve a salir."""
    txt = json.dumps({k: v for k, v in ejemplo.items() if not k.startswith("_")}, sort_keys=True, ensure_ascii=False)
    return f"{cid}:" + hashlib.sha1(txt.encode("utf-8")).hexdigest()[:16]


def leer_acks():
    try:
        with open(_ack_path(), encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def guardar_acks(acks):
    p = _ack_path()
    with open(p + ".new", "w", encoding="utf-8") as f:
        json.dump(acks, f, ensure_ascii=False, indent=1, sort_keys=True)
    os.replace(p + ".new", p)


def aplicar_acks(checks, acks, mostrar=False):
    """Quita los avisos marcados de cada check (acked: cuántos; con mostrar, la lista con su nota) y pone a cada ejemplo
    su clave (_key) para marcarlo. Las marcas de avisos que ya no salen se olvidan. Devuelve (checks, acks que siguen)."""
    vivos, out = {}, []
    for c in checks:
        if str(c["id"]).startswith(SIN_ACK) or not c.get("examples"):
            out.append(c); continue
        quedan, marcados = [], []
        for e in c["examples"]:
            k = ack_key(c["id"], e)
            if k in acks:
                vivos[k] = acks[k]
                marcados.append(dict(e, _key=k, _nota=acks[k].get("nota", ""), _fecha=acks[k].get("fecha", "")))
            else:
                quedan.append(dict(e, _key=k))
        c = dict(c, examples=quedan, count=c["count"] - len(marcados), acked=len(marcados))
        if mostrar:
            c["acked_examples"] = marcados
        if not c["count"] and c["severity"] != "SKIP":
            c["severity"] = "PASS"
        out.append(c)
    return out, vivos


def handle_audit(qs):
    """La auditoría entera tarda unos segundos con el archivo completo: se guarda mientras no cambien archive.db
    ni los SGF del servidor (ver el detalle de un check no la repite)."""
    verbose = aa._one(qs, "verbose") == "1"
    skip = aa._one(qs, "skip_integrity") == "1"
    checks = _audit_completo(skip)
    acks = leer_acks()
    checks, vivos = aplicar_acks(checks, acks, aa._one(qs, "show_acked") == "1")
    if len(vivos) != len(acks) and not skip:                  # lo marcado que ya no sale (arreglado): fuera
        guardar_acks(vivos)
    corte = audit_corte(qs["corte"][0]) if "corte" in qs else audit_corte()
    con = aa._connect()
    try:
        checks = aplicar_corte(con, checks, corte)
    finally:
        con.close()
    checks = [dict(c, examples=c["examples"] if verbose else c["examples"][:20]) if "examples" in c else dict(c) for c in checks]
    total = checks.pop()["elapsed_ms"] if checks and checks[-1]["id"] == "T" else 0
    n = collections.Counter(c["severity"] for c in checks)
    rep = {"checks": checks, "elapsed_ms": total, "ok": n["ERROR"] == 0, "corte": corte, "acked": sum(c.get("acked", 0) for c in checks),
           "summary": {"errors": n["ERROR"], "warnings": n["WARNING"], "info": n["INFO"], "pass": n["PASS"], "checks_total": len(checks)}}
    wanted = {c.strip() for c in (aa._one(qs, "check") or "").split(",") if c.strip()}
    if wanted:
        rep["checks"] = [c for c in rep["checks"] if str(c["id"]) in wanted]
    if aa._one(qs, "summary") == "1":
        for c in rep["checks"]:
            c["examples"] = []
            c.pop("acked_examples", None)
    return rep


def handle_audit_ack(qs):
    """/archive/audit_ack?check=ID&key=K[&nota=…]: marca un aviso; &off=1 lo desmarca; &all=1 (sin key) marca todos los
    que el check tiene ahora (los que salgan después se verán). Responde {"ok", "acked"}."""
    cid = aa._one(qs, "check") or ""
    if not cid or str(cid).startswith(SIN_ACK):
        return {"error": "ese check no se puede marcar"}, 400
    check = next((c for c in _audit_completo(False) if str(c["id"]) == cid), None)
    if check is None:
        return {"error": "no existe ese check"}, 404
    acks = leer_acks()
    nota = (aa._one(qs, "nota") or "")[:200]
    hoy = _today().isoformat()
    actuales = {ack_key(cid, e): e for e in check.get("examples", [])}
    if aa._one(qs, "all") == "1":
        quiero = list(actuales)
    else:
        k = aa._one(qs, "key") or ""
        if aa._one(qs, "off") == "1":
            acks.pop(k, None); guardar_acks(acks)
            return {"ok": True, "acked": 0}
        if k not in actuales:
            return {"error": "ese aviso ya no está"}, 404
        quiero = [k]
    for k in quiero:
        acks[k] = {"check": cid, "aviso": actuales[k], "nota": nota or acks.get(k, {}).get("nota", ""), "fecha": acks.get(k, {}).get("fecha", hoy)}
    guardar_acks(acks)
    return {"ok": True, "acked": len(quiero)}


# ── /archive/fix: arreglos a mano desde la página (el botón Fix) ──
# Se guardan en archive/arreglos.json, junto a archive.db; kifumaster/arreglos.py los lee en cada pasada (kifu_build), así que
# sobreviven a todas las reconstrucciones. Ocultar, el resultado y quitar el SGF se notan al momento (se tocan también en la
# archive.db publicada y en /archive/sgf); fase, edición, jugadores y unir jugadores, en la próxima pasada (--solo-catalogo).
FIX_TIPOS = {"ocultar": "Hide the game (duplicate, not from here)", "sin_sgf": "Remove the SGF (it belongs to another game)",
             "resultado": "Change the result", "fase": "Change the phase", "edicion": "Move to another edition",
             "negras": "Change Black", "blancas": "Change White", "unir": "Same player (merge two names)"}
FIX_AL_MOMENTO = {"ocultar", "resultado", "sin_sgf"}
RESULTADO_RE = re.compile(r"^(?:[BW]\+(?:R|T|F|\d+(?:\.\d+)?)|Void|Draw|Jigo)$", re.I)


def _fix_path():
    return os.path.join(os.path.dirname(aa.db_path()), "arreglos.json")


def leer_arreglos():
    try:
        with open(_fix_path(), encoding="utf-8") as f:
            d = json.load(f)
        return d.get("arreglos", []) if isinstance(d, dict) else []
    except (OSError, ValueError):
        return []


def _guardar_arreglos(lst):
    p = _fix_path()
    with open(p + ".new", "w", encoding="utf-8") as f:
        json.dump({"arreglos": lst}, f, ensure_ascii=False, indent=1)
    os.replace(p + ".new", p)


def sin_sgf_ids():
    """Partidas cuyo SGF se ha quitado a mano: /archive/sgf no lo da aunque el fichero siga en disco."""
    return {a["partida"] for a in leer_arreglos() if a.get("activo") and a.get("tipo") == "sin_sgf"}


def _rw():
    con = sqlite3.connect(aa.db_path(), timeout=10)
    con.row_factory = sqlite3.Row
    return con


def _fix_opciones(gid):
    con = aa._connect()
    try:
        g = con.execute("""SELECT g.id, g.date, g.result, g.visible, g.has_sgf, pb.name AS black, pw.name AS white, e.tournament_slug AS torneo,
                           e.slug AS edicion, e.label AS edicion_label, s.event_name AS seccion FROM ar_games g JOIN ar_editions e ON e.id = g.edition_id
                           LEFT JOIN ar_sections s ON s.id = g.section_id LEFT JOIN ar_players pb ON pb.id = g.black_id
                           LEFT JOIN ar_players pw ON pw.id = g.white_id WHERE g.id = ?""", (gid,)).fetchone()
        if g is None:
            return {"error": "not found"}, 404
        fases = [{"id": f, "name": n} for f, n in con.execute("SELECT fase, nombre FROM ar_phases WHERE tournament_slug = ? ORDER BY ord", (g["torneo"],))] \
            if _cols(con, "ar_phases") else []
        eds = [{"id": f"{g['torneo']}/{r[0]}", "name": r[1] or r[0]} for r in con.execute(
            "SELECT slug, label FROM ar_editions WHERE tournament_slug = ? ORDER BY ord", (g["torneo"],))]
        return {"game": dict(g), "tipos": FIX_TIPOS, "fases": fases, "ediciones": eds,
                "arreglos": [a for a in leer_arreglos() if a.get("partida") == gid]}
    finally:
        con.close()


def _al_momento(a, deshacer=False):
    """Lo que se nota sin reconstruir: en la archive.db publicada (la pasada diaria lo vuelve a aplicar desde arreglos.json)."""
    if a["tipo"] not in FIX_AL_MOMENTO or a["tipo"] == "sin_sgf":
        return
    con = _rw()
    try:
        if a["tipo"] == "ocultar":
            con.execute("UPDATE ar_games SET visible = ? WHERE id = ?", (1 if deshacer else 0, a["partida"]))
        else:
            con.execute("UPDATE ar_games SET result = ? WHERE id = ?", (a.get("antes") if deshacer else a["valor"], a["partida"]))
        con.commit()
    finally:
        con.close()


def handle_fix(qs):
    """/archive/fix?partida=ID → las opciones y los arreglos de esa partida.
    &tipo=T&valor=V[&nota=N] → guarda un arreglo (unir: valor «el que se queda = el otro nombre»; sin partida).
    /archive/fix?deshacer=N → lo desactiva.  /archive/fix?lista=1 → todos."""
    if aa._one(qs, "lista") == "1":
        return {"arreglos": leer_arreglos(), "tipos": FIX_TIPOS}
    lst = leer_arreglos()
    if aa._one(qs, "deshacer"):
        n = aa._int(qs, "deshacer")
        a = next((x for x in lst if x.get("n") == n and x.get("activo")), None)
        if a is None:
            return {"error": "no existe ese arreglo"}, 404
        a["activo"], a["deshecho"] = False, _today().isoformat()
        _guardar_arreglos(lst)
        _al_momento(a, deshacer=True)
        return {"ok": True, "arreglo": a}
    gid, tipo = aa._one(qs, "partida"), aa._one(qs, "tipo")
    if gid and not tipo:
        return _fix_opciones(gid)
    if tipo not in FIX_TIPOS:
        return {"error": "tipo de arreglo desconocido"}, 400
    valor, nota = (aa._one(qs, "valor") or "").strip(), (aa._one(qs, "nota") or "").strip()[:200]
    op = _fix_opciones(gid) if gid else None
    if tipo != "unir" and (not gid or isinstance(op, tuple)):
        return {"error": "falta la partida o no existe"}, 400
    g = op["game"] if op else None
    con = aa._connect()
    try:
        if tipo == "resultado" and not RESULTADO_RE.match(valor):
            return {"error": "resultado no válido (B+R, W+1.5, B+T, Void, Jigo…)"}, 400
        if tipo == "fase" and valor not in {f["id"] for f in op["fases"]}:
            return {"error": "esa fase no es de este torneo"}, 400
        if tipo == "edicion" and valor not in {e["id"] for e in op["ediciones"]}:
            return {"error": "esa edición no es de este torneo"}, 400
        if tipo in ("negras", "blancas") and not con.execute("SELECT 1 FROM ar_players WHERE name = ?", (valor,)).fetchone():
            return {"error": "no hay ningún jugador con ese nombre (tiene que ser uno que ya exista)"}, 400
        if tipo == "unir":
            a_, _, b_ = valor.partition("=")
            a_, b_ = a_.strip(), b_.strip()
            existe = lambda n: con.execute("SELECT 1 FROM ar_players WHERE name = ?", (n,)).fetchone()
            if not a_ or not b_ or a_ == b_ or not existe(a_) or not existe(b_):
                return {"error": "hacen falta dos jugadores que existan: «el que se queda = el otro nombre»"}, 400
            valor = f"{a_} = {b_}"
        if tipo in ("ocultar", "sin_sgf"):
            valor = ""
    finally:
        con.close()
    for x in lst:                                             # el mismo arreglo de antes para esa partida, sustituido
        if x.get("activo") and x.get("tipo") == tipo and x.get("partida") == gid and (tipo != "unir" or x.get("valor") == valor):
            x["activo"], x["deshecho"] = False, _today().isoformat()
    a = {"n": max([x.get("n", 0) for x in lst] or [0]) + 1, "fecha": _today().isoformat(), "tipo": tipo, "partida": gid, "valor": valor,
         "nota": nota, "activo": True, "antes": g["result"] if g and tipo == "resultado" else None,
         "que": f"{g['date']} {g['black']} – {g['white']} ({g['torneo']} {g['edicion_label'] or g['edicion']})" if g else valor}
    lst.append(a)
    _guardar_arreglos(lst)
    _al_momento(a)
    return {"ok": True, "arreglo": a, "al_momento": tipo in FIX_AL_MOMENTO}


NEW_DAYS = 14


def handle_new(qs):
    """/archive/new[?days=14]: las partidas visibles que han conseguido su SGF en los últimos días (sgf_since de
    kifu_build), de la más reciente a la más antigua; como mucho 600."""
    try:
        days = max(1, min(90, int(aa._one(qs, "days") or NEW_DAYS)))
    except ValueError:
        days = NEW_DAYS
    since = (_today() - datetime.timedelta(days=days)).isoformat()
    con = aa._connect()
    try:
        cols = {r[1] for r in con.execute("PRAGMA table_info(ar_games)")}
        if "sgf_since" not in cols:
            return {"ready": False, "days": days, "games": []}
        have = aa.sgf_ids()
        out = []
        for r in con.execute(f"""SELECT {aa._GAME_COLS}, g.nivel, g.ronda, g.sgf_since {aa._GAME_FROM}
                                 WHERE g.visible = 1 AND g.sgf_since >= ? ORDER BY g.sgf_since DESC, g.date DESC, g.id LIMIT 600""", (since,)):
            d = dict(r)
            d["has_sgf"] = d["id"] in have
            out.append(d)
        total = con.execute("SELECT COUNT(*) FROM ar_games WHERE visible = 1 AND sgf_since >= ?", (since,)).fetchone()[0]
        return {"ready": True, "days": days, "total": total, "games": out}
    finally:
        con.close()


ROUTES = {
    "/archive/new": handle_new,
    "/archive/follow": handle_follow,
    "/archive/edition": handle_edition,
    "/archive/champions": handle_champions,
    "/archive/audit": handle_audit,
    "/archive/audit_ack": handle_audit_ack,
    "/archive/fix": handle_fix,
    "/archive/agenda": handle_agenda,
}
aa.GET_ROUTES.update({k: aa.guarded(v) for k, v in ROUTES.items()})

# un SGF quitado a mano (Fix «Remove the SGF») deja de existir para la página al momento, aunque el fichero siga en disco hasta la
# próxima pasada: se filtra en sgf_map, que usan /archive/sgf y todo lo que cuenta SGF
_sgf_map_disco = aa.sgf_map
_SIN_SGF = {"clave": None, "mapa": None}


def _sgf_map_sin_quitados():
    m = _sgf_map_disco()
    try:
        mt = os.stat(_fix_path()).st_mtime_ns
    except OSError:
        return m
    if _SIN_SGF["clave"] != (id(m), mt):
        quitar = sin_sgf_ids()
        _SIN_SGF.update(clave=(id(m), mt), mapa={k: v for k, v in m.items() if k not in quitar} if quitar else m)
    return _SIN_SGF["mapa"]


aa.sgf_map = _sgf_map_sin_quitados
