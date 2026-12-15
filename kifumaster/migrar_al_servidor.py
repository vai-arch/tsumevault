#!/usr/bin/env python3
"""Una sola vez: deja el archivo de partidas funcionando en el servidor (docs/WORKPLAN_CATALOGO.md, «Archivo en el
servidor»). Antes, `_desplegar_rama.bat` de la rama (sube el código de kifumaster al servidor).

    python kifumaster/migrar_al_servidor.py --simular    dice qué haría
    python kifumaster/migrar_al_servidor.py              lo hace

1. Crea /opt/tsumevault/kifudata en el servidor, con lists → /opt/tsumevault/archive/sgf (los SGF que ya están allí).
2. Sube lo que la pasada del servidor necesita y hoy solo está en el PC: raw/ (caché congelada de kifumaster),
   gogod/NamesXML.xml (solo la lista de nombres de GoGoD, para casar jugadores), gte/ (páginas, calendario, estado y
   registro de GtE), kifubara/ (índice, su estado y sitemap.xml; y el registro de kifubara, solo para leerlo) y
   archive.db (para conservar las fechas de alta de las partidas).
3. Instala el cron diario (/etc/cron.d/tsumevault-archivo, 05:37 UTC) y prueba la pasada con --simular.
No vuelve a subir lo que el servidor ya tenga en kifudata (allí manda él desde ahora) salvo con --forzar.
"""
import argparse, glob, io, os, sys, tarfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import kifu_upload as up                                     # noqa: E402
import kifu_sync as ks                                       # noqa: E402

DATA = up.DATA
KDATA = ks.KDATA
CRON = os.path.join(os.path.dirname(HERE), "server", "tsumevault-archivo.cron")
CRON_DEST = os.environ.get("KIFU_REMOTE_CRON", "/etc/cron.d/tsumevault-archivo")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--simular", action="store_true")
    ap.add_argument("--forzar", action="store_true", help="subir aunque el servidor ya tenga kifudata")
    a = ap.parse_args(argv)
    print(f"Servidor: {up.HOST}:{KDATA}" + ("   [SIMULACIÓN]" if a.simular else ""))
    exists = up.ssh(f"test -d {KDATA}/gte && echo si || echo no").strip() == "si"
    if exists and not a.forzar:
        print("El servidor ya tiene kifudata/gte: no se vuelve a subir nada (usa --forzar si de verdad quieres).")
    else:
        names = sorted(glob.glob(os.path.join(DATA, "gogod", "**", "NamesXML.xml"), recursive=True))
        items = [("raw", os.path.join(DATA, "raw")), ("gte", os.path.join(DATA, "gte")),
                 ("kifubara/games.tsv", os.path.join(DATA, "kifubara", "games.tsv")),
                 ("kifubara/estado.json", os.path.join(DATA, "kifubara", "estado.json")),
                 ("kifubara/sitemap.xml", os.path.join(DATA, "kifubara", "sitemap.xml")),
                 ("kifubara/descargas.tsv", os.path.join(DATA, "kifubara", "descargas.tsv")),
                 ("archive.db", os.path.join(DATA, "archive.db"))]
        if names:
            items.append(("gogod/NamesXML.xml", names[0]))
        else:
            print("AVISO: no encuentro NamesXML.xml en data/gogod: el servidor casará nombres sin él")
        missing = [arc for arc, p in items if not os.path.exists(p)]
        for arc in missing:
            print(f"AVISO: falta {arc} en el PC; se sigue sin él")
        items = [(arc, p) for arc, p in items if os.path.exists(p)]
        buf = io.BytesIO()
        with tarfile.open(fileobj=buf, mode="w:gz", compresslevel=6) as tar:
            for arc, p in items:
                tar.add(p, arcname=arc, filter=lambda ti: None if ti.name.endswith((".lock", ".tmp")) or "chrome_perfil" in ti.name else ti)
        data = buf.getvalue()
        print(f"Subiendo {', '.join(arc for arc, _ in items)}: {len(data) / 1e6:.1f} MB comprimidos…")
        if not a.simular:
            up.ssh(f"mkdir -p {KDATA}/logs {up.REMOTE}/sgf && ( test -e {KDATA}/lists || ln -s {up.REMOTE}/sgf {KDATA}/lists )")
            ks._ssh_bytes(f"cd {KDATA} && tar -xzf - --no-same-owner", input_=data)
            print("  subido.")
    # cron y prueba
    if not a.simular:
        up.scp([CRON], CRON_DEST)
        up.ssh(f"chmod 644 {CRON_DEST} && chmod +x {ks.KDATA_SCRIPT}")
        print(f"Cron instalado: {CRON_DEST} (05:37 UTC).")
        print(up.ssh(f"{ks.KDATA_SCRIPT} --simular"))
        print(up.ssh(f"ls -la {KDATA} && readlink {KDATA}/lists"))
    print("Hecho. La primera pasada: o esperar al cron, o lanzarla a mano con\n"
          "  ssh root@46.225.97.185 /opt/tsumevault/kifumaster/archivo_diario.sh")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except RuntimeError as e:
        print(f"ERROR: {e}")
        sys.exit(2)
