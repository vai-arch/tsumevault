"""
ai_engines.py — Motores de Go para jugar contra la IA en TsumeVault (IA1).

Tres piezas:
  - GtpEngine: proceso GTP genérico (lanzar, enviar comando, leer respuesta,
    cerrar). No sabe nada de ningún motor concreto.
  - Drivers: lo específico de cada motor. KataGoDriver (código propio) y
    GtpDriver: motores GTP sencillos (GNU Go, Fuego, Pachi...) declarados en
    ai_engines.json, sin tocar código (ver load_gtp_drivers).
  - AiService: valida las peticiones de /ai/*, elige motor por el prefijo del
    nivel ("katago:rank_15k"), reconstruye la posición en cada petición y
    cierra los motores tras un rato sin uso.

El recuento lo hace SIEMPRE KataGo, sea cual sea el rival.

Configuración por variables de entorno (si falta algo, /ai/* responde 503 y el
resto del servidor funciona igual):
    KATAGO_BIN          ejecutable (un .py se lanza con el Python actual: tests)
    KATAGO_CFG          config GTP (en el VPS: /opt/katago-models/tv_human.cfg)
    KATAGO_MODEL        modelo principal (g170e-b15c192...)
    KATAGO_HUMAN_MODEL  modelo humano (b18c384nbt-humanv0...)
    KATAGO_IDLE_S       segundos sin uso antes de cerrar el proceso (900)
    KATAGO_LOG          fichero para el stderr del motor (opcional)
    AI_ENGINES_JSON     motores rivales extra (por defecto ai_engines.json junto a
                        este fichero; si no existe, solo KataGo)
"""

import collections
import hashlib
import json
import logging
import os
import queue
import re
import shutil
import subprocess
import sys
import threading
import time

log = logging.getLogger("tsumevault.ai")

VERTEX_RE = re.compile(r"^[A-HJ-T](1[0-9]|[1-9])$")
MAX_MOVES = 1000

START_TIMEOUT_S = 90.0     # carga de modelos
CMD_TIMEOUT_S = 15.0       # comandos de preparación (play, komi...)
GENMOVE_TIMEOUT_S = 60.0
SCORE_TIMEOUT_S = 60.0
LOCK_WAIT_S = 120.0        # espera máxima si otra petición está usando el motor


class AiError(Exception):
    """Error con código HTTP (400 petición inválida, 502 motor caído,
    503 no disponible/ocupado, 504 timeout)."""

    def __init__(self, code, msg):
        super().__init__(msg)
        self.code = code


# ── Proceso GTP genérico ─────────────────────────────────────────────────────


class GtpEngine:
    def __init__(self, name, argv, log_path=None):
        self.name = name
        self.argv = argv
        self.log_path = log_path
        self.proc = None
        self.lines = None
        self.lock = threading.Lock()   # una conversación GTP a la vez
        self.last_used = 0.0
        self._log_fh = None

    def running(self):
        return self.proc is not None and self.proc.poll() is None

    def _start(self):
        if self.log_path:
            try:
                if os.path.getsize(self.log_path) > 5 * 1024 * 1024:
                    os.remove(self.log_path)   # rotación mínima
            except OSError:
                pass
            self._log_fh = open(self.log_path, "ab")
        # stderr NUNCA a un pipe sin leer: si se llena, el motor se bloquea
        err = self._log_fh if self._log_fh else subprocess.DEVNULL
        log.info("[ai] arrancando motor %s", self.name)
        self.proc = subprocess.Popen(
            self.argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=err,
            text=True, encoding="utf-8", errors="replace", bufsize=1,
        )
        self.lines = queue.Queue()
        threading.Thread(target=self._reader, args=(self.proc, self.lines), daemon=True).start()
        # Primer comando: espera a que el motor termine de cargar los modelos
        self._send("protocol_version", START_TIMEOUT_S)

    @staticmethod
    def _reader(proc, q):
        try:
            for line in proc.stdout:
                q.put(line.rstrip("\r\n"))
        finally:
            q.put(None)   # EOF: el proceso ha muerto

    def _send(self, cmd, timeout):
        if "\n" in cmd or "\r" in cmd:
            raise AiError(400, "invalid command")   # nunca debería pasar: se valida antes
        try:
            self.proc.stdin.write(cmd + "\n")
            self.proc.stdin.flush()
        except (OSError, ValueError):
            self.close()
            raise AiError(502, "engine not running")
        deadline = time.monotonic() + timeout
        out = []
        while True:
            left = deadline - time.monotonic()
            try:
                if left <= 0:
                    raise queue.Empty
                line = self.lines.get(timeout=left)
            except queue.Empty:
                log.warning("[ai] timeout en %r: se mata el motor", cmd.split(" ")[0])
                self.close()
                raise AiError(504, "engine timeout")
            if line is None:
                log.warning("[ai] el motor %s se cerró durante %r", self.name, cmd.split(" ")[0])
                self.close()
                raise AiError(502, "engine died")
            if not out and line == "":
                continue           # líneas en blanco sueltas antes de la respuesta
            if line == "":
                break              # fin de la respuesta GTP
            out.append(line)
        head = out[0]
        ok = head.startswith("=")
        if not ok and not head.startswith("?"):
            self.close()
            raise AiError(502, "bad gtp response")
        text = "\n".join([head[1:].strip()] + out[1:]).strip()
        return ok, text

    def command(self, cmd, timeout=CMD_TIMEOUT_S):
        """Envía un comando; arranca el motor si hace falta. Devuelve (ok, texto).
        Debe llamarse con self.lock tomado."""
        if not self.running():
            self.close()
            self._start()
        self.last_used = time.monotonic()
        try:
            return self._send(cmd, timeout)
        finally:
            self.last_used = time.monotonic()

    def must(self, cmd, timeout=CMD_TIMEOUT_S):
        ok, text = self.command(cmd, timeout)
        if not ok:
            raise AiError(502, f"engine rejected {cmd.split(' ')[0]}: {text}")
        return text

    def close(self):
        p, self.proc = self.proc, None
        if p is not None:
            try:
                if p.poll() is None:
                    try:
                        p.stdin.write("quit\n")
                        p.stdin.flush()
                    except (OSError, ValueError):
                        pass
                    try:
                        p.wait(timeout=3)
                    except subprocess.TimeoutExpired:
                        p.kill()
                        p.wait(timeout=3)
            except Exception:
                log.exception("[ai] error cerrando %s", self.name)
            log.info("[ai] motor %s cerrado", self.name)
        if self._log_fh:
            try:
                self._log_fh.close()
            except OSError:
                pass
            self._log_fh = None


# ── Drivers ──────────────────────────────────────────────────────────────────


def gtp_genmove(eng, color):
    """genmove estándar: 'pass' | 'resign' | vértice en mayúsculas (Q16)."""
    mv = eng.must(f"genmove {color}", GENMOVE_TIMEOUT_S).strip()
    low = mv.lower()
    if low in ("pass", "resign"):
        return low
    mv = mv.upper()
    if not VERTEX_RE.match(mv):
        raise AiError(502, "bad move from engine")
    return mv


def _rank_idx(level):
    """'rank_20k' -> 0 … 'rank_1k' -> 19, 'rank_1d' -> 20 … 'rank_9d' -> 28; None si no es un rango."""
    m = re.match(r"^rank_(\d+)([kd])$", level or "")
    if not m:
        return None
    n = int(m.group(1))
    if m.group(2) == "k":
        return 20 - n if 1 <= n <= 20 else None
    return 19 + n if 1 <= n <= 9 else None


def _rank_txt(i):
    return f"{20 - i}k" if i < 20 else f"{i - 19}d"


def handicap_profile(level, handicap):
    """Perfil del modelo humano para una partida con handicap (WORKPLAN_IA, 14-nov).

    handicap con signo desde el jugador: +N recibe (el jugador, negras, es N rangos más
    débil que la IA), -N da (la IA, negras, es N rangos más débil que el jugador).
    Devuelve 'rank_{negras}_{blancas}': imita a esos dos rangos jugando entre sí y
    sabiéndolo (entrenado con partidas reales con handicap). En igualadas, o si el
    rango implícito se sale de la escala 20k..9d, devuelve el perfil normal.
    """
    i = _rank_idx(level)
    if i is None or not handicap:
        return level
    b, w = (i - handicap, i) if handicap > 0 else (i, i - handicap)
    if b < 0 or w > 28:
        return level
    return f"rank_{_rank_txt(b)}_{_rank_txt(w)}"


def _rank_levels():
    return [f"rank_{k}k" for k in range(20, 0, -1)] + [f"rank_{d}d" for d in range(1, 10)]


class KataGoDriver:
    name = "katago"
    model_human = "humanv0"
    model_max = "b15c192"

    # Valores de gtp_human5k_example.cfg (niveles humanos) y gtp_example.cfg ("Máximo").
    # Se fijan TODOS antes de cada genmove: nunca se hereda lo de la petición anterior.
    HUMAN_PARAMS = (("humanSLChosenMoveProp", "1"), ("maxVisits", "2"),
                    ("chosenMoveTemperatureEarly", "0.85"), ("chosenMoveTemperature", "0.70"))
    MAX_PARAMS = (("humanSLChosenMoveProp", "0"), ("maxVisits", "50"),
                  ("chosenMoveTemperatureEarly", "0.5"), ("chosenMoveTemperature", "0.10"))

    def __init__(self, env):
        self.bin = env.get("KATAGO_BIN", "").strip()
        self.cfg = env.get("KATAGO_CFG", "").strip()
        self.model = env.get("KATAGO_MODEL", "").strip()
        self.human = env.get("KATAGO_HUMAN_MODEL", "").strip()

    def unavailable_reason(self):
        for var, path in (("KATAGO_BIN", self.bin), ("KATAGO_CFG", self.cfg),
                          ("KATAGO_MODEL", self.model), ("KATAGO_HUMAN_MODEL", self.human)):
            if not path:
                return f"{var} not set"
            if not os.path.isfile(path):
                return f"{var} not found"
        return None

    def argv(self):
        base = [sys.executable, self.bin] if self.bin.endswith(".py") else [self.bin]
        return base + ["gtp", "-config", self.cfg, "-model", self.model, "-human-model", self.human]

    def levels(self):
        return _rank_levels() + ["max"]

    def model_for(self, level):
        return self.model_max if level == "max" else self.model_human

    def labels(self):
        return {}   # las etiquetas de KataGo (15k, Máximo) las pone la app

    def strengths(self):
        return {}   # los niveles de KataGo ya son su fuerza

    def set_position(self, eng, pos):
        eng.must("boardsize 19")
        eng.must("clear_board")
        eng.must(f"kata-set-rules {pos['rules']}")
        eng.must(f"komi {pos['komi']}")   # después de las reglas: cambiarlas toca el komi (IA0)
        if pos["handicap_stones"]:
            eng.must("set_free_handicap " + " ".join(pos["handicap_stones"]))
        for i, (color, vertex) in enumerate(pos["moves"]):
            ok, text = eng.command(f"play {color} {vertex}")
            if not ok:
                raise AiError(400, f"illegal move {i}: {color} {vertex}")

    def set_level(self, eng, level, handicap=0):
        if level == "max":
            params = self.MAX_PARAMS
        else:
            params = (("humanSLProfile", handicap_profile(level, handicap)),) + self.HUMAN_PARAMS
        for k, v in params:
            eng.must(f"kata-set-param {k} {v}")

    def genmove(self, eng, color):
        return gtp_genmove(eng, color)

    def score_final(self, eng):
        # Recuento preciso (decide piedras muertas) con la búsqueda del modelo principal
        self.set_level(eng, "max")
        res = eng.must("final_score", SCORE_TIMEOUT_S).strip()
        dead = eng.must("final_status_list dead", SCORE_TIMEOUT_S).split()
        dead = [v.upper() for v in dead if VERTEX_RE.match(v.upper())]
        return {"result": res, "score_white": _parse_result(res), "dead": dead}

    def score_estimate(self, eng):
        # Una sola evaluación de la red: instantánea (para abandonos)
        text = eng.must("kata-raw-nn 0", SCORE_TIMEOUT_S)
        m = re.search(r"whiteLead\s+(-?\d+(?:\.\d+)?)", text)
        if not m:
            raise AiError(502, "no whiteLead in raw-nn")
        lead = round(float(m.group(1)), 1)
        return {"result": _format_result(lead), "score_white": lead, "dead": [],
                "ownership": _parse_ownership(text)}


# ── Motores GTP sencillos por configuración (ai_engines.json) ───────────────────
#
# Rivales extra (GNU Go, Fuego, Pachi...): un solo nivel cada uno; solo eligen las
# jugadas. Recuento, estimación y análisis siguen siendo de KataGo. Formato:
#   {"engines": [{"name": "gnugo", "level": "10", "label": "GNU Go 10",
#                 "argv": ["/usr/games/gnugo", "--mode", "gtp", "--level", "10"],
#                 "rules_cmd": "go_rules {rules}",      <- opcional
#                 "strength": "~7k"}]}                   <- opcional
# rules_cmd: comando GTP para fijar las reglas ({rules} = japanese|chinese); sin él,
# el motor juega con sus reglas por defecto. strength: fuerza aproximada en la escala
# del KataGo humano (máx. 20 caracteres); la app la enseña en un tooltip. Las claves que empiezan por "_" se
# ignoran (sirven de comentario). Un argv[0] relativo se busca junto al json o en el
# PATH; un .py se lanza con el Python actual (motor falso de los tests).

_GTP_NAME_RE = re.compile(r"^[a-z0-9]+$")
_GTP_LEVEL_RE = re.compile(r"^[a-z0-9_]+$")
_GTP_KEYS = {"name", "level", "label", "argv", "rules_cmd", "strength"}


class GtpDriver:
    def __init__(self, name, level, label, argv, rules_cmd=None, base_dir="", strength=None):
        self.name = name
        self.level = level
        self.label = label
        self.strength = strength
        self.rules_cmd = rules_cmd
        exe = argv[0]
        if not os.path.isabs(exe) and os.path.isfile(os.path.join(base_dir, exe)):
            exe = os.path.join(base_dir, exe)
        self.exe = exe
        self.args = list(argv[1:])

    def unavailable_reason(self):
        if os.path.isfile(self.exe) or (not os.path.dirname(self.exe) and shutil.which(self.exe)):
            return None
        return "executable not found"

    def argv(self):
        base = [sys.executable, self.exe] if self.exe.endswith(".py") else [self.exe]
        return base + self.args

    def levels(self):
        return [self.level]

    def labels(self):
        return {f"{self.name}:{self.level}": self.label}

    def strengths(self):
        return {f"{self.name}:{self.level}": self.strength} if self.strength else {}

    def model_for(self, _level):
        return self.name

    def set_position(self, eng, pos):
        eng.must("boardsize 19")
        eng.must("clear_board")
        if self.rules_cmd:
            eng.must(self.rules_cmd.replace("{rules}", pos["rules"]))
        eng.must(f"komi {pos['komi']}")
        if pos["handicap_stones"]:
            eng.must("set_free_handicap " + " ".join(pos["handicap_stones"]))
        for i, (color, vertex) in enumerate(pos["moves"]):
            ok, _text = eng.command(f"play {color} {vertex}")
            if not ok:
                raise AiError(400, f"illegal move {i}: {color} {vertex}")

    def set_level(self, eng, level, handicap=0):
        pass   # un solo nivel, fijado en los argumentos; el handicap con signo es solo para KataGo

    def genmove(self, eng, color):
        return gtp_genmove(eng, color)


def load_gtp_drivers(path):
    """Lee ai_engines.json. Sin fichero: []. JSON roto o entrada no válida: aviso en
    el log y se ignora (el fichero entero o esa entrada); KataGo sigue igual."""
    if not path or not os.path.isfile(path):
        return []
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError) as e:
        log.warning("[ai] %s no se puede leer: %s", path, e)
        return []
    items = data.get("engines") if isinstance(data, dict) else None
    if not isinstance(items, list):
        log.warning("[ai] %s: falta la lista 'engines'", path)
        return []
    out, seen = [], {"katago"}
    for n, it in enumerate(items):
        err = None
        if not isinstance(it, dict):
            err = "no es un objeto"
        else:
            it = {k: v for k, v in it.items() if not k.startswith("_")}
            name, level, label = it.get("name"), it.get("level"), it.get("label")
            argv, rules_cmd, strength = it.get("argv"), it.get("rules_cmd"), it.get("strength")
            if set(it) - _GTP_KEYS:
                err = "claves desconocidas: " + ", ".join(sorted(set(it) - _GTP_KEYS))
            elif not isinstance(name, str) or not _GTP_NAME_RE.match(name):
                err = "name no válido"
            elif name in seen:
                err = f"name repetido o reservado: {name}"
            elif not isinstance(level, str) or not _GTP_LEVEL_RE.match(level):
                err = "level no válido"
            elif not isinstance(label, str) or not label.strip() or len(label) > 40:
                err = "label no válido"
            elif (not isinstance(argv, list) or not argv
                  or any(not isinstance(a, str) or not a for a in argv)):
                err = "argv no válido"
            elif rules_cmd is not None and (not isinstance(rules_cmd, str) or "{rules}" not in rules_cmd):
                err = "rules_cmd debe contener {rules}"
            elif strength is not None and (not isinstance(strength, str) or not strength.strip() or len(strength) > 20):
                err = "strength no válido"
        if err:
            log.warning("[ai] %s: motor %d ignorado (%s)", path, n, err)
            continue
        seen.add(name)
        out.append(GtpDriver(name, level, label.strip(), argv, rules_cmd, os.path.dirname(os.path.abspath(path)),
                             strength.strip() if strength is not None else None))
    return out


# ── AN1: análisis de partidas (gráfica de ventaja y mejores jugadas) ────────────

AN_GRAPH_MAX_MOVES = 600
AN_VISITS_DEFAULT = 100        # ~6 s en el VPS con el modelo principal
AN_PLAYED_VISITS = 30          # evaluación de la jugada realmente hecha (~2 s)
AN_MAX_CANDIDATES = 5
AN_PV_MAX = 12
_AN_KEYS_NUM = ("visits", "winrate", "scoreLead", "prior", "order")


def _parse_search_analyze(text):
    """Salida de kata-search_analyze: varias líneas 'info move …' (una por intervalo)
    y una final 'play X'. Se usa la ÚLTIMA línea 'info' (la de más visitas).
    Devuelve (candidatas, root): candidatas ordenadas por 'order', con scoreLead y
    winrate desde el punto de vista del jugador al que le toca; root igual o None."""
    lines = [ln.lstrip("= ").strip() for ln in text.splitlines()]
    info = [ln for ln in lines if ln.startswith("info ")]
    if not info:
        raise AiError(502, "no analysis from engine")
    line = info[-1]
    root = None
    if "rootInfo" in line:
        line, root_txt = line.split("rootInfo", 1)
        toks = root_txt.split()
        root = {}
        for k, v in zip(toks[0::2], toks[1::2]):
            if k in ("visits", "winrate", "scoreLead"):
                try:
                    root[k] = float(v)
                except ValueError:
                    pass
    cands = []
    for seg in line.split("info ")[1:]:
        toks = seg.split()
        c, i = {}, 0
        while i < len(toks):
            k = toks[i]
            if k == "pv":
                j = i + 1
                pv = []
                while j < len(toks) and (toks[j] == "pass" or VERTEX_RE.match(toks[j])):
                    pv.append(toks[j]); j += 1
                c["pv"] = pv[:AN_PV_MAX]
                i = j
                continue
            if i + 1 < len(toks):
                v = toks[i + 1]
                if k == "move":
                    c["move"] = v
                elif k in _AN_KEYS_NUM:
                    try:
                        c[k] = float(v)
                    except ValueError:
                        pass
            i += 2
        if c.get("move") and (c["move"] == "pass" or VERTEX_RE.match(c["move"])) and "scoreLead" in c:
            cands.append({"move": c["move"], "visits": int(c.get("visits", 0)),
                          "winrate": round(c.get("winrate", 0.0), 3),
                          "scoreLead": round(c["scoreLead"], 1), "prior": round(c.get("prior", 0.0), 3),
                          "order": int(c.get("order", len(cands))), "pv": c.get("pv", [])})
    if not cands:
        raise AiError(502, "no analysis from engine")
    cands.sort(key=lambda x: x["order"])
    if root:
        root = {"visits": int(root.get("visits", 0)), "winrate": round(root.get("winrate", 0.0), 3),
                "scoreLead": round(root.get("scoreLead", cands[0]["scoreLead"]), 1)}
    return cands[:AN_MAX_CANDIDATES], root


def _parse_ownership(text):
    """Bloque 'whiteOwnership' de kata-raw-nn: 361 valores en -1..1 (+1 = de blancas),
    fila a fila desde arriba (fila 19) y de A a T, el mismo orden que x + 19*y en WGo.
    Devuelve None si no viene completo (el recuento sigue valiendo sin mapa)."""
    toks = text.split()
    try:
        i = toks.index("whiteOwnership")
    except ValueError:
        return None
    vals = []
    for t in toks[i + 1:i + 1 + 361]:
        try:
            v = float(t)
        except ValueError:
            return None
        vals.append(round(max(-1.0, min(1.0, v)), 2) if v == v else 0.0)
    return vals if len(vals) == 361 else None


def _parse_result(res):
    r = res.strip().upper()
    if r in ("0", "JIGO", "DRAW"):
        return 0.0
    m = re.match(r"^([BW])\+(\d+(?:\.\d+)?)$", r)
    if not m:
        raise AiError(502, "bad final_score")
    v = float(m.group(2))
    return v if m.group(1) == "W" else -v


def _format_result(score_white):
    if score_white == 0:
        return "0"
    return ("W+" if score_white > 0 else "B+") + f"{abs(score_white):g}"


def _raw_lead(eng):
    text = eng.must("kata-raw-nn 0", SCORE_TIMEOUT_S)
    m = re.search(r"whiteLead\s+(-?\d+(?:\.\d+)?)", text)
    if not m:
        raise AiError(502, "no whiteLead in raw-nn")
    return round(float(m.group(1)), 1)


def katago_graph(driver, eng, pos):
    """AN1: ventaja de blancas (evaluación instantánea) en cada posición de la partida:
    antes de la primera jugada y tras cada una (len = jugadas + 1)."""
    base = dict(pos, moves=[])
    driver.set_position(eng, base)
    leads = [_raw_lead(eng)]
    for i, (color, vertex) in enumerate(pos["moves"]):
        ok, _ = eng.command(f"play {color} {vertex}")
        if not ok:
            raise AiError(400, f"illegal move {i}: {color} {vertex}")
        leads.append(_raw_lead(eng))
    return leads


def katago_lead_after(eng, to_play, vertex):
    """Ventaja para to_play tras jugar vertex en la posición ya puesta en el motor (búsqueda corta del rival)."""
    ok, _ = eng.command(f"play {to_play} {vertex}")
    if not ok:
        raise AiError(400, f"illegal played move: {vertex}")
    eng.must(f"kata-set-param maxVisits {AN_PLAYED_VISITS}")
    opp = "W" if to_play == "B" else "B"
    _, r2 = _parse_search_analyze(eng.must(f"kata-search_analyze {opp} 20 rootInfo true maxmoves 1", GENMOVE_TIMEOUT_S))
    if not r2:
        raise AiError(502, "no rootInfo from engine")
    return round(-r2["scoreLead"], 1)


def katago_analyze(driver, eng, pos, to_play, visits, played):
    """AN1: mejores jugadas para quien juega (búsqueda con el modelo principal) y,
    si se indica, cuánto vale la jugada realmente hecha (búsqueda corta tras jugarla).
    Puntuaciones desde el punto de vista de to_play."""
    driver.set_position(eng, pos)
    for k, v in (("humanSLChosenMoveProp", "0"), ("maxVisits", str(visits))):
        eng.must(f"kata-set-param {k} {v}")
    text = eng.must(f"kata-search_analyze {to_play} 20 rootInfo true maxmoves {AN_MAX_CANDIDATES}", GENMOVE_TIMEOUT_S)
    cands, root = _parse_search_analyze(text)
    out = {"to_play": to_play, "candidates": cands, "root": root, "played": None}
    if played:
        known = next((c for c in cands if c["move"] == played and c["visits"] >= AN_PLAYED_VISITS), None)
        if known:
            lead = known["scoreLead"]
        else:
            lead = katago_lead_after(eng, to_play, played)
        out["played"] = {"move": played, "scoreLead": lead, "loss": round(cands[0]["scoreLead"] - lead, 1)}
    return out


# ── AN3: caché de análisis y gráfica precisa por tramos ──────────────────────────

AN_CACHE_VERSION = 1           # súbelo si cambia cómo se calcula algo: invalida la caché
AN_GRAPH_VISITS = 16           # búsqueda corta por posición de la gráfica (~1 s en el VPS)
AN_GRAPH_CHUNK_MAX = 40        # posiciones por petición: el motor no queda bloqueado minutos


def cache_key(model, kind, pos, moves, params):
    """Clave genérica de la caché: versión, modelo, tipo de resultado, posición y parámetros.
    'kind' + 'params' son lo que permitirá añadir análisis nuevos (p. ej. por nivel del
    modelo humano: kind='human_move', params={'profile': 'rank_15k'}) sin tocar la tabla.
    Las piedras de handicap van ordenadas: el SGF las trae en su orden (D4, Q16…) y la app
    las recorre por columnas; la posición es la misma y la clave también debe serlo."""
    blob = json.dumps({"v": AN_CACHE_VERSION, "model": model, "kind": kind, "rules": pos["rules"],
                       "komi": pos["komi"], "hc": sorted(pos["handicap_stones"]), "moves": moves, "params": params},
                      sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def _to_play_at(pos, i):
    """Quién juega en la posición i (antes de la jugada i): el color de esa jugada si existe;
    si no, el contrario de la última; al inicio, blancas con piedras de handicap."""
    mv = pos["moves"]
    if i < len(mv):
        return mv[i][0]
    if mv:
        return "W" if mv[-1][0] == "B" else "B"
    return "W" if pos["handicap_stones"] else "B"


def katago_graph_search(driver, eng, pos, frm, to, cached, store):
    """AN3: ventaja de blancas en las posiciones frm..to con una búsqueda corta en cada una
    (estable en posiciones tácticas, a diferencia de la evaluación instantánea). Las que ya
    están en 'cached' (índice -> valor) no se recalculan; 'store(i, valor)' guarda las nuevas."""
    driver.set_position(eng, dict(pos, moves=pos["moves"][:frm]))
    for k, v in (("humanSLChosenMoveProp", "0"), ("maxVisits", str(AN_GRAPH_VISITS))):
        eng.must(f"kata-set-param {k} {v}")
    out = []
    for i in range(frm, to + 1):
        if i in cached:
            val = cached[i]
        else:
            tp = _to_play_at(pos, i)
            _, root = _parse_search_analyze(eng.must(f"kata-search_analyze {tp} 50 rootInfo true maxmoves 1", GENMOVE_TIMEOUT_S))
            if not root:
                raise AiError(502, "no rootInfo from engine")
            val = round(root["scoreLead"] if tp == "W" else -root["scoreLead"], 1)
            store(i, val)
        out.append(val)
        if i < to:
            color, vertex = pos["moves"][i]
            ok, _ = eng.command(f"play {color} {vertex}")
            if not ok:
                raise AiError(400, f"illegal move {i}: {color} {vertex}")
    return out


# ── AN4: lectura de SGF (partidas de la app: 19×19, sin variantes) ─────────────

_SGF_COLS = "ABCDEFGHJKLMNOPQRST"


def _sgf_nodes(sgf):
    """Nodos de la línea principal: [{PROP: [valores]}]. Respeta los corchetes escapados dentro de valores
    y se detiene en la primera variante o en el final del árbol."""
    nodes, i, n = [], sgf.find(";"), len(sgf)
    if i < 0:
        raise ValueError("SGF sin nodos")
    cur, key = None, ""
    while i < n:
        ch = sgf[i]
        if ch == ";":
            cur, key = {}, ""
            nodes.append(cur)
        elif ch in "()":
            if nodes:
                break
        elif ch == "[":
            j, val = i + 1, []
            while j < n and sgf[j] != "]":
                if sgf[j] == "\\" and j + 1 < n:
                    j += 1
                val.append(sgf[j]); j += 1
            k = "".join(c for c in key if c.isupper())
            if cur is not None and k:
                cur.setdefault(k, []).append("".join(val).strip())
            i = j
            if not (i + 1 < n and sgf[i + 1] == "["):
                key = ""
        elif ch.isalpha():
            key += ch
        i += 1
    return nodes


def _sgf_vertex(v):
    if not v or v == "tt":
        return "pass"
    x, y = ord(v[0]) - 97, ord(v[1]) - 97
    if not (0 <= x < 19 and 0 <= y < 19):
        raise ValueError(f"coordenada fuera del tablero: {v}")
    return f"{_SGF_COLS[x]}{19 - y}"


def sgf_to_position(sgf):
    """Posición en el formato de /ai/* a partir de un SGF de 19×19 con, como mucho,
    piedras iniciales negras (handicap). ValueError si no se puede analizar."""
    nodes = _sgf_nodes(sgf or "")
    if not nodes:
        raise ValueError("SGF vacío")
    root = nodes[0]
    if root.get("SZ", ["19"])[0] not in ("19", "19:19"):
        raise ValueError("solo 19×19")
    if root.get("AW"):
        raise ValueError("piedras blancas iniciales")
    hc = [_sgf_vertex(v) for v in root.get("AB", [])]
    if len(hc) == 1 or len(hc) > 9:
        raise ValueError("posición inicial no soportada")
    try:
        komi = float(root.get("KM", [""])[0])
    except ValueError:
        komi = 0.5 if hc else 6.5
    komi = max(-50.0, min(50.0, round(komi * 2) / 2))
    ru = root.get("RU", [""])[0].lower()
    rules = "chinese" if any(w in ru for w in ("chin", "aga", "nz", "tromp")) else "japanese"
    moves = []
    for nd in nodes[1:]:
        for c in ("B", "W"):
            if c in nd:
                moves.append([c, _sgf_vertex(nd[c][0])])
    return {"rules": rules, "komi": komi, "handicap_stones": hc, "moves": moves}


# ── AN4: análisis automático en segundo plano ─────────────────────────────────

AN_BG_STEP = 2      # posiciones por turno de motor: lo interactivo espera como mucho ~2 s
AN_PRE_MISTAKE = 5.95   # AN5: tras la gráfica, se analizan las jugadas que pierden >= 6 puntos (umbral de KaTrain, como la app)
AN_PRE_MAX = 200        # AN5: tope de seguridad; en la práctica se preparan todos los errores del jugador


def graph_mistakes(pos, leads):
    """AN5: jugadas que pierden puntos según la gráfica (ventaja de blancas por posición),
    igual que anMistakes en la app. Devuelve [(i, pérdida)] con i = nº de jugada (1..n)."""
    out = []
    for i in range(1, len(pos["moves"]) + 1):
        a, b = leads.get(i - 1), leads.get(i)
        if a is None or b is None:
            continue
        s = -1 if pos["moves"][i - 1][0] == "B" else 1
        loss = s * a - s * b
        if loss >= AN_PRE_MISTAKE:
            out.append((i, loss))
    return out


# ── RP: repaso de los errores más caros (WORKPLAN_PARTIDAS.md, sección 8) ──────
REVIEW_MAX = 3          # errores por partida
REVIEW_OK_LOSS = 2.0    # acierto: perder como mucho estos puntos respecto a la mejor jugada


def pick_review_mistakes(errs, analyses, mine):
    """Elige los errores del repaso. errs = [nº de jugada] de mis errores según la gráfica; analyses =
    {nº: resultado de katago_analyze con la jugada hecha}. El coste es el del análisis a fondo, así que
    un pico falso de la gráfica (menos de 6 puntos al mirarlo bien) no entra. Errores seguidos con la
    misma jugada sugerida (no vi el mismo punto) cuentan como uno: el más caro. Devuelve los
    REVIEW_MAX más caros (a igual coste, el primero de la partida) en el orden de la partida."""
    chains, last = [], None
    for n in sorted(errs):
        a = analyses[n]
        best = a["candidates"][0]["move"]
        m = {"n": n, "color": mine, "played": a["played"]["move"], "loss": a["played"]["loss"], "candidates": a["candidates"]}
        if last and last == (n - 2, best) and best != "pass":
            chains[-1].append(m)
        else:
            chains.append([m])
        last = (n, best)
    top = [max(c, key=lambda m: (m["loss"], -m["n"])) for c in chains]
    top = sorted((m for m in top if m["loss"] >= AN_PRE_MISTAKE), key=lambda m: (-m["loss"], m["n"]))[:REVIEW_MAX]
    return sorted(top, key=lambda m: m["n"])


# ── PC: análisis hecho en mi PC (WORKPLAN_PARTIDAS.md, sección 9) ─────────────────
# El mismo modelo y las mismas visitas en todos los PC. El servidor rechaza lo que no coincida.
PC_MODEL = "kata1-b18c384nbt-s9996604416-d4316597426"
PC_VISITS = 500
PC_MAX_CANDIDATES = 10


def pc_position_ok(pos):
    """¿Se puede mandar al PC? El motor de análisis supone que los turnos se alternan."""
    mv = pos["moves"]
    return 0 < len(mv) <= AN_GRAPH_MAX_MOVES and all(a[0] != b[0] for a, b in zip(mv, mv[1:]))


def pc_game_key(pos):
    """Identifica la partida analizada: si el SGF guardado cambia, el análisis deja de valer."""
    return cache_key("", "pc_game", pos, [list(m) for m in pos["moves"]], {})


def _num(v, lo, hi):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and lo <= v <= hi


def pc_turns_ok(turns, n):
    """Formato de un análisis: n+1 posiciones {"l": ventaja de blancas, "c": [[jugada, visitas, % de victoria,
    ventaja, prior, "secuencia"], …]}, las candidatas desde el punto de vista de quien juega."""
    if not isinstance(turns, list) or len(turns) != n + 1:
        return False
    for t in turns:
        if not isinstance(t, dict) or set(t) != {"l", "c"} or not _num(t["l"], -1000, 1000):
            return False
        if not isinstance(t["c"], list) or not 1 <= len(t["c"]) <= PC_MAX_CANDIDATES:
            return False
        for c in t["c"]:
            if not (isinstance(c, list) and len(c) == 6 and isinstance(c[0], str) and _num(c[1], 0, 10**7) and _num(c[2], 0, 1)
                    and _num(c[3], -1000, 1000) and _num(c[4], 0, 1) and isinstance(c[5], str)):
                return False
            if any(v != "pass" and not VERTEX_RE.match(v) for v in [c[0]] + c[5].split()) or len(c[5].split()) > AN_PV_MAX:
                return False
    return True


class PcAnalysis:
    """Análisis del PC de una partida, con las mismas respuestas que da el del servidor."""

    def __init__(self, pos, turns):
        self.pos, self.turns = pos, turns

    def covers(self, pos):
        """¿Es pos esta partida, entera o hasta una jugada?"""
        k = len(pos["moves"])
        return (pos["rules"], pos["komi"], sorted(pos["handicap_stones"])) == (self.pos["rules"], self.pos["komi"], sorted(self.pos["handicap_stones"])) \
            and k <= len(self.pos["moves"]) and [tuple(m) for m in pos["moves"]] == [tuple(m) for m in self.pos["moves"][:k]]

    def leads(self):
        return [round(t["l"], 1) for t in self.turns]

    def candidates(self, i):
        return [{"move": m, "visits": int(v), "winrate": round(w, 3), "scoreLead": round(s, 1), "prior": round(p, 3), "order": k, "pv": pv.split()}
                for k, (m, v, w, s, p, pv) in enumerate(self.turns[i]["c"])]

    def analyze(self, i, to_play, played):
        """Como katago_analyze en la posición i. None si se pregunta por otra jugada o por otro turno."""
        if to_play != _to_play_at(self.pos, i):
            return None
        if played and (i >= len(self.pos["moves"]) or self.pos["moves"][i][1] != played):
            return None
        cands, sg = self.candidates(i), 1 if to_play == "W" else -1
        out = {"to_play": to_play, "candidates": cands[:AN_MAX_CANDIDATES], "played": None,
               "root": {"visits": PC_VISITS, "winrate": cands[0]["winrate"], "scoreLead": round(sg * self.turns[i]["l"], 1)}}
        if played:   # la posición siguiente también está analizada a fondo: su ventaja es la de la jugada hecha
            lead = cands[0]["scoreLead"] if played == cands[0]["move"] else round(sg * self.turns[i + 1]["l"], 1)
            out["played"] = {"move": played, "scoreLead": lead, "loss": round(cands[0]["scoreLead"] - lead, 1)}
        return out


# ── ES: estadísticas por partida (WORKPLAN_PARTIDAS.md, sección 10) ──────────────
METRICS_VERSION = 3                 # súbelo si cambia algún cálculo: el servidor los rehace al arrancar
METRICS_PHASES = (61, 151)          # medio juego desde la 61 y final desde la 151, como docs/REFERENCIA_NIVELES.md
METRICS_CAP = 30                    # tope por jugada en las medias de pérdida, también como allí (la Accuracy va sin tope, como KaTrain)
METRICS_BLUNDER = 12                # error grave, como en la app


def game_metrics(pc, mine):
    """Números de mis jugadas (mine = 'B'|'W') a partir del análisis del PC: {'n': jugadas mías, 'acc': Accuracy,
    'all': puntos perdidos por jugada en toda la partida, 'loss': [apertura, medio juego, final] (None sin jugadas), 'cnt': jugadas mías en
    cada fase, 'bl': despistes graves, 'rep': jugadas mías con uno de ellos delante}. Un despiste = errores (>= 6 puntos) en
    jugadas mías seguidas con la misma sugerencia de KataGo, como los puntos huecos de la gráfica; es grave si alguno
    pierde METRICS_BLUNDER o más. Las medias de pérdida y la Accuracy sí cuentan cada repetición. La Accuracy es la de KaTrain 1.21 (core/ai.py, game_report)."""
    moves, sg = pc.pos["moves"], 1 if mine == "W" else -1
    phase, num, den = ([], [], []), 0.0, 0.0
    chains, last = [], None   # chains: [peor pérdida, jugadas] de cada despiste; last = (posición, sugerencia) del último error
    for i, (color, _v) in enumerate(moves):
        if color != mine:
            continue
        root = sg * pc.turns[i]["l"]
        loss = max(0.0, root - sg * pc.turns[i + 1]["l"])
        phase[sum(i + 1 >= p for p in METRICS_PHASES)].append(min(METRICS_CAP, loss))
        if loss >= AN_PRE_MISTAKE:
            best = pc.turns[i]["c"][0][0]
            if last == (i - 2, best) and best != "pass":
                chains[-1] = [max(chains[-1][0], loss), chains[-1][1] + 1]
            else:
                chains.append([loss, 1])
            last = (i, best)
        prior = sum(c[4] for c in pc.turns[i]["c"])
        hard = min(1.0, sum(max(root - c[3], 0) * c[4] for c in pc.turns[i]["c"]) / (prior or 1e-6))   # lo que se arriesga en la posición
        w = max(0.05, min(1.0, max(hard, loss / 4)))
        num, den = num + loss * w, den + w
    n = sum(map(len, phase))
    if not n:
        return None
    grave = [k for x, k in chains if round(x, 1) >= METRICS_BLUNDER]
    return {"n": n, "acc": round(100 * 0.75 ** (num / den), 1), "all": round(sum(map(sum, phase)) / n, 3), "loss": [round(sum(p) / len(p), 3) if p else None for p in phase],
            "cnt": [len(p) for p in phase], "bl": len(grave), "rep": sum(grave)}


class GraphWorker:
    """Cola de partidas cuya gráfica precisa se calcula en segundo plano, guardando cada
    posición en la caché (la misma que usa /ai/graph). Cede el motor a las peticiones
    interactivas (jugadas, 🔍, tramos pedidos por la app). Un fallo solo descarta la partida."""

    def __init__(self, service, enabled):
        self.svc = service
        self.enabled = enabled
        self.q = collections.deque()
        self.ids = set()
        self.cv = threading.Condition()
        self.cur = None
        self._cur_job = None
        self.thread = None
        self.stopped = False
        self.done_day = (time.strftime("%Y-%m-%d"), 0)
        self.last_error = None

    def enqueue(self, pos, label, front=False, mine=None):
        """mine = color del jugador ('B'/'W'): tras la gráfica solo se preparan sus errores.
        None (partidas de colecciones) = los de los dos colores."""
        if not self.enabled:
            return False
        mine = mine if mine in ("B", "W") else None
        jid = cache_key(self.svc._model_id(), "graph_job", pos, pos["moves"], {"visits": AN_GRAPH_VISITS})
        with self.cv:
            if jid in self.ids or (self.cur and self.cur["id"] == jid):
                for job in list(self.q) + ([self._cur_job] if self.cur and self._cur_job else []):
                    if job["id"] == jid and mine and not job.get("mine"):
                        job["mine"] = mine
                if front and jid in self.ids:   # pedida por el usuario: pasa delante
                    for job in list(self.q):
                        if job["id"] == jid:
                            self.q.remove(job); self.q.appendleft(job)
                return True
            job = {"id": jid, "pos": pos, "label": str(label or "")[:80], "mine": mine}
            (self.q.appendleft if front else self.q.append)(job)
            self.ids.add(jid)
            if self.thread is None or not self.thread.is_alive():
                self.thread = threading.Thread(target=self._loop, name="graph-worker", daemon=True)
                self.thread.start()
            self.cv.notify()
        return True

    def stop(self):
        with self.cv:
            self.stopped = True
            self.cv.notify()

    def status(self):
        with self.cv:
            cur = dict(self.cur, pos=None) if self.cur else None
            day, cnt = self.done_day
            return {"enabled": self.enabled, "queue": len(self.q),
                    "current": {"label": cur["label"], "done": cur["done"], "total": cur["total"]} if cur else None,
                    "done_today": cnt if day == time.strftime("%Y-%m-%d") else 0,
                    "last_error": self.last_error}

    def _loop(self):
        while True:
            with self.cv:
                while not self.q and not self.stopped:
                    self.cv.wait()
                if self.stopped:
                    return
                job = self.q.popleft()
                self.ids.discard(job["id"])
                self.cur = dict(job, done=0, total=len(job["pos"]["moves"]) + 1, phase="grafica")   # PA6: fase visible
                self._cur_job = job   # la partida en curso (para fijar "mine" si se vuelve a pedir)
            try:
                self._process(job)
                with self.cv:
                    day, cnt = self.done_day
                    today = time.strftime("%Y-%m-%d")
                    self.done_day = (today, (cnt if day == today else 0) + 1)
            except Exception as e:  # noqa: BLE001 — el trabajador nunca debe morir
                log.warning("[ai] análisis automático de %r falló: %s", job["label"], e)
                with self.cv:
                    self.last_error = {"msg": f"{job['label']}: {e}"[:200], "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
            finally:
                with self.cv:
                    self.cur = None

    def _process(self, job):
        svc, pos = self.svc, job["pos"]
        n = len(pos["moves"])
        params = {"visits": AN_GRAPH_VISITS}
        model = svc._model_id()
        keys = [cache_key(model, "pos_eval", pos, pos["moves"][:i], params) for i in range(n + 1)]
        hit = svc.cache.get_many(keys) if svc.cache else {}
        have = {i: hit[k]["white_lead"] for i, k in enumerate(keys) if k in hit}
        with self.cv:
            self.cur["done"] = len(have)
        d = svc.drivers["katago"]
        while len(have) < n + 1:
            if self.stopped:
                return
            svc._check_available("katago")
            frm = next(i for i in range(n + 1) if i not in have)
            to = min(n, frm + AN_BG_STEP - 1)

            def store(i, val):
                have[i] = val
                if svc.cache:
                    svc.cache.put(keys[i], "pos_eval", params, {"white_lead": val})

            svc._yield_to_interactive()
            svc._run("katago", lambda eng: katago_graph_search(d, eng, pos, frm, to, dict(have), store), interactive=False)
            with self.cv:
                self.cur["done"] = len(have)
        finished, mine = self._precompute_mistakes(job, have)
        if finished and svc.cache and not self.stopped:
            # PA6: marca de "partida analizada" (gráfica y errores listos) para /ai/analysis_status
            svc.cache.put(self.done_key(pos, mine), "graph_done", {"visits": AN_GRAPH_VISITS, "mine": mine},
                          {"at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())})

    def done_key(self, pos, mine):
        """PA6: clave de la marca de partida analizada. mine=None = errores de los dos colores."""
        return cache_key(self.svc._model_id(), "graph_done", pos, pos["moves"], {"visits": AN_GRAPH_VISITS, "mine": mine})

    def job_state(self, pos):
        """PA6: estado de la partida en el trabajador: {'state': 'running', phase, done, total},
        {'state': 'queued'} o None si no está en cola ni en curso."""
        jid = cache_key(self.svc._model_id(), "graph_job", pos, pos["moves"], {"visits": AN_GRAPH_VISITS})
        with self.cv:
            if self.cur and self.cur["id"] == jid:
                return {"state": "running", "phase": self.cur.get("phase", "grafica"),
                        "done": self.cur["done"], "total": self.cur["total"]}
            if jid in self.ids:
                return {"state": "queued"}
        return None

    def _precompute_mistakes(self, job, leads):
        """AN5: deja en la caché el análisis de cada error (los mismos parámetros que usa 🔍
        en la app: posición anterior, quien jugó, la jugada hecha, visitas por defecto), para
        que al pulsar 🔍 sobre un error la respuesta sea instantánea."""
        svc, pos = self.svc, job["pos"]
        mine = job.get("mine")
        if not svc.cache:
            return False, mine
        errs = [e for e in graph_mistakes(pos, leads) if not mine or pos["moves"][e[0] - 1][0] == mine]
        errs = sorted(errs, key=lambda x: -x[1])[:AN_PRE_MAX]   # los mayores primero
        if not errs:
            return True, mine
        d, model = svc.drivers["katago"], svc._model_id()
        with self.cv:
            self.cur.update(label=job["label"] + " · errores", done=0, total=len(errs), phase="errores")
        for k, (i, _loss) in enumerate(errs):
            if self.stopped:
                return False, mine
            color, vertex = pos["moves"][i - 1]
            before = dict(pos, moves=pos["moves"][:i - 1])
            params = {"visits": AN_VISITS_DEFAULT, "to_play": color, "played": vertex}
            key = cache_key(model, "analyze", before, before["moves"], params)
            if not svc.cache.get(key):
                svc._check_available("katago")
                svc._yield_to_interactive()
                res = svc._run("katago", lambda eng: katago_analyze(d, eng, before, color, AN_VISITS_DEFAULT, vertex), interactive=False)
                svc.cache.put(key, "analyze", params, res)
            with self.cv:
                self.cur["done"] = k + 1
        return True, mine


# ── Servicio ─────────────────────────────────────────────────────────────────


class AiService:
    def __init__(self, env=None, cache=None, pc=None):
        self.pc = pc         # función id -> PcAnalysis o None (la da el servidor)
        self.cache = cache   # AN3: objeto con get/get_many/put (lo da el servidor); None = sin caché
        self._waiting = 0                     # AN4: peticiones interactivas esperando al motor
        self._waiting_lock = threading.Lock()
        self._move_ms = collections.deque(maxlen=20)   # ST1: tiempos de las últimas jugadas
        env = os.environ if env is None else env
        try:
            self.idle_s = max(1.0, float(env.get("KATAGO_IDLE_S", "900")))
        except ValueError:
            self.idle_s = 900.0
        self.log_path = env.get("KATAGO_LOG", "").strip() or None
        self.drivers = {"katago": KataGoDriver(env)}
        cfg = env.get("AI_ENGINES_JSON", "").strip() or os.path.join(
            os.path.dirname(os.path.abspath(__file__)), "ai_engines.json")
        for d in load_gtp_drivers(cfg):
            self.drivers[d.name] = d
        self.engines = {}
        self._engines_lock = threading.Lock()
        self._watcher = None
        self._stop = threading.Event()
        env_bg = (env.get("KATAGO_BACKGROUND", "1") or "1").strip()
        self.worker = GraphWorker(self, enabled=env_bg != "0")   # AN4: KATAGO_BACKGROUND=0 lo apaga

    # ── estado ──
    def _available(self, name):
        d = self.drivers.get(name)
        return d is not None and d.unavailable_reason() is None

    def status(self, _qs=None):
        # Sin KataGo no hay recuento: entonces no se ofrece ningún rival.
        out = {"available": self._available("katago"), "engines": {}, "levels": [], "labels": {}, "strengths": {}}
        for name, d in self.drivers.items():
            reason = d.unavailable_reason()
            eng = self.engines.get(name)
            out["engines"][name] = {"available": reason is None, "reason": reason,
                                    "running": bool(eng and eng.running())}
            if reason is None and out["available"]:
                out["levels"] += [f"{name}:{lv}" for lv in d.levels()]
                out["labels"].update(d.labels())
                out["strengths"].update(d.strengths())
        return out

    # ── motores ──
    def _engine(self, name):
        with self._engines_lock:
            eng = self.engines.get(name)
            if eng is None:
                d = self.drivers[name]
                eng = GtpEngine(name, d.argv(), self.log_path)
                self.engines[name] = eng
            if self._watcher is None:
                self._watcher = threading.Thread(target=self._watch, daemon=True)
                self._watcher.start()
            return eng

    def _watch(self):
        interval = min(30.0, max(0.5, self.idle_s / 4))
        while not self._stop.wait(interval):
            now = time.monotonic()
            for eng in list(self.engines.values()):
                if eng.running() and now - eng.last_used > self.idle_s and eng.lock.acquire(blocking=False):
                    try:
                        if eng.running() and time.monotonic() - eng.last_used > self.idle_s:
                            log.info("[ai] %s sin uso %.0f s: se cierra", eng.name, self.idle_s)
                            eng.close()
                    finally:
                        eng.lock.release()

    def _run(self, name, fn, interactive=True):
        eng = self._engine(name)
        if interactive:
            with self._waiting_lock:
                self._waiting += 1
        try:
            got = eng.lock.acquire(timeout=LOCK_WAIT_S)
        finally:
            if interactive:
                with self._waiting_lock:
                    self._waiting -= 1
        if not got:
            raise AiError(503, "engine busy")
        try:
            return fn(eng)
        finally:
            eng.lock.release()

    def _yield_to_interactive(self):
        """AN4: el trabajador espera mientras haya peticiones interactivas en cola."""
        while True:
            with self._waiting_lock:
                if self._waiting == 0:
                    return
            time.sleep(0.05)

    def shutdown(self):
        self._stop.set()
        self.worker.stop()
        for eng in list(self.engines.values()):
            if eng.lock.acquire(timeout=5):
                try:
                    eng.close()
                finally:
                    eng.lock.release()

    # ── validación ──
    @staticmethod
    def _position(body):
        if not isinstance(body, dict):
            raise AiError(400, "invalid body")
        rules = body.get("rules")
        if rules not in ("japanese", "chinese"):
            raise AiError(400, "rules must be japanese|chinese")
        komi = body.get("komi")
        if isinstance(komi, bool) or not isinstance(komi, (int, float)) or not -50 <= komi <= 50 or (komi * 2) % 1:
            raise AiError(400, "invalid komi")
        hs = body.get("handicap_stones", [])
        if not isinstance(hs, list) or len(hs) == 1 or len(hs) > 9:
            raise AiError(400, "handicap_stones must have 0 or 2..9 vertices")
        if any(not isinstance(v, str) or not VERTEX_RE.match(v) for v in hs) or len(set(hs)) != len(hs):
            raise AiError(400, "invalid handicap vertex")
        moves = body.get("moves", [])
        if not isinstance(moves, list) or len(moves) > MAX_MOVES:
            raise AiError(400, "invalid moves")
        norm = []
        for m in moves:
            if (not isinstance(m, list) or len(m) != 2 or m[0] not in ("B", "W")
                    or not isinstance(m[1], str) or not (m[1] == "pass" or VERTEX_RE.match(m[1]))):
                raise AiError(400, "invalid move")
            norm.append((m[0], m[1]))
        k = float(komi)
        return {"rules": rules, "komi": f"{k:g}", "handicap_stones": list(hs), "moves": norm}

    def _check_available(self, name):
        if not self._available(name):
            raise AiError(503, "ai engine not available")

    # ── endpoints ──
    def move(self, body):
        pos = self._position(body)
        level = body.get("level")
        if not isinstance(level, str) or ":" not in level:
            raise AiError(400, "invalid level")
        name, lv = level.split(":", 1)
        d = self.drivers.get(name)
        if d is None or lv not in d.levels():
            raise AiError(400, "invalid level")
        hc = body.get("handicap", 0)   # opcional: clientes antiguos no lo mandan -> perfil normal
        if isinstance(hc, bool) or not isinstance(hc, int) or not -9 <= hc <= 9:
            raise AiError(400, "handicap must be an integer in -9..9")
        to_play = body.get("to_play")
        if to_play not in ("B", "W"):
            raise AiError(400, "to_play must be B|W")
        self._check_available(name)
        self._check_available("katago")   # el recuento de la partida será de KataGo

        def go(eng):
            t0 = time.monotonic()
            d.set_position(eng, pos)
            d.set_level(eng, lv, hc)
            mv = d.genmove(eng, to_play)
            ms = int((time.monotonic() - t0) * 1000)
            self._move_ms.append(ms)
            return {"move": mv, "level": level, "model": d.model_for(lv), "ms": ms}
        return self._run(name, go)

    def _model_id(self):
        d = self.drivers["katago"]
        return os.path.basename(d.model)

    def _pc_for(self, body, pos):
        """Análisis del PC de la partida que la app dice estar viendo ("game"), si es la de esa posición."""
        gid = body.get("game")
        a = self.pc(gid) if self.pc and isinstance(gid, str) and gid else None
        return a if a and a.covers(pos) else None

    def graph(self, body):
        pos = self._position(body)
        if len(pos["moves"]) > AN_GRAPH_MAX_MOVES:
            raise AiError(400, "too many moves for a graph")
        if "from" in body or "to" in body:
            return self._graph_chunk(body, pos)
        self._check_available("katago")
        d = self.drivers["katago"]

        def go(eng):
            t0 = time.monotonic()
            leads = katago_graph(d, eng, pos)
            return {"white_leads": leads, "ms": int((time.monotonic() - t0) * 1000)}
        return self._run("katago", go)

    def _graph_chunk(self, body, pos):
        """AN3: tramo frm..to de la gráfica precisa, con caché por posición.
        AN4: con cached_only=true no calcula nada: devuelve lo guardado (null donde falte)."""
        n = len(pos["moves"])
        frm, to = body.get("from"), body.get("to")
        for v in (frm, to):
            if isinstance(v, bool) or not isinstance(v, int):
                raise AiError(400, "from/to must be integers")
        cached_only = body.get("cached_only") is True
        span_max = n + 1 if cached_only else AN_GRAPH_CHUNK_MAX
        if not (0 <= frm <= to <= n) or to - frm + 1 > span_max:
            raise AiError(400, f"invalid range (0 <= from <= to <= {n}, at most {AN_GRAPH_CHUNK_MAX} positions)")
        pc = self._pc_for(body, pos)
        if pc:
            return {"from": frm, "to": to, "white_leads": pc.leads()[frm:to + 1], "cached": to - frm + 1, "complete": True, "pc": True, "ms": 0}
        model = self._model_id() if "katago" in self.drivers else ""
        params = {"visits": AN_GRAPH_VISITS}
        keys = {i: cache_key(model, "pos_eval", pos, pos["moves"][:i], params) for i in range(frm, to + 1)}
        hit = self.cache.get_many(list(keys.values())) if self.cache else {}
        cached = {i: hit[k]["white_lead"] for i, k in keys.items() if k in hit}
        if cached_only:
            return {"from": frm, "to": to, "white_leads": [cached.get(i) for i in range(frm, to + 1)],
                    "cached": len(cached), "complete": len(cached) == len(keys), "ms": 0}
        if len(cached) == len(keys):
            return {"from": frm, "to": to, "white_leads": [cached[i] for i in range(frm, to + 1)], "cached": len(cached), "ms": 0}
        self._check_available("katago")
        d = self.drivers["katago"]

        def store(i, val):
            if self.cache:
                self.cache.put(keys[i], "pos_eval", params, {"white_lead": val})

        def go(eng):
            t0 = time.monotonic()
            leads = katago_graph_search(d, eng, pos, frm, to, cached, store)
            return {"from": frm, "to": to, "white_leads": leads, "cached": len(cached), "ms": int((time.monotonic() - t0) * 1000)}
        return self._run("katago", go)

    def graph_job(self, body):
        """AN4: encola el cálculo de la gráfica de una partida en el servidor (sigue aunque la
        app se cierre). Con el trabajador apagado devuelve enabled=false y la app calcula por tramos."""
        pos = self._position(body)
        if len(pos["moves"]) > AN_GRAPH_MAX_MOVES:
            raise AiError(400, "too many moves for a graph")
        if not self.worker.enabled:
            return {"enabled": False}
        self._check_available("katago")
        label = body.get("label") if isinstance(body.get("label"), str) else ""
        mine = body.get("mine") if body.get("mine") in ("B", "W") else None
        self.worker.enqueue(pos, label, front=True, mine=mine)
        return {"enabled": True, "queued": True}

    def enqueue_sgf(self, sgf, label, mine=None):
        """AN4: encola una partida guardada (ai_games). Nunca lanza: devuelve True/False."""
        try:
            if not self.worker.enabled or self._available("katago") is False:
                return False
            pos = self._position(dict(sgf_to_position(sgf)))
            if len(pos["moves"]) > AN_GRAPH_MAX_MOVES:
                return False
            return self.worker.enqueue(pos, label, mine=mine)
        except Exception as e:  # noqa: BLE001
            log.warning("[ai] no se pudo encolar %r: %s", label, e)
            return False

    def count_position(self, sgf, komi):
        """CT1: la partida, en el formato de /ai/*. ValueError si el SGF no se puede leer."""
        try:
            return self._position(dict(sgf_to_position(sgf), komi=komi))
        except AiError as e:
            raise ValueError(str(e)) from None

    def _count_run(self, go):
        """En segundo plano, cediendo el motor. ValueError si la partida tiene la culpa; AiError si es el motor."""
        self._check_available("katago")
        self._yield_to_interactive()
        try:
            return self._run("katago", go, interactive=False)
        except AiError as e:
            if e.code == 400:   # jugada ilegal
                raise ValueError(str(e)) from None
            raise

    def count_look(self, pos, n):
        """CT3: evaluación instantánea tras n jugadas: (ventaja de blancas, de quién es cada punto: +1 blanco)."""
        d = self.drivers["katago"]

        def go(eng):
            d.set_position(eng, dict(pos, moves=pos["moves"][:n]))
            return d.score_estimate(eng)
        r = self._count_run(go)
        if not r["ownership"]:
            raise ValueError("sin mapa de territorio")
        return r["score_white"], r["ownership"]

    def count_search(self, pos, n):
        """CT3: ventaja de blancas tras n jugadas, con una búsqueda."""
        d, tp = self.drivers["katago"], _to_play_at(pos, n)
        r = self._count_run(lambda eng: katago_analyze(d, eng, dict(pos, moves=pos["moves"][:n]), tp, AN_VISITS_DEFAULT, None))
        return r["root"]["scoreLead"] * (1 if tp == "W" else -1)

    def final_ownership(self, sgf, komi):
        """CT1: posición final de una partida y de quién es cada punto según la red (+1 blanco)."""
        pos = self.count_position(sgf, komi)
        return pos, self.count_look(pos, len(pos["moves"]))[1]

    def server_status(self):
        """ST1: resumen para la sección 'Estado del servidor' de ⚙."""
        st = self.status()
        eng = st["engines"].get("katago", {})
        ms = list(self._move_ms)
        return {"available": st["available"], "engine_running": bool(eng.get("running")),
                "engine_reason": eng.get("reason"),
                "move_ms_avg": int(sum(ms) / len(ms)) if ms else None, "move_samples": len(ms),
                "worker": self.worker.status()}

    def analysis_status(self, games):
        """PA6: estado del análisis automático de partidas guardadas. games = [(uuid, sgf, my_color)].
        Devuelve {uuid: {'state': 'done'|'running'|'queued'|'none', ...}}. No toca el motor: solo la
        cola del trabajador y las marcas de la caché. Una partida que no se puede leer da 'none'."""
        out, want = {}, {}
        for uuid, sgf, mine in games:
            try:
                pos = self._position(dict(sgf_to_position(sgf)))
            except Exception:  # noqa: BLE001 — SGF que el análisis no admite
                out[uuid] = {"state": "none"}
                continue
            st = self.worker.job_state(pos)
            if st:
                out[uuid] = st
                continue
            mine = mine if mine in ("B", "W") else None
            # la marca de una partida analizada para los dos colores también vale para "solo los míos"
            want[uuid] = [self.worker.done_key(pos, mine)] + ([self.worker.done_key(pos, None)] if mine else [])
        hit = self.cache.get_many([k for ks in want.values() for k in ks]) if (self.cache and want) else {}
        for uuid, ks in want.items():
            out[uuid] = {"state": "done" if any(k in hit for k in ks) else "none"}
        return out

    def mistake_best(self, body):
        """Jugada sugerida por KataGo antes de cada error, leída SOLO de la caché (la que deja el
        análisis previo de errores o 🔍, mismos parámetros): nunca usa el motor. body: posición +
        mistakes = [nº de jugada, 1..n]. Devuelve {best: {"nº": "Q16"}} solo con las que estén."""
        pos = self._position(body)
        n, idx = len(pos["moves"]), body.get("mistakes")
        if not isinstance(idx, list) or len(idx) > AN_PRE_MAX or any(isinstance(i, bool) or not isinstance(i, int) or not 1 <= i <= n for i in idx):
            raise AiError(400, f"mistakes must be a list of at most {AN_PRE_MAX} move numbers in 1..{n}")
        pc = self._pc_for(body, pos)
        if pc:
            return {"best": {str(i): pc.candidates(i - 1)[0]["move"] for i in idx}}
        if not self.cache or not idx:
            return {"best": {}}
        model, keys = self._model_id(), {}
        for i in dict.fromkeys(idx):
            color, vertex = pos["moves"][i - 1]
            before = dict(pos, moves=pos["moves"][:i - 1])
            keys[i] = cache_key(model, "analyze", before, before["moves"], {"visits": AN_VISITS_DEFAULT, "to_play": color, "played": vertex})
        hit = self.cache.get_many(list(keys.values()))
        best = {}
        for i, k in keys.items():
            cs = (hit.get(k) or {}).get("candidates") or []
            if cs and cs[0].get("move"):
                best[str(i)] = cs[0]["move"]
        return {"best": best}

    # ── RP: repaso de errores ──
    def _review_pos(self, sgf):
        try:
            return self._position(dict(sgf_to_position(sgf)))
        except ValueError as e:
            raise AiError(400, f"partida no analizable: {e}")

    def _mistake_key(self, pos, n):
        """Posición antes de la jugada n y clave de su análisis (la que deja _precompute_mistakes)."""
        color, vertex = pos["moves"][n - 1]
        before = dict(pos, moves=pos["moves"][:n - 1])
        return before, cache_key(self._model_id(), "analyze", before, before["moves"], {"visits": AN_VISITS_DEFAULT, "to_play": color, "played": vertex})

    def review(self, sgf, mine, pc=None):
        """RP2: errores para repasar, leídos SOLO de la caché (nunca usa el motor). {'state': 'pending'}
        si la partida aún no está analizada; si no, {'state': 'ready', 'mistakes': [...], 'ok_loss'}."""
        pos = self._review_pos(sgf)
        n = len(pos["moves"])
        if pc:
            errs = [i for i, _loss in graph_mistakes(pos, dict(enumerate(pc.leads()))) if pos["moves"][i - 1][0] == mine]
            return {"state": "ready", "ok_loss": REVIEW_OK_LOSS, "pc": True,
                    "mistakes": pick_review_mistakes(errs, {i: pc.analyze(i - 1, mine, pos["moves"][i - 1][1]) for i in errs}, mine)}
        if not self.cache:
            return {"state": "pending"}
        keys = [cache_key(self._model_id(), "pos_eval", pos, pos["moves"][:i], {"visits": AN_GRAPH_VISITS}) for i in range(n + 1)]
        hit = self.cache.get_many(keys)
        if any(k not in hit for k in keys):
            return {"state": "pending"}
        errs = [i for i, _loss in graph_mistakes(pos, {i: hit[k]["white_lead"] for i, k in enumerate(keys)}) if pos["moves"][i - 1][0] == mine]
        akeys = {i: self._mistake_key(pos, i)[1] for i in errs}
        ahit = self.cache.get_many(list(akeys.values()))
        if any(k not in ahit for k in akeys.values()):
            return {"state": "pending"}
        return {"state": "ready", "ok_loss": REVIEW_OK_LOSS,
                "mistakes": pick_review_mistakes(errs, {i: ahit[k] for i, k in akeys.items()}, mine)}

    def review_move(self, sgf, mine, n, move, pc=None):
        """RP3: cuánto pierde jugar 'move' en lugar de mi jugada n. Al momento si KataGo ya la miró a fondo
        (AN_PLAYED_VISITS o más) o ya se preguntó; si no, búsqueda corta. {'move', 'loss', 'ok', 'cached'}."""
        pos = self._review_pos(sgf)
        if isinstance(n, bool) or not isinstance(n, int) or not 1 <= n <= len(pos["moves"]) or pos["moves"][n - 1][0] != mine:
            raise AiError(400, "n must be one of my moves")
        if not isinstance(move, str) or not (move == "pass" or VERTEX_RE.match(move)):
            raise AiError(400, "invalid move")
        before, akey = self._mistake_key(pos, n)
        a = pc.analyze(n - 1, mine, pos["moves"][n - 1][1]) if pc else self.cache.get(akey) if self.cache else None
        if not a:
            raise AiError(409, "la jugada aún no está analizada")
        best = a["candidates"][0]["scoreLead"]

        def answer(lead, cached):
            loss = max(0.0, round(best - lead, 1))   # una búsqueda corta puede salir algo mejor que "la mejor"
            return {"move": move, "loss": loss, "ok": loss <= REVIEW_OK_LOSS, "cached": cached}
        if move == a["played"]["move"]:
            return answer(a["played"]["scoreLead"], True)
        cands = pc.candidates(n - 1) if pc else a["candidates"]
        known = next((c for c in cands if c["move"] == move and (c["visits"] >= AN_PLAYED_VISITS or c is cands[0])), None)
        if known:
            return answer(known["scoreLead"], True)
        if pc:   # el PC no la miró: el servidor evalúa la mejor y esta con su modelo. Restar entre modelos distintos daría pérdidas falsas
            best = self._move_lead(before, mine, cands[0]["move"])[0]
        return answer(*self._move_lead(before, mine, move))

    def _move_lead(self, before, mine, move):
        """(ventaja para mine tras jugar move, ¿estaba guardada?), con el modelo del servidor."""
        params = {"visits": AN_PLAYED_VISITS, "to_play": mine, "move": move}
        key = cache_key(self._model_id(), "move_eval", before, before["moves"], params)
        hit = self.cache.get(key) if self.cache else None
        if hit:
            return hit["lead"], True
        self._check_available("katago")
        d = self.drivers["katago"]

        def go(eng):
            d.set_position(eng, before)
            eng.must("kata-set-param humanSLChosenMoveProp 0")
            lead = katago_lead_after(eng, mine, move)
            if self.cache:
                self.cache.put(key, "move_eval", params, {"lead": lead})
            return lead
        return self._run("katago", go), False

    def analyze(self, body):
        pos = self._position(body)
        to_play = body.get("to_play")
        if to_play not in ("B", "W"):
            raise AiError(400, "to_play must be B|W")
        visits = body.get("visits", AN_VISITS_DEFAULT)
        if isinstance(visits, bool) or not isinstance(visits, int) or not 10 <= visits <= 400:
            raise AiError(400, "visits must be an integer in 10..400")
        played = body.get("played")
        if played is not None and (not isinstance(played, str) or not (played == "pass" or VERTEX_RE.match(played))):
            raise AiError(400, "invalid played move")
        pc = self._pc_for(body, pos) if visits <= PC_VISITS else None
        res = pc.analyze(len(pos["moves"]), to_play, played) if pc else None
        if res:
            return dict(res, cached=True, pc=True, ms=0)
        params = {"visits": visits, "to_play": to_play, "played": played}
        key = cache_key(self._model_id(), "analyze", pos, pos["moves"], params) if "katago" in self.drivers else None
        if self.cache and key:
            hit = self.cache.get(key)
            if hit:
                return dict(hit, cached=True, ms=0)
        self._check_available("katago")
        d = self.drivers["katago"]

        def go(eng):
            t0 = time.monotonic()
            res = katago_analyze(d, eng, pos, to_play, visits, played)
            if self.cache and key:
                self.cache.put(key, "analyze", params, res)
            res = dict(res, cached=False, ms=int((time.monotonic() - t0) * 1000))
            return res
        return self._run("katago", go)

    def score(self, body):
        pos = self._position(body)
        mode = body.get("mode")
        if mode not in ("final", "estimate"):
            raise AiError(400, "mode must be final|estimate")
        self._check_available("katago")
        d = self.drivers["katago"]

        def go(eng):
            t0 = time.monotonic()
            d.set_position(eng, pos)
            res = d.score_final(eng) if mode == "final" else d.score_estimate(eng)
            res["mode"] = mode
            res["ms"] = int((time.monotonic() - t0) * 1000)
            return res
        return self._run("katago", go)
