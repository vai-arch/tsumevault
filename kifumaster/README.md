# kifumaster/ — herramientas del archivo de partidas

Plan completo: `docs/WORKPLAN_ARCHIVO.md`. Mientras el proceso no esté controlado, todo corre en el portátil de Victor (Windows); después, los mismos scripts pasan al VPS.

- Solo se descarga lo **público** de kifumaster.org: índice `seo/g`, mapa `seo/te`, CSV de `database/` y páginas de torneo/edición. Los SGF **no** (están tras App Check): Victor los baja a mano desde la web.
- Cortesía: una petición cada 5–10 s, de una en una, User-Agent identificable, se para ante 429/5xx, reanudable, respeta robots.txt (nada de `?step=`).
- `data/` no va a git (`.gitignore`). GitHub Pages tampoco publica `.py` ni `.md`.

## Scripts

| Script | Lanzador (raíz) | Qué hace |
|---|---|---|
| `kifu_probe.py` | `kifu_probe.bat` | AR1.0: baja 7 muestras a `data/probe/` y escribe `resumen.txt` (código, tamaño, tipo, si hay ETag/Last-Modified, nº de claves de los JSON). |
| `kifu_crawl.py` | `kifu_crawl.bat` | AR1: baja a `data/raw/` los 4 CSV y `seo/{te,t,ts,g}/00…ff.json` (1028 ficheros, ~2 h el primer ciclo). Reanudable; `--nuevo-ciclo` para buscar novedades (condicional por ETag: lo que no cambió no se baja); `--limite N` para pruebas. Log en `data/logs/`. |
| `kifu_build.py` | `kifu_build.bat` | AR1: construye `data/archive.db` y, por edición, `data/lists/<torneo>/<edición>/games.txt` + `games_pendientes.txt` (un id por línea) desde `data/raw/`, sin red. Se puede repetir cuando se quiera: no borra nada, y si un SGF está en otra carpeta lo mueve a la de su edición. |
| `kifu_gogod.py` | `kifu_gogod.bat` | AR6: copia a `data/lists/<torneo>/<edición>/<id>.sgf` los SGF de GoGoD (`data/gogod/`) que casan con una partida de kifumaster por fecha (±2 días) y pareja de jugadores (alias de kifumaster + diccionario de GoGoD + `gogod_alias.txt`). No copia las ambiguas, las de ganador distinto ni las ocultas; nunca sobrescribe un SGF puesto a mano. `data/gogod_origen.txt` dice cuáles vinieron de GoGoD; informe en `data/logs/gogod_*.txt`. `--simular` para ver qué haría. `--fuente aeb`: colección de Brouwer en `data/aeb/` (lee la cabecera de cada SGF; salta colecciones; la misma partida repetida se copia una vez; `data/aeb_origen.txt`). Nunca toca un SGF ya puesto, venga de donde venga. |
| `kifu_completitud.py` | `kifu_completitud.bat` | Listado de completitud: `data/completitud.csv` (Excel en español) con una fila por torneo / edición (año) / sección / fase y totales por edición y torneo: partidas, con SGF (mirando el disco), faltan, %. Solo torneos visibles. |
| `kifubara_crawl.py` | `kifubara_leer.bat` | AR7: índice de partidas de kifubara.app en `data/kifubara/games.tsv` (uuid, negras, blancas, fecha, torneo, ronda, resultado) desde el listado público `/games?view=list&time=all` (sin `time=all` solo da 30 días), que no da más de 10 páginas (500) por consulta: **torneo a torneo** (`tournament_id`, ids de los 346 `/tournaments/<uuid>` del sitemap, guardado una vez en `data/kifubara/sitemap.xml`) y, el torneo que llega al tope, **año a año** (`era_from`/`era_to`) desde su año más reciente hasta 6 años seguidos vacíos. Antes, «al día»: este año y el anterior hasta la primera página sin nada nuevo. Estado por torneo en `data/kifubara/estado.json`: reanudable, nada se repite. Respeta `robots.txt`, 6-8 s, UA identificable, reintentos y parada. Nunca abre páginas de partida ni pide `/games/*/sgf` ni `/api/` (eso solo lo hace `kifubara_bajar.py`, con permiso y tope). |
| `kifubara_cruce.py` | `kifubara_cruce.bat` | AR7: cruza ese índice con las partidas que faltan (sin SGF en `lists/`), igual que `kifu_gogod.py` (fecha ±2, jugadores, ganador). Por defecto solo fase Main; `--todas`. Escribe `data/kifubara_faltan.csv` y `kifubara.txt` (id + enlace) en cada edición con alguna. No pide nada a kifubara. |
| `playgo_leer.py` | — | Medición de PlayGo (15-dic): lee de su API JSON la lista de torneos y cada torneo con sus partidas desde `--desde` (2025-01-01). Solo datos: **nunca SGF** (hace falta permiso). 6-8 s por petición, reanudable. Guarda `data/playgo/`. |
| `playgo_cruce.py` | — | Cruza lo leído con `archive.db`: hueco sin SGF que llenaría, si sustituye a kifubara y qué tiene que no tengamos (`data/playgo/medicion.txt`, `casadas.tsv`). Con `--pendientes` (pasada diaria) solo escribe `data/playgo/pendientes.tsv`. No pide nada. |
| `playgo_bajar.py` | — (pasada diaria del servidor) | Baja de PlayGo los SGF de `pendientes.tsv`, como mucho 100 al día, 15-30 s entre partidas. Permiso del dueño de PlayGo (15-dic-2026). Con permiso, kifubara_bajar deja esas partidas a PlayGo. Registro `data/playgo/descargas.tsv`. |
| `kifubara_bajar.py` | `kifubara_chrome.bat`, `kifubara_bajar.bat` | AR7b: baja con la sesión de Victor (Chrome abierto con `kifubara_chrome.bat`, puerto 9222, Playwright por CDP) las partidas de los `kifubara.txt` como `<id>.sgf`. **Máximo 100 peticiones al día** (pacto con el dueño de kifubara, 12-dic-2026), contando las fallidas; 15-30 s entre una y otra; registro en `data/kifubara/descargas.tsv`. Para ante 403/429/5xx, respuesta que no es SGF (sesión caducada) o 3 fallos seguidos. Nunca sobrescribe un SGF. Orden: torneos seguidos importantes primero, lo más reciente antes. |
| `duplicados.txt` | (lo leen `kifu_build.bat` y `kifu_gogod.bat`) | Partidas que kifumaster lista dos veces: `<id que sobra> = <id que se queda>`. `kifu_build` deja la que sobra con `visible=0` (no sale en la página, ni en `games_pendientes.txt`, ni en el cruce con kifubara ni en la completitud) y `kifu_gogod` no la usa para casar, para que la buena no salga ambigua. Borrar la línea la devuelve. |
| `jugadores_iguales.txt` | (lo lee `kifu_build.bat`) | Jugadores que kifumaster tiene en dos fichas: `<se queda> = <sobra>`. Junta sus partidas y alias; si una partida sale dos veces, oculta la que sobra. |
| `gte_leer.py` | `gte_leer.bat` | Catálogo v2: lee de Go to Everyone `/api/titles/` y la página de la edición en curso (y la anterior la primera vez) de cada torneo de `gte_torneos.txt`; guarda el HTML en `data/gte/<país>/<código>/<edición>.html`. Solo relee lo que GtE marca como cambiado. Nunca pide kifus ni SGF (robots.txt; pendiente de permiso). 6-8 s entre peticiones. |
| `gte_parse.py` | — | Interpreta las páginas de GtE guardadas: partidas con fase, ronda, ganador, perdedor, resultado, fecha y kifu. Sin argumentos escribe `data/gte/partidas.tsv`; con una página, la muestra. |
| `gte_cruce.py` | `gte_cruce.bat` | Cruza las partidas de GtE con kifubara y el archivo; `data/gte/cruce.tsv` y resumen por torneo (importantes, en kifubara, en el archivo, con SGF, solo en GtE). No cambia nada. |
| `catalogo.py` | (lo llama `kifu_build`) | C2: amplía el catálogo con GtE y kifubara en los torneos seguidos: nivel de ronda para todas, partidas nuevas con fuente gte/kifubara en su edición y fase. No descarga nada. Ver docs/WORKPLAN_CATALOGO.md. |
| `gte_bajar.py` | (en `diario.bat`) | Baja de GtE los SGF de los `gte.txt` (los escribe kifu_build: kifu en GtE, sin SGF, y kifubara no la da). Con permiso del autor de GtE (15-dic-2026): hasta 100 al día, 15-30 s entre peticiones. `--simular` solo enseña lo que bajaría. |
| `diario.py` | `diario.bat`, `diario_programar.bat`; en el servidor `archivo_diario.sh` (cron) | Pasada diaria. **Servidor** (`--servidor`): gte_leer → kifubara_crawl → kifu_build → gte_bajar → kifu_build → publicar; deja `estado_diario.json`. **PC**: bajar del servidor → kifubara_cruce → kifubara_bajar → subir → el servidor rehace el catálogo → marcar. Ver docs/WORKPLAN_CATALOGO.md, «Archivo en el servidor». |
| `kifu_sync.py` | `_subir_archivo.bat` | PC ↔ servidor: `bajar` (SGF, archive.db, estado de GtE, índice de kifubara, copias de seguridad), `subir` (SGF nuevos y registro de kifubara), `codigo` (kifumaster al servidor; lo usa `_subir_servidor.bat`). |
| `migrar_al_servidor.py` | — | Una vez: deja el archivo funcionando en el servidor (datos, enlace lists, cron). |
| `kifu_upload.py` | `_subir_archivo.bat` | AR2: sube al VPS (`/opt/tsumevault/archive/sgf/<torneo>/<edición>/`) los SGF nuevos de `data/lists/` (y mueve allí los que estén en otra ruta) y `data/archive.db` si cambió (huella sha256; sube como `.new` y sustituye con `mv`). Nunca borra nada. `--simular` para ver qué haría. |

## Qué es cada fichero de kifumaster

| Ruta | Contenido |
|---|---|
| `seo/g/xx.json` | índice: `id → {b, w, e (evento), d (fecha), r (resultado largo)}`; el reparto `xx` son las dos primeras cifras del id |
| `seo/te/xx.json` | evento → `torneo/edición` (`"52nd Meijin" → "meijin/52"`) |
| `seo/t/xx.json` | torneo: `n` nombre, `l` nombre local, `t` historia, `g` nº de partidas, `y` años, `s` ediciones `[{k etiqueta, u slug, n partidas, p jugadores, a desde, z hasta}]` |
| `seo/ts/xx.json` | edición: `c` secciones `[{a evento, g [[id, negras, blancas, fecha, resultado corto]], t [[fase, nº]]}]`. Las partidas de cada fase de `t` son bloques consecutivos al **final** de `g`, en ese orden; las primeras, la tabla principal |
| (otros eventos) | las partidas de eventos que kifumaster no organiza en torneos (~37 %) se agrupan por nombre en torneos `otros-…`: el ordinal o año del principio es la edición ("2nd Lanke Cup" → Lanke Cup / 2); sin evento, "Sin evento" por año |
| `database/*.csv` | alias de jugadores (`canonical,alias,script,nationality`), de eventos, de rangos (`九段 → 9p`) y familias de torneos |

## Estructura de `data/`

```
data/
  probe/       muestras de AR1.0
  raw/         copia tal cual de lo descargado (para rehacer el catálogo sin volver a pedir nada)
  archive.db   catálogo
  lists/       una carpeta por edición: games.txt, games_pendientes.txt y los SGF (<id>.sgf), a mano o de GoGoD
  gogod/       GoGoD descomprimido (GameData.txt, NamesXML.xml, carpetas por año); de pago, uso personal: nunca a git ni al servidor entero
  gogod_origen.txt  qué SGF de lists/ se copiaron de GoGoD (id, partida de GoGoD, fecha)
  logs/
```

## Cómo guardar una partida

1. Abre `data/lists/<torneo>/<edición>/games_pendientes.txt` (un id por línea).
2. Descárgala desde `https://kifumaster.org/game/<id>` con el botón de la web.
3. Guárdala como `<id>.sgf` en **esa misma carpeta**.
4. `_subir_archivo.bat` la sube; el siguiente `kifu_build.bat` la quita de `games_pendientes.txt`.

## Torneos ocultos y promocionados

Por ahora solo se muestran los **57 torneos de kifumaster** (~113.800 partidas). Los "otros eventos" (`kind='otros'`, ~1.765 torneos, ~66.000 partidas) siguen en `archive.db` pero **ocultos**: no tienen carpeta en `data/lists/`, no salen en la página ni en el buscador de jugadores.

Para mostrar uno como principal, añádelo a `kifumaster/promocionados.txt` (en git), una línea por torneo:

```
<torneo-actual>  [carpeta-nueva]  [nombre para mostrar]
otros-lanke-cup                                              ← pasa a lanke-cup, con el mismo nombre
otros-national-league   korean-national-league   Korean National League
```

Después `kifu_build.bat` y `_subir_archivo.bat`. Si la carpeta nueva choca con un torneo que ya existe, se avisa y se promociona con su nombre de siempre. Para ocultarlo otra vez, borra la línea: sus listas desaparecen, pero los SGF que ya tengas no se tocan.

## País de cada torneo (árbol de la página)

`kifu_build` lo deduce del idioma del nombre original (`ja` → japan, `ko` → korea, `zh-Hans` → china, `zh-Hant` → taiwan). Las excepciones van en `kifumaster/paises.txt` (en git): `<torneo> <japan|korea|china|taiwan|international|other>`. Regla: si juegan jugadores de más de un país, es `international`. Los promocionados, sin entrada, salen en `other`.
