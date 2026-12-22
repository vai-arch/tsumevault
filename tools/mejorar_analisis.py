#!/usr/bin/env python3
"""Analiza mis partidas con el KataGo de este PC (docs/WORKPLAN_PARTIDAS.md, sección 9).

    python tools/mejorar_analisis.py [--max N]                 analiza las partidas pendientes y las sube al servidor
    python tools/mejorar_analisis.py --auto                    igual, para la tarea diaria: deja el registro en mejorar_analisis.log
    python tools/mejorar_analisis.py --rapida [--partida ID]   prueba de velocidad: 8 posiciones (no guarda nada)
    python tools/mejorar_analisis.py --prueba [--partida ID]   velocidad y calidad con la partida entera (no guarda nada)

Antes de empezar pide al servidor que baje las partidas nuevas de Fox (lo mismo que el botón ⟳ de la app).
Va de la partida más reciente a la más antigua y sube cada una al terminarla: si se corta, sigue la próxima vez.
Configuración de cada PC en mejorar_analisis.ini (fuera de git). Solo usa la biblioteca estándar."""
import argparse
import configparser
import glob
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "server"))
import ai_engines  # noqa: E402 — la misma lectura de SGF que el servidor
sys.path.insert(0, os.path.join(ROOT, "tools"))
from informe import Informe  # noqa: E402

INI = os.path.join(ROOT, "mejorar_analisis.ini")
EJEMPLO = os.path.join(ROOT, "mejorar_analisis.ejemplo.ini")
MODELO = ai_engines.PC_MODEL + ".bin.gz"
MODELO_URL = "https://katagotraining.org/networks/kata1/"
VISITAS = ai_engines.PC_VISITS   # fijas, para que todos los PC den la misma calidad
VISITAS_MENOS = 100      # --prueba: ¿bastaría con menos?
VISITAS_REF = 2000       # referencia con la que se compara en --prueba
PARTIDA_TIPO = 130       # jugadas de una partida mía normal, para la estimación


REGISTRO = os.path.join(ROOT, "mejorar_analisis.log")
PUERTO_UNICO = 47321     # ocupado mientras se analiza: evita dos a la vez en el mismo PC


class Fallo(Exception):
    """Error con un mensaje para Victor; sin traza."""

    def __init__(self, msg, codigo=None):
        super().__init__(msg)
        self.codigo = codigo


class PartidaMala(Fallo):
    """KataGo no acepta esta partida: se salta y se sigue con las demás."""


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
    # de las que baja KaTrain: antes con tarjeta gráfica que solo procesador (eigen), y antes la más nueva; +bs = tableros grandes
    def orden(e):
        n = os.path.basename(e).lower()
        return "eigen" in n, "+bs" in n, [-int(x) for x in re.findall(r"\d+", n.split("-")[1] if "-" in n else "")], n
    exes += sorted(glob.glob(os.path.join(home, ".katrain", "katago*.exe")), key=orden)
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
        cfg["a_la_vez"] = max(1, min(64, int(g("ejecucion", "a_la_vez", "16") or 16)))
        cfg["max"] = max(0, int(g("ejecucion", "max_partidas", "0") or 0))
    except ValueError:
        raise Fallo("a_la_vez y max_partidas tienen que ser números (mejorar_analisis.ini)")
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
        try:
            msg = json.load(e).get("error", "")
        except (OSError, ValueError, AttributeError):
            msg = ""
        raise Fallo(f"El servidor ha respondido {e.code} a {ruta}" + (f": {msg}" if msg else ""), e.code)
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
                                  stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=self.err,
                                  creationflags=getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0))   # no estorba si usas el PC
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

    def motor(self):
        """Versión y tarjeta en corto, para guardarlo con el análisis: el servidor admite 64 caracteres."""
        t = self.backend()
        v, d = re.search(r"KataGo (v[\w.]+)", t), re.search(r"Found OpenCL Device \d+: ([^(·]+)", t)
        return " · ".join(x for x in ("KataGo " + v[1] if v else "KataGo", d[1].strip() if d else "") if x)[:64]

    def analiza(self, pos, turnos, visitas, avance=None):
        """{turno: {'lead': ventaja de blancas, 'visitas', 'datos': lo que se guarda (pc_turns_ok)}}. turno i = antes de la jugada i+1."""
        self.n += 1
        q = {"id": f"q{self.n}", "rules": pos["rules"], "komi": float(pos["komi"]), "boardXSize": 19, "boardYSize": 19,
             "initialStones": [["B", v] for v in pos["handicap_stones"]], "initialPlayer": ai_engines._to_play_at(pos, 0),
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
                raise PartidaMala(f"KataGo no acepta la partida: {r['error']}")
            if r.get("id") != q["id"] or "rootInfo" not in r:
                continue
            t = r["turnNumber"]
            out[t] = {"lead": r["rootInfo"]["scoreLead"], "visitas": r["rootInfo"]["visits"], "datos": empaqueta(r, ai_engines._to_play_at(pos, t))}
            if avance:
                avance(len(out), len(turnos))
        return out


def empaqueta(r, juega):
    """Una posición en el formato que guarda el servidor (ai_engines.pc_turns_ok). KataGo responde desde
    el lado de blancas; las candidatas se guardan desde el de quien juega."""
    b = juega == "B"
    c = [[m["move"], m["visits"], round(1 - m["winrate"] if b else m["winrate"], 4), round(-m["scoreLead"] if b else m["scoreLead"], 2),
          round(m["prior"], 4), " ".join(m.get("pv", [])[:ai_engines.AN_PV_MAX])]
         for m in sorted(r["moveInfos"], key=lambda m: m["order"])[:ai_engines.PC_MAX_CANDIDATES]]
    if not c:   # sin jugadas posibles
        ri = r["rootInfo"]
        c = [["pass", ri["visits"], round(1 - ri["winrate"] if b else ri["winrate"], 4), round(-ri["scoreLead"] if b else ri["scoreLead"], 2), 1.0, ""]]
    return {"l": round(r["rootInfo"]["scoreLead"], 2), "c": c}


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
            print("  Calculando. El primer número puede tardar varios minutos en salir…", flush=True)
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


def subir(cfg, g, turnos, motor):
    """Sube el análisis de una partida. Si se corta la conexión, lo reintenta un par de veces."""
    body = {"id": g["id"], "key": g["key"], "model": ai_engines.PC_MODEL, "visits": VISITAS, "engine": motor, "turns": turnos}
    for espera in (5, 30, None):
        try:
            return pedir(cfg, "/ai/pc/result", body)
        except Fallo as e:
            if espera is None or (e.codigo and e.codigo < 500):
                raise
            print(f"  {e}\n  Lo reintento en {espera} s…", flush=True)
            time.sleep(espera)


def bajar_fox(cfg):
    """Pide al servidor las partidas nuevas de Fox y espera a que acabe. Si falla, avisa: se analiza lo que ya haya."""
    print("Bajando las partidas nuevas de Fox…", flush=True)
    try:
        st = pedir(cfg, "/fox/import", {})["import"]   # si ya había una bajada en marcha, espera a esa
        while st["running"]:
            time.sleep(1)
            st = pedir(cfg, "/fox/import")
        n, mal = st["new"], st["error"]
    except Fallo as e:
        n, mal = 0, str(e)
    if n or not mal:
        print(f"  {n or 'ninguna'} nueva{'s' if n > 1 else ''}")
    if mal:
        print(f"  ⚠ Fox: {mal}\n  Sigo con las que ya están en el servidor.")


def mejorar(cfg, tope, inf):
    """Analiza las partidas pendientes y sube cada una al terminar. inf: el aviso al servidor de cómo ha ido (TC)."""
    candado = socket.socket()
    try:
        candado.bind(("127.0.0.1", PUERTO_UNICO))
    except OSError:
        inf.calla()
        raise Fallo("Ya hay otro análisis en marcha en este PC")
    k = None
    try:
        if os.path.basename(cfg["modelo"]) != MODELO:
            raise Fallo(f"El modelo tiene que ser {MODELO}\n(está en {INI})")
        bajar_fox(cfg)
        try:
            p = pedir(cfg, "/ai/pc/pending")
        except Fallo as e:
            if e.codigo == 404:
                raise Fallo("El servidor todavía no guarda estos análisis: hay que desplegarlo antes")
            raise
        if (p["model"], p["visits"]) != (ai_engines.PC_MODEL, VISITAS):
            raise Fallo("El servidor espera otro modelo u otras visitas: actualiza este repo con git pull")
        todas = p["games"]
        games = todas[:tope] if tope else todas
        if not games:
            print("No hay partidas pendientes.")
            inf.bien("sin partidas pendientes")
            return 0
        print(f"{len(todas)} partidas pendientes" + (f"; hoy, las {len(games)} más recientes" if len(games) < len(todas) else ""))
        if "eigen" in os.path.basename(cfg["exe"]).lower():
            print("⚠ Este KataGo solo usa el procesador (eigen): será muy lento. Con tarjeta gráfica, usa la versión opencl.")
        print("Arrancando KataGo…", flush=True)
        k = KataGo(cfg["exe"], cfg["modelo"], cfg["a_la_vez"])
        hechas, t0, malas = 0, time.monotonic(), []
        for i, g in enumerate(games, 1):
            n, t = len(g["pos"]["moves"]), time.monotonic()
            print(f"{i}/{len(games)} · {g['label']} · {n} jugadas", flush=True)
            try:
                r = k.analiza(g["pos"], list(range(n + 1)), VISITAS, barra("posiciones"))
                if i == 1 and k.backend():
                    print(f"  {k.backend()}")
                subir(cfg, g, [r[j]["datos"] for j in range(n + 1)], k.motor())
                hechas += 1
                print(f"  subida · {dura(time.monotonic() - t)}", flush=True)
            except PartidaMala as e:
                print(f"  ⚠ {e}\n  La salto.")
                malas.append(f"{g['label']}: {e}")
            except Fallo as e:
                if e.codigo not in (404, 409):   # borrada o cambiada mientras se analizaba: no vale, pero las demás sí
                    raise
                print(f"  ⚠ {e}\n  La salto.")
        print(f"Hecho: {hechas} de {len(games)} en {dura(time.monotonic() - t0)}." + (f" Quedan {len(todas) - len(games)} para otro día." if len(todas) > len(games) else ""))
        (inf.aviso if malas else inf.bien)(f"{hechas} partida{'s' if hechas != 1 else ''}" + (f", {len(malas)} sin analizar" if malas else ""), "\n".join(malas))
        return 0 if hechas == len(games) else 1
    finally:
        if k:
            k.cierra()
        candado.close()


class Copia:
    """Escribe en la ventana y en el registro."""

    def __init__(self, *fs):
        self.fs = fs

    def write(self, s):
        for f in self.fs:
            f.write(s)

    def flush(self):
        for f in self.fs:
            f.flush()

    def isatty(self):
        return False


def main():
    for s in (sys.stdout, sys.stderr):
        s.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description="Analiza mis partidas con el KataGo de este PC")
    ap.add_argument("--rapida", action="store_true", help="solo velocidad, con 8 posiciones")
    ap.add_argument("--prueba", action="store_true", help="velocidad y calidad con una partida entera")
    ap.add_argument("--partida", help="para las pruebas: id de la partida (fox:…); por defecto, la última larga")
    ap.add_argument("--max", type=int, help="como mucho, estas partidas (por defecto, max_partidas del .ini)")
    ap.add_argument("--auto", action="store_true", help="tarea diaria: copia la salida en mejorar_analisis.log")
    a = ap.parse_args()
    if a.auto:
        with open(REGISTRO, "w", encoding="utf-8") as f:
            fuera = sys.stdout
            sys.stdout = Copia(fuera, f)
            try:
                print(time.strftime("%Y-%m-%d %H:%M"))
                return lanza(a)
            finally:
                sys.stdout = fuera
    return lanza(a)


def lanza(a):
    if not os.path.isfile(INI):
        if a.auto:
            print(f"Falta {INI}: lanza mejorar_analisis.bat a mano una vez")
            with Informe("analisis", True) as inf:
                inf.mal("falta la configuración: lanza mejorar_analisis.bat a mano una vez")
            return 1
        crear_ini()
        return 0
    try:
        if not (a.rapida or a.prueba):
            try:
                cfg, mal = leer_ini(), None
            except Fallo as e:
                cfg, mal = {}, e
            with Informe("analisis", a.auto, cfg.get("url"), cfg.get("clave")) as inf:
                if mal:
                    raise mal
                return mejorar(cfg, cfg["max"] if a.max is None else a.max, inf)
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
