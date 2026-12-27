# Actualizar las lecciones y problemas de Guo Juan

Primera vez: 27-dic-2026 (40 lecciones, 231 problemas y los audios mejorados que la web subió el 25-dic-2026).

## Traer lo nuevo
1. Lista de problemas: la web la tiene en memoria, no la da ninguna petición. Se saca desde la consola del navegador y se guarda como `problemas_web.json`.
2. `python tools/bajar_lecciones_nuevas_guo_juan.py`: lecciones que no están en el catálogo y problemas que no están en `all_problems.json`, a `../guo_juan_nuevas`. La clave se lee del portapapeles (`copy(localStorage.token)` en la consola).
3. `python tools/incorporar_guo_juan.py ../guo_juan_nuevas --problemas problemas_web.json` y `player/merge_lessons.bat`: SGF, catálogos y `guo_juan/importar_problemas.json`.
4. `python tools/colocar_lecciones_guo_juan.py`: ficheros de cada lección en `player/lessons` y `lecciones_nuevas.tar` para el servidor.
5. En el servidor: descomprimir el `.tar`, subir `all_lessons.json` y lanzar `importar_problemas_guo_juan.py` (ensayo; con `--apply`, escribe).

Los problemas entran en el chapter que ya existe, salvo que ya esté empezado: entonces no se toca y se avisa. Los chapters nuevos entran ocultos.

## Audios mejorados
- `python tools/bajar_audios_guo_juan.py`: todos los audios a `../audios_guo_juan` y `comparacion.csv`. Los mejorados son los subidos desde diciembre de 2026; el resto son los de siempre, y en ellos la diferencia de duración no significa nada.
- `python tools/cambiar_audio_videos.py`: pone el audio mejorado en los vídeos ya grabados, sin regrabarlos.

- `python tools/poner_audios_guo_juan.py`: los pone en el player, en el PC y en el servidor. Los antiguos quedan en `../audios_guo_juan_antiguos`; con `--restaurar` se vuelve a ellos. Si se cambian otra vez, hay que subir el `?v=` del `.ogg` en `player.html`.

## A tener en cuenta
- La 1269 tenía el audio cortado en el minuto 17:17; el mejorado está entero.
- La web ha retirado 60 lecciones que sí están en el catálogo. No se borran.
- `guo_juan/all_collections.json` no se actualiza: solo lo usó la importación inicial.
