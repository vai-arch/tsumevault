#!/usr/bin/env python3
"""Copia de seguridad de los vídeos de la biblioteca en este PC (docs/WORKPLAN_VIDEOS.md, entrega 3).

    python tools/videos_copiar.py            copia lo que falta, hasta el tope del día
    python tools/videos_copiar.py --max 3    como mucho 3 vídeos en esta pasada
    python tools/videos_copiar.py --ver      solo enseña qué falta; no descarga nada
    python tools/videos_copiar.py --auto     la tarea diaria: deja el registro en videos/videos_copiar.log

Pregunta al servidor qué vídeos quieren copia y no la tienen, los descarga con yt-dlp de uno en uno (720p como mucho, en AV1
si existe, y siempre con el sonido original), comprueba cada uno, lo guarda en <carpeta>/<canal>/<playlist>/<fecha> <título> [id].mkv
y avisa al servidor. La playlist es la primera de las elegidas que lo tiene; si no está en ninguna, _Sueltos. Junto a las carpetas
deja una lista por playlist (<playlist>.m3u8) que se abre con VLC y sigue el orden del curso. No convierte nada y no borra nunca una copia. Si las comprimes con otro programa, en el mismo sitio y con el
mismo nombre (.mkv), la siguiente pasada apunta el tamaño y el códec nuevos. Si se corta, la próxima vez sigue.
Configuración de cada PC en videos/videos_copiar.ini. Solo usa la biblioteca estándar, más yt-dlp y ffmpeg instalados."""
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
import time
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
from informe import Informe  # noqa: E402
from mejorar_analisis import Copia, Fallo  # noqa: E402

BASE = os.environ.get("VIDEOS_BASE") or os.path.join(ROOT, "videos")      # la variable, solo para las pruebas
INI, EJEMPLO = os.path.join(BASE, "videos_copiar.ini"), os.path.join(ROOT, "videos_copiar.ejemplo.ini")
REGISTRO, TEMP, HOY = os.path.join(BASE, "videos_copiar.log"), os.path.join(BASE, "temp"), os.path.join(BASE, "videos_copiar_hoy.json")
MARCA = ".tsumevault_copias"       # en la carpeta de las copias: si falta, el disco no está conectado o la ruta ha cambiado
SUELTOS = "_Sueltos"                # carpeta de los que no están en ninguna playlist elegida
CARPETAS = ".tsumevault_carpetas.json"      # qué carpeta es de cada playlist: si YouTube le cambia el nombre, sigue siendo la misma
PUERTO_UNICO = 47322               # ocupado mientras se copia: evita dos a la vez
SEGUIDOS = 3                       # fallos seguidos que hacen pensar en yt-dlp y no en los vídeos
PC = os.environ.get("VIDEOS_PC") or socket.gethostname()

# Qué significa cada mensaje de yt-dlp. El orden importa: lo que para la pasada va primero.
PARAR = [(r"not a bot|HTTP Error 429|Too Many Requests|rate.?limited", "YouTube pide parar un rato. Sigo mañana"),
         (r"getaddrinfo|Name or service not known|Temporary failure in name|Network is unreachable|No route to host", "No hay conexión con YouTube")]
IMPOSIBLE = [(r"members.only|Join this channel|members on level", "Solo para miembros del canal"),
             (r"confirm your age|age.restricted|inappropriate for some users", "Pide iniciar sesión para confirmar la edad"),
             (r"Private video|video is private", "Es privado"),
             (r"has been removed|no longer available|account.*terminated|Video unavailable|not available in your country", "Ya no está disponible en YouTube"),
             (r"requires payment|Premium members", "Es de pago")]


# ── Configuración ──
def crear_ini():
    os.makedirs(BASE, exist_ok=True)
    shutil.copyfile(EJEMPLO, INI)
    print(f"He creado {INI}\nRevisa la carpeta de las copias (pueden ocupar cientos de GB), guárdalo y vuelve a lanzar el .bat.")
    if os.name == "nt":
        os.startfile(INI)  # noqa: S606 — se abre en el Bloc de notas


def leer_ini():
    cp = configparser.ConfigParser(interpolation=None, delimiters=("=",))
    cp.optionxform = str
    cp.read(INI, encoding="utf-8-sig")             # el Bloc de notas puede guardar con BOM
    otro = configparser.ConfigParser(interpolation=None)
    otro.read(os.path.join(ROOT, "mejorar_analisis.ini"), encoding="utf-8-sig")
    g = lambda s, k, d="": cp.get(s, k, fallback="").strip().strip('"') or d  # noqa: E731
    o = lambda k: otro.get("servidor", k, fallback="").strip().strip('"')  # noqa: E731
    try:
        cfg = {"carpeta": os.path.abspath(os.path.join(ROOT, g("copias", "carpeta", os.path.join(BASE, "copias")))), "max": max(0, int(g("copias", "max_dia", "20"))),
               "libre": max(0.0, float(g("copias", "libre_gb", "20").replace(",", "."))), "altura": int(g("copias", "altura", "720")), "pausa": max(0, int(g("copias", "pausa", "15"))),
               "canales": {k.strip().lower(): int(v) for k, v in (cp.items("canales") if cp.has_section("canales") else [])}}
    except ValueError:
        raise Fallo(f"Hay un valor que tendría que ser un número en {INI}")
    if any(not 144 <= h <= 4320 for h in [cfg["altura"], *cfg["canales"].values()]):
        raise Fallo(f"La altura tiene que ser una resolución, como 720 ({INI})")
    cfg["url"] = (g("servidor", "url") or o("url") or "https://tsumevault.duckdns.org").rstrip("/")
    cfg["clave"] = g("servidor", "clave") or o("clave") or os.environ.get("TSUMEVAULT_TOKEN", "").strip()
    return cfg


def programas():
    """yt-dlp, ffmpeg y ffprobe. winget los deja en una carpeta que una ventana antigua o la tarea programada pueden no tener en el PATH."""
    links = os.path.join(os.environ.get("LOCALAPPDATA", ""), "Microsoft", "WinGet", "Links")
    if os.environ.get("LOCALAPPDATA") and os.path.isdir(links) and links not in os.environ["PATH"].split(os.pathsep):
        os.environ["PATH"] += os.pathsep + links
    p = {n: os.environ.get("VIDEOS_" + n.upper().replace("-", "")) or shutil.which(n) for n in ("yt-dlp", "ffmpeg", "ffprobe")}
    if not p["yt-dlp"]:
        raise Fallo("No encuentro yt-dlp. Instálalo con:  winget install yt-dlp.yt-dlp")
    if not p["ffmpeg"] or not p["ffprobe"]:
        raise Fallo("No encuentro ffmpeg, que hace falta para unir la imagen y el sonido:  winget install yt-dlp.FFmpeg")
    return p


# ── Servidor ──
def pedir(cfg, ruta, body=None):
    h = {"Content-Type": "application/json", "User-Agent": "videos_copiar"}
    if cfg["clave"]:
        h["X-Auth-Token"] = cfg["clave"]
    try:
        with urllib.request.urlopen(urllib.request.Request(cfg["url"] + ruta, None if body is None else json.dumps(body).encode(), h), timeout=40) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        if e.code in (401, 403):
            raise Fallo(f"El servidor pide la clave: ponla en «clave», en {INI}")
        if e.code == 404 and body is None:
            raise Fallo("El servidor todavía no tiene la biblioteca de vídeos: hay que desplegarlo antes")
        raise Fallo(f"El servidor ha respondido {e.code} a {ruta}", e.code)
    except (OSError, ValueError) as e:
        raise Fallo(f"No hay conexión con {cfg['url']}: {e}")


# ── Ficheros ──
def limpio(texto, tope):
    """Un nombre válido en Windows: sin \\ / : * ? " < > |, sin emojis raros de control y sin punto ni espacio al final."""
    t = re.sub(r'[\\/:*?"<>|\x00-\x1f\u200b-\u200f\ufeff]', " ", texto)
    t = re.sub(r"\s+", " ", t).strip()[:tope].rstrip(". ") or "sin nombre"
    return "_" + t if re.fullmatch(r"(?i)(con|prn|aux|nul|com\d|lpt\d)(\..*)?", t) else t


def destino(v, org=None):
    sub = org.carpeta(v) if org else None
    return "/".join([limpio(v["channel"] or "sin canal", 60), *([sub] if sub else []), f"{(v['pub'] or '')[:10] or 'sin fecha'} {limpio(v['title'], 110)} [{v['id']}].mkv"])


def en_disco(carpeta):
    """{id: ruta relativa} de lo que ya hay: una copia hecha cuyo aviso no llegó al servidor no se descarga otra vez."""
    out = {}
    for d, _, fs in os.walk(carpeta):
        for f in fs:
            m = re.search(r"\[([\w-]{5,20})\]\.mkv$", f)
            if m:
                out[m.group(1)] = os.path.relpath(os.path.join(d, f), carpeta).replace("\\", "/")
    return out


class Orden:
    """Una carpeta por playlist elegida, dentro de la de su canal, y una lista .m3u8 al lado de cada una."""

    def __init__(self, raiz, listas):
        self.raiz, self.listas, self.nombres = raiz, listas, {}
        try:
            with open(os.path.join(raiz, CARPETAS), encoding="utf-8") as f:
                d = json.load(f)
            self.nombres = {str(k): str(v) for k, v in d.items()} if isinstance(d, dict) else {}
        except (OSError, ValueError):
            pass
        antes = dict(self.nombres)
        for p in listas:
            if p["id"] not in self.nombres:
                base, n = limpio(p["title"], 50), 1
                usados = {v.lower() for k, v in self.nombres.items() if k in {q["id"] for q in listas if q["ch"] == p["ch"]}} | {SUELTOS.lower()}
                nombre = base
                while nombre.lower() in usados:      # dos playlists del canal con el mismo nombre
                    n += 1
                    nombre = f"{base} ({n})"
                self.nombres[p["id"]] = nombre
        if self.nombres != antes:
            escribir(os.path.join(raiz, CARPETAS), json.dumps(self.nombres, ensure_ascii=False, indent=1))
        self.de = {}                              # (canal, vídeo) → carpeta: la primera de sus playlists elegidas
        for p in listas:
            for i in p["items"]:
                self.de.setdefault((p["ch"], i), self.nombres[p["id"]])

    def carpeta(self, v):
        return self.de.get((v["ch"], v["id"]), SUELTOS)

    def colocar(self, cfg, copias):
        """Lleva a su carpeta lo que está en la raíz del canal o en _Sueltos. Lo que ya está en la de una playlist no se toca."""
        n = 0
        for k in copias:
            p = k["file"].split("/")
            if p[0] != limpio(k["channel"] or "sin canal", 60) or len(p) not in (2, 3) or (len(p) == 3 and p[1] != SUELTOS):
                continue                              # en la de una playlist, o donde lo hayas puesto tú
            rel = "/".join([p[0], self.carpeta(k), p[-1]])
            if rel == k["file"]:
                continue
            de, a = os.path.join(self.raiz, *p), os.path.join(self.raiz, *rel.split("/"))
            if not os.path.isfile(de):
                continue
            try:
                if os.path.exists(a):
                    raise OSError("ya hay otro con ese nombre")
                os.makedirs(os.path.dirname(a), exist_ok=True)
                os.rename(de, a)
            except OSError as e:                      # abierto en el reproductor, por ejemplo: otro día
                print(f"  No he podido moverlo a su carpeta ({e}): {k['file']}")
                continue
            pedir(cfg, "/videos/copy", {"id": k["id"], "status": "moved", "file": rel, "pc": PC})
            k["file"], n = rel, n + 1
        if n:
            print(f"Ordenados en su carpeta: {n}")

    def hacer_listas(self, copias):
        """<canal>/<playlist>.m3u8, en el orden de la playlist, con las copias que haya, estén en la carpeta que estén."""
        por = {k["id"]: k for k in copias}
        for p in self.listas:
            ks = [por[i] for i in p["items"] if i in por]
            if not ks:
                continue
            canal = limpio(p["channel"] or "sin canal", 60)
            li = ["#EXTM3U"]
            for k in ks:
                t = k["file"].split("/")
                li += [f"#EXTINF:{int(k['dur'] or 0)},{re.sub(chr(10) + '|' + chr(13), ' ', k['title'])}", "./" + "/".join(t[1:]) if t[0] == canal else "../" + k["file"]]
            try:
                os.makedirs(os.path.join(self.raiz, canal), exist_ok=True)
                escribir(os.path.join(self.raiz, canal, self.nombres[p["id"]] + ".m3u8"), "\n".join(li) + "\n")
            except OSError as e:
                print(f"  No he podido escribir la lista de {p['title']}: {e}")


def escribir(ruta, texto):
    """Solo si cambia, y de una vez."""
    try:
        with open(ruta, encoding="utf-8") as f:
            if f.read() == texto:
                return
    except (OSError, UnicodeDecodeError):
        pass
    with open(ruta + ".tmp", "w", encoding="utf-8", newline="\n") as f:
        f.write(texto)
    os.replace(ruta + ".tmp", ruta)


def mis_copias(cfg):
    return pedir(cfg, "/videos/copies?view=pc&pc=" + urllib.request.quote(PC))


def preparar_carpeta(cfg, prog):
    """Comprueba que la carpeta es la de siempre, dice al servidor qué copias ya no están o se han comprimido con otro programa y
    ordena por playlists. Devuelve el Orden."""
    c, marca = cfg["carpeta"], os.path.join(cfg["carpeta"], MARCA)
    d = mis_copias(cfg)
    suyas = d["copies"]
    if not os.path.exists(marca):
        if suyas:
            raise Fallo(f"En {c} no están las copias de este PC ({len(suyas)}). ¿Falta conectar el disco, o has cambiado «carpeta»?\n"
                        f"Si las has movido, lleva también el fichero {MARCA}.")
        try:
            os.makedirs(c, exist_ok=True)
            with open(marca, "w", encoding="utf-8") as f:
                f.write("Copias de los vídeos de TsumeVault. No borres este fichero: videos_copiar.bat lo usa para saber que el disco está conectado.\n")
        except OSError as e:
            raise Fallo(f"No puedo escribir en {c}: {e}")
    faltan, otras, disco = [], [], None
    for k in suyas:                               # en otra carpeta (movido a mano, o un corte al ordenar): se apunta dónde está
        if "lists" in d and not os.path.isfile(os.path.join(c, k["file"])):
            disco = en_disco(c) if disco is None else disco
            if k["id"] in disco:
                pedir(cfg, "/videos/copy", {"id": k["id"], "status": "moved", "file": disco[k["id"]], "pc": PC})
                k["file"] = disco[k["id"]]
    for k in suyas:
        f = os.path.join(c, k["file"])
        if not os.path.isfile(f):
            faltan.append(k)
        elif os.path.getsize(f) != k["size"]:
            otras.append((k, f))
    for k, f in otras:                            # mismo nombre y otro tamaño: si sigue siendo ese vídeo entero, se apunta cómo es ahora
        size = os.path.getsize(f)
        try:
            datos = comprobar(prog, f, pedir(cfg, "/videos/video?id=" + k["id"]))
        except Mal as e:
            if time.time() - os.path.getmtime(f) < 3600:
                print(f"  Lo está cambiando otro programa; lo miro en la próxima pasada: {k['file']}")
            else:
                print(f"⚠ Ha cambiado y ya no vale ({e}): {k['file']}")
                faltan.append(k)
            continue
        pedir(cfg, "/videos/copy", {"id": k["id"], "status": "ok", "converted": True, "file": k["file"], "size": size, "pc": PC, **datos})
        print(f"Comprimido: {k['file']} · {gb(k['size'])} → {gb(size)}")
    if len(faltan) > max(5, len(suyas) // 2):
        raise Fallo(f"Faltan {len(faltan)} de las {len(suyas)} copias de {c}. Son demasiadas para seguir: míralo antes.")
    for k in faltan:
        pedir(cfg, "/videos/copy", {"id": k["id"], "status": "lost"})
        print(f"⚠ No está o no vale: {k['file']}. Si el vídeo sigue en la biblioteca, se vuelve a copiar.")
    fuera = {k["id"] for k in faltan}
    suyas = [k for k in suyas if k["id"] not in fuera]
    if "lists" not in d:                          # servidor sin actualizar: se copia como antes y se ordena otro día
        print("El servidor todavía no manda las playlists: no ordeno las carpetas.")
        return None
    org = Orden(c, d["lists"])
    org.colocar(cfg, suyas)
    org.hacer_listas(suyas)
    return org


def hoy_llevo(suma=0, parar=None):
    """Cuántos se han copiado hoy y si YouTube ha pedido parar."""
    dia, d = time.strftime("%Y-%m-%d"), {}
    try:
        with open(HOY, encoding="utf-8") as f:
            d = json.load(f)
    except (OSError, ValueError):
        pass
    if d.get("dia") != dia:
        d = {"dia": dia, "n": 0, "parar": None}
    if suma or parar:
        d["n"] += suma
        d["parar"] = parar or d["parar"]
        with open(HOY, "w", encoding="utf-8") as f:
            json.dump(d, f)
    return d


# ── Un vídeo ──
class Parar(Fallo):
    """Hay que dejar la pasada, sin culpa del vídeo."""


class Mal(Exception):
    """Este vídeo no ha salido. imposible: no tiene sentido reintentarlo."""

    def __init__(self, msg, imposible=False):
        super().__init__(msg)
        self.imposible = imposible


def orden(prog, v, altura):
    """Imagen hasta esa altura (yt-dlp prefiere AV1 si la resolución es la misma) y el mejor sonido, que pone delante el idioma original."""
    return [prog["yt-dlp"], "--ignore-config", "--no-playlist", "--no-warnings", "--newline", "--retries", "5", "--socket-timeout", "30",
            "-f", f"bv[height<={altura}]+ba/b[height<={altura}]/bv+ba/b", "--merge-output-format", "mkv", "--remux-video", "mkv",
            "-o", os.path.join(TEMP, "%(id)s.%(ext)s"), "--force-overwrites", "--continue",
            "--print-to-file", "after_move:%(.{id,format_id,language,vcodec,acodec,height,width})j", os.path.join(TEMP, v["id"] + ".json"),
            "--print-to-file", "after_move:%(formats.:.{format_id,language,language_preference,acodec})j", os.path.join(TEMP, v["id"] + ".formatos.json"),
            "https://www.youtube.com/watch?v=" + v["id"]]


def descargar(prog, v, altura, auto):
    for f in glob.glob(os.path.join(glob.escape(TEMP), v["id"] + "*.json")):
        os.remove(f)
    lineas, p = [], subprocess.Popen(orden(prog, v, altura), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace")
    try:
        for li in p.stdout:
            li = li.rstrip()
            if li.startswith("[download]") and "%" in li:
                if not auto:
                    print("\r  " + li[11:].strip()[:70].ljust(70), end="", flush=True)
            elif li:
                lineas.append(li)
    finally:
        if p.poll() is None and sys.exc_info()[0]:
            p.kill()
        p.wait()
    if not auto:
        print("\r" + " " * 72 + "\r", end="")
    if p.returncode == 0:
        return
    err = "\n".join(x for x in lineas if "ERROR" in x) or "\n".join(lineas[-3:])
    for pat, msg in PARAR:
        if re.search(pat, err, re.I):
            raise Parar(msg)
    for pat, msg in IMPOSIBLE:
        if re.search(pat, err, re.I):
            raise Mal(msg, True)
    raise Mal(re.sub(r"^ERROR:\s*(\[\w+\]\s*)?([\w-]+:\s*)?", "", err.split("\n")[-1])[:250] or f"yt-dlp ha acabado con el código {p.returncode}")


def comprobar(prog, ruta, v):
    """Que se abre, tiene imagen y sonido, dura lo que debe y se puede leer hasta el final."""
    r = subprocess.run([prog["ffprobe"], "-v", "error", "-show_entries", "format=duration:stream=codec_type,codec_name,width,height", "-of", "json", ruta], capture_output=True, text=True, encoding="utf-8", errors="replace")
    try:
        d = json.loads(r.stdout)
        im = next(s for s in d["streams"] if s["codec_type"] == "video")
        so = next((s for s in d["streams"] if s["codec_type"] == "audio"), None)
        dur = float(d["format"]["duration"])
    except (ValueError, KeyError, StopIteration):
        raise Mal("El fichero descargado no se puede abrir")
    if not so:
        raise Mal("Se ha descargado sin sonido")
    if abs(dur - v["dur"]) > max(5, v["dur"] * 0.01):
        raise Mal(f"Dura {dur:.0f} s y tendría que durar {v['dur']} s")
    if subprocess.run([prog["ffmpeg"], "-v", "error", "-xerror", "-sseof", "-10", "-i", ruta, "-f", "null", "-"], capture_output=True).returncode:
        raise Mal("El final del vídeo está dañado")
    return {"duration_s": round(dur, 2), "vcodec": im["codec_name"], "acodec": so["codec_name"], "width": im.get("width"), "height": im.get("height")}


def idioma(vid):
    """Idioma del sonido descargado. Mal si YouTube ofrecía otra pista marcada como la original (los doblajes automáticos)."""
    try:
        with open(os.path.join(TEMP, vid + ".json"), encoding="utf-8") as f:
            d = json.loads(f.read().strip().split("\n")[-1])
        with open(os.path.join(TEMP, vid + ".formatos.json"), encoding="utf-8") as f:
            fs = [x for x in json.loads(f.read().strip().split("\n")[-1]) or [] if (x.get("acodec") or "none") != "none"]
    except (OSError, ValueError):
        return None
    pref = {x["format_id"]: x.get("language_preference") if x.get("language_preference") is not None else -1 for x in fs}
    mio = [pref[i] for i in str(d.get("format_id") or "").split("+") if i in pref]
    if mio and max(pref.values()) > max(mio):
        raise Mal("Se ha descargado un doblaje y no el sonido original")
    lang = d.get("language")
    return lang if lang and lang != "NA" else None


def copiar(cfg, prog, v, ya, auto, org):
    """Copia un vídeo y avisa al servidor. Devuelve el tamaño y si hubo que descargarlo."""
    rel, bajar = ya.get(v["id"]), True
    if rel:
        try:
            datos, bajar, lang = comprobar(prog, os.path.join(cfg["carpeta"], rel), v), False, None
        except Mal:
            rel = None                            # estaba a medias o dañado: se sustituye por la nueva
    if bajar:
        descargar(prog, v, cfg["canales"].get((v["channel"] or "").lower(), cfg["altura"]), auto)
        tmp = os.path.join(TEMP, v["id"] + ".mkv")
        if not os.path.isfile(tmp):
            raise Mal("yt-dlp ha terminado sin dejar el fichero")
        datos, lang, rel = comprobar(prog, tmp, v), idioma(v["id"]), destino(v, org)
        fin = os.path.join(cfg["carpeta"], *rel.split("/"))
        os.makedirs(os.path.dirname(fin), exist_ok=True)
        shutil.move(tmp, fin + ".part")           # puede ser otro disco: hasta el final no tiene su nombre
        os.replace(fin + ".part", fin)
        for f in glob.glob(os.path.join(glob.escape(TEMP), v["id"] + "*")):
            os.remove(f)
    size = os.path.getsize(os.path.join(cfg["carpeta"], *rel.split("/")))
    pedir(cfg, "/videos/copy", {"id": v["id"], "status": "ok", "file": rel, "size": size, "language": lang, "pc": PC, **datos})
    return size, bajar


# ── La pasada ──
def dura(s):
    s = int(s)
    return f"{s // 3600} h {s % 3600 // 60} min" if s >= 3600 else f"{s // 60} min" if s >= 60 else f"{s} s"


def gb(b):
    return f"{b / 2 ** 30:.1f} GB" if b >= 2 ** 30 else f"{b / 2 ** 20:.0f} MB"


def pasada(cfg, tope, auto, inf):
    """inf: el aviso al servidor de cómo ha ido (TC)."""
    candado = socket.socket()
    try:
        candado.bind(("127.0.0.1", PUERTO_UNICO))
    except OSError:
        inf.calla()
        raise Fallo("Ya se están copiando vídeos en este PC")
    try:
        prog = programas()
        org = preparar_carpeta(cfg, prog)
        os.makedirs(TEMP, exist_ok=True)
        for f in glob.glob(os.path.join(glob.escape(TEMP), "*")):         # restos de descargas que no se retomaron
            if time.time() - os.path.getmtime(f) > 7 * 86400:
                os.remove(f)
        d = hoy_llevo()
        if d["parar"]:
            raise Fallo(f"{d['parar']} (ha pasado hoy)")
        tope = max(0, cfg["max"] - d["n"]) if tope is None else tope
        r = pedir(cfg, "/videos/copies?view=pending&limit=200")
        if not r["total"]:
            print("Todo copiado: no falta ningún vídeo.")
            inf.bien("todo copiado")
            return 0
        if not tope:
            print(f"Hoy ya se han copiado {d['n']}, el tope del día. Quedan {r['total']}.")
            inf.bien(f"{d['n']} vídeos hoy, quedan {r['total']}")
            return 0
        vs = r["videos"][:tope]
        print(f"Faltan {r['total']} vídeos" + (f"; hoy, {len(vs)}" if len(vs) < r["total"] else ""), flush=True)
        ya = en_disco(cfg["carpeta"])
        hechos = mal = seguidos = total = 0
        fallos = []
        t0, aviso = time.monotonic(), None
        for i, v in enumerate(vs, 1):
            libre = shutil.disk_usage(cfg["carpeta"]).free
            if libre < cfg["libre"] * 2 ** 30:
                aviso = f"Quedan {gb(libre)} libres en el disco de las copias, menos de los {cfg['libre']:g} GB que pide videos_copiar.ini"
                break
            print(f"{i}/{len(vs)} · {v['channel']} · {v['title']} · {dura(v['dur'])}", flush=True)
            bajado = True
            try:
                size, bajado = copiar(cfg, prog, v, ya, auto, org)
                if bajado:
                    hoy_llevo(1)
                hechos, total, seguidos = hechos + 1, total + size, 0
                print(f"  {gb(size)}" + ("" if bajado else " · ya estaba en el disco"), flush=True)
            except Parar as e:
                hoy_llevo(parar=str(e) if "mañana" in str(e) else None)
                aviso = str(e)
                break
            except Mal as e:
                pedir(cfg, "/videos/copy", {"id": v["id"], "status": "error", "error": str(e), "impossible": e.imposible, "pc": PC})
                print(f"  ⚠ {e}" + ("" if e.imposible else ". Se reintentará otro día"), flush=True)
                fallos.append(f"{v['title']}: {e}")
                mal, seguidos = mal + 1, 0 if e.imposible else seguidos + 1
                if seguidos == SEGUIDOS:
                    aviso = f"{SEGUIDOS} fallos seguidos: probablemente YouTube ha cambiado y hay que actualizar yt-dlp:\n  winget upgrade yt-dlp.yt-dlp"
                    break
            if bajado and i < len(vs):
                time.sleep(cfg["pausa"])
        if hechos and org:
            org.hacer_listas(mis_copias(cfg)["copies"])
        print(f"Hecho: {hechos} copiados ({gb(total)}) en {dura(time.monotonic() - t0)}" + (f", {mal} con problemas" if mal else "") + f". Quedan {max(0, r['total'] - hechos - mal)}.")
        cuenta = f"{hechos} vídeo{'s' if hechos != 1 else ''} ({gb(total)}), quedan {max(0, r['total'] - hechos - mal)}"
        if aviso:
            print("⚠ " + aviso)
            inf.mal(aviso.split("\n")[0].rstrip(":"), "\n".join([cuenta, *aviso.split("\n")[1:], *fallos]))
        elif mal:
            inf.aviso(f"{cuenta}, {mal} con problemas", "\n".join(fallos))
        else:
            inf.bien(cuenta)
        return 1 if aviso or mal else 0
    finally:
        candado.close()


def ver(cfg):
    r = pedir(cfg, "/videos/copies?view=pending&limit=200")
    for v in r["videos"]:
        print(f"{v['channel']} · {v['title']} · {dura(v['dur'])}")
    s = sum(v["dur"] for v in r["videos"])
    print(f"Faltan {r['total']} vídeos" + (f". Los {len(r['videos'])} primeros" if r["total"] > len(r["videos"]) else "") + (f" son {dura(s)}: unos {gb(s / 3600 * 300 * 2 ** 20)} a 720p" if s else ""))
    return 0


def main():
    for s in (sys.stdout, sys.stderr):
        s.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description="Copia en este PC los vídeos de la biblioteca")
    ap.add_argument("--max", type=int, help="como mucho, estos vídeos en esta pasada (por defecto, lo que quede del tope del día)")
    ap.add_argument("--ver", action="store_true", help="solo enseña lo que falta")
    ap.add_argument("--auto", action="store_true", help="tarea diaria: copia la salida en videos/videos_copiar.log")
    a = ap.parse_args()
    if a.auto and os.path.isdir(BASE):
        with open(REGISTRO, "w", encoding="utf-8") as f:
            fuera, sys.stdout = sys.stdout, Copia(sys.stdout, f)
            try:
                print(time.strftime("%Y-%m-%d %H:%M"))
                return lanza(a)
            finally:
                sys.stdout = fuera
    return lanza(a)


def lanza(a):
    if not os.path.isfile(INI):
        if a.auto:
            print(f"Falta {INI}: lanza videos_copiar.bat a mano una vez")
            with Informe("videos", True) as inf:
                inf.mal("falta la configuración: lanza videos_copiar.bat a mano una vez")
            return 1
        crear_ini()
        return 0
    try:
        if a.ver:
            return ver(leer_ini())
        try:
            cfg, mal = leer_ini(), None
        except Fallo as e:
            cfg, mal = {}, e
        with Informe("videos", a.auto, cfg.get("url"), cfg.get("clave")) as inf:
            if mal:
                raise mal
            return pasada(cfg, None if a.max is None else max(0, a.max), a.auto, inf)
    except Fallo as e:
        print(f"\n⚠ {e}")
        return 1
    except KeyboardInterrupt:
        print("\nCancelado. Lo que estaba a medias se retoma la próxima vez.")
        return 1


if __name__ == "__main__":
    sys.exit(main())
