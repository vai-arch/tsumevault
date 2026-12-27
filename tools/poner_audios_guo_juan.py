#!/usr/bin/env python3
"""Pone en el player los audios mejorados de Guo Juan, en el PC y en el servidor.

    python tools/poner_audios_guo_juan.py --ids 1410      solo esas lecciones
    python tools/poner_audios_guo_juan.py                 todas las mejoradas
    ... --restaurar                                       vuelve a los audios antiguos

- Antes de tocar nada copia el .ogg antiguo a ../audios_guo_juan_antiguos. Esa copia nunca se sobrescribe.
- Un audio del servidor solo se cambia si es el mismo que hay en la copia; si no, se avisa y se deja.
- Se sube por tandas y cada audio se cambia de golpe: si se corta, no queda ninguno a medias.
  Para seguir, se lanza otra vez el mismo comando.
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import tarfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / 'player'))
from cambiar_audio_videos import mejorados  # noqa: E402
from merge_lessons import lesson_dir  # noqa: E402

LECCIONES = REPO / 'player' / 'lessons'
SERVIDOR, REMOTO = 'root@46.225.97.185', '/opt/tsumevault/player/lessons'
TANDA = 40


def copiar(origen, destino):
    destino.parent.mkdir(parents=True, exist_ok=True)
    parcial = destino.with_name(destino.name + '.part')
    shutil.copy2(origen, parcial)
    if parcial.stat().st_size != origen.stat().st_size:
        raise OSError(f'copia incompleta de {origen}')
    os.replace(parcial, destino)


def convertir(mp3, ogg):
    parcial = ogg.with_name(ogg.stem + '.part.ogg')
    subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-y', '-i', str(mp3), '-vn', '-c:a', 'libvorbis', '-q:a', '2',
                    str(parcial)], check=True)
    os.replace(parcial, ogg)


def en_servidor():
    r = subprocess.run(['ssh', SERVIDOR, f"cd {REMOTO} && find . -name '*.ogg' -printf '%s %P\\n'"],
                       capture_output=True, stdin=subprocess.DEVNULL)
    if r.returncode:
        sys.exit('No puedo leer el servidor: ' + r.stderr.decode('utf-8', 'replace').strip())
    lineas = (x.split(' ', 1) for x in r.stdout.decode('utf-8').splitlines())
    return {ruta: int(tam) for tam, ruta in lineas}


def subir(rutas):
    orden = (f"cd {REMOTO} && tar -xf - --no-same-owner && find . -name '*.ogg.nuevo' "
             "-exec sh -c 'mv -f \"$1\" \"${1%.nuevo}\"' _ {} ';'")
    p = subprocess.Popen(['ssh', SERVIDOR, orden], stdin=subprocess.PIPE)
    try:
        with tarfile.open(fileobj=p.stdin, mode='w|') as t:
            for ruta in rutas:
                info = t.gettarinfo(LECCIONES / ruta, arcname=ruta + '.nuevo')
                info.mode, info.uid, info.gid, info.uname, info.gname = 0o644, 0, 0, '', ''
                with open(LECCIONES / ruta, 'rb') as f:
                    t.addfile(info, f)
        p.stdin.close()
    except OSError:
        pass
    if p.wait():
        sys.exit('\nSe ha cortado la subida. Lanza el mismo comando para seguir.')


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--ids', type=int, nargs='+', help='solo estas lecciones')
    ap.add_argument('--restaurar', action='store_true', help='vuelve a los audios antiguos')
    ap.add_argument('--audios', type=Path, default=REPO.parent / 'audios_guo_juan')
    ap.add_argument('--copia', type=Path, default=REPO.parent / 'audios_guo_juan_antiguos')
    args = ap.parse_args()

    catalogo = json.loads((REPO / 'player' / 'lessons_sources' / 'guo_juan_lessons.json').read_text(encoding='utf-8'))
    buenos = mejorados(args.audios)
    rutas = {r['lessonId']: f'{lesson_dir(r).as_posix()}/{r["lessonId"]}.ogg' for r in catalogo['rows'] if r['lessonId'] in buenos}
    if args.ids:
        if otros := set(args.ids) - set(rutas):
            sys.exit(f'Sin audio mejorado: {sorted(otros)}')
        rutas = {i: rutas[i] for i in args.ids}
    hechas = args.audios / 'puestos.json'           # tamano del .ogg nuevo de cada leccion ya cambiada en el PC
    puestos = json.loads(hechas.read_text()) if hechas.exists() else {}

    print(f'{len(rutas)} lecciones.\n1. Copia de los antiguos en {args.copia}')
    for i, ruta in rutas.items():
        if not (args.copia / ruta).exists():
            if str(i) in puestos:
                sys.exit(f'Falta la copia antigua de la {i}, que ya estaba cambiada. No sigo.')
            copiar(LECCIONES / ruta, args.copia / ruta)
    print(f'   {len(rutas)} copias, {sum((args.copia / r).stat().st_size for r in rutas.values()) / 1e9:.1f} GB')

    if args.restaurar:
        print('2. Restaurando los antiguos en el PC')
        for ruta in rutas.values():
            copiar(args.copia / ruta, LECCIONES / ruta)
    else:
        faltan = [i for i, r in rutas.items() if puestos.get(str(i)) != (LECCIONES / r).stat().st_size]
        print(f'2. Convirtiendo {len(faltan)} audios en el PC')
        with ThreadPoolExecutor(os.cpu_count()) as ex:
            trabajos = ex.map(lambda i: (convertir(args.audios / f'{i}.mp3', LECCIONES / rutas[i]), i)[1], faltan)
            for n, i in enumerate(trabajos, 1):
                puestos[str(i)] = (LECCIONES / rutas[i]).stat().st_size
                hechas.write_text(json.dumps(puestos))
                print(f'\r   {n}/{len(faltan)}', end='', flush=True)
        print()

    print('3. Servidor')
    remoto = en_servidor()
    subir_estas, raras = [], []
    for i, ruta in rutas.items():
        tam, conocidos = remoto.get(ruta), {(args.copia / ruta).stat().st_size, puestos.get(str(i))}
        if tam == (LECCIONES / ruta).stat().st_size:
            continue
        (subir_estas if tam in conocidos and tam is not None else raras).append(i)
    print(f'   {len(rutas) - len(subir_estas) - len(raras)} ya estaban, {len(subir_estas)} por subir')
    for n in range(0, len(subir_estas), TANDA):
        subir([rutas[i] for i in subir_estas[n:n + TANDA]])
        print(f'\r   {min(n + TANDA, len(subir_estas))}/{len(subir_estas)}', end='', flush=True)
    remoto = en_servidor()
    mal = [i for i, r in rutas.items() if i not in raras and remoto.get(r) != (LECCIONES / r).stat().st_size]
    print(f'\n\nEn el servidor: {len(rutas) - len(raras) - len(mal)} de {len(rutas)} lecciones con el audio '
          f'{"antiguo" if args.restaurar else "nuevo"}.')
    if raras:
        print(f'SIN TOCAR, en el servidor hay un audio distinto del de tu PC: {raras}')
    if mal:
        print(f'NO HAN QUEDADO BIEN: {mal}. Lanza otra vez el mismo comando.')


if __name__ == '__main__':
    try:
        main()
    except KeyboardInterrupt:
        sys.exit('\nParado. Lanza el mismo comando para seguir.')
