#!/usr/bin/env python3
"""Lee de PlayGo.gg los torneos profesionales y sus partidas (solo datos, NUNCA los SGF), para medir si nos sirve
como fuente (docs/WORKPLAN_CATALOGO.md, «PlayGo»).

    python kifumaster/playgo_leer.py                    torneos que terminan desde 2025-01-01
    python kifumaster/playgo_leer.py --desde 2024-01-01

Qué lee: la misma API JSON que usa su web al abrir /pro-tournaments (api2.playgo.gg/api/v2/pro-games/…):
  - /tournaments?page=N&page_size=100  la lista (de la más reciente a la más antigua; para al pasar de --desde)
  - /tournaments/<slug>                cada torneo con sus partidas: jugadores (con id y nombres en ko/zh/ja), fecha,
                                       resultado, ronda, fuente (cyberoro…), si tiene SGF.
Guarda data/playgo/lista.json y data/playgo/torneos/<slug>.json. Del enlace al SGF (firmado de Amazon S3, caduca)
solo se guarda la ruta, sin la firma. Un torneo ya leído no se vuelve a pedir si su número de partidas y su fecha de
fin no han cambiado: se puede cortar y relanzar.

Lo que NO hace: no pide ningún SGF (ni a S3 ni a nada que acabe en .sgf): para eso haría falta permiso del dueño.
Cortesía: una petición cada 6-8 s, de una en una, User-Agent identificable. Ante 429 o 5xx espera 1, 5 y 30 min; si
sigue, se para. api2.playgo.gg no tiene robots.txt; el de www no prohíbe /pro-games ni /pro-tournaments.
"""
import argparse, datetime, gzip, json, os, random, re, sys, time, urllib.error, urllib.parse, urllib.request

API = os.environ.get("PLAYGO_API", "https://api2.playgo.gg/api/v2/pro-games").rstrip("/")
UA = "TsumeVault-archive/0.1 (estudio personal; +https://github.com/vai-arch/tsumevault)"
HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.environ.get("KIFU_DATA", os.path.join(HERE, "data"))
DIR = os.path.join(DATA, "playgo")
LOGS = os.path.join(DATA, "logs")
_d = os.environ.get("KIFU_DELAY")                         # solo los tests lo cambian
DELAY = (float(_d), float(_d)) if _d is not None else (6.0, 8.0)
BACKOFF = [float(x) for x in os.environ.get("KIFU_BACKOFF", "60,300,1800").split(",")]
NUNCA = re.compile(r"(\.sgf($|\?)|amazonaws\.com)", re.I)   # SGF: nunca desde aquí
PAGE = 100


class Log:
    def __init__(self):
        os.makedirs(LOGS, exist_ok=True)
        self.f = open(os.path.join(LOGS, "playgo_" + datetime.date.today().strftime("%Y%m%d") + ".log"), "a", encoding="utf-8")

    def __call__(self, msg):
        line = f"{datetime.datetime.now():%H:%M:%S} {msg}"
        print(line, flush=True)
        self.f.write(line + "\n"); self.f.flush()


def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json", "Accept-Encoding": "gzip"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            body = r.read()
            if r.headers.get("Content-Encoding", "").lower() == "gzip":
                body = gzip.decompress(body)
            return r.status, body
    except urllib.error.HTTPError as e:
        return e.code, b""


class Fetcher:
    def __init__(self, log, getter=get):
        self.log, self.get, self.last, self.count = log, getter, 0.0, 0

    def __call__(self, path):
        url = API + path
        if NUNCA.search(url) or not url.startswith(API + "/"):
            raise SystemExit(f"Petición prohibida desde playgo_leer: {url}")
        for wait in [0.0] + BACKOFF:
            if wait:
                self.log(f"  esperando {wait:.0f} s antes de reintentar…")
                time.sleep(wait)
            pause = self.last + random.uniform(*DELAY) - time.time()
            if pause > 0:
                time.sleep(pause)
            status, body = self.get(url)
            self.last = time.time(); self.count += 1
            if status == 200:
                try:
                    return json.loads(body.decode("utf-8"))
                except ValueError:
                    raise SystemExit(f"PlayGo no devolvió JSON en {path}; se para")
            if status == 404:
                self.log(f"  404 en {path}")
                return None
            if status != 429 and status < 500:
                raise SystemExit(f"PlayGo respondió {status} en {path}; se para")
            self.log(f"  PlayGo respondió {status} en {path}")
        raise SystemExit("PlayGo sigue respondiendo con error; se para hasta otro día")


def sin_firma(obj):
    """Quita la firma (?AWSAccessKeyId=…&x-amz-security-token=…) de los enlaces a SGF: caduca y no es nuestra."""
    if isinstance(obj, dict):
        out = {}
        for k, v in obj.items():
            if k == "sgf_url":
                out["sgf_path"] = urllib.parse.urlsplit(v).path if v else None
            else:
                out[k] = sin_firma(v)
        return out
    if isinstance(obj, list):
        return [sin_firma(x) for x in obj]
    return obj


def _save(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def tpath(slug):
    return os.path.join(DIR, "torneos", re.sub(r"[^a-z0-9\-]", "_", slug.lower()) + ".json")


def read_list(fetch, desde, log):
    """La lista de torneos hasta el primero de una página entera que termina antes de `desde`."""
    out, page = [], 1
    while True:
        j = fetch(f"/tournaments?page={page}&page_size={PAGE}")
        ts = (j or {}).get("tournaments") or []
        out += [t for t in ts if (t.get("end") or t.get("start") or "") >= desde]
        total = ((j or {}).get("pagination") or {}).get("total")
        log(f"lista, página {page}: {len(ts)} torneos (total en PlayGo: {total})")
        if not ts or not (j.get("pagination") or {}).get("has_more") or all((t.get("end") or t.get("start") or "") < desde for t in ts):
            return out
        page += 1


def read_tournament(fetch, slug):
    """Un torneo con todas sus partidas (sigue las páginas si las hay)."""
    q = urllib.parse.quote(slug, safe="")
    j = fetch(f"/tournaments/{q}")
    if j is None:
        return None
    games, page = list(j.get("games") or []), 1
    while (j.get("pagination") or {}).get("has_more"):
        page += 1
        j2 = fetch(f"/tournaments/{q}?page={page}")
        if not j2 or not j2.get("games"):
            break
        games += j2["games"]
        j["pagination"] = j2.get("pagination") or {}
    j["games"] = games
    return sin_firma(j)


def main(argv=None, getter=get):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--desde", default="2025-01-01", help="torneos que terminan desde esta fecha (por defecto 2025-01-01)")
    ap.add_argument("--max", type=int, help="como mucho estos torneos en esta pasada (para probar)")
    args = ap.parse_args(argv)
    log = Log()
    fetch = Fetcher(log, getter)
    lista = read_list(fetch, args.desde, log)
    _save(os.path.join(DIR, "lista.json"), {"leida": datetime.datetime.now().isoformat(timespec="seconds"),
                                             "desde": args.desde, "torneos": lista})
    todo = [t for t in lista if t.get("games_count")]
    log(f"{len(todo)} torneos con partidas desde {args.desde}; ~{len(todo) * sum(DELAY) / 2 / 60:.0f} min la primera vez")
    leidos = saltados = 0
    for t in todo:
        p = tpath(t["slug"])
        if os.path.exists(p):
            try:
                old = json.load(open(p, encoding="utf-8")).get("tournament") or {}
                if old.get("games_count") == t.get("games_count") and old.get("end") == t.get("end"):
                    saltados += 1
                    continue
            except ValueError:
                pass
        if args.max is not None and leidos >= args.max:
            break
        j = read_tournament(fetch, t["slug"])
        if j is None:
            continue
        _save(p, j)
        leidos += 1
        log(f"{t['slug']}: {len(j['games'])} partidas ({leidos}/{len(todo) - saltados})")
    log(f"Hecho: {leidos} torneos leídos, {saltados} sin cambios; {fetch.count} peticiones en total.")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print("\nInterrumpido; lo leído queda guardado. Relánzalo y sigue donde iba.")
        sys.exit(130)
