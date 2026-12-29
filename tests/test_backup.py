#!/usr/bin/env python3
"""BK1: pruebas de server/backup_db.sh (el script real, sobre una BD de prueba).

Necesita bash, sqlite3, gzip y GNU date: se ejecuta en Linux (el VPS o un contenedor).
"""
import gzip, os, shutil, sqlite3, subprocess, sys, tempfile
from datetime import date, timedelta

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(os.path.dirname(HERE), "server", "backup_db.sh")
FAILS = []


def check(name, cond, extra=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  {extra}" if extra and not cond else ""))
    if not cond:
        FAILS.append(name)


def run(db, bdir, day, pstate=None):
    env = dict(os.environ, TSUMEVAULT_DB=db, TSUMEVAULT_BACKUP_DIR=bdir, BACKUP_DATE=day,
               TSUMEVAULT_PLAYER_STATE=pstate or PSTATE, TSUMEVAULT_ARCHIVE_DIR=ARCH, TSUMEVAULT_KIFUDATA=KDATA, TSUMEVAULT_VIDEOS_DIR=VDIR, TSUMEVAULT_BOOKS_DIR=LDIR)
    return subprocess.run(["bash", SCRIPT], env=env, capture_output=True, text=True)


def names(bdir, sub, prefix="tsumeVault_"):
    p = os.path.join(bdir, sub)
    return sorted(n for n in os.listdir(p) if n.startswith(prefix)) if os.path.isdir(p) else []


# Herramientas que usa el script: sin ellas no se puede probar (p. ej. en Windows). Se dice
# claramente qué falta en vez de caerse con un error confuso a mitad de la prueba.
_missing = [t for t in ("bash", "sqlite3", "gzip", "date") if shutil.which(t) is None]
if not _missing and subprocess.run(["date", "-u", "-d", "2026-12-06", "+%u"], capture_output=True, text=True).stdout.strip() != "7":
    _missing.append("GNU date")
if _missing:
    print("SALTADO: faltan " + ", ".join(_missing) + " (este test se ejecuta en Linux: el VPS o un contenedor)")
    print("RESULTADO BACKUP: SALTADO")
    sys.exit(0)

tmp = tempfile.mkdtemp(prefix="bk1_")
PSTATE = os.path.join(tmp, "player_state.json")
PSTATE_TXT = '{"studied": {"lesson_1": "2026-12-01T10:00:00Z"}, "recorded": {}}'
with open(PSTATE, "w", encoding="utf-8") as _fh:
    _fh.write(PSTATE_TXT)
KDATA = os.path.join(tmp, "kifudata")                    # ratings semanales de goratings
os.makedirs(os.path.join(KDATA, "goratings"))
open(os.path.join(KDATA, "goratings", "lista_2026-11-30.html"), "w").write("<html>ratings</html>")
VDIR = os.path.join(tmp, "videos")                       # biblioteca de vídeos
LDIR = os.path.join(tmp, "books")                        # lo leído de cada libro
ARCH = os.path.join(tmp, "archive")                      # lo hecho a mano en el archivo de partidas
os.makedirs(ARCH)
for _n, _t in (("arreglos.json", '{"arreglos": []}'), ("audit_ack.json", "{}"), ):
    open(os.path.join(ARCH, _n), "w").write(_t)
os.makedirs(os.path.join(ARCH, "fotos"))
for _n, _t in (("fotos/Q123.jpg", "jpg"),):
    open(os.path.join(ARCH, _n), "w").write(_t)
try:
    db = os.path.join(tmp, "tsumeVault.db")
    con = sqlite3.connect(db)
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("CREATE TABLE attempts (id INTEGER PRIMARY KEY, result TEXT)")
    con.executemany("INSERT INTO attempts (result) VALUES (?)", [("correct",)] * 500)
    con.commit()   # conexión abierta durante la copia, como el servidor en marcha
    bdir = os.path.join(tmp, "backups")

    # ── copia diaria correcta (miércoles) ──
    r = run(db, bdir, "2026-12-02")
    check("una copia normal termina bien", r.returncode == 0 and "OK tsumeVault_2026-12-02.db.gz" in r.stdout, r.stdout + r.stderr)
    f = os.path.join(bdir, "daily", "tsumeVault_2026-12-02.db.gz")
    out = os.path.join(tmp, "restored.db")
    ok = False
    if os.path.exists(f):
        with gzip.open(f) as g, open(out, "wb") as o:
            shutil.copyfileobj(g, o)
        c2 = sqlite3.connect(out)
        ok = c2.execute("PRAGMA integrity_check").fetchone()[0] == "ok" and c2.execute("SELECT COUNT(*) FROM attempts").fetchone()[0] == 500
        c2.close()
    check("la copia se descomprime, pasa integrity_check y tiene los datos", ok)
    check("un miércoles que no es día 1 no crea semanal ni mensual", names(bdir, "weekly") == [] and names(bdir, "monthly") == [])
    check("no quedan temporales", [n for n in os.listdir(bdir) if n.startswith(".tmp")] == [])
    import tarfile
    af = os.path.join(bdir, "daily", "archivo_manual_2026-12-02.tar.gz")
    check("archivo: arreglos y avisos marcados copiados (el año de corte no existe: no pasa nada)",
          os.path.exists(af) and sorted(tarfile.open(af).getnames()) == ["arreglos.json", "audit_ack.json", "fotos", "fotos/Q123.jpg"] and "archivo_manual_2026-12-02.tar.gz" in r.stdout, r.stdout)
    gf = os.path.join(bdir, "daily", "goratings_2026-12-02.tar.gz")
    check("goratings: las páginas semanales de ratings, copiadas", os.path.exists(gf)
          and tarfile.open(gf).getnames() == ["goratings", "goratings/lista_2026-11-30.html"] and "goratings_2026-12-02.tar.gz" in r.stdout, r.stdout)
    pf = os.path.join(bdir, "daily", "player_state_2026-12-02.json.gz")
    check("SR1: se copia player_state.json y se descomprime idéntico",
          os.path.exists(pf) and gzip.open(pf).read().decode("utf-8") == PSTATE_TXT
          and "player_state_2026-12-02.json.gz" in r.stdout, r.stdout)

    check("vídeos: si no hay biblioteca, ni copia ni aviso", names(bdir, "daily", "videos_") == [] and "AVISO" not in r.stdout, r.stdout)
    os.makedirs(VDIR)
    vdb = os.path.join(VDIR, "videos.db")
    vcon = sqlite3.connect(vdb)
    os.makedirs(LDIR); lcon = sqlite3.connect(os.path.join(LDIR, "books.db")); lcon.execute("CREATE TABLE state (uuid TEXT, page INT)"); lcon.execute("INSERT INTO state VALUES ('u', 34)"); lcon.commit(); lcon.close()
    vcon.execute("PRAGMA journal_mode=WAL"); vcon.execute("CREATE TABLE library (video_id TEXT)"); vcon.executemany("INSERT INTO library VALUES (?)", [("x",)] * 30); vcon.commit()
    r = run(db, bdir, "2026-12-03")
    vf = os.path.join(bdir, "daily", "videos_2026-12-03.db.gz")
    if os.path.exists(vf):
        with gzip.open(vf) as g, open(out, "wb") as o:
            shutil.copyfileobj(g, o)
    c2 = sqlite3.connect(out)
    check("vídeos: copia en caliente con sus datos", os.path.exists(vf) and "videos_2026-12-03.db.gz" in r.stdout and c2.execute("SELECT COUNT(*) FROM library").fetchone()[0] == 30, r.stdout)
    c2.close(); vcon.close()
    lf = os.path.join(bdir, "daily", "libros_2026-12-03.db.gz")
    if os.path.exists(lf):
        with gzip.open(lf) as g, open(out, "wb") as o:
            shutil.copyfileobj(g, o)
    check("libros: copia de lo leído, aparte de la de vídeos", os.path.exists(lf) and "libros_2026-12-03.db.gz" in r.stdout and sqlite3.connect(out).execute("SELECT page FROM state").fetchall() == [(34,)], r.stdout)
    for x in ("", "-wal", "-shm"):
        if os.path.exists(vdb + x):
            os.remove(vdb + x)
    open(vdb, "w").write("esto no es una base de datos" * 100)
    r = run(db, bdir, "2026-12-04")
    check("libros: se copia aunque falle la de vídeos", "libros_2026-12-04.db.gz" in names(bdir, "daily", "libros_"), r.stdout)
    check("vídeos: si su BD está rota, avisa y lo demás se copia igual", r.returncode == 0 and "AVISO: la copia de" in r.stdout and names(bdir, "daily", "videos_") == ["videos_2026-12-03.db.gz"]
          and "tsumeVault_2026-12-04.db.gz" in names(bdir, "daily") and [n for n in os.listdir(bdir) if n.startswith(".tmp")] == [], r.stdout + r.stderr)
    os.remove(vdb)

    # ── domingo y día 1: enlaces duros a la diaria ──
    run(db, bdir, "2026-12-06")   # domingo
    run(db, bdir, "2026-11-01")   # domingo y día 1
    wk = names(bdir, "weekly"); mo = names(bdir, "monthly")
    check("los domingos se enlaza en weekly/", wk == ["tsumeVault_2026-11-01.db.gz", "tsumeVault_2026-12-06.db.gz"], str(wk))
    check("el día 1 se enlaza en monthly/", mo == ["tsumeVault_2026-11-01.db.gz"], str(mo))
    a = os.stat(os.path.join(bdir, "daily", "tsumeVault_2026-12-06.db.gz"))
    b = os.stat(os.path.join(bdir, "weekly", "tsumeVault_2026-12-06.db.gz"))
    check("la semanal es un enlace duro de la diaria (no ocupa espacio extra)", a.st_ino == b.st_ino and a.st_nlink == 2)
    check("SR1: player_state también va a weekly/ y monthly/",
          names(bdir, "weekly", "player_state_") == ["player_state_2026-11-01.json.gz", "player_state_2026-12-06.json.gz"]
          and names(bdir, "monthly", "player_state_") == ["player_state_2026-11-01.json.gz"],
          f"{names(bdir, 'weekly', 'player_state_')} {names(bdir, 'monthly', 'player_state_')}")

    # ── rotación: 400 días seguidos ──
    shutil.rmtree(bdir)
    d0 = date(2025, 10, 1)
    for i in range(400):
        r = run(db, bdir, (d0 + timedelta(days=i)).isoformat())
        if r.returncode != 0:
            break
    last = (d0 + timedelta(days=399)).isoformat()
    check("400 días seguidos sin errores", r.returncode == 0, r.stdout + r.stderr)
    dl, wk, mo = names(bdir, "daily"), names(bdir, "weekly"), names(bdir, "monthly")
    check("rotación: 7 diarias, las más recientes", len(dl) == 7 and dl[-1] == f"tsumeVault_{last}.db.gz", str(dl))
    check("rotación: 8 semanales (todas domingo)", len(wk) == 8
          and all(date.fromisoformat(n[11:21]).isoweekday() == 7 for n in wk), str(wk))
    check("rotación: 12 mensuales (todas día 1)", len(mo) == 12 and all(n[19:21] == "01" for n in mo), str(mo))
    pd, pw, pm = (names(bdir, x, "player_state_") for x in ("daily", "weekly", "monthly"))
    check("SR1: rotación de player_state: 7/8/12, emparejadas con las de la BD",
          [n[13:23] for n in pd] == [n[11:21] for n in dl] and [n[13:23] for n in pw] == [n[11:21] for n in wk]
          and [n[13:23] for n in pm] == [n[11:21] for n in mo], f"{pd} {pw} {pm}")

    # ── SR1: sin player_state.json (instalación nueva) el backup de la BD sigue ──
    r = run(db, bdir, "2026-12-30", pstate=os.path.join(tmp, "no_existe.json"))
    check("SR1: sin player_state.json -> la BD se copia igual, con aviso y sin fichero de progreso",
          r.returncode == 0 and "AVISO" in r.stdout and os.path.exists(os.path.join(bdir, "daily", "tsumeVault_2026-12-30.db.gz"))
          and not os.path.exists(os.path.join(bdir, "daily", "player_state_2026-12-30.json.gz")), r.stdout + r.stderr)
    for sub in ("daily",):
        for n in os.listdir(os.path.join(bdir, sub)):
            if "2026-12-30" in n: os.remove(os.path.join(bdir, sub, n))

    # ── copia corrupta: no se guarda y las buenas quedan intactas ──
    before = {s: names(bdir, s) for s in ("daily", "weekly", "monthly")}
    bad = os.path.join(tmp, "bad.db")
    with open(bad, "wb") as fh:
        fh.write(b"SQLite format 3\x00" + os.urandom(8192))
    r = run(bad, bdir, "2027-01-03")   # domingo
    after = {s: names(bdir, s) for s in ("daily", "weekly", "monthly")}
    check("una BD corrupta hace fallar el backup (código de error)", r.returncode != 0, r.stdout)
    check("con la BD corrupta no se guarda nada y las copias buenas siguen", after == before)
    check("con la BD corrupta no quedan temporales", [n for n in os.listdir(bdir) if n.startswith(".tmp")] == [])

    # ── BD legible pero inconsistente (índice roto): .backup funciona y la copia NO pasa
    #    integrity_check. Es el caso que solo para el integrity_check del propio script. ──
    ix = os.path.join(tmp, "index_roto.db")
    c = sqlite3.connect(ix)
    c.execute("CREATE TABLE t(a)"); c.execute("CREATE INDEX i ON t(a)")
    c.executemany("INSERT INTO t VALUES (?)", [(i,) for i in range(10)]); c.commit()
    row = c.execute("SELECT type,name,tbl_name,rootpage,sql FROM sqlite_master WHERE name='i'").fetchone()
    c.execute("PRAGMA writable_schema=ON"); c.execute("DELETE FROM sqlite_master WHERE name='i'"); c.commit(); c.close()
    c = sqlite3.connect(ix)
    c.executemany("INSERT INTO t VALUES (?)", [(i,) for i in range(100, 110)]); c.commit()   # sin mantener el índice
    c.execute("PRAGMA writable_schema=ON"); c.execute("INSERT INTO sqlite_master VALUES (?,?,?,?,?)", row); c.commit(); c.close()
    c = sqlite3.connect(ix)
    roto = c.execute("PRAGMA integrity_check").fetchone()[0] != "ok"; c.close()
    check("(anti-vacuo) la BD de prueba tiene el índice roto", roto)
    r = run(ix, bdir, "2027-01-10")   # domingo
    after2 = {s: names(bdir, s) for s in ("daily", "weekly", "monthly")}
    check("índice roto: el backup falla por integrity_check", r.returncode != 0 and "integrity_check" in r.stdout, r.stdout + r.stderr)
    check("índice roto: no se guarda la copia y las buenas siguen", after2 == before)
finally:
    shutil.rmtree(tmp, ignore_errors=True)

print()
print("RESULTADO BACKUP:", "TODO OK" if not FAILS else f"{len(FAILS)} FALLOS: {FAILS}")
sys.exit(1 if FAILS else 0)
