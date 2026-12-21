# Orden de las competiciones, una a una (plan, 19-dic-2026)

Estado: **aprobado por Victor el 19-dic-2026**. Hecho: CO0, CO1 y CO2 (lo último, al final). Primera competición: World Go Immortal (Shinhan Bank).

## 1. Objetivo

- Cada competición tiene su ficha (organizador, formato, reloj, premios) y sus partidas ordenadas por fases.
- Se configura y supervisa **una vez por competición**. Las ediciones siguientes se ordenan solas.
- Solo hay que intervenir si Audit avisa o si ves algo mal.

## 2. Quién manda

**Correcciones a mano → Go to Everyone (GtE) → las demás fuentes.**

| dato | regla |
|---|---|
| edición, fase, ronda, fecha, resultado | los de GtE si tiene la partida |
| SGF | GtE; si no lo tiene, PlayGo o kifubara. Lo ya bajado no se vuelve a bajar |
| partida que GtE no lista | se queda, con la fase traducida por las reglas de la competición |
| ronda que no se puede traducir | «Unsorted» y aviso en Audit; nunca «principal» por defecto |
| partida que kifubara trae antes que GtE | entra provisional; cuando GtE la publique, manda GtE y no se duplica |
| ganador distinto en GtE y en otra fuente | decide el SGF; si no hay, gana GtE. Sale en Audit (hecho, 20-dic) |

Esto solo se aplica a las competiciones ya configuradas. Las demás siguen como hoy hasta que les toque.

## 3. Configuración: un fichero por competición

`kifumaster/competiciones/<torneo>.json`, en git. Lo escribe Claude y lo supervisa Victor. El primero: `world-go-immortal.json`.

- `traducciones`: solo lo que no cubran unas reglas comunes a todas las competiciones («Semifinal», «Best 4», «4강»…).
- `ediciones`: solo excepciones (otro premio, otro formato). Vacío si no hay ninguna.
- `playgo`: cómo la llama PlayGo, sin el número de edición. `buscar`: palabras que delatan un nombre nuevo.
- `ficha`: cada dato con su fuente y la fecha en que se miró.
- `historia`: los párrafos de la ficha (botón ⓘ del archivo), en lugar de los de kifumaster. Sin decir quién ganó.

**Sale solo, sin escribirlo:** fechas, campeón, partidas por fase, huecos y participantes. Los participantes son los
jugadores de la primera ronda; quien ganó la final de su preliminar aparece como clasificado y el resto como directo.

## 4. Correcciones a mano

### Cómo es hoy

`kifumaster/correcciones.txt`: una línea por corrección con el id de 32 caracteres de la partida. Hay que editarlo en el
repo y desplegar. Desde el móvil no es práctico, y tiene dos límites vistos en el código:

- las partidas que vienen de GtE o kifubara no se pueden mover de edición;
- el id de esas partidas puede cambiar (por ejemplo, cuando aparece su kifu o kifubara la publica), y la corrección
  dejaría de aplicarse.

### Cómo sería

Botón **Fix** en la ficha de la partida y en los avisos de Audit que sean de una partida. Abre un panel pequeño:

| qué | cómo |
|---|---|
| Phase | lista con las fases de esa competición |
| Edition | lista con sus ediciones |
| Black / White | buscador de jugadores |
| Result | B+R, W+1.5… |
| Hide | ocultar la partida (duplicada o que no toca) |

- Si lo que falla es el nombre de una ronda, el panel ofrece **«Apply to all “Chinese Qualifier”»**: se guarda como
  traducción de la competición, y las partidas futuras con ese nombre ya entran bien.
- Al guardar, el servidor apunta la corrección y rehace el catálogo. En la réplica eso tardó 26 s; mientras tanto la
  partida muestra «updating…».
- **Fixes**, dentro de Audit: lista de todas las correcciones, con botón para deshacer cada una.
- Solo funciona con conexión. Si el servidor falla, no se guarda nada y la app avisa.

### Por dentro

- Se guardan en el servidor (`kifudata/correcciones.json`), con fecha, y el PC las baja como copia de seguridad.
- Cada una lleva el id y además fecha y jugadores, para volver a encontrar la partida si su id cambia.
- `correcciones.txt` sigue valiendo para las que ya hay. Si las dos tocan lo mismo, gana la de la app.
- Si una corrección ya no encuentra su partida, sale en Audit; no se pierde en silencio.

## 5. Vista de la edición

- Ficha arriba, plegable: patrocinador, reloj, premios, fechas y campeón.
- Fases de la final hacia abajo, cada una con las partidas que hay sobre las esperadas («Round of 32 · 14/16»).
- Preliminares plegadas, por país y por ronda.
- **Players**: los 32 por país, con clasificado o directo.
- Se respeta el check «Result»: apagado, nada desvela quién ganó ni quién pasó de ronda. Por eso las fases aún no
  jugadas no enseñan quién está clasificado.
- El cuadro dibujado queda para después.

## 6. Avisos nuevos en Audit (solo competiciones configuradas)

1. Ronda con un nombre que no sabemos traducir.
2. Fase con más partidas de las que caben, o edición terminada a la que le faltan.
3. La ronda no cuadra con el cuadro (por ejemplo, alguien en cuartos sin haber ganado dos partidas). Solo se comprueba
   si las rondas anteriores están completas; es un aviso, no cambia nada.
4. GtE y otra fuente dan ganadores distintos.
5. Corrección que ya no encuentra su partida.

## 7. Pasos

| paso | qué | cómo se comprueba |
|---|---|---|
| **CO0** | Informe de World Go Immortal con los datos reales: qué partidas hay, de qué fuente, con qué nombre de fase y cómo quedarían. No cambia nada | Victor revisa el informe |
| **CO1** | Fichero de configuración, reglas comunes, GtE manda también en la sección, «Unsorted» | la 1.ª edición queda completa; la 2.ª se ordena sin tocar la configuración |
| **CO2** | Vista de la edición: ficha, fases con recuento, preliminares plegadas, Players | en el móvil |
| **CO3** | Botón Fix, «Apply to all», lista Fixes y deshacer | corregir una partida desde el móvil y deshacerlo |
| **CO4** | Avisos de Audit y SGF de GtE primero | Audit sin falsos avisos en esta competición |

Cada paso va en su rama y con sus tests. Después, la segunda competición mide si el sistema funciona: debería bastar con
escribir su fichero, sin cambiar código. Conviene que sea otra eliminatoria (LG o Samsung) y dejar las ligas para más adelante.

## 8. Riesgos

- **GtE cambia su página:** se dejaría de leer bien. Ya hay tests del lector; además, una edición que pierda partidas de
  golpe no debe sustituir a la buena.
- **Mover partidas de sección** puede cambiar cómo se calcula el campeón. Se compara el campeón de todos los torneos
  antes y después; solo puede cambiar World Go Immortal.
- **Ahora la web solo lee el archivo.** Fix es la primera escritura: va con el mismo token de la app y no modifica
  `archive.db` directamente, solo el fichero de correcciones.
- **Datos que faltan:** en GtE no se ha visto la preliminar de Vietnam. Si ninguna fuente la tiene, su jugador saldría como
  directo.

## CO0 — Informe (19-dic, script hecho; falta pasarlo con los datos reales)

`competicion_informe.bat [torneo]` → `kifumaster/competicion_informe.py` (solo lee; ni red ni cambios) deja
`kifumaster/data/competiciones/<torneo>.txt`: cómo está hoy, cómo llama cada fuente a sus rondas, cómo quedaría y las
dudas. Las reglas están en `kifumaster/competiciones.py`, que usará también CO1. Tests: `tests/test_competiciones.py`.

Para CO1: `kifu_sync.py codigo` solo sube `*.py`, `*.txt` y `*.sh` de la raíz de `kifumaster/`; hay que añadir
`competiciones/*.json` para que el servidor los tenga.

## CO0 — Resultado con los datos reales (20-dic)

1.ª edición: 16/16, 8/8, 4/4, 2/2 y final completas una vez unidos los jugadores duplicados. 2.ª: 14 de 16 en la ronda de 32.

### Cada fallo, convertido en regla para todas

| fallo visto aquí | alcance | regla general | estado |
|---|---|---|---|
| Entrenamientos metidos en un torneo (6) | en todo el archivo desde 2023, solo estos 6 | ocultas: salen también de las listas de descarga. Aviso en Audit: partida nuestra que kifubara tiene en un torneo ignorado, con los mismos colores y ganador, y en ningún torneo oficial | ocultas: hecho · aviso: CO1 |
| GtE escribe distinto a un jugador y se crea otro | 50 jugadores solo de GtE/kifubara, 119 partidas; muchos parecen variantes, otros son nuevos de verdad | 2 unidos (27 partidas). Aviso en Audit con el candidato más parecido; se confirma una vez y queda como alias | 2: hecho · aviso y revisión de los 48: CO1 |
| GtE da el ganador equivocado, o lo da kifumaster | 5 partidas contradictorias: en 3 el SGF da la razón a GtE, en 1 no, 1 sin SGF | decide el SGF; sin SGF, GtE | hecho |
| El id de una partida cambia y su SGF queda suelto | 2 partidas al unir jugadores | si ya tiene SGF, conserva su id | hecho |
| kifubara fecha un día antes y la partida no entra (Byun – Dang) | cualquier torneo en juego | lo «posterior a GtE» se mira con un día de margen y solo si GtE no la tiene | CO1 |
| Nombre en otra escritura (Ha Quynh Anh, «하꾸윈안») | partidas recientes de jugadores poco conocidos | no se descarta en silencio: Audit, para añadir el alias | CO1 |
| Clasificados que salen como directos (GtE no da todos los resultados) | preliminares | clasificado = quien avanza en el cuadro de GtE, aunque no conste la partida | CO1 |
| Ronda que no se entiende | todas | «Unsorted» y Audit; se intenta antes por fecha y país de los jugadores | CO1 |
| El torneo tiene varios nombres | todos | tabla de nombres (abajo) | CO1 |

Cada fallo corregido lleva su test, para que no vuelva.

## Nombres e información, en la base de datos

Tres tablas nuevas en `archive.db`, que rehace `kifu_build` en cada pasada:

- **`ar_tournament_names`** (torneo, fuente, nombre, idioma, confirmado): «Shinhan Bank Cup», «World Go Immortal
  Championship», «World Qixian», «신한은행 세계 기선전»… Sirve para reconocerlo en cada fuente y para buscarlo en la app por
  cualquiera de sus nombres.
- **`ar_tournament_info`** (torneo, edición o vacío, campo, valor, fuente, fecha en que se leyó): una fila por dato. Lo general va
  sin edición; lo que cambie en una (premio, sede), con ella. Al guardar la fuente se sabe de dónde sale cada dato y si es viejo.
- **`ar_phases`** (torneo, edición o vacío, fase, nombre, nivel, orden, partidas esperadas).

### De dónde sale cada dato

| dato | de dónde | cuándo |
|---|---|---|
| nombres en coreano, chino, japonés e inglés | PlayGo (ya los descargamos con cada torneo) | cada día, solo |
| edición en curso, calendario, campeón, cabezas de serie | GtE (ya descargado) | cada día, solo |
| fechas, participantes, campeones anteriores | nuestras partidas | cada día, solo |
| historia | kifumaster (24 de los 34 seguidos ya la tienen) | ya está |
| organizador, reloj, komi, premios, sede | los busca Claude (prensa, web oficial, Wikipedia), con su fuente | una vez, al configurar la competición |

Lo último no se automatiza: ninguna fuente nuestra lo da de forma ordenada, y cambia poco. Va en el JSON de la competición.
Cuando empieza una edición nueva, Audit recuerda repasar la ficha si tiene más de un año.

## Receta para cada competición

1. `competicion_informe.bat <torneo>`: nombres, rondas, huecos y dudas.
2. Claude escribe el JSON (nombres, fases, ficha con fuentes) y Victor lo revisa.
3. Lo que falle y no sea propio de ese torneo se arregla como regla general, con su test.
4. Se compara el catálogo completo antes y después: solo puede cambiar lo previsto.

## CO1 y CO2 — Hecho (20-dic, rama `competiciones-fases`)

`kifumaster/competiciones.py`, llamado por `kifu_build` al final de cada reconstrucción (esquema 10). Tablas nuevas:
`ar_tournament_names`, `ar_tournament_info`, `ar_phases`, `ar_participants` y `ar_warnings` (lo que enseña Audit, K1-K10).

- **Fase de cada partida:** GtE → kifubara y PlayGo → el cuadro (los dos ganaron la ronda anterior) → antes de empezar el
  cuadro, la preliminar de su país. Si nada lo aclara, «Unsorted». Una sección por fase, de la final hacia abajo.
- **Participantes:** la primera ronda y la lista de GtE («Tournament member»), con país; clasificado = quien avanza en la
  preliminar aunque no conste el resultado; «seed» = cabeza de serie.
- **Nombres:** salen solos de kifumaster, kifubara y PlayGo. Los ficheros `promocionados.txt`, `gte_torneos.txt` y
  `kifubara_torneos.txt` se quedan: dicen qué torneo es cada cosa antes de que exista la configuración.
- **Para todos los torneos seguidos:** lo reciente de kifubara entra desde la última partida que da GtE, no desde que GtE tocó
  su página (27 partidas que se quedaban fuera en 8 torneos). Alias de Ha Quynh Anh.
- **Un JSON con errores no para la pasada:** ese torneo se queda sin ordenar y sale en Audit (K1).
- **Página:** Info y Players plegados, «16/16» en cada fase, preliminares plegadas, y buscar por cualquiera de sus nombres.

Con los datos reales: 1.ª edición completa (32, 16, 8, 4 y final); 2.ª, 16 de 16 en la ronda de 32; ninguna partida sin fase;
ninguna partida de otro torneo cambia.

### Cuadro (20-dic, rama `archivo-cuadro`)

La vista de la edición enseña las eliminatorias como cuadro, con un botón Bracket / List que se recuerda (`br` en el estado). El
servidor da las rondas en `bracket` ([{name, slots, wins}], de `ar_phases`), solo si cada una tiene la mitad de cruces que la
anterior; un torneo con otro formato se queda en la lista sin tocar nada. `arBracket` (js/archive.js) coloca los cruces de la final
hacia atrás, porque GtE puede volver a sortear entre rondas; si en una ronda hay más cruces de los que caben, sale la lista. Con
menos de 1060 px libres, una ronda cada vez con pestañas; con más, el cuadro entero (tapa el panel Game, que ahí está vacío). Sin
resultados, la segunda ronda dice «A / B» y las siguientes «Hidden». Los próximos cruces no están en las fuentes: salen al jugarse.

## Formatos de los torneos seguidos (20-dic, rama `cuadro-entradas`)

34 torneos, clasificados por su última edición terminada. ✅ = con su fichero.

| tipo | nº | torneos | cómo se ve |
|---|---|---|---|
| A. Cuadro simple | 5 | World Go Immortal ✅, Samsung ✅, Senko World Women's ✅, Senko Women's Saikyo ✅, Women's Kuksu ✅ | cuadro |
| B. Cuadro con entradas tardías | 8 | LG ✅, Chunlan ✅, Ing ✅, Lanke ✅, Wu Qingyuan ✅, GBA ✅, NHK ✅, Women's Kisung ✅ | cuadro; quien entra directo lleva una S |
| C. Cuadro + título contra el campeón | 11 | Tengen ✅, Oza ✅, Honinbo ✅, Gosei ✅, Judan ✅, Women's Honinbo ✅, Women's Kisei ✅, Mingren ✅, Tianyuan ✅, Qisheng ✅, Supreme Player ✅ | cuadro con una columna más; el campeón lleva ★ |
| D. Liga + título | 3 | Kisei ✅, Meijin ✅, Women's Meijin ✅ | tabla cruzada + serie |
| E. Relevos, el que gana sigue | 1 | Nongshim ✅ | lista en orden con lo que le queda a cada país; campeón, el país |
| F. Liga por equipos | 4 | Chinese City League A ✅, Korean Baduk League ✅, Chinese Women's City League A, Korean Women's Baduk League | equipos con sus jugadores, puesto y campeón (de GtE); las femeninas no están en GtE |
| G. Con repesca | 2 | GS Caltex ✅, Korean Myeongin ✅ | doble eliminación: ganadores y perdedores, y la final |

A, B y C están todos (20-dic, rama `cuadro-bc`). Un torneo nuevo de esos tipos solo necesita su fichero: fases con id `rN`, `final` (la del aspirante si hay `titulo`) y `titulo`.
Si un dato ha cambiado con los años va como lista (`"partidas": [8, 16]`, `"al_mejor_de": [3, 5]`).

**Ediciones con otro formato.** Una fase con `patron` (regex sobre la sección y la ronda) recoge lo que no es del cuadro. Con
`"formato": true`, las ediciones que la tienen no se fuerzan a un cuadro: las ligas del Honinbo (hasta la 78.ª), Gosei (1–4), Mingren y
Supreme Player (1–5), y los cuadros de ganadores y perdedores del Judan (hasta la 49.ª). `cuadro_por_edicion` es para la que empezó
con otro número de jugadores según GtE (Ing 10). `ventana`: en los torneos que juegan cada ronda en un día, a cuántos días como
mucho de las demás puede estar una partida de esa ronda (lo anterior es preliminar).

**Fechas que no son de fiar.** Sin título de por medio, el cuadro se reconstruye de varias formas (por fecha, o por cuánto ganó cada
rival, porque en una eliminatoria se pierde una sola vez) y se queda la que más partidas coloca. El año de las partidas de GtE
que no lo traen sale de las notas de la página («Table was created», «Updated»), no de su fecha de modificación. Si al título le
faltan partidas, el campeón es el de la última, marcado como suposición.

**De dónde sale la ronda.** Solo las dos últimas ediciones tienen página de GtE guardada; las demás venían sin ronda. En una edición
terminada se reconstruye de la final hacia atrás (la última victoria de cada jugador antes de una ronda es la anterior) y
lo que digan kifubara o PlayGo solo rellena huecos, porque a veces llaman mal a la ronda. Los avisos de huecos y de «sin fase» son solo de
las tres últimas ediciones: a las antiguas les faltan partidas que no están en ninguna fuente. Las fases de grupos de la Samsung
(doble eliminación, hacia las ediciones 14–23) se quedan en parte en «Unsorted».

### Huecos, homónimos, resultados y fichas (20-dic, rama `cuadro-huecos`)
Reglas para todas las competiciones, no arreglos sueltos:
- **Partidas que faltan**: en las ediciones terminadas se añaden las del cuadro que tiene kifubara y nosotros no. Si kifumaster la tenía
  entre las que no sabe de qué torneo son, se trae de allí (no se duplica). La que al final no cabe en el cuadro se devuelve a su sitio. Una
  final va a la edición que acaba, no a la siguiente, que ya ha empezado sus primeras rondas.
- **Misma partida con otra fecha** (la de grabación y la de emisión): se empareja por los dos jugadores dentro de la temporada, en orden.
- **Homónimos** repartidos en dos: en una eliminatoria se pierde una vez; si entre los dos solo pierden una, son el mismo.
- **Resultado al revés**: quien pierde no juega la ronda siguiente. Si además otra fuente dice que ganó el otro, se corrige; si no, aviso
  `resultado_dudoso` (Audit, K11).
- **Título sin ninguna partida**: ya no se da por campeón a quien ganó la decisión del aspirante; sale sin campeón.
- **Samsung 14–23**: grupos de cuatro en vez de primera ronda («Group stage», `en_lugar_de` + `en`).
- **Fichas**: organizador, patrocinador, tiempo y premios, cada dato con su fuente.

Sigue incompleto porque ninguna fuente tiene las partidas: Women's Honinbo 15–32, Women's Kuksu 1–17, Mingren 27, 29 y 30, Tianyuan 30. Sin dato
en la ficha: tiempo de Mingren, Tianyuan y Women's Kisei, y premios de Mingren y Women's Kisei.

### Repaso antes del Fix (20-dic, rama `competiciones-repaso`)
Comprobado contra listas de campeones de fuera (NHK, Gosei, Oza, Women's Honinbo, Women's Kuksu: todas iguales). Reglas nuevas:
- **Edición vecina**: una partida del cuadro es de la edición cuya final viene después (`_cierres`, `_edicion_de`). Corrige las que kifumaster
  archiva en la de al lado (Judan 51–55) y las que nuestro propio relleno ponía mal. Una preliminar a más de veinte meses de las demás va a la
  edición que las jugaba entonces (Oza 28 → 26). Lo que dice GtE no se mueve.
- **Título a medias o sin partidas**: campeón, quien lo defiende en la edición siguiente sin jugar el cuadro (`titular`): Mingren 23 y 27, Tianyuan 30.
- **Nadie juega dos veces una ronda**: la que se jugó a más de mes y medio de las demás se queda sin fase.
- **`partir` y `orden`** (JSON): dos series con la misma numeración. Qisheng: 1–4 (1999–2004) y 1–6 (desde 2013), con la 2.ª de 2014, que no salía.
- **Women's Kuksu**: ganadores y perdedores en las ediciones a doble eliminación.
- 7 duplicadas, 6 partidas de otra época y 16 nombres de jugador, en los ficheros de siempre.

- **Ediciones que la fuente no tiene o no fecha**: salen de kifubara, en orden, entre las que sí tienen fecha. Mingren 29–31 y Women's Kisung 1–5.
- **Las jugadas de los 36.818 SGF, comparadas entre sí** (también con el tablero girado) y con los datos del catálogo. De ahí:
  - `jugadores_iguales.txt`: jugadores que kifumaster tiene en dos fichas (Ri Ishu y Lee Ishu…). `kifu_build` los junta antes de cruzar las fuentes.
  - GtE con el año mal (previa de la Ing 9, Qisheng 5): la misma pareja, el mismo día y mes, en la misma edición, es la misma partida.
  - Ligas por equipos: GtE pone la fecha de la jornada y kifumaster la de la partida, y salían dos veces (unas 145 en la liga coreana y la china). Mismos
    colores y ganador, a menos de cinco semanas, es la misma.
  - Una partida de GtE no casa con la de kifubara si kifubara la pone en otro de nuestros torneos.
  - Auditoría **F2**: partidas del último año con las mismas 60 primeras jugadas. Avisa de las repetidas que no se ven por nombre y fecha.
- SGF que son de otra partida, sin arreglar (hay que ver cuál de los dos está mal): Wu Qingyuan 9, partidas 2 y 3 de la final (454d0649, 85d65653);
  Judan 12 (71a0e6fd, c4eccd30); Yokotsuka – Takeuchi del Judan 65 y la Gosei 51 (54f7d269, ba668bb1).

Pendiente: CO3 (corregir desde la app), SGF de GtE primero (CO4), 14 jugadores parecidos sin confirmar (K10), los SGF cambiados de arriba. En CO3, las
correcciones de fase tienen que aplicarse después de `competiciones.aplicar` (hoy el «nivel» de `correcciones.txt` va antes y en una
competición configurada lo decide su fase).

### Visor de partidas (20-dic, rama `archivo-visor`)
- **Atrás**: cada pantalla del archivo (vista, ficha, partida) es una entrada del historial del navegador (`arNavGo`, `arNavShow`). El botón
  «← Back» de la cabecera y el «atrás» del teléfono vuelven a la anterior, con su desplazamiento y lo que estuviera desplegado.
- **Nombres**: en la ficha de la partida, los del archivo. Si el SGF parece de otra partida o tiene los colores al revés, se ven los suyos.
- **Tiempo**: en coreano, chino o japonés se traduce («30 min + 30 s per move»); en segundos, sale en horas y minutos.

### Repaso del Audit (20-dic, noche, rama `finales-tipo-b`)
- La partida que falta de una final va con las otras de esos dos aunque sea meses después (Chunlan 8); la Ing 9 fue al mejor de tres.
- Si GtE da una ronda, caben las suyas (`_caben`, también las ocultas): lo que otra fuente pone de más es de la previa u otro torneo (GBA 5).
- «U Boi» = «Wu Boyi» (呉柏毅): con dos fichas, la previa A del Judan 65 y la Gosei 52 salía en el cuadro y en el título.
- Correcciones: semifinal del Women's Kisei 30 (Mukai Chiaki, no Okuda Aya dos veces); fuera una partida de GtE sin rival (Judan 64).
- Sin arreglar, para el Fix o a mano: K11 de la NHK 22 y del Women's Honinbo 17 (resultado o SGF), P2 de kifumaster (casi todas
  partidas anuladas y vueltas a jugar: comparar los SGF), y las rondas viejas a las que les faltan partidas en todas las fuentes.
- F1 (SGF sin partida, 101): copias de GtE de partidas que ahora son una sola. kifu_build las aparta en `sgf_sobrantes/` y las devuelve si la partida reaparece.
- Audit del 21-dic: P2 ya no cuenta las anuladas («Void») ni las tablas, que se repiten el mismo día; `no_es` en el fichero de una
  competición para los nombres de otras fuentes que ya se miraron y no son ella (K6); Chen Haojin = Chen Haoxin; Women's Meijin 17
  con su partida 3; una partida de kifubara repetida en la liga china femenina.
- Las correcciones de partidas que trae competiciones (finales de kifubara) se aplican después de competiciones (Honinbo 81: la partida 3 dos veces; Fukuoka 3–2).

### Tipo D (21-dic, rama `tipos-dg`)

- Kisei, Meijin y Women's Meijin configurados. Los campeones de todas las ediciones terminadas cuadran con la lista de la
  Nihon Ki-in / Wikipedia (ganador y marcador), salvo tres series a las que les falta alguna partida en todas las fuentes
  (Meijin 26 y 45: sale el campeón por quien defendió el título; Meijin 34: 4–0 en lugar de 4–1).
- Kisei: fases Title match, Challenger decision (al mejor de 3; desde la 41.ª el de la liga S empieza con una victoria),
  Challenger playoff (la escalera de los ganadores de liga), Leagues (S, A, B, C; la página las separa), Top players
  tournament y Dan sections (hasta la 24.ª). Lo de kifubara «Final Tournament» es una previa.
- Reglas nuevas para todas: (1) una partida de una serie que kifubara trae con otra fecha y ya teníamos (mismos colores y
  resultado, a una semana) sobra; (2) una partida de una serie que kifumaster pone en la edición de al lado (sin otra a
  cuatro meses en la suya, y la serie de esos dos a un mes en la otra) se muda; (3) en una liga, lo que solo pone
  kifumaster entre uno de la liga y alguien que apenas juega es de la previa; (4) en una edición de otro formato sin liga,
  lo que nadie aclara es previa; (5) sin título ni final, el campeón de una liga o un suizo es quien más ganó (Women's
  Meijin 1 y 2), y si falta, el que defendió el título.
- `"a_mano": {partida: fase}` en el fichero de una competición, para lo que ninguna fuente dice bien (una partida del suizo
  del Women's Meijin 2 que kifumaster daba como del título).

### Tipo G (21-dic, rama `tipos-dg`)

- GS Caltex y Myeongin coreano configurados. Campeones comprobados con Wikipedia y la prensa coreana: GS Caltex, las 22
  ediciones con ganador y marcador correctos; Myeongin, todos los ganadores bien salvo la 8.ª (una sola partida, sin campeón),
  y tres marcadores con una partida de más o de menos en las fuentes (27.ª 3–2 por 3–1, 33.ª 3–1 por 3–0; 6.ª y 4.ª 2–1).
  Wikipedia da la 36.ª 3–0, pero fue 3–1 (lo nuestro está bien).
- Las dos han cambiado de formato: título contra el titular, liga, eliminatoria y, desde la 30.ª (GS Caltex) y la 44.ª
  (Myeongin), doble eliminación. En el fichero, fases Final, Challenger decision, cuadro, Winners'/Losers' bracket y League.
- Reglas nuevas para todas: (1) en una edición de doble eliminación, lo que nadie aclara entre dos del cuadro va al de
  ganadores si ninguno ha perdido aún y al de perdedores si los dos ya perdieron; la «Round of 16» o «Quarterfinal» de
  kifubara es la del de ganadores; (2) una traducción del fichero y un «title match» explícito mandan también en los años de
  otro formato. kifumaster llama «Final 1st round» a la 1.ª partida de la final (traducción).
- kifubara_torneos.txt: «Korean Myeongin», «43 Myeongin» y «Korean GS Caltex Cup» son las mismas competiciones.

### Tipo E (21-dic, rama `tipos-dg`)

- Nongshim configurada: fase «Main stage» de tipo «relevo» (las de dos países distintos) y la previa por país (las de uno).
  La página las pinta en orden con, tras cada una, cuántos jugadores le quedan a cada país (cinco por equipo; si nos faltan
  partidas la cuenta es aproximada). El campeón es el país del ganador de la última partida: las 27 ediciones terminadas
  cuadran con Wikipedia. Audit compara el país con el campeón de GtE («Team Korea»).
- Un torneo sin cuadro ni título (solo fases de su formato) trata todas sus ediciones como de ese formato.



### Tipo F (21-dic, rama `tipos-dg`)

- De la página de GtE de cada temporada salen los equipos con sus jugadores («Team & Member»), la clasificación («Final
  rank» o la columna «Rank» de la liga) y el campeón (quien gana la final de «Post season»; sin playoffs, el primero). Se
  guardan en ar_teams y ar_team_members (competiciones._equipos, para cualquier torneo con esa sección). La edición
  enseña «Teams» y el campeón es el equipo; la página de campeones también.
- GtE solo estaba guardada para las dos últimas temporadas. `gte_leer.py --solo kr/kl --historico` (y `cn/al`) lee una vez
  las anteriores que falten (unas 45 páginas, una cada 6–8 s); las que GtE no tiene se apuntan para no volver a pedirlas.
- Audit C9: liga por equipos o relevo terminado sin campeón. Las dos ligas femeninas no están en GtE: se quedan sin
  equipos ni campeón mientras no haya otra fuente.


### Audit: año de corte (21-dic, rama `audit-corte`)

- En el Audit, «Ignore before year»: oculta lo de ediciones que terminaron antes de ese año (o partidas de antes, si el aviso no
  nombra edición). Se guarda en el servidor (archive/audit_corte.json, junto a archive.db; la pasada diaria no lo toca) y vale
  para todos los dispositivos. Cada check dice cuántos ha ocultado («+N before AAAA»). Los de integridad (A) y estado actual (S)
  no se cortan. Vacío = sin corte (por defecto).

### Audit: avisos marcados (21-dic, rama `audit-ack`)

- Cada ejemplo del detalle de un check tiene «Ack» (con nota opcional); «Ack all» marca todos los que el check tiene ahora.
  Se guarda en el servidor (archive/audit_ack.json, junto a archive.db). La marca va con el contenido del aviso: si cambia,
  vuelve a salir; si deja de salir (se arregló), la marca se olvida sola. Lo marcado no cuenta y, si no queda nada, el check
  pasa a PASS; «Show acknowledged» lo enseña con su nota y fecha, y deja desmarcarlo. La integridad de la base (A) no se marca.
- Objetivo: Audit a cero (año de corte, arreglar lo que se pueda y marcar lo que no tiene arreglo), para que lo nuevo se vea.

### Botón Fix (21-dic, rama `fix-boton`)

- En la partida abierta (🛠) y en el Audit (botón Fix junto a cada partida que nombra un aviso; «Same player» en K10; «Fixes» para
  ver y deshacer todos). Arreglos: ocultar, quitar el SGF (es de otra partida), resultado, fase (torneos configurados), edición,
  negras/blancas (un jugador que ya exista) y unir dos nombres del mismo jugador. Con nota opcional.
- Se guardan en el servidor (archive/arreglos.json) y kifu_build los aplica en cada pasada (kifumaster/arreglos.py): ocultar,
  edición y jugadores como correcciones.txt; resultado y sin SGF al final de todo; fase como «a_mano»; unir como gogod_alias.txt.
  Ocultar, resultado y quitar el SGF se notan al momento; lo demás, tras `archivo_diario.sh --solo-catalogo`.
- Un SGF quitado: la página deja de darlo al momento; la pasada lo aparta a sgf_sobrantes/ y no lo vuelve a pedir.
