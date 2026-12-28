#!/usr/bin/env python3
"""Junta en ../GoVideos/Lecciones el mejor video de cada leccion y aparta los viejos. No borra nada.

    python tools/unir_videos.py            ensena lo que haria
    python tools/unir_videos.py --apply    lo hace

De cada leccion se queda, por este orden: el de Generados, el de "Guo Juan - audio nuevo", el que ya este en
Lecciones y el original de "Guo Juan". Los demas van a ../GoVideos/_viejos, con su misma carpeta.
Solo mueve videos con [ID...] en el nombre; el resto de ficheros se queda donde esta. Se puede repetir.
"""
import argparse
import json
import os
import re
from collections import Counter, defaultdict
from pathlib import Path

from cambiar_audio_videos import mejorados
from generar_videos import GO, REPO, destino

FINAL = 'Lecciones'
ORDEN = ['Generados', 'Guo Juan - audio nuevo', FINAL, 'Guo Juan']


def mover(origen, meta):
    """os.replace sin sobrescribir y sin el limite de 260 caracteres de Windows."""
    a, b = (('\\\\?\\' if os.name == 'nt' else '') + os.path.abspath(p) for p in (origen, meta))
    if os.path.exists(b):
        raise FileExistsError(f'ya existe {meta}')
    os.makedirs(os.path.dirname(b), exist_ok=True)
    os.rename(a, b)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--apply', action='store_true')
    ap.add_argument('--videos', type=Path, default=GO / 'GoVideos')
    ap.add_argument('--audios', type=Path, default=GO / 'audios_guo_juan')
    args = ap.parse_args()
    raiz = args.videos
    filas = {r['lessonId']: r for r in json.loads((REPO / 'player' / 'all_lessons.json').read_text(encoding='utf-8'))['rows']}
    quien = lambda i: 'Awesome Baduk' if i >= 900000 else 'Guo Juan'

    hay, raros = defaultdict(list), []
    for n, carpeta in enumerate(ORDEN):
        for v in sorted((raiz / carpeta).rglob('*.mp4')):
            m = re.search(r'\[ID(\d+)\]', v.name)
            if m and int(m[1]) in filas:
                hay[int(m[1])].append((n, -v.stat().st_mtime, v))
            else:
                raros.append(v)

    entran, apartados, cuenta = [], [], Counter()
    for lid, videos in sorted(hay.items()):
        videos.sort(key=lambda x: x[:2])
        n, _, mejor = videos[0]
        cuenta[quien(lid), ORDEN[n]] += 1
        meta = destino(filas[lid], raiz / FINAL)
        if mejor != meta:
            entran.append((mejor, meta))
        apartados += [(v, raiz / '_viejos' / v.relative_to(raiz)) for _, _, v in videos[1:]]

    print(f'{len(hay)} lecciones con video:')
    for (f, carpeta), k in sorted(cuenta.items()):
        print(f'   {f:<14} {k:>5}  de "{carpeta}"')
    print(f'\n{len(entran)} videos a {raiz / FINAL}\n{len(apartados)} videos viejos a {raiz / "_viejos"} '
          f'({sum(v.stat().st_size for v, _ in apartados) / 1e9:.1f} GB)')
    nuevos = mejorados(args.audios)
    flojos = [i for i, v in sorted(hay.items()) if i in nuevos and ORDEN[v[0][0]] == 'Guo Juan']
    if flojos:
        print(f'OJO: {len(flojos)} lecciones con audio mejorado solo tienen el video viejo: {flojos}')
    viejos_ab = [i for i, v in sorted(hay.items()) if i >= 900000 and ORDEN[v[0][0]] == 'Guo Juan']
    if viejos_ab:
        print(f'OJO: {len(viejos_ab)} de Awesome Baduk solo tienen el video viejo: {viejos_ab}')
    if raros:
        print(f'{len(raros)} videos sin [ID] o fuera del catalogo se quedan donde estan:')
        for v in raros:
            print('   ', v)

    if not args.apply:
        print('\nEnsayo: no se ha movido nada. Repite con --apply para hacerlo.')
        return
    fallos = []
    for origen, meta in apartados + entran:       # primero se aparta lo viejo, para dejar el sitio libre
        try:
            mover(origen, meta)
        except OSError as e:
            fallos.append(origen)
            print(f'NO MOVIDO: {origen}: {e}')
    for carpeta in ORDEN:
        for d, _, _ in os.walk(raiz / carpeta, topdown=False):
            if not os.listdir(d):
                os.rmdir(d)
    print(f'\nMovidos: {len(apartados) + len(entran) - len(fallos)}. No movidos: {len(fallos)}')


if __name__ == '__main__':
    main()
