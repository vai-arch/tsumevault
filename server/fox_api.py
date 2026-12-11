"""fox_api.py — FX1: rango de Fox (foxwq.com) y partidas que faltan para subir o bajar.

Solo LECTURA de dos consultas públicas de la web de Fox (sin login ni cookies):
    perfil:   https://www.foxwq.com/user/userListJson?uid=N
    partidas: https://h5.foxwq.com/yehuDiamond/chessbook_local/YHWQFetchChessList?...  (100 por página, la más reciente primero)

Ruta (GET, con el mismo token que el resto, sin DB_LOCK: no toca la BD):
    /fox/status?uid=N   → rango, secuencia en el rango actual y lo que falta (ver build_status)

Códigos de rango de Fox (grade del perfil = blackdan/whitedan de las partidas):
    0..17 = 18k..1k (18 − kyu) · 18..26 = 1d..9d (17 + dan) · 100..108 = 1p..9p (99 + p; P9 = 108)
Partidas de rango = gametype 1 (2 = amistosa; 5, 6, 19… otros modos). Comprobado con un jugador
profesional: sus últimas 20 de tipo 1, de la más antigua a la más reciente, son exactamente el
last_perf de su perfil.

Fox corta con «请求过于频繁» si se le pregunta seguido: caché de CACHE_TTL por uid, un mínimo
MIN_GAP entre llamadas y, si Fox falla, se devuelve lo último que se tenga marcado como stale.
"""
import json
import os
import threading
import time
import urllib.parse
import urllib.request

PROFILE_URL = os.environ.get("TSUMEVAULT_FOX_PROFILE_URL") or "https://www.foxwq.com/user/userListJson"
GAMES_URL = os.environ.get("TSUMEVAULT_FOX_GAMES_URL") or "https://h5.foxwq.com/yehuDiamond/chessbook_local/YHWQFetchChessList"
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
            lst = _get_json(GAMES_URL, {"srcuid": 0, "dstuid": uid, "type": 1, "lastcode": 0, "searchkey": "", "uin": uid})
            if not isinstance(lst, dict) or lst.get("result") != 0 or not isinstance(lst.get("chesslist"), list):
                raise FoxError((lst or {}).get("resultstr") or "lista de partidas de Fox no válida")
            st = build_status(prof["data"], lst["chesslist"], uid)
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
