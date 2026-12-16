#!/usr/bin/env python3
"""Mide (sin copiar nada) cuántas partidas del archivo sin SGF tienen solo el año como fecha (AAAA-01-01) y cuántas
se encontrarían en GoGoD casando por AÑO + pareja de jugadores (+ ganador), en vez de por fecha exacta ±2 días.

    python kifumaster/gogod_anyo_medir.py

Para decidir si merece la pena un modo «por año» en kifu_gogod.py. Las partidas de GoGoD que ya casan por fecha
con otra del archivo no cuentan como candidatas. Cuando hay varias candidatas, prueba a desempatar por el nombre del
torneo (palabras en común con el EV de GoGoD). Escribe el informe en pantalla y en data/logs/gogod_anyo_<fecha>.txt.
"""
import collections, datetime, importlib.util, os, re, sqlite3, sys

HERE = os.path.dirname(os.path.abspath(__file__))
_spec = importlib.util.spec_from_file_location("kifu_gogod", os.path.join(HERE, "kifu_gogod.py"))
kg = importlib.util.module_from_spec(_spec); _spec.loader.exec_module(kg)
DATA, LISTS, GOGOD = kg.DATA, kg.LISTS, kg.GOGOD
STOP = {"the", "of", "cup", "tournament", "league", "title", "match", "game", "final", "and", "st", "nd", "rd", "th"}


def words(s):
    return {w for w in re.findall(r"[a-z]+", (s or "").lower()) if w not in STOP and len(w) > 2}


def read_gamedata_years(path):
    """Como kifu_gogod.read_gamedata, pero con el año aunque la fecha sea incompleta (1962, 1962-05…)."""
    out = []
    for line in open(path, encoding="utf-8", errors="replace"):
        f = line.rstrip("\r\n").split("|")
        if len(f) < 17:
            continue
        m = re.match(r"(\d{4})", f[9])
        if m:
            out.append({"fn": f[0], "pw": f[1], "pb": f[4], "ev": f[7], "ro": f[8], "year": m.group(1),
                        "dt": f[9], "re": f[16]})
    return out


def on_disk():
    out = set()
    for d, _, files in os.walk(LISTS):
        rel = os.path.relpath(d, LISTS).replace("\\", "/")
        out.update(f"{rel}/{n[:-4].lower()}.sgf" for n in files if n.lower().endswith(".sgf"))
    return out


def main():
    gamedata = os.path.join(GOGOD, "GameData.txt")
    for p in (kg.DB, gamedata):
        if not os.path.exists(p):
            print(f"No encuentro {p}"); return 1
    con = sqlite3.connect(f"file:{kg.DB}?mode=ro", uri=True)
    cands = kg.read_names_xml(os.path.join(GOGOD, "NamesXML.xml"))
    aliases = kg.read_alias_file(kg.ALIAS_FILE)
    players = kg.player_resolver(con, cands, aliases)
    print("Leyendo GoGoD y archive.db…")
    matched, _ = kg.match(con, kg.read_gamedata(gamedata), cands, aliases)
    used = {g["fn"] for g in matched.values()}                 # ya casan por fecha con otra del archivo
    gd = [g for g in read_gamedata_years(gamedata) if g["fn"] not in used]
    by_year = collections.defaultdict(list)
    unknown = 0
    for g in gd:
        B, W = players(g["pb"]), players(g["pw"])
        if not B or not W:
            unknown += 1
            continue
        g["B"], g["W"] = B, W
        by_year[g["year"]].append(g)

    disk = on_disk()
    rows = con.execute("""SELECT g.id, g.date, g.black_id, g.white_id, g.result, g.sgf_path, t.name, t.seguido
        FROM ar_games g JOIN ar_editions e ON e.id = g.edition_id JOIN ar_tournaments t ON t.slug = e.tournament_slug
        WHERE g.visible = 1 AND g.sgf_path IS NOT NULL""").fetchall()
    nosgf = [r for r in rows if r[5].lower() not in disk]
    yonly = [r for r in nosgf if r[1] and r[1][4:10] == "-01-01"]
    c = collections.Counter()
    per = collections.defaultdict(collections.Counter)
    claims = collections.defaultdict(list)                     # partida de GoGoD → ids del archivo que la quieren
    found, samples = {}, collections.defaultdict(list)
    for gid, date, b, w, res, path, tname, seg in yonly:
        k = per[(tname, seg)]
        k["solo año"] += 1
        cs = [g for g in by_year.get(date[:4], ())
              if (b in g["B"] and w in g["W"]) or (b in g["W"] and w in g["B"])]
        wa = kg.winner(res)
        cs = [g for g in cs if not (wa and kg.winner(g["re"]) and wa != kg.winner(g["re"]))]
        if len(cs) > 1:                                        # desempate por el torneo
            tw = words(tname)
            best = [g for g in cs if tw & words(g["ev"])]
            if len(best) == 1:
                cs = best
                k["desempate por torneo"] += 1
        if not cs:
            k["no está en GoGoD"] += 1
        elif len(cs) > 1:
            k["varias candidatas"] += 1
            if len(samples["varias"]) < 8:
                samples["varias"].append(f"{tname} {date[:4]}: {len(cs)} candidatas, p. ej. {cs[0]['dt']} {cs[0]['ev']}")
        else:
            claims[cs[0]["fn"]].append(gid)
            found[gid] = (cs[0], tname, date)
    for fn, ids in claims.items():                             # una de GoGoD pedida por varias del archivo: ambigua
        if len(ids) > 1:
            for gid in ids:
                g, tname, date = found.pop(gid)
                seg = next(r[7] for r in yonly if r[0] == gid)
                per[(tname, seg)]["varias candidatas"] += 1
                c["la misma de GoGoD para varias del archivo"] += 1
    for gid, (g, tname, date) in found.items():
        seg = next(r[7] for r in yonly if r[0] == gid)
        per[(tname, seg)]["se encontraría"] += 1
        if len(samples["ok"]) < 10:
            samples["ok"].append(f"{tname} {date[:4]} → GoGoD {g['dt']} {g['ev']} ({g['pb']} – {g['pw']})")

    tot = collections.Counter()
    for k in per.values():
        tot.update(k)
    out = []
    w = out.append
    w(f"Partidas visibles sin SGF: {len(nosgf)}; con fecha de solo año (AAAA-01-01): {len(yonly)}")
    w(f"  se encontrarían en GoGoD por año + jugadores (una sola candidata): {tot['se encontraría']}"
      f" (de ellas, desempatadas por el torneo: {tot['desempate por torneo']})")
    w(f"  varias candidatas, sin decidir: {tot['varias candidatas']}; la misma de GoGoD para varias: "
      f"{c['la misma de GoGoD para varias del archivo']}; no están en GoGoD: {tot['no está en GoGoD']}")
    w(f"  (partidas de GoGoD con algún jugador sin equivalente, fuera del cruce: {unknown})")
    w("")
    w(f"  {'torneo':34s} {'seguido':>7s} {'solo año':>9s} {'encontr.':>9s} {'varias':>7s} {'no está':>8s}")
    for (tn, seg), k in sorted(per.items(), key=lambda x: (-x[1]["solo año"])):
        w(f"  {tn[:34]:34s} {'sí' if seg else '':>7s} {k['solo año']:9d} {k['se encontraría']:9d} "
          f"{k['varias candidatas']:7d} {k['no está en GoGoD']:8d}")
    for title, key in (("Ejemplos de las que se encontrarían:", "ok"), ("Ejemplos con varias candidatas:", "varias")):
        if samples[key]:
            w(""); w(title)
            for s in samples[key]:
                w("  " + s)
    text = "\n".join(out)
    print(text)
    os.makedirs(os.path.join(DATA, "logs"), exist_ok=True)
    p = os.path.join(DATA, "logs", f"gogod_anyo_{datetime.date.today():%Y%m%d}.txt")
    open(p, "w", encoding="utf-8").write(text + "\n")
    print(f"\nInforme: {p}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
