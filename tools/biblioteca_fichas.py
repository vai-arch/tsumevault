"""Escribe en Calibre las fichas revisadas (titulo, autores, serie, etiquetas, nota, nivel...).

    biblioteca_fichas.bat              ensena los cambios, sin tocar nada
    biblioteca_fichas.bat --aplicar    copia la base de datos y los escribe

Lee biblioteca_revisar/fichas.json. Usa la API de Calibre, asi que se ejecuta con
calibre-debug y con Calibre cerrado. Un campo que no esta en la ficha no se toca.
"""
import json
import os
import shutil
import subprocess
import sys
from datetime import datetime

from calibre.library import db as abrir
from calibre.utils.date import UNDEFINED_DATE, utc_tz

RAIZ = os.environ.get("TSUMEVAULT") or os.getcwd()
BIB = os.path.join(RAIZ, "biblioteca")
REV = os.path.join(RAIZ, "biblioteca_revisar")


def calibre_abierto():
    if os.name != "nt":
        return False
    s = subprocess.run(["tasklist", "/FO", "CSV", "/NH"], capture_output=True, text=True, errors="replace").stdout.lower()
    return any(f'"{p}"' in s for p in ("calibre.exe", "calibre-parallel.exe", "calibre-server.exe"))


def valores(f):
    """Ficha -> campos tal como los guarda Calibre."""
    v = {"title": f["title"], "authors": tuple(f["authors"]), "tags": tuple(f["tags"]),
         "rating": 2 * f["rating"] if f["rating"] else None, "#nivel": f["nivel"], "publisher": f["publisher"],
         "pubdate": datetime(f["year"], 1, 2, tzinfo=utc_tz) if f["year"] else UNDEFINED_DATE,
         "languages": (f["lang"],)}
    if f["series"]:
        v["series"], v["series_index"] = f["series"][0], float(f["series"][1])
    if f["comments"]:
        v["comments"] = f"<p>{f['comments'].replace('&', '&amp;').replace('<', '&lt;')}</p>"
    return v


def distinto(campo, a, b):
    if campo == "tags":
        return set(a or ()) != set(b or ())
    if campo == "pubdate":
        return (a.year if a else 101) != b.year
    return (a or None) != (b or None)


def main():
    aplicar = "--aplicar" in sys.argv
    if calibre_abierto():
        sys.exit("Calibre esta abierto: cierralo y repite.")
    with open(os.path.join(REV, "fichas.json"), encoding="utf-8") as fh:
        fichas = {int(k): v for k, v in json.load(fh).items()}
    api = abrir(BIB).new_api
    ids = api.all_book_ids()
    cambios, saltados = {}, []
    for i, f in sorted(fichas.items()):
        titulo = api.field_for("title", i) if i in ids else None
        # que el numero siga siendo el mismo libro que se reviso
        if titulo not in (f["antes"], f["title"]):
            saltados.append(f"{i} {f['title']} (ahora es: {titulo})")
            continue
        for campo, v in valores(f).items():
            if distinto(campo, api.field_for(campo, i), v):
                cambios.setdefault(campo, {})[i] = v
    libros = {i for d in cambios.values() for i in d}
    print(f"{len(fichas)} fichas, {len(libros)} libros con cambios.")
    for campo, d in sorted(cambios.items()):
        print(f"  {campo:13} {len(d)}")
    for s in saltados:
        print(f"  NO COINCIDE, no se toca: {s}")
    for i in sorted(ids - set(fichas)):
        print(f"  Sin ficha: {i} {api.field_for('title', i)}")
    if not aplicar:
        print("No se ha cambiado nada. Para escribirlo: biblioteca_fichas.bat --aplicar")
        return
    if libros:
        copia = os.path.join(REV, f"metadata_{datetime.now():%Y%m%d_%H%M%S}.db")
        shutil.copyfile(os.path.join(BIB, "metadata.db"), copia)
        print(f"Copia de la base de datos: {copia}")
        # titulo y autores al final: son los que renombran carpetas
        for campo in sorted(cambios, key=lambda c: c in ("title", "authors")):
            api.set_field(campo, cambios[campo])
        api.dump_metadata()
    mal = [(i, c) for i, f in fichas.items() if i in ids and api.field_for("title", i) == f["title"]
           for c, v in valores(f).items() if distinto(c, api.field_for(c, i), v)]
    sin = [i for i in ids for x in api.formats(i) if not api.format_abspath(i, x)]
    print(f"Escrito. Campos que no han quedado bien: {mal or 'ninguno'}. Libros sin su archivo: {sin or 'ninguno'}.")
    if mal or sin:
        sys.exit(1)


main()
