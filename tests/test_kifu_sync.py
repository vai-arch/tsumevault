#!/usr/bin/env python3
"""kifumaster/kifu_sync.py (PC ↔ servidor) con un ssh falso que ejecuta las órdenes en carpetas locales.
    python tests/test_kifu_sync.py"""
import gzip, json, os, shutil, subprocess, sys, tempfile

N = F = 0
def check(name, cond, extra=""):
    global N, F
    N += 1
    print(("PASS " if cond else "FAIL ") + name + ("" if cond or not extra else "  " + str(extra)[:700]))
    F += 0 if cond else 1

if not shutil.which("bash") or not shutil.which("tar"):
    print("(sin bash/tar: se salta)"); sys.exit(0)
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TMP = tempfile.mkdtemp()
SRV, DATA = os.path.join(TMP, "srv"), os.path.join(TMP, "pc", "data")
ARCH, KDATA, BK = os.path.join(SRV, "archive"), os.path.join(SRV, "kifudata"), os.path.join(SRV, "backups")
FAKE = os.path.join(TMP, "fake"); os.makedirs(FAKE)
with open(os.path.join(FAKE, "ssh.py"), "w") as f:
    f.write("import subprocess,sys\nsys.exit(subprocess.run(['bash','-c',sys.argv[-1]]).returncode)\n")
with open(os.path.join(FAKE, "scp.py"), "w") as f:
    f.write("import shutil,sys\na=[x for x in sys.argv[1:]]\nfs=[];i=0\nwhile i<len(a):\n    if a[i]=='-o': i+=2; continue\n    fs.append(a[i]); i+=1\n"
            "dest=fs.pop().split(':',1)[1]\nfor x in fs: shutil.copy(x, dest)\n")
SCRIPT = os.path.join(FAKE, "archivo_diario.sh")
with open(SCRIPT, "w") as f:
    f.write(f"#!/bin/bash\necho \"catalogo $@\" >> {TMP}/rebuild.log\necho rehecho\n")
os.chmod(SCRIPT, 0o755)
os.environ.update(KIFU_SSH=f"{sys.executable} {os.path.join(FAKE, 'ssh.py')}", KIFU_SCP=f"{sys.executable} {os.path.join(FAKE, 'scp.py')}",
                  KIFU_HOST="fake", KIFU_REMOTE_DIR=ARCH, KIFU_REMOTE_DATA=KDATA, KIFU_REMOTE_BACKUPS=BK, KIFU_DATA=DATA,
                  KIFU_REMOTE_SCRIPT=SCRIPT)
sys.path.insert(0, os.path.join(ROOT, "kifumaster"))
import kifu_sync as ks

def put(base, rel, text):
    p = os.path.join(base, *rel.split("/")); os.makedirs(os.path.dirname(p), exist_ok=True)
    open(p, "w", encoding="utf-8").write(text); return p

A, B, C = "a" * 32, "b" * 32, "c" * 32
put(ARCH, f"sgf/honinbo/81/{A}.sgf", "(;GM[1]C[a])")
put(ARCH, f"sgf/honinbo/82/{B}.sgf", "(;GM[1]C[b])")          # el servidor lo tiene en la 82: manda
put(ARCH, "sgf/honinbo/82/games.txt", "no se baja")
put(ARCH, "archive.db", "base del servidor")
put(KDATA, "gte/estado.json", "{}"); put(KDATA, "gte/agenda/2026-12.json", "[]"); put(KDATA, "gte/jp/honinbo/82.html", "<html>")
put(KDATA, "kifubara/games.tsv", "uuid\tnegras\n"); put(KDATA, "estado_diario.json", '{"ok": true}')
put(KDATA, "kifubara/sitemap.xml", "grande: no se baja")
bk = put(BK, "daily/tsumeVault_2026-12-15.db.gz", "x"); os.makedirs(os.path.join(BK, "weekly"))
os.link(bk, os.path.join(BK, "weekly", "tsumeVault_2026-12-15.db.gz"))
put(DATA, f"lists/honinbo/81/{B}.sgf", "(;GM[1]C[b])")
put(DATA, f"lists/honinbo/81/{C}.sgf", "(;GM[1]C[c])")         # solo en el PC: se sube
put(DATA, "kifubara/descargas.tsv", "cuando\tid\tuuid\testado\n")
put(DATA, "archive.db", "base vieja del PC")

logs = []
r = ks.bajar(logs.append)
L = os.path.join(DATA, "lists", "honinbo")
check("bajar: el SGF que falta, al PC", os.path.exists(os.path.join(L, "81", A + ".sgf")) and r.get("sgf") == 1, (r, logs))
check("bajar: el que el servidor tiene en otra carpeta se mueve aquí igual", os.path.exists(os.path.join(L, "82", B + ".sgf")) and not os.path.exists(os.path.join(L, "81", B + ".sgf")))
check("bajar: solo SGF (no los .txt del servidor)", not os.path.exists(os.path.join(L, "82", "games.txt")))
check("bajar: archive.db del servidor", open(os.path.join(DATA, "archive.db")).read() == "base del servidor" and not os.path.exists(os.path.join(DATA, ".bajando", "archive.db")))
check("bajar: estado de GtE e índice de kifubara (sin el sitemap)", all(os.path.exists(os.path.join(DATA, *p.split("/"))) for p in
      ("gte/estado.json", "gte/agenda/2026-12.json", "gte/jp/honinbo/82.html", "kifubara/games.tsv", "estado_diario.json"))
      and not os.path.exists(os.path.join(DATA, "kifubara", "sitemap.xml")))
check("bajar: no toca el registro de kifubara del PC", open(os.path.join(DATA, "kifubara", "descargas.tsv")).read().startswith("cuando"))
check("bajar: copias de seguridad (también las semanales, que son enlaces)", r.get("backups") == 2
      and os.path.exists(os.path.join(DATA, "backups_servidor", "weekly", "tsumeVault_2026-12-15.db.gz")), r)
logs.clear()
import builtins
_open, abiertos = builtins.open, []
def espia(f, *a, **k):
    if str(f).endswith(".sgf"):
        abiertos.append(os.path.basename(str(f))[:-4])
    return _open(f, *a, **k)
builtins.open = espia
r = ks.bajar(logs.append)
check("bajar: no abre los SGF que ya tiene (en Windows eran minutos)", abiertos == [], abiertos)
check("bajar otra vez: nada nuevo", "sgf" not in r and "archive_db" not in r and "backups" not in r and any("0 por bajar" in l for l in logs), (r, logs[:3]))
code = ks.subir(logs.append)
check("subir: solo abre los que va a subir", set(abiertos) == {C}, abiertos)
builtins.open = _open
check("subir: el SGF solo del PC va al servidor (y no mueve nada allí)", code == 0 and os.path.exists(os.path.join(ARCH, "sgf", "honinbo", "81", C + ".sgf"))
      and os.path.exists(os.path.join(ARCH, "sgf", "honinbo", "82", B + ".sgf")))
check("subir: no sube archive.db (manda el servidor) y sí el registro de kifubara", open(os.path.join(ARCH, "archive.db")).read() == "base del servidor"
      and os.path.exists(os.path.join(KDATA, "kifubara", "descargas.tsv")))
ks.reconstruir(logs.append)
check("reconstruir: pide al servidor --solo-catalogo", open(os.path.join(TMP, "rebuild.log")).read().strip() == "catalogo --solo-catalogo" and any("rehecho" in l for l in logs))
ks.marcar({"kifubara_hoy": 7})
m = json.load(open(os.path.join(KDATA, "sincronizacion_pc.json")))
check("marcar: el servidor sabe cuándo sincronizó el PC", m["kifubara_hoy"] == 7 and m["at"][:4].isdigit())
os.environ["KIFU_REMOTE_CODE"] = os.path.join(SRV, "kifumaster")
import importlib
importlib.reload(ks)
# TC: lo que el servidor apartó (repetido o quitado a mano) no se le vuelve a subir
D = "d" * 32
put(DATA, f"lists/honinbo/81/{D}.sgf", "(;GM[1]C[d])"); put(KDATA, f"sgf_sobrantes/honinbo/81/{D}.sgf", "(;GM[1]C[d])")
code = ks.subir(logs.append)
check("subir: un SGF apartado por el servidor no se vuelve a subir, y sigue en el PC", code == 0 and not os.path.exists(os.path.join(ARCH, "sgf", "honinbo", "81", D + ".sgf")) and os.path.exists(os.path.join(DATA, "lists", "honinbo", "81", D + ".sgf")))
ks.subir_codigo(lambda m: None)
code_dir = os.path.join(SRV, "kifumaster")
check("código: kifumaster (.py, .txt, archivo_diario.sh ejecutable y con LF) al servidor",
      os.path.exists(os.path.join(code_dir, "diario.py")) and os.path.exists(os.path.join(code_dir, "competiciones", "world-go-immortal.json")) and os.path.exists(os.path.join(code_dir, "correcciones.txt"))
      and os.access(os.path.join(code_dir, "archivo_diario.sh"), os.X_OK) and b"\r\n" not in open(os.path.join(code_dir, "archivo_diario.sh"), "rb").read())
# migrar_al_servidor (una vez): sube raw, gte, kifubara, NamesXML y archive.db; enlace lists; cron; no repite
shutil.rmtree(KDATA)
put(DATA, "raw/seo/g/00.json", "{}"); put(DATA, "gogod/2026/NamesXML.xml", "<names/>"); put(DATA, "kifubara/sitemap.xml", "<x/>")
os.makedirs(os.path.join(DATA, "kifubara", "chrome_perfil")); put(DATA, "kifubara/chrome_perfil/Cookies", "secreto")
os.environ["KIFU_REMOTE_CRON"] = os.path.join(SRV, "cron.d", "tsumevault-archivo"); os.makedirs(os.path.join(SRV, "cron.d"))
with open(SCRIPT, "a") as f:
    f.write("")
import importlib, migrar_al_servidor as mg
importlib.reload(mg)
rc = mg.main([])
check("migrar: raw, gte, kifubara (sin el perfil de Chrome), NamesXML, archive.db; lists → archive/sgf; cron",
      rc == 0 and all(os.path.exists(os.path.join(KDATA, *p.split("/"))) for p in
                      ("raw/seo/g/00.json", "gte/estado.json", "kifubara/games.tsv", "kifubara/sitemap.xml", "kifubara/descargas.tsv", "gogod/NamesXML.xml", "archive.db"))
      and not os.path.exists(os.path.join(KDATA, "kifubara", "chrome_perfil"))
      and os.path.realpath(os.path.join(KDATA, "lists")) == os.path.realpath(os.path.join(ARCH, "sgf"))
      and os.path.exists(os.environ["KIFU_REMOTE_CRON"]), sorted(os.listdir(KDATA)))
open(os.path.join(KDATA, "gte", "estado.json"), "w").write('{"servidor": 1}')
mg.main([])
check("migrar otra vez: no pisa lo del servidor", open(os.path.join(KDATA, "gte", "estado.json")).read() == '{"servidor": 1}')
shutil.rmtree(TMP, ignore_errors=True)
print(f"\n{N - F}/{N}" + (" TODO OK" if not F else f"  {F} FALLOS"))
sys.exit(1 if F else 0)
