#!/usr/bin/env python3
"""Almacén de la biblioteca de Calibre en el servidor (docs/WORKPLAN_BIBLIOTECA.md, entrega 1).

Lo llama por ssh tools/biblioteca_sync.py; no es un servicio. Cada orden lee de la entrada y escribe en la salida:
    estado                                   {version, at, host, files, free}
    faltan   ← {files}                       {need: [sha…], bytes, free}: lo que hay que subir
    recibir  ← tar de ficheros <sha>         {ok, bad}: los deja en incoming/ si su contenido es el que dice su nombre
    publicar ← {base, host, files}           {version} o {conflict: versión} si el servidor ya no va por la versión base
    enviar   ← [sha…]                        tar con esos ficheros

files es {ruta: [tamaño, sha256]}. Carpetas en /opt/tsumevault/books:
    current → versions/000012     la biblioteca, tal como la lee la app
    versions/, manifests/         cada versión entera; lo que no cambia es el mismo fichero (enlace duro) y no ocupa más
    incoming/                     lo subido que aún no está publicado: si se corta la subida, no se repite
Publicar es cambiar un enlace, así que nunca se ve una biblioteca a medias. Una versión sustituida se guarda KEEP_DAYS
días: es la papelera (libros borrados, catálogos anteriores y la que pierde en un conflicto).
"""
import fcntl, hashlib, json, os, re, shutil, sys, tarfile, time

ROOT = os.environ.get("TSUMEVAULT_BOOKS_DIR", "/opt/tsumevault/books")
KEEP_DAYS = 30
_SHA = re.compile(r"^[0-9a-f]{64}$")


def p(*a):
    return os.path.join(ROOT, *a)


def write_json(path, obj):
    with open(path + ".tmp", "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False)
        f.flush(); os.fsync(f.fileno())
    os.replace(path + ".tmp", path)


def read_json(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return default


def version():
    try:
        return int(os.path.basename(os.readlink(p("current"))))
    except FileNotFoundError:
        return 0


def manifest(v):
    return read_json(p("manifests", f"{v:06d}.json"), None) if v else {"version": 0, "at": None, "host": None, "files": {}}


def rel_ok(rel):
    parts = rel.split("/")
    return bool(rel) and "\\" not in rel and "\0" not in rel and not any(x in ("", ".", "..") for x in parts)


def check_files(files):
    for rel, v in files.items():
        if not rel_ok(rel) or len(v) != 2 or not isinstance(v[0], int) or not _SHA.match(v[1]):
            sys.exit(f"ruta o huella no válida: {rel!r}")


def sources():
    """{sha: ruta} de lo que ya hay en el servidor: todas las versiones guardadas y lo subido sin publicar."""
    out = {}
    for n in sorted(os.listdir(p("manifests"))) if os.path.isdir(p("manifests")) else []:
        v = n[:-5]
        if n.endswith(".json") and os.path.isdir(p("versions", v)):
            for rel, (size, sha) in read_json(p("manifests", n), {"files": {}})["files"].items():
                out[sha] = p("versions", v, *rel.split("/"))
    for n in os.listdir(p("incoming")) if os.path.isdir(p("incoming")) else []:
        if _SHA.match(n):
            out.setdefault(n, p("incoming", n))
    return out


def free():
    os.makedirs(ROOT, exist_ok=True)
    return shutil.disk_usage(ROOT).free


def estado(_):
    m = manifest(version())
    return dict(m, free=free())


def faltan(d):
    check_files(d["files"])
    have = sources()
    need = {sha: size for size, sha in d["files"].values() if sha not in have}
    return {"need": sorted(need), "bytes": sum(need.values()), "free": free()}


def recibir(stream):
    os.makedirs(p("incoming"), exist_ok=True)
    ok, bad = 0, []
    with tarfile.open(fileobj=stream, mode="r|") as tar:
        for m in tar:
            if not m.isfile() or not _SHA.match(m.name):
                bad.append(m.name[:80]); continue
            tmp, h = p("incoming", f"{m.name}.{os.getpid()}.part"), hashlib.sha256()
            try:
                src = tar.extractfile(m)
                with open(tmp, "wb") as f:
                    for b in iter(lambda: src.read(1 << 20), b""):
                        h.update(b); f.write(b)
                    f.flush(); os.fsync(f.fileno())
                if h.hexdigest() == m.name:
                    os.replace(tmp, p("incoming", m.name)); ok += 1
                else:
                    bad.append(m.name)
            finally:
                if os.path.exists(tmp):
                    os.remove(tmp)
    return {"ok": ok, "bad": bad}


def publicar(d):
    files = d["files"]
    check_files(files)
    if "metadata.db" not in files:
        sys.exit("falta metadata.db: eso no es una biblioteca de Calibre")
    os.makedirs(ROOT, exist_ok=True)
    with open(p("lock"), "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)                 # dos ordenadores a la vez: el segundo espera y luego ve que hay otra versión
        v = version()
        if v != d["base"]:
            return {"conflict": v}
        have = sources()
        missing = [rel for rel, (_, sha) in files.items() if sha not in have]
        if missing:
            sys.exit(f"faltan {len(missing)} ficheros por subir, por ejemplo {missing[0]}")
        # el número no se reutiliza aunque se quedara una a medias
        n = max([v] + [int(x[:6]) for x in os.listdir(p("versions"))] if os.path.isdir(p("versions")) else [v]) + 1
        name = f"{n:06d}"
        tree = p("versions", name)
        for rel, (_, sha) in files.items():
            dst = os.path.join(tree, *rel.split("/"))
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            os.link(have[sha], dst)
        now = time.time()
        os.makedirs(p("manifests"), exist_ok=True)
        write_json(p("manifests", name + ".json"), {"version": n, "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now)),
                                                    "host": str(d.get("host") or "")[:60], "files": files})
        if os.path.lexists(p("current.new")):
            os.remove(p("current.new"))
        os.symlink(os.path.join("versions", name), p("current.new"))
        os.replace(p("current.new"), p("current"))
        old = read_json(p("sustituidas.json"), {})
        if v:
            old[f"{v:06d}"] = now
        limpiar(old, name, files, now)
        write_json(p("sustituidas.json"), old)
        return {"version": n}


def limpiar(old, current, files, now):
    """Quita las versiones sustituidas hace más de KEEP_DAYS y las que se quedaron a medias, y de incoming lo ya publicado y lo olvidado."""
    limit = now - KEEP_DAYS * 86400
    for name in sorted(os.listdir(p("versions"))):
        if name != current and old.get(name, 0) < limit:
            shutil.rmtree(p("versions", name))
            if os.path.exists(p("manifests", name + ".json")):
                os.remove(p("manifests", name + ".json"))
            old.pop(name, None)
    used = {sha for _, sha in files.values()}
    for n in os.listdir(p("incoming")) if os.path.isdir(p("incoming")) else []:
        if n in used or os.path.getmtime(p("incoming", n)) < limit:
            os.remove(p("incoming", n))


def enviar(shas, out):
    have = sources()
    with tarfile.open(fileobj=out, mode="w|") as tar:
        for sha in shas:
            if sha not in have:
                sys.exit(f"el servidor no tiene {sha}")
            info = tarfile.TarInfo(sha)
            info.size = os.path.getsize(have[sha])
            with open(have[sha], "rb") as f:
                tar.addfile(info, f)


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "recibir":
        res = recibir(sys.stdin.buffer)
    elif cmd == "enviar":
        enviar(json.load(sys.stdin), sys.stdout.buffer)
        return
    elif cmd in ("estado", "faltan", "publicar"):
        res = {"estado": estado, "faltan": faltan, "publicar": publicar}[cmd](None if cmd == "estado" else json.load(sys.stdin))
    else:
        sys.exit(__doc__)
    json.dump(res, sys.stdout, ensure_ascii=True)


if __name__ == "__main__":
    main()
