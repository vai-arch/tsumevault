"""Arreglos a mano hechos desde la página (botón Fix; server/archive_follow.py los guarda en archive/arreglos.json).

kifu_build los aplica en cada pasada junto con los ficheros de siempre, así que sobreviven a todas las reconstrucciones:
  ocultar, edicion («torneo/edición»), negras, blancas  → como en correcciones.txt
  resultado («B+R», «W+1.5»…), sin_sgf                 → correcciones nuevas (catalogo.aplicar_finales)
  fase                                                 → como «a_mano» en el fichero de la competición
  unir («el que se queda = el otro nombre»)             → como una línea de gogod_alias.txt
Dónde está el fichero: KIFU_ARREGLOS, o arreglos.json en TSUMEVAULT_ARCHIVE_DIR (el servidor lo exporta); si no hay, nada.
"""
import json, os


def ruta():
    if os.environ.get("KIFU_ARREGLOS"):
        return os.environ["KIFU_ARREGLOS"]
    d = os.environ.get("TSUMEVAULT_ARCHIVE_DIR")
    return os.path.join(d, "arreglos.json") if d else None


def leer(path=None):
    """Los arreglos activos, en orden."""
    p = path or ruta()
    if not p or not os.path.exists(p):
        return []
    try:
        with open(p, encoding="utf-8") as f:
            d = json.load(f)
    except (OSError, ValueError):
        return []
    return [a for a in (d.get("arreglos", []) if isinstance(d, dict) else []) if a.get("activo") and a.get("tipo")]


OPS = {"ocultar": "ocultar", "edicion": "->", "negras": "negras", "blancas": "blancas", "resultado": "resultado", "sin_sgf": "sin_sgf"}


def correcciones(lst=None):
    """{partida: [(op, valor)]}, con las mismas operaciones que correcciones.txt (más resultado y sin_sgf)."""
    out = {}
    for a in leer() if lst is None else lst:
        if a["tipo"] in OPS and a.get("partida"):
            out.setdefault(a["partida"].lower(), []).append((OPS[a["tipo"]], a.get("valor") or ""))
    return out


def fases(lst=None):
    return {a["partida"].lower(): a["valor"] for a in (leer() if lst is None else lst) if a["tipo"] == "fase" and a.get("partida") and a.get("valor")}


def alias(lst=None):
    """[(nombre que se queda, otro nombre)], como las líneas de gogod_alias.txt."""
    out = []
    for a in leer() if lst is None else lst:
        if a["tipo"] == "unir" and "=" in (a.get("valor") or ""):
            x, _, y = a["valor"].partition("=")
            if x.strip() and y.strip():
                out.append((x.strip(), y.strip()))
    return out
