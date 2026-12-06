#!/usr/bin/env python3
"""LP2: pruebas de /sync/chapter_mostrar_by_lesson contra tsumevault_server.py.

Uso:  python test_lp2.py   (usa tsumevault_server.py y db_schema.sql de ../server)
"""
import json, os, shutil, sqlite3, subprocess, sys, time, urllib.request, urllib.error

HERE = os.path.dirname(os.path.abspath(__file__))
SERVER = os.path.join(os.path.dirname(HERE), "server")   # tsumevault_server.py y db_schema.sql
TESTDIR = os.path.join(HERE, "t_lp2")
DB = os.path.join(TESTDIR, "tsumeVault.db")
PORT = 3479
BASE = f"http://127.0.0.1:{PORT}"
URL = "/sync/chapter_mostrar_by_lesson"
FAILS = []


def check(name, cond, extra=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  {extra}" if extra and not cond else ""))
    if not cond:
        FAILS.append(name)


def req(path, method="GET", body=None, origin=None):
    h = {"Content-Type": "application/json"}
    if origin:
        h["Origin"] = origin
    data = None if body is None else json.dumps(body).encode()
    r = urllib.request.Request(BASE + path, data=data, headers=h, method=method)
    try:
        with urllib.request.urlopen(r, timeout=10) as resp:
            raw = resp.read()
            return resp.status, json.loads(raw) if raw else {}
    except urllib.error.HTTPError as e:
        raw = e.read()
        try:
            return e.code, json.loads(raw) if raw else {}
        except Exception:
            return e.code, {}


def make_db():
    if os.path.isdir(TESTDIR):
        shutil.rmtree(TESTDIR)
    os.makedirs(TESTDIR)
    shutil.copy(os.path.join(SERVER, "tsumevault_server.py"), TESTDIR)
    con = sqlite3.connect(DB)
    with open(os.path.join(SERVER, "db_schema.sql"), encoding="utf-8", errors="replace") as f:
        sql = f.read().replace("CREATE TABLE sqlite_sequence(name,seq);", "")
    con.executescript(sql)
    con.executescript("""
        INSERT INTO collections (source,set_id,name,folder) VALUES
            ('guo_juan',167,'Most basic','f'),
            ('otra_source',1,'Most basic','f');
        -- 1410 y 1411 en el trozo 1/2, 1413 repartida entre 1/2 y 2/2; 1462 en otro grupo
        INSERT INTO chapters (id,source,set_id,chapter_num,name,mostrar) VALUES
            (601,'guo_juan',167,1,'Capturing stones 1st step (1/2)',0),
            (602,'guo_juan',167,2,'Capturing stones 1st step (2/2)',0),
            (603,'guo_juan',167,3,'Eye 1st step',1),
            (604,'otra_source',1,1,'Capturing stones 1st step (1/2)',0);
        INSERT INTO problems (source,problem_id,set_id,chapter_id,sgf_path) VALUES
            ('guo_juan','1410_01',167,601,'guo_juan/problems_std/1410/1410_01.sgf'),
            ('guo_juan','1411_01',167,601,'guo_juan/problems_std/1411/1411_01.sgf'),
            ('guo_juan','1413_01',167,601,'guo_juan/problems_std/1413/1413_01.sgf'),
            ('guo_juan','1413-02',167,602,'guo_juan/problems_std/1413/1413-02.sgf'),
            ('guo_juan','6C-01',167,602,'guo_juan/problems_std/2034/6C-01.sgf'),
            ('guo_juan','1462_01',167,603,'guo_juan/problems_std/1462/1462_01.sgf'),
            ('guo_juan','raro',167,603,'guo_juan/otra_ruta.sgf'),
            ('otra_source','1410_01',1,604,'otra_source/problems_std/1410/1410_01.sgf');
    """)
    con.commit()
    con.close()


def start_server():
    p = subprocess.Popen([sys.executable, os.path.join(TESTDIR, "tsumevault_server.py"), str(PORT)],
                         cwd=TESTDIR, stdout=open(os.path.join(TESTDIR, "out.log"), "a"),
                         stderr=subprocess.STDOUT, env=dict(os.environ, TSUMEVAULT_TOKEN=""))
    for _ in range(80):
        try:
            req("/sync/static_version")
            break
        except Exception:
            time.sleep(0.1)
    return p


def mostrar_db(cid):
    con = sqlite3.connect(DB)
    v = con.execute("SELECT mostrar FROM chapters WHERE id=?", (cid,)).fetchone()[0]
    con.close()
    return v


make_db()
p = start_server()
try:
    # GET
    st, body = req(URL + "?source=guo_juan")
    les, mos = body.get("lessons", {}), body.get("mostrar", {})
    check("GET 200 con lessons y mostrar", st == 200 and les and mos, f"st={st} {body}")
    check("GET: leccion repartida entre dos trozos -> ambos capitulos", les.get("1413") == [601, 602], f"{les}")
    check("GET: la leccion sale de la carpeta, no del problem_id", les.get("2034") == [602], f"{les}")
    check("GET: rutas sin carpeta de leccion se ignoran", set(les) == {"1410", "1411", "1413", "2034", "1462"}, f"{sorted(les)}")
    check("GET: mostrar solo de la source pedida", mos == {"601": 0, "602": 0, "603": 1}, f"{mos}")
    st, _ = req(URL)
    check("GET sin source -> 400", st == 400, f"st={st}")

    # PUT del grupo entero (todas sus lecciones) -> todos los trozos
    k = {"source": "guo_juan", "lesson_ids": [1410, 1411, 1413, 2034]}
    st, body = req(URL, "PUT", dict(k, mostrar=1))
    check("PUT mostrar=1 responde el estado final de los trozos",
          st == 200 and body.get("mostrar") == {"601": 1, "602": 1}, f"st={st} {body}")
    check("PUT mostrar=1 enciende los dos trozos y nada mas",
          (mostrar_db(601), mostrar_db(602), mostrar_db(603), mostrar_db(604)) == (1, 1, 1, 0),
          f"{[mostrar_db(i) for i in (601, 602, 603, 604)]}")
    st, body = req(URL, "PUT", dict(k, mostrar=1))
    check("PUT repetido es idempotente", st == 200 and body.get("mostrar") == {"601": 1, "602": 1}, f"{body}")
    st, body = req(URL, "PUT", dict(k, mostrar=0))
    check("PUT mostrar=0 apaga los dos trozos",
          st == 200 and (mostrar_db(601), mostrar_db(602), mostrar_db(603)) == (0, 0, 1), f"{body}")

    # Una sola leccion que esta en un trozo
    st, body = req(URL, "PUT", {"source": "guo_juan", "lesson_ids": [1410], "mostrar": 1})
    check("PUT de una leccion enciende solo su trozo",
          body.get("mostrar") == {"601": 1} and mostrar_db(602) == 0, f"{body}")

    # Una leccion repartida entre dos trozos -> los dos
    req(URL, "PUT", dict(k, mostrar=0))
    st, body = req(URL, "PUT", {"source": "guo_juan", "lesson_ids": [1413], "mostrar": 1})
    check("PUT de una leccion repartida enciende sus dos trozos",
          body.get("mostrar") == {"601": 1, "602": 1} and (mostrar_db(601), mostrar_db(602)) == (1, 1), f"{body}")

    # Visto tambien por el sync T34 (el que usa tsumevault.html)
    st, body = req("/sync/chapter_visibility", "PUT", {"chapters": []})
    srv = {c["id"]: c["mostrar"] for c in body.get("chapters", [])}
    check("T34 /sync/chapter_visibility ve el cambio", st == 200 and srv.get(601) == 1, f"st={st} {srv}")

    # No encontrado / invalidos
    st, _ = req(URL, "PUT", {"source": "guo_juan", "lesson_ids": [99999], "mostrar": 1})
    check("PUT de leccion sin capitulos -> 404", st == 404, f"st={st}")
    st, _ = req(URL, "PUT", {"source": "otra_cosa", "lesson_ids": [1410], "mostrar": 1})
    check("PUT de otra source no toca guo_juan -> 404", st == 404 and mostrar_db(604) == 0, f"st={st}")
    con = sqlite3.connect(DB)
    n = con.execute("SELECT COUNT(*) FROM chapters").fetchone()[0]
    con.close()
    check("PUT inexistente no crea filas", n == 4, f"n={n}")
    for label, bad in (("mostrar=2", dict(k, mostrar=2)),
                       ("mostrar=true", dict(k, mostrar=True)),
                       ("lesson_ids vacio", dict(k, lesson_ids=[], mostrar=1)),
                       ("lesson_ids con texto", dict(k, lesson_ids=["1410"], mostrar=1)),
                       ("lesson_ids con bool", dict(k, lesson_ids=[True], mostrar=1)),
                       ("lesson_ids no lista", dict(k, lesson_ids=1410, mostrar=1)),
                       ("demasiadas lecciones", dict(k, lesson_ids=list(range(501)), mostrar=1)),
                       ("sin source", {"lesson_ids": [1410], "mostrar": 1})):
        st, _ = req(URL, "PUT", bad)
        check(f"PUT con {label} -> 400", st == 400, f"st={st}")
    st, _ = req(URL, "PUT", dict(k, mostrar=0), origin="https://evil.example")
    check("PUT con Origin ajeno -> 403", st == 403, f"st={st}")
    check("anti-vacio: tras el 403 el trozo sigue encendido", mostrar_db(601) == 1, f"{mostrar_db(601)}")
finally:
    p.terminate()
    p.wait(timeout=5)

print()
print("RESULTADO:", "TODO OK" if not FAILS else f"{len(FAILS)} FALLOS: {FAILS}")
sys.exit(1 if FAILS else 0)
