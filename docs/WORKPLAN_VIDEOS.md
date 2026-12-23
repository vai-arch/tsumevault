# WORKPLAN_VIDEOS — Biblioteca de vídeos de Go

Estado: **entregas 1, 2 y 3 desplegadas y dadas por buenas por Victor el 22-dic-2026. Copias a 720p, probadas con tres vídeos reales y programadas a diario a las 22:13 en su PC de casa. Pendiente: ver la primera pasada automática.**
Base revisada: `main` en `5d121b8` (21-dic-2026). Requisito en Notion: TVREQ-103.
Sustituye a la especificación 1.7 que hizo otra IA.

| Entrega | Qué da | Rama |
|---|---|---|
| 0. Prueba | Comprobar con datos reales lo que YouTube devuelve | `videos-prueba` (hecha; resultado en la sección 4) |
| 1. Servidor | Canales, playlists, vídeos y revisión diaria | `videos-servidor` |
| 2. App | Página de vídeos: biblioteca, canales, novedades y reproductor | `videos-app` |
| 3. PC | Copias de seguridad de los vídeos | `videos-copias` |

Cada entrega sirve sin las siguientes.

---

## 1. Qué tendrás

- Una página de vídeos en TsumeVault, en el móvil y en el PC, que se abre por tu biblioteca.
- Los canales que sigues, con su catálogo completo para elegir: playlists enteras o vídeos sueltos.
- El vídeo se ve dentro de la app, desde YouTube, y sigue por donde lo dejaste en cualquier dispositivo.
- Una copia en tu PC de los vídeos que elijas.

**Fuera de la primera versión:** bookmarks de posiciones, conversión de vídeos antiguos, vídeos que exigen iniciar sesión, notas, y ver la copia local desde la app.

## 2. Decisiones cerradas

**Biblioteca**
- Arriba, los vídeos a medias, del último visto al más antiguo. Debajo, los pendientes, por fecha de añadido. Con una playlist, igual: a medias arriba y debajo su orden (23-dic); «Next» sigue el curso. En el filtro solo salen las playlists elegidas enteras.
- Filtros: canal, playlist, etiqueta, visto o pendiente, y texto del título.
- «Visto» se marca a mano, o solo al pasar del 90 % del vídeo. Se puede desmarcar.
- Quitar un vídeo no borra su copia: pasa a la lista de copias sobrantes. Un vídeo quitado no vuelve a entrar solo, aunque su playlist siga añadida.

**Canales y playlists**
- El primer día se ofrece todo el catálogo, sin distinguir por antigüedad.
- Después, lo nuevo de un canal sale en Novedades, donde se añade o se descarta. Lo descartado no vuelve a salir.
- Lo que se añada a una playlist que ya elegiste entera, entra solo.
- De una playlist solo entran los vídeos de canales que sigues. Los demás se cuentan («3 de otros canales») y se pueden añadir sueltos.

**Tipos de vídeo**
- Shorts: ocultos en catálogo y novedades, con un interruptor por canal. Los de una playlist elegida entera sí entran.
- Directos terminados: aparecen con su marca, pero sin copia automática.
- Solo para miembros: aparecen marcados, sin copia posible.
- Un vídeo que desaparece de YouTube sigue en la biblioteca, marcado, con el nombre de su copia si la hay.

**Copias**
- Descarga directa a 720p como máximo, en AV1 si existe, con el sonido original. Sin conversión.
- Activadas por defecto al añadir un vídeo; se pueden quitar uno a uno.
- Nada se borra solo.

## 3. Datos medidos el 21-dic

| | Dato |
|---|---|
| Tamaño de los cuatro canales | Triton 404 vídeos, dwyrin unos 2.200, Go Games Series 675, Awesome Baduk 596 |
| Original de YouTube a 1080p (33 min) | 133 MB, ya en AV1 |
| Reconvertido a H.264 CRF 18 | 365 MB, 21 min de proceso |
| Reconvertido a AV1 RF 35 | Unos 142 MB (estimado), unos 45 min de proceso |
| 720p con sonido original | 88 MB, sin proceso |
| dwyrin reciente, 720p | Unos 300 MB por hora de media |
| dwyrin de 2010, H.264 | 450–670 MB por hora |

Conclusión: convertir lo que ya viene en AV1 no compensa. En los antiguos en H.264 podría compensar; por eso se guardan códec y MB por minuto.

---

## 4. Entrega 0: prueba (hecha el 21-dic)

Un programa de solo lectura, ya retirado del repositorio (está en la rama `videos-prueba`). Sus respuestas reales, recortadas, son `tests/videos_fixtures.json`.

| Canal | Subidas | Vídeos | Shorts | Directos | Solo miembros | Horas de vídeos | En ninguna playlist |
|---|---|---|---|---|---|---|---|
| Triton Baduk | 364 | 198 | 31 | 135 | 41 | 82 | 11 |
| dwyrin | 2.256 | 2.129 | 2 | 125 | 1 | 1.242 | 838 |
| Go Games Series | 555 | 476 | 79 | – | 121 | 239 | 63 |
| Awesome Baduk | 596 | 180 | 416 | – | – | 44 | 50 |

- **Las listas ocultas funcionan:** cada subida está en una y solo una (`UULF` vídeos, `UUSH` shorts, `UULV` directos). El plan B queda por si dejan de hacerlo.
- **Los vídeos para miembros no salen en las subidas:** hay que leer su lista aparte (`UUMO`).
- **Los estrenos traen datos de directo** aunque son vídeos normales (19 en Awesome Baduk): manda la lista, no ese dato.
- **Cupo:** 391 unidades de 10.000 para los cuatro canales. Da para leerlos enteros cada día, sin lecturas parciales.
- **Todos se pueden incrustar.**
- **dwyrin tiene vídeos de otros juegos** (Total War, SimCity): no conviene añadir el canal entero.
- **Espacio:** 1.607 horas de vídeos. Al ritmo de dwyrin (300 MB por hora los recientes, el doble los antiguos), todo pasaría de 500 GB.

## 5. Entrega 1: servidor

**VS1 — Base de datos.** `/opt/tsumevault/videos/videos.db`, separada de `tsumeVault.db` y con su propio candado. Un fallo aquí no afecta a los problemas ni a la sincronización.

| Tabla | Contenido |
|---|---|
| `channels` | Canal, si se sigue, si muestra shorts, última revisión y último error |
| `playlists` | Playlist, canal, si se eligió entera, última revisión |
| `videos` | Título original, canal, fecha, duración, tipo (vídeo, short, directo), solo miembros, si se puede incrustar, si sigue en YouTube, si es novedad o está descartado |
| `playlist_items` | Vídeo, playlist y posición |
| `library` | Fecha de añadido, visto, segundo por el que iba, si quiere copia, fecha en que se quitó |
| `tags`, `video_tags` | Etiquetas propias, separadas de las de los problemas |
| `copies` | Estado, archivo, tamaño, duración, códecs, resolución, idioma del sonido, PC, fecha, intentos y error; tamaño y códec anteriores si algún día se convierte |

`copies.mb_per_min` lo calcula la propia base de datos a partir del tamaño y la duración: nunca se desfasa.

**VS2 — Lectura de YouTube**, en `server/videos_yt.py`, solo con la biblioteca estándar. Guarda los títulos originales, no los traducidos. Si se acaba el cupo del día, para y sigue al siguiente.

**VS3 — Rutas**, en `server/videos_api.py`, con el mismo token que el resto y fuera del candado de los problemas, como el archivo y Fox. Si el módulo falla al cargar, las rutas no existen y lo demás sigue igual.

| Ruta | Para qué |
|---|---|
| `GET /videos/library` | Biblioteca, con filtros |
| `GET /videos/channels`, `GET /videos/catalog` | Canales; catálogo de uno, por playlists y sueltos |
| `GET /videos/news` | Novedades |
| `POST /videos/channel` | Seguir, dejar de seguir, shorts sí o no |
| `POST /videos/select` | Añadir o quitar vídeos y playlists |
| `POST /videos/state` | Visto, posición, copia sí o no |
| `POST /videos/tags` | Crear, renombrar, borrar y asignar etiquetas |
| `GET /videos/copies`, `POST /videos/copy` | Copias pendientes y hechas; resultado de una (lo usa el PC) |

**VS4 — Revisión diaria**, en un hilo del propio servidor, como la de Fox. A las 05:05 UTC, entre Fox (04:30) y el archivo (05:37). No hay que instalar nada en el VPS.
- Canales y playlists se revisan todos los días.
- Un canal que falla no impide revisar los demás.
- Un vídeo solo se marca como desaparecido si falta en dos revisiones seguidas.

**VS5 — Copia de seguridad y vigilancia.** `backup_db.sh` incluye `videos.db`, con la misma rotación. Como `diario.bat` ya baja al PC la carpeta de copias, **también tendrás `videos.db` en el PC sin hacer nada más**. En ⚙ → Estado del servidor: última revisión, errores y copias pendientes.

**VS6 — Despliegue.** `_subir_servidor.bat` sube los dos ficheros y también la clave, si está en `videos\youtube_key.txt` de ese PC. No hay que hacer nada a mano en el VPS. `docs/SERVIDOR.md`, actualizado.

**Detalles de lo entregado**
- Añadir un enlace pegado: canal, vídeo suelto (también de un canal que no se sigue) o playlist de un canal seguido.
- Un vídeo de miembros que se abre a todos pasa a pedir copia solo.
- Si YouTube devuelve menos de la mitad de los vídeos que ya se conocían, no se toca nada y se avisa.
- Dejar de seguir un canal no cambia la biblioteca; al volver a seguirlo, lo publicado entre medias no llena las novedades.
- Los reintentos de la revisión diaria son los mismos que los de Fox (`daily_due`).

## 6. Entrega 2: app

**VA1 — Página** `videos.html` con `js/videos.js`, con el aspecto y la forma de moverse del archivo de partidas. En `tsumevault.html` solo cambia una cosa: un botón ▶ junto al de 棋.

**VA2 — Vistas.** Pocos textos en pantalla y explicaciones en los tooltips.
- **Library:** la de la sección 2. Cada fila lleva miniatura, título, canal, duración y barra de avance.
- **Channels:** canal → playlists → vídeos, más un grupo con los que no están en ninguna. Buscador y selección múltiple.
- **New:** novedades, con contador en la pestaña.
- **Copies:** copias ordenables por MB/min, filtro por códec, total ocupado y sobrantes.

**VA3 — Reproductor.** El oficial de YouTube, incrustado.
- Guarda la posición cada 15 segundos, al pausar y al salir.
- Botón ↗ para abrirlo en YouTube en el mismo segundo.
- Si el vídeo no se puede incrustar, solo sale ↗. En ese caso no se puede saber por dónde ibas.

**VA4 — Etiquetas.** Dos grupos para empezar: tema (apertura, joseki, medio juego, final, tsumego, partida comentada…) y nivel (DDK, SDK, dan…). La idea viene de BadukTube, que estaba anotado en el requisito. Se pueden cambiar y crear otras.

**VA5 — Sin conexión.** Se ve la última lista guardada. Los cambios necesitan conexión, y la app lo avisa.

**VA6 — Service worker.** Añadir los ficheros nuevos y excluir `/videos/`, para que nunca sirva datos viejos.

**Detalles de lo entregado**
- Al abrir un vídeo se pregunta al servidor por dónde iba, para seguir lo que se vio en otro dispositivo; empieza 3 segundos antes.
- «Next ▶» pasa al siguiente de la lista que se está viendo: con el filtro de playlist, el siguiente del curso.
- Quitar y descartar se pueden deshacer desde el aviso.
- Al reabrir un vídeo a medias no se guarda nada hasta que el reproductor llega a donde se iba, ni durante los anuncios (23-dic: un «segundo 3» había borrado lo visto).
- El botón de la copia dice cómo está («Will be copied», «No copy», «Copied», «Copy failed») y avisa al cambiarlo; los que no se van a copiar llevan «no copy» en la lista (23-dic: «⬇ Copy» se entendía al revés).
- Un vídeo que no está en la biblioteca se puede ver, con un aviso de que no se guarda por dónde se va y el botón para añadirlo (decidido el 23-dic).
- En el móvil, «atrás» vuelve a la lista y pausa; tumbado, el vídeo ocupa la pantalla.

## 7. Entrega 3: copias en el PC

`videos_copiar.bat`, con la misma forma de trabajar que `mejorar_analisis.bat`: a mano o programado a diario, un `.ini` por PC fuera de git, un registro y nunca dos a la vez.

**Cómo funciona**
1. Pregunta al servidor qué falta por copiar.
2. Descarga cada vídeo con `yt-dlp` en una carpeta temporal.
3. Lo comprueba: que se abre, que dura lo que debe y que el sonido está en el idioma original.
4. Lo mueve a `<carpeta>\<canal>\<playlist>\<fecha> <título> [id].mkv` y avisa al servidor con sus datos.

Si se corta, sigue la próxima vez y se pierde como mucho el vídeo que estaba a medias.

**Límites** (en el `.ini`)
- 20 vídeos al día, con pausas entre ellos. A 25 minutos de media, unos 2,5 GB al día.
- Para si quedan menos de 20 GB libres en el disco.
- Calidad general y, si hace falta, otra para un canal concreto.

**Errores**
- Solo para miembros, privado o con inicio de sesión: «sin copia posible», y no se reintenta.
- Fallo pasajero: se reintenta otro día, cinco veces como mucho.
- YouTube pide parar o comprobar que no eres un robot: para la pasada entera hasta el día siguiente. No se intenta esquivar.
- Fallan tres vídeos seguidos: para y avisa de que probablemente hay que actualizar `yt-dlp`.

**Detalles de lo entregado**
- Ajustes en `videos\videos_copiar.ini`, que se crea solo la primera vez. La clave del servidor sale de `mejorar_analisis.ini` si ahí está puesta.
- La carpeta lleva un fichero `.tsumevault_copias`: si falta (disco sin conectar, ruta cambiada), no toca nada.
- Una copia borrada a mano se repone; una hecha cuyo aviso no llegó al servidor no se descarga otra vez.
- Las copias se pueden comprimir con otro programa: mismo sitio, mismo nombre y `.mkv`. La siguiente pasada comprueba cada archivo, apunta el tamaño y el códec nuevos y recuerda los de la descarga. Si quedó mal, se vuelve a descargar.
- **Carpetas por playlist (decidido el 23-dic):** la primera de las elegidas que lo tiene, en el orden del canal; si ninguna, `_Sueltos`. Al elegir después su playlist, sale de `_Sueltos`; de la carpeta de una playlist no se mueve. Lo que se mueva a mano a otro sitio se respeta y se apunta.
- Junto a las carpetas, `<playlist>.m3u8` para VLC, con las copias que haya en el orden del curso, estén en la carpeta que estén.
- La carpeta de cada playlist queda fijada en `.tsumevault_carpetas.json`: si YouTube le cambia el nombre, sigue siendo la misma.
- `--max 0` solo ordena, sin descargar.
- `--ver` enseña lo que falta y cuánto ocuparía, sin descargar.

**Dónde:** solo en el PC de casa, en `D:\Go\GoVideos`. No se lanza en el portátil.

**Primera descarga real (22-dic):** 3 vídeos de Triton Baduk, 110 minutos, 345 MB (3,1 MB por minuto), en 1 minuto y sin errores. Se ven y se oyen bien.

---

## 8. Riesgos

| Riesgo | Qué se hace |
|---|---|
| Las listas ocultas de YouTube dejan de funcionar | Plan B por duración; nunca se oculta un vídeo en la duda |
| YouTube cambia y `yt-dlp` falla | Solo afecta a las copias; el aviso dice que hay que actualizarlo |
| Descargar va, en general, contra las condiciones de YouTube | Uso personal, ritmo bajo y sin saltarse bloqueos ni pagos. La biblioteca funciona sin las copias |
| Romper los problemas o la sincronización | Base de datos, módulos y candado aparte; las pruebas de siempre deben dar lo mismo |
| La clave de YouTube acaba en git, que es público | Solo en el VPS; una prueba busca claves en los ficheros del repositorio |
| Catálogos grandes (2.200 vídeos) lentos en el móvil | Listas por páginas, como en el archivo |
| Se llena el disco | Tope diario, mínimo libre y total a la vista |

## 9. Pruebas

**Automáticas**

| Batería | Qué usa | Comprobaciones |
|---|---|---|
| `tests/test_videos_api.py` | Servidor de verdad y YouTube simulado | 96 |
| `tests/test_videos_page.js` | Funciones de la página y service worker | 18 |
| `tests/test_videos_browser.py` | Recorrido en Chrome, PC y móvil, con un reproductor falso | 41 |
| `tests/test_videos_copiar.py` | Servidor y ffmpeg de verdad, `yt-dlp` falso | 38 |

También hay casos nuevos en `test_backup.py` y `test_ai.js`. Las baterías anteriores dan lo mismo que en `main`.

**Lo que no se ha podido probar aquí** (sin acceso a YouTube ni a Windows): el reproductor de YouTube de verdad, las descargas de `yt-dlp` desde el programa y los `.bat`.

**De Victor, en producción**
- Entrega 1: añadir un canal y ver que los números cuadran.
- Entrega 2: ver un vídeo en el PC y seguirlo en el móvil.
- Entrega 3: copiar cinco vídeos y abrirlos.

## 10. Orden

1. Copia de la base de datos y despliegue de `videos-copias` (lleva las tres entregas).
2. Seguir solo Triton y comprobar que los números cuadran con la tabla de la sección 4. Después, los otros tres.
3. Ver un vídeo en el PC y seguirlo en el móvil.
4. Elegir carpeta y copiar tres vídeos (`videos_copiar.bat --max 3`). Si van bien, programar la tarea diaria (`videos_copiar_programar.bat`).
5. En Google Cloud, limitar la clave a la IP del servidor.
