"""fox_api.py — FX1: rango de Fox (foxwq.com) y partidas que faltan para subir o bajar.
FP2/FP3 (WORKPLAN_PARTIDAS): además, bajada de las partidas propias.

Solo LECTURA de tres consultas públicas de la web de Fox (sin login ni cookies):
    perfil:   https://www.foxwq.com/user/userListJson?uid=N
    partidas: https://h5.foxwq.com/yehuDiamond/chessbook_local/YHWQFetchChessList?...  (100 por página, la más reciente primero)
    SGF:      https://h5.foxwq.com/yehuDiamond/chessbook_local/YHWQFetchChess?chessid=N

Ruta (GET, con el mismo token que el resto, sin DB_LOCK: no toca la BD):
    /fox/status?uid=N   → rango, secuencia en el rango actual y lo que falta (ver build_status)

Códigos de rango de Fox (grade del perfil = blackdan/whitedan de las partidas):
    0..17 = 18k..1k (18 − kyu) · 18..26 = 1d..9d (17 + dan) · 100..108 = 1p..9p (99 + p; P9 = 108)
Partidas de rango = gametype 1 (2 = amistosa; 5, 6, 19… otros modos). Comprobado con un jugador
profesional: sus últimas 20 de tipo 1, de la más antigua a la más reciente, son exactamente el
last_perf de su perfil.

Fox corta con «请求过于频繁» si se le pregunta seguido: caché de CACHE_TTL por uid, un mínimo
MIN_GAP entre llamadas y, si Fox falla, se devuelve lo último que se tenga marcado como stale.

Partidas (build_game): qué viene raro en el SGF de Fox y cómo se guarda. Comprobado con partidas
reales de vidikgo (tests/fox_sgf_fixtures.json), todas 19×19 y con reglas chinas:
    KM[375] = 3,75 zi → 7,5 puntos (sin corregir, el análisis lo recortaría a 50)
    KM[0] HA[1] = handicap 1: negras sin komi y sin piedras extra
    RE[B+38.75] = zi → 77,5 puntos; RE[B+R] = abandono
    DT y starttime van en hora de China: la fecha buena es gamestarttime (epoch)
Lo que no se reconoce se guarda igual, con analyze = 0 (se ve, pero no se analiza).
Este módulo no toca la BD: el servidor le pasa las funciones de guardar (Importer).
"""
import json
import logging
import os
import re
import threading
import time
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

log = logging.getLogger("tsumevault")

PROFILE_URL = os.environ.get("TSUMEVAULT_FOX_PROFILE_URL") or "https://www.foxwq.com/user/userListJson"
GAMES_URL = os.environ.get("TSUMEVAULT_FOX_GAMES_URL") or "https://h5.foxwq.com/yehuDiamond/chessbook_local/YHWQFetchChessList"
SGF_URL = os.environ.get("TSUMEVAULT_FOX_SGF_URL") or "https://h5.foxwq.com/yehuDiamond/chessbook_local/YHWQFetchChess"
CACHE_TTL = float(os.environ.get("TSUMEVAULT_FOX_TTL") or 600)
MIN_GAP = float(os.environ.get("TSUMEVAULT_FOX_GAP") or 2)
TIMEOUT = 8
RANKED = 1   # gametype de las partidas de rango

# Ventanas de ascenso/descenso por rango (tabla de Fox, recogida en https://dfannius.github.io/foxup/):
# código → (ventana, victorias subir 1, victorias subir 2, derrotas bajar 1, derrotas bajar 2).
# Subir/bajar 2 solo dentro de las `ventana` primeras partidas en el rango. None = no existe.
_ROWS = [
    ("18k", 10, 6, 8, None, None), ("17k", 10, 6, 8, 7, None), ("16k", 10, 6, 8, 7, 9),
    ("15k", 12, 7, 10, 8, 10), ("14k", 12, 7, 10, 8, 10), ("13k", 12, 7, 10, 8, 10),
    ("12k", 14, 8, 12, 10, 12), ("11k", 14, 8, 12, 10, 12), ("10k", 14, 8, 12, 10, 12),
    ("9k", 16, 10, 14, 11, 14), ("8k", 16, 10, 14, 11, 14), ("7k", 16, 10, 14, 11, 14), ("6k", 16, 10, 14, 11, 14),
    ("5k", 18, 11, 15, 12, 16), ("4k", 18, 11, 15, 12, 16), ("3k", 18, 11, 15, 12, 16),
    ("2k", 19, 12, 16, 13, 17), ("1k", 19, 12, 16, 13, 17), ("1d", 19, 12, 16, 13, 17), ("2d", 19, 12, 16, 13, 17),
    ("3d", 20, 14, 18, 13, 17), ("4d", 20, 14, 18, 13, 17),
    ("5d", 20, 15, 20, 13, 17), ("6d", 20, 15, 20, 13, 17), ("7d", 20, 15, 20, 13, 17),
    ("8d", 20, 15, None, 13, 17), ("9d", 20, None, None, 13, 17),
]
RULES = {code: row[1:] for code, row in enumerate(_ROWS)}


def rank_label(code):
    """Código de Fox → '14k' / '3d' / '9p' (None si no se reconoce)."""
    try:
        g = int(code)
    except (TypeError, ValueError):
        return None
    if 0 <= g <= 17:
        return f"{18 - g}k"
    if 18 <= g <= 26:
        return f"{g - 17}d"
    if 100 <= g <= 108:
        return f"{g - 99}p"
    return None


def outlook(seq, rule):
    """seq: resultados en el rango actual (True = victoria), del más antiguo al más reciente.
    Devuelve cuántas victorias (o derrotas) SEGUIDAS faltan para cada cambio; 0 = ya conseguido
    (Fox lo aplica al cerrarse la posibilidad del doble); None = imposible o no existe."""
    window, up1, up2, down1, down2 = rule

    def need(target, want_win, double):
        if target is None:
            return None
        for k in range(0, window + 1):
            s = list(seq) + [want_win] * k
            if double:
                if len(s) > window:   # el doble solo dentro de las primeras `window` partidas
                    return None
                part = s
            else:
                part = s[-window:]
            if sum(1 for r in part if r == want_win) >= target:
                return k
        return None

    return {"up1": need(up1, True, False), "up2": need(up2, True, True),
            "down1": need(down1, False, False), "down2": need(down2, False, True)}


def rank_sequence(games, uid, grade):
    """Partidas de rango (gametype 1) jugadas con el rango actual: desde la más reciente hacia atrás
    mientras el rango del jugador en la partida sea el actual. Devuelve True/False del más antiguo
    al más reciente."""
    uid = int(uid)
    out = []
    for g in games:
        if int(g.get("gametype", -1)) != RANKED:
            continue
        if int(g.get("blackuid", 0)) == uid:
            me, dan = 1, g.get("blackdan")
        elif int(g.get("whiteuid", 0)) == uid:
            me, dan = 2, g.get("whitedan")
        else:
            continue
        if int(dan) != grade:
            break
        out.append(int(g.get("winner", 0)) == me)
    out.reverse()
    return out


def build_status(profile, games, uid):
    """profile = data de userListJson; games = chesslist. Sin red: lo prueban los tests directamente."""
    grade = int(profile.get("grade"))
    seq = rank_sequence(games, uid, grade)
    rule = RULES.get(grade)
    out = {
        "uid": str(uid), "nick": profile.get("nickname") or "",
        "grade": grade, "rank": rank_label(grade) or profile.get("grade_text") or str(grade),
        "won": int(profile.get("won") or 0), "lost": int(profile.get("lost") or 0),
        "games_at_rank": len(seq), "window": None, "rules": None, "need": None, "next": None,
    }
    if rule:
        window = rule[0]
        out["window"] = window
        out["rules"] = dict(zip(("up1", "up2", "down1", "down2"), rule[1:]))
        out["need"] = outlook(seq, rule)
        out["next"] = {"up1": rank_label(grade + 1), "up2": rank_label(grade + 2),
                       "down1": rank_label(grade - 1), "down2": rank_label(grade - 2)}
        seq = seq[-window:]
    else:
        seq = seq[-20:]   # profesionales y códigos raros: como el last_perf de Fox
    out["seq"] = "".join("+" if r else "-" for r in seq)
    return out


class FoxError(Exception):
    pass


_LOCK = threading.Lock()
_CACHE = {}          # uid → (time, status)
_LAST_CALL = [0.0]


def _get_json(url, params):
    """Una consulta a Fox, respetando MIN_GAP con la anterior (llamar con _LOCK tomado)."""
    wait = _LAST_CALL[0] + MIN_GAP - time.time()
    if wait > 0:
        time.sleep(wait)
    _LAST_CALL[0] = time.time()
    req = urllib.request.Request(url + "?" + urllib.parse.urlencode(params),
                                 headers={"User-Agent": "Mozilla/5.0 (TsumeVault)", "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
            return json.loads(r.read().decode("utf-8"))
    except Exception as e:  # noqa: BLE001 — red, HTTP o JSON: todo es "Fox no responde"
        raise FoxError(f"Fox no responde ({type(e).__name__})")


def _fetch_list(uid):
    """Lista de partidas (las 100 últimas, de la más reciente a la más antigua). Con _LOCK tomado."""
    lst = _get_json(GAMES_URL, {"srcuid": 0, "dstuid": uid, "type": 1, "lastcode": 0, "searchkey": "", "uin": uid})
    if not isinstance(lst, dict) or lst.get("result") != 0 or not isinstance(lst.get("chesslist"), list):
        raise FoxError((lst if isinstance(lst, dict) else {}).get("resultstr") or "lista de partidas de Fox no válida")
    return lst["chesslist"]


def fetch_status(uid):
    """Perfil + partidas de Fox → build_status, con caché. Lanza FoxError si no hay nada que dar."""
    with _LOCK:
        hit = _CACHE.get(uid)
        if hit and time.time() - hit[0] < CACHE_TTL:
            return dict(hit[1], cached=True)
        try:
            prof = _get_json(PROFILE_URL, {"uid": uid})
            if not isinstance(prof, dict) or prof.get("status") != 1 or not isinstance(prof.get("data"), dict):
                raise FoxError((prof or {}).get("info") or "respuesta de Fox no válida")
            st = build_status(prof["data"], _fetch_list(uid), uid)
        except FoxError as e:
            if hit:   # mejor lo último conocido que nada
                return dict(hit[1], cached=True, stale=True, error=str(e))
            raise
        except (TypeError, ValueError, KeyError) as e:
            raise FoxError(f"respuesta de Fox inesperada ({type(e).__name__})")
        st["fetched_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        _CACHE[uid] = (time.time(), st)
        return dict(st, cached=False)


def handle_status(qs):
    uid = (qs.get("uid") or [""])[0].strip()
    if not uid.isdigit() or len(uid) > 12:
        return {"error": "uid no válido"}, 400
    try:
        return fetch_status(uid)
    except FoxError as e:
        return {"error": str(e)}, 502


GET_ROUTES = {
    "/fox/status": handle_status,
}


# ── FP2: partidas propias ─────────────────────────────────────────────────────

SOURCE = "fox"
SGF_MAX = 200_000
_CHINA = timezone(timedelta(hours=8))
_PROP = r"[A-Z]+(?:\s*\[(?:\\.|[^\]\\])*\])+"
_ROOT_RE = re.compile(r"^\s*\(\s*;\s*((?:" + _PROP + r"\s*)*)", re.S)
_PROP_RE = re.compile(r"([A-Z]+)\s*\[((?:\\.|[^\]\\])*)\]", re.S)
_MOVE_RE = re.compile(r";\s*[BW]\s*\[[a-z]{0,2}\]")


def _sgf_root(sgf):
    """(propiedades de la raíz {PROP: primer valor}, fin de la raíz en el texto)."""
    m = _ROOT_RE.match(sgf)
    if not m or not m.group(1):
        raise ValueError("SGF sin raíz")
    props = {}
    for k, v in _PROP_RE.findall(m.group(1)):
        props.setdefault(k, v)
    return props, m.end(1)


def norm_komi(raw, rules):
    """Komi en puntos a partir del KM de Fox, o None si no se reconoce. Chinas: centésimas de zi
    (375 → 7,5). Japonesas: centésimas de punto; solo se acepta el 650 → 6,5 (sin partidas
    reales con las que comprobar otros valores). Un valor ya normal (0..20) se respeta."""
    try:
        k = float(raw)
    except (TypeError, ValueError):
        return None
    if k > 20:
        if rules == "chinese":
            k = k / 50
        elif rules == "japanese" and k == 650:
            k = 6.5
        else:
            return None
    return k if 0 <= k <= 20 and k * 2 == int(k * 2) else None


def _result(re_txt, rules):
    """RE → (end, color que gana o None, puntos o None). end: resign | time | score | other."""
    m = re.match(r"^([BW])\+(.*)$", (re_txt or "").strip(), re.I)
    if not m:
        return "other", None, None
    col, rest = m.group(1).upper(), m.group(2).strip().upper()
    if rest in ("R", "RESIGN"):
        return "resign", col, None
    if rest in ("T", "TIME"):
        return "time", col, None
    try:
        pts = float(rest)
    except ValueError:
        return "other", col, None
    if not 0 < pts <= 361 or rules not in ("chinese", "japanese"):
        return "score", col, None
    return "score", col, pts * 2 if rules == "chinese" else pts


def _iso(dt):
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _start_time(item):
    try:
        t = int(item.get("gamestarttime") or 0)
    except (TypeError, ValueError):
        t = 0
    if t > 0:
        return datetime.fromtimestamp(t, timezone.utc)
    return datetime.strptime(str(item.get("starttime")), "%Y-%m-%d %H:%M:%S").replace(tzinfo=_CHINA)


def build_game(item, sgf, uid):
    """Entrada de la lista de Fox + su SGF → fila de my_games (sin red ni BD). ValueError si falta
    lo imprescindible (identificador, jugador, fecha o SGF)."""
    uid, cid = int(uid), str(item.get("chessid") or "")
    if not re.match(r"^\d{1,40}$", cid):
        raise ValueError("chessid no válido")
    if not isinstance(sgf, str) or not sgf.strip() or len(sgf) > SGF_MAX:
        raise ValueError("SGF vacío o demasiado grande")
    if int(item.get("blackuid") or 0) == uid:
        me, mine, opp = "B", "black", "white"
    elif int(item.get("whiteuid") or 0) == uid:
        me, mine, opp = "W", "white", "black"
    else:
        raise ValueError("la partida no es de este usuario")
    root, end = _sgf_root(sgf)
    ru = root.get("RU", "").strip().lower()
    rules = "chinese" if ru.startswith("chin") else "japanese" if ru.startswith("jap") else "other"
    komi = norm_komi(root.get("KM"), rules)
    size = int(root.get("SZ") or item.get("boardsize") or 19)
    hc = int(root.get("HA") or item.get("handicap") or 0)
    moves = len(_MOVE_RE.findall(sgf, end))
    m_ab = re.search(r"AB((?:\s*\[[a-z]{2}\])+)", sgf[:end])
    stones = m_ab.group(1).count("[") if m_ab else 0
    ok = (size == 19 and rules != "other" and komi is not None and moves > 0
          and 0 <= hc <= 9 and stones == (hc if hc >= 2 else 0) and "AW[" not in re.sub(r"\[[^\]]*\]", "[]", sgf[:end]))
    how, col, pts = _result(root.get("RE"), rules)
    w = int(item.get("winner") or 0)
    won_col = {1: "B", 2: "W"}.get(w)
    if won_col != col:          # la lista y el SGF no dicen lo mismo: manda la lista, sin puntos
        how, pts = "other", None
    start = _start_time(item)
    try:
        dur = int(item.get("gameendtime") or 0) - int(item.get("gamestarttime") or 0)
    except (TypeError, ValueError):
        dur = 0
    if komi is not None:        # solo el KM de la raíz; el resto del SGF queda tal cual
        head = re.sub(r"((?:^|[\];\s])KM\s*)\[[^\]]*\]", lambda m: f"{m.group(1)}[{komi:g}]", sgf[:end], count=1)
        sgf = head + sgf[end:]
    return {
        "id": f"{SOURCE}:{cid}", "source": SOURCE, "account": str(uid), "played_at": _iso(start),
        "duration_s": dur if 0 < dur < 7 * 86400 else None, "my_color": me,
        "my_rank": rank_label(item.get(mine + "dan")) or "", "opp_name": str(item.get(opp + "nick") or "")[:80],
        "opp_rank": rank_label(item.get(opp + "dan")) or "", "handicap": hc, "komi": komi, "rules": rules,
        "won": None if won_col is None else int(won_col == me),
        "score": None if pts is None else (pts if col == me else -pts), "end_type": how,
        "moves": moves, "size": size, "ranked": int(int(item.get("gametype") or 0) == RANKED),
        "analyze": int(ok), "sgf": sgf,
    }


def _fetch_sgf(cid):
    d = _get_json(SGF_URL, {"chessid": cid})
    if not isinstance(d, dict) or d.get("result") != 0 or not isinstance(d.get("chess"), str):
        raise FoxError((d if isinstance(d, dict) else {}).get("resultstr") or "SGF de Fox no válido")
    return d["chess"]


class Importer:
    """Baja las partidas que faltan, una bajada cada vez y en su propio hilo. La BD la pone el servidor:
        known()  → identificadores ya guardados, también los borrados (una borrada no vuelve)
        save(row) → guarda una partida y la pone en la cola de análisis
        finish(uid, ok, error, new, auto) → resultado, para la pantalla y la bajada diaria"""

    def __init__(self, known, save, finish):
        self.known, self.save, self.finish = known, save, finish
        self._lock = threading.Lock()
        self._st = {"running": False, "done": 0, "total": 0, "new": 0, "skipped": 0, "error": None}

    def status(self):
        with self._lock:
            return dict(self._st)

    def _set(self, **kw):
        with self._lock:
            self._st.update(kw)

    def start(self, uid, auto=False):
        """Lanza la bajada; False si ya había una en marcha."""
        with self._lock:
            if self._st["running"]:
                return False
            self._st = {"running": True, "done": 0, "total": 0, "new": 0, "skipped": 0, "error": None}
        threading.Thread(target=self._run, args=(str(uid), auto), name="fox-import", daemon=True).start()
        return True

    def _run(self, uid, auto):
        err, new, skipped = None, 0, 0
        try:
            with _LOCK:
                items = _fetch_list(uid)
            have = self.known()
            todo = [g for g in items if isinstance(g, dict) and f"{SOURCE}:{g.get('chessid')}" not in have]
            self._set(total=len(todo))
            for i, g in enumerate(todo):
                with _LOCK:     # por partida: el rango de /fox/status puede colarse entre medias
                    sgf = _fetch_sgf(g.get("chessid"))
                try:
                    row = build_game(g, sgf, uid)
                    if not row["analyze"]:
                        log.warning("[fox] %s se guarda sin analizar: reglas %s, komi %s, handicap %s, %s×%s, %s jugadas",
                                    row["id"], row["rules"], row["komi"], row["handicap"], row["size"], row["size"], row["moves"])
                    self.save(row)
                    new += 1
                except (ValueError, TypeError, KeyError, OverflowError) as e:   # una partida rara no para las demás
                    skipped += 1
                    log.warning("[fox] partida %s no guardada: %s", g.get("chessid"), e)
                self._set(done=i + 1, new=new, skipped=skipped)
        except FoxError as e:
            err = str(e)
        except Exception as e:  # noqa: BLE001 — el hilo siempre debe dejar el estado cerrado
            log.exception("[fox] bajada de partidas")
            err = f"error al guardar ({type(e).__name__})"
        try:
            self.finish(uid, err is None, err, new, auto)
        except Exception:  # noqa: BLE001
            log.exception("[fox] guardar el resultado de la bajada")
        self._set(running=False, error=err)
        log.info("[fox] bajada %s: %d nuevas, %d descartadas%s", "diaria" if auto else "a mano", new, skipped, f", error: {err}" if err else "")


# ── FP3: bajada diaria ────────────────────────────────────────────────────────

DAILY_AT = os.environ.get("TSUMEVAULT_FOX_DAILY") or "04:30"   # UTC; "off" la apaga
DAILY_RETRY_S = 3600
DAILY_MAX_FAILS = 4      # el intento del día y tres reintentos


def daily_slot(now, at=None):
    """Última hora programada ya pasada (la de hoy o, si aún no toca, la de ayer)."""
    h, m = (int(x) for x in (at or DAILY_AT).split(":"))
    slot = now.replace(hour=h, minute=m, second=0, microsecond=0)
    return slot if slot <= now else slot - timedelta(days=1)


def _parse_iso(s):
    return datetime.strptime(s, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc) if s else None


def daily_due(now, last_ok, last_try, fails, at=None):
    """¿Toca la bajada automática? fails = intentos automáticos fallidos desde la última hora programada."""
    slot, ok, tr = daily_slot(now, at), _parse_iso(last_ok), _parse_iso(last_try)
    if ok and ok >= slot:
        return False
    if not tr or tr < slot:
        return True
    return (fails or 0) < DAILY_MAX_FAILS and (now - tr).total_seconds() >= DAILY_RETRY_S
