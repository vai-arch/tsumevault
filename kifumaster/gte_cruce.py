#!/usr/bin/env python3
"""Cruza las partidas de Go to Everyone con kifubara y con el archivo (docs/WORKPLAN_CATALOGO.md, G3).

    python kifumaster/gte_cruce.py

Lee las páginas de data/gte (gte_leer.py), el índice de kifubara (data/kifubara/games.tsv) y archive.db. Para cada
partida de GtE busca la misma partida (misma pareja de jugadores, misma fecha ±1 día) en kifubara y en el archivo.
Las fechas que GtE da sin año («11-16») se resuelven así: se prueba el año de la última fecha completa de la página
(o de su última actualización) y el anterior, y se queda el que case con kifubara o con el archivo; si no casa
ninguno, la fecha más reciente que no sea posterior a esa referencia.

Escribe data/gte/cruce.tsv (una fila por partida de GtE, con lo encontrado) y un resumen por torneo: cuántas partidas
tiene GtE, cuántas importantes (todo menos las preliminares; la preliminar final cuenta como importante), cuántas
están en kifubara, en el archivo y con SGF, y cuántas solo están en GtE (con o sin kifu en GtE).
"""
import collections, csv, datetime, json, os, re, sqlite3, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import kifu_gogod as kg                                     # noqa: E402
import gte_parse as gp                                      # noqa: E402

DATA = os.environ.get("KIFU_DATA", os.path.join(HERE, "data"))
GTE = os.path.join(DATA, "gte")
DB = os.path.join(DATA, "archive.db")
KIFUBARA = os.path.join(DATA, "kifubara", "games.tsv")
OUT = os.path.join(GTE, "cruce.tsv")
COLS = ["torneo", "slug", "edicion", "fase", "nivel", "ronda", "ganador", "perdedor", "resultado", "fecha_gte", "fecha",
        "kifu_gte", "kifubara", "archivo", "archivo_sgf"]
FULL = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def nivel(fase):
    """Nivel de una fase de GtE: preliminar / preliminar final / principal / título."""
    f = fase.lower()
    if "last preliminary" in f:
        return "preliminar final"
    if "preliminary" in f:
        return "preliminar"
    if f.startswith("title match"):
        return "titulo"
    return "principal"


def importante(nv):
    return nv != "preliminar"


def read_kifubara(path):
    out = []
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            for r in csv.DictReader(f, delimiter="\t"):
                if r.get("fecha") and r.get("negras") and r.get("blancas"):
                    out.append((r["uuid"], r["negras"], r["blancas"], r["fecha"][:10], r.get("resultado", "")))
    return out


def day(s):
    try:
        return datetime.date.fromisoformat(s[:10])
    except ValueError:
        return None


def main(argv=None):
    for p, what in ((DB, "archive.db"), (GTE, "las páginas de GtE (ejecuta antes gte_leer.bat)")):
        if not os.path.exists(p):
            print(f"No encuentro {what}: {p}")
            return 1
    con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    cands = kg.read_names_xml(os.path.join(DATA, "gogod", "NamesXML.xml"))
    resolve = kg.player_resolver(con, cands, kg.read_alias_file(kg.ALIAS_FILE))
    cache = {}

    def key(name):
        if name not in cache:
            ids = resolve(name)
            cache[name] = frozenset(ids) if ids else frozenset({"n:" + kg.norm(kg.strip_marks(name))})
        return cache[name]

    def pair_keys(a, b):
        return {frozenset((x, y)) for x in key(a) for y in key(b)}

    # índices: (pareja, fecha) → lista
    kb_idx = collections.defaultdict(list)
    for uuid, pb, pw, d, re_ in read_kifubara(KIFUBARA):
        for pk in pair_keys(pb, pw):
            kb_idx[(pk, d)].append(uuid)
    ar_idx = collections.defaultdict(list)
    for gid, d, b, w, has in con.execute("SELECT id, date, black_id, white_id, has_sgf FROM ar_games WHERE date IS NOT NULL"):
        if b and w and d and len(d) >= 10:
            ar_idx[(frozenset((b, w)), d[:10])].append((gid, has))

    def find(idx, a, b, d):
        dd = day(d)
        if not dd:
            return []
        for k in (0, -1, 1):
            ds = (dd + datetime.timedelta(days=k)).isoformat()
            for pk in pair_keys(a, b):
                if idx.get((pk, ds)):
                    return idx[(pk, ds)]
        return []

    estado = json.load(open(os.path.join(GTE, "estado.json"), encoding="utf-8")) if os.path.exists(os.path.join(GTE, "estado.json")) else {}
    rows = []
    for torneo, st in sorted(estado.items()):
        slug = st.get("slug", "")
        cc, code = torneo.split("/", 1)
        for ed, info in sorted(st.get("ediciones", {}).items(), key=lambda x: int(x[0])):
            f = os.path.join(GTE, cc, code, f"{ed}.html")
            if not os.path.exists(f):
                continue
            _, games = gp.parse_page(open(f, encoding="utf-8", errors="replace").read())
            fulls = [g_["fecha"] for g_ in games if FULL.match(g_["fecha"])]
            ref = max(fulls) if fulls else (info.get("modificada") or info.get("leida", "")[:10])
            ref_d = day(ref) or datetime.date.today()
            for g_ in games:
                fecha, kb, ar = g_["fecha"], [], []
                if FULL.match(fecha):
                    kb, ar = find(kb_idx, g_["ganador"], g_["perdedor"], fecha), find(ar_idx, g_["ganador"], g_["perdedor"], fecha)
                elif re.match(r"^\d{2}-\d{2}$", fecha):
                    opts = []
                    for y in (ref_d.year, ref_d.year - 1):
                        try:
                            d = datetime.date(y, int(fecha[:2]), int(fecha[3:]))
                        except ValueError:
                            continue
                        if d <= ref_d + datetime.timedelta(days=1):
                            opts.append(d.isoformat())
                    chosen = ""
                    for d in opts:
                        kb, ar = find(kb_idx, g_["ganador"], g_["perdedor"], d), find(ar_idx, g_["ganador"], g_["perdedor"], d)
                        if kb or ar:
                            chosen = d
                            break
                    fecha = chosen or (opts[0] if opts else fecha)
                nv = nivel(g_["fase"])
                rows.append(dict(torneo=torneo, slug=slug, edicion=ed, fase=g_["fase"], nivel=nv, ronda=g_["ronda"],
                                 ganador=g_["ganador"], perdedor=g_["perdedor"], resultado=g_["resultado"],
                                 fecha_gte=g_["fecha"], fecha=fecha, kifu_gte=g_["kifu"], kifubara=kb[0] if kb else "",
                                 archivo=ar[0][0] if ar else "", archivo_sgf="1" if ar and ar[0][1] else ""))
    with open(OUT, "w", encoding="utf-8", newline="\n") as f:
        f.write("\t".join(COLS) + "\n")
        for r in rows:
            f.write("\t".join(str(r[c]).replace("\t", " ") for c in COLS) + "\n")

    # resumen
    tot = collections.defaultdict(collections.Counter)
    for r in rows:
        t = tot[r["torneo"]]
        imp = importante(r["nivel"])
        for scope in (("todas",), ("importantes",) if imp else ()):
            for s in scope:
                t[s] += 1
                t[s + "_kifubara"] += bool(r["kifubara"])
                t[s + "_archivo"] += bool(r["archivo"])
                t[s + "_sgf"] += bool(r["archivo_sgf"])
                solo = not r["kifubara"] and not r["archivo_sgf"]
                t[s + "_solo_gte"] += solo
                t[s + "_solo_gte_kifu"] += solo and bool(r["kifu_gte"])
    print(f"{'torneo':26s} {'imp.':>5s} {'en kb':>6s} {'archivo':>7s} {'con SGF':>7s} {'solo GtE':>8s} {'(kifu)':>6s}   | todas {'solo GtE':>8s}")
    acc = collections.Counter()
    for torneo, t in sorted(tot.items()):
        print(f"{torneo:26s} {t['importantes']:5d} {t['importantes_kifubara']:6d} {t['importantes_archivo']:7d} {t['importantes_sgf']:7d}"
              f" {t['importantes_solo_gte']:8d} {t['importantes_solo_gte_kifu']:6d}   | {t['todas']:5d} {t['todas_solo_gte']:8d}")
        acc.update(t)
    print(f"{'TOTAL':26s} {acc['importantes']:5d} {acc['importantes_kifubara']:6d} {acc['importantes_archivo']:7d} {acc['importantes_sgf']:7d}"
          f" {acc['importantes_solo_gte']:8d} {acc['importantes_solo_gte_kifu']:6d}   | {acc['todas']:5d} {acc['todas_solo_gte']:8d}")
    print(f"\nDetalle: {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
