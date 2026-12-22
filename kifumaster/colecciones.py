#!/usr/bin/env python3
"""Rellena desde las colecciones que ya están en este PC (GoGoD y Brouwer) las partidas del catálogo que no tienen SGF, antes
de pedírselas a kifubara. Lo llama la pasada diaria del PC (diario.py).

    python kifumaster/colecciones.py             solo si hay algo nuevo que buscar
    python kifumaster/colecciones.py --siempre   aunque no lo haya

Abrir las dos colecciones tarda un par de minutos, y casi todos los días no hay nada nuevo. Por eso apunta en
data/colecciones.json lo que ya buscó sin encontrarlo y solo vuelve a mirar si faltan partidas distintas, si cambia una
colección o si cambian gogod_alias.txt o duplicados.txt. Las partidas de los últimos meses no cuentan: aún no pueden estar.
Copiar lo hace kifu_gogod.py, con sus reglas de siempre (no sobrescribe nada y deja fuera las dudosas).
"""
import argparse, datetime, hashlib, json, os, sqlite3, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import kifu_gogod as kg                                      # noqa: E402

ESTADO = os.path.join(kg.DATA, "colecciones.json")
RECIENTE = 180                                               # días


def faltan(hoy=None):
    """ids de las partidas visibles sin SGF en su carpeta que ya podrían estar en una colección."""
    tope = ((hoy or datetime.date.today()) - datetime.timedelta(days=RECIENTE)).isoformat()
    con = sqlite3.connect(f"file:{kg.DB}?mode=ro", uri=True)
    try:
        return {gid for gid, path in con.execute("SELECT id, sgf_path FROM ar_games WHERE visible = 1 AND sgf_path IS NOT NULL AND COALESCE(date, '') < ?", (tope,))
                if not os.path.exists(os.path.join(kg.LISTS, *path.split("/")))}
    finally:
        con.close()


def fuentes():
    """Las colecciones que hay en este PC, con una marca que cambia si cambia su contenido (una compra nueva, por ejemplo)."""
    out = {}
    for f in ("gogod", "aeb"):
        d = os.path.join(kg.DATA, f)
        marca = os.path.join(d, "GameData.txt") if f == "gogod" else d
        if os.path.exists(marca):
            out[f] = f"{int(os.stat(marca).st_mtime)}-{len(os.listdir(d))}"
    return out


def reglas():
    h = hashlib.sha1()
    for p in (kg.ALIAS_FILE, kg.DUPS_FILE):
        if os.path.exists(p):
            with open(p, "rb") as f:
                h.update(f.read())
    return h.hexdigest()


def leer_estado():
    try:
        with open(ESTADO, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--siempre", action="store_true", help="buscar aunque no haya nada nuevo")
    a = ap.parse_args(argv)
    if not os.path.exists(kg.DB):
        print(f"No encuentro archive.db: {kg.DB}")
        return 1
    fs = fuentes()
    if not fs:
        print("Colecciones: en este PC no están GoGoD ni Brouwer")
        return 0
    antes, falta, clave = leer_estado(), faltan(), {"fuentes": fs, "reglas": reglas()}
    nuevas = falta - set(antes.get("vistas") or [])
    if not a.siempre and not nuevas and {k: antes.get(k) for k in clave} == clave:
        print("Colecciones: nada nuevo que buscar")
        return 0
    print(f"Colecciones: faltan {len(falta)} partidas, {len(nuevas)} sin buscar todavía")
    for f in fs:
        if kg.main(["--fuente", f]):
            return 1                                         # sin apuntarlo: mañana lo intenta otra vez
    quedan = faltan()
    with open(ESTADO + ".tmp", "w", encoding="utf-8") as fo:
        json.dump({**clave, "vistas": sorted(quedan)}, fo)
    os.replace(ESTADO + ".tmp", ESTADO)
    print(f"Colecciones: {len(falta - quedan)} partidas copiadas")
    return 0


if __name__ == "__main__":
    sys.exit(main())
