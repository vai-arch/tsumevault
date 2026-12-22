#!/usr/bin/env python3
"""TC: las tareas de este ordenador avisan al servidor de cómo les ha ido (docs/WORKPLAN_TAREAS.md).

    with Informe("videos", auto=True) as inf:      # avisa de que empieza; al salir, de cómo ha acabado
        inf.bien("20 vídeos copiados")             # o inf.aviso(…) / inf.mal(…); una excepción cuenta como fallo

Nunca hace fallar la tarea: si no puede avisar, lo dice y sigue. En las automáticas espera a que haya conexión (al encender el
ordenador, la wifi puede tardar). La dirección y la clave salen de mejorar_analisis.ini, y el nombre del ordenador, si se
quiere uno más claro que el de Windows, de [pc] nombre en ese mismo fichero. Solo usa la biblioteca estándar."""
import configparser
import json
import os
import socket
import subprocess
import time
import traceback
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
INI = os.environ.get("TAREAS_INI") or os.path.join(ROOT, "mejorar_analisis.ini")
# lo que usan las tareas de los PC: solo si esto ha cambiado en main hace falta un git pull
CODIGO = ["tools", "kifumaster", "server/ai_engines.py", "*.bat"]
ESPERA = int(os.environ.get("TAREAS_ESPERA") or 600)      # segundos, como mucho, esperando conexión


def ajustes():
    cp = configparser.ConfigParser(interpolation=None)
    try:
        cp.read(INI, encoding="utf-8-sig")
    except (configparser.Error, OSError, UnicodeDecodeError):
        cp = configparser.ConfigParser()
    g = lambda s, k: cp.get(s, k, fallback="").strip().strip('"')  # noqa: E731
    return {"url": (os.environ.get("TAREAS_URL") or g("servidor", "url") or "https://tsumevault.duckdns.org").rstrip("/"),
            "clave": g("servidor", "clave") or os.environ.get("TSUMEVAULT_TOKEN", "").strip(), "pc": g("pc", "nombre") or socket.gethostname()}


def atrasado():
    """Cuántos cambios de main que afectan a las tareas faltan en este ordenador; None si no se puede saber."""
    def git(*a, t=60):
        return subprocess.run(["git", "-C", ROOT, *a], capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=t, env={**os.environ, "GIT_TERMINAL_PROMPT": "0"})
    try:
        if git("fetch", "--quiet", "origin", "main").returncode:
            return None
        r = git("rev-list", "--count", "HEAD..FETCH_HEAD", "--", *CODIGO)
        return int(r.stdout) if r.returncode == 0 else None
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


class Informe:
    def __init__(self, tarea, auto=False, url=None, clave=None):
        self.tarea, self.auto, self.cfg = tarea, auto, ajustes()
        self.cfg["url"], self.cfg["clave"] = (url or self.cfg["url"]).rstrip("/"), clave or self.cfg["clave"]
        self.nivel, self.resumen, self.detalle, self.callada = "ok", "", "", False

    def bien(self, resumen, detalle=""):
        self.nivel, self.resumen, self.detalle = "ok", resumen, detalle

    def aviso(self, resumen, detalle=""):
        self.nivel, self.resumen, self.detalle = "warn", resumen, detalle

    def mal(self, resumen, detalle=""):
        self.nivel, self.resumen, self.detalle = "bad", resumen, detalle

    def calla(self):
        """Ya hay otra en marcha en este ordenador: que avise ella."""
        self.callada = True

    def _manda(self, **body):
        h = {"Content-Type": "application/json", "User-Agent": "tareas"}
        if self.cfg["clave"]:
            h["X-Auth-Token"] = self.cfg["clave"]
        req = urllib.request.Request(self.cfg["url"] + "/tasks/report", json.dumps({"task": self.tarea, "pc": self.cfg["pc"], **body}).encode(), h)
        with urllib.request.urlopen(req, timeout=20) as r:
            r.read()

    def avisa(self, intentos=1, **body):
        """True si el servidor lo ha recibido."""
        for i in range(intentos):
            try:
                self._manda(**body)
                return True
            except urllib.error.HTTPError as e:
                por = {401: "pide la clave (ponla en mejorar_analisis.ini)", 404: "todavía no tiene el control de tareas"}.get(e.code, f"ha respondido {e.code}")
                if e.code < 500 or i == intentos - 1:
                    print(f"(No he podido avisar de cómo va la tarea: el servidor {por})")
                    return False
            except (OSError, ValueError) as e:
                if i == intentos - 1:
                    print(f"(No he podido avisar de cómo va la tarea: {e})")
                    return False
            time.sleep(min(10, 2 * (i + 1)))
        return False

    def espera_red(self):
        """Solo en las automáticas. Cualquier respuesta del servidor vale."""
        fin, dicho = time.monotonic() + ESPERA, False
        while True:
            try:
                urllib.request.urlopen(self.cfg["url"] + "/sync/static_version", timeout=10).close()
                return True
            except urllib.error.HTTPError:
                return True
            except (OSError, ValueError):
                if time.monotonic() >= fin:
                    return False
                if not dicho:
                    print("Esperando a que haya conexión…", flush=True)
                    dicho = True
                time.sleep(min(15, max(1, ESPERA / 20)))

    def __enter__(self):
        if self.auto:
            self.espera_red()
        self.avisa(phase="start")
        return self

    def __exit__(self, tipo, e, tb):
        if self.callada:
            return False
        if tipo is KeyboardInterrupt:
            self.aviso("cortada a mano")
        elif tipo and not (tipo is SystemExit and e.code in (0, None)):
            self.mal(str(e).strip().split("\n")[0][:200] or tipo.__name__, "" if tipo is SystemExit else "".join(traceback.format_exception(tipo, e, tb))[-1200:])
        self.avisa(intentos=3, phase="end", level=self.nivel, summary=self.resumen, detail=self.detalle, behind=atrasado())
        return False
