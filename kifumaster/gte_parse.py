#!/usr/bin/env python3
"""Interpreta las páginas de Go to Everyone que guarda gte_leer.py (docs/WORKPLAN_CATALOGO.md, G2).

    python kifumaster/gte_parse.py                       todas las páginas de data/gte → data/gte/partidas.tsv
    python kifumaster/gte_parse.py data/gte/jp/honinbo/81.html    una página, en pantalla

De cada página sale una lista de partidas con: torneo (país/código), edición, fase (el título <h3> de la sección),
ronda (cabecera de columna, de la tabla o el <h4>), ganador, perdedor, resultado (B+R, W+1.5…; vacío si no consta),
fecha («MM-DD» o «AAAA-MM-DD», como la da GtE) y kifu (el id del enlace de GtE, si lo hay). El año de las fechas
«MM-DD» se decide después, al cruzar con las otras fuentes.

Tipos de tabla que conoce (los que usa GtE):
  - título (`title-*`): una fila por jugador y una columna por partida; la partida está en la fila del ganador.
  - cuadro (`tournament-*` y las `inner-table` de las preliminares): eliminatoria; cada casilla de resultado cubre
    con `rowspan` a los jugadores que se enfrentaron, y en ella están el ganador, el resultado y la fecha.
  - liga (`league-*`): tabla cruzada; en la casilla (fila i, columna j) está la partida de i contra j: con resultado si
    ganó i, «X» si perdió.
  - ligas por equipos (listas `al_winloss` / `kl_winloss`): por jornada, cada tablero con los dos jugadores; el
    resultado lleva el color del ganador.
Nombres: sin el rango entre paréntesis («Shibano Toramaru(K)» → «Shibano Toramaru»).
"""
import glob, html.parser, json, os, re, sys

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.environ.get("KIFU_DATA", os.path.join(HERE, "data"))
DIR = os.path.join(DATA, "gte")
OUT = os.path.join(DIR, "partidas.tsv")
COLS = ["torneo", "edicion", "fase", "ronda", "ganador", "perdedor", "resultado", "fecha", "kifu", "tipo"]
VOID = {"br", "img", "meta", "link", "input", "hr", "col", "source", "wbr"}
RESULT = re.compile(r"^[BW]\+(R|T|F|\d+(\.\d+)?|Resign|Time)$", re.I)
DATE = re.compile(r"^(\d{4}-)?\d{2}-\d{2}$")


# ── DOM mínimo y tolerante (GtE escribe <TABLE>/<TR> en mayúsculas, sin <tbody> y a veces sin cerrar) ──

class Node:
    __slots__ = ("tag", "attrs", "children", "parent")

    def __init__(self, tag, attrs=None, parent=None):
        self.tag, self.attrs, self.children, self.parent = tag, dict(attrs or {}), [], parent

    def cls(self):
        return self.attrs.get("class", "") or ""

    def iter(self):
        yield self
        for c in self.children:
            if isinstance(c, Node):
                yield from c.iter()

    def find_all(self, tag):
        return [n for n in self.iter() if n.tag == tag]

    def text(self):
        out = []
        for c in self.children:
            out.append(c.text() if isinstance(c, Node) else c)
        return re.sub(r"\s+", " ", "".join(out)).strip()


class Builder(html.parser.HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = Node("#root")
        self.cur = self.root

    def _close_to(self, tags, stop=("table", "ul", "ol", "#root")):
        """Cierra hasta el último abierto de `tags` (sin salir de la tabla o lista en curso)."""
        n = self.cur
        while n is not None and n.tag not in stop:
            if n.tag in tags:
                self.cur = n.parent
                return
            n = n.parent

    def handle_starttag(self, tag, attrs):
        tag = tag.lower()
        if tag in ("td", "th"):
            self._close_to({"td", "th"})
        elif tag == "tr":
            self._close_to({"td", "th"}); self._close_to({"tr"})
        node = Node(tag, attrs, self.cur)
        self.cur.children.append(node)
        if tag == "br":
            self.cur.children.append(" ")
        if tag not in VOID:
            self.cur = node

    def handle_startendtag(self, tag, attrs):
        self.cur.children.append(Node(tag.lower(), attrs, self.cur))
        if tag.lower() == "br":
            self.cur.children.append(" ")

    def handle_endtag(self, tag):
        tag = tag.lower()
        if tag in VOID:
            return
        n = self.cur
        while n is not None and n.tag != tag:
            n = n.parent
        if n is not None and n.parent is not None:
            self.cur = n.parent

    def handle_data(self, data):
        self.cur.children.append(data)


def parse_html(text):
    b = Builder()
    b.feed(text)
    b.close()
    return b.root


# ── utilidades ──

def clean_name(s):
    s = re.sub(r"^\s*\([a-z]{2,3}\)\s*", "", s.strip(), flags=re.I)     # prefijo de país: «(jp)Fujisawa Rina»
    s = re.sub(r"\s*\([^)]*\)?\s*$", "", s.strip())                    # rango: «Ida Atsushi(9d)», «(Honinbo)», «(9d» sin cerrar
    return re.sub(r"\s+", " ", s).strip()


def _segments(node):
    """Texto de un nodo partido por <br>: [(texto, kifu)] (el kifu, si el trozo es un enlace)."""
    segs, buf, kifu = [], [], ""

    def flush():
        nonlocal buf, kifu
        t = re.sub(r"\s+", " ", "".join(buf)).strip()
        if t:
            segs.append((t, kifu))
        buf, kifu = [], ""

    def walk(n):
        nonlocal kifu
        for c in n.children:
            if isinstance(c, Node):
                if c.tag == "br":
                    flush()
                elif c.tag == "a" and "/kifu/" in c.attrs.get("href", ""):
                    flush(); buf.append(c.text()); kifu = c.attrs["href"].rstrip("/").split("/")[-1]; flush()
                else:
                    walk(c)
            else:
                buf.append(c)
    walk(node)
    flush()
    return segs


def result_groups(cell):
    """Partidas de una casilla: una lista de [(texto, kifu)] por partida. Normalmente una; en las finales a varias
    partidas, un <span class="tournament-result match"> por partida. Sin spans (páginas antiguas), el texto partido por <br>."""
    groups = [n for n in cell.iter() if n.tag == "span" and "tournament-result" in n.cls().split()]
    out = []
    for gnode in groups:
        items = []
        for it in gnode.children:
            if isinstance(it, Node) and "tournament-result-item" in it.cls().split():
                a = next((x for x in it.iter() if x.tag == "a" and "/kifu/" in x.attrs.get("href", "")), None)
                items.append((it.text(), a.attrs["href"].rstrip("/").split("/")[-1] if a is not None else ""))
        out.append((items, "match" in gnode.cls().split()))
    if not out:
        segs = _segments(cell)
        if segs:
            out.append((segs, False))
    return out


def result_items(cell):
    """Los elementos de la (primera) partida de una casilla, como (texto, kifu o '')."""
    g = result_groups(cell)
    return g[0][0] if g else []


def cell_link(cell):
    a = next((x for x in cell.iter() if x.tag == "a" and "/kifu/" in x.attrs.get("href", "")), None)
    if a is None:
        return "", ""
    return a.text(), a.attrs["href"].rstrip("/").split("/")[-1]


def grid(table):
    """Tabla → lista de filas; cada fila, lista de (celda, es_inicio) por columna, con rowspan/colspan resueltos."""
    rows = [r for r in table.iter() if r.tag == "tr" and r.parent is not None]
    rows = [r for r in rows if _owner_table(r) is table]
    g, pending = [], {}                                    # pending[(fila, col)] = celda que la ocupa
    for i, tr in enumerate(rows):
        row, col = [], 0
        cells = [c for c in tr.children if isinstance(c, Node) and c.tag in ("td", "th")]
        for c in cells:
            while (i, col) in pending:
                row.append((pending.pop((i, col)), False)); col += 1
            rs = int(c.attrs.get("rowspan", "1") or 1)
            cs = int(c.attrs.get("colspan", "1") or 1)
            for k in range(cs):
                row.append((c, k == 0));
                for r in range(1, rs):
                    pending[(i + r, col + k)] = c
            col += cs
        while (i, col) in pending:
            row.append((pending.pop((i, col)), False)); col += 1
        g.append(row)
    return g


def _owner_table(n):
    p = n.parent
    while p is not None and p.tag != "table":
        p = p.parent
    return p


# ── tipos de tabla ──

def parse_title(table):
    """Partida por el título: cabecera con la ronda y la fecha completa; la partida está en la fila del ganador."""
    g = grid(table)
    if not g:
        return []
    head = [c for c, _ in g[0]]
    players = [(i, clean_name(r[0][0].text())) for i, r in enumerate(g) if i > 0 and r and r[0][0].tag == "td"]
    games = []
    for j in range(1, len(head)):
        items = [t for t, _ in result_items(head[j])] or [head[j].text()]
        ronda = items[0] if items else ""
        fecha = next((t for t in items if DATE.match(t)), "")
        winners = []
        for i, name in players:
            if j >= len(g[i]):
                continue
            cell = g[i][j][0]
            res, kifu = cell_link(cell)
            txt = cell.text()
            if res or RESULT.match(txt) or txt in ("O", "○", "◯"):
                winners.append((name, res or (txt if RESULT.match(txt) else ""), kifu))
        if len(winners) == 1 and len(players) == 2:
            w, res, kifu = winners[0]
            loser = next(n for _, n in players if n != w)
            games.append(dict(ronda=ronda, ganador=w, perdedor=loser, resultado=res, fecha=fecha, kifu=kifu, tipo="titulo"))
    return games


def parse_bracket(table):
    """Eliminatoria. Columna 0: jugadores (una fila cada uno). Cada casilla de resultado (columna k ≥ 1) cubre las filas
    de los dos lados que se enfrentan; quién llega por cada lado es el ganador de la casilla anterior que cubre ese lado
    o, si no la hay (jugador con pase directo), el jugador de esa fila."""
    g = grid(table)
    if not g:
        return []
    header = g[0] if g and all(c.tag == "th" for c, _ in g[0] if c is not None) else None
    body = g[1:] if header else g
    off = 1 if header else 0
    names = []
    for r in body:
        c = r[0][0] if r else None
        names.append(clean_name(c.text()) if c is not None and c.tag == "td" else "")
    ncols = max((len(r) for r in body), default=0)
    heads = []
    for c, _ in (header or []):                             # «1st round», «Semifinals 2021-01-10» (sin sede ni extras)
        its = [t for t, _ in result_items(c)] if any(n.tag == "span" for n in c.iter()) else []
        heads.append(" ".join(t for t in its[:2] if t) if its else c.text())
    # casillas de resultado por columna: (fila inicio, fila fin, celda)
    spans = {}
    for k in range(1, ncols):
        k_spans, seen = [], set()
        for i, r in enumerate(body):
            if k < len(r) and r[k][1]:
                c = r[k][0]
                rs = int(c.attrs.get("rowspan", "1") or 1)
                if id(c) not in seen and result_groups(c):
                    seen.add(id(c)); k_spans.append((i, i + rs, c))
        spans[k] = k_spans
    winner_of = {}                                          # (k, ini, fin) → ganador
    n_rows = len(names)

    def sides(k, a, b):
        """Los lados que llegan a la casilla [a, b) de la columna k: los tramos máximos de columnas anteriores dentro
        de [a, b) (su ganador) y las filas sueltas que no cubre ninguno (el jugador de la fila: pase directo)."""
        inner = [(ini, fin, kk) for kk in range(1, k) for ini, fin, _ in spans.get(kk, []) if a <= ini and fin <= b and (ini, fin) != (a, b)]
        maxi = [t for t in inner if not any(o[0] <= t[0] and t[1] <= o[1] and (o[0], o[1]) != (t[0], t[1]) for o in inner)]
        best = {}
        for ini, fin, kk in maxi:                            # el mismo tramo en varias columnas: la más avanzada
            if (ini, fin) not in best or kk > best[(ini, fin)]:
                best[(ini, fin)] = kk
        parts = [(ini, fin, winner_of.get((kk, ini, fin), "")) for (ini, fin), kk in best.items()]
        covered = {x for ini, fin, _ in parts for x in range(ini, fin)}
        parts += [(x, x + 1, names[x]) for x in range(a, min(b, n_rows)) if x not in covered and names[x]]
        return [w for _, _, w in sorted(parts)]

    games = []
    for k in range(1, ncols):
        hd = heads[k] if k < len(heads) else ""
        hdate = next((t for t in re.findall(r"(\d{4}-\d{2}-\d{2}|\b\d{2}-\d{2}\b)", hd)), "")
        ronda = re.sub(r"\s*((\d{4}-)?\d{2}-\d{2}|[,~]\s*\d{1,2}(-\d{2})?)\s*", " ", hd)
        ronda = re.sub(r"\s+", " ", ronda).strip()
        for ini, fin, c in spans[k]:
            groups = result_groups(c)
            lados = sides(k, ini, fin)
            first_w = ""
            for items, is_match in groups:
                texts = [t for t, _ in items]
                kifu = next((kf for _, kf in items if kf), "")
                res = next((t for t in texts if RESULT.match(t)), "")
                fecha = next((t for t in texts if DATE.match(t)), "") or hdate
                label = texts[0] if is_match and texts and not RESULT.match(texts[0]) and len(texts) >= 3 else ""
                names_ = [t for t in (texts[1:] if label else texts) if t and not RESULT.match(t) and not DATE.match(t)]
                w = clean_name(names_[0]) if names_ else ""
                if not is_match:
                    first_w = first_w or w                   # quien pasa, aunque no conste la partida (pase, sin resultado)
                if not res and not kifu:
                    continue                                 # resumen («won by 2-1»), sin jugar o sin resultado
                first_w = first_w or w
                loser = next((x for x in lados if x and x != w), "") if w and len(lados) == 2 else ""
                games.append(dict(ronda=(ronda + (" " + label if label else "")).strip(), ganador=w, perdedor=loser,
                                  resultado=res, fecha=fecha, kifu=kifu, tipo="cuadro"))
            if groups and len(groups) > 1:
                # ganador de la serie: el que más partidas gana
                ws = [g_["ganador"] for g_ in games[-len(groups):] if g_["ganador"]]
                first_w = max(set(ws), key=ws.count) if ws else first_w
            winner_of[(k, ini, fin)] = first_w
    return games


def parse_league(table):
    """Tabla cruzada. Dos formatos: (a) la columna j es el rival j (mismo orden que las filas); (b) la casilla nombra al
    rival («Komatsu Hideki | B+0.5 | 09-17»). La partida aparece en la fila del ganador (con resultado o kifu); en la
    del perdedor, «X»."""
    g = grid(table)
    if len(g) < 2:
        return []
    head = [c for c, _ in g[0]]
    name_col = next((j for j, c in enumerate(head) if c.text().lower() in ("players", "player", "name")), 1)
    first = next((j for j, c in enumerate(head) if j > name_col and c.tag == "td"), name_col + 1)
    rows = [r for r in g[1:] if len(r) > name_col and r[name_col][0].tag == "td"]
    names = [clean_name(r[name_col][0].text()) for r in rows]
    games = []
    for i, r in enumerate(rows):
        seen = set()
        for j in range(name_col + 1, len(r)):
            cell, start = r[j]
            if not start or id(cell) in seen:
                continue
            seen.add(id(cell))
            for items, _ in result_groups(cell):
                texts = [t for t, _ in items]
                kifu = next((kf for _, kf in items if kf), "")
                if not texts:
                    continue
                if len(texts) >= 2 and not RESULT.match(texts[0]) and not DATE.match(texts[0]) \
                        and texts[0] not in ("X", "×", "O", "○", "◯", "-") and (RESULT.match(texts[1]) or texts[1] in ("X", "×", "O", "○", "◯") or kifu):
                    opp, outcome = clean_name(texts[0]), texts[1]           # formato (b)
                else:
                    k = j - first
                    if k < 0 or k >= len(rows) or k == i:
                        continue
                    opp, outcome = names[k], texts[0]                       # formato (a)
                if outcome in ("X", "×", "x", "●", "-"):
                    continue
                res = outcome if RESULT.match(outcome) else ""
                if not (res or kifu or outcome in ("O", "○", "◯")):
                    continue
                fecha = next((t for t in texts if DATE.match(t)), "")
                games.append(dict(ronda="", ganador=names[i], perdedor=opp, resultado=res, fecha=fecha, kifu=kifu, tipo="liga"))
    return games


def parse_knockout(ul):
    """Eliminatoria por equipos tipo Nongshim (lista `table-box` con `knockout_player`): jugador, resultado, jugador,
    fecha. El resultado lleva el color (backN) del ganador."""
    games = []
    for li in ul.children:
        if not isinstance(li, Node) or li.tag != "li" or "table-row-header" in li.cls():
            continue
        cols = [c for c in li.children if isinstance(c, Node) and c.tag == "div"]
        ps = [c for c in cols if "knockout_player" in c.cls()]
        rc = next((c for c in cols if "knockout_result" in c.cls()), None)
        dc = next((c for c in cols if "knockout_date" in c.cls()), None)
        if len(ps) != 2 or rc is None:
            continue
        a, b = clean_name(ps[0].text()), clean_name(ps[1].text())
        res, kifu = cell_link(rc)
        res = res or rc.text()
        back = re.search(r"back(\d+)", rc.cls())
        ba = re.search(r"back(\d+)", ps[0].cls()); bb = re.search(r"back(\d+)", ps[1].cls())
        if not back or back.group(1) == "0" or not (res or kifu):
            continue
        if ba and ba.group(1) == back.group(1):
            w, l = a, b
        elif bb and bb.group(1) == back.group(1):
            w, l = b, a
        else:
            continue
        games.append(dict(ronda="", ganador=w, perdedor=l, resultado=res if RESULT.match(res) else "",
                          fecha=dc.text() if dc is not None else "", kifu=kifu, tipo="eliminatoria"))
    return games


def parse_team_round(ul, ronda, fecha):
    """Encuentro de liga por equipos (al_winloss / kl_winloss): filas de tablero con jugador, resultado, jugador."""
    games = []
    for li in ul.iter():
        if li.tag != "li" or "table-row" not in li.cls().split() or "table-row-header" in li.cls():
            continue
        cols = [c for c in li.children if isinstance(c, Node) and c.tag == "div"]
        names = [c for c in cols if re.search(r"(al|kl)_name", c.cls())]
        resc = next((c for c in cols if re.search(r"(al|kl)_result", c.cls())), None)
        if len(names) != 2 or resc is None or "score" not in resc.cls():
            continue                                         # cabecera del encuentro (equipos y marcador)
        a, b = clean_name(names[0].text()), clean_name(names[1].text())
        res, kifu = cell_link(resc)
        res = res or resc.text()
        if not a or not b or not res:
            continue
        back = re.search(r"back(\d+)", resc.cls())
        ba = re.search(r"back(\d+)", names[0].cls()); bb = re.search(r"back(\d+)", names[1].cls())
        w = l = ""
        if back and back.group(1) != "0":
            if ba and ba.group(1) == back.group(1):
                w, l = a, b
            elif bb and bb.group(1) == back.group(1):
                w, l = b, a
        if not w:
            continue
        games.append(dict(ronda=ronda, ganador=w, perdedor=l, resultado=res if RESULT.match(res) else "", fecha=fecha,
                          kifu=kifu, tipo="equipos"))
    return games


def parse_page(text):
    """HTML de una edición → (título de la edición, partidas)."""
    root = parse_html(text)
    art = next((n for n in root.iter() if n.tag == "article"), root)
    h2 = next((n.text() for n in art.iter() if n.tag == "h2"), "")
    games, fase, h4 = [], "", ("", "")
    for n in art.iter():
        if n.tag == "h3":
            fase, h4 = n.text(), ("", "")
        elif n.tag == "h4":
            t = n.text()
            m = re.search(r"(\d{4}-\d{2}-\d{2})", t)
            h4 = (re.sub(r"\s+at\s+.*$", "", t).strip(), m.group(1) if m else "")
        elif n.tag == "table":
            c = n.cls()
            if c.startswith("title"):
                found = parse_title(n)
            elif c.startswith("league"):
                found = parse_league(n)
            elif c.startswith("tournament") or c.startswith("table_") or "inner-table" in c.split():
                found = parse_bracket(n)
            else:
                found = []
            for gm in found:
                gm["fase"] = fase
            games += found
        elif n.tag == "ul" and "table-box" in n.cls().split() and any(isinstance(x, Node) and "knockout_player" in x.cls() for x in n.iter()):
            found = parse_knockout(n)
            for gm in found:
                gm["fase"] = fase
            games += found
        elif n.tag == "ul" and re.search(r"\b(al|kl)_winloss\b", n.cls()) and not _inside(n, "ul", r"\b(al|kl)_winloss\b"):
            day = h4[1]
            for li_day in n.iter():
                if li_day.tag == "div" and "kl_day" in li_day.cls():
                    day = li_day.text() or day
            found = parse_team_round(n, h4[0], h4[1] or day)
            for gm in found:
                gm["fase"] = fase
            games += found
    # sin duplicados (una partida puede aparecer en dos tablas: p. ej. la liga y su «scene»)
    seen, out = set(), []
    for gm in games:
        key = gm["kifu"] or (gm["ganador"], gm["perdedor"], gm["fecha"], gm["fase"])
        if key in seen:
            continue
        seen.add(key); out.append(gm)
    return h2, out


def parse_participantes(text):
    """Quién juega el cuadro y cómo llega: {nombre: {"pais": "Korea" o "", "forma": "qualified" | "seed" | ""}}.
    Del «Tournament member;» (por países), de quien avanza hasta el final en cada cuadro de una preliminar (aunque GtE no
    dé el resultado de sus partidas) y de las listas «Seeded players;»."""
    root = parse_html(text)
    art = next((n for n in root.iter() if n.tag == "article"), root)
    out = {}
    fase = titulo = pais = ""

    def nombres(n):
        return [x for x in (clean_name(t) for t in n.text().split(",")) if x]
    for n in art.iter():
        c = n.cls().split()
        if n.tag == "h3":
            fase = n.text()
        elif "note-title" in c:
            titulo, pais = n.text(), ""
        elif "note-description-country" in c:
            pais = n.text().rstrip("; ")
        elif "note-description-member" in c and titulo.startswith("Tournament member"):
            for x in nombres(n):
                out.setdefault(x, {"pais": "", "forma": ""})["pais"] = pais
        elif "note-description-history" in c and titulo.startswith("Seeded players"):
            for x in nombres(n):
                out.setdefault(x, {"pais": "", "forma": ""})["forma"] = "seed"
        elif n.tag == "table" and "preliminary" in fase.lower():
            filas = [r for r in grid(n) if not all(x is None or x.tag == "th" for x, _ in r)]
            col = max((k for r in filas for k, (x, _) in enumerate(r) if k and x is not None and result_groups(x)), default=0)
            for x in {id(r[col][0]): r[col][0] for r in filas if col and col < len(r) and r[col][0] is not None}.values():
                pasa = [clean_name(t) for items, _ in result_groups(x) for t, _ in items if t and not RESULT.match(t) and not DATE.match(t)]
                if pasa:
                    out.setdefault(pasa[-1], {"pais": "", "forma": ""})["forma"] = "qualified"
    return out


def parse_equipos(text):
    """Ligas por equipos: {"equipos": {equipo: [jugadores]}, "orden": [equipos por clasificación], "campeon": equipo o ""}.
    Los equipos y sus jugadores, de «Team & Member»; la clasificación, de «Final rank» (puesto, equipo) o de la columna
    «Rank» de la tabla de la liga; el campeón, quien gana la final de «Post season» o, sin ella, el primero.
    Dos maquetas: la nueva (listas con clases teamname/player, títulos h3) y la antigua (hasta ~2018: tablas, títulos en <b>)."""
    root = parse_html(text)
    art = next((n for n in root.iter() if n.tag == "article"), root)
    limpio = lambda n: re.sub(r"\s+", " ", n.text()).strip()
    equipos, equipo, fase = {}, None, ""
    rank_final, rank_liga, campeon = [], [], ""
    for n in art.iter():
        c = n.cls().split()
        if n.tag in ("h3", "b", "strong") or n.tag in ("span", "div") and "bold" in c and len(limpio(n)) < 40:   # tres maquetas de títulos
            fase = limpio(n)
        elif "teamname" in c:
            equipo = limpio(n)
            equipos.setdefault(equipo, [])
        elif "player" in c and n.tag == "span" and equipo:
            x = clean_name(n.text())
            if x and x not in equipos[equipo]:
                equipos[equipo].append(x)
        elif n.tag == "table" and fase.lower().startswith("team & member"):           # maqueta antigua: una columna por equipo
            cab = {}
            for r in grid(n):                                 # una fila de cabecera por cada tanda de cuatro equipos
                nueva = {k: limpio(x) for k, (x, ini) in enumerate(r) if x is not None and ini and x.tag == "th" and limpio(x).lower().startswith("team")}
                if nueva:
                    cab = nueva
                    for t in cab.values():
                        equipos.setdefault(t, [])
                    continue
                for k, t in cab.items():
                    if k < len(r) and r[k][0] is not None and r[k][1] and r[k][0].tag == "td":
                        x = clean_name(r[k][0].text())
                        if x and x not in equipos[t]:
                            equipos[t].append(x)
        elif n.tag == "table" and fase.lower().startswith("final rank"):
            for r in grid(n):
                t = [limpio(x) for x, ini in r if x is not None and ini]
                if len(t) >= 2 and t[0].isdigit() and t[1].lower().startswith("team"):
                    rank_final.append((int(t[0]), t[1]))
        elif n.tag == "table" and "league" in fase.lower() and not rank_final:
            filas = [[limpio(x) for x, ini in r if x is not None and ini] for r in grid(n)]
            if filas and filas[0] and filas[0][-1].lower() == "rank":
                rank_liga = [(int(f[-1]), f[0]) for f in filas[1:] if f and f[-1].isdigit() and f[0].lower().startswith("team")]
        elif n.tag == "table" and fase.lower().startswith("post season"):
            finales = [(int(x.attrs.get("rowspan", "1") or 1), x) for r in grid(n) for x, ini in r if x is not None and ini and "won by" in x.text()]
            if finales:
                x = max(finales, key=lambda f: f[0])[1]
                items = [limpio(i) for i in x.iter() if "tournament-result-item" in i.cls().split()] or [t for t, _ in _segments(x)]
                k = max((j for j, t in enumerate(items) if t.lower().startswith("won by")), default=None)
                campeon = items[k - 1].lstrip("(") if k else campeon
    orden = [t for _, t in sorted(rank_final or rank_liga, key=lambda x: x[0])]
    if campeon:                                               # la antigua parte el nombre: «Team» / «Yeongnam Ilbo»
        campeon = next((t for t in [*orden, *equipos] if t == campeon or t.endswith(" " + campeon)), campeon)
    return {"equipos": {k: v for k, v in equipos.items() if v}, "orden": orden, "campeon": campeon or (orden[0] if orden else "")}


def _inside(n, tag, rx):
    p = n.parent
    while p is not None:
        if p.tag == tag and re.search(rx, p.cls()):
            return True
        p = p.parent
    return False


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv:
        for f in argv:
            h2, games = parse_page(open(f, encoding="utf-8", errors="replace").read())
            print(f"{h2}: {len(games)} partidas")
            for gm in games:
                print("  " + "\t".join(str(gm.get(k, "")) for k in COLS[2:]))
        return 0
    rows = []
    for f in sorted(glob.glob(os.path.join(DIR, "*", "*", "*.html"))):
        rel = os.path.relpath(f, DIR).replace(os.sep, "/")
        cc, code, ed = rel[:-5].split("/")
        h2, games = parse_page(open(f, encoding="utf-8", errors="replace").read())
        for gm in games:
            gm.update(torneo=f"{cc}/{code}", edicion=ed)
            rows.append(gm)
    with open(OUT, "w", encoding="utf-8", newline="\n") as f:
        f.write("\t".join(COLS) + "\n")
        for gm in rows:
            f.write("\t".join(str(gm.get(k, "")).replace("\t", " ") for k in COLS) + "\n")
    print(f"{len(rows)} partidas de {len({(r['torneo'], r['edicion']) for r in rows})} ediciones → {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
