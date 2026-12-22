# Catálogo del archivo v2: varias fuentes, kifubara para lo nuevo (diseño, 14-dic-2026)

Estado: **análisis**. Nada de esto está hecho; las preguntas abiertas están al final (§9).

## 1. Por qué

Hasta ahora el catálogo (qué partidas existen y en qué torneo, edición y fase van) sale solo de kifumaster, y las otras
fuentes (GoGoD, Brouwer, kifubara) solo ponen SGF a partidas que kifumaster ya lista. Problemas:

- **Lo nuevo:** kifubara tiene más partidas recientes que kifumaster, sobre todo preliminares (de junio a diciembre de
  2026: Gosei 110 frente a 33, Kisei 108 frente a 35, Honinbo 80 frente a 19, Taiwan Qiwang 123 frente a 29), y torneos
  que kifumaster no lista o que están en «otros» (Korean Challenge League, Chungam League, IBK Cup…). Esas partidas no
  tienen dónde ir.
- **Depender de una sola web:** kifumaster no se puede automatizar (App Check), go4go lleva parado desde marzo de 2026 y
  kifubara la mantiene una sola persona. Si el catálogo es de una fuente, el archivo muere con ella.

## 2. Idea

1. **El catálogo es nuestro.** Cada partida tiene un id propio y una lista de **fuentes** donde está («la conoce
   kifumaster con id X, kifubara con uuid Y y GoGoD con el fichero Z»). El SGF sale de la primera fuente que lo tenga.
2. **Pasado:** lo que hay hoy (catálogo de kifumaster + SGF de todas las fuentes) se queda tal cual.
3. **Presente y futuro:** kifubara es la fuente principal. Sus partidas nuevas entran en el catálogo aunque kifumaster
   no las tenga, en el torneo, la edición y la fase que les toquen.
4. **Adaptadores:** cada fuente es un módulo con dos funciones: *listar* (qué partidas tiene, con jugadores, fecha,
   torneo, ronda y resultado) y *SGF* (cómo conseguirlo: copiar de disco, bajar con permiso o a mano). Añadir una fuente
   nueva (go4go si vuelve, por ejemplo) es escribir su adaptador, sin tocar el resto.

## 3. Identidad de una partida

- **Id:** el de siempre para lo que ya existe (el id de kifumaster, 32 caracteres hexadecimales). Para una partida que
  solo trae kifubara, su uuid sin guiones, que también son 32 hexadecimales. El servidor, las rutas de los SGF
  (`lists/<torneo>/<edición>/<id>.sgf`) y la página no cambian.
- **Misma partida en dos fuentes:** se decide con el emparejamiento que ya usamos (pareja de jugadores con alias y el
  diccionario de GoGoD, fecha ±2 días, ganador que no discrepe; ambiguas fuera). Si casa, es una sola partida con dos
  fuentes; si no, es una partida nueva.
- **Tabla nueva `ar_game_sources`** (partida, fuente, referencia): kifumaster → id, kifubara → uuid, GoGoD → fichero,
  Brouwer → ruta. Sustituye a `gogod_origen.txt` y `aeb_origen.txt` (se importan) y deja ver en la página de dónde sale
  cada SGF.

## 4. Torneos: la tabla de correspondencias

Kifubara llama a sus torneos a su manera («Korean Women's League», «Samsung Cup World Open», «Zhonghuan Qisheng»…).
Un fichero versionado, `kifumaster/kifubara_torneos.txt`, dice qué hacer con cada uno:

```
Kisei                         = kisei
Korean Women's League         = korean-womens-baduk-league
Zhonghuan Qisheng             = taiwan-gosei
Korean Challenge League       = nuevo: korean-challenge-league | Korean Challenge League | Corea
Fox Weiqi Research Society    = ignorar
```

- **Ya existe:** las partidas van a ese torneo.
- **Nuevo:** se crea un torneo con ese slug, nombre y país.
- **Ignorar:** no entra (online, amateurs, exhibiciones…; según el alcance que decidas, §9).
- **Sin línea:** no entra y sale en un informe «torneos de kifubara sin decidir», para ir decidiéndolos.

Con el índice de kifubara propongo una primera versión: unos 40 torneos que ya existen y una lista de candidatos
nuevos para que elijas.

## 5. Edición y fase

Kifubara no da la edición (dice «Kisei», no «51st Kisei»), solo la fecha y la ronda. Se deduce así:

1. **Por fechas, con las ediciones que ya tenemos.** Cada edición tiene su rango (Kisei 50.ª: dic 2024 – mar 2026;
   51.ª: ene 2026 – nov 2026). Si una fecha cae en una sola, es esa.
2. **Ediciones que se solapan** (en los títulos japoneses, las preliminares de la siguiente empiezan antes de que acabe
   la final de la anterior): decide la fase. La partida por el título va a la edición vieja; la preliminar, a la nueva.
3. **Edición que aún no existe** (empieza el ciclo siguiente): se crea con el número siguiente cuando llega la primera
   partida que no cabe en ninguna. Por torneo, el mes habitual de inicio sale del histórico.
4. **Confirmación con el SGF:** al bajar el SGF, su `EV` suele traer el ordinal («52nd Kisei»). Si no coincide con la
   edición deducida, la partida se mueve y queda anotado en el informe.
5. **Ligas por temporadas** (Korean Baduk League «2025-2026», Chinese A League por año): la regla de la temporada va en
   la tabla del torneo (meses de inicio y fin).

**Fase:** una tabla de equivalencias para las rondas de kifubara, igual para todos los torneos. «Preliminary A», «A
Preliminary» y «A Preliminary, Group Final» dan «Preliminary A»; «C League» da «C League»; «Round 13» en una liga es la
jornada 13 de la fase principal. Lo que no esté en la tabla queda tal cual y sale en el informe.

## 6. SGF: qué se baja y en qué orden

- `kifubara_bajar` ya existe: tope de 100 al día, una cada 15-30 s, registro y paradas ante errores. Solo cambia de
  dónde lee la lista: en lugar de los `kifubara.txt`, de las partidas del catálogo sin SGF cuya fuente es kifubara.
- **Volumen:** kifubara sube unas 700-800 partidas al mes de todos sus torneos, y 100 al día son unas 3.000 al mes.
  Sobra margen, más aún si solo entran los torneos elegidos.
- **Prioridad:** primero lo reciente de los torneos principales; luego los huecos del pasado que tenga kifubara.
- **Kifumaster** sigue siendo la fuente a mano para lo que solo tiene él (ligas coreanas antiguas, Taiwan Judan…), con
  `games_pendientes.txt` como hasta ahora.

## 7. Rutina

| cuándo | qué | dónde |
|---|---|---|
| cada día | `kifubara_bajar` (100) | portátil (necesita tu sesión de kifubara) |
| cada semana | `kifubara_leer` (solo lo nuevo, minutos) + `kifu_build` + `_subir_archivo` | portátil |
| cada mes | informe: torneos de kifubara sin decidir, ediciones nuevas, fases sin traducir, partidas movidas por el `EV` | portátil |
| cada año | GoGoD nuevo + Brouwer actualizado (`kifu_gogod`) | portátil |
| opcional | catálogo de kifumaster (`kifu_crawl`), si decides mantenerlo (§9) | portátil |

`kifubara_leer` podría pasar más adelante al VPS con un temporizador, porque solo lee el listado público. Las
descargas no, porque necesitan tu sesión.

## 8. Fases de trabajo

| fase | qué | resultado |
|---|---|---|
| C0 | Tabla de torneos (§4) y de fases (§5) con el índice de kifubara; las revisas | `kifubara_torneos.txt`, `fases.txt` |
| C1 | `ar_game_sources` + importar los orígenes que ya tenemos (kifumaster, GoGoD, Brouwer, kifubara) | mismo archivo, con las fuentes a la vista |
| C2 | `kifu_build` añade las partidas solo-kifubara de los torneos elegidos, con edición y fase deducidas; informe de dudas | partidas nuevas en la página (sin SGF hasta bajarlas) |
| C3 | `kifubara_bajar` lee del catálogo, con prioridad; confirmación del `EV` | los SGF entran solos, 100 al día |
| C4 | Página: fuente de cada partida; marca «sin SGF todavía» | — |
| C5 | Rutina (§7) documentada en `docs/kifumaster.md`; `kifubara_leer` al VPS (opcional) | — |

Cada fase va en su rama, con tests como hasta ahora (kifubara falso, catálogo pequeño).

## C0, borrador (14-dic)

- Alcance decidido: **profesionales, masculinos y femeninos**.
- `kifumaster/kifubara_torneos.txt`: los torneos de kifubara con partidas desde 2025. 50 van a torneos que ya existen,
  58 profesionales que hoy están en «otros» se promoverían (18 marcados DUDOSO), 10 serían nuevos y el resto se ignora
  (amateurs, juveniles, veteranos, exhibiciones, entrenamientos, online, nombres sueltos). Pendiente de revisión.
- `kifumaster/kifubara_fases.txt`: reglas de ronda → fase. Con las partidas de 2025-2026 de los torneos elegidos, 7.388
  van a la tabla principal, 2.027 a «Preliminary», 859 a Preliminary A/B/C, 315 a la sección del título y 142 a «Final
  Preliminary».

## Decisiones (14-dic)

- Alcance: profesionales, masculinos y femeninos.
- Kifumaster: **congelado** en la última lectura (26-nov-2026). Lo nuevo, de kifubara.
- Los torneos «otros» que entren en la tabla **se hacen visibles**.
- Las partidas sin SGF **se muestran**, para que se vea qué falta.
- Pendiente: elegir los torneos que se siguen de verdad (ver la conversación sobre Go to Everyone) y separar la
  completitud de las fases principales de la de las preliminares.

## Niveles de ronda (14-dic, acordado)

Cada partida lleva un **nivel** sacado de su fase: **título** (partida por el título o final a varias partidas),
**principal** (liga, torneo principal, jornada de liga), **preliminar final** (la ronda que da plaza al principal) y
**preliminar** (las anteriores). Son **importantes** las tres primeras.

- Kifumaster: fase vacía → principal (título si la sección es «… Title Match»); «Final Preliminary» → preliminar final;
  el resto → preliminar. Kifubara: tercera columna en `kifubara_fases.txt`. Excepciones por torneo en `kifubara_torneos.txt`.
- Uso: completitud en dos cifras (importantes / preliminares; un torneo está completo si lo importante está al 100 %),
  interruptor «solo rondas importantes» en la página, prioridad de descarga e informe mensual.

## Torneos seguidos (14-dic, acordado)

33 torneos, marcados con « ; seguido» en `kifubara_torneos.txt` (algunos tienen dos nombres en kifubara):
- **Japón (12):** Kisei, Meijin, Honinbo, Tengen, Oza, Judan, Gosei, NHK Cup, Women's Honinbo, Women's Kisei,
  Women's Meijin, Senko Cup Women's Saikyo.
- **Corea (7):** Korea Baduk League, Myeongin, GS Caltex Cup, Supreme Player (Sopalcosanol), Korean Women's Baduk League,
  Female Kuksu, Female Kisung.
- **China (6):** Chinese A League, Chinese Women's League A, Tianyuan, Mingren, Qisheng, GBA Cup (Wanqu Cup / Grand Champion).
- **Mundiales (8):** Samsung, LG, Chunlan, Ing, Nongshim, Lanke Cup World Open, World Go Immortal (Shinhan Bank),
  Wu Qingyuan Cup, Senko Cup World Women's.
- Fuera por ahora: Taiwán y los opcionales (Mlily, Globis, Kuksu Mountains, Changqi, CCTV, Guoshou y Qiwang chinos,
  Agon, Shinjin-O, Okan, IBK Women's World Masters). Siguen en el archivo, sin seguimiento activo.
- Referencia: la lista de torneos de Go to Everyone (gotoeveryone.k2ss.info), consultada el 14-dic.
- Regla (14-dic): **sin fuente fiable de partidas, el torneo no se sigue.** Por eso el Ryusei queda fuera: kifubara no
  tiene partidas suyas desde octubre de 2024. Y `otros-lanke-cup` de kifumaster mezcla la Lanke Cup nacional y la mundial: al promoverla habrá
  que separarlas.

## Fuente Go to Everyone (GtE) (14-dic, propuesta)

- **Lectura de páginas** (`/news/<país>/<torneo>/<edición>/`): permitida por su robots.txt, que solo cierra `/*.sgf$` y
  `/sgf/*`. Da lo que kifubara no da: **edición y fase explícitas** y quién pasa de ronda. Se leería con calma (una
  página cada 6-8 s, solo los torneos seguidos, una vez por semana) y se usaría para asignar edición y fase sin deducirlas.
- **Descarga de SGF**: el adaptador existe pero va **activado desde el 15-dic (G5)**; antes estuvo desactivado (`GTE_SGF_PERMITIDO = False`) hasta que el autor dio
  permiso. Mientras, el informe lista las partidas que solo tiene GtE, con su enlace, para bajarlas a mano.
- **De dónde sale cada SGF**: kifubara primero (ya tenemos permiso y tope de 100/día); GtE solo para lo que kifubara no
  tenga (por ejemplo, el Ryusei), para cargar lo mínimo una web personal. Si una partida está en las dos, se casa y es una.

### G1 — Lector de GtE (14-dic, hecho)

`kifumaster/gte_leer.py` + `gte_leer.bat` + `kifumaster/gte_torneos.txt` (31 de los 33 seguidos; GtE no tiene la Korean
Women's Baduk League ni la Chinese Women's League). Lee `/api/titles/` (edición en curso, campeón y fecha de última
modificación: lo usa la propia portada de GtE) y `/news/<país>/<código>/<edición>/`, que es HTML servido tal cual: cada
fase es un `<h3>` con tablas (`title-medium` para el título, `tournament-medium` para el cuadro, `inner-table` para las
preliminares) y cada partida trae ganador, resultado, fecha (mes-día) y enlace `/kifu/<país>/<id>`, cuyo id lleva la
edición, el torneo y la fase (`81_honinbo_t_sf_1`). Siguiente: G2, interpretar ese HTML (con páginas reales como pruebas).
Tests: `tests/test_gte.py` 24/24 (robots con comodines, primera pasada, sin cambios, modificado, edición nueva con
última lectura de la anterior, --solo/--atras, 404, 429, nunca kifus).

### G2 — Interpretar las páginas (14-dic, hecho)

`kifumaster/gte_parse.py`: HTML de una edición → partidas (fase, ronda, ganador, perdedor, resultado, fecha, kifu).
Conoce los formatos de GtE: título (`title-*`), cuadros (`tournament-*`, `table_*` e `inner-table`, con pases directos,
finales a varias partidas en una casilla y el formato antiguo con `<br>`), ligas cruzadas (`league-*`, con la columna
como rival o con el rival escrito en la casilla), ligas por equipos (`al_winloss`, `kl_winloss`) y la eliminatoria por
equipos del Nongshim. Con las 64 páginas reales: **4.626 partidas, ningún kifu perdido**, todas con ganador (una sin
perdedor). Tests: `tests/test_gte_parse.py` 18/18 con páginas escritas a mano (las de GtE no se suben al repositorio;
si hay páginas reales en `data/gte`, el test comprueba también que no se pierde ningún kifu).

### G3 — Cruce con kifubara y el archivo (14-dic, hecho)

`kifumaster/gte_cruce.py` + `gte_cruce.bat` (solo informe). Casa cada partida de GtE con kifubara y con el archivo
(pareja por los nombres del archivo, sus alias y el diccionario de GoGoD; fecha ±1 día). Las fechas sin año se resuelven
con el año que case. Resultado con el índice de kifubara del 12-dic y el archivo del 14-dic:

| | partidas importantes de GtE | en kifubara | en el archivo | con SGF | solo en GtE | (con kifu en GtE) |
|---|---|---|---|---|---|---|
| 31 torneos | 3.233 | 2.588 (80 %) | 2.429 | 1.991 | 525 | 166 |

- Los «solo en GtE» son sobre todo tableros de la Korea Baduk League sin kifu público (180), ligas del Kisei (71) y
  preliminares finales del Meijin y el Myeongin. 166 tienen kifu en GtE: se podrán bajar si el autor da permiso.
- **Las ediciones de GtE coinciden con las del archivo** (Honinbo 81 = «81st», Women's Kuksu 30 = «30»…), salvo la
  Korea Baduk League, que el archivo nombra por temporada (GtE 23 = «2025-2026»). Basta una regla por torneo.
- **Los torneos «otros» que se promueven están partidos en varios trozos** en kifumaster, y al hacerlos visibles hay
  que unirlos en uno: Qisheng (+ «title-match»), Senko Cup Women's Saikyo (`otros-senko-cup` +
  `otros-senko-cup-women-s-strongest`), Supreme Player (`otros-sopalcosanol-top-player`, `-league`, `-title-match`),
  Senko Cup World Women's (`…-world-women` + `…-world-women-s`), World Go Immortal (`otros-shinhan-bank-cup` +
  `otros-world-go-immortal-championship`). Esto va en C2.
- `kifu_gogod.player_resolver()` sale de `match()` para que lo usen todos los cruces (sin cambio de comportamiento:
  gogod 37/37, kifubara 26/26, kifu TODO OK).

Tests: `tests/test_gte_cruce.py` 6/6 (casa con kifubara y archivo, alias, año de la fecha, nivel, resumen).

### Siguiente: C2 con GtE

Con G1-G3, el catálogo nuevo de los seguidos puede hacerse así: para cada partida de GtE, su torneo, edición, fase y
nivel salen de GtE; si casa con una partida del archivo, solo se le añade la estructura; si casa con kifubara, entra
como partida nueva con fuente kifubara (el SGF lo baja `kifubara_bajar`); si no casa con nada, entra como partida sin
SGF con fuente GtE (para verla en el cuadro y bajarla cuando haya permiso). Los dos torneos sin GtE (ligas femeninas
coreana y china) entran por `kifubara_torneos.txt` con la edición deducida por fechas.

### P0 — Los 10 seguidos que estaban en «otros», visibles y unidos (14-dic, hecho)

`promocionados.txt` admite ahora **varias líneas con la misma carpeta** (une los trozos: ediciones por número, una
sección por trozo, la del título primero) y **condiciones** `>=AAAA-MM-DD`, `<AAAA-MM-DD` y `[n-m]` (números de edición)
para partir un torneo. Con eso: Senko Cup Women's Saikyo (2 trozos), Supreme Player (3), Women's Kuksu, Women's Kisung,
Chinese Qisheng (2), GBA Cup (2), Lanke Cup World Open (`otros-lanke-cup>=2022-01-01[1-4]`: la nacional china comparte
nombre y números; se queda en «otros»), World Go Immortal (2), Wu Qingyuan Cup y Senko Cup World Women's (2). País en
`paises.txt`; `gte_torneos.txt` y `kifubara_torneos.txt` apuntan ya a las carpetas nuevas.
Con el catálogo de Victor (reconstruido aquí con su `raw/`): 10 promocionados, 2.805 partidas visibles más, de las que
**1.952 se pueden copiar ya de GoGoD** con `kifu_gogod` (del 0 % al ~70 %). Los otros ~48 «promover» de la tabla de
kifubara (archivo, no seguidos) quedan para después: cada uno necesita revisar sus trozos.
Tests: `test_kifu.py` (unir, partir por fecha y edición, aviso de condición mal escrita); los tests ya no leen los
`promocionados.txt`/`duplicados.txt` reales.

### C2 — Catálogo ampliado con GtE y kifubara (14-dic, hecho)

`kifumaster/catalogo.py`, llamado por `kifu_build.py` al final de cada reconstrucción (no descarga nada; usa
`data/gte/` de `gte_leer` y `data/kifubara/games.tsv` de `kifubara_leer`). Esquema 6: `ar_games` gana `nivel`
(titulo | principal | preliminar final | preliminar), `fuente` (kifumaster | gte | kifubara), `kifubara` (uuid) y `gte`
(id del kifu). El INSERT de kifu_build va ya por nombre de columna.
- Todas las partidas de kifumaster reciben nivel (sección «… Title Match» → título; sin fase → principal; Final
  Preliminary → preliminar final; otra fase → preliminar).
- Cada partida de GtE de un torneo seguido se busca en el archivo (pareja y fecha ±1; o un jugador reconocido, ese día,
  ese torneo). Si está, se le anota nivel, kifu de GtE y uuid de kifubara. Si no, entra nueva en su edición (la de sus
  partidas ya conocidas, o la del mismo número, o se crea; en la KBL por temporada «2026-2027») y en una sección por
  fase de GtE. Id = uuid de kifubara sin guiones si kifubara la tiene (fuente kifubara), si no md5 de la identidad GtE
  (fuente gte). Colores por el resultado (B+ → el ganador llevaba negras). Fechas «MM-DD» de GtE: el año en que casan
  con algo; si no, el último año que no quede después de la última fecha completa de la página.
- Ligas femeninas coreana y china (seguidos sin GtE): partidas de kifubara que no estén, en la edición cuyo intervalo
  las contiene (o la última si son posteriores, hasta 200 días), sección «kifubara», fase por `kifubara_fases.txt`.
- `games_pendientes.txt` sigue siendo solo para las de kifumaster.

Con los datos de Victor (réplica): 3.150 anotadas, **1.007 nuevas solo de GtE**, **494 nuevas de kifubara**, 2 ediciones
nuevas (KBL 2026-2027 incluida), 45 de GtE sin ganador o sin fecha se saltan; 0 parejas repetidas el mismo día.
Niveles de las visibles: título 2.504, principal 98.117, preliminar final 623, preliminar 16.792.
Tests: `tests/test_catalogo.py` (15).

### «New» (16-dic, rama `archivo-nuevas`)

Botón **New** en Following: las partidas que han conseguido su SGF en los últimos 14 días, agrupadas por el día en
que llegó (`/archive/new?days=N`). `kifu_build` guarda `ar_games.sgf_since` (esquema 9): se conserva entre
reconstrucciones; si no se sabía, la fecha de su descarga en los registros (kifubara, GtE, PlayGo, GoGoD, Brouwer); si
no, la del catálogo en el que apareció el SGF. Lo que ya tenía SGF antes de esto y no está en ningún registro: NULL.

### Resumen «Now» (16-dic, rama `archivo-ahora`)

Botón **Now** en Following: solo los torneos seguidos en juego, una línea cada uno (torneo · fase · próxima partida),
agrupados por importancia (títulos y finales, semis y cuartos, fase principal y ligas, previa final, previa). La fase
(`current.phase` / `also.phase` en /archive/follow, `current_phase`) sale de la última partida jugada (ronda, fase,
nivel) y la próxima anunciada en GtE la sube de rango si es una final o una partida de título. Sin datos nuevos.

### PlayGo como fuente — medición (15-dic, rama `playgo-medicion`)

PlayGo.gg (playgo.gg/pro-tournaments) tiene ~3.545 torneos profesionales con una API JSON (api2.playgo.gg/api/v2/pro-games):
cada torneo trae sus partidas con jugadores (id y nombres en ko/zh/ja), fecha, resultado, ronda, `source` (cyberoro…),
`has_sgf` y un enlace firmado de S3 al SGF (caduca), además de todas sus ediciones y el campeón. El SGF se baja sin
sesión, pero la descarga en bloque necesita **permiso del dueño** (como kifubara y GtE) antes de hacerla.

Paso 1 (ahora): medir sin bajar SGF. `playgo_leer.py` (datos, 6-8 s/petición) + `playgo_cruce.py`: hueco sin SGF que
llenaría, si podría **sustituir a kifubara** (sin Chrome ni sesión) y qué tiene que no tengamos.
Paso 2: con las cifras, Victor decide si se escribe al dueño (uso personal, ≤100 SGF/día).
Paso 3 (si sale fiable): sus rondas, campeones e ids de jugador como apoyo a GtE y para los homónimos.

**Medición (15-dic):** 5.658 partidas desde 2025, todas con SGF (fuentes: cyberoro 3.693, cwql 952, foxwatch 863,
hotongo 150). Casi nada de Japón (Kisei, Judan, Oza, Honinbo, NHK… 0), así que **no sustituye a kifubara**; sí cubre
casi todo lo coreano y mundial que nos da kifubara (KBL 130/132, Samsung 63/64, GS Caltex 60/61…). Huecos que llena:
459 de 2.314 partidas sin SGF (386 de torneos seguidos; Korean Women's Baduk League 136/149). Victor: llenar también
los huecos de torneos no seguidos que ya están en el archivo; ningún torneo nuevo.

**Permiso (15-dic):** el dueño de PlayGo autoriza ≤100 SGF/día a este ritmo → `PLAYGO_SGF_PERMITIDO = True`.

**Colecciones propias antes que kifubara (rama `colecciones-primero`, 22-dic):** al reconocer las competiciones el 20-dic, unas
mil partidas ocultas pasaron a visibles sin SGF y se le empezaron a pedir a kifubara; 1.177 estaban ya en GoGoD y Brouwer, que se
habían importado saltándose las ocultas. La pasada del PC tiene ahora un paso «colecciones» (`colecciones.py`) entre «bajar» y
«kifubara_cruce»: solo abre las colecciones si hay partidas de hace más de 180 días sin buscar todavía, o si cambian la colección o
los alias. Pendientes en kifubara tras rellenar: 53.

**Dudosas y nombres (rama `gogod-dudosas`, 22-dic):** de esas 53, 24 son de noviembre y diciembre de 2026 (GoGoD llega a enero de 2026) y de
las 29 antiguas, 24 tienen alguna candidata en GoGoD. Si los mismos dos juegan dos veces el mismo día, ahora decide la que coincide en
colores y resultado exacto; las «VAR» de GoGoD no compiten. Alias nuevos: Tatsumi Akane = Ishii Akane, Xia Chenkun = Xia Jiankun.
**Comprobado el 22-dic:** kifubara limita a una al día todas las que marca como de GoGoD, también las recientes; el resto baja con normalidad en
la misma pasada. Antes, una de esas paraba la pasada entera. Ahora se salta y, al final de cada pasada, se pide UNA de las limitadas, por
turno (rama `gogod-una-al-dia`).
Por mirar, posibles repetidas en el catálogo: Nongshim 19, Fan Tingyu – Shin Minjun (18 y 19-sep-2017), y Tianyuan 31, Lian Xiao –
Chen Yaoye (10 y 11-abr-2017).

**Pasada diaria (rama `playgo-diario`):** en el servidor, playgo_leer (lista hasta 2025 y
solo los torneos que cambian) → … kifu_build → playgo_cruce --pendientes → gte_bajar → playgo_bajar → kifu_build.
PlayGo solo aporta SGF a partidas que ya están en el catálogo (no crea partidas ni torneos). Hasta el permiso,
`PLAYGO_SGF_PERMITIDO = False` y la app enseña «PlayGo: N pendientes (sin permiso aún)». Con permiso, kifubara_bajar
no pide lo que PlayGo va a bajar (su cupo, para Japón). El PC baja `playgo/` del servidor con el resto del estado.

### C3 — Bajada desde el catálogo (14-dic, hecho)

`kifubara_cruce` incluye siempre las partidas del catálogo que ya traen uuid de kifubara (réplica: 1.923 → 3.306 en los
kifubara.txt). `kifubara_bajar` ordena lo pendiente: torneos seguidos con nivel importante primero, luego seguidos
preliminares, luego el resto; dentro, lo más reciente primero. Mismo tope (100/día) y mismas pausas.

### Archivo en el servidor (15-dic, rama `archivo-en-servidor`)

Decisión de Victor: el servidor hace lo diario y es el original del archivo; el PC baja copia (su uso principal) y
pone lo de kifubara (que necesita su Chrome con sesión). Las City League chinas se siguen (kifubara sigue a diario).
- **Servidor** (`/etc/cron.d/tsumevault-archivo`, 05:37 UTC = 06:37 Madrid; `kifumaster/archivo_diario.sh` →
  `diario.py --servidor`): gte_leer → kifubara_crawl → kifu_build → gte_bajar → kifu_build → publicar. Datos en
  `/opt/tsumevault/kifudata` (`lists` → `/opt/tsumevault/archive/sgf`; archive.db se publica con copia y mv). Deja
  `kifudata/estado_diario.json`. Solo Python estándar (sin Playwright). El código llega con `_subir_servidor.bat`
  (`kifu_sync.py codigo`).
- **PC** (`diario.bat` = `diario.py`, la tarea programada de siempre): bajar (SGF nuevos, archive.db, estado de GtE e
  índice de kifubara, copias de seguridad de la BD y de player_state → `data/backups_servidor/`) → kifubara_cruce →
  kifubara_bajar → subir (solo SGF que el servidor no tiene y el registro de kifubara) → el servidor rehace su
  catálogo (`--solo-catalogo`, espera si su pasada está en marcha) → marcar (`kifudata/sincronizacion_pc.json`).
- **Dueños:** servidor: archive.db, sitio de los SGF, GtE (páginas, calendario, registro), índice de kifubara. PC:
  registro de kifubara (se sube solo para leerlo). SGF: se suman, nadie borra; si el servidor tiene uno en otra
  carpeta, el PC lo mueve a la suya. `_subir_archivo.bat` ya no sube archive.db.
- **Indicador:** `/server/status` → `archivo` {pasada: fin, ok, pasos fallidos, GtE bajadas hoy y pendientes; pc: última
  sincronización}; en ⚙ la línea «Archivo» y avisos (sin pasada, pasada de hace más de 2 días, pasada con fallo y en
  qué paso, PC sin sincronizar más de 7 días).
- **Migración** (una vez): `kifumaster/migrar_al_servidor.py` sube raw/, gte/, kifubara/ (índice, estado, sitemap y
  el registro para leerlo), NamesXML (Victor: sin problema) y archive.db; crea el enlace lists, instala el cron y prueba
  con --simular. No repite si el servidor ya tiene kifudata (salvo --forzar).
- Tests: `tests/test_kifu_sync.py` (15, ssh falso sobre carpetas), `test_gte_bajar.py` (pasadas), `test_server.py` y
  `test_ai.js` (indicador). Probado en la réplica: `--servidor --solo-catalogo` 26 s.

### G6 — Calendario de GtE: próximas partidas (15-dic, rama `agenda-gte`)

GtE publica su calendario por meses en `/json/schedules/AAAA/MM.json` (permitido por su robots.txt): por día, partidas
con `name` («Kisei title match 1 (until 2027-01-14)») y `link` a la página de la edición (`/news/jp/kisei/51/`).
Decisiones de Victor: solo los torneos seguidos; sin histórico, ventana móvil (el mes anterior, el actual y tres más;
lo leído se queda guardado); el .ics, para más adelante.
- `gte_leer` lee esos 5 meses en cada pasada (5 peticiones) → `data/gte/agenda/AAAA-MM.json`.
- `kifu_build` (catalogo.load_agenda) → tabla `ar_events` (esquema 8): fecha, hasta, torneo, edición del archivo (la
  que casó con esa edición de GtE o la del mismo número; las futuras pueden quedar sin edición), nombre y enlace.
- Servidor: `/archive/agenda` (de hace 7 días a dentro de 60); en `/archive/follow` la próxima partida de cada torneo
  (y un torneo con partidas anunciadas en 60 días cuenta como en juego); en `/archive/edition` las próximas de esa
  edición. Auditoría **S5**: anunciada hace más de 3 días (y menos de 30) y sin partidas de ese torneo esos días.
- Página: en cada fila de Following «▸ Jan 13–Jan 14 · Kisei title match 1»; botón **Agenda** (por días, lo pasado en
  gris con las partidas y SGF que ya hay; toca para ir a la edición); «Upcoming» en la vista de edición.

**Idea para más adelante:** un calendario `.ics` servido por el servidor (con token en la URL) para suscribirse desde
Google Calendar o el iPhone: las partidas anunciadas de los seguidos, actualizadas solas.

### G5 — Descarga de GtE activada (15-dic)

El autor de Go to Everyone autorizó a Victor a bajar hasta **100 partidas al día** (15-dic-2026). `gte_bajar.py`:
`GTE_SGF_PERMITIDO = True`, `DAILY_MAX = 100` (cuentan también las fallidas), pausas de 15-30 s, una a una, con el
User-Agent identificable; pide el enlace de kifu de sus páginas, `/kifu/<país>/<id>`. La pasada diaria lo lanza ya.
Se mantiene «kifubara primero, GtE para lo que falte» (lo que entra en los gte.txt). Ningún otro script pide /kifu/.

### Arreglos tras la primera auditoría (15-dic, rama `auditoria-arreglos`)

- **Resultado desde el SGF** (catalogo.results_from_sgf): si una partida visible no tiene resultado y su SGF trae
  `RE[]`, se usa, con el ganador por nombre y nuestros colores. Con los SGF de hoy solo completa 9: casi todas las 543
  sin resultado aún no tienen SGF; se irán rellenando al bajar. P3 ya no cuenta Void ni empates.
- **P5**: las partidas del índice sin sección (pero con edición por seo/te) van a la sección del mismo evento de su
  edición, o a una nueva. Ya no hay partidas visibles sin sección.
- **`correcciones.txt`** (lo aplica kifu_build): `<id> ocultar`, `<id> -> <torneo>/<edición>` (con su SGF; la
  edición que se queda vacía desaparece), `<id> negras|blancas <nombre>`, `<id> nivel <nivel>`. Primeras entradas: 5
  partidas con la edición mal puesta (S4/C5), 3 del 72.º Oza y 2 del 50.º Tengen metidas en la edición siguiente o
  anterior, 2 del Tianyuan de Taiwán en el Tengen japonés, «kobayashi» → Kobayashi Koichi y los 9 de P1, que eran
  homónimos (Wang Shuo (1)/(2), Lee Sanghoon Jr./Sr.…).
- **duplicados.txt**: +24 parejas de P2 cuyos dos SGF tienen las mismas jugadas.
- **Auditoría**: P2 solo con los mismos colores; P7 (INFO) con los colores cambiados; S2 según lo que suele tardar
  cada torneo entre ediciones (la Ing Cup, cada 4 años, ya no avisa). En curso: una edición más nueva cuenta también
  si tiene alguna partida de los últimos 60 días (Women's Honinbo 46th).
- Réplica: 0 errores (antes 2); avisos: P2 41, P3 543, S2 1 (Chinese Mingren), C2 1 y C3 4 (Wu Qingyuan 9, a falta de
  resultados; Gosei 1st, Honinbo 1st, Women's Meijin 17th).

### G4 — Qué bajar de GtE y pasada diaria (14-dic, hecho; rama `seguimiento`)

- `kifu_build` (catalogo.write_gte_lists) deja en cada edición un **`gte.txt`** con las partidas que tienen kifu en GtE,
  no tienen SGF y kifubara no va a dar (sin uuid de kifubara, o kifubara_bajar ya la pidió y dio 400/404/410 o «no es
  SGF»). Se rehace en cada build: en cuanto aparece el SGF, sale. Réplica: 130 (2 título, 99 principales, 2 preliminar
  final, 27 preliminares).
- **`gte_bajar.py`**: lee los gte.txt, mismo orden que kifubara_bajar, registro en data/gte/descargas.tsv, tope diario y
  pausas provisionales (30/día, 20-40 s), se para ante 403/429/5xx o 3 fallos. Desde el 15-dic baja de verdad (G5).
- **`diario.bat`** (kifumaster/diario.py): gte_leer → kifubara_crawl → kifu_build → kifubara_cruce → kifubara_bajar
  (abre el Chrome de kifubara si no está) → gte_bajar → kifu_build → kifu_upload. Registro en
  data/logs/diario_AAAA-MM-DD.log y resumen; un paso que falla no para los demás; si kifu_build falla no se sube.
  `diario_programar.bat [HH:MM|quitar]`: tarea «TsumeVault diario» (21:07 por defecto; si el PC está apagado, al
  encenderlo). Tests: `tests/test_gte_bajar.py` (15), `tests/test_catalogo.py` (23).

## Vistas de seguimiento (14-dic, hecho; rama `seguimiento`)

Modelo: Go to Everyone (por torneo, edición en curso y campeón vigente; por edición, sus fases). Decisiones de Victor:
los torneos no seguidos siguen visibles, con ★ en los seguidos y «solo seguidos» guardado entre sesiones; cuadros
dibujados, para después (pensando en el móvil); campeón **nuestro**, con consultas que detecten incoherencias como la
auditoría de la base de SM-2.

**Datos (esquema 7, `catalogo.py`).** `ar_tournaments`: `seguido`, `en_curso` (la de GtE o una más nueva con ≥ 5
partidas: las preliminares de la siguiente empiezan antes de acabar el título), `gte_en_curso`/`gte_cerrada`,
`gte_campeon(_id)`/`gte_edicion_campeon` (solo para comprobar). `ar_sections.tipo` (titulo, cuadro, liga, equipos,
eliminatoria, kifubara; las de kifumaster, por votos de sus partidas de GtE). `ar_games.ronda`. Las partidas nuevas
de GtE van a la sección del archivo donde están las de su misma fase (la serie por el título no se parte). Los
resultados que faltan (los de «otros» no traen) se completan con GtE y kifubara: el ganador por nombre, el color el
nuestro (2.302 en la réplica).

**Campeón** (`server/archive_follow.py`): serie por el título (quien gana más); si no, la final (ronda «Final…»); si
no, la última partida principal (≥ 3 partidas; la auditoría lo marca). Edición en juego: sin campeón, «va delante».
Ligas por equipos (GtE da un equipo, secciones de equipos, o «League» sin título): sin campeón individual.

**API** (solo lectura, token): `/archive/follow` (panel + últimos 14 días), `/archive/edition?id=` (bloques por
sección y fase: serie, liga —cada grupo de 4-20 jugadores bastante lleno es una tabla cruzada—, rondas),
`/archive/champions?tournament=` y `/archive/audit` (misma forma que `/db/audit`; en caché mientras no cambien
archive.db ni los SGF). `/archive/tree` lleva `seguido`.

**Auditoría:** A1-A3 (integridad, claves, esquema), P1 negras = blancas, P2 misma pareja el mismo día, P3 seguido sin
ganador, P4 fecha futura, P5 sin sección o ruta, P6 sin nivel, F1 SGF sin partida, S1 seguido sin en curso, S2 sin
partidas en un año, S3 lo que falta por bajar de la en curso, S4 edición más nueva que la en curso (partida mal
puesta), C1 campeón ≠ GtE, C2 GtE lo sabe y nosotros no, C3 serie empatada, C4 serie con más de dos jugadores, C5
reciente sin campeón, C6 campeón por la última partida, C7 antiguas sin campeón, C8 campeón con una sola victoria.
Réplica: C1 = 0; P1 9, P2 93, S4 6 (Kisei 66th, Judan 70th… una partida cada una), C3 6, C4 5, C8 26.

**Página** (`archive.html`, `js/archive.js`): pestañas Archive / Following. Following: torneos por país (● en juego,
edición en curso y SGF, campeón vigente; la del título si sigue en juego mientras empieza la siguiente), últimos 14
días, botón Audit. Vista de edición en el centro (‹ ›, Champions, Game list), serie con marcador, liga con tabla
cruzada (○ ●, se abre la partida al tocar), rondas «negras – blancas» (ganador en negrita, 20-dic). Móvil: misma pantalla única que el resto
del archivo (← vuelve), tablas con desplazamiento horizontal. Pestaña, ★ y vista abierta se guardan.
Tests: `test_archive_follow.py` (31), `test_archive_page.js` (46), `test_archive_server.py`, `test_catalogo.py` (20).

**Sin spoilers y ganador destacado (16-dic):** check «Result» junto a las pestañas (`res` en el estado guardado). Apagado,
ninguna vista desvela quién ganó: listas, tooltips, panel, series, ligas (orden alfabético, sin marcas), campeones y la
ficha de la partida (`gmHideResult`); Audit no cambia. Encendido, el ganador va en negrita y el perdedor atenuado.

## 9. Decisiones que necesitaba (ya contestadas arriba)

1. ~~**Alcance**~~ → profesionales, masculinos y femeninos (14-dic). Antes: ¿solo profesionales (títulos, ligas, mundiales)? ¿También torneos femeninos (recomendado: hoy casi todo
   el Go femenino está en «otros»)? ¿Juveniles (Future Stars, Wu Qingyuan Cup)? ¿Amateurs (Prime Minister's Cup)?
   ¿Partidas de entrenamiento (Japanese National Squad Training, Fox Weiqi Research Society)?
2. **Kifumaster a partir de ahora:** (a) congelar su catálogo en la última lectura (26-nov-2026) y que lo nuevo venga
   solo de kifubara, o (b) seguir leyéndolo cada mes como segunda fuente del catálogo. La (a) es más simple; la (b)
   recoge lo que kifubara no tenga (por ejemplo, la Futures League antigua, aunque ya no se juega así).
3. **Torneos «otros» que ya tienes con partidas** (Women's Kuksu, Female Kisung, Senko Cup, Lanke Cup…): ¿se promocionan
   a visibles cuando entren en la tabla?
4. **Partidas de kifubara sin SGF todavía:** ¿se muestran en la página (como ahora las de kifumaster pendientes) o solo
   cuando tengan SGF?
