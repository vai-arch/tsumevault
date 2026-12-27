#!/usr/bin/env python3
"""Genera los videos de las lecciones sin reproducirlas.

    python tools/generar_videos.py --ids 2224 900921
    python tools/generar_videos.py --fuente awesome --curso "Double Hane"     un curso (parte del nombre)
    python tools/generar_videos.py --fuente awesome                         la fuente entera

- Abre player.html en Chrome (sin ventana) con los ficheros del PC, le pide el tablero en cada momento en que
  cambia algo (jugadas, marcas, puntero, dibujo a mano del profesor) y monta las imagenes con ffmpeg.
- Pinta el propio player: piedras, marcas y dibujo salen igual que en pantalla.
- El video va a ../GoVideos/Generados/<tipo>/<coleccion>/<leccion>. Lo ya hecho se salta.
- Con --fuente, antes comprueba que cada leccion del PC es igual que la del servidor. Las que no, se avisan
  y no se hacen (--sin-comprobar lo evita).
Necesita ffmpeg, playwright y Chrome.
"""
import argparse
import base64
import hashlib
import json
import math
import mimetypes
import os
import re
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path
from urllib.parse import unquote, urlparse

from playwright.sync_api import sync_playwright

REPO = Path(__file__).resolve().parent.parent
GO = REPO.parent
sys.path.insert(0, str(REPO / 'player'))
from merge_lessons import lesson_dir  # noqa: E402

FPS = 25
LADO = 1080
WEB = 'http://player.local/'
DATOS = 'https://tsumevault.duckdns.org/player/'
SERVIDOR, REMOTO = 'root@46.225.97.185', '/opt/tsumevault/player/lessons'
FUENTES = {'guo_juan': lambda i: i < 900000, 'awesome': lambda i: i >= 900000}

# Se ejecuta dentro de player.html y usa sus propias variables y funciones.
JS = r'''
window.gv = {
  async cargar(id) {
    await loadLesson(id);
    if (!isReady) throw new Error(document.getElementById('status-txt').textContent);
    this.punteros = rawEvents.filter(e => 'pointer' in e).map(e => ({ t: e.time, x: e.pointer[0], y: e.pointer[1] }));
    const trazos = drawData ? drawData.strokes.flatMap(s => s.p.map(p => s.t + p[0])).concat(drawData.clears || []) : [];
    return { jugadas: changeList.map(e => e.time), punteros: this.punteros.map(p => p.t), trazos };
  },
  imagen(t, conPuntero) {
    syncToAudio(t);
    const capas = [...document.querySelectorAll('#board canvas')], W = capas[0].width, H = capas[0].height;
    const c = this.c || (this.c = document.createElement('canvas'));
    c.width = W; c.height = H;
    const x = c.getContext('2d');
    x.fillStyle = '#c4943a'; x.fillRect(0, 0, W, H);
    for (const k of capas) x.drawImage(k, 0, 0, W, H);
    let p = null;
    if (conPuntero) for (const q of this.punteros) { if (q.t > t) break; p = q; }
    if (p && p.x >= 0) {
      // La web cuenta desde el borde de la casilla: la interseccion i esta en i + 0,5
      const px = wgoBoard.getX(p.x - 0.5), py = wgoBoard.getY(p.y - 0.5), r = wgoBoard.stoneRadius * 0.55;
      x.beginPath(); x.arc(px, py, r, 0, 2 * Math.PI);
      x.fillStyle = 'rgba(212,80,48,.35)'; x.fill();
      x.lineWidth = Math.max(2, r / 4); x.strokeStyle = '#d45030'; x.stroke();
    }
    return c.toDataURL('image/jpeg', 0.97).split(',')[1];
  }
};
'''


def limpio(s):
    """Como recSanitize() del grabador de player.html."""
    return re.sub(r'\.+$', '', re.sub(r'[\\/:*?"<>|]', '_', s or '').strip())


def destino(fila, raiz):
    t, c, n, s = (limpio(fila.get(k)) for k in ('typeName', 'collectionName', 'lessonName', 'lessonSuffix'))
    nivel = f'[D{fila["lessonDifficulty"]}]' if fila.get('lessonDifficulty') else ''
    final = f' - {nivel} [ID{fila["lessonId"]}].mp4'
    salida = raiz / t / c / n / (' - '.join(x for x in (t, c, n, s) if x) + final)
    # Windows no admite rutas de mas de 260: en esas, el fichero solo lleva el nombre de la leccion
    return salida if len(str(salida)) < 245 else salida.with_name((s or n) + final)


def audio_de(fila, lecciones):
    """El original sin recomprimir, si esta en el PC; si no, el .ogg del player."""
    lid = fila['lessonId']
    nueva = GO / 'guo_juan_nuevas' / 'lecciones' / str(lid) / f'{lid}.mp3'
    return nueva if nueva.exists() else lecciones / lesson_dir(fila) / f'{lid}.ogg'


def servir(lecciones):
    def ruta(route):
        u = route.request.url.split('?')[0]
        f = None
        if u.startswith(DATOS + 'lessons/') and not u.endswith('.ogg'):
            f = lecciones / unquote(u[len(DATOS + 'lessons/'):])
        elif u.startswith(DATOS):
            f = REPO / 'player' / unquote(u[len(DATOS):])
        elif u.startswith(WEB):
            f = REPO / unquote(urlparse(u).path.lstrip('/'))
        if f and f.is_file():
            route.fulfill(status=200, body=f.read_bytes(), headers={
                'Content-Type': mimetypes.guess_type(f.name)[0] or 'application/octet-stream', 'Access-Control-Allow-Origin': '*'})
        else:
            route.fulfill(status=404, body='', headers={'Access-Control-Allow-Origin': '*'})
    return ruta


def duracion(f):
    r = subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', str(f)],
                       capture_output=True, text=True)
    return float(r.stdout)


def distintas(filas, lecciones):
    """Lecciones cuyos ficheros no son iguales en el PC y en el servidor: {id: motivo}."""
    tipos = sorted({lesson_dir(f).parts[0] for f in filas})
    orden = f'cd {REMOTO} && for t in ' + ' '.join("'" + t + "'" for t in tipos) + '; do ' \
            "find \"$t\" -type f ! -name '*.ogg' -exec md5sum -z {} +; find \"$t\" -name '*.ogg' -printf '%s  %p\\0'; done"
    r = subprocess.run(['ssh', SERVIDOR, orden], capture_output=True, stdin=subprocess.DEVNULL)
    if r.returncode:
        sys.exit('No puedo leer el servidor: ' + r.stderr.decode('utf-8', 'replace').strip())
    remoto = {ruta: h for h, ruta in (x.split('  ', 1) for x in r.stdout.decode('utf-8').split('\0') if x)}
    mal = {}
    for f in filas:
        lid, d = f['lessonId'], lesson_dir(f)
        for sufijo in ('.sgf', '.json', '_draw.json', '.ogg'):
            p = lecciones / d / f'{lid}{sufijo}'
            aqui = None if not p.exists() else str(p.stat().st_size) if sufijo == '.ogg' else hashlib.md5(p.read_bytes()).hexdigest()
            alli = remoto.get(f'{d.as_posix()}/{lid}{sufijo}')
            if aqui != alli:
                mal.setdefault(lid, []).append(f'{sufijo} ' + ('falta en el PC' if aqui is None else
                                                               'falta en el servidor' if alli is None else 'distinto'))
            elif aqui is None and sufijo != '_draw.json':
                mal.setdefault(lid, []).append(f'{sufijo} no existe')
    return mal


def generar(pagina, fila, audio, salida, puntero):
    dur = duracion(audio)
    tiempos = pagina.evaluate('id => gv.cargar(id)', fila['lessonId'])
    momentos = tiempos['jugadas'] + tiempos['trazos'] + (tiempos['punteros'] if puntero else [])
    ultimo = int(dur * FPS)
    cuadros = sorted({0} | {k for t in momentos if (k := math.ceil(t * FPS - 1e-6)) < ultimo})
    salida.parent.mkdir(parents=True, exist_ok=True)
    parcial = salida.with_name(f'{fila["lessonId"]}.part.mp4')
    with tempfile.TemporaryDirectory() as tmp:
        lista, antes = ['ffconcat version 1.0'], None
        for k, sig in zip(cuadros, cuadros[1:] + [ultimo]):
            datos = pagina.evaluate('([t, p]) => gv.imagen(t, p)', [k / FPS + 1e-6, puntero])
            if datos != antes:
                nombre, antes = f'{k}.jpg', datos
                (Path(tmp) / nombre).write_bytes(base64.b64decode(datos))
            lista += [f'file {nombre}', f'duration {(sig - k) / FPS:.2f}']
        lista.append(f'file {nombre}')
        (Path(tmp) / 'lista.txt').write_text('\n'.join(lista))
        r = subprocess.run(
            ['ffmpeg', '-nostdin', '-v', 'error', '-y', '-f', 'concat', '-i', 'lista.txt', '-i', str(audio.resolve()),
             '-map', '0:v', '-map', '1:a', '-vf', f'fps={FPS},scale={LADO}:{LADO}:out_range=tv:out_color_matrix=bt709,format=yuv420p',
             '-c:v', 'libx264', '-preset', 'veryfast', '-tune', 'animation', '-crf', '18', '-g', str(FPS * 5),
             '-colorspace', 'bt709', '-color_primaries', 'bt709', '-color_trc', 'bt709', '-color_range', 'tv',
             '-c:a', 'aac', '-b:a', '96k', '-t', f'{dur:.3f}', '-movflags', '+faststart', str(parcial.resolve())],
            cwd=tmp, capture_output=True, text=True)
        if r.returncode:
            raise OSError(r.stderr[-300:])
    os.replace(parcial, salida)
    return dur, len(cuadros)


class Trabajador:
    """Un Chrome por proceso. Se renueva cada 40 videos y despues de un fallo."""
    def __init__(self, lecciones):
        self.lecciones, self.pagina, self.usos = lecciones, None, 0
        self.pw = sync_playwright().start()
        try:
            self.navegador = self.pw.chromium.launch(channel='chrome')
        except Exception:
            self.navegador = self.pw.chromium.launch()

    def hacer(self, fila, salida, puntero):
        if self.pagina is None or self.usos >= 40:
            if self.pagina:
                self.pagina.close()
            self.pagina, self.usos = self.navegador.new_page(
                viewport={'width': 1400, 'height': 1000}, device_scale_factor=LADO / 720), 0
            self.pagina.route('**/*', servir(self.lecciones))
            self.pagina.goto(WEB + 'player.html', wait_until='load')
            self.pagina.evaluate(JS)
        self.usos += 1
        try:
            return generar(self.pagina, fila, audio_de(fila, self.lecciones), salida, puntero)
        except Exception:
            self.usos = 40
            raise


def empezar(lecciones):
    global trabajador
    trabajador = Trabajador(lecciones)


def tarea(fila, salida, puntero):
    t0 = time.time()
    try:
        dur, cuadros = trabajador.hacer(fila, salida, puntero)
        return dur, f'OK: {dur / 60:.1f} min de video en {time.time() - t0:.0f} s, {cuadros} imagenes, {salida.stat().st_size / 1e6:.1f} MB'
    except Exception as e:
        return None, f'FALLO: {str(e).splitlines()[0] if str(e) else type(e).__name__}'


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    que = ap.add_mutually_exclusive_group(required=True)
    que.add_argument('--ids', type=int, nargs='+')
    que.add_argument('--fuente', choices=FUENTES)
    ap.add_argument('--curso', default='', help='con --fuente, solo los cursos con este texto en el nombre')
    ap.add_argument('--procesos', type=int, default=max(1, (os.cpu_count() or 1) // 4), help='videos a la vez')
    ap.add_argument('--sin-puntero', action='store_true')
    ap.add_argument('--sin-comprobar', action='store_true')
    ap.add_argument('--lecciones', type=Path, default=REPO / 'player' / 'lessons')
    ap.add_argument('--out', type=Path, default=GO / 'GoVideos' / 'Generados')
    args = ap.parse_args()
    filas = {r['lessonId']: r for r in json.loads((REPO / 'player' / 'all_lessons.json').read_text(encoding='utf-8'))['rows']}
    if args.ids:
        if otros := [i for i in args.ids if i not in filas]:
            sys.exit(f'No estan en el catalogo: {otros}')
        elegidas = [filas[i] for i in dict.fromkeys(args.ids)]
    else:
        elegidas = [f for i, f in filas.items() if FUENTES[args.fuente](i) and args.curso.lower() in f['collectionName'].lower()]

    mal = {}
    if args.fuente and elegidas and not args.sin_comprobar:
        print(f'Comparando {len(elegidas)} lecciones con el servidor...')
        mal = distintas(elegidas, args.lecciones)
        print(f'   iguales: {len(elegidas) - len(mal)}, distintas o incompletas: {len(mal)}')
    pendientes = [(f, d) for f in elegidas if f['lessonId'] not in mal and not (d := destino(f, args.out)).exists()]
    minutos = sum(f['lessonLength'] or 0 for f, _ in pendientes)
    print(f'{len(elegidas) - len(mal) - len(pendientes)} ya hechas, {len(pendientes)} por hacer '
          f'({minutos / 60:.1f} h de video), {args.procesos} a la vez.\n', flush=True)

    fallos, hecho, t0 = [], 0, time.time()
    if pendientes:
        with ProcessPoolExecutor(min(args.procesos, len(pendientes)), initializer=empezar, initargs=(args.lecciones,)) as ex:
            futuros = {ex.submit(tarea, f, d, not args.sin_puntero): f for f, d in pendientes}
            try:
                for n, fut in enumerate(as_completed(futuros), 1):
                    dur, texto = fut.result()
                    lid = futuros[fut]['lessonId']
                    if dur is None:
                        fallos.append(lid)
                    hecho += futuros[fut]['lessonLength'] or 0
                    queda = (time.time() - t0) / hecho * (minutos - hecho) / 60 if hecho else 0
                    print(f'[{n}/{len(pendientes)}] {lid} {texto}. Quedan {queda:.0f} min', flush=True)
            except KeyboardInterrupt:
                print('\nParado. Lanza el mismo comando para seguir.', flush=True)
                os._exit(1)
    print(f'\nHechas o ya estaban: {len(elegidas) - len(mal) - len(fallos)} de {len(elegidas)}. Fallos: {len(fallos)} {fallos or ""}')
    if mal:
        print(f'SIN HACER, no coinciden con el servidor ({len(mal)}):')
        for lid, motivos in mal.items():
            print(f'   {lid} {filas[lid]["collectionName"]} - {filas[lid]["lessonName"]}: {", ".join(motivos)}')
    print('En', args.out)


if __name__ == '__main__':
    main()
