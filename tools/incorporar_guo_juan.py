#!/usr/bin/env python3
"""Incorpora al repo las lecciones y problemas bajados con bajar_lecciones_nuevas_guo_juan.py.

    python tools/incorporar_guo_juan.py ../guo_juan_nuevas --problemas problemas_web.json

- guo_juan/problems_std/<leccion>/: los SGF de los problemas.
- guo_juan/all_problems.json, guo_juan/all_lessons.json y
  player/lessons_sources/guo_juan_lessons.json: las filas nuevas, al final.
- guo_juan/importar_problemas.json: lo que lee importar_problemas_guo_juan.py en el servidor.
Lo que ya esta no se repite. Un problema identico a otro de su leccion se descarta.
Despues hay que lanzar player/merge_lessons.bat.
"""
import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path

from sgf_lib import parse_sgf, validate_problem

REPO = Path(__file__).resolve().parent.parent
GJ = REPO / 'guo_juan'
CATALOGO = REPO / 'player' / 'lessons_sources' / 'guo_juan_lessons.json'
# Datos que la web ya no manda, con el valor que traen las ultimas lecciones del catalogo
FIJOS = {'authorPercentage': 1, 'secondAuthorPercentage': None, 'language': None, 'lessonMinLevel': -30,
         'lessonMaxLevel': 5, 'isLessonActive': 1, 'sgfFile': None}


def leer(p):
    return json.loads(p.read_text(encoding='utf-8'))


def anadir(p, filas):
    """Anade filas al final de un JSON de una linea sin tocar lo que ya hay."""
    if not filas:
        return
    b = p.read_bytes()
    fin = b.rindex(b'}]') + 1
    p.write_bytes(b[:fin] + b''.join(b', ' + json.dumps(f, ensure_ascii=False).encode('utf-8') for f in filas) + b[fin:])
    leer(p)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('origen', type=Path)
    ap.add_argument('--problemas', type=Path, required=True)
    args = ap.parse_args()

    catalogo = leer(CATALOGO)['rows']
    campos = list(catalogo[-1])
    tengo = {r['lessonId'] for r in catalogo}
    exactos = {(r['typeName'], r['collectionName'], r['lessonName']) for r in catalogo}
    nombres = {(t, c, n.strip().lower()): n for t, c, n in exactos}
    filas = []
    for f in sorted((args.origen / 'lecciones').glob('*/ficha.json'), key=lambda f: int(f.parent.name)):
        r = {**FIJOS, **leer(f)}
        if r['lessonId'] in tengo:
            continue
        # Nombres que solo cambian en mayusculas o espacios al final: son el mismo grupo, y en Windows la misma
        # carpeta. Se usa el primero, salvo que el catalogo ya tenga los dos.
        if (r['typeName'], r['collectionName'], r['lessonName']) not in exactos:
            clave = (r['typeName'], r['collectionName'], r['lessonName'].strip().lower())
            r['lessonName'] = nombres.setdefault(clave, r['lessonName'].strip())
        filas.append({k: r[k] for k in campos})

    lecciones = {r['lessonId']: r for r in catalogo + filas}
    conocidos = {p['problemId'] for p in leer(GJ / 'all_problems.json')}
    fichas, problemas, descartados = [], [], []
    for p in sorted(leer(args.problemas), key=lambda p: (p['lessonId'], p['filename'])):
        lid, fichero = p['lessonId'], p['filename']
        origen = args.origen / 'problemas' / str(lid) / fichero
        if p['problemId'] in conocidos or not origen.exists():
            continue
        fichas.append({'problemId': p['problemId'], 'lessonId': lid, 'isPublished': 1, 'filename': fichero})
        if not re.fullmatch(r'[\w. ()-]+\.sgf', fichero):
            sys.exit(f'Nombre de fichero inesperado: {fichero!r}')
        datos, destino = origen.read_bytes(), GJ / 'problems_std' / str(lid)
        texto = datos.decode('utf-8')
        if any(texto.split() == otro.read_text(encoding='utf-8').split() for otro in destino.glob('*.sgf')):
            descartados.append(fichero)
            continue
        v = validate_problem(parse_sgf(texto))
        if v['has_error'] or v['has_broken'] or 'RIGHT' not in texto.upper():
            sys.exit(f'{fichero} no es valido: {v["issues"]}')
        destino.mkdir(parents=True, exist_ok=True)
        (destino / fichero).write_bytes(datos)
        r = lecciones[lid]
        problemas.append({'problem_id': fichero[:-4], 'sgf_path': f'guo_juan/problems_std/{lid}/{fichero}',
                          'color_to_play': v['color_to_play'], 'set_id': r['collectionId'],
                          'collection': r['collectionName'], 'chapter': r['lessonName'],
                          'difficulty': r['lessonDifficulty']})
    anadir(CATALOGO, filas)
    anadir(GJ / 'all_lessons.json', filas)
    anadir(GJ / 'all_problems.json', fichas)
    if problemas:
        (GJ / 'importar_problemas.json').write_bytes((json.dumps(problemas, ensure_ascii=False, indent=1) + '\n').encode('utf-8'))
    print(f'{len(filas)} lecciones y {len(problemas)} problemas incorporados. '
          f'Repetidos, descartados: {len(descartados)} {descartados or ""}')
    for c, n in sorted(Counter(x['collection'] for x in problemas).items()):
        print(f'  {c}: {n} problemas')


if __name__ == '__main__':
    main()
