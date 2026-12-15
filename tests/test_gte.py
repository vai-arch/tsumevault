#!/usr/bin/env python3
"""Tests de kifumaster/gte_leer.py con un Go to Everyone falso (servidor local).
    python tests/test_gte.py"""
import http.server, importlib.util, json, os, shutil, subprocess, sys, tempfile, threading

N = F = 0
def check(name, cond, extra=""):
    global N, F
    N += 1
    print(("PASS " if cond else "FAIL ") + name + ("" if cond or not extra else "  " + str(extra)[:700]))
    F += 0 if cond else 1

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TMP = tempfile.mkdtemp()
DATA = os.path.join(TMP, "data")
REQ = []
SITE = {
    "titles": [
        {"countryCode": "jp", "htmlFileName": "honinbo", "htmlFileHolding": 82, "htmlFileModified": "2026-12-11", "holding": 81, "winnerName": "Fukuoka Kotaro (7 dan)"},
        {"countryCode": "jp", "htmlFileName": "kisei", "htmlFileHolding": 51, "htmlFileModified": "2026-11-27", "holding": 50, "winnerName": "Shibano Toramaru (9 dan)"},
        {"countryCode": "jp", "htmlFileName": "okan", "htmlFileHolding": 68, "htmlFileModified": "2026-12-14", "holding": 67, "winnerName": "x"},
    ],
    "status": {},
    "robots": "User-Agent: *\nDisallow: /*.sgf$\nDisallow: /sgf/*\n",
}


class H(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        REQ.append(self.path)
        st = SITE["status"].get(self.path, 200)
        if self.path == "/robots.txt":
            body = SITE["robots"].encode()
        elif self.path == "/api/titles/":
            body = json.dumps(SITE["titles"]).encode()
        elif self.path in SITE.get("agenda", {}):
            body = SITE["agenda"][self.path]
        elif self.path.startswith("/news/"):
            body = f"<html><main><h2>{self.path}</h2></main></html>".encode()
        else:
            st, body = 404, b""
        self.send_response(st); self.end_headers(); self.wfile.write(body if st == 200 else b"")

    def log_message(self, *a):
        pass


srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
threading.Thread(target=srv.serve_forever, daemon=True).start()
TORNEOS = os.path.join(TMP, "gte_torneos.txt")
open(TORNEOS, "w", encoding="utf-8").write("# comentario\njp/honinbo = honinbo\njp/kisei = kisei   # seguido\nkr/nada = no-existe\n")
ENV = dict(os.environ, GTE_BASE=f"http://127.0.0.1:{srv.server_address[1]}", KIFU_DATA=DATA, GTE_TORNEOS=TORNEOS,
           KIFU_DELAY="0", KIFU_BACKOFF="0.01,0.01", PYTHONIOENCODING="utf-8")


AG = []


def run(*args):
    """Lanza gte_leer; REQ se queda con las peticiones de páginas y AG con las del calendario."""
    REQ.clear()
    p = subprocess.run([sys.executable, os.path.join(ROOT, "kifumaster", "gte_leer.py"), *args], env=ENV,
                       capture_output=True, text=True, encoding="utf-8")
    AG[:] = [r for r in REQ if r.startswith("/json/schedules/")]
    REQ[:] = [r for r in REQ if not r.startswith("/json/schedules/")]
    return p.returncode, p.stdout + p.stderr


def page(cc, code, ed):
    return os.path.join(DATA, "gte", cc, code, f"{ed}.html")


def state():
    return json.load(open(os.path.join(DATA, "gte", "estado.json"), encoding="utf-8"))


os.environ["KIFU_DATA"] = DATA                       # que el Log del módulo escriba en el temporal
spec = importlib.util.spec_from_file_location("gte", os.path.join(ROOT, "kifumaster", "gte_leer.py"))
gte = importlib.util.module_from_spec(spec); spec.loader.exec_module(gte)

# 1) robots.txt con comodines
r = gte.Robots(SITE["robots"] + "\nUser-Agent: otro\nDisallow: /\n")
check("robots: /x.sgf cerrado", not r.allowed("/kifu/jp/a.sgf"))
check("robots: /sgf/... cerrado", not r.allowed("/sgf/jp/82_honinbo.sgf"))
check("robots: /news/ abierto", r.allowed("/news/jp/honinbo/82/"))
check("robots: '$' ancla el final (/a.sgf?x abierto según la regla)", r.allowed("/a.sgf?x=1"))
check("robots: el grupo de otro agente no cuenta", r.allowed("/api/titles/"))
check("gte_torneos: lee país/código = slug con comentarios", gte.read_torneos(TORNEOS) == {("jp", "honinbo"): "honinbo", ("jp", "kisei"): "kisei", ("kr", "nada"): "no-existe"})

# 2) primera pasada: edición en curso + 1 anterior; solo torneos seguidos; nunca kifus
rc, out = run()
check("1.ª pasada: termina bien", rc == 0, out)
check("1.ª pasada: lee títulos, en curso y anterior de los dos seguidos",
      sorted(REQ) == sorted(["/robots.txt", "/api/titles/", "/news/jp/honinbo/82/", "/news/jp/honinbo/81/", "/news/jp/kisei/51/", "/news/jp/kisei/50/"]), REQ)
check("1.ª pasada: guarda el HTML", os.path.exists(page("jp", "honinbo", 81)) and "/news/jp/honinbo/82/" in open(page("jp", "honinbo", 82)).read())
check("1.ª pasada: no pide torneos no seguidos (okan)", not any("okan" in p for p in REQ))
check("1.ª pasada: avisa del que GtE no lista", "kr/nada (no-existe): GtE no lo lista" in out, out)
s = state()
check("estado: en curso, campeón y la anterior marcada cerrada", s["jp/honinbo"]["en_curso"] == 82 and s["jp/honinbo"]["campeon"].startswith("Fukuoka")
      and s["jp/honinbo"]["ediciones"]["81"].get("cerrada") and not s["jp/honinbo"]["ediciones"]["82"].get("cerrada"), s.get("jp/honinbo"))

# 3) segunda pasada sin cambios: nada que leer
rc, out = run()
check("sin cambios: solo robots y títulos", sorted(REQ) == ["/api/titles/", "/robots.txt"], REQ)

# 4) GtE marca el Honinbo como modificado: solo se relee esa edición en curso
SITE["titles"][0]["htmlFileModified"] = "2026-12-15"
rc, out = run()
check("modificado: relee solo el Honinbo 82", sorted(REQ) == ["/api/titles/", "/news/jp/honinbo/82/", "/robots.txt"], REQ)

# 5) empieza la edición 83: la 82 se lee una última vez y queda cerrada; la 83 se lee
SITE["titles"][0].update(htmlFileHolding=83, htmlFileModified="2027-01-10")
rc, out = run()
check("edición nueva: lee la 83 y una última vez la 82", sorted(REQ) == ["/api/titles/", "/news/jp/honinbo/82/", "/news/jp/honinbo/83/", "/robots.txt"], REQ)
s = state()
check("edición nueva: la 82 queda cerrada", s["jp/honinbo"]["ediciones"]["82"].get("cerrada") and s["jp/honinbo"]["en_curso"] == 83)
rc, out = run()
check("después: la 82 cerrada no se vuelve a pedir", sorted(REQ) == ["/api/titles/", "/robots.txt"], REQ)

# 6) --solo y --atras (en un torneo sin estado)
# calendario (/json/schedules): mes anterior, actual y tres siguientes en cada pasada; se guarda si es JSON válido
import datetime as _dt
check("agenda_months: del mes anterior a tres meses vista (cruza el año)",
      gte.agenda_months(_dt.date(2026, 12, 15)) == [(2026, 11), (2026, 12), (2027, 1), (2027, 2), (2027, 3)])
today = _dt.date.today()
mm = gte.agenda_months(today)
p_now, p_next = f"/json/schedules/{mm[1][0]}/{mm[1][1]:02d}.json", f"/json/schedules/{mm[2][0]}/{mm[2][1]:02d}.json"
SITE["agenda"] = {p_now: json.dumps([{"date": f"{today:%Y-%m}-20", "items": [{"name": "Kisei title match 1", "link": "/news/jp/kisei/51/"}]}]).encode(),
                  p_next: b"<html>no soy json</html>"}
rc, out = run()
ag = os.path.join(DATA, "gte", "agenda")
check("calendario: pide los 5 meses, guarda el que es JSON y salta el que no", rc == 0 and len(AG) == 5
      and os.path.exists(os.path.join(ag, f"{mm[1][0]}-{mm[1][1]:02d}.json")) and not os.path.exists(os.path.join(ag, f"{mm[2][0]}-{mm[2][1]:02d}.json"))
      and "no es el JSON esperado" in out, (AG, out[-400:]))
rc, out = run("--solo", "jp/kisei")
check("calendario: con --solo no se lee", AG == [])

shutil.rmtree(os.path.join(DATA, "gte"))
rc, out = run("--solo", "jp/kisei", "--atras", "3")
check("--solo --atras 3: solo el Kisei, en curso y 3 anteriores", sorted(p for p in REQ if p.startswith("/news/")) == ["/news/jp/kisei/48/", "/news/jp/kisei/49/", "/news/jp/kisei/50/", "/news/jp/kisei/51/"], REQ)
rc, out = run("--solo", "jp/nada")
check("--solo con un torneo que no está: avisa y sale con error", rc == 1 and "no está en gte_torneos.txt" in out, out)

# 7) 429 persistente: reintenta y para; 404: se salta
SITE["status"]["/news/jp/honinbo/83/"] = 404
rc, out = run("--solo", "jp/honinbo")
check("404: se salta sin romper", rc == 0 and "404 en /news/jp/honinbo/83/" in out, out)
SITE["status"]["/news/jp/honinbo/83/"] = 429
rc, out = run("--solo", "jp/honinbo")
check("429: reintenta (1 + 2) y se para", rc != 0 and REQ.count("/news/jp/honinbo/83/") == 3 and "se para" in out, (REQ, out))
SITE["status"].clear()

# 8) nunca kifus ni SGF, aunque se pidan
log = gte.Log()
f = gte.Fetcher(gte.Robots(""), log)
for bad in ("/kifu/jp/82_honinbo_lp_f_12", "/sgf/x", "/x/y.SGF"):
    try:
        f(bad); ok = False
    except SystemExit:
        ok = True
    check(f"nunca pide {bad}", ok)

srv.shutdown()
shutil.rmtree(TMP, ignore_errors=True)
print(f"\n{N - F}/{N} PASS" if not F else f"\n{F} FAIL de {N}")
sys.exit(1 if F else 0)
