# Archivo de partidas (kifumaster): guía de uso

Qué hacer para traer partidas nuevas de kifumaster.org y tenerlas en la página del archivo (棋 en TsumeVault).
Todos los `.bat` están en la raíz del proyecto.

## Buscar partidas nuevas (una vez al mes, más o menos)

1. **`.\kifu_crawl.bat --nuevo-ciclo`**
   Repasa los datos públicos de kifumaster (torneos, ediciones, partidas), con calma: una petición cada 6–8 s.
   Tarda unas 2 horas; lo que no ha cambiado no se vuelve a descargar.
   Si se corta (apagas el portátil, se va la red…), vuelve a lanzarlo **sin** `--nuevo-ciclo` y sigue donde se quedó.
   Termina con «Ciclo N completo».

2. **`.\kifu_build.bat`**
   Reconstruye la base de datos del archivo con lo descargado (no necesita red, tarda poco).
   Actualiza en cada edición los ficheros `games.txt` y `games_pendientes.txt` y crea las carpetas de las ediciones nuevas.
   No borra ni toca tus SGF.

3. Ejecutar python download_games.py desde la carpeta kifumaster

4. **`.\_subir_archivo.bat`**
   Sube al servidor la base de datos nueva (solo si ha cambiado) y los SGF que hayas bajado. No borra nada en el servidor.
   Con `--simular` enseña lo que haría sin subir nada.

Después, en la página del archivo ya aparecen los torneos, ediciones y partidas nuevas (en gris las que aún no tienes).

Si guardas un SGF en la carpeta equivocada, `kifu_build.bat` lo mueve a la suya.

## Partidas de GoGoD (cuando compres una edición nueva)

GoGoD trae casi todas las partidas profesionales hasta su fecha de edición. Las que casan con partidas de nuestros
torneos se copian solas a su carpeta de edición; así solo hay que bajar a mano las más recientes.

1. Descomprime la edición nueva en `kifumaster\data\gogod\` (sustituye a la anterior).
2. **`.\kifu_gogod.bat --simular`**: no copia nada; dice cuántas copiaría y por torneo, y deja un informe en `kifumaster\data\logs\gogod_<fecha>.txt`.
3. **`.\kifu_gogod.bat`**: copia. Nunca toca los SGF que hayas bajado a mano.
4. **`.\kifu_build.bat`** (para que `games_pendientes.txt` quite las que ya tienes) y **`.\_subir_archivo.bat`**.

Jugadores que no casan solos (sobre todo nombres coreanos escritos de otra forma): el informe los lista. Si es la misma
persona, añade a `kifumaster\gogod_alias.txt` una línea `<nombre en kifumaster> = <nombre en GoGoD>` y repite desde el paso 2.

## Colección de Brouwer (gratis, partidas japonesas)

Más de 90.000 partidas profesionales japonesas, de dominio público según su autor, en un solo fichero.

1. Descarga `https://homepages.cwi.nl/~aeb/go/games/games.7z` (o `games.tgz`) y descomprímelo en `kifumaster\data\aeb\`.
2. **`.\kifu_gogod.bat --fuente aeb --simular`**, mira el informe (`kifumaster\data\logs\aeb_<fecha>.txt`).
3. **`.\kifu_gogod.bat --fuente aeb`**, luego `.\kifu_build.bat` y `.\_subir_archivo.bat`.

No toca ningún SGF que ya tengas (a mano o de GoGoD); lleva su propio registro en `kifumaster\data\aeb_origen.txt`.

## Partidas que faltan y están en kifubara

kifubara.app tiene partidas recientes que no están ni en GoGoD ni en Brouwer. Su dueño te autorizó (12-dic-2026) a
bajar con tu cuenta **hasta 100 partidas al día**; el script no deja pasar de ahí.

1. **`.\kifubara_leer.bat`**: lee el listado público de kifubara torneo a torneo, con calma (una página de 50 partidas
   cada 6-8 s). La primera vez, todo: ~3.000 páginas, unas 6 h. Se puede parar con Ctrl-C y seguir otro día con la
   misma orden: lo terminado no se repite. Las siguientes veces solo revisa lo nuevo (una o dos páginas).
2. **`.\kifubara_cruce.bat`** (solo la tabla principal, «Main») o **`.\kifubara_cruce.bat --todas`**: escribe
   `kifumaster\data\kifubara_faltan.csv` (Excel) y, en cada carpeta de edición con alguna, `kifubara.txt` con el id
   y el enlace de cada partida.
3. **`.\kifubara_chrome.bat`**: abre un Chrome aparte (con su propio perfil, en `kifumaster\data\kifubara\chrome_perfil`).
   La primera vez, inicia sesión en kifubara; el perfil lo recuerda. Déjalo abierto.
4. **`.\kifubara_bajar.bat`**: baja las partidas de los `kifubara.txt` y las guarda como `<id>.sgf` en su carpeta, una
   cada 15-30 s, hasta 100 en el día (unos 40 minutos). Puedes lanzarlo cuantas veces quieras: lleva la cuenta del día en
   `kifumaster\data\kifubara\descargas.tsv` y no repite lo ya bajado. Se para solo si kifubara se queja (429, error
   del servidor), si la sesión ha caducado (vuelve a entrar en el Chrome y relánzalo) o tras 3 fallos seguidos.
   Opciones: `--simular` (qué bajaría), `--max 20` (menos en esta pasada), `--reintentar` (las que dieron 404 otro día).
5. Luego `.\kifu_build.bat` y `.\_subir_archivo.bat`, como siempre. Al día siguiente, otra vez el paso 4.

## Ver qué falta

**`.\kifu_completitud.bat`**: escribe `kifumaster\data\completitud.csv` (ábrelo con Excel) con cada torneo, edición
(año), sección y fase, cuántas partidas tiene, cuántas con SGF, cuántas faltan y el %. Filtra la columna `nivel` por
`torneo`, `edición` o `fase` según el detalle que quieras. En pantalla sale el resumen por torneo.

## Opcional

- **Partidas duplicadas en kifumaster**: algunas salen dos veces (misma pareja y fecha). Están en `kifumaster\duplicados.txt` (`<id que sobra> = <id que se queda>`); la que sobra deja de verse y de contar como pendiente en el siguiente `.\kifu_build.bat`. Para añadir una, una línea más (en una rama, como los alias).

- **Torneos de «otros eventos»** (ocultos por defecto): para traer uno a la lista principal, añade una línea a `kifumaster\promocionados.txt` (`<torneo-actual> [carpeta-nueva] [nombre]`) y ejecuta los pasos 2 y 3.
- **País de un torneo**: si un torneo sale en el país equivocado, añade a `kifumaster\paises.txt` una línea `<torneo> <país>` (japan, korea, china, taiwan, international u other) y ejecuta los pasos 2 y 3.

## Si algo falla

- `kifu_build.bat` dice que no puede reemplazar `archive.db`: cierra lo que la tenga abierta (DB Browser, otra ventana) y repite.
- `kifu_crawl.bat` se para tras varios errores seguidos: es a propósito, para no molestar al servidor de kifumaster. Prueba otro día.
- Detalles técnicos: `kifumaster\README.md` y `docs\WORKPLAN_ARCHIVO.md`.

## Notas
La base de datos no cambia por bajar SGF:

archive.db solo guarda lo que viene de kifumaster: torneos, ediciones, partidas y jugadores. Cambia únicamente cuando ejecutas kifu_build.bat después de un ciclo de descarga.
Qué partidas tienen SGF no lo saca el servidor de la base de datos, sino de mirar los ficheros que tiene en disco. Al subir, el script avisa al servidor de que hay ficheros nuevos, y la página ya muestra en blanco esas 2.126 partidas.

Si ahora ejecutas .\kifu_build.bat (por ejemplo, para que games_pendientes.txt deje de listar las que ya tienes), la base de datos sí cambiará un poco, porque también anota qué partidas tienen SGF. El siguiente _subir_archivo.bat la subirá. No pasa nada: el servidor seguirá fiándose de los ficheros.

