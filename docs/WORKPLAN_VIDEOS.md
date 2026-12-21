# WORKPLAN_VIDEOS — Biblioteca de vídeos de Go

Estado: **plan aprobado por Victor el 21-dic-2026. Entrega 0 en marcha.**
Base revisada: `main` en `5d121b8` (21-dic-2026). Requisito en Notion: TVREQ-103.
Sustituye a la especificación 1.7 que hizo otra IA.

| Entrega | Qué da | Rama |
|---|---|---|
| 0. Prueba | Comprobar con datos reales lo que YouTube devuelve | `videos-prueba` |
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
- Arriba, los vídeos a medias, del último visto al más antiguo. Debajo, los pendientes, por fecha de añadido. Al filtrar por una playlist, en el orden de la playlist.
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

## 4. Entrega 0: prueba

Un programa que solo lee y no guarda nada en el servidor, como `kifu_probe`. Se lanza en el PC con la clave de YouTube y deja un informe y unos datos de ejemplo, que serán los de las pruebas automáticas.

Tiene que contestar a esto:

1. ¿Funcionan las listas ocultas de YouTube que separan vídeos (`UULF`), shorts (`UUSH`), directos (`UULV`) y solo para miembros (`UUMO`)? No están documentadas. Si fallan, plan B: el short se reconoce por la duración y la forma de la imagen, y en la duda es un vídeo normal.
2. ¿Cuántos vídeos de cada canal no están en ninguna playlist?
3. ¿Cuánto cupo de la API gasta la primera lectura? Calculo unos cientos de unidades de las 10.000 diarias.
4. ¿Qué vídeos no permiten verse incrustados?

**Antes hace falta** una clave de la API de YouTube, gratuita, que crea Victor en Google Cloud. No va a git.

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

**VS6 — Despliegue.** Añadir los dos ficheros a `_subir_servidor.bat` y la clave al servicio, por ssh, una vez. Actualizar `docs/SERVIDOR.md`.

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

## 7. Entrega 3: copias en el PC

`videos_copiar.bat`, con la misma forma de trabajar que `mejorar_analisis.bat`: a mano o programado a diario, un `.ini` por PC fuera de git, un registro y nunca dos a la vez.

**Cómo funciona**
1. Pregunta al servidor qué falta por copiar.
2. Descarga cada vídeo con `yt-dlp` en una carpeta temporal.
3. Lo comprueba: que se abre, que dura lo que debe y que el sonido está en el idioma original.
4. Lo mueve a `<carpeta>\<canal>\<fecha> <título> [id].mkv` y avisa al servidor con sus datos.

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

**Por decidir en esta entrega:** en qué PC y en qué disco van las copias.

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

**Automáticas** (`tests/test_videos_api.py`, `test_videos_page.js`, `test_videos_copiar.py`), con un YouTube simulado hecho con los datos de la entrega 0:
- Canal nuevo, canal repetido y cupo agotado a mitad.
- Playlist con vídeos de otros canales, y qué pasa al seguir después ese canal.
- Un vídeo quitado no vuelve; uno descartado no sale otra vez.
- Shorts, directos, solo miembros y vídeos desaparecidos.
- Posición y visto desde dos dispositivos: gana lo último.
- Copia cortada, disco lleno, sonido en otro idioma, duración que no cuadra y cada tipo de error.
- MB por minuto correcto, también tras cambiar el archivo.
- Las baterías que ya existen, con los mismos resultados que antes.

**De Victor, en producción**
- Entrega 1: añadir un canal y ver que los números cuadran.
- Entrega 2: ver un vídeo en el PC y seguirlo en el móvil.
- Entrega 3: copiar cinco vídeos y abrirlos.

## 10. Orden

1. Victor crea la clave de YouTube.
2. Entrega 0, y ajustar este plan si los datos dicen otra cosa.
3. Copia de la base de datos → entrega 1 → entrega 2 → entrega 3, cada una desplegada y probada antes de empezar la siguiente.
