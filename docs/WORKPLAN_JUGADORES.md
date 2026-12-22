# Fichas de jugadores (dic. 2026)

Idea de Victor (21-dic-2026): una ficha por jugador en el archivo de partidas, con el rating de goratings, datos básicos,
biografía y palmarés. Fotos no: hay un hueco para que Victor ponga las suyas a mano.

## Qué hay
- **Descarga** (`kifumaster/jugadores_bajar.py`, paso `jugadores_bajar` de la pasada diaria del servidor):
  - goratings: la lista de `/en/` una vez por semana → `kifudata/goratings/lista_AAAA-MM-DD.html` + `descargas.tsv`.
    robots.txt lo permite todo; no hay condiciones de uso publicadas. Las listas pasadas no se pueden volver a bajar:
    se guardan todas, van al backup diario del servidor (`goratings_*.tar.gz`) y al PC (`kifu_sync bajar`).
  - goratings, página de cada jugador de la lista (decisión de Victor, 21-dic): solo para guardar su enlace a la ficha de la
    asociación coreana (baduk.or.kr; más dominios en `jugadores.ENLACES_DOMINIOS`) en `kifudata/goratings/enlaces.tsv`. 500 al día, una vez
    por jugador y al año otra. La ficha los enseña con el nombre de la asociación.
  - baduk.or.kr, la ficha de cada jugador con enlace (decisión de Victor, 22-dic): solo para apuntar la dirección de su foto en
    `kifudata/goratings/fotos_url.tsv` y de ahí en `ar_player_info.photo_url`. La foto no se baja. Sin tope al día, una por
    segundo; una vez por jugador y al año otra.
  - Wikidata: una consulta SPARQL semanal de los jugadores de Go → `kifudata/wikidata/jugadores_AAAA-MM-DD.json`
    (las 4 últimas). Sin imágenes. El id de goratings de Wikidata se busca por la etiqueta de la propiedad.
  - Wikipedia en inglés: resumen (`/page/summary/`) de los enlazados con ≥10 partidas, renovado a los 180 días, 300/día
    → `kifudata/wikipedia/Q<n>.json` (sin imágenes). Texto CC BY-SA: la ficha lo dice y enlaza el artículo.
- **Enlace** (`kifumaster/jugadores.py`, en `kifu_build`): por nombre nativo (alias 井山裕太, 신진서…) y nombre latino sin
  importar el orden; si hay varios candidatos, nada. A mano: `kifumaster/jugadores_ids.txt`. Tablas `ar_player_info`,
  `ar_player_ratings` (historia semanal) y `ar_player_pending`.
- **Servidor**: `/archive/player?id=|name=` (`server/archive_players.py`): datos, rating e historia, palmarés (títulos y
  finales perdidas de las competiciones seguidas, con nuestro campeón), récord, por años y rivales más jugados.
- **Página** (21-dic, decisiones de Victor): la ficha es una vista más del panel (como edición o campeones), con ← vuelve a
  donde se estaba. La tiene todo jugador con partidas. Nombres enlazados (subrayado de puntos) solo donde van sueltos:
  campeones, panel de seguimiento, cabecera de la edición, equipos, jugadores, tablas de liga, ratings, rivales de la
  ficha y la barra bajo el tablero de la partida abierta. Dentro de una fila de partida, no (tocar abre la partida).
  Sin iconos 👤.
- **Ratings**: botón «Ratings» en Following → la lista de goratings de la semana entera (`ar_ratings`, `/archive/ratings`),
  con cambio de Elo, partidas nuestras, filtros de país, sexo y nombre, y semanas anteriores.
- **Fotos** (decisiones de Victor, 21-dic): las pone él en `/opt/tsumevault/archive/fotos/` como `<clave>.jpg` (o .png, .webp;
  máx. 3 MB). La clave sale del nombre («fujisawa-shuko»: sin acentos, minúsculas, a-z 0-9 y guiones), se guarda en
  `ar_photo_keys` y **no cambia nunca**: kifu_build la copia de la archive.db anterior; si el jugador se renombra (su nombre viejo
  queda como alias) hereda la suya; la de quien desaparece se guarda sin jugador y se le devuelve si vuelve. Ni el id del jugador
  (cambia en cada reconstrucción) ni el Q. Se sirven solo con el token (`/archive/foto?id=`, base64 en JSON). Sin foto, la ficha
  enseña un recuadro que dice (y copia) el nombre del fichero. Van en el backup (`archivo_manual_*.tar.gz`).
  `ar_photo_keys.has_photo` = 1 si la foto está en la carpeta; se mira en cada reconstrucción del catálogo.
  `diario.bat` sube las de `kifumaster/data/fotos` (en el PC) que falten en el servidor (nunca sustituye una que ya está; avisa de
  las que no tienen el nombre de un jugador o pasan de 3 MB) y deja en el PC `kifumaster/data/fotos_faltan.csv` (nombre que hay que ponerle y dirección) con las que faltan en la
  carpeta del servidor en ese momento.
- **Auditoría**: J1 (top 100 de goratings sin ficha), J2 (Wikidata sin enlazar), J3 (jugadores_ids.txt), J4 (lista vieja).

## Pendiente
- Ver la primera bajada real y ajustar el enlace con lo que salga en la auditoría.
- Ideas: más datos de Wikidata (rango, escuela, maestro), ficha también desde las listas de partidas.
