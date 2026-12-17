#!/usr/bin/env python3
"""Analiza mis partidas con el KataGo de este PC (docs/WORKPLAN_PARTIDAS.md, sección 9).

    python tools/mejorar_analisis.py --rapida [--partida ID]   velocidad: 8 posiciones repartidas por la partida
    python tools/mejorar_analisis.py --prueba [--partida ID]   velocidad y calidad con la partida entera

De momento solo hace la prueba: lee una partida del servidor y no guarda ni cambia nada en él.
Configuración de cada PC en mejorar_analisis.ini (fuera de git). Solo usa la biblioteca estándar."""
import argparse
import configparser
import glob
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "server"))
import ai_engines  # noqa: E402 — la misma lectura de SGF que el servidor

INI = os.path.join(ROOT, "mejorar_analisis.ini")
EJEMPLO = os.path.join(ROOT, "mejorar_analisis.ejemplo.ini")
MODELO = "kata1-b18c384nbt-s9996604416-d4316597426.bin.gz"
MODELO_URL = "https://katagotraining.org/networks/kata1/"
VISITAS = 500            # las previstas para el programa definitivo
VISITAS_MENOS = 100      # --prueba: ¿bastaría con menos?
VISITAS_REF = 2000       # referencia con la que se compara en --prueba
PARTIDA_TIPO = 130       # jugadas de una partida mía normal, para la estimación


class Fallo(Exception):
    """Error con un mensaje para Victor; sin traza."""


# ── Configuración ──
def buscar_katago():
    """KataGo y modelo ya instalados con KaTrain, si se encuentran: (exe, modelo), '' lo que falte."""
    home = os.path.expanduser("~")
    local, prog = os.environ.get("LOCALAPPDATA", ""), os.environ.get("PROGRAMFILES", "")
    pyth = [os.path.join(b, d) for b in (home, local, os.environ.get("PROGRAMDATA", "")) if b for d in ("anaconda3", "miniconda3")]
    pyth += [sys.prefix] + glob.glob(os.path.join(local, "Programs", "Python", "Python*")) if local else [sys.prefix]
    pyth += [e for p in list(pyth) for e in glob.glob(os.path.join(p, "envs", "*"))]
    exes, mods = [], []
    try:   # lo que tenga puesto en los ajustes de KaTrain va primero
        with open(os.path.join(home, ".katrain", "config.json"), encoding="utf-8") as f:
            eng = json.load(f).get("engine", {})
        exes.append(eng.get("katago") or "")
        mods.append(eng.get("model") or "")
    except (OSError, ValueError, AttributeError):
        pass
    exes += glob.glob(os.path.join(home, ".katrain", "katago*.exe"))
    exes += [os.path.join(p, "Lib", "site-packages", "katrain", "KataGo", "katago.exe") for p in pyth]
    exes += [os.path.join(b, "KaTrain", "katrain", "KataGo", "katago.exe") for b in (local, prog, os.path.join(local, "Programs")) if b]
    exes.append(shutil.which("katago") or "")
    mods += glob.glob(os.path.join(home, ".katrain", "*.bin.gz"))
    mods += [m for p in pyth for m in glob.glob(os.path.join(p, "Lib", "site-packages", "katrain", "models", "*.bin.gz"))]
    exe = next((e for e in exes if e and os.path.isfile(e)), "")
    # el modelo tiene que ser el mismo en todos los PC: no vale otro que haya por ahí
    return exe, next((m for m in mods if m and os.path.basename(m) == MODELO and os.path.isfile(m)), "")


def crear_ini():
    with open(EJEMPLO, encoding="utf-8") as f:
        txt = f.read()
    exe, modelo = buscar_katago()
    for k, v in (("exe =\n", f"exe = {exe}\n"), ("modelo =\n", f"modelo = {modelo}\n")):
        assert txt.count("\n" + k) == 1
        txt = txt.replace("\n" + k, "\n" + v)
    with open(INI, "w", encoding="utf-8") as f:
        f.write(txt)
    print(f"He creado {INI}")
    print("  KataGo: " + (exe or "no lo encuentro; pon la ruta de katago.exe"))
    print("  Modelo: " + (modelo or f"no lo encuentro; búscalo por su nombre, descárgalo y pon la ruta:\n    {MODELO}\n    {MODELO_URL}"))
    print("Revísalo, guárdalo y vuelve a lanzar el .bat.")
    if os.name == "nt":
        os.startfile(INI)  # noqa: S606 — se abre en el Bloc de notas


def leer_ini():
    cp = configparser.ConfigParser(interpolation=None)
    cp.read(INI, encoding="utf-8-sig")   # el Bloc de notas puede guardar con BOM
    g = lambda s, k, d="": cp.get(s, k, fallback=d).strip().strip('"')  # noqa: E731
    cfg = {"exe": g("katago", "exe"), "modelo": g("katago", "modelo"),
           "otros": [m.strip().strip('"') for m in g("katago", "modelos_prueba").split(";") if m.strip()],
           "url": g("servidor", "url", "https://tsumevault.duckdns.org").rstrip("/"),
           "clave": g("servidor", "clave") or os.environ.get("TSUMEVAULT_TOKEN", "").strip()}
    try:
        cfg["a_la_vez"] = max(1, min(64, int(g("ejecucion", "a_la_vez", "16"))))
    except ValueError:
        raise Fallo("a_la_vez tiene que ser un número (mejorar_analisis.ini)")
    for k, f in [("exe", cfg["exe"]), ("modelo", cfg["modelo"])] + [("modelos_prueba", m) for m in cfg["otros"]]:
        if not f:
            raise Fallo(f"Falta «{k}» en {INI}" + (f"\nEs {MODELO}\ny se descarga de {MODELO_URL}" if k == "modelo" else ""))
        if not os.path.isfile(f):
            raise Fallo(f"No existe el fichero de «{k}»: {f}\n(está en {INI})")
    return cfg


# ── Servidor ──
def pedir(cfg, ruta, body=None):
    h = {"Content-Type": "application/json", "User-Agent": "mejorar_analisis"}
    if cfg["clave"]:
        h["X-Auth-Token"] = cfg["clave"]
    req = urllib.request.Request(cfg["url"] + ruta, None if body is None else json.dumps(body).encode(), h)
    try:
        with urllib.request.urlopen(req, timeout=40) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        if e.code in (401, 403):
            raise Fallo("El servidor pide la clave: ponla en «clave», en mejorar_analisis.ini")
        raise Fallo(f"El servidor ha respondido {e.code} a {ruta}")
    except (OSError, ValueError) as e:
        raise Fallo(f"No hay conexión con {cfg['url']}: {e}")


def elegir_partida(cfg, pid=None):
    """La partida pedida o, si no, la más reciente de Fox que se pueda analizar y tenga 80 jugadas o más."""
    todas = [g for g in pedir(cfg, "/sync/my_games/pull")["my_games"] if not g.get("deleted")]
    for g in sorted(todas, key=lambda g: g.get("played_at") or "", reverse=True):
        if pid and g["id"] != pid:
            continue
        try:
            pos = ai_engines.AiService._position(ai_engines.sgf_to_position(g["sgf"]))
        except (ValueError, ai_engines.AiError):
            continue
        if pid or len(pos["moves"]) >= 80:
            return g, pos
    raise Fallo(f"No encuentro la partida {pid}" if pid else "No hay ninguna partida de Fox de 80 jugadas o más")


def grafica_servidor(cfg, pos):
    """Ventaja de blancas que ya calculó el servidor (None donde falte). No le hace calcular nada."""
    b = {"rules": pos["rules"], "komi": float(pos["komi"]), "handicap_stones": pos["handicap_stones"],
         "moves": [list(m) for m in pos["moves"]], "from": 0, "to": len(pos["moves"]), "cached_only": True}
    try:
        return pedir(cfg, "/ai/graph", b)["white_leads"]
    except Fallo:
        return [None] * (len(pos["moves"]) + 1)


# ── KataGo (motor de análisis: muchas posiciones a la vez) ──
class KataGo:
    def __init__(self, exe, modelo, a_la_vez):
        self.tmp = tempfile.mkdtemp(prefix="mejorar_")
        cfg, self.log = os.path.join(self.tmp, "analisis.cfg"), os.path.join(self.tmp, "katago.log")
        with open(cfg, "w", encoding="ascii") as f:
            f.write("logToStderr = true\nreportAnalysisWinratesAs = WHITE\nmaxVisits = 500\nwideRootNoise = 0.0\n"
                    f"numAnalysisThreads = {a_la_vez}\nnumSearchThreadsPerAnalysisThread = 1\nnnMaxBatchSize = {a_la_vez}\n"
                    "nnCacheSizePowerOfTwo = 20\nnnMutexPoolSizePowerOfTwo = 16\nnnRandomize = true\n")
        self.err = open(self.log, "wb")
        self.p = subprocess.Popen([exe, "analysis", "-model", modelo, "-config", cfg], cwd=os.path.dirname(os.path.abspath(exe)),
                                  stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=self.err)
        self.n = 0

    def cierra(self):
        if self.p.poll() is None:
            self.p.kill()
        self.p.wait()
        self.err.close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def registro(self):
        self.err.flush()
        with open(self.log, encoding="utf-8", errors="replace") as f:
            return f.read()

    def backend(self):
        ls = [x.split(": ", 1)[-1].strip() for x in self.registro().splitlines()]
        return " · ".join(dict.fromkeys(x for x in ls if x.startswith("KataGo v") or "backend" in x.lower() and x.startswith("Using")
                                        or x.startswith("Found OpenCL Device") and "score" in x))[:300]

    def analiza(self, pos, turnos, visitas, avance=None):
        """{turno: {'lead': ventaja de blancas, 'visitas', 'mejor'}}. turno i = antes de la jugada i+1."""
        self.n += 1
        q = {"id": f"q{self.n}", "rules": pos["rules"], "komi": float(pos["komi"]), "boardXSize": 19, "boardYSize": 19,
             "initialStones": [["B", v] for v in pos["handicap_stones"]], "initialPlayer": "W" if pos["handicap_stones"] else "B",
             "moves": [list(m) for m in pos["moves"]], "analyzeTurns": list(turnos), "maxVisits": visitas}
        out = {}
        try:
            self.p.stdin.write((json.dumps(q) + "\n").encode())
            self.p.stdin.flush()
        except OSError:
            pass   # ha muerto: lo explica la lectura
        while len(out) < len(turnos):
            ln = self.p.stdout.readline()
            if not ln:
                raise Fallo("KataGo se ha cerrado. Lo último que ha dicho:\n" + "\n".join(self.registro().splitlines()[-12:]))
            try:
                r = json.loads(ln)
            except ValueError:
                continue
            if "error" in r:
                raise Fallo(f"KataGo no acepta la partida: {r['error']}")
            if r.get("id") != q["id"] or "rootInfo" not in r:
                continue
            best = min(r["moveInfos"], key=lambda m: m["order"])["move"] if r["moveInfos"] else "pass"
            out[r["turnNumber"]] = {"lead": r["rootInfo"]["scoreLead"], "visitas": r["rootInfo"]["visits"], "mejor": best}
            if avance:
                avance(len(out), len(turnos))
        return out


# ── Comparación ──
def mis_errores(pos, leads, mio):
    """{nº de jugada: pérdida} de mis errores de 6 puntos o más, con la regla del servidor."""
    return {n: p for n, p in ai_engines.graph_mistakes(pos, leads) if pos["moves"][n - 1][0] == mio}


def compara(pos, leads, ref, mio):
    """Diferencia con la referencia: media en puntos por posición, posiciones que fallan 3 o más y mis errores."""
    d = [abs(leads[i] - ref[i]) for i in ref if leads.get(i) is not None]
    e, er = mis_errores(pos, leads, mio), mis_errores(pos, ref, mio)
    return {"media": sum(d) / len(d), "malas": sum(x >= 3 for x in d), "errores": len(e), "ref": len(er),
            "falsos": len(set(e) - set(er)), "perdidos": len(set(er) - set(e))}


def dura(s):
    s = int(round(s))
    return f"{s} s" if s < 90 else f"{s // 60} min {s % 60:02d} s" if s < 3600 else f"{s // 3600} h {s % 3600 // 60:02d} min"


def barra(txt):
    def f(k, n):
        if sys.stdout.isatty() or k == n:
            print(f"\r  {txt}: {k}/{n} ", end="\n" if k == n else "", flush=True)
    return f


def prueba(cfg, rapida, pid=None):
    g, pos = elegir_partida(cfg, pid)
    n, mio = len(pos["moves"]), g["my_color"]
    print(f"Partida: {g['id']} · {str(g.get('played_at'))[:10]} · {n} jugadas")
    srv = {} if rapida else {i: v for i, v in enumerate(grafica_servidor(cfg, pos)) if v is not None}
    resumen = []
    for modelo in [cfg["modelo"]] + cfg["otros"]:
        nombre = os.path.basename(modelo)
        print(f"\n== {nombre}\n  Arrancando KataGo (la primera vez puede tardar varios minutos en ajustarse)…", flush=True)
        t0 = time.monotonic()
        k = KataGo(cfg["exe"], modelo, cfg["a_la_vez"])
        try:
            k.analiza(pos, [0], 2)
            print(f"  Listo en {dura(time.monotonic() - t0)}. {k.backend()}")
            turnos = sorted({round(n * j / 9) for j in range(1, 9)}) if rapida else list(range(n + 1))
            k.analiza(pos, [0, n], 50)   # calentar
            res = {}
            for v in ([VISITAS] if rapida else [VISITAS_MENOS, VISITAS, VISITAS_REF]):
                if not rapida:   # motor limpio en cada pasada: sin aprovechar lo ya calculado
                    k.cierra()
                    k = KataGo(cfg["exe"], modelo, cfg["a_la_vez"])
                    k.analiza(pos, [0], 2)
                t = time.monotonic()
                r = k.analiza(pos, turnos, v, barra(f"{v} visitas"))
                s = time.monotonic() - t
                res[v] = ({i: x["lead"] for i, x in r.items()}, s, sum(x["visitas"] for x in r.values()) / s)
            _, s, vs = res[VISITAS]
            tipo = s / len(turnos) * (PARTIDA_TIPO + 1)
            resumen.append(f"{nombre[:34]}: {vs:.0f} visitas/s · partida de {PARTIDA_TIPO} jugadas a {VISITAS} visitas: {dura(tipo)}")
            if not rapida:
                ref = res[VISITAS_REF][0]
                filas = [("servidor", srv)] if len(srv) == n + 1 else []
                filas += [(f"{v} visitas", res[v][0]) for v in res if v != VISITAS_REF]
                for txt, l in filas:
                    c = compara(pos, l, ref, mio)
                    resumen.append(f"    {txt:<12} se desvía {c['media']:.1f} puntos de media · {c['malas']} posiciones con 3 o más · "
                                   f"mis errores: {c['errores']} (reales {c['ref']}, {c['falsos']} falsos, {c['perdidos']} sin ver)")
                if not filas[0][0] == "servidor":
                    resumen.append("    (el servidor todavía no tiene la gráfica entera de esta partida)")
        finally:
            k.cierra()
    print("\n===== RESULTADO (copia desde aquí) =====")
    print(f"{n} jugadas · {cfg['a_la_vez']} a la vez" + ("" if rapida else f" · «reales» = las de {VISITAS_REF} visitas"))
    print("\n".join(resumen))


def main():
    for s in (sys.stdout, sys.stderr):
        s.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description="Analiza mis partidas con el KataGo de este PC")
    ap.add_argument("--rapida", action="store_true", help="solo velocidad, con 8 posiciones")
    ap.add_argument("--prueba", action="store_true", help="velocidad y calidad con una partida entera")
    ap.add_argument("--partida", help="id de la partida (fox:…); por defecto, la última larga")
    a = ap.parse_args()
    if not os.path.isfile(INI):
        crear_ini()
        return 0
    if not (a.rapida or a.prueba):
        print("De momento solo está la prueba: usa --rapida o --prueba")
        return 0
    try:
        prueba(leer_ini(), a.rapida, a.partida)
        return 0
    except Fallo as e:
        print(f"\n⚠ {e}")
        return 1
    except KeyboardInterrupt:
        print("\nCancelado")
        return 1


if __name__ == "__main__":
    sys.exit(main())
