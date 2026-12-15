#!/usr/bin/env python3
"""Mide cuánto nos aportaría PlayGo (lo leído por playgo_leer.py) frente a lo que ya tiene el archivo, y si podría
sustituir a kifubara. No pide nada a nadie: solo lee data/playgo/ y archive.db.

    python kifumaster/playgo_cruce.py                 partidas desde 2025-01-01
    python kifumaster/playgo_cruce.py --desde 2026-01-01

Casa igual que kifubara_cruce/kifu_gogod: fecha (exacta, ±1, ±2 días) + pareja de jugadores (alias del archivo,
diccionario de GoGoD, gogod_alias.txt; de PlayGo se prueba el nombre en inglés y luego los de ko/zh/ja) y que no
discrepe el ganador. Cuenta, de las partidas visibles del archivo desde --desde:
  1. sin SGF → cuántas tiene PlayGo con SGF (el hueco que llenaría);
  2. con enlace de kifubara (bajadas o pendientes) → cuántas tiene PlayGo con SGF (si sustituye a kifubara);
  3. de PlayGo, las que no casan con nada del archivo (lo que tendría y nosotros no), por torneo de PlayGo.
Escribe el informe en pantalla y en data/playgo/medicion.txt, y data/playgo/casadas.tsv (id del archivo → partida de
PlayGo) para mirar casos sueltos.

    python kifumaster/playgo_cruce.py --pendientes    (pasada diaria) solo escribe data/playgo/pendientes.tsv: las
                                                      partidas visibles del archivo sin SGF que PlayGo tiene con SGF
                                                      (las baja playgo_bajar.py), sin informe.
"""
import argparse, collections, glob, importlib.util, json, os, sqlite3, sys

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.environ.get("KIFU_DATA", os.path.join(HERE, "data"))
DB = os.path.join(DATA, "archive.db")
LISTS = os.path.join(DATA, "lists")
DIR = os.path.join(DATA, "playgo")

_spec = importlib.util.spec_from_file_location("kifu_gogod", os.path.join(HERE, "kifu_gogod.py"))
kg = importlib.util.module_from_spec(_spec); _spec.loader.exec_module(kg)


def read_playgo(desde):
    """Partidas de data/playgo/torneos/*.json desde `desde` (una por game_key)."""
    games, seen = [], set()
    for p in sorted(glob.glob(os.path.join(DIR, "torneos", "*.json"))):
        try:
            j = json.load(open(p, encoding="utf-8"))
        except ValueError:
            continue
        t = j.get("tournament") or {}
        tname = (t.get("name_i18n") or {}).get("en") or t.get("slug") or os.path.basename(p)[:-5]
        for g in j.get("games") or []:
            k, d = g.get("game_key"), (g.get("played_on") or "")[:10]
            if not k or k in seen or not d or d < desde:
                continue
            seen.add(k)
            games.append({"fn": k, "date": d, "re": g.get("result") or "", "ev": tname,
                          "names_b": _names(g.get("black")), "names_w": _names(g.get("white")),
                          "has_sgf": bool(g.get("has_sgf")), "source": g.get("source") or "",
                          "round": ((g.get("round_i18n") or {}).get("en") or "")})
    return games


def _names(p):
    if not p:
        return []
    i18n = p.get("name_i18n") or {}
    out = [i18n.get("en"), p.get("name"), i18n.get("ko"), i18n.get("zh"), i18n.get("zh_tw"), i18n.get("ja")]
    return [n for i, n in enumerate(out) if n and n not in out[:i]]


def pick_names(games, players):
    """Para cada partida, el primer nombre de cada jugador que el archivo reconoce (o el inglés si ninguno)."""
    for g in games:
        for side, key in (("names_b", "pb"), ("names_w", "pw")):
            names = g[side] or [""]
            g[key] = next((n for n in names if players(n)), names[0])
    return games


def on_disk():
    out = set()
    for d, _, files in os.walk(LISTS):
        rel = os.path.relpath(d, LISTS).replace("\\", "/")
        out.update(f"{rel}/{n[:-4].lower()}.sgf" for n in files if n.lower().endswith(".sgf"))
    return out


PENDIENTES = os.path.join(DIR, "pendientes.tsv")


def write_pendientes(con, matched, disk, path=PENDIENTES):
    """Partidas visibles sin SGF en disco que PlayGo tiene con SGF: id, game_key, ruta del SGF en lists/, descripción."""
    rows = []
    for gid, path_, date, ev in con.execute("""SELECT g.id, g.sgf_path, g.date, t.name FROM ar_games g
            JOIN ar_editions e ON e.id = g.edition_id JOIN ar_tournaments t ON t.slug = e.tournament_slug
            WHERE g.visible = 1 AND g.sgf_path IS NOT NULL"""):
        m = matched.get(gid)
        if m and m["has_sgf"] and path_.lower() not in disk:
            rows.append((gid, m["fn"], path_, f"{ev}, {(date or '')[:10]}: {m['pb']} – {m['pw']}"))
    rows.sort()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        f.write("id\tgame_key\tsgf\tpartida\n")
        for r in rows:
            f.write("\t".join(x.replace("\t", " ") for x in r) + "\n")
    os.replace(tmp, path)
    return len(rows)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--desde", default="2025-01-01")
    ap.add_argument("--pendientes", action="store_true", help="solo escribir data/playgo/pendientes.tsv (pasada diaria)")
    args = ap.parse_args(argv)
    if not os.path.exists(DB):
        print(f"No encuentro archive.db: {DB}"); return 1
    con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    cands = kg.read_names_xml(os.path.join(DATA, "gogod", "NamesXML.xml"))
    aliases = kg.read_alias_file(kg.ALIAS_FILE)
    players = kg.player_resolver(con, cands, aliases)
    pg = pick_names(read_playgo(args.desde), players)
    if not pg:
        print("No hay partidas de PlayGo leídas (ejecuta antes playgo_leer.py)"); return 0 if args.pendientes else 1
    matched, rep = kg.match(con, pg, cands, aliases)
    by_key = {g["fn"]: gid for gid, g in matched.items()}
    disk = on_disk()
    if args.pendientes:
        n = write_pendientes(con, matched, disk)
        print(f"PlayGo: {len(pg)} partidas leídas, {len(matched)} casan con el archivo; {n} sin SGF aquí que PlayGo tiene "
              f"→ {PENDIENTES}")
        return 0

    rows = con.execute("""SELECT g.id, g.date, g.sgf_path, g.kifubara, g.fuente, t.name, t.seguido
        FROM ar_games g JOIN ar_editions e ON e.id = g.edition_id JOIN ar_tournaments t ON t.slug = e.tournament_slug
        WHERE g.visible = 1 AND g.date >= ?""", (args.desde,)).fetchall()
    tot = collections.Counter()
    per_t = collections.defaultdict(collections.Counter)
    for gid, date, path, kb, fuente, tname, seguido in rows:
        have = bool(path) and path.lower() in disk
        m = matched.get(gid)
        pg_sgf = bool(m and m["has_sgf"])
        c = per_t[(tname, seguido)]
        for cnt in (tot, c):
            cnt["archivo"] += 1
            cnt["en playgo"] += bool(m)
            if not have:
                cnt["sin sgf"] += 1
                cnt["sin sgf, playgo con sgf"] += pg_sgf
            if kb:
                cnt["de kifubara"] += 1
                cnt["de kifubara, playgo con sgf"] += pg_sgf
                if not have:
                    cnt["kifubara pendientes"] += 1
                    cnt["kifubara pendientes, playgo con sgf"] += pg_sgf

    extra = collections.Counter(g["ev"] for g in pg if g["fn"] not in by_key)
    extra_sgf = sum(1 for g in pg if g["fn"] not in by_key and g["has_sgf"])
    sources = collections.Counter(g["source"] or "(sin fuente)" for g in pg)
    pct = lambda a, b: f"{100 * a / b:5.1f} %" if b else "    —"
    c = rep["counts"]
    out = []
    w = out.append
    w(f"PlayGo frente al archivo, partidas desde {args.desde}")
    w(f"PlayGo: {len(pg)} partidas leídas, {sum(g['has_sgf'] for g in pg)} con SGF; fuentes: "
      + ", ".join(f"{k} {v}" for k, v in sources.most_common()))
    w(f"  casan con el archivo {len(matched)}; algún jugador sin equivalente {c['algún jugador sin equivalente']}; "
      f"ganador distinto {len(rep['disagree'])}; sin partida en el archivo {c['sin partida en kifumaster']}")
    w("")
    w(f"Archivo (visibles): {tot['archivo']}; de ellas en PlayGo {tot['en playgo']} ({pct(tot['en playgo'], tot['archivo']).strip()})")
    w(f"1. Sin SGF: {tot['sin sgf']}; PlayGo tiene SGF de {tot['sin sgf, playgo con sgf']} ({pct(tot['sin sgf, playgo con sgf'], tot['sin sgf']).strip()})")
    w(f"2. Con enlace de kifubara: {tot['de kifubara']}; PlayGo tiene SGF de {tot['de kifubara, playgo con sgf']} "
      f"({pct(tot['de kifubara, playgo con sgf'], tot['de kifubara']).strip()})")
    w(f"   de ellas, pendientes de bajar: {tot['kifubara pendientes']}; PlayGo tiene SGF de "
      f"{tot['kifubara pendientes, playgo con sgf']} ({pct(tot['kifubara pendientes, playgo con sgf'], tot['kifubara pendientes']).strip()})")
    w(f"3. En PlayGo y no en el archivo: {sum(extra.values())} ({extra_sgf} con SGF). Torneos de PlayGo con más:")
    for ev, n in extra.most_common(30):
        w(f"     {n:5d}  {ev}")
    w("")
    w("Torneos seguidos (archivo · en PlayGo · sin SGF → PlayGo con SGF · de kifubara → PlayGo con SGF):")
    w(f"  {'torneo':38s} {'archivo':>8s} {'playgo':>8s} {'sin sgf':>8s} {'→ pg':>6s} {'kifubara':>9s} {'→ pg':>6s}")
    for (tn, seg), k in sorted(per_t.items(), key=lambda x: (-x[0][1], -x[1]["archivo"])):
        if not seg:
            continue
        w(f"  {tn[:38]:38s} {k['archivo']:8d} {k['en playgo']:8d} {k['sin sgf']:8d} {k['sin sgf, playgo con sgf']:6d} "
          f"{k['de kifubara']:9d} {k['de kifubara, playgo con sgf']:6d}")
    otros = collections.Counter()
    for (tn, seg), k in per_t.items():
        if not seg:
            otros.update(k)
    w(f"  {'(no seguidos, todos juntos)':38s} {otros['archivo']:8d} {otros['en playgo']:8d} {otros['sin sgf']:8d} "
      f"{otros['sin sgf, playgo con sgf']:6d} {otros['de kifubara']:9d} {otros['de kifubara, playgo con sgf']:6d}")
    if rep["unknown"]:
        w("")
        w("Nombres de PlayGo que el archivo no reconoce (los 25 con más partidas; un alias en gogod_alias.txt los arregla):")
        for n, k in rep["unknown"].most_common(25):
            w(f"     {k:5d}  {n}")
    text = "\n".join(out)
    print(text)
    os.makedirs(DIR, exist_ok=True)
    with open(os.path.join(DIR, "medicion.txt"), "w", encoding="utf-8") as f:
        f.write(text + "\n")
    with open(os.path.join(DIR, "casadas.tsv"), "w", encoding="utf-8", newline="\n") as f:
        f.write("id\tgame_key\tfecha\tnegras\tblancas\tresultado\tsgf\ttorneo playgo\tronda\n")
        for gid, g in sorted(matched.items()):
            f.write(f"{gid}\t{g['fn']}\t{g['date']}\t{g['pb']}\t{g['pw']}\t{g['re']}\t{int(g['has_sgf'])}\t{g['ev']}\t{g['round']}\n")
    print(f"\nInforme: {os.path.join(DIR, 'medicion.txt')}\nCasadas: {os.path.join(DIR, 'casadas.tsv')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
