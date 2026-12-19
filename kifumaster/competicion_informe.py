#!/usr/bin/env python3
"""Informe de una competición (docs/WORKPLAN_COMPETICIONES.md, CO0). Solo lee; no cambia nada ni usa la red.

    python kifumaster/competicion_informe.py world-go-immortal

0. Cómo llama cada fuente a la competición, también con nombres que no tenemos apuntados.
1. Cómo está hoy en archive.db: ediciones, secciones, fases, niveles y fuentes.
2. Cómo llama cada fuente a sus rondas.
3. Cómo quedaría con kifumaster/competiciones/<torneo>.json: GtE manda; lo que no tenga, por el nombre en otra fuente.
4. Dudas: sin clasificar, huecos, sobras, ganadores distintos, rondas que no cuadran con el cuadro y partidas de las
   fuentes que no están en el archivo.
Escribe el informe en data/competiciones/<torneo>.txt y lo enseña.
"""
import collections, csv, datetime, glob, json, os, re, sqlite3, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import catalogo as cat                                        # noqa: E402
import competiciones as comp                                  # noqa: E402
import gte_parse as gp                                        # noqa: E402
import kifu_gogod as kg                                       # noqa: E402
import playgo_cruce as pc                                     # noqa: E402

DATA = os.environ.get("KIFU_DATA", os.path.join(HERE, "data"))


def gte_games(slug):
    """Partidas de las páginas de GtE de este torneo: [{…, edicion}]. Las fechas sin año toman el de la última completa."""
    base, out = os.path.join(DATA, "gte"), []
    p = os.path.join(base, "estado.json")
    estado = json.load(open(p, encoding="utf-8")) if os.path.exists(p) else {}
    mapa = {}
    for line in open(cat.GTE_TORNEOS, encoding="utf-8-sig"):
        line = line.split("#", 1)[0]
        if "=" in line:
            a, b = line.split("=", 1)
            mapa[a.strip()] = b.strip()
    for torneo, st in sorted(estado.items()):
        if (mapa.get(torneo) or st.get("slug")) != slug:
            continue
        for ed, info in sorted(st.get("ediciones", {}).items(), key=lambda x: int(x[0])):
            f = os.path.join(base, *torneo.split("/"), f"{ed}.html")
            if not os.path.exists(f):
                continue
            _, games = gp.parse_page(open(f, encoding="utf-8", errors="replace").read())
            full = [g["fecha"] for g in games if cat.FULL.match(g["fecha"])]
            ref = cat.day(max(full)) if full else cat.day(info.get("modificada") or info.get("leida") or "")
            for g in games:
                d = g["fecha"]
                if re.fullmatch(r"\d\d-\d\d", d) and ref:
                    for y in (ref.year, ref.year - 1):
                        x = cat.day(f"{y}-{d}")
                        if x and x <= ref + datetime.timedelta(days=1):
                            d = x.isoformat()
                            break
                out.append(dict(g, fecha=d if cat.FULL.match(d) else "", edicion=ed))
    return out


def informe(slug):
    L = []
    w = L.append
    conf = comp.cargar(slug)
    con = sqlite3.connect(f"file:{os.path.join(DATA, 'archive.db')}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    nx = [os.path.join(DATA, "gogod", "NamesXML.xml")] + sorted(glob.glob(os.path.join(DATA, "gogod", "*", "NamesXML.xml")))
    resolve = kg.player_resolver(con, kg.read_names_xml(next((x for x in nx if os.path.exists(x)), nx[0])), kg.read_alias_file(kg.ALIAS_FILE))
    cache = {}

    def key(name):
        if name not in cache:
            cache[name] = frozenset(resolve(name)) or frozenset({"n:" + kg.norm(name)})
        return cache[name]

    def pairs(a, b):
        return {frozenset((x, y)) for x in key(a) for y in key(b)}

    ar = [dict(r) for r in con.execute("""SELECT g.*, e.label AS ed, e.slug AS eslug, s.event_name AS seccion, b.name AS negras,
            w.name AS blancas, b.nationality AS nb, w.nationality AS nw FROM ar_games g JOIN ar_editions e ON e.id = g.edition_id
            LEFT JOIN ar_sections s ON s.id = g.section_id LEFT JOIN ar_players b ON b.id = g.black_id
            LEFT JOIN ar_players w ON w.id = g.white_id WHERE e.tournament_slug = ? ORDER BY g.date, g.id""", (slug,))]
    meta = dict(con.execute("SELECT key, value FROM ar_meta").fetchall())
    w(f"INFORME {conf['nombre']} ({slug}) · {datetime.date.today()}")
    w("catálogo: " + ", ".join(f"{k}={str(v)[:40]}" for k, v in sorted(meta.items())))
    if not ar:
        w("No hay partidas de este torneo en archive.db")
        return "\n".join(L) + "\n"

    w("\n== 1. CÓMO ESTÁ HOY ==")
    c, sg = collections.Counter(), collections.Counter()
    for g in ar:
        k = (g["ed"] or g["eslug"], g["seccion"] or "(sin sección)", g["phase"] or "-", g["nivel"] or "-", g["ronda"] or "-",
             g["fuente"] or "-", "" if g["visible"] else "OCULTA")
        c[k] += 1
        sg[k] += bool(g["has_sgf"])
    w("edición | sección | fase | nivel | ronda | fuente | partidas (con SGF)")
    for k, n in sorted(c.items()):
        w(" | ".join(x for x in k if x) + f" | {n} ({sg[k]})")

    # ── fuentes ──
    gte = gte_games(slug)
    kb_names = {ev for ev, v in cat.read_kb_torneos().items() if v[0] == slug}
    kbp = os.path.join(DATA, "kifubara", "games.tsv")
    kb_todas = []
    if os.path.exists(kbp):
        with open(kbp, encoding="utf-8") as f:
            kb_todas = list(csv.DictReader(f, delimiter="\t"))
    kb = [r for r in kb_todas if r["torneo"] in kb_names]
    rx = re.compile(conf.get("buscar") or "(?!)", re.I)
    pg_todas = pc.read_playgo("1900-01-01")
    pg = pc.pick_names([g for g in pg_todas if rx.search(g["ev"])], resolve)

    # nombres de la competición: los que ya conocemos, los que se parecen («buscar») y, sin mirar el nombre, los torneos
    # donde otra fuente tiene una partida nuestra (misma pareja, mismo día)
    w("\n== 0. CÓMO LLAMA CADA FUENTE A LA COMPETICIÓN ==")
    nuestras = {(frozenset((g["black_id"], g["white_id"])), g["date"][:10]) for g in ar if g["date"]}
    dias = {d for _, d in nuestras}
    for n, k in sorted(collections.Counter(g["event_name"] or "(vacío)" for g in ar).items()):
        w(f"archivo | {n} | {k} partidas")
    for n in sorted({g["edicion"] for g in gte}):
        w(f"gte | {slug}, edición {n} (por su dirección, no por el nombre)")
    for fu, filas, conocido in (
            ("kifubara", [(r["torneo"], (r["fecha"] or "")[:10], [r["negras"]], [r["blancas"]]) for r in kb_todas], lambda n: n in kb_names),
            ("playgo", [(g["ev"], g["date"], g["names_b"], g["names_w"]) for g in pg_todas], lambda n: bool(rx.search(n)))):
        tot, comunes, fechas = collections.Counter(), collections.Counter(), collections.defaultdict(list)
        for n, d, bs, ws in filas:
            tot[n] += 1
            fechas[n].append(d)
            if d in dias and any((pk, d) in nuestras for b in bs for x in ws for pk in pairs(b, x)):
                comunes[n] += 1
        for n in sorted(tot):
            if conocido(n) or rx.search(n) or comunes[n]:
                w(f"{fu} | {n or '(vacío)'} | {tot[n]} partidas, {min(fechas[n])} a {max(fechas[n])} | {comunes[n]} también en el archivo"
                  + ("" if conocido(n) else " | NOMBRE NUEVO: no se está usando"))
    F = []                                                    # (fuente, sección, ronda, jugador, jugador, fecha, ganador, kifu, edición)
    for g in gte:
        F.append(("gte", g["fase"], g["ronda"], g["ganador"], g["perdedor"], g["fecha"], g["ganador"], g["kifu"], g["edicion"]))
    for r in kb:
        s = (r.get("resultado") or "").upper()[:1]
        F.append(("kifubara", "", r.get("ronda") or "", r["negras"], r["blancas"], r["fecha"][:10],
                  r["negras"] if s == "B" else r["blancas"] if s == "W" else "", r["uuid"], ""))
    for g in pg:
        s = (g["re"] or "").upper()[:1]
        F.append(("playgo", g["ev"], g["round"], g["pb"], g["pw"], g["date"], g["pb"] if s == "B" else g["pw"] if s == "W" else "", g["fn"], ""))

    w("\n== 2. CÓMO LLAMA CADA FUENTE A SUS RONDAS ==")
    c = collections.Counter((f[0], f[1], f[2], f[8]) for f in F)
    for (fu, sec, rd, ed), n in sorted(c.items()):
        fase, ps, _ = comp.clasificar(conf, fu, sec, rd)
        w(f"{fu}{' ' + ed if ed else ''} | {sec or '-'} | {rd or '(vacía)'} | {n} → {fase or '¿?'}{' ' + ps if ps else ''}")
    for fu in ("gte", "kifubara", "playgo"):
        if not any(f[0] == fu for f in F):
            w(f"{fu}: sin partidas (¿falta su carpeta en data?)")

    # ── casar cada partida de las fuentes con una del archivo: misma pareja, primero el mismo día y luego ±1 ──
    idx = collections.defaultdict(list)
    for g in ar:
        if g["date"]:
            idx[(frozenset((g["black_id"], g["white_id"])), g["date"][:10])].append(g["id"])
    casadas, usadas, sueltas = collections.defaultdict(dict), set(), []
    pend = list(F)
    for ks in ((0,), (-1, 1)):
        resto = []
        for f in pend:
            d, hit = cat.day(f[5]), None
            for k in ks if d else ():
                ds = (d + datetime.timedelta(days=k)).isoformat()
                hit = next((x for pk in pairs(f[3], f[4]) for x in idx.get((pk, ds), ()) if (f[0], x) not in usadas), None)
                if hit:
                    break
            if hit:
                usadas.add((f[0], hit))
                casadas[hit][f[0]] = f
            else:
                resto.append(f)
        pend = resto
    sueltas = pend

    # ── clasificación propuesta ──
    distintos = []
    for g in ar:
        src = casadas[g["id"]]
        g["f"], g["p"], g["r"], g["por"] = None, "", "", ""
        prueba = [(x, src[x][1], src[x][2]) for x in ("gte", "kifubara", "playgo") if x in src]
        prueba.append(("archivo", " ".join(x for x in (g["phase"], g["event_name"]) if x), g["ronda"] or ""))
        for fu, sec, rd in prueba:
            fase, ps, r = comp.clasificar(conf, fu, sec, rd)
            if fase:
                g.update(f=fase, p=ps, r=r, por=fu)
                break
        if g["f"] == "pre" and not g["p"] and g["nb"] and g["nb"] == g["nw"]:
            g["p"] = str(g["nb"])                             # preliminar sin país en el nombre: la nacionalidad de los dos
        s = (g["result"] or "").upper()[:1]
        g["gana"] = g["black_id"] if s == "B" else g["white_id"] if s == "W" else None
        for fu, f in src.items():
            if f[6] and g["gana"] is not None and g["gana"] not in key(f[6]):
                distintos.append((g, fu, f))

    def linea(g):
        return (f"  {g['date']} {g['negras']} – {g['blancas']} {g['result'] or '¿?'} [{g['r'] or g['ronda'] or '-'}] por {g['por'] or '-'}"
                f"{'' if g['has_sgf'] else ' · sin SGF'}{'' if g['visible'] else ' · OCULTA'}  {g['id']}")

    w("\n== 3. CÓMO QUEDARÍA ==")
    avisos = []
    for ed in dict.fromkeys(g["ed"] or g["eslug"] for g in ar):
        gs = [g for g in ar if (g["ed"] or g["eslug"]) == ed and g["visible"]]
        w(f"\n-- Edición {ed}: {len(gs)} partidas visibles --")
        completa = {}
        for fa in conf["fases"]:
            x = [g for g in gs if g["f"] == fa["id"]]
            esp = comp.esperadas(fa)
            rango = "" if not esp else f"/{esp[0]}" if esp[0] == esp[1] else f"/{esp[0]}-{esp[1]}"
            w(f"{fa['nombre']}: {len(x)}{rango} · {sum(bool(g['has_sgf']) for g in x)} con SGF · "
              + ", ".join(f"{n} por {k}" for k, n in collections.Counter(g["por"] for g in x).items()))
            completa[fa["id"]] = bool(esp) and esp[0] <= len(x) <= esp[1]
            if esp and len(x) > esp[1]:
                avisos.append(f"{ed}: sobran partidas en {fa['nombre']} ({len(x)} de {esp[1]})")
            elif esp and len(x) < esp[0]:
                avisos.append(f"{ed}: faltan partidas en {fa['nombre']} ({len(x)} de {esp[0]}); normal si aún no se ha jugado")
            if fa.get("por_pais"):
                for ps, n in sorted(collections.Counter((g["p"] or "sin país", g["r"] or "-") for g in x).items()):
                    w(f"    {ps[0]} · {ps[1]}: {n}")
            else:
                L.extend(linea(g) for g in x)
        # el cuadro comprueba la ronda: quien juega una fase ha ganado la anterior (solo si la anterior está completa)
        orden = [f["id"] for f in reversed(conf["fases"]) if f["nivel"] != "preliminar"]
        for a, b in zip(orden, orden[1:]):
            if completa.get(a):
                ganadores = {g["gana"] for g in gs if g["f"] == a}
                for g in gs:
                    if g["f"] == b and not {g["black_id"], g["white_id"]} <= ganadores:
                        avisos.append(f"{ed}: en {b} juega alguien que no ganó en {a}:{linea(g)}")
        primera = [g for g in gs if orden and g["f"] == orden[0]]
        if primera:
            gana_pre = {g["gana"] for g in gs if g["f"] == "pre"}
            jug = {}
            for g in primera:
                jug[g["black_id"]], jug[g["white_id"]] = (g["negras"], g["nb"]), (g["blancas"], g["nw"])
            w(f"Participantes: {len(jug)}")
            for ps in sorted({str(v[1] or "¿país?") for v in jug.values()}):
                w(f"  {ps}: " + ", ".join(sorted(v[0] + (" (clasificado)" if i in gana_pre else "") for i, v in jug.items() if str(v[1] or "¿país?") == ps)))

    w("\n== 4. DUDAS ==")
    w("\n".join(avisos) or "Fases: sin avisos")
    x = [g for g in ar if not g["f"]]
    w(f"\nSin clasificar: {len(x)}")
    L.extend(f"{linea(g)} · {g['ed']} · {g['seccion']} · {g['event_name']}" for g in x)
    w(f"\nGanador distinto en otra fuente: {len(distintos)}")
    L.extend(f"{linea(g)} · {fu}: gana {f[6]}" for g, fu, f in distintos)
    w(f"\nEn una fuente y no en el archivo: {len(sueltas)}")
    L.extend(f"  {f[0]} | {f[1] or '-'} | {f[2] or '-'} | {f[5] or 'sin fecha'} | {f[3]} – {f[4] or '¿?'} | {f[7]}" for f in sueltas)
    rep = collections.defaultdict(list)
    for g in ar:
        if g["visible"] and g["date"]:
            rep[frozenset((g["black_id"], g["white_id"]))].append(g)
    dup = [(a, b) for gs in rep.values() for a, b in zip(gs, gs[1:])
           if abs((cat.day(a["date"]) - cat.day(b["date"])).days) <= 1 and "final" not in (a["f"], b["f"])]
    w(f"\nPosibles repetidas (misma pareja, ±1 día, fuera de la final): {len(dup)}")
    for a, b in dup:
        w(linea(a)); w(linea(b))
    con.close()
    return "\n".join(L) + "\n"


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if len(argv) != 1 or not re.fullmatch(r"[\w-]+", argv[0]):
        print("Uso: python kifumaster/competicion_informe.py <torneo>")
        return 2
    if not os.path.exists(os.path.join(DATA, "archive.db")):
        print("No encuentro archive.db en", DATA)
        return 1
    txt = informe(argv[0])
    out = os.path.join(DATA, "competiciones")
    os.makedirs(out, exist_ok=True)
    p = os.path.join(out, argv[0] + ".txt")
    with open(p, "w", encoding="utf-8") as f:
        f.write(txt)
    print(txt + "\nGuardado en " + p)
    return 0


if __name__ == "__main__":
    sys.exit(main())
