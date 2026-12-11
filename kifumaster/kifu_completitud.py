#!/usr/bin/env python3
"""Listado de completitud del archivo: por torneo, edición (año), sección y fase, cuántas partidas hay y cuántas
tienen SGF. Solo los torneos visibles (no los «otros» ocultos).

    python kifumaster/kifu_completitud.py

Lee data/archive.db (la de kifu_build) y mira en el disco (data/lists/<torneo>/<edición>/<id>.sgf) qué SGF hay,
así que es exacto aunque no se haya vuelto a ejecutar kifu_build. Escribe data/completitud.csv, para Excel en
español (separador ';', coma decimal, UTF-8 con BOM). Filas:
  - nivel 'fase':    una por torneo / edición / sección / fase ('Main' = tabla principal)
  - nivel 'edición': total de la edición
  - nivel 'torneo':  total del torneo
y en pantalla un resumen por torneo.
"""
import collections, csv, os, sqlite3, sys

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.environ.get("KIFU_DATA", os.path.join(HERE, "data"))
DB = os.path.join(DATA, "archive.db")
LISTS = os.path.join(DATA, "lists")
OUT = os.path.join(DATA, "completitud.csv")


def pct(s, n):
    return f"{100 * s / n:.1f}".replace(".", ",") if n else ""


def year_of(date_from, date_to):
    return (date_to or date_from or "")[:4]


def collect(con, has_file):
    """Devuelve [(torneo, nombre, país, ed_ord, ed_slug, ed_label, desde, hasta, sec_ord, sección, fase, n, con_sgf)]."""
    q = """SELECT t.slug, t.name, t.country, e.ord, e.slug, e.label, e.date_from, e.date_to,
                  s.ord, s.event_name, g.phase, g.sgf_path
           FROM ar_games g
           JOIN ar_editions e ON e.id = g.edition_id
           JOIN ar_tournaments t ON t.slug = e.tournament_slug
           LEFT JOIN ar_sections s ON s.id = g.section_id
           WHERE g.visible = 1 AND t.kind <> 'otros'"""
    agg = collections.OrderedDict()
    for ts, tn, country, eo, es, el, df, dt, so, sec, phase, path in con.execute(q):
        key = (ts, tn, country or "", eo, es, el or es, df or "", dt or "", so if so is not None else 9999,
               sec or "(sin sección)", "Main" if phase == "" else (phase or "(sin fase)"))
        a = agg.setdefault(key, [0, 0])
        a[0] += 1
        a[1] += 1 if path and has_file(path) else 0
    return [k + tuple(v) for k, v in agg.items()]


def main(argv=None):
    if not os.path.exists(DB):
        print(f"No encuentro {DB}: ejecuta antes kifu_build.bat")
        return 1
    con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    on_disk = set()
    for d, _, files in os.walk(LISTS):
        rel = os.path.relpath(d, LISTS).replace("\\", "/")
        for n in files:
            if n.lower().endswith(".sgf"):
                on_disk.add(f"{rel}/{n[:-4].lower()}.sgf")
    rows = collect(con, lambda p: p.lower() in on_disk)
    # orden: torneo (por nombre), edición más reciente primero (ord de kifumaster), sección, fase (Main primero)
    rows.sort(key=lambda r: (r[1].lower(), r[3], r[8], r[10] != "Main", r[10]))

    by_ed, by_t = collections.OrderedDict(), collections.OrderedDict()
    phases_of = collections.defaultdict(list)                 # (torneo, edición) → sus filas de fase
    for r in rows:
        phases_of[(r[0], r[4])].append(r)
        e = by_ed.setdefault((r[0], r[4]), [r, 0, 0]); e[1] += r[11]; e[2] += r[12]
        t = by_t.setdefault(r[0], [r, 0, 0, set()]); t[1] += r[11]; t[2] += r[12]; t[3].add(r[4])

    with open(OUT, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["nivel", "torneo", "país", "edición", "año", "desde", "hasta", "sección", "fase", "partidas", "con SGF", "faltan", "% completo"])
        for ts, (r, n, s, eds) in by_t.items():
            w.writerow(["torneo", r[1], r[2], f"{len(eds)} ediciones", "", "", "", "", "", n, s, n - s, pct(s, n)])
            for (t2, es), (re_, en, esg) in by_ed.items():
                if t2 != ts:
                    continue
                w.writerow(["edición", r[1], r[2], re_[5], year_of(re_[6], re_[7]), re_[6], re_[7], "", "", en, esg, en - esg, pct(esg, en)])
                for x in phases_of[(ts, es)]:
                    w.writerow(["fase", x[1], x[2], x[5], year_of(x[6], x[7]), x[6], x[7], x[9], x[10], x[11], x[12], x[11] - x[12], pct(x[12], x[11])])

    tot_n = sum(v[1] for v in by_t.values()); tot_s = sum(v[2] for v in by_t.values())
    print(f"{'Torneo':40s} {'ed.':>4s} {'partidas':>9s} {'con SGF':>8s} {'%':>6s}")
    for ts, (r, n, s, eds) in sorted(by_t.items(), key=lambda x: x[1][0][1].lower()):
        print(f"{r[1][:40]:40s} {len(eds):4d} {n:9d} {s:8d} {100 * s / n if n else 0:5.1f}%")
    print(f"{'TOTAL':40s} {'':4s} {tot_n:9d} {tot_s:8d} {100 * tot_s / tot_n if tot_n else 0:5.1f}%")
    print(f"\nListado completo (torneo → edición → sección y fase): {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
