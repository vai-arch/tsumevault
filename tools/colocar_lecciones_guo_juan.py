#!/usr/bin/env python3
"""Coloca en player/lessons las lecciones bajadas con bajar_lecciones_nuevas_guo_juan.py.

    python tools/colocar_lecciones_guo_juan.py

Copia el SGF y los eventos y convierte el audio a .ogg, en la carpeta que calcula el player segun
guo_juan_lessons.json. No sobrescribe nada: lo que ya esta se salta. Deja ademas
../guo_juan_nuevas/lecciones_nuevas.tar, listo para subir al servidor.
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import tarfile
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / 'player'))
from merge_lessons import lesson_dir  # noqa: E402


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--origen', type=Path, default=REPO.parent / 'guo_juan_nuevas')
    ap.add_argument('--destino', type=Path, default=REPO / 'player' / 'lessons')
    args = ap.parse_args()
    catalogo = json.loads((REPO / 'player' / 'lessons_sources' / 'guo_juan_lessons.json').read_text(encoding='utf-8'))
    filas = {r['lessonId']: r for r in catalogo['rows']}
    carpetas = sorted((args.origen / 'lecciones').iterdir(), key=lambda p: int(p.name))
    ficheros = []
    for n, c in enumerate(carpetas, 1):
        lid = int(c.name)
        if lid not in filas:
            sys.exit(f'La {lid} no esta en el catalogo. Trae primero la rama del repo.')
        rel = lesson_dir(filas[lid])
        d = args.destino / rel
        d.mkdir(parents=True, exist_ok=True)
        for ext in ('sgf', 'json'):
            if not (d / f'{lid}.{ext}').exists():
                shutil.copyfile(c / f'{lid}.{ext}', d / f'{lid}.{ext}')
        ogg = d / f'{lid}.ogg'
        if not ogg.exists():
            parcial = d / f'{lid}.part.ogg'
            subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-y', '-i', str(c / f'{lid}.mp3'), '-vn',
                            '-c:a', 'libvorbis', '-q:a', '2', str(parcial)], check=True)
            os.replace(parcial, ogg)
        ficheros += [(d / f'{lid}.{e}', f'{rel.as_posix()}/{lid}.{e}') for e in ('sgf', 'json', 'ogg')]
        print(f'[{n}/{len(carpetas)}] {lid} {rel} ({ogg.stat().st_size / 1e6:.1f} MB)')
    paquete = args.origen / 'lecciones_nuevas.tar'
    with tarfile.open(paquete, 'w') as t:
        for f, nombre in ficheros:
            t.add(f, nombre)
    print(f'\n{len(carpetas)} lecciones colocadas. Paquete: {paquete} ({paquete.stat().st_size / 1e6:.0f} MB)')


if __name__ == '__main__':
    main()
