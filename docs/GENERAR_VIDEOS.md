# Generar los vídeos de las lecciones sin reproducirlas

```
python tools/generar_videos.py --ids 2224 900921
python tools/generar_videos.py --fuente awesome --curso "Double Hane"
python tools/generar_videos.py --fuente awesome
```

- Abre `player.html` en Chrome sin ventana, con los ficheros de `player/` del PC, y captura el tablero solo en los instantes en que cambia. `ffmpeg` monta las imágenes con el audio.
- Incluye el puntero de Guo Juan (`--sin-puntero` lo quita) y el dibujo a mano de Awesome Baduk.
- **Puntero:** los datos cuentan desde el borde de la casilla, así que la intersección `i` está en `i + 0,5`. En `player.html` está desactivado por CSS y su cálculo no resta ese medio punto.
- Sale a `../GoVideos/Lecciones`, 1080×1080 a 25 imágenes por segundo. Lo ya hecho se salta.
- Si se renombran `loadLesson`, `syncToAudio`, `rawEvents`, `changeList` o `drawData` en `player.html`, hay que cambiarlos también aquí.
- Con `--fuente`, antes compara cada lección del PC con la del servidor. Las que no coinciden se avisan y no se hacen.
- `--procesos` son los vídeos a la vez: por defecto, la cuarta parte de los hilos del procesador.
- Tres lecciones de Awesome Baduk pasarían del límite de ruta de Windows: su fichero solo lleva «Clip NN».
- `python tools/unir_videos.py` junta en `../GoVideos/Lecciones` el mejor vídeo de cada lección y aparta los demás en `../GoVideos/_viejos`. Sin `--apply` solo enseña lo que haría.
