#!/usr/bin/env python3
"""Baja las lecciones de Guo Juan que no estan en el catalogo, y los problemas que falten.

    python tools/bajar_lecciones_nuevas_guo_juan.py

- Necesita problemas_web.json (la lista de problemas sacada de la web) en Descargas.
- Deja todo en ../guo_juan_nuevas, sin tocar el repo:
    lecciones/<id>/<id>.mp3, .sgf, .json y ficha.json
    problemas/<leccion>/<fichero>.sgf
  y guo_juan_nuevas.zip con todo menos los audios.
- Lo ya bajado se salta: para seguir, se lanza otra vez el mismo comando.
"""
import argparse
import json
import os
import sys
import time
import urllib.request
import zipfile
from collections import defaultdict
from pathlib import Path

import bajar_audios_guo_juan as gj

TODOS = gj.REPO / 'guo_juan' / 'all_problems.json'


def leer(ruta, token):
    req = urllib.request.Request(gj.API + ruta)
    req.add_unredirected_header('Authorization', f'Bearer {token}')   # no se manda a Amazon si redirige
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read()


def guardar(destino, datos):
    parcial = destino.with_name(destino.name + '.part')
    parcial.write_bytes(datos)
    os.replace(parcial, destino)


def bajar_leccion(ficha, carpeta, token):
    lid = ficha['lessonId']
    carpeta.mkdir(parents=True, exist_ok=True)
    guardar(carpeta / 'ficha.json', json.dumps(ficha, ensure_ascii=False, indent=1).encode('utf-8'))
    for ext in ('sgf', 'json'):
        destino = carpeta / f'{lid}.{ext}'
        if destino.exists():
            continue
        datos = leer(f'/lectures/{lid}/{lid}.{ext}?t={int(time.time() * 1000)}', token)
        if ext == 'json':
            json.loads(datos)
        elif not datos.decode('utf-8-sig').lstrip().startswith('('):
            raise ValueError('lo que llega no es un SGF')
        guardar(destino, datos)
    mp3 = carpeta / f'{lid}.mp3'
    if not mp3.exists():
        parcial = carpeta / f'{lid}.mp3.part'
        gj.bajar(lid, gj.pase(lid, token), parcial)
        gj.duracion(parcial)
        os.replace(parcial, mp3)
    return gj.duracion(mp3)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--problemas', type=Path, default=Path.home() / 'Downloads' / 'problemas_web.json')
    ap.add_argument('--out', type=Path, default=gj.REPO.parent / 'guo_juan_nuevas')
    args = ap.parse_args()
    if not args.problemas.exists():
        sys.exit(f'No encuentro {args.problemas}. Indica donde esta con --problemas')

    tengo = {r['lessonId'] for r in json.loads(gj.CATALOGO.read_text(encoding='utf-8'))['rows'] if r}
    conocidos = {p['problemId'] for p in json.loads(TODOS.read_text(encoding='utf-8'))}
    por_leccion = defaultdict(list)
    for p in json.loads(args.problemas.read_text(encoding='utf-8')):
        if p['problemId'] not in conocidos:
            por_leccion[p['lessonId']].append(p)

    token = gj.pedir_token()
    while not gj.clave_valida(token):
        token = gj.pedir_token(token)
    nuevas = sorted((r for r in gj.consulta('/api/lessons', token)['rows'] if r and r['lessonId'] not in tengo),
                    key=lambda r: r['lessonId'])
    print(f'{len(nuevas)} lecciones nuevas. {sum(map(len, por_leccion.values()))} problemas nuevos '
          f'en {len(por_leccion)} lecciones.\nDestino: {args.out}\n')
    fallos = []

    for n, ficha in enumerate(nuevas, 1):
        lid = ficha['lessonId']
        nombre = ' - '.join(x.strip() for x in (ficha['collectionName'], ficha['lessonName'], ficha['lessonSuffix']) if x)
        try:
            seg = bajar_leccion(ficha, args.out / 'lecciones' / str(lid), token)
            print(f'[{n}/{len(nuevas)}] {lid} {nombre}: {seg:.0f} s')
        except (OSError, KeyError, ValueError) as e:
            fallos.append(f'leccion {lid}')
            print(f'[{n}/{len(nuevas)}] {lid} {nombre} FALLO: {type(e).__name__} {e}')

    hechos = 0
    for lid, lista in sorted(por_leccion.items()):
        carpeta = args.out / 'problemas' / str(lid)
        carpeta.mkdir(parents=True, exist_ok=True)
        faltan = {p['problemId']: p['filename'] for p in lista if not (carpeta / p['filename']).exists()}
        hechos += len(lista) - len(faltan)
        if not faltan:
            continue
        try:
            sgfs = {int(x['id']): x['sgf'] for x in gj.consulta('/api/fetch/sgfs?ids=' + ','.join(map(str, faltan)), token)}
        except (OSError, KeyError, ValueError) as e:
            print(f'Problemas de la {lid} FALLO: {type(e).__name__} {e}')
            sgfs = {}
        for pid, fichero in faltan.items():
            if (sgfs.get(pid) or '').lstrip().startswith('('):
                guardar(carpeta / fichero, sgfs[pid].encode('utf-8'))
                hechos += 1
            else:
                fallos.append(f'problema {fichero}')

    paquete = args.out / 'guo_juan_nuevas.zip'
    with zipfile.ZipFile(paquete, 'w', zipfile.ZIP_DEFLATED) as z:
        for f in sorted(args.out.rglob('*')):
            if f.suffix in ('.sgf', '.json'):
                z.write(f, f.relative_to(args.out).as_posix())
    total = sum(map(len, por_leccion.values()))
    print(f'\nLecciones: {len(nuevas) - sum(f.startswith("leccion") for f in fallos)} de {len(nuevas)}. '
          f'Problemas: {hechos} de {total}.')
    print(f'Fallos: {len(fallos)} {fallos or ""}')
    print('Para adjuntar en el chat:', paquete)


if __name__ == '__main__':
    try:
        main()
    except KeyboardInterrupt:
        print('\nParado. Lanza el mismo comando para seguir.')
