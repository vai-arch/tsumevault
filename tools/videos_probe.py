#!/usr/bin/env python3
"""Prueba previa de la biblioteca de vídeos (docs/WORKPLAN_VIDEOS.md, entrega 0). Solo LEE de la API de YouTube.

    python tools/videos_probe.py                    los cuatro canales con los que empieza la biblioteca
    python tools/videos_probe.py @nicksibicky …     otros canales

Qué averigua de cada canal:
  1. si las listas ocultas que separan vídeos (UULF), shorts (UUSH), directos (UULV) y solo para miembros (UUMO) funcionan
     y cuadran con la lista completa de subidas (UU). No están documentadas;
  2. cuántos vídeos no están en ninguna playlist, y cuántos de sus playlists son de otros canales;
  3. cuántas unidades del cupo diario (10.000) gasta leer el canal entero;
  4. cuántos vídeos no se pueden ver incrustados.

La clave se lee de videos/youtube_key.txt o, si no está, de kifumaster/data/youtube_key.txt (las dos fuera de git). Viaja
en una cabecera y no se escribe en ningún sitio. Deja en videos/prueba/ (fuera de git) informe.txt y muestra.json: unas
pocas respuestas reales de cada tipo, para las pruebas automáticas. Solo usa la biblioteca estándar."""
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
API = os.environ.get("VIDEOS_API", "https://www.googleapis.com/youtube/v3/")
OUT = os.environ.get("VIDEOS_OUT", os.path.join(ROOT, "videos", "prueba"))
KEYS = [os.path.join(ROOT, "videos", "youtube_key.txt"), os.path.join(ROOT, "kifumaster", "data", "youtube_key.txt")]
CANALES = ["@TritonBaduk", "@dwyrin", "@JianqiuChen", "@AwesomeBaduk"]
OCULTAS = [("UULF", "vídeos"), ("UUSH", "shorts"), ("UULV", "directos"), ("UUMO", "solo miembros")]
SHORT_MAX = 180          # un short dura como mucho 3 minutos
MUESTRA = 4              # vídeos de cada tipo que se guardan en muestra.json


class Fallo(Exception):
    """Error con un mensaje para Victor; sin traza."""


class Cupo(Fallo):
    """Se acabó el cupo del día."""


class NoExiste(Exception):
    """404: la lista no existe (o el canal no tiene nada de ese tipo)."""


def leer_clave():
    p = os.environ.get("VIDEOS_KEY_FILE")
    for f in [p] if p else KEYS:
        if os.path.isfile(f):
            with open(f, encoding="utf-8-sig") as h:
                clave = h.read().strip()
            if not re.fullmatch(r"[\w-]{20,}", clave):
                raise Fallo(f"La clave de {f} no tiene buena pinta: tiene que estar sola, en una línea y sin comillas")
            return clave
    raise Fallo("No encuentro la clave de YouTube. Tiene que estar en uno de estos ficheros:\n  " + "\n  ".join(KEYS))


class YouTube:
    def __init__(self, clave):
        self.clave, self.unidades = clave, 0

    def get(self, recurso, **params):
        url = API + recurso + "?" + urllib.parse.urlencode(params)
        req = urllib.request.Request(url, headers={"X-Goog-Api-Key": self.clave, "Accept": "application/json"})
        for intento in range(3):
            self.unidades += 1                       # cada llamada de lectura cuesta 1, también las que fallan
            try:
                with urllib.request.urlopen(req, timeout=30) as r:
                    return json.load(r)
            except urllib.error.HTTPError as e:
                self._error(e, recurso)              # lanza, salvo en los errores pasajeros (5xx)
                motivo = f"HTTP {e.code}"
            except OSError as e:
                motivo = str(getattr(e, "reason", e))
            if intento < 2:
                time.sleep(float(os.environ.get("VIDEOS_ESPERA", "3")) * (intento + 1))
        raise Fallo(f"YouTube no contesta ({recurso}): {motivo}")

    @staticmethod
    def _error(e, recurso):
        try:
            err = json.load(e).get("error", {})
        except (ValueError, AttributeError):
            err = {}
        razones = {x.get("reason") for x in err.get("errors") or [] if isinstance(x, dict)}
        if e.code == 404:
            raise NoExiste(recurso)
        if e.code in (403, 429) and razones & {"quotaExceeded", "dailyLimitExceeded", "rateLimitExceeded"}:
            raise Cupo("Se acabó el cupo diario de YouTube. Se renueva a las 9 de la mañana")
        if e.code < 500:
            raise Fallo(f"YouTube rechaza la petición ({recurso}, HTTP {e.code}): {err.get('message') or 'sin explicación'}")

    def paginas(self, recurso, **params):
        token = None
        while True:
            d = self.get(recurso, maxResults=50, **params, **({"pageToken": token} if token else {}))
            yield from d.get("items") or []
            token = d.get("nextPageToken")
            if not token:
                return

    def lista(self, playlist):
        """Elementos de una lista; None si no existe."""
        try:
            return list(self.paginas("playlistItems", part="snippet,contentDetails,status", playlistId=playlist))
        except NoExiste:
            return None

    def videos(self, ids):
        out = {}
        ids = list(ids)
        for i in range(0, len(ids), 50):
            d = self.get("videos", part="snippet,contentDetails,status,liveStreamingDetails", id=",".join(ids[i:i + 50]), maxResults=50)
            out.update((v["id"], v) for v in d.get("items") or [])
        return out


# ── Funciones puras ──
def segundos(iso):
    """'PT1H2M3S' → 3723. Un directo en marcha o un estreno pendiente da 0 ('P0D')."""
    m = re.fullmatch(r"P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?)?", iso or "")
    if not m:
        return None
    d, h, mi, s = (int(x or 0) for x in m.groups())
    return d * 86400 + h * 3600 + mi * 60 + s


def ids_de(items):
    return [i["contentDetails"]["videoId"] for i in items or []]


def dueno(item):
    """Canal del vídeo de un elemento de playlist; None si es privado o se borró."""
    return item["snippet"].get("videoOwnerChannelId")


def recortar(v):
    """Respuesta de un vídeo o elemento sin lo que ocupa y no hace falta (descripciones, miniaturas grandes)."""
    v = json.loads(json.dumps(v))
    sn = v.get("snippet") or {}
    sn["description"] = (sn.get("description") or "")[:80]
    if isinstance(sn.get("localized"), dict):
        sn["localized"]["description"] = ""
    if isinstance(sn.get("thumbnails"), dict):
        sn["thumbnails"] = {k: x for k, x in sn["thumbnails"].items() if k == "medium"}
    sn["tags"] = (sn.get("tags") or [])[:3]
    return v


def analizar(canal, subidas, ocultas, playlists, info):
    """Cuentas de un canal. ocultas: {prefijo: [ids] o None}; playlists: {id: (título, elementos)}; info: {id: vídeo}."""
    todo = set(subidas)
    conj = {p: set(ids or []) for p, ids in ocultas.items()}
    dur = {i: segundos((v.get("contentDetails") or {}).get("duration")) for i, v in info.items()}
    directos = {i for i, v in info.items() if v.get("liveStreamingDetails")}
    propios, ajenos, perdidos = set(), set(), 0
    for _, items in playlists.values():
        for it in items:
            d = dueno(it)
            if d is None:
                perdidos += 1
            elif d == canal:
                propios.add(it["contentDetails"]["videoId"])
            else:
                ajenos.add(it["contentDetails"]["videoId"])
    tipos = [conj[p] for p in ("UULF", "UUSH", "UULV")]
    return {
        "subidas": len(todo),
        "repetidas": len(subidas) - len(todo),
        "ocultas": {p: (None if ids is None else len(set(ids))) for p, ids in ocultas.items()},
        "sin_tipo": sorted(todo - set().union(*tipos)),
        "dos_tipos": sorted((tipos[0] & tipos[1]) | (tipos[0] & tipos[2]) | (tipos[1] & tipos[2])),
        "fuera_de_subidas": {p: len(s - todo) for p, s in conj.items()},
        "miembros_en_subidas": len(conj["UUMO"] & todo),
        "shorts_largos": sorted(i for i in conj["UUSH"] if (dur.get(i) or 0) > SHORT_MAX),
        "cortos_no_short": sorted(i for i in conj["UULF"] if dur.get(i) is not None and 0 < dur[i] <= SHORT_MAX),
        "directos_sin_lista": sorted((directos & todo) - conj["UULV"]),
        "lista_directos_sin_datos": len(conj["UULV"] - directos),
        "sin_datos": sorted((todo | conj["UUMO"]) - set(info)),
        "sin_duracion": sum(1 for i in todo if not dur.get(i) and i in info),
        "no_incrustables": sorted(i for i, v in info.items() if (v.get("status") or {}).get("embeddable") is False),
        "playlists": len(playlists),
        "sin_playlist": len(conj["UULF"] - propios),
        "de_otros": len(ajenos),
        "perdidos": perdidos,
        "horas": round(sum(dur.get(i) or 0 for i in conj["UULF"] or todo) / 3600, 1),
    }


def leer_canal(yt, handle, log=print):
    antes = yt.unidades
    d = yt.get("channels", part="snippet,contentDetails,statistics", forHandle=handle)
    if not d.get("items"):
        raise Fallo(f"No existe el canal {handle}")
    c = d["items"][0]
    cid = c["id"]
    log(f"{handle}: {c['snippet']['title']}")
    items = yt.lista(c["contentDetails"]["relatedPlaylists"]["uploads"]) or []
    log(f"  subidas: {len(items)}")
    ocultas, muestra_ocultas = {}, {}
    for pref, nombre in OCULTAS:
        xs = yt.lista(pref + cid[2:])
        ocultas[pref] = None if xs is None else ids_de(xs)
        muestra_ocultas[pref] = [recortar(x) for x in (xs or [])[:MUESTRA]]
        log(f"  {nombre} ({pref}): {'no existe' if xs is None else len(xs)}")
    playlists, muestra_pl = {}, []
    for p in yt.paginas("playlists", part="snippet,contentDetails", channelId=cid):
        xs = yt.lista(p["id"]) or []
        playlists[p["id"]] = (p["snippet"]["title"], xs)
        if len(muestra_pl) < MUESTRA:
            muestra_pl.append({"playlist": recortar(p), "items": [recortar(x) for x in xs[:MUESTRA]]})
        raros = [x for x in xs if dueno(x) != cid][:2]            # de otros canales, privados o borrados: hay que verlos
        if raros:
            muestra_pl.append({"playlist": recortar(p), "items": [recortar(x) for x in raros]})
    log(f"  playlists: {len(playlists)}")
    ids = ids_de(items)
    info = yt.videos(dict.fromkeys(ids + [i for xs in ocultas.values() for i in xs or []]))
    r = analizar(cid, ids, ocultas, playlists, info)
    r.update(handle=handle, titulo=c["snippet"]["title"], unidades=yt.unidades - antes,
             listas={t: len(xs) for t, xs in playlists.values()})
    elegidos = dict.fromkeys(i for xs in ocultas.values() for i in (xs or [])[:MUESTRA])
    elegidos.update(dict.fromkeys(r["no_incrustables"][:2] + r["sin_tipo"][:2] + r["shorts_largos"][:2] + r["cortos_no_short"][:2]))
    muestra = {"canal": recortar(c), "subidas": [recortar(x) for x in items[:MUESTRA]], "ocultas": muestra_ocultas,
               "playlists": muestra_pl[:12], "videos": [recortar(info[i]) for i in elegidos if i in info]}
    return r, muestra


def informe(rs, unidades, seg):
    def ej(xs):
        return f"{len(xs)}" + (f"  (p. ej. {', '.join(xs[:3])})" if xs else "")
    out = []
    for r in rs:
        oc = "  ".join(f"{n} {'NO EXISTE' if r['ocultas'][p] is None else r['ocultas'][p]}" for p, n in OCULTAS)
        listas = sorted(r["listas"].items(), key=lambda x: -x[1])[:8]
        out += [f"== {r['handle']} · {r['titulo']}",
                f"subidas {r['subidas']} (repetidas {r['repetidas']}) · {r['horas']} h de vídeos",
                f"listas ocultas: {oc}",
                f"  subidas sin tipo: {ej(r['sin_tipo'])}",
                f"  en dos tipos: {ej(r['dos_tipos'])}",
                f"  en la lista oculta y no en subidas: {', '.join(f'{p} {n}' for p, n in r['fuera_de_subidas'].items())}",
                f"  solo miembros que salen en subidas: {r['miembros_en_subidas']}",
                f"  shorts de más de 3 min: {ej(r['shorts_largos'])}",
                f"  vídeos normales de 3 min o menos: {ej(r['cortos_no_short'])}",
                f"  directos que no están en su lista: {ej(r['directos_sin_lista'])} · en la lista sin datos de directo: {r['lista_directos_sin_datos']}",
                f"sin datos (privados, borrados…): {ej(r['sin_datos'])} · sin duración: {r['sin_duracion']}",
                f"no se pueden incrustar: {ej(r['no_incrustables'])}",
                f"playlists {r['playlists']} · vídeos normales en ninguna: {r['sin_playlist']} · de otros canales: {r['de_otros']} · privados o borrados: {r['perdidos']}",
                f"  mayores: {'; '.join(f'{t} ({n})' for t, n in listas) or 'ninguna'}",
                f"cupo: {r['unidades']} unidades", ""]
    out.append(f"TOTAL: {unidades} unidades de 10.000 · {seg:.0f} s")
    return "\n".join(out)


def main(argv=None):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    canales = list(sys.argv[1:] if argv is None else argv) or CANALES
    t0 = time.monotonic()
    rs, muestras, codigo = [], {}, 0
    try:
        yt = YouTube(leer_clave())
        for h in canales:
            try:
                r, m = leer_canal(yt, h if h.startswith("@") else "@" + h)
                rs.append(r)
                muestras[r["handle"]] = m
            except Cupo:
                raise
            except Fallo as e:                       # un canal que falla no impide leer los demás
                print(f"  ERROR en {h}: {e}")
                codigo = 1
    except Fallo as e:
        print(f"ERROR: {e}")
        codigo = 2
    if rs:
        texto = informe(rs, yt.unidades, time.monotonic() - t0)
        os.makedirs(OUT, exist_ok=True)
        with open(os.path.join(OUT, "informe.txt"), "w", encoding="utf-8") as f:
            f.write(texto + "\n")
        with open(os.path.join(OUT, "muestra.json"), "w", encoding="utf-8") as f:
            json.dump(muestras, f, ensure_ascii=False, indent=1)
        print("\n" + texto + f"\n\nGuardado en {OUT}")
    return codigo


if __name__ == "__main__":
    sys.exit(main())
