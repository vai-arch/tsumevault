#!/usr/bin/env python3
"""Pone el audio nuevo en los videos ya grabados de Guo Juan, sin regrabarlos.

    python tools/cambiar_audio_videos.py --ids 1410      solo esos videos
    python tools/cambiar_audio_videos.py                 todos los que ya tienen audio mejorado

- La imagen se copia tal cual. Los originales no se tocan: los nuevos van a otra carpeta
  con la misma estructura y los mismos nombres.
- Mide el desfase entre el sonido del video y el audio nuevo, al principio y al final, y
  coloca el nuevo en su sitio. Si no cuadra, no hace ese video y lo apunta.
- Lo ya hecho se salta: para seguir, se lanza otra vez el mismo comando.
Necesita ffmpeg y numpy.
"""
import argparse
import csv
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np

GO = Path(__file__).resolve().parent.parent.parent
MEJORADOS_DESDE = '2026-12-01'   # los subidos antes son los de siempre, sin mejorar
HZ = 100                         # precision de la medida: 10 ms
TRAMO = 180                      # segundos que se comparan al principio y al final
MARGEN = 5                       # desfase maximo que se busca, en segundos
PARECIDO_MIN = 0.5
DERIVA_MAX = 0.15                # diferencia maxima entre el desfase inicial y el final


def ejecutar(*cmd):
    r = subprocess.run([str(c) for c in cmd], capture_output=True, stdin=subprocess.DEVNULL)
    if r.returncode:
        raise OSError(r.stderr.decode('utf-8', 'replace').strip()[-300:] or f'{cmd[0]} ha fallado')
    return r.stdout


def volumen(fichero):
    """Volumen del audio cada 10 ms, en la linea de tiempo del fichero."""
    pcm = np.frombuffer(ejecutar('ffmpeg', '-v', 'error', '-i', fichero, '-map', '0:a:0', '-af',
                                 'aresample=8000:async=1:first_pts=0', '-ac', 1, '-f', 's16le', '-'), dtype=np.int16)
    n = 8000 // HZ
    pcm = pcm[:len(pcm) // n * n].reshape(-1, n).astype(np.float32)
    return np.log10(np.sqrt((pcm ** 2).mean(axis=1)) + 30)


def desfase(video, audio, ini):
    """Segundos que el audio va retrasado en el video, y parecido (0 a 1), en el tramo que empieza en ini."""
    m = MARGEN * HZ
    a = audio[ini:ini + TRAMO * HZ]
    mejor = (0, -1.0)
    for d in range(-m, m + 1):
        x0 = max(0, -(ini + d))
        v = video[max(0, ini + d):ini + d + len(a)]
        b = a[x0:x0 + len(v)]
        if len(b) < len(a) // 2 or b.std() == 0 or v.std() == 0:
            continue
        r = float(np.corrcoef(b, v)[0, 1])
        if r > mejor[1]:
            mejor = (d, r)
    return mejor[0] / HZ, mejor[1]


def mejorados(audios):
    with open(audios / 'comparacion.csv', encoding='utf-8-sig', newline='') as f:
        return {int(r['id']) for r in csv.DictReader(f, delimiter=';') if (r['subido'] or '') >= MEJORADOS_DESDE}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--ids', type=int, nargs='+', help='solo estos videos')
    ap.add_argument('--videos', type=Path, default=GO / 'GoVideos' / 'Guo Juan')
    ap.add_argument('--audios', type=Path, default=GO / 'audios_guo_juan')
    ap.add_argument('--out', type=Path, default=GO / 'GoVideos' / 'Guo Juan - audio nuevo')
    args = ap.parse_args()

    buenos = mejorados(args.audios)
    trabajo, sin_audio, hechos = [], [], 0
    for v in sorted(args.videos.rglob('*.mp4')):
        m = re.search(r'\[ID(\d+)\]', v.name)
        if not m or (args.ids and int(m[1]) not in args.ids):
            continue
        lid, destino = int(m[1]), args.out / v.relative_to(args.videos)
        if lid not in buenos or not (args.audios / f'{lid}.mp3').exists():
            sin_audio.append(lid)
        elif destino.exists():
            hechos += 1
        else:
            trabajo.append((lid, v, destino))
    gb = sum(v.stat().st_size for _, v, _ in trabajo) / 1e9
    print(f'{len(trabajo)} videos por hacer ({gb:.1f} GB), {hechos} ya hechos, '
          f'{len(sin_audio)} sin audio mejorado (o aun sin bajar)')
    if not trabajo:
        return
    args.out.mkdir(parents=True, exist_ok=True)
    print(f'Destino: {args.out} ({shutil.disk_usage(args.out).free / 1e9:.0f} GB libres)\n')

    fallos = []
    for n, (lid, v, destino) in enumerate(trabajo, 1):
        parcial = destino.with_name(f'{lid}.part.mp4')
        try:
            mp3 = args.audios / f'{lid}.mp3'
            vv, va = volumen(v), volumen(mp3)
            d1, r1 = desfase(vv, va, 0)
            d2, r2 = desfase(vv, va, max(0, min(len(vv), len(va)) - (TRAMO + MARGEN) * HZ))
            medida = f'desfase {d1:+.2f} s al principio y {d2:+.2f} al final, parecido {r1:.2f} y {r2:.2f}'
            if min(r1, r2) < PARECIDO_MIN or abs(d1 - d2) > DERIVA_MAX:
                raise ValueError('no cuadra: ' + medida)
            d = (d1 + d2) / 2
            filtro = f'adelay={d * 1000:.0f}:all=1' if d >= 0 else f'atrim=start={-d:.3f},asetpts=PTS-STARTPTS'
            destino.parent.mkdir(parents=True, exist_ok=True)
            ejecutar('ffmpeg', '-v', 'error', '-y', '-i', v, '-i', mp3, '-map', '0:v:0', '-map', '1:a:0',
                     '-c:v', 'copy', '-af', filtro, '-c:a', 'aac', '-b:a', '96k', '-movflags', '+faststart', parcial)
            os.replace(parcial, destino)
            print(f'[{n}/{len(trabajo)}] {lid} OK, {medida}')
        except (OSError, ValueError) as e:
            parcial.unlink(missing_ok=True)
            fallos.append(lid)
            print(f'[{n}/{len(trabajo)}] {lid} NO HECHO: {e}')

    print(f'\nHechos: {len(trabajo) - len(fallos)}. No hechos: {len(fallos)} {fallos or ""}')


if __name__ == '__main__':
    try:
        main()
    except KeyboardInterrupt:
        sys.exit('\nParado. Lanza el mismo comando para seguir.')
