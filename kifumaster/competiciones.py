"""Competiciones configuradas (docs/WORKPLAN_COMPETICIONES.md): un JSON por torneo en kifumaster/competiciones/ y las
reglas que traducen el nombre de una ronda en cada fuente a una fase nuestra.

clasificar(conf, fuente, seccion, ronda) → (fase, país, ronda dentro de la fase), o (None, "", "") si no se sabe.
Nunca se adivina: una ronda ambigua («Round 1» fuera de GtE: ¿del cuadro o de una preliminar?) queda sin clasificar.
"""
import json, os, re

HERE = os.path.dirname(os.path.abspath(__file__))
DIR = os.path.join(HERE, "competiciones")

PAISES = [("Korea", r"\bkorean?\b|한국|국내|韓国|韩国"), ("China", r"\bchin(a|ese)\b|중국|中国"), ("Japan", r"\bjapan(ese)?\b|일본|日本"),
          ("Taiwan", r"\btaiwan(ese)?\b|\bchinese taipei\b|대만|台湾|中華台北"), ("Vietnam", r"\bvietnam(ese)?\b|베트남|越南")]
PRELIMINAR = re.compile(r"prelim|qualif|예선|선발|予選|预选|选拔", re.I)
SEMIS = re.compile(r"semi-?\s*final|준결승|準決勝|半决赛", re.I)
CUARTOS = re.compile(r"quarter-?\s*final|준준결승|準々決勝", re.I)
FINAL = re.compile(r"\bfinals?\b|결승|決勝|决赛", re.I)
TAMANO = re.compile(r"\b(?:round of|last|best|top)\s*(\d+)\b|(\d+)\s*(?:강|强|強)", re.I)
ORDINAL = re.compile(r"\b(\d+)(?:st|nd|rd|th)\s+round\b|\bround\s+(\d+)\b", re.I)


def cargar(slug, carpeta=DIR):
    with open(os.path.join(carpeta, slug + ".json"), encoding="utf-8") as f:
        conf = json.load(f)
    ids = [x["id"] for x in conf["fases"]]
    if len(ids) != len(set(ids)):
        raise ValueError(f"{slug}: fases repetidas")
    for t in conf.get("traducciones", []):
        if t["fase"] not in ids:
            raise ValueError(f"{slug}: traducción a una fase que no existe: {t['fase']}")
    return conf


def pais(texto):
    t = texto or ""
    if re.search(r"chinese taipei", t, re.I):
        return "Taiwan"
    return next((p for p, rx in PAISES if re.search(rx, t, re.I)), "")


def _tamano(conf, n):
    """Fase del cuadro en la que quedan n jugadores."""
    f = "final" if n == 2 else f"r{n}"
    return f if f in {x["id"] for x in conf["fases"]} else None


def clasificar(conf, fuente, seccion, ronda):
    seccion, ronda = (seccion or "").strip(), (ronda or "").strip()
    for t in conf.get("traducciones", []):                   # lo configurado a mano, antes que las reglas comunes
        if t.get("fuente", fuente) == fuente and t["ronda"].lower() == ronda.lower():
            return t["fase"], t.get("pais", "") or pais(seccion), ronda
    ids = {x["id"] for x in conf["fases"]}
    texto = f"{seccion} {ronda}"
    if PRELIMINAR.search(texto):
        return ("pre", pais(texto), ronda) if "pre" in ids else (None, "", "")
    for rx, n in ((CUARTOS, 8), (SEMIS, 4), (FINAL, 2)):      # «준준결승» contiene «결승»: de más concreto a menos
        if rx.search(ronda):
            return _tamano(conf, n), "", ronda
    m = TAMANO.search(ronda)
    if m:
        return _tamano(conf, int(m.group(1) or m.group(2))), "", ronda
    m = ORDINAL.search(ronda)
    if m and fuente == "gte" and conf.get("cuadro"):          # GtE separa el cuadro de las preliminares: «1st round» es la primera del cuadro
        n = conf["cuadro"] >> (int(m.group(1) or m.group(2)) - 1)
        return _tamano(conf, n), "", ronda
    return None, "", ""


def esperadas(fase):
    """(mínimo, máximo) de partidas de una fase, o None si no se sabe (preliminares, ligas)."""
    if fase.get("al_mejor_de"):
        n = fase["al_mejor_de"]
        return n // 2 + 1, n
    return (fase["partidas"], fase["partidas"]) if fase.get("partidas") else None
