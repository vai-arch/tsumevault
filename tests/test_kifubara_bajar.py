#!/usr/bin/env python3
"""Tests de kifumaster/kifubara_bajar.py con un kifubara falso (sin red ni Chrome).
    python tests/test_kifubara_bajar.py"""
import datetime, importlib.util, io, os, shutil, sys, tempfile, contextlib

N = F = 0
def check(name, cond, extra=""):
    global N, F
    N += 1
    print(("PASS " if cond else "FAIL ") + name + ("" if cond or not extra else "  " + str(extra)[:700]))
    F += 0 if cond else 1

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
spec = importlib.util.spec_from_file_location("kb", os.path.join(ROOT, "kifumaster", "kifubara_bajar.py"))
kb = importlib.util.module_from_spec(spec); spec.loader.exec_module(kb)

TMP = tempfile.mkdtemp()
LISTS, LEDGER = os.path.join(TMP, "lists"), os.path.join(TMP, "kifubara", "descargas.tsv")
gid = lambda i: f"{i:032x}"
uid = lambda i: f"{i:08x}-0000-4000-8000-{i:012x}"
SGF = lambda i: f"(;GM[1]PB[B{i}]PW[W{i}];B[pd])".encode()


def write_lists(spec):
    """spec: {carpeta: [números]} → kifubara.txt como los escribe kifubara_cruce.py."""
    shutil.rmtree(LISTS, ignore_errors=True)
    for folder, nums in spec.items():
        d = os.path.join(LISTS, *folder.split("/")); os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, "kifubara.txt"), "w", encoding="utf-8") as f:
            for i in nums:
                f.write(f"{gid(i)} https://kifubara.app/games/{uid(i)}  Negras{i} – Blancas{i}, 2026-01-0{i % 9 + 1}\n")


class Fake:
    """Responde por número de partida: por defecto un SGF; overrides {número: (estado, cuerpo)} o excepción."""
    def __init__(self, overrides=None):
        self.calls, self.over = [], overrides or {}
    def __call__(self, url):
        self.calls.append(url)
        i = int(url.rsplit("/", 2)[-2].split("-")[-1], 16)
        r = self.over.get(i, (200, SGF(i)))
        if isinstance(r, Exception):
            raise r
        return r


class Clock:
    def __init__(self, day):
        self.t = datetime.datetime.combine(day, datetime.time(10, 0))
    def __call__(self):
        return self.t
    def sleep(self, s):
        self.sleeps.append(s); self.t += datetime.timedelta(seconds=s)
    sleeps = None


def go(fetch, day=datetime.date(2026, 12, 12), **kw):
    c = Clock(day); c.sleeps = []
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        n = kb.run(fetch, sleep=c.sleep, now=c, lists=LISTS, ledger=LEDGER, log=print, **kw)
    return n, out.getvalue(), c.sleeps


def ledger():
    return kb.read_ledger(LEDGER)


def reset():
    if os.path.exists(LEDGER):
        os.remove(LEDGER)


# 1) Lectura de los kifubara.txt
write_lists({"meijin/2026": [1, 2], "honinbo/2025": [3]})
p = kb.pending(LISTS)
check("pending lee todas las líneas", len(p) == 3, p)
check("pending: id, uuid y carpeta", p[0][1] == gid(3) and p[0][2] == uid(3) and p[0][0].endswith(os.path.join("honinbo", "2025")), p[0])

# 2) Simular no pide nada ni escribe
f = Fake(); n, out, _ = go(f, simulate=True)
check("simular: no pide", f.calls == [] and n == 0)
check("simular: no escribe registro ni SGF", not os.path.exists(LEDGER) and not any(x.endswith(".sgf") for _, _, fs in os.walk(LISTS) for x in fs))
check("simular: lista lo que bajaría", out.count("bajaría") == 3, out)

# 3) Pasada normal: guarda, registra, espera entre peticiones y pide la URL /sgf correcta
f = Fake(); n, out, sleeps = go(f)
check("baja las 3", n == 3 and len(f.calls) == 3, out)
check("URL de SGF", f.calls[0] == f"https://kifubara.app/games/{uid(3)}/sgf", f.calls[0])
check("SGF guardado como <id>.sgf en su carpeta", open(os.path.join(LISTS, "meijin", "2026", gid(1) + ".sgf"), "rb").read() == SGF(1))
check("registro con 3 ok", [r[3] for r in ledger()] == ["ok"] * 3, ledger())
check("espera entre peticiones (2 esperas, 15-30 s)", len(sleeps) == 2 and all(15 <= s <= 30 for s in sleeps), sleeps)

# 4) Segunda pasada el mismo día: nada que pedir (ya están)
f = Fake(); n, out, _ = go(f)
check("lo bajado no se vuelve a pedir", f.calls == [] and n == 0, out)

# 5) Tope diario de 100, contando lo pedido antes en el día y también lo fallido
reset(); write_lists({"liga/2026": list(range(1, 131))})
f = Fake({5: (404, b"")}); n, out, _ = go(f, max_now=40)
check("--max 40: 40 peticiones", len(f.calls) == 40 and n == 39, out)
f = Fake(); n, out, _ = go(f)
check("mismo día: solo 60 más (100 en total, el 404 cuenta)", len(f.calls) == 60, (len(f.calls), out))
f = Fake(); n, out, _ = go(f)
check("tope alcanzado: ninguna más hoy", f.calls == [], out)
f = Fake(); n, out, _ = go(f, max_now=500)
check("--max no deja pasar de 100", f.calls == [])
f = Fake(); n, out, _ = go(f, day=datetime.date(2026, 12, 13))
check("al día siguiente sigue con las que quedan (130-100 = 30, el 404 no)", len(f.calls) == 30 and uid(5) not in "".join(f.calls), len(f.calls))
f = Fake(); n, out, _ = go(f, day=datetime.date(2026, 12, 14), retry=True)
check("--reintentar vuelve a pedir la del 404", len(f.calls) == 1 and uid(5) in f.calls[0], f.calls)

# 6) Paradas en seco
for name, over, state in (("429", (429, b""), "http 429"), ("503", (503, b""), "http 503"), ("403", (403, b""), "http 403"),
                          ("sesión caducada (HTML)", (200, b"<!doctype html><title>Login</title>"), "no es SGF"),
                          ("Chrome cerrado", ConnectionError("cerrado"), "error")):
    reset(); write_lists({"t/e": [1, 2, 3, 4]})
    f = Fake({2: over}); n, out, _ = go(f)
    check(f"{name}: para tras esa petición", len(f.calls) == 2 and n == 1 and "Parado" in out, (f.calls, out))
    check(f"{name}: queda en el registro", ledger()[-1][3] == state, ledger())
    f = Fake(); n, out, _ = go(f, day=datetime.date(2026, 12, 13))
    check(f"{name}: no es fallo de la partida, se vuelve a pedir otro día", uid(2) in f.calls[0] and len(f.calls) == 3, f.calls)

# 6b) Un error de red con «Call log» y cookies no se imprime entero
reset(); write_lists({"t/e": [1, 2]})
f = Fake({1: TimeoutError("APIRequestContext.get: connect ETIMEDOUT\nCall log:\n  - cookie: kifubara_session=SECRETO")}); n, out, _ = go(f)
check("error de red: sin cookies en pantalla", "SECRETO" not in out and "ETIMEDOUT" in out, out)
f = Fake({1: (403, b"")}); n, out, _ = go(f, day=datetime.date(2026, 12, 13))
check("403: sugiere iniciar sesión", "iniciado sesión" in out, out)

# 7) Tres fallos seguidos (404) paran
reset(); write_lists({"t/e": [1, 2, 3, 4, 5]})
f = Fake({1: (404, b""), 2: (404, b""), 3: (404, b"")}); n, out, _ = go(f)
check("3 fallos seguidos: para", len(f.calls) == 3 and "3 fallos seguidos" in out, out)

# 8) Nunca pisa un SGF puesto a mano y salta los que ya tienen SGF
reset(); write_lists({"t/e": [1, 2]})
d = os.path.join(LISTS, "t", "e"); open(os.path.join(d, gid(1) + ".sgf"), "wb").write(b"(;MANO[1])")
f = Fake(); n, out, _ = go(f)
check("salta la que ya tiene SGF", len(f.calls) == 1 and uid(2) in f.calls[0], f.calls)
check("el SGF puesto a mano sigue igual", open(os.path.join(d, gid(1) + ".sgf"), "rb").read() == b"(;MANO[1])")

# 9) SGF con espacios antes del ';' (como algunos de GoGoD) es válido
reset(); write_lists({"t/e": [7]})
f = Fake({7: (200, b"(\r\n;GM[1])")}); n, out, _ = go(f)
check("acepta '(' + salto de línea + ';'", n == 1, out)

# ── orden de prioridad desde el catálogo ──
import sqlite3
dbp, tp = os.path.join(TMP, "prio.db"), os.path.join(TMP, "prio_torneos.txt")
open(tp, "w", encoding="utf-8").write("Honinbo = honinbo ; seguido\nX = otro\nY = promover: otros-z ; seguido\n")
c = sqlite3.connect(dbp)
c.executescript("CREATE TABLE ar_editions (id INTEGER, tournament_slug TEXT); CREATE TABLE ar_games (id TEXT, edition_id INTEGER, date TEXT, nivel TEXT);"
                "INSERT INTO ar_editions VALUES (1,'honinbo'),(2,'otro'),(3,'otros-z');"
                "INSERT INTO ar_games VALUES ('a',2,'2026-12-01','titulo'),('b',1,'2025-01-01','preliminar'),('c',1,'2025-01-01','principal'),"
                "('d',1,'2026-06-01','titulo'),('e',3,'2020-01-01','principal');")
c.commit(); c.close()
pr = kb.priorities(dbp, tp)
check("prioridad: seguidos importantes (más reciente primero), seguidos preliminares, luego el resto",
      sorted("abcde", key=lambda x: pr[x]) == ["d", "c", "e", "b", "a"], sorted("abcde", key=lambda x: pr[x]))
check("sin archive.db, sin prioridades", kb.priorities(os.path.join(TMP, "no.db"), tp) == {})

# ── partidas de GoGoD en kifubara (antes de 1965: 1 al día) ──
kb.DATA = TMP
gc = sqlite3.connect(os.path.join(TMP, "archive.db"))
gc.executescript("CREATE TABLE ar_editions (id INTEGER, tournament_slug TEXT); CREATE TABLE ar_games (id TEXT, edition_id INTEGER, date TEXT, nivel TEXT);")
gc.executemany("INSERT INTO ar_games VALUES (?,1,?,'principal')", [(gid(21), "1962-01-01"), (gid(22), "1965-01-01"), (gid(23), "1990-05-05")])
gc.commit(); gc.close()
check("años desde el catálogo", kb.game_years() == {gid(21): 1962, gid(22): 1965, gid(23): 1990}, kb.game_years())
reset(); write_lists({"old-meijin/1st": [21], "x/y": [22, 23]})
f = Fake(); n, out, _ = go(f)
check("antes de 1965 (de GoGoD): la última y una sola", n == 3 and uid(21) in f.calls[-1] and "antes de 1965" in out, out)
LIMIT = b"<html><h1>Daily download limit reached</h1>Historical games (before 1965) from the GoGoD collection are limited...</html>"
reset(); write_lists({"x/y": [22, 23]})
f = Fake({22: (200, LIMIT)}); n, out, _ = go(f)
check("la página de límite de GoGoD no para la pasada ni se toma por sesión caducada", n == 1 and "Parado" not in out
      and [r[3] for r in ledger()] == ["límite gogod", "ok"], (out, ledger()))
reset(); write_lists({"x/y": [23]})
f = Fake({23: (200, b"<html>login</html>")}); n, out, _ = go(f)
check("otra página que no es SGF sí para (sesión caducada)", n == 0 and "Parado" in out, out)

# ── las limitadas: una al día, por turno y al final ──
D = lambda k: datetime.date(2026, 12, 12 + k)
reset(); write_lists({"x/y": [22, 23, 24, 25]}); L = {22: (429, LIMIT), 23: (429, LIMIT)}
f = Fake(L); n, out, _ = go(f, day=D(0)); check("día 0: se saltan dos y bajan las demás; no insiste con ninguna", n == 2 and len(f.calls) == 4 and "Quedan 2" in out, (f.calls, out))
f = Fake(); n, out, _ = go(f, day=D(0)); check("el mismo día no se piden más", f.calls == [] and "ya está gastada" in out, out)
f = Fake(); n, out, _ = go(f, day=D(1)); check("día 1: una sola", n == 1 and len(f.calls) == 1 and "Quedan 1" in out, (f.calls, out))
f = Fake(); n, out, _ = go(f, day=D(1)); check("día 1, otra pasada: ninguna", f.calls == [], out)
f = Fake(); n, out, _ = go(f, day=D(2)); check("día 2: la otra, y ya no queda ninguna", n == 1 and "Quedan 0" in out, out)
reset(); write_lists({"x/y": [22, 23]}); go(Fake({22: (429, LIMIT), 23: (429, LIMIT)}), day=D(0))
f = Fake(L); go(f, day=D(1)); a = f.calls; f = Fake(L); go(f, day=D(2)); check("si la rechaza, al día siguiente le toca a la otra", len(a) == len(f.calls) == 1 and a != f.calls, (a, f.calls))
reset(); write_lists({"x/y": [22]}); go(Fake({22: (429, LIMIT)}), day=D(0)); write_lists({"x/y": [22, 24, 25]})
f = Fake({24: (429, LIMIT)}); n, out, _ = go(f, day=D(1)); check("si la del día ya la gastó una nueva, no se pide la vieja", len(f.calls) == 2 and not any(uid(22) in u for u in f.calls), f.calls)
f = Fake(); n, out, _ = go(f, day=D(2), max_now=0); check("sin cupo no se pide", f.calls == [], out)

# ── 429: de la partida (GoGoD) o general ──
reset(); write_lists({"x/y": [22, 23]})
f = Fake({22: (429, LIMIT)}); n, out, _ = go(f)
check("429 que nombra GoGoD: se salta esa y sigue", n == 1 and "Parado" not in out and [r[3] for r in ledger()] == ["límite gogod", "ok"], (out, ledger()))
reset(); write_lists({"t/e": list(range(31, 37))}); est = {}
f = Fake({i: (429, LIMIT) for i in range(31, 36)}); n, out, _ = go(f, estado=est)
check("cinco de GoGoD seguidas y una normal: baja la normal", n == 1 and len(f.calls) == 6 and "Parado" not in out and not est, (f.calls, out))
reset(); write_lists({"t/e": list(range(31, 51))}); est = {}
f = Fake({i: (429, LIMIT) for i in range(31, 50)}); n, out, _ = go(f, estado=est)
check("diecinueve de GoGoD seguidas: tampoco para", n == 1 and len(f.calls) == 20 and "Parado" not in out and not est, (len(f.calls), out))
reset(); write_lists({"t/e": [31, 32]}); est = {}
f = Fake({31: (429, b"<html><head><title>x</title></head><body><h1>Daily download limit reached</h1><script>a()</script>Try again later</body></html>")}); n, out, _ = go(f, estado=est)
check("429 general: para, y el registro dice qué partida y qué contestó", len(f.calls) == 1 and est.get("pausa") and "Daily download limit reached Try again later" in out and uid(31) in out and "a()" not in out, out)
f = Fake(); est = {}; n, out, _ = go(f, estado=est); check("el mismo día no se le vuelve a preguntar", f.calls == [] and est.get("pausa") and "En pausa" in out, out)
f = Fake(); n, out, _ = go(f, day=datetime.date(2026, 12, 13)); check("al día siguiente, sí", len(f.calls) == 2, out)

shutil.rmtree(TMP, ignore_errors=True)
# TC: si kifubara se para, el programa acaba con error (antes daba 0 y la tarea parecía correcta)
kb.LISTS, kb.LEDGER = LISTS, LEDGER
kb.run.__kwdefaults__.update(lists=LISTS, ledger=LEDGER, sleep=lambda s: None)
for name, over, want in (("todo bien", {}, 0), ("corte de red en la primera", {1: OSError("cortada")}, 1), ("kifubara pide parar", {1: (429, b"")}, kb.PAUSA)):
    if os.path.exists(LEDGER): os.remove(LEDGER)
    write_lists({"honinbo/80": [1, 2]})
    kb.chrome_fetcher = lambda o=over: (Fake(o), type("P", (), {"stop": lambda self: None})())
    with contextlib.redirect_stdout(io.StringIO()):
        code = kb.main([])
    check(f"código de salida: {name} -> {want}", code == want, code)

print(f"\n{N - F}/{N} PASS" if not F else f"\n{F} FAIL de {N}")
sys.exit(1 if F else 0)
