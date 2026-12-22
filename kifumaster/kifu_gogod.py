#!/usr/bin/env python3
"""AR6 (WORKPLAN_ARCHIVO.md): pone los SGF de GoGoD en las carpetas de edición de kifumaster.

    python kifumaster/kifu_gogod.py --simular     # solo informa: no copia nada
    python kifumaster/kifu_gogod.py               # copia

GoGoD (comprado por Victor, uso personal) va descomprimido en kifumaster/data/gogod/ (GameData.txt,
NamesXML.xml y las carpetas por año con <nombre>.sgf). El árbol de torneos sigue saliendo de kifumaster:
este script solo busca, para cada partida de GoGoD, la misma partida en archive.db (la de kifu_build) por
FECHA (exacta, luego ±1 y ±2 días) y PAREJA DE JUGADORES, y si la encuentra COPIA el SGF a
lists/<torneo>/<edición>/<id>.sgf. Nombres: alias de kifumaster (ar_player_aliases: latín, kanji, hangeul)
contra el diccionario de GoGoD (NamesXML: etiqueta, variantes, hangeul y caracteres), sin las marcas de
homónimos de GoGoD ((Sr.), (f), {m}…), y kifumaster/gogod_alias.txt para lo que no case solo.

No copia (y lo deja en el informe) cuando:
  - la partida es ambigua: varias de kifumaster para la misma de GoGoD, o al revés;
  - el ganador no coincide entre las dos fuentes (colores cambiados en alguna);
  - la partida de kifumaster está oculta (torneos «otros») o ya tiene un SGF que no vino de GoGoD.
Nunca sobrescribe un SGF puesto a mano ni borra nada. data/gogod_origen.txt lleva la cuenta de los que
vinieron de GoGoD (id, fichero de GoGoD, fecha de la copia); el informe va a data/logs/gogod_<fecha>.txt.
Después: kifu_build.bat (marca las partidas con SGF y rehace games_pendientes.txt) y _subir_archivo.bat.

Otras fuentes (--fuente): «aeb» = colección de A. E. Brouwer (homepages.cwi.nl/~aeb/go/games, dominio público según
su autor) descomprimida en data/aeb/. No trae GameData.txt: se lee la cabecera de cada SGF (PB, PW, DT, RE, EV, RO).
Los ficheros con varias partidas se saltan; si la misma partida está en varios ficheros (mismas jugadas) se copia una
vez. Registro propio (data/aeb_origen.txt) e informe data/logs/aeb_<fecha>.txt. Nunca toca un SGF que ya esté, sea a
mano o de otra fuente. Usa también el diccionario de nombres de GoGoD (data/gogod/NamesXML.xml) y gogod_alias.txt.
"""
import argparse, collections, datetime, os, re, shutil, sqlite3, sys, unicodedata
import xml.etree.ElementTree as ET

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.environ.get("KIFU_DATA", os.path.join(HERE, "data"))
DB = os.path.join(DATA, "archive.db")
LISTS = os.path.join(DATA, "lists")
GOGOD = os.path.join(DATA, "gogod")
ORIGEN = os.path.join(DATA, "gogod_origen.txt")
FUENTES = {"gogod": "GoGoD", "aeb": "Brouwer (aeb)"}                # fuente → nombre para el informe
origen_of = lambda fuente: os.path.join(DATA, f"{fuente}_origen.txt")
ALIAS_FILE = os.environ.get("KIFU_GOGOD_ALIAS", os.path.join(HERE, "gogod_alias.txt"))
DUPS_FILE = os.environ.get("KIFU_DUPS", os.path.join(HERE, "duplicados.txt"))
DAY_SHIFTS = (0, -1, 1, -2, 2)
_MARK = re.compile(r"\s*[\(\{][^\)\}]*[\)\}]\s*")


def strip_marks(name):
    """Quita las marcas de homónimos de GoGoD: 'Zhang Tao (Sr.)' → 'Zhang Tao', 'Yi Chi-hyeon {m}' → 'Yi Chi-hyeon'."""
    return _MARK.sub(" ", name or "").strip()


def norm(name):
    """Forma comparable de un nombre: sin marcas, acentos, espacios ni signos; minúsculas; vocales largas
    japonesas reducidas (Yuuki/Yuki, Kōno/Kono)."""
    s = unicodedata.normalize("NFKD", strip_marks(name))
    s = "".join(c for c in s if not unicodedata.combining(c))
    s = re.sub(r"[\s\-'’`.,:·・()]+", "", s).lower()          # ':' por la ü de GoGoD (Lu: Liyan)
    return s.replace("uu", "u").replace("oo", "o").replace("ou", "o")


def winner(result):
    r = (result or "").strip().upper()[:2]
    return r if r in ("B+", "W+") else None


def read_names_xml(path):
    """Etiqueta de GoGoD → nombres por los que puede aparecer (variantes, apellido+nombre en cada escritura)."""
    cands = collections.defaultdict(set)
    if not os.path.exists(path):
        return cands
    for e in ET.parse(path).getroot().iter("entry"):
        tag = e.find("tag")
        if tag is None:
            continue
        g = tag.findtext("gogod") or ""
        names = {g} | {tv.text or "" for tv in tag.findall("tagvariant")}
        sur, giv = e.find("surname"), e.find("given")
        if sur is not None and giv is not None:
            for k in ("english", "hangeul", "simp", "jmod", "trad", "pinyin"):
                a, b = sur.findtext(k), giv.findtext(k)
                if a and b:
                    names |= {a + b, b + a}
        cands[g] |= names
        cands[strip_marks(g)] |= names
    return cands


def read_alias_file(path):
    """gogod_alias.txt: '<nombre en kifumaster> = <nombre en GoGoD>' por línea; # comenta."""
    out = []
    if os.path.exists(path):
        for line in open(path, encoding="utf-8-sig"):
            line = line.split("#", 1)[0].strip()
            if "=" in line:
                a, b = (x.strip() for x in line.split("=", 1))
                if a and b:
                    out.append((a, b))
    if os.path.abspath(path) == os.path.abspath(ALIAS_FILE):     # y los «same player» del botón Fix (kifumaster/arreglos.py)
        if HERE not in sys.path:
            sys.path.insert(0, HERE)
        import arreglos
        out += arreglos.alias()
    return out


def read_duplicates(path=None):
    """duplicados.txt: '<id que sobra> = <id que se queda>' por línea; # comenta. Devuelve {sobra: se queda}."""
    out = {}
    path = path or DUPS_FILE
    if os.path.exists(path):
        for line in open(path, encoding="utf-8-sig"):
            line = line.split("#", 1)[0].strip()
            if "=" in line:
                a, b = (x.strip().lower() for x in line.split("=", 1))
                if re.fullmatch(r"[0-9a-z]{32}", a) and re.fullmatch(r"[0-9a-z]{32}", b):
                    out[a] = b
    return out


def read_gamedata(path):
    """GameData.txt (una partida por línea, campos separados por |): FN|PW|WR|WT|PB|BR|BT|EV|RO|DT|PC|…|RE(16)."""
    games = []
    for line in open(path, encoding="utf-8", errors="replace"):
        f = line.rstrip("\r\n").split("|")
        if len(f) < 17:
            continue
        m = re.match(r"(\d{4}-\d{2}-\d{2})", f[9])
        games.append({"fn": f[0], "pw": f[1], "pb": f[4], "ev": f[7], "ro": f[8], "date": m.group(1) if m else None, "re": f[16]})
    return games


_PROP = {k: re.compile(r"\b" + k + r"\[((?:\\.|[^\]])*)\]") for k in ("PB", "PW", "DT", "RE", "EV", "RO")}
_MOVE = re.compile(r";\s*([BW])\[([a-s]{0,2})\]")


def top_level_games(txt):
    """Nº de árboles de primer nivel ('(' a profundidad 0, sin contar lo que va entre corchetes): >1 = colección."""
    n = depth = 0; in_val = esc = False
    for ch in txt:
        if in_val:
            if esc: esc = False
            elif ch == "\\": esc = True
            elif ch == "]": in_val = False
        elif ch == "[": in_val = True
        elif ch == "(":
            if depth == 0: n += 1
            depth += 1
        elif ch == ")": depth = max(0, depth - 1)
    return n


def read_sgf_headers(root):
    """Para fuentes sin GameData.txt: una partida por fichero .sgf, con su cabecera y sus primeras 40 jugadas
    (para reconocer la misma partida repetida en dos ficheros). fn = ruta relativa. Ficheros con varias partidas: aparte."""
    games, multi = [], []
    for d, _, files in os.walk(root):
        for n in sorted(files):
            if not n.lower().endswith(".sgf"):
                continue
            path = os.path.join(d, n)
            raw = open(path, "rb").read()
            try:
                txt = raw.decode("utf-8")
            except UnicodeDecodeError:
                txt = raw.decode("latin-1")
            fn = os.path.relpath(path, root).replace("\\", "/")
            if top_level_games(txt) > 1:
                multi.append(fn)
                continue
            head = txt.split(";B[", 1)[0].split(";W[", 1)[0]
            pr = {k: (r.search(head).group(1).strip() if r.search(head) else "") for k, r in _PROP.items()}
            m = re.match(r"(\d{4})[-./](\d{2})[-./](\d{2})", pr["DT"])
            games.append({"fn": fn, "path": path, "pb": pr["PB"], "pw": pr["PW"], "ev": pr["EV"], "ro": pr["RO"],
                          "date": "-".join(m.groups()) if m else None, "re": pr["RE"],
                          "moves": "".join(c + p for c, p in _MOVE.findall(txt)[:40])})
    return games, multi


def index_sgf(root):
    """Nombre de partida de GoGoD (sin .sgf) → ruta del fichero."""
    out = {}
    for d, _, files in os.walk(root):
        for n in files:
            if n.lower().endswith(".sgf"):
                out.setdefault(n[:-4], os.path.join(d, n))
    return out


def read_origen(path):
    out = {}
    if os.path.exists(path):
        for line in open(path, encoding="utf-8"):
            p = line.rstrip("\n").split("\t")
            if len(p) >= 2 and not line.startswith("#"):
                out[p[0]] = p[1:]
    return out


def shift(d, k):
    try:
        return (datetime.date.fromisoformat(d) + datetime.timedelta(days=k)).isoformat()
    except (TypeError, ValueError):
        return None


def player_resolver(con, cands, aliases):
    """Función nombre → ids de jugador del archivo, con los alias de kifumaster, el diccionario de GoGoD (cands) y
    gogod_alias.txt. La usan match() y otros cruces (kifubara, Go to Everyone)."""
    km = collections.defaultdict(set)
    directos = {norm(x[0]) for x in con.execute("SELECT name FROM ar_players UNION SELECT alias FROM ar_player_aliases")}
    erratas = {}                                             # alias que, con el orden apellido-nombre al revés, es otro jugador
    for pid, name in con.execute("SELECT id, name FROM ar_players"):
        km[norm(name)].add(pid)
        parts = name.split()
        if len(parts) == 2:
            km[norm(parts[1] + parts[0])].add(pid)
    for alias, pid in con.execute("SELECT alias, player_id FROM ar_player_aliases"):
        km[norm(alias)].add(pid)
    for km_name, gd_name in aliases:                         # gogod_alias.txt: el nombre de GoGoD pasa a ser un alias más
        ids = km.get(norm(km_name), set())
        if ids and km.get(norm(gd_name), ids) != ids and norm(gd_name) not in directos:
            erratas[gd_name] = set(ids)                      # «Lin Xinchen» es Li Xinchen, sin llevarse lo de Chen Linxin
        elif ids:
            km[norm(gd_name)] |= ids

    def players(name):
        if name in erratas:
            return set(erratas[name])
        out = set()
        for n in cands.get(name, set()) | cands.get(strip_marks(name), set()) | {name}:
            out |= km.get(norm(n), set())
        if not out:
            p = strip_marks(name).split()
            if len(p) == 2:
                out |= km.get(norm(p[1] + p[0]), set())
        return out
    return players


def resultado(r):
    """Resultado comparable («b+1.50» → «B+1.5»); None si no dice quién ganó."""
    r = re.sub(r"\s+", "", r or "").upper()
    if not winner(r):
        return None
    m = re.fullmatch(r"([BW]\+)(\d+(?:\.\d+)?)", r)
    return m.group(1) + f"{float(m.group(2)):g}" if m else r


def match(con, gd_games, cands, aliases):
    """Devuelve (casadas {id_kifumaster: partida GoGoD}, informe). Si hay varias posibles (los mismos dos jugadores dos veces
    el mismo día, una con los colores cambiados), decide la que coincide en colores y resultado exacto; si no hay UNA, dudosa."""
    players = player_resolver(con, cands, aliases)
    pname = dict(con.execute("SELECT id, name FROM ar_players"))

    kg = collections.defaultdict(list)
    kinfo = {}
    dups = read_duplicates()                                 # duplicados de kifumaster: no compiten con la buena
    for gid, date, b, w, res, vis, path in con.execute(
            "SELECT id, date, black_id, white_id, result, visible, sgf_path FROM ar_games"):
        if date and b and w and gid not in dups:
            kg[(date[:10], frozenset((b, w)))].append(gid)
            kinfo[gid] = {"date": date[:10], "b": b, "w": w, "res": res, "visible": vis, "path": path}

    rep = collections.Counter()
    unknown = collections.Counter()
    ambiguous_gd, ambiguous_km, disagree = [], [], []
    pending = []
    for g in gd_games:
        rep["partidas de la fuente"] += 1
        if not g["date"]:
            rep["sin fecha exacta"] += 1
            continue
        B, W = players(g["pb"]), players(g["pw"])
        if not B:
            unknown[g["pb"]] += 1
        if not W:
            unknown[g["pw"]] += 1
        if not B or not W:
            rep["algún jugador sin equivalente"] += 1
            continue
        pending.append((g, B, W))
    # Por pasadas: primero todas las de fecha exacta, luego ±1 día, luego ±2, sin reutilizar partidas de kifumaster
    # ya asignadas (si los mismos jugadores juegan varias veces en pocos días —una final—, cada una casa con la suya).
    def clavada(g, B, W, gid):
        k = kinfo[gid]
        return k["b"] in B and k["w"] in W and resultado(g["re"]) is not None and resultado(g["re"]) == resultado(k["res"])

    matched, taken = {}, set()
    for k in DAY_SHIFTS:
        claims, still = collections.defaultdict(list), []
        for g, B, W in pending:
            dd = shift(g["date"], k)
            ids = set()
            for b in B:
                for w in W:
                    ids.update(kg.get((dd, frozenset((b, w))), ()))
            ids -= taken
            if not ids:
                still.append((g, B, W))
                continue
            if len(ids) > 1:
                buenas = [i for i in ids if clavada(g, B, W, i)]
                buenas = buenas if len(buenas) < 2 else [i for i in buenas if kinfo[i]["visible"]]
                if len(buenas) != 1:
                    ambiguous_gd.append((g, sorted(ids)))
                    continue
                ids = set(buenas)
            gid = next(iter(ids))
            a, b = winner(kinfo[gid]["res"]), winner(g["re"])
            if a and b and a != b:
                disagree.append((g, gid))
                continue
            claims[gid].append((g, B, W))
        for gid, todas in claims.items():
            taken.add(gid)
            gs = [g for g, _, _ in todas]
            if len(gs) > 1:                                  # GoGoD guarda aparte las versiones dudosas de una partida («…VAR»)
                gs = [g for g in gs if not g["fn"].upper().endswith("VAR")] or gs
            if len(gs) > 1:
                gs = [g for g, B, W in todas if g in gs and clavada(g, B, W, gid)] or gs
            if len(gs) == 1:
                matched[gid] = gs[0]
            elif gs[0].get("moves") and all(g.get("moves") == gs[0]["moves"] for g in gs):
                matched[gid] = sorted(gs, key=lambda g: g["fn"])[0]    # la misma partida en varios ficheros: una basta
            else:
                ambiguous_km.append((gid, gs))
        pending = still
    rep["sin partida en kifumaster"] += len(pending)
    return matched, {"counts": rep, "unknown": unknown, "ambiguous_gd": ambiguous_gd, "ambiguous_km": ambiguous_km,
                     "disagree": disagree, "kinfo": kinfo, "pname": pname}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--simular", action="store_true", help="solo informa; no copia nada")
    ap.add_argument("--fuente", default="gogod", choices=sorted(FUENTES), help="gogod (por defecto) o aeb (Brouwer)")
    ap.add_argument("--carpeta", help="carpeta de la fuente descomprimida (por defecto data/<fuente>)")
    ap.add_argument("--gogod", help=argparse.SUPPRESS)                    # nombre antiguo de --carpeta
    args = ap.parse_args(argv)
    fuente, NAME = args.fuente, FUENTES[args.fuente]
    folder = args.carpeta or args.gogod or (GOGOD if fuente == "gogod" else os.path.join(DATA, fuente))
    gamedata = os.path.join(folder, "GameData.txt")
    need = [(DB, "archive.db (ejecuta antes kifu_build.bat)")]
    need.append((gamedata, "GameData.txt de GoGoD") if fuente == "gogod" else (folder, f"la carpeta de {NAME}"))
    for p, what in need:
        if not os.path.exists(p):
            print(f"No encuentro {what}: {p}")
            return 1

    print(f"Leyendo {NAME} y archive.db…")
    con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    multi = []
    if os.path.exists(gamedata):
        gd = read_gamedata(gamedata)
    else:
        gd, multi = read_sgf_headers(folder)
    names = os.path.join(folder, "NamesXML.xml")
    cands = read_names_xml(names if os.path.exists(names) else os.path.join(GOGOD, "NamesXML.xml"))
    aliases = read_alias_file(ALIAS_FILE)
    matched, rep = match(con, gd, cands, aliases)
    files = index_sgf(folder) if os.path.exists(gamedata) else {}
    origen = read_origen(origen_of(fuente))
    others = {f: read_origen(origen_of(f)) for f in FUENTES if f != fuente}
    tinfo = {gid: (t, e) for gid, t, e in con.execute(
        "SELECT g.id, e.tournament_slug, e.slug FROM ar_games g JOIN ar_editions e ON e.id = g.edition_id")}

    c = collections.Counter()
    per = collections.defaultdict(lambda: [0, 0])            # torneo → [visibles, con SGF de GoGoD tras esta pasada]
    for gid, k in rep["kinfo"].items():
        if k["visible"] and gid in tinfo:
            per[tinfo[gid][0]][0] += 1
    todo = []
    for gid, g in sorted(matched.items(), key=lambda x: x[1]["fn"]):
        k = rep["kinfo"][gid]
        if not k["visible"] or not k["path"]:
            c["oculta (torneo «otros»)"] += 1
            continue
        src = g.get("path") or files.get(g["fn"])
        if not src:
            c[f"sin fichero en la carpeta de {NAME}"] += 1
            continue
        dst = os.path.join(LISTS, *k["path"].split("/"))
        if os.path.exists(dst):
            other = next((FUENTES[f] for f, o in others.items() if gid in o), None)
            if gid in origen:
                c[f"ya copiada de {NAME}"] += 1
                per[tinfo[gid][0]][1] += 1
            elif other:
                c[f"ya tenía SGF de {other} (no se toca)"] += 1
            else:
                c["ya tenía SGF puesto a mano (no se toca)"] += 1
            continue
        todo.append((gid, g, src, dst))
        per[tinfo[gid][0]][1] += 1

    stamp = datetime.datetime.now().strftime("%Y-%m-%d_%H%M%S")
    if not args.simular and todo:
        with open(origen_of(fuente), "a", encoding="utf-8") as fo:
            if not origen:
                fo.write(f"# id kifumaster\tpartida {NAME}\tcopiada\n")
            for gid, g, src, dst in todo:
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                shutil.copyfile(src, dst)
                fo.write(f"{gid}\t{g['fn']}\t{stamp}\n")
    c["nuevas " + ("que se copiarían" if args.simular else "copiadas")] = len(todo)

    pn = rep["pname"]
    lines = [f"{NAME} → kifumaster  {stamp}  {'(SIMULACIÓN: no se ha copiado nada)' if args.simular else ''}", ""]
    lines += [f"  {k}: {v}" for k, v in sorted(rep["counts"].items())]
    lines += [f"  casadas con una partida de kifumaster: {len(matched)}",
              f"  ambiguas (varias de kifumaster para una de {NAME}): {len(rep['ambiguous_gd'])}",
              f"  ambiguas (varias de {NAME} para una de kifumaster): {len(rep['ambiguous_km'])}",
              f"  ficheros con varias partidas (se saltan): {len(multi)}",
              f"  ganador distinto (no se copian): {len(rep['disagree'])}", ""]
    lines += [f"  {k}: {v}" for k, v in sorted(c.items())]
    tot_v = sum(v[0] for v in per.values()); tot_s = sum(v[1] for v in per.values())
    lines += ["", f"Por torneo (visibles / con SGF de {NAME}): total {tot_v} / {tot_s} ({100 * tot_s / max(tot_v, 1):.1f} %)"]
    for slug, (n, s) in sorted(per.items(), key=lambda x: -x[1][0]):
        lines.append(f"  {slug:45s} {n:6d} {s:6d}  {100 * s / max(n, 1):5.1f} %")
    lines += ["", f"Jugadores de {NAME} sin equivalente en kifumaster (los 60 más frecuentes; para casarlos, añade a",
              "kifumaster/gogod_alias.txt una línea '<nombre en kifumaster> = <nombre en GoGoD>'):"]
    lines += [f"  {n:5d}  {name}" for name, n in rep["unknown"].most_common(60)]
    lines += ["", "Ganador distinto (no copiadas):"]
    for g, gid in rep["disagree"][:200]:
        k = rep["kinfo"][gid]
        lines.append(f"  {g['fn']:14s} {g['date']}  {g['pb']} – {g['pw']} {g['re']}  ↔  {gid} {pn.get(k['b'])} – {pn.get(k['w'])} {k['res']}")
    lines += ["", "Ambiguas (no copiadas):"]
    for g, ids in rep["ambiguous_gd"][:200]:
        lines.append(f"  {g['fn']:14s} {g['date']}  {g['pb']} – {g['pw']}  ↔  {len(ids)} de kifumaster: {' '.join(ids)}")
    for gid, gs in rep["ambiguous_km"][:200]:
        lines.append(f"  {gid} ↔ {len(gs)} de {NAME}: {' '.join(g['fn'] for g in gs)}")
    if multi:
        lines += ["", "Ficheros con varias partidas (se saltan):"] + [f"  {m}" for m in multi[:200]]
    os.makedirs(os.path.join(DATA, "logs"), exist_ok=True)
    log = os.path.join(DATA, "logs", f"{fuente}_{stamp}.txt")
    with open(log, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    print("\n".join(lines[:22]))
    print(f"\nInforme completo: {log}")
    if not args.simular and todo:
        print("Ahora: _subir_archivo.bat (las sube y el servidor rehace el catálogo). La pasada diaria lo hace sola.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
