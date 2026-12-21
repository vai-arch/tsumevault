"""videos_yt.py — VS2 (docs/WORKPLAN_VIDEOS.md): lectura de canales, playlists y vídeos con la API oficial de YouTube.

Solo LECTURA y solo biblioteca estándar. No toca la base de datos: devuelve diccionarios ya limpios (videos_api.py los guarda).
Cada llamada gasta una unidad de las 10.000 diarias; leer entero un canal de 2.300 vídeos, unas 200.

La lista de subidas (UU…) no dice qué es cada vídeo ni incluye los que son solo para miembros. YouTube tiene además listas
sin documentar, con el mismo identificador del canal y otro prefijo. Comprobado el 21-dic-2026 con cuatro canales (3.771
subidas): cada subida está en una y solo una de las tres primeras, y los de miembros no están en subidas.
    UULF vídeos normales · UUSH shorts · UULV directos · UUMO solo miembros (UUMS, los que son shorts; UUMV, directos)
Un canal sin nada de un tipo responde 404. Si un día dejaran de funcionar, tipo() decide por los datos del vídeo y, en la
duda, lo da por normal: mejor que se cuele un short que perder un vídeo.

Los títulos son los originales (snippet.title), no los que YouTube traduce en su web."""
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request

API = os.environ.get("TSUMEVAULT_YT_API", "https://www.googleapis.com/youtube/v3/")
WAIT_S = float(os.environ.get("TSUMEVAULT_YT_WAIT", "3"))      # antes de reintentar un error pasajero
SHORT_FALLBACK_S = 60


class YtError(Exception):
    """Error con un mensaje para la pantalla."""


class QuotaError(YtError):
    """Se acabó el cupo del día."""


class NotFound(YtError):
    """404: la lista no existe, o el canal no tiene nada de ese tipo."""


def read_key(path):
    """La clave del fichero, o None si no está. El Bloc de notas puede guardar con BOM."""
    try:
        with open(path, encoding="utf-8-sig") as f:
            k = f.read().strip()
    except OSError:
        return None
    return k if re.fullmatch(r"[\w-]{20,}", k) else None


def seconds(iso):
    """'PT1H2M3S' → 3723. Un directo en marcha o un estreno pendiente da 0 ('P0D')."""
    m = re.fullmatch(r"P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?)?", iso or "")
    if not m:
        return 0
    d, h, mi, s = (int(x or 0) for x in m.groups())
    return d * 86400 + h * 3600 + mi * 60 + s


def parse_url(text):
    """Lo que se pega en la app → ('channel', id) · ('handle', '@x') · ('playlist', id) · ('video', id) · None."""
    t = (text or "").strip()
    if re.fullmatch(r"@[\w.·-]{2,60}", t):
        return "handle", t
    if re.fullmatch(r"UC[\w-]{22}", t):
        return "channel", t
    u = urllib.parse.urlparse(t if "://" in t else "https://" + t)
    host = (u.hostname or "").lower()
    path = urllib.parse.unquote(u.path)
    if host == "youtu.be":
        v = path.strip("/")
        return ("video", v) if re.fullmatch(r"[\w-]{11}", v) else None
    if host not in ("youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com"):
        return None
    q = urllib.parse.parse_qs(u.query)
    m = re.match(r"/(@[\w.·-]{2,60})(?:/|$)", path)
    if m:
        return "handle", m.group(1)
    m = re.match(r"/channel/(UC[\w-]{22})(?:/|$)", path)
    if m:
        return "channel", m.group(1)
    if path == "/watch" and re.fullmatch(r"[\w-]{11}", (q.get("v") or [""])[0]):
        return "video", q["v"][0]             # también con &list=: el vídeo que se está viendo
    m = re.match(r"/(?:shorts|live|embed)/([\w-]{11})(?:/|$)", path)
    if m:
        return "video", m.group(1)
    if path == "/playlist" and re.fullmatch(r"[\w-]{10,60}", (q.get("list") or [""])[0]):
        return "playlist", q["list"][0]
    return None


class YouTube:
    def __init__(self, key):
        self.key, self.units = key, 0

    def get(self, resource, **params):
        req = urllib.request.Request(API + resource + "?" + urllib.parse.urlencode(params),
                                     headers={"X-Goog-Api-Key": self.key, "Accept": "application/json"})   # la clave, nunca en la URL
        why = ""
        for i in range(3):
            self.units += 1
            try:
                with urllib.request.urlopen(req, timeout=30) as r:
                    return json.load(r)
            except urllib.error.HTTPError as e:
                self._raise(e)                       # vuelve solo si es un error pasajero (5xx)
                why = f"HTTP {e.code}"
            except (OSError, ValueError) as e:
                why = str(getattr(e, "reason", e))
            if i < 2:
                time.sleep(WAIT_S * (i + 1))
        raise YtError(f"YouTube no contesta: {why}")

    @staticmethod
    def _raise(e):
        try:
            err = json.load(e).get("error", {})
        except (ValueError, AttributeError, OSError):
            err = {}
        reasons = {x.get("reason") for x in err.get("errors") or [] if isinstance(x, dict)}
        if e.code == 404:
            raise NotFound("No existe en YouTube")
        if e.code in (403, 429) and reasons & {"quotaExceeded", "dailyLimitExceeded", "rateLimitExceeded"}:
            raise QuotaError("Cupo diario de YouTube agotado; se renueva a las 9:00")
        if e.code < 500:
            raise YtError(f"YouTube rechaza la petición (HTTP {e.code}): {str(err.get('message') or '')[:200]}")

    def pages(self, resource, **params):
        token = None
        while True:
            d = self.get(resource, maxResults=50, **params, **({"pageToken": token} if token else {}))
            yield from d.get("items") or []
            token = d.get("nextPageToken")
            if not token:
                return

    def items(self, playlist):
        """[(id de vídeo, posición, canal, nombre del canal)] de una lista; None si no existe. Canal None = privado o borrado."""
        try:
            return [(i["contentDetails"]["videoId"], int(i["snippet"].get("position") or 0), i["snippet"].get("videoOwnerChannelId"),
                     i["snippet"].get("videoOwnerChannelTitle") or "")
                    for i in self.pages("playlistItems", part="snippet,contentDetails", playlistId=playlist)]
        except NotFound:
            return None

    def videos(self, ids):
        """{id: vídeo limpio} de los que existen y ya se pueden ver (un directo en marcha o un estreno pendiente, todavía no)."""
        ids, out = list(dict.fromkeys(ids)), {}
        for i in range(0, len(ids), 50):
            d = self.get("videos", part="snippet,contentDetails,status,liveStreamingDetails", id=",".join(ids[i:i + 50]), maxResults=50)
            for v in d.get("items") or []:
                c = clean_video(v)
                if c:
                    out[c["id"]] = c
        return out

    def channel(self, kind, value):
        d = self.get("channels", part="snippet,contentDetails", **({"forHandle": value} if kind == "handle" else {"id": value}))
        if not d.get("items"):
            raise NotFound("Ese canal no existe en YouTube")
        c = d["items"][0]
        return {"id": c["id"], "title": c["snippet"]["title"], "handle": c["snippet"].get("customUrl") or "",
                "thumb": ((c["snippet"].get("thumbnails") or {}).get("medium") or {}).get("url") or "",
                "uploads": c["contentDetails"]["relatedPlaylists"]["uploads"]}

    def playlist(self, pid):
        d = self.get("playlists", part="snippet", id=pid)
        if not d.get("items"):
            raise NotFound("Esa playlist no existe o es privada")
        s = d["items"][0]["snippet"]
        return {"id": pid, "title": s["title"], "channel": s["channelId"], "channel_title": s.get("channelTitle") or ""}


def clean_video(v):
    s, st = v.get("snippet") or {}, v.get("status") or {}
    dur = seconds((v.get("contentDetails") or {}).get("duration"))
    if not dur or s.get("liveBroadcastContent") in ("upcoming", "live"):
        return None
    return {"id": v["id"], "channel": s["channelId"], "channel_title": s.get("channelTitle") or "", "title": s.get("title") or "",
            "published": s.get("publishedAt") or "", "duration": dur, "embeddable": st.get("embeddable") is not False,
            "was_live": bool(v.get("liveStreamingDetails"))}


def kind_of(v, sets):
    """'video' | 'short' | 'live'. Mandan las listas; un estreno también trae datos de directo, así que ese dato solo se usa sin ellas."""
    i = v["id"]
    if i in sets["short"]:
        return "short"
    if i in sets["live"]:
        return "live"
    if i in sets["video"]:
        return "video"
    if v["was_live"]:
        return "live"
    return "short" if v["duration"] <= SHORT_FALLBACK_S or "#shorts" in v["title"].lower() else "video"


def read_channel(yt, cid, known=(), progress=lambda step: None):
    """Todo lo de un canal: {channel, videos: {id: vídeo con kind y members}, playlists: [{id, title, items: [(id, pos)], lost}],
    missing: ids de known que ya no están en YouTube}. known: los vídeos de este canal que ya se conocían."""
    ch = yt.channel("channel", cid)
    suf = cid[2:]
    progress("vídeos")
    up = yt.items(ch["uploads"]) or []
    got = {p: [x[0] for x in yt.items(p + suf) or []] for p in ("UULF", "UUSH", "UULV", "UUMO")}
    if got["UUMO"]:
        got.update({p: [x[0] for x in yt.items(p + suf) or []] for p in ("UUMS", "UUMV")})
    sets = {"video": set(got["UULF"]), "short": set(got["UUSH"]) | set(got.get("UUMS") or ()), "live": set(got["UULV"]) | set(got.get("UUMV") or ())}
    members = set(got["UUMO"]) - {x[0] for x in up}
    progress("playlists")
    pls, others = [], set()
    for p in yt.pages("playlists", part="snippet", channelId=cid):
        its, seen, lost = [], set(), 0
        for vid, pos, owner, _ in yt.items(p["id"]) or []:
            if vid in seen:                          # hay playlists con el mismo vídeo dos veces: vale la primera
                continue
            seen.add(vid)
            if owner is None:                        # privado o borrado
                lost += 1
                continue
            its.append((vid, pos))
            if owner != cid:
                others.add(vid)
        pls.append({"id": p["id"], "title": p["snippet"]["title"], "items": its, "lost": lost})
    progress("datos")
    mine = {x[0] for x in up} | set(got["UUMO"]) | {i for k in ("UULF", "UUSH", "UULV") for i in got[k]}
    in_pl = {i for p in pls for i, _ in p["items"]}
    ask = mine | in_pl | set(known)                  # known: los que faltan en las listas se preguntan uno a uno antes de darlos por perdidos
    vids = yt.videos(ask)
    for v in vids.values():
        v["kind"], v["members"] = kind_of(v, sets), v["id"] in members
    return {"channel": ch, "videos": vids, "playlists": pls, "missing": sorted(set(known) - set(vids))}
