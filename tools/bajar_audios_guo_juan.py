#!/usr/bin/env python3
"""Baja los audios de las lecciones de Guo Juan y los compara con los del player.

    python tools/bajar_audios_guo_juan.py --ids 1410 1558     solo esas lecciones
    python tools/bajar_audios_guo_juan.py                     todas las del catalogo

- Deja <id>.mp3 en ../audios_guo_juan (fuera del repo) y no toca player/lessons.
- Lo ya bajado se salta: para seguir, se lanza otra vez el mismo comando.
- comparacion.csv: duracion nueva y antigua, diferencia, fecha de subida y bitrate.
- La clave de la sesion se lee del portapapeles y no se guarda. En la consola del
  navegador, con la web abierta:  copy(localStorage.token)
"""
import argparse
import base64
import csv
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
from email.utils import parsedate_to_datetime
from pathlib import Path

API = 'https://api.internetgoschool.com'
REPO = Path(__file__).resolve().parent.parent
CATALOGO = REPO / 'player' / 'lessons_sources' / 'guo_juan_lessons.json'
LECCIONES = REPO / 'player' / 'lessons'
CABECERA = ['id', 'leccion', 'nuevo_s', 'antiguo_s', 'diferencia_s', 'subido', 'kbps', 'MB']


def portapapeles():
    return subprocess.run(['powershell', '-NoProfile', '-Command', 'Get-Clipboard -Raw'],
                          capture_output=True, text=True).stdout


def caducidad(token):
    datos = token.split('.')[1]
    return json.loads(base64.urlsafe_b64decode(datos + '=' * (-len(datos) % 4)))['exp']


def pedir_token(rechazada=None):
    """Clave de la sesion: la que ya este en el portapapeles o, si no sirve, la pide."""
    while True:
        m = re.search(r'eyJ[\w-]+\.eyJ[\w-]+\.[\w-]+', portapapeles())
        if m and m[0] != rechazada and caducidad(m[0]) > time.time():
            print('Clave leida. Vale hasta', time.strftime('%d-%m-%Y %H:%M', time.localtime(caducidad(m[0]))))
            return m[0]
        print('\nNo hay clave en el portapapeles.' if not m else '\nLa clave del portapapeles ya no sirve: recarga la web.')
        input('En la consola del navegador:  copy(localStorage.token)\nDespues pulsa Intro aqui, sin pegar nada... ')


def consulta(ruta, token):
    req = urllib.request.Request(API + ruta, headers={'Authorization': f'Bearer {token}', 'Accept': 'application/json'})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)


def clave_valida(token):
    try:
        consulta('/api/lessons?include=1410', token)
        return True
    except urllib.error.HTTPError as e:
        if e.code == 401:
            return False
        raise


def pase(lid, token):
    return consulta(f'/api/lessons/watch-auth/check?lessonId={lid}', token)['lectureToken']


def bajar(lid, lt, destino):
    """Baja el audio a destino y devuelve su fecha de subida."""
    with urllib.request.urlopen(f'{API}/lectures/{lid}/{lid}.mp3?lt={lt}', timeout=60) as r:
        with open(destino, 'wb') as f:
            shutil.copyfileobj(r, f)
        esperado, fecha = r.headers.get('Content-Length'), r.headers.get('Last-Modified')
    if esperado and destino.stat().st_size != int(esperado):
        raise OSError('descarga incompleta')
    return parsedate_to_datetime(fecha) if fecha else None


def duracion(fichero):
    r = subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', str(fichero)],
                       capture_output=True, text=True)
    try:
        return float(r.stdout)
    except ValueError:
        raise OSError(f'ffprobe no puede leer {fichero.name}') from None


def es(n, dec=2):
    return f'{n:.{dec}f}'.replace('.', ',')


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--ids', type=int, nargs='+', help='solo estas lecciones')
    ap.add_argument('--out', type=Path, default=REPO.parent / 'audios_guo_juan', help='carpeta de destino')
    args = ap.parse_args()
    if not shutil.which('ffprobe'):
        sys.exit('No encuentro ffprobe.')

    filas = json.loads(CATALOGO.read_text(encoding='utf-8'))['rows']
    nombres = {r['lessonId']: ' - '.join(x.strip() for x in (r['lessonName'], r['lessonSuffix']) if x) for r in filas if r}
    ids = args.ids or sorted(nombres)
    fuera = [i for i in ids if i not in nombres]
    if fuera:
        sys.exit(f'No estan en el catalogo: {fuera}')
    antiguos = {p.stem: p for p in LECCIONES.rglob('*.ogg')}
    args.out.mkdir(parents=True, exist_ok=True)
    pendientes = [i for i in ids if not (args.out / f'{i}.mp3').exists()]
    print(f'{len(ids)} lecciones, {len(ids) - len(pendientes)} ya bajadas, {len(pendientes)} por bajar en {args.out}')
    if not pendientes:
        return

    token = pedir_token()
    informe = args.out / 'comparacion.csv'
    nuevo_informe = not informe.exists()
    fallos, distintas = [], []
    with open(informe, 'a', newline='', encoding='utf-8-sig' if nuevo_informe else 'utf-8') as f:
        w = csv.writer(f, delimiter=';')
        if nuevo_informe:
            w.writerow(CABECERA)
        for n, lid in enumerate(pendientes, 1):
            parcial, final = args.out / f'{lid}.part', args.out / f'{lid}.mp3'
            try:
                while True:
                    if caducidad(token) <= time.time():
                        print('\nLa clave ha caducado.')
                        token = pedir_token(token)
                    try:
                        lt = pase(lid, token)
                        break
                    except urllib.error.HTTPError as e:
                        if e.code != 401:
                            raise
                        if clave_valida(token):
                            raise PermissionError('la web no da acceso a esta leccion') from None
                        print('\nLa web ya no acepta la clave.')
                        token = pedir_token(token)
                fecha = bajar(lid, lt, parcial)
                seg, mb = duracion(parcial), parcial.stat().st_size / 1e6
                viejo = duracion(antiguos[str(lid)]) if str(lid) in antiguos else None
            except (OSError, KeyError, ValueError) as e:
                parcial.unlink(missing_ok=True)
                fallos.append(lid)
                print(f'[{n}/{len(pendientes)}] {lid} FALLO: {type(e).__name__} {e}')
                continue
            dif = None if viejo is None else seg - viejo
            w.writerow([lid, nombres[lid], es(seg), '' if viejo is None else es(viejo), '' if dif is None else es(dif),
                        fecha.strftime('%Y-%m-%d') if fecha else '', round(mb * 8000 / seg), es(mb)])
            f.flush()
            os.replace(parcial, final)
            aviso = 'sin audio antiguo' if dif is None else f'dif {dif:+.2f} s'
            if dif is None or abs(dif) >= 0.5:
                distintas.append(lid)
                aviso += '  <-- MIRAR'
            print(f'[{n}/{len(pendientes)}] {lid} {nombres[lid]}: {mb:.1f} MB, {seg:.0f} s, '
                  f'subido {fecha:%d-%m-%Y}, {aviso}' if fecha else f'[{n}/{len(pendientes)}] {lid}: {mb:.1f} MB, {aviso}')

    print(f'\nBajadas: {len(pendientes) - len(fallos)}. Fallos: {len(fallos)} {fallos or ""}')
    print(f'Con duracion distinta (0,5 s o mas) o sin audio antiguo: {len(distintas)} {distintas or ""}')
    print('Detalle en', informe)


if __name__ == '__main__':
    try:
        main()
    except KeyboardInterrupt:
        print('\nParado. Lanza el mismo comando para seguir.')
