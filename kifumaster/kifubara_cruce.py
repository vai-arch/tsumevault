#!/usr/bin/env python3
"""Cruza el índice de kifubara (data/kifubara/games.tsv, de kifubara_crawl.py) con las partidas que nos faltan
(sin SGF en data/lists/) y dice cuáles están en kifubara, con su enlace (docs/WORKPLAN_ARCHIVO.md, AR7).

    python kifumaster/kifubara_cruce.py            solo la tabla principal de cada edición (fase «Main»)
    python kifumaster/kifubara_cruce.py --todas    todas las fases

Casa igual que kifu_gogod.py: fecha (exacta, ±1, ±2 días) + pareja de jugadores (alias de kifumaster, diccionario de
GoGoD si está en data/gogod/, kifumaster/gogod_alias.txt) y que no discrepe el ganador. Escribe:
  - data/kifubara_faltan.csv (Excel en español): torneo, edición, año, sección, fase, fecha, negras, blancas, id, enlace
Las partidas que el catálogo v2 (catalogo.py) sacó de kifubara ya traen su uuid y entran siempre.
  - en cada carpeta de edición con alguna, kifubara.txt: «<id> <enlace>  negras – blancas, fecha» por línea, para
    bajarlas a mano desde la web y guardarlas como <id>.sgf en esa carpeta (los kifubara.txt viejos se rehacen).
No baja nada de kifubara.
"""
import argparse, collections, csv, importlib.util, os, sqlite3, sys

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.environ.get("KIFU_DATA", os.path.join(HERE, "data"))
DB = os.path.join(DATA, "archive.db")
LISTS = os.path.join(DATA, "lists")
INDEX = os.path.join(DATA, "kifubara", "games.tsv")
OUT = os.path.join(DATA, "kifubara_faltan.csv")
BASE = os.environ.get("KIFUBARA_BASE", "https://kifubara.app").rstrip("/")

_spec = importlib.util.spec_from_file_location("kifu_gogod", os.path.join(HERE, "kifu_gogod.py"))
kg = importlib.util.module_from_spec(_spec); _spec.loader.exec_module(kg)


def read_index(path):
    games = []
    with open(path, encoding="utf-8") as f:
        for row in csv.DictReader(f, delimiter="\t"):
            if row.get("fecha") and row.get("negras") and row.get("blancas"):
                games.append({"fn": row["uuid"], "pb": row["negras"], "pw": row["blancas"], "date": row["fecha"][:10],
                              "re": row.get("resultado", ""), "ev": row.get("torneo", "")})
    return games


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--todas", action="store_true", help="todas las fases, no solo la tabla principal (Main)")
    args = ap.parse_args(argv)
    for p, what in ((DB, "archive.db (ejecuta antes kifu_build.bat)"), (INDEX, "el índice de kifubara (ejecuta antes kifubara_leer.bat)")):
        if not os.path.exists(p):
            print(f"No encuentro {what}: {p}")
            return 1
    con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    games = read_index(INDEX)
    cands = kg.read_names_xml(os.path.join(DATA, "gogod", "NamesXML.xml"))
    matched, rep = kg.match(con, games, cands, kg.read_alias_file(kg.ALIAS_FILE))

    on_disk = set()
    for d, _, files in os.walk(LISTS):
        rel = os.path.relpath(d, LISTS).replace("\\", "/")
        on_disk.update(f"{rel}/{n[:-4].lower()}.sgf" for n in files if n.lower().endswith(".sgf"))
    has_kb = any(r[1] == "kifubara" for r in con.execute("PRAGMA table_info(ar_games)"))
    q = """SELECT g.id, g.date, g.phase, g.sgf_path, """ + ("g.kifubara" if has_kb else "NULL") + """, t.slug, t.name, e.slug, e.label, e.date_from, e.date_to, s.event_name,
                  pb.name, pw.name
           FROM ar_games g JOIN ar_editions e ON e.id = g.edition_id JOIN ar_tournaments t ON t.slug = e.tournament_slug
           LEFT JOIN ar_sections s ON s.id = g.section_id
           LEFT JOIN ar_players pb ON pb.id = g.black_id LEFT JOIN ar_players pw ON pw.id = g.white_id
           WHERE g.visible = 1 AND t.kind <> 'otros' AND g.sgf_path IS NOT NULL"""
    missing = collections.Counter(); found = collections.Counter(); rows = []
    for gid, date, phase, path, kbu, ts, tn, es, el, df, dt, sec, nb, nw in con.execute(q):
        if path.lower() in on_disk:
            continue
        fase = "Main" if phase == "" else (phase or "(sin fase)")
        if fase != "Main" and not args.todas:
            continue
        missing[tn] += 1
        g = matched.get(gid) or ({"fn": kbu} if kbu else None)    # las del catálogo v2 ya traen su uuid
        if g:
            found[tn] += 1
            rows.append((tn, el or es, (dt or df or "")[:4], sec or "", fase, (date or "")[:10], nb or "", nw or "", gid,
                         f"{BASE}/games/{g['fn']}", ts, es))
    rows.sort(key=lambda r: (r[0].lower(), r[2], r[1], r[5]), reverse=False)

    with open(OUT, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["torneo", "edición", "año", "sección", "fase", "fecha", "negras", "blancas", "id", "enlace kifubara"])
        for r in rows:
            w.writerow(r[:10])
    per_ed = collections.defaultdict(list)
    for r in rows:
        per_ed[(r[10], r[11])].append(r)
    for d, _, files in os.walk(LISTS):                       # rehacer: fuera los kifubara.txt de antes
        if "kifubara.txt" in files:
            os.remove(os.path.join(d, "kifubara.txt"))
    for (ts, es), rs in per_ed.items():
        d = os.path.join(LISTS, ts, es)
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, "kifubara.txt"), "w", encoding="utf-8", newline="\n") as f:
            for r in rs:
                f.write(f"{r[8]} {r[9]}  {r[6]} – {r[7]}, {r[5]}\n")

    c = rep["counts"]
    print(f"Índice de kifubara: {c['partidas de la fuente']} partidas; casan con kifumaster {len(matched)}; "
          f"jugador sin equivalente {c['algún jugador sin equivalente']}; ganador distinto {len(rep['disagree'])}.")
    print(f"\nPartidas que faltan ({'todas las fases' if args.todas else 'solo Main'}) y cuántas están en kifubara:")
    print(f"{'Torneo':40s} {'faltan':>7s} {'en kifubara':>12s}")
    for tn, n in sorted(missing.items(), key=lambda x: (-found[x[0]], x[0])):
        if found[tn] or n:
            print(f"{tn[:40]:40s} {n:7d} {found[tn]:12d}")
    print(f"{'TOTAL':40s} {sum(missing.values()):7d} {sum(found.values()):12d}")
    print(f"\nListado con enlaces: {OUT}\nY en cada edición con alguna: lists\\<torneo>\\<edición>\\kifubara.txt")
    return 0


if __name__ == "__main__":
    sys.exit(main())
