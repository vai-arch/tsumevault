#!/usr/bin/env python3
"""Prueba previa de vídeos (tools/videos_probe.py) contra un YouTube simulado.  python tests/test_videos_probe.py"""
import contextlib, io, json, os, sys, tempfile, threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlparse

HERE = os.path.dirname(os.path.abspath(__file__))
FAILS = []
N = 0


def check(name, cond, extra=""):
    global N
    N += 1
    print(("PASS " if cond else "FAIL ") + name + (f"  {extra}" if extra and not cond else ""))
    if not cond:
        FAILS.append(name)


CLAVE = "AIzaPRUEBA_0123456789-abcdefghijklmnopq"
CID = "UCaaaaaaaaaaaaaaaaaaaaaa"
OTRO = "UCbbbbbbbbbbbbbbbbbbbbbb"
SUF = CID[2:]
NORMALES = [f"v{i:03d}" for i in range(120)]            # tres páginas
SHORTS, DIRECTOS, MIEMBROS = ["s1", "s2"], ["d1"], ["m1"]
DUR = {"s1": "PT45S", "s2": "PT3M20S", "d1": "PT4H", "m1": "PT20M", "v000": "PT2M59S", "v001": "PT1H1M1S"}
LISTAS = {"UU" + SUF: NORMALES + SHORTS + DIRECTOS + ["raro"], "UULF" + SUF: NORMALES, "UUSH" + SUF: SHORTS,
          "UULV" + SUF: DIRECTOS, "UUMO" + SUF: MIEMBROS,
          "PL1": NORMALES[:10] + ["ajeno1"], "PL2": NORMALES[5:20] + ["borrado"]}
ESTADO = {"fallos": 0, "cupo_tras": None, "llamadas": 0, "claves": set(), "urls": []}


def item(v, pl):
    sn = {"title": "T " + v, "description": "x" * 500, "resourceId": {"videoId": v}, "thumbnails": {"medium": {"url": "m"}, "maxres": {"url": "g"}}}
    if v != "borrado":
        sn["videoOwnerChannelId"] = OTRO if v.startswith("ajeno") else CID
    return {"id": pl + v, "snippet": sn, "contentDetails": {"videoId": v}, "status": {"privacyStatus": "public"}}


def video(v):
    d = {"id": v, "snippet": {"title": "T " + v, "description": "y" * 500, "channelId": CID}, "contentDetails": {"duration": DUR.get(v, "PT30M")},
         "status": {"embeddable": v != "v002"}}
    if v in DIRECTOS:
        d["liveStreamingDetails"] = {"actualEndTime": "2026-01-01T00:00:00Z"}
    return d


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def out(self, code, obj):
        b = json.dumps(obj).encode()
        self.send_response(code); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)

    def err(self, code, reason):
        self.out(code, {"error": {"code": code, "message": "mensaje " + reason, "errors": [{"reason": reason}]}})

    def do_GET(self):
        u = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        ESTADO["llamadas"] += 1; ESTADO["claves"].add(self.headers.get("X-Goog-Api-Key")); ESTADO["urls"].append(self.path)
        if ESTADO["fallos"]:
            ESTADO["fallos"] -= 1
            return self.err(503, "backendError")
        if ESTADO["cupo_tras"] is not None and ESTADO["llamadas"] > ESTADO["cupo_tras"]:
            return self.err(403, "quotaExceeded")
        if self.headers.get("X-Goog-Api-Key") != CLAVE:
            return self.err(400, "badRequest")
        rec = u.path.strip("/")
        if rec == "channels":
            if q["forHandle"] != "@bueno":
                return self.out(200, {"items": []})
            return self.out(200, {"items": [{"id": CID, "snippet": {"title": "Canal bueno"}, "contentDetails": {"relatedPlaylists": {"uploads": "UU" + SUF}}}]})
        if rec == "playlists":
            return self.out(200, {"items": [{"id": p, "snippet": {"title": "Lista " + p}} for p in ("PL1", "PL2")]})
        if rec == "playlistItems":
            xs = LISTAS.get(q["playlistId"])
            if xs is None:
                return self.err(404, "playlistNotFound")
            i = int(q.get("pageToken") or 0)
            d = {"items": [item(v, q["playlistId"]) for v in xs[i:i + 50]]}
            if i + 50 < len(xs):
                d["nextPageToken"] = str(i + 50)
            return self.out(200, d)
        if rec == "videos":
            ids = q["id"].split(",")
            if len(ids) > 50:
                return self.err(400, "tooMany")
            return self.out(200, {"items": [video(v) for v in ids if v != "raro"]})
        self.err(404, "x")


srv = HTTPServer(("127.0.0.1", 0), H)
threading.Thread(target=srv.serve_forever, daemon=True).start()
tmp = tempfile.mkdtemp()
kf = os.path.join(tmp, "clave.txt")
os.environ.update(VIDEOS_API=f"http://127.0.0.1:{srv.server_port}/", VIDEOS_OUT=os.path.join(tmp, "out"), VIDEOS_KEY_FILE=kf, VIDEOS_ESPERA="0")
sys.path.insert(0, os.path.join(HERE, "..", "tools"))
import videos_probe as vp  # noqa: E402


def run(*args, **estado):
    ESTADO.update(fallos=0, cupo_tras=None, llamadas=0, claves=set(), urls=[])
    ESTADO.update(estado)
    b = io.StringIO()
    with contextlib.redirect_stdout(b):
        c = vp.main(list(args))
    return c, b.getvalue()


# ── puras ──
check("duración", [vp.segundos(x) for x in ("PT1H2M3S", "PT45S", "P1DT1S", "P0D", "PT3M", "", None, "x")] == [3723, 45, 86401, 0, 180, None, None, None])

# ── clave ──
c, o = run("@bueno")
check("sin fichero de clave: lo dice y no llama", c == 2 and "No encuentro la clave" in o and ESTADO["llamadas"] == 0)
open(kf, "w").write('"' + CLAVE + '"')
c, o = run("@bueno")
check("clave con comillas: avisa sin enseñarla", c == 2 and "no tiene buena pinta" in o and CLAVE not in o and ESTADO["llamadas"] == 0)
open(kf, "w", encoding="utf-8-sig").write(CLAVE + "\r\n")   # como la guarda el Bloc de notas

# ── canal completo ──
c, o = run("@bueno")
r_txt = open(os.path.join(tmp, "out", "informe.txt"), encoding="utf-8").read()
m = json.load(open(os.path.join(tmp, "out", "muestra.json"), encoding="utf-8"))
check("termina bien", c == 0, o)
check("la clave va en la cabecera", ESTADO["claves"] == {CLAVE})
check("la clave no sale en URL, pantalla ni ficheros", all(CLAVE not in x for x in [o, r_txt, json.dumps(m)] + ESTADO["urls"]))
check("unidades = llamadas", f"TOTAL: {ESTADO['llamadas']} unidades" in r_txt, r_txt[-80:])
yt = vp.YouTube(CLAVE)
r, _ = vp.leer_canal(yt, "@bueno", log=lambda *a: None)
check("todas las páginas", r["subidas"] == 124 and r["ocultas"] == {"UULF": 120, "UUSH": 2, "UULV": 1, "UUMO": 1}, r)
check("subida sin tipo", r["sin_tipo"] == ["raro"] and r["dos_tipos"] == [])
check("solo miembros fuera de subidas", r["miembros_en_subidas"] == 0 and r["fuera_de_subidas"]["UUMO"] == 1)
check("short largo y vídeo corto", r["shorts_largos"] == ["s2"] and r["cortos_no_short"] == ["v000"])
check("directos", r["directos_sin_lista"] == [] and r["lista_directos_sin_datos"] == 0)
check("sin datos", r["sin_datos"] == ["raro"])
check("no incrustable", r["no_incrustables"] == ["v002"])
check("playlists: sin ninguna, de otros y borrados", (r["sin_playlist"], r["de_otros"], r["perdidos"]) == (100, 1, 1), r)
check("horas solo de los vídeos normales", r["horas"] == round((118 * 1800 + 179 + 3661) / 3600, 1), r["horas"])
check("muestra recortada", all(len(v["snippet"]["description"]) <= 80 for v in m["@bueno"]["videos"]) and "maxres" not in json.dumps(m))
check("muestra: hay un vídeo de otro canal y uno borrado",
      {"ajeno1", "borrado"} <= {i["contentDetails"]["videoId"] for p in m["@bueno"]["playlists"] for i in p["items"]})

# ── fallos ──
guard = LISTAS.pop("UULV" + SUF)
c, o = run("@bueno")
check("lista oculta que no existe: se dice y sigue", c == 0 and "directos NO EXISTE" in o and "directos que no están en su lista: 1" in o, o)
LISTAS["UULV" + SUF] = guard
c, o = run("@bueno", fallos=2)
check("dos errores pasajeros: reintenta", c == 0)
c, o = run("@bueno", fallos=3)
check("tres seguidos: lo dice", c == 1 and "no contesta" in o and "HTTP 503" in o, o)
c, o = run("@malo", "@bueno")
check("un canal que no existe no impide los demás", c == 1 and "No existe el canal @malo" in o and "Canal bueno" in o)
c, o = run("@bueno", "@bueno", cupo_tras=20)
check("cupo agotado: para, con lo leído guardado", c == 2 and "cupo diario" in o and "TOTAL" in o, o)
n = ESTADO["llamadas"]
check("cupo agotado: no insiste", n == 21, n)
open(kf, "w").write("B" * 39)
c, o = run("@bueno")
check("clave rechazada: enseña el motivo", c == 1 and "HTTP 400" in o and "mensaje badRequest" in o, o)

print(f"\n{N - len(FAILS)}/{N} PASS" + ("" if not FAILS else "  FALLAN: " + ", ".join(FAILS)))
sys.exit(1 if FAILS else 0)
