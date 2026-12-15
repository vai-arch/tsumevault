#!/usr/bin/env python3
"""Pasada diaria del archivo: trae lo nuevo de GtE y kifubara, baja los SGF que tocan y lo sube al servidor.

    python kifumaster/diario.py            todo
    python kifumaster/diario.py --simular  enseña los pasos sin ejecutarlos
    python kifumaster/diario.py --sin-subir    todo menos la subida al servidor

La lanza diario.bat (a mano o la tarea programada de diario_programar.bat). Pasos, por orden; si uno falla se sigue
con los demás (cada uno es independiente y seguro de repetir), salvo la subida, que solo va si el catálogo se
reconstruyó bien:
  1. gte_leer          páginas de los torneos que han cambiado en GtE (lectura de páginas, permitida)
  2. kifubara_crawl    índice de kifubara: solo lo nuevo de este año y el anterior
  3. kifu_build        catálogo: partidas nuevas y gte.txt (lo que hay que bajar de GtE)
  4. kifubara_cruce    qué falta y está en kifubara (kifubara.txt)
  5. kifubara_bajar    hasta 100 SGF al día con tu sesión (abre el Chrome de kifubara_chrome.bat si no está)
  6. gte_bajar         hasta 100 SGF al día de GtE (con permiso de su autor) de lo que kifubara no tiene
  7. kifu_build        otra vez, para que el catálogo sepa qué SGF ya tiene
  8. kifu_upload       sube a TsumeVault los SGF nuevos y archive.db
Registro completo en data/logs/diario_AAAA-MM-DD.log y resumen al final. No se lanzan dos a la vez (data/diario.lock).
"""
import argparse, datetime, os, subprocess, sys, time, urllib.request
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
DATA = os.environ.get("KIFU_DATA", os.path.join(HERE, "data"))
LOGS = os.path.join(DATA, "logs")
LOCK = os.path.join(DATA, "diario.lock")
CDP = os.environ.get("KIFUBARA_CDP", "http://127.0.0.1:9222")
PY = sys.executable


def steps(upload=True):
    s = [("gte_leer", [PY, os.path.join(HERE, "gte_leer.py")], False),
         ("kifubara_crawl", [PY, os.path.join(HERE, "kifubara_crawl.py")], False),
         ("kifu_build", [PY, os.path.join(HERE, "kifu_build.py")], True),
         ("kifubara_cruce", [PY, os.path.join(HERE, "kifubara_cruce.py"), "--todas"], False),
         ("kifubara_bajar", [PY, os.path.join(HERE, "kifubara_bajar.py")], False),
         ("gte_bajar", [PY, os.path.join(HERE, "gte_bajar.py")], False),
         ("kifu_build (2)", [PY, os.path.join(HERE, "kifu_build.py")], True)]
    if upload:
        s.append(("kifu_upload", [PY, os.path.join(HERE, "kifu_upload.py")], False))
    return s


def chrome_ready(cdp=CDP):
    try:
        with urllib.request.urlopen(cdp + "/json/version", timeout=3) as r:
            return r.status == 200
    except Exception:
        return False


def open_chrome(wait=25):
    """Abre el Chrome de kifubara (su perfil recuerda la sesión) si no está ya escuchando en el puerto 9222."""
    if chrome_ready():
        return True
    bat = os.path.join(ROOT, "kifubara_chrome.bat")
    if os.name != "nt" or not os.path.exists(bat):
        return False
    subprocess.Popen(["cmd", "/c", bat], cwd=ROOT)
    for _ in range(wait):
        time.sleep(1)
        if chrome_ready():
            time.sleep(3)                                   # que cargue el perfil
            return True
    return False


def run(plan, log, runner=None, before=None):
    """Ejecuta los pasos; devuelve [(nombre, código, segundos)]. runner(cmd, log) → código de salida.
    Un paso marcado como crítico (kifu_build) que falla deja sin hacer la subida."""
    runner = runner or _run_cmd
    out, critical_failed = [], False
    for name, cmd, critical in plan:
        if name == "kifu_upload" and critical_failed:
            log(f"\n=== {name}: NO se sube (el catálogo no se reconstruyó bien) ===")
            out.append((name, None, 0.0))
            continue
        if before:
            before(name, log)
        log(f"\n=== {name} ===")
        t = time.time()
        try:
            code = runner(cmd, log)
        except Exception as e:                               # el paso ni siquiera arrancó
            log(f"no se pudo lanzar: {e}")
            code = -1
        out.append((name, code, time.time() - t))
        if code != 0 and critical:
            critical_failed = True
    return out


def _run_cmd(cmd, log):
    env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUNBUFFERED="1")
    p = subprocess.Popen(cmd, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=env, stdin=subprocess.DEVNULL,
                         text=True, encoding="utf-8", errors="replace")
    for line in p.stdout:
        log(line.rstrip("\n"))
    return p.wait()


def _kifubara_budget_left():
    """¿Le queda cupo hoy a kifubara_bajar? (si no, no hace falta abrir su Chrome)."""
    try:
        import kifubara_bajar as kb
        today = datetime.date.today().isoformat()
        return sum(1 for r in kb.read_ledger() if r[0][:10] == today) < kb.DAILY_MAX
    except Exception:
        return True


def _before(name, log):
    if name == "kifubara_bajar" and _kifubara_budget_left() and not open_chrome():
        log("(no encuentro el Chrome de kifubara en el puerto 9222: kifubara_bajar lo dirá y se seguirá con lo demás)")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--simular", action="store_true", help="solo enseñar los pasos")
    ap.add_argument("--sin-subir", action="store_true", help="no subir al servidor")
    a = ap.parse_args(argv)
    plan = steps(upload=not a.sin_subir)
    if a.simular:
        for name, cmd, _ in plan:
            print(f"{name}: {' '.join(os.path.basename(c) if i < 2 else c for i, c in enumerate(cmd))}")
        return 0
    os.makedirs(LOGS, exist_ok=True)
    if os.path.exists(LOCK) and time.time() - os.path.getmtime(LOCK) < 6 * 3600:
        print(f"Ya hay una pasada diaria en marcha (o se cortó hace menos de 6 h): {LOCK}. Si no es así, bórralo.")
        return 2
    open(LOCK, "w").write(str(os.getpid()))
    path = os.path.join(LOGS, f"diario_{datetime.date.today().isoformat()}.log")
    f = open(path, "a", encoding="utf-8")

    def log(msg):
        print(msg, flush=True)
        f.write(msg + "\n"); f.flush()

    try:
        log(f"##### pasada diaria {datetime.datetime.now().isoformat(timespec='seconds')} #####")
        res = run(plan, log, before=_before)
        log("\n===== resumen =====")
        for name, code, secs in res:
            st = "no se hizo" if code is None else "ok" if code == 0 else f"FALLO ({code})"
            log(f"  {name:16} {st:12} {secs:6.0f} s")
        log(f"Registro: {path}")
        return 0 if all(c in (0, None) for _, c, _ in res) else 1
    finally:
        f.close()
        try:
            os.remove(LOCK)
        except OSError:
            pass


if __name__ == "__main__":
    sys.exit(main())
