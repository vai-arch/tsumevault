#!/usr/bin/env python3
"""tools/biblioteca_sync.py y server/books_store.py: dos ordenadores y un servidor de verdad (carpetas), con un ssh falso.
    python tests/test_biblioteca_sync.py"""
import json, os, shutil, sqlite3, subprocess, sys, tempfile, time

N = F = 0
def check(name, cond, extra=""):
    global N, F
    N += 1; F += 0 if cond else 1
    print(("PASS " if cond else "FAIL ") + name + ("" if cond or extra == "" else "  " + str(extra)[:900]))

if not shutil.which("bash"):
    print("(sin bash: se salta)"); sys.exit(0)
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TMP = tempfile.mkdtemp()
SRV, STORE = os.path.join(TMP, "srv"), os.path.join(ROOT, "server", "books_store.py")
SSH, LOG, CORTE = (os.path.join(TMP, x) for x in ("ssh.py", "ssh.log", "corte"))
# ssh falso: ejecuta la orden aquí. Si existe «corte», solo deja pasar esos bytes de la entrada (o de la salida) y falla.
with open(SSH, "w") as f:
    f.write(f"""import os,subprocess,sys
cmd=sys.argv[-1]; open({LOG!r},'a').write(cmd.split()[-1]+'\\n')
if os.path.exists({CORTE!r}):
    que,n=open({CORTE!r}).read().split(); n=int(n)
    if que=='red': sys.exit('ssh: connect: timed out')
    if cmd.endswith(que):
        if que=='recibir':
            p=subprocess.Popen(['bash','-c',cmd],stdin=subprocess.PIPE,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
            p.stdin.write(sys.stdin.buffer.read(n)); p.stdin.close(); p.wait()
        else:
            o=subprocess.run(['bash','-c',cmd],stdin=sys.stdin,capture_output=True).stdout; sys.stdout.buffer.write(o[:n]); sys.stdout.buffer.flush()
        sys.exit('Connection reset')
sys.exit(subprocess.run(['bash','-c',cmd]).returncode)
""")
ABIERTO = os.path.join(TMP, "calibre_abierto")
ENV = dict(os.environ, KIFU_SSH=f"{sys.executable} {SSH}", KIFU_HOST="falso", BIBLIOTECA_REMOTE=f"{sys.executable} {STORE}", TSUMEVAULT_BOOKS_DIR=SRV,
           BIBLIOTECA_CALIBRE_ABIERTO=ABIERTO, BIBLIOTECA_RESPUESTAS="1", PYTHONIOENCODING="utf-8")


def pc(quien, *args, respuesta="", **env):
    r = subprocess.run([sys.executable, os.path.join(ROOT, "tools", "biblioteca_sync.py"), *args], capture_output=True, text=True, encoding="utf-8",
                       input=respuesta + "\n", env=dict(ENV, TSUMEVAULT=os.path.join(TMP, quien), **env), timeout=120)
    return r.returncode, r.stdout + r.stderr


def bib(quien, *rel):
    return os.path.join(TMP, quien, "biblioteca", *rel)


def sql(quien, *q):
    c = sqlite3.connect(bib(quien, "metadata.db"))
    with c:
        for x in q:
            c.execute(*x) if isinstance(x, tuple) else c.execute(x)
    c.close()


def poner(quien, autor, titulo, i, datos):
    d = bib(quien, autor, f"{titulo} ({i})"); os.makedirs(d, exist_ok=True)
    open(os.path.join(d, titulo + ".pdf"), "wb").write(datos); open(os.path.join(d, "cover.jpg"), "wb").write(b"jpg" + datos[:9]); open(os.path.join(d, "metadata.opf"), "w").write(titulo)
    sql(quien, ("INSERT OR REPLACE INTO books VALUES(?,?,3)", (i, titulo)))


def arbol(base):
    out = {}
    for d, _, fs in os.walk(base):
        for n in fs:
            r = os.path.relpath(os.path.join(d, n), base).replace(os.sep, "/")
            if not r.startswith((".tsumevault", ".caltrash", "full-text")):
                out[r] = open(os.path.join(d, n), "rb").read()
    return out


def servidor():
    return arbol(os.path.join(SRV, "current") + "/")


def version():
    return int(os.path.basename(os.readlink(os.path.join(SRV, "current"))))


def corta(que=None, n=0):
    if que:
        open(CORTE, "w").write(f"{que} {n}")
    elif os.path.exists(CORTE):
        os.remove(CORTE)


try:
    # ── primera subida, desde el portátil ──
    os.makedirs(bib("lap"))
    sql("lap", "CREATE TABLE books(id INTEGER PRIMARY KEY, title TEXT, rating INT)", "CREATE TABLE preferences(k TEXT, v TEXT)")
    A, B, C = (os.urandom(300_000) for _ in range(3))
    poner("lap", "James Davies", "Tesuji", 10, A); poner("lap", "Toshiro Kageyama", "Lessons", 58, B); poner("lap", "Iñigo Ñandú", "Fuseki básico", 7, C)
    os.makedirs(bib("lap", ".caltrash", "b")); open(bib("lap", ".caltrash", "b", "viejo.pdf"), "w").write("x"); open(bib("lap", "full-text-search.db"), "w").write("x")
    c, o = pc("lap", "--simular")
    check("simular: dice lo que subiría y no toca nada", c == 0 and "Se subirían" in o and "3 libros" in o and not os.path.exists(os.path.join(SRV, "current")), o)
    corta("red"); c, o = pc("lap", "--subir"); corta()
    check("sin conexión: lo dice y no pasa nada", c == 2 and "timed out" in o, (c, o))
    corta("recibir", 500_000); c, o = pc("lap", "--subir"); corta()
    check("subida cortada: no se publica nada", c == 2 and not os.path.lexists(os.path.join(SRV, "current")) and len(os.listdir(os.path.join(SRV, "incoming"))) >= 1, (c, o))
    quedan = len(json.loads(subprocess.run([sys.executable, STORE, "faltan"], env=ENV, capture_output=True, text=True, input=json.dumps({"files": {"metadata.db": [1, "0" * 64]}})).stdout)["need"])
    ya = set(os.listdir(os.path.join(SRV, "incoming")))
    c, o = pc("lap", "--subir")
    check("se repite: sigue donde iba y queda todo", c == 0 and "versión 1 (3 libros)" in o and servidor() == arbol(bib("lap")), (c, o))
    check("no sube la papelera ni el índice de Calibre", not os.path.exists(os.path.join(SRV, "current", ".caltrash")) and not os.path.exists(os.path.join(SRV, "current", "full-text-search.db")))
    check("lo publicado sale de incoming", os.listdir(os.path.join(SRV, "incoming")) == [])
    c, o = pc("lap", "--subir"); check("sin cambios: al día", c == 0 and "al día (versión 1)" in o and version() == 1, o)

    # ── el PC, desde cero ──
    corta("enviar", 400_000); c, o = pc("pc", "--bajar"); corta()
    check("bajada cortada: aún no hay biblioteca a medias", c == 2 and arbol(bib("pc")) == {}, (c, o))
    c, o = pc("pc", "--bajar")
    check("PC nuevo: la trae entera", c == 0 and arbol(bib("pc")) == servidor(), (c, o))
    check("no deja restos", not os.path.exists(bib("pc", ".tsumevault_tmp")))

    # ── cambio en el PC → portátil ──
    sql("pc", "UPDATE books SET rating=5 WHERE id=10")
    c, o = pc("pc", "--bajar"); check("bajar con cambios sin subir: avisa y no los pisa", c == 0 and "sin subir" in o, (c, o))
    open(LOG, "w").close()
    c, o = pc("pc", "--subir"); check("cambia una nota: sube solo el catálogo", c == 0 and version() == 2 and "el catálogo" in o, (c, o))
    c, o = pc("lap", "--bajar"); check("el portátil la recibe", c == 0 and arbol(bib("lap")) == servidor() == arbol(bib("pc")), (c, o))

    # ── Calibre toca su base de datos sin que cambies nada ──
    sql("lap", "INSERT INTO preferences VALUES('columnas','ancho 300')"); open(bib("lap", "James Davies", "Tesuji (10)", "metadata.opf"), "w").write("otra copia")
    c, o = pc("lap", "--subir"); check("abrir y cerrar Calibre no cuenta como cambio", c == 0 and version() == 2 and "al día" in o, (c, o))
    sql("pc", "UPDATE books SET rating=4 WHERE id=58"); pc("pc", "--subir")
    c, o = pc("lap", "--bajar"); check("… ni provoca un conflicto", c == 0 and arbol(bib("lap")) == servidor() and version() == 3, (c, o))

    # ── renombrar: el servidor lo mueve, no se vuelve a subir ──
    os.rename(bib("lap", "James Davies", "Tesuji (10)"), bib("lap", "James Davies", "Tesuji - Elementary Go (10)"))
    sql("lap", "UPDATE books SET title='Tesuji - Elementary Go' WHERE id=10"); open(LOG, "w").close()
    c, o = pc("lap", "--subir")
    v3, v4 = (os.path.join(SRV, "versions", x, "James Davies") for x in ("000003", "000004"))
    check("cambiar el título: el PDF no viaja y no ocupa dos veces", c == 0 and "KB" in o and os.stat(os.path.join(v3, "Tesuji (10)", "Tesuji.pdf")).st_ino == os.stat(os.path.join(v4, "Tesuji - Elementary Go (10)", "Tesuji.pdf")).st_ino, o)
    c, o = pc("pc", "--bajar"); check("en el PC se mueve igual, sin carpeta vieja vacía", c == 0 and arbol(bib("pc")) == servidor() and not os.path.exists(bib("pc", "James Davies", "Tesuji (10)")), (c, o))
    # solo mayúsculas
    os.rename(bib("lap", "James Davies"), bib("lap", "James DAVIES")); sql("lap", "UPDATE books SET rating=1 WHERE id=10"); pc("lap", "--subir")
    c, o = pc("pc", "--bajar"); check("cambian solo las mayúsculas de una carpeta", c == 0 and "James DAVIES" in os.listdir(bib("pc")) and arbol(bib("pc")) == servidor(), (c, o))

    sys.path.insert(0, os.path.join(ROOT, "tools")); import biblioteca_sync as b
    b.BIB = os.path.join(TMP, "may"); os.makedirs(os.path.join(b.BIB, "Go SEIGEN", "Go On go (1)")); b.arreglar_mayusculas("Go Seigen/Go on Go (1)/x.pdf")
    check("(lo mismo en Windows, que no las distingue: se renombra)", os.listdir(b.BIB) == ["Go Seigen"] and os.listdir(os.path.join(b.BIB, "Go Seigen")) == ["Go on Go (1)"])

    # ── cambiar un PDF por otro (Copy-Item conserva la fecha) ──
    f = bib("lap", "Toshiro Kageyama", "Lessons (58)", "Lessons.pdf"); st = os.stat(f); open(f, "wb").write(B[:200_000]); os.utime(f, ns=(st.st_atime_ns, st.st_mtime_ns))
    c, o = pc("lap", "--subir"); check("PDF nuevo en un libro", c == 0 and "1 libro (Lessons)" in o and servidor()["Toshiro Kageyama/Lessons (58)/Lessons.pdf"] == B[:200_000], (c, o))
    pc("pc", "--bajar")

    # ── borrar un libro ──
    v = version(); shutil.rmtree(bib("lap", "Toshiro Kageyama")); sql("lap", "DELETE FROM books WHERE id=58")
    c, o = pc("lap", "--subir"); check("borrar: pregunta, y con Intro no sube", c == 3 and "- Lessons" in o and version() == v, (c, o))
    c, o = pc("lap", "--subir", respuesta="s"); check("con «s», se borra", c == 0 and version() == v + 1 and not any("Kageyama" in x for x in servidor()), (c, o))
    check("y queda en la versión anterior", os.path.exists(os.path.join(SRV, "versions", f"{v:06d}", "Toshiro Kageyama", "Lessons (58)", "Lessons.pdf")))
    c, o = pc("pc", "--bajar"); check("en el PC se quita también", c == 0 and arbol(bib("pc")) == servidor() and not os.path.exists(bib("pc", "Toshiro Kageyama")), (c, o))

    # ── conflicto ──
    sql("lap", "UPDATE books SET title='del portátil' WHERE id=7"); pc("lap", "--subir"); v = version()
    sql("pc", "UPDATE books SET title='del PC' WHERE id=7"); poner("pc", "Ma Xiaochun", "Stratagems", 80, C[:1000]); mio = arbol(bib("pc"))
    c, o = pc("pc", "--subir"); check("conflicto: para, y con Intro no toca nada", c == 3 and "CONFLICTO" in o and version() == v and arbol(bib("pc")) == mio, (c, o))
    c, o = pc("pc", "--bajar"); check("también al bajar", c == 3 and arbol(bib("pc")) == mio, (c, o))
    shutil.copytree(os.path.join(TMP, "pc"), os.path.join(TMP, "pc2"))
    c, o = pc("pc", "--subir", respuesta="s")
    g = os.path.join(TMP, "pc", "biblioteca_revisar", "_guardado"); g = os.path.join(g, os.listdir(g)[0])
    check("vale la del servidor: lo del PC se guarda", c == 0 and arbol(bib("pc")) == servidor() and version() == v and arbol(g)["metadata.db"] == mio["metadata.db"]
          and arbol(g)["Ma Xiaochun/Stratagems (80)/Stratagems.pdf"] == C[:1000], (c, o))
    c, o = pc("pc2", "--subir", respuesta="a")
    check("vale la de aquí: la del servidor queda guardada", c == 0 and version() == v + 1 and servidor() == mio and os.path.exists(os.path.join(SRV, "versions", f"{v:06d}", "metadata.db")), (c, o))
    pc("lap", "--bajar"); pc("pc", "--bajar"); check("y los demás la reciben", arbol(bib("lap")) == arbol(bib("pc")) == mio)

    # ── dos a la vez ──
    sys.path.insert(0, os.path.join(ROOT, "server")); os.environ["TSUMEVAULT_BOOKS_DIR"] = SRV
    import books_store as bs
    m = bs.manifest(bs.version()); d = {"base": m["version"], "host": "x", "files": m["files"]}
    ps = [subprocess.Popen([sys.executable, STORE, "publicar"], env=ENV, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True) for _ in range(4)]
    for p in ps: p.stdin.write(json.dumps(d)); p.stdin.close()
    rs = [json.loads(p.stdout.read()) for p in ps]
    check("cuatro publican a la vez sobre la misma versión: solo entra una", sum("version" in r for r in rs) == 1 and sum("conflict" in r for r in rs) == 3, rs)

    # ── bajada cortada al colocar los ficheros ──
    pc("lap", "--bajar"); pc("pc", "--bajar"); poner("lap", "Cho Chikun", "All About", 53, A[:5000]); poner("lap", "Cho Chikun", "All About 2", 54, A[:6000]); pc("lap", "--subir")
    antes = arbol(bib("pc")); bs_v = version()
    prog = (f"import sys,os;sys.path.insert(0,{os.path.join(ROOT, 'tools')!r});import biblioteca_sync as b\nn=[0];r=os.replace\n"
            "def corta(a,c):\n    if str(a).endswith('.part') and 'tsumevault_tmp' not in str(a):\n        n[0]+=1\n        if n[0]==3: os._exit(9)\n    r(a,c)\nb.os.replace=corta\nb.main(['--bajar'])")
    subprocess.run([sys.executable, "-c", prog], env=dict(ENV, TSUMEVAULT=os.path.join(TMP, "pc")), capture_output=True, stdin=subprocess.DEVNULL)
    check("(se cortó de verdad)", arbol(bib("pc")) not in (antes, servidor()))
    if os.name != "nt":
        import fcntl
        with open(bib("pc", ".tsumevault_lock"), "w") as l:
            fcntl.flock(l, fcntl.LOCK_EX); c, o = pc("pc", "--bajar")
        check("dos ventanas a la vez: la segunda se para", c == 3 and "otra ventana" in o, (c, o))
    c, o = pc("pc", "--bajar"); check("se relanza: termina, sin conflicto", c == 0 and arbol(bib("pc")) == servidor(), (c, o))

    # ── protecciones ──
    import io, tarfile
    t = io.BytesIO(); malo = "ab" * 32
    with tarfile.open(fileobj=t, mode="w") as tar:
        for n in (malo, "../../fuera"):
            i = tarfile.TarInfo(n); i.size = 4; tar.addfile(i, io.BytesIO(b"roto"))
    r = json.loads(subprocess.run([sys.executable, STORE, "recibir"], env=ENV, input=t.getvalue(), capture_output=True).stdout)
    check("un fichero que llega estropeado no se guarda", r["ok"] == 0 and len(r["bad"]) == 2 and not os.path.exists(os.path.join(SRV, "incoming", malo)), r)
    open(ABIERTO, "w").close(); c, o = pc("lap", "--subir"); os.remove(ABIERTO); check("Calibre abierto: no hace nada", c == 3 and "Calibre está abierto" in o, (c, o))
    os.rename(bib("lap", "metadata.db"), os.path.join(TMP, "db")); c, o = pc("lap", "--subir"); os.rename(os.path.join(TMP, "db"), bib("lap", "metadata.db"))
    check("carpeta sin catálogo: no se toca nada", c == 3 and "ya no está metadata.db" in o and version() == bs_v, (c, o))
    s = os.path.join(TMP, "srv_lleno.py"); open(s, "w").write(f"import sys;sys.path.insert(0,{os.path.join(ROOT, 'server')!r});import books_store as b;b.free=lambda:10**9;b.main()")
    poner("lap", "X", "Nuevo", 99, A); c, o = pc("lap", "--subir", BIBLIOTECA_REMOTE=f"{sys.executable} {s}"); check("si no cabe en el servidor, no sube", c == 3 and "no cabe" in o, (c, o))
    for mala in ("../fuera", "/etc/x", "a//b", "a\\b"):
        r = subprocess.run([sys.executable, STORE, "publicar"], env=ENV, capture_output=True, text=True, input=json.dumps({"base": bs_v, "files": {mala: [1, "0" * 64]}}))
        check(f"ruta peligrosa rechazada: {mala}", r.returncode != 0 and version() == bs_v)

    # ── 30 días ──
    viejo = json.load(open(os.path.join(SRV, "sustituidas.json"))); viejo = {k: t - 31 * 86400 if k <= "000003" else t for k, t in viejo.items()}; json.dump(viejo, open(os.path.join(SRV, "sustituidas.json"), "w"))
    c, o = pc("lap", "--subir"); vs = sorted(os.listdir(os.path.join(SRV, "versions")))
    check("a los 30 días se borran las versiones viejas, y solo esas", c == 0 and vs[0] == "000004" and len(vs) == version() - 3 and servidor() == arbol(bib("lap")), (vs, o))

    # ── biblioteca.bat: bajar, Calibre, subir ──
    cal = os.path.join(TMP, "calibre.py")
    open(cal, "w").write("import sqlite3,sys,os\nb=sys.argv[sys.argv.index('--with-library')+1]\nc=sqlite3.connect(os.path.join(b,'metadata.db'))\nprint('NOTA',c.execute('select rating from books where id=99').fetchone())\nc.execute('update books set rating=2 where id=99');c.commit()\n")
    c, o = pc("pc", BIBLIOTECA_CALIBRE=f"{sys.executable} {cal}")
    check("abrir: baja antes, y al cerrar Calibre sube", c == 0 and "NOTA (3,)" in o and version() == int(vs[-1]) + 1 and servidor() == arbol(bib("pc")), (c, o))
    corta("red"); c, o = pc("pc", BIBLIOTECA_CALIBRE=f"{sys.executable} {cal}"); corta()
    check("sin internet se abre igual", "Sin conexión" in o and "NOTA (2,)" in o, (c, o))
    c, o = pc("nuevo", BIBLIOTECA_CALIBRE="no-existe-calibre"); check("(ordenador sin biblioteca ni estado: la baja antes de abrir)", os.path.exists(bib("nuevo", "metadata.db")))

    # ── diario ──
    prog = f"import sys;sys.path.insert(0,{os.path.join(ROOT, 'kifumaster')!r});import diario;print('CODIGO',diario.biblioteca(print))"
    dia = lambda q: subprocess.run([sys.executable, "-c", prog], env=dict(ENV, TSUMEVAULT=os.path.join(TMP, q)), capture_output=True, text=True, encoding="utf-8").stdout
    pc("lap", "--bajar"); sql("lap", "UPDATE books SET rating=9 WHERE id=10"); pc("lap", "--subir")
    o = dia("pc"); check("diario: baja la versión nueva", "bajada la versión" in o and "CODIGO 0" in o and arbol(bib("pc")) == servidor(), o)
    sql("lap", "UPDATE books SET rating=8 WHERE id=10"); pc("lap", "--subir"); sql("pc", "UPDATE books SET rating=7 WHERE id=10"); mio = arbol(bib("pc"))
    o = dia("pc"); check("diario con conflicto: lo dice, no pregunta y sigue", "Biblioteca: conflicto" in o and "CODIGO 0" in o and arbol(bib("pc")) == mio, o)
    o = dia("sinbib"); check("diario donde no está la biblioteca: no la baja sin pedirlo", "no está en este ordenador" in o and "CODIGO 0" in o, o)

    # ── los .bat: con saltos de línea de Linux, cmd se come el principio de las órdenes ──
    bats = subprocess.run(["git", "-C", ROOT, "ls-files", "*.bat"], capture_output=True, text=True).stdout.split("\n")[:-1]
    r = subprocess.run(["git", "-C", ROOT, "check-attr", "eol", "--", *bats], capture_output=True, text=True).stdout
    check("todos los .bat salen de git con saltos de línea de Windows", len(bats) > 20 and r.count("eol: crlf") == len(bats), r[:300])

    # ── nada de esto en git ──
    r = subprocess.run(["git", "-C", ROOT, "ls-files", "biblioteca/*", "biblioteca_revisar/*", "*.pdf", "*metadata.db"], capture_output=True, text=True).stdout
    check("ni libros ni catálogo en git", r == "", r[:300])
finally:
    shutil.rmtree(TMP, ignore_errors=True)
print(f"\n{N - F} PASS / {F} FAIL")
sys.exit(1 if F else 0)
