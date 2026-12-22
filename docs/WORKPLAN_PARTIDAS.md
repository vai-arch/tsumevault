# WORKPLAN_PARTIDAS — Análisis de mis partidas

Estado: **bloque 1 desplegado y dado por bueno el 17-dic-2026 (servidor, app y vuelta al listado). Bloque 2 (repaso) aprobado, programado y probado el 17-dic y desplegado el mismo día; pendiente de que Victor lo pruebe. Bloque 3 (mejora desde el PC) aprobado, programado y probado el 17-dic y desplegado el mismo día; primera partida subida desde el PC de casa. Bloque 4 (estadísticas) aprobado, programado y probado el 17-dic y desplegado el mismo día. Nivel por fase (10.6), desplegado. Despistes y filtros (10.7) programados y probados el 17-dic (rama `despistes`), desplegados.**
Base revisada: `main` en `456f927` (16-dic-2026), esquema de la BD v8.

| Bloque | Qué da | Estado |
|---|---|---|
| **1. Fox en la app** | Partidas de Fox bajadas, analizadas y visibles en Play | Hecho |
| 2. Repaso | Los 3 errores más caros de cada partida, con dos intentos | Desplegado; pendiente de probar (sección 8) |
| 3. Mejora desde el PC | Análisis de más calidad, diario y a mano | Desplegado; primera pasada completa en marcha (sección 9) |
| 4. Estadísticas | Medias y gráfica, con el mismo bloque para cada servidor | Desplegado |

Los requisitos completos están en Notion (TVREQ-46).

---

## 1. Qué tendrás al terminar el bloque 1

- En las estadísticas de Play, un selector **IA · Fox** que recuerda la última página vista.
- En la página de Fox: la línea de rango (que deja la página de la IA), un botón para bajar las nuevas y el histórico con 👁, ⬇ y 🗑.
- Las partidas nuevas se bajan solas una vez al día y se analizan en segundo plano, como las de la IA.
- El 👁 abre el visor de siempre, con la gráfica y tus errores.

Fuera de este bloque: estadísticas, repaso, análisis desde el PC y otros servidores.

## 2. Lo que se ha comprobado en Fox

Con las 19 partidas que Fox devuelve hoy (del 1-nov al 8-dic; todas de rango y de 19×19):

| Dato | Cómo viene | Qué hacemos |
|---|---|---|
| **Komi** | `KM[375]` en igualadas | **Se corrige a 7,5 al guardar.** Sin corregir, el analizador lo recorta a 50 y todo el análisis saldría mal (probado con el código actual) |
| Komi con handicap 1 | `KM[0]`, `HA[1]`, sin piedras | Se deja en 0 y cuenta como igualada |
| Resultado por puntos | `RE[B+38.75]`, en recuento chino | Se multiplica por 2: 77,5 puntos, como las de la IA |
| Abandono | `RE[B+R]` | «ganada» o «perdida», sin puntos |
| Fecha | Texto en hora de China, más una marca de tiempo | Se usa la marca de tiempo y se ve en tu hora |
| Tiempo por jugada | No viene | Solo duración total |

**Sin comprobar, porque no tienes ninguna partida así:** handicap de 2 o más piedras, reglas japonesas y tableros que no sean de 19×19. Regla de seguridad: si algo no se reconoce, la partida se guarda y se ve, pero no se analiza, y queda anotado en el registro del servidor.

## 3. Cambios en el servidor (rama `fox-partidas-servidor`)

**FP1 — Base de datos, esquema v9.** Dos tablas nuevas; no se toca ninguna existente.

- `my_games`: una fila por partida de cualquier servidor.
  - Identidad: `id` (`fox:<chessid>`), `source`.
  - Partida: fecha, duración, color, rango propio, nombre y rango del rival, handicap, komi, reglas, resultado, puntos, número de jugadas, tamaño, si es de rango, `sgf`.
  - Sincronización: `deleted`, `updated_at`, `server_at`.
  - `account`: el UID con el que se bajó. Si cambias de usuario, la app enseña solo las del actual.
  - `analyze`: 0 si algo no se reconoció; se ve, pero no se analiza.
- `game_accounts`: una fila por servidor con tu usuario y el resultado de la última bajada (cuándo, cuántas nuevas, error).

Las partidas contra la IA siguen en `ai_games`. Moverlas sería arriesgar datos buenos sin ganar nada: la app las junta al pintarlas.

**FP2 — Bajada de partidas**, en `fox_api.py`:

1. Pide la lista a Fox y descarta las que ya están, incluidas las borradas. Así una borrada no vuelve.
2. Baja los SGF que faltan de uno en uno, con los 2 segundos de espera que ya se respetan. La primera vez, 19 partidas, es alrededor de un minuto.
3. Corrige el komi, guarda cada partida en cuanto llega y la pone en la cola de análisis.

Si Fox falla a medias, lo bajado se queda y la siguiente vez sigue con el resto. La red nunca se usa con la BD bloqueada, para no parar la sincronización.

**FP3 — Bajada diaria**, dentro del propio servidor, a partir de las 04:30 UTC (entre la copia de seguridad de las 03:07 y el archivo de las 05:37). Si falla, reintenta cada hora, tres veces como mucho. Se hace ahí y no con cron para no instalar nada a mano en el VPS ni guardar el token en otro fichero.

**FP4 — Rutas nuevas:**

| Ruta | Para qué |
|---|---|
| `GET` y `POST /fox/account` | Leer y guardar tu UID |
| `POST /fox/import` y `GET /fox/import` | Lanzar la bajada y ver cómo va |
| `GET /sync/my_games/pull` | Llevar las partidas a la app |
| `POST /sync/my_games/push` | Solo borrados: la app nunca crea partidas aquí |

**FP5 — Análisis.** La cola, la revisión al arrancar y el estado ✓ / ⏳ miran también `my_games`. El cálculo no cambia. Las 19 partidas suman unas 2.500 posiciones: calculo entre una y dos horas la primera vez, cediendo siempre el paso si estás jugando.

**FP6 — Vigilancia.** Última bajada en ⚙ → Estado del servidor, y comprobaciones de `my_games` en la auditoría de la BD.

## 4. Cambios en la app (rama `fox-partidas-app`)

**FP7 — Sincronización** de `my_games`, con el mismo mecanismo que las partidas de la IA. Con un servidor antiguo no hace nada.

**FP8 — Histórico compartido.** La fila del histórico sale de la página de la IA a un fichero nuevo, `js/my_games.js`, y la usan las dos páginas. Cada origen solo indica cómo traducir su partida a la ficha común. Es la base para las estadísticas del bloque 4.

**FP9 — Página de Fox.**
- Selector arriba; el título de la ventana pasa de «Partidas contra la IA» a «Partidas».
- Línea de rango y casilla del UID, movidas desde la página de la IA. El UID que tengas en el dispositivo se envía una vez al servidor y después se borra de ahí.
- Botón de bajar, con el avance mientras trabaja («3/19»).
- Histórico: `07/12 23:15 · ○ · 18k · H1 · ganada · ✓`. Nombre del rival, duración y jugadas, en el tooltip.

**FP10 — Visor.** El 👁 abre la partida desde tu color y con tus errores.

**Versión del servidor** (pedida por Victor el 17-dic). `_subir_servidor.bat` escribe `server_version.txt` con la fecha y el commit del último cambio de `server/` (con `+` si había cambios sin commit). El servidor la lee al arrancar y sale en ⚙ → Estado del servidor, junto a la de la BD.

**Detalles de lo entregado:** la ventana, la ficha común, el histórico, la sincronización y la página de Fox están en `js/my_games.js`. En la partida que no se puede analizar sale «–» con el motivo, y el visor no deja analizarla. La copia local de la cuenta (`fox_account`) permite ver las partidas sin conexión.

**Volver al listado** (pedido por Victor el 17-dic). Botón ☰◀ en el visor, solo si la partida se abrió desde las estadísticas: vuelve a la misma página y altura, con la partida marcada; en el PC, también Escape. En el visor y en la descarga, el SGF de Fox sale con los puntos y los rangos traducidos (77.5, 18k); en la BD queda como lo da Fox.

## 5. Riesgos

| Riesgo | Qué se hace |
|---|---|
| Fox cambia o cierra la consulta | Lo bajado no se pierde. La página avisa con ⚠ y la fecha de la última bajada buena |
| Fox corta por preguntar mucho | Una pasada al día, 2 s entre consultas y solo lo nuevo. El botón no lanza otra bajada si ya hay una |
| Romper el histórico de la IA al compartir la fila | Pruebas que comparan la fila de la IA antes y después, y prueba en Chrome con tamaño de móvil |
| Fallo en la migración | Solo crea tablas. Copia de la BD antes de desplegar. La versión anterior del servidor funciona con la BD ya migrada |
| Análisis con datos mal leídos | Komi, reglas y handicap se validan; ante la duda, no se analiza |
| Más de 100 partidas entre dos bajadas | Solo entrarían las 100 más recientes. Con una bajada diaria no debería pasar |

## 6. Pruebas

**Automáticas**
- Fox, sin red, con respuestas reales guardadas en el repo: komi, puntos, color, hora, handicap 1, nombres chinos, respuesta rota y corte a medias.
- Servidor: migración de v8 a v9 y BD nueva; bajar dos veces no duplica; una borrada no vuelve; permisos de las rutas; la sincronización sigue respondiendo durante una bajada.
- Análisis: una partida de Fox entra en la cola con komi 7,5.
- App: fila de la IA idéntica a la de hoy, fila de Fox, sincronización y traslado del UID.
- Todas las suites actuales pasan igual que antes, y cada prueba nueva se comprueba rompiendo el código a propósito.

`python tests/test_my_games.py` (servidor y lectura de Fox); partidas reales en `tests/fox_sgf_fixtures.json`. `node tests/test_my_games.js` (app; necesita `sql.js` en `tests/node_modules`).

**Tuyas, en el móvil**
1. Abrir estadísticas → Fox: salen tu rango y el UID ya puesto.
2. Pulsar bajar: aparecen las partidas que devuelva Fox.
3. Mirar dos que recuerdes: fecha, color, rival y resultado correctos.
4. 👁 en una ya analizada: gráfica razonable, que empieza cerca de 0 en una igualada.
5. Borrar una, volver a bajar y ver que no reaparece.
6. La página de la IA sigue igual, sin la línea de Fox.
7. Al día siguiente: ⚙ muestra la bajada de la noche.

## 7. Orden de despliegue

1. Copia de seguridad de la BD en el VPS.
2. `fox-partidas-servidor`. La app actual no nota nada.
3. `fox-partidas-app`, creada desde `main` cuando la primera esté desplegada.
4. Pruebas en el móvil y cierre en Notion.

---

## 8. Bloque 2: repaso de los 3 errores

### 8.1 Cómo se usa

1. En el histórico (Fox e IA), botón **🎓** en las partidas analizadas (✓).
2. El tablero se abre justo antes del primer error, con la última jugada del rival marcada. Debajo: «1/3 · ● te toca». No dice qué jugaste ni cuánto costó.
3. Juegas. Si tu jugada pierde 2 puntos o menos respecto a la mejor, es acierto. Si no, dice cuánto pierde y tienes un segundo intento.
4. Tras el acierto, el segundo fallo o «Ver respuesta», se enseñan tu jugada de la partida (✕ y lo que costó), la mejor y su secuencia numerada.
5. «→» pasa al siguiente. Al terminar, el botón queda como **🎓 2/3**: los que acertaste de los que había. Se puede repetir; cuenta el último.

Para que quepa el botón en el móvil, «⬇ SGF» pasa a ser «⬇» en las dos páginas, con su tooltip.

### 8.2 Qué errores entran

- Los 3 de más coste entre los tuyos, en el orden de la partida. Sirven los que el servidor ya deja analizados.
- El coste es el del análisis a fondo (100 visitas), no el de la gráfica (16): un pico falso de la gráfica que se quede en menos de 6 puntos no entra.
- Errores seguidos en el mismo punto: solo el más caro de la cadena.
- Con menos de 3, los que haya. Sin ninguno, lo dice y la partida queda repasada.
- Las partidas contra otra persona en el mismo tablero no llevan 🎓: no hay un color tuyo.

### 8.3 Cambios en el servidor (rama `repaso-servidor`)

**RP1 — Esquema v10.** Tabla `game_reviews`: partida, fecha, resultado de cada error y campos de sincronización. Vale para `ai_games` y `my_games`. Sincroniza en los dos sentidos: gana el último repaso.

**RP2 — `POST /ai/review {id}`.** Devuelve los errores con sus alternativas, leyendo solo lo ya calculado. Nunca usa el motor. Si la partida no está analizada, lo dice.

**RP3 — `POST /ai/review_move {id, n, move}`.** Cuánto pierde una jugada. Si KataGo ya la miró a fondo (30 visitas o más), responde al momento; si no, la juega y hace una búsqueda corta (2 o 3 segundos). El resultado queda guardado. Tiene prioridad sobre el análisis en segundo plano.

### 8.4 Cambios en la app (rama `repaso-app`)

**RP4 — Sincronización** de `game_reviews`, como las demás.

**RP5 — Modo repaso**, en un fichero nuevo `js/review_mistakes.js`. Reutiliza el tablero, los sonidos de acierto y fallo, el doble toque para confirmar que ya usan los problemas, y la forma de pintar alternativas y secuencia del visor. Mientras está activo se ocultan los controles del visor: ni la gráfica ni 🔍, que darían la respuesta.

**RP6 — Histórico:** botón 🎓 y su resultado. ☰◀ y Escape salen del repaso al listado, en el mismo sitio. Salir a medias no guarda nada.

### 8.5 Riesgos

| Riesgo | Qué se hace |
|---|---|
| Margen de 2 puntos impreciso con pocas visitas | Es una constante, fácil de ajustar. Con el análisis del PC (bloque 3) mejorará sin cambiar el repaso |
| La mejor jugada según KataGo no se entiende | Se ve su secuencia. Filtrar por nivel sería otra mejora, no entra aquí |
| Errores en partidas ya decididas, poco útiles | Entran, como los demás. Si molestan, se pueden excluir cuando la diferencia sea muy grande |
| Romper el visor o el modo de adivinar | Código aparte; las pruebas del visor deben pasar igual, y se prueba en Chrome |
| Sin conexión | El repaso necesita el servidor: avisa y no se abre |

### 8.6 Pruebas

**Automáticas:** elección de los 3 (orden, empates, cadenas, menos de 3, ninguno, pico falso); acierto justo en 2 puntos; jugada conocida, desconocida e ilegal; migración v9 a v10; que `/ai/review` nunca arranca el motor; dos intentos, respuesta y resultado; y el recorrido completo en Chrome, en móvil y PC.

**Tuyas, en el móvil:** repasar una partida de Fox y una de la IA; comprobar que nada delata la respuesta antes de tiempo; ver 🎓 2/3 en el listado y también en el PC.

### 8.7 Despliegue

Copia de la BD → `repaso-servidor` → `repaso-app`. Como en el bloque 1, la primera no se nota.

---

## 9. Bloque 3: mejora desde el PC

### 9.1 Cómo funciona

1. Un programa en el PC pregunta al servidor qué partidas faltan por mejorar (Fox e IA), de la más reciente a la más antigua.
2. Las analiza de una en una con KataGo y sube cada una al terminar. Si se corta, se pierde como mucho la que estaba a medias.
3. En el histórico, la partida pasa de ✓ a ✓✓. La gráfica, 🔍 en cualquier jugada y el repaso usan ese análisis; el del servidor queda como respaldo.
4. Se lanza a mano con `mejorar_analisis.bat` o a diario con una tarea de Windows, como `diario.bat`.
5. Antes de preguntar qué falta, pide al servidor que baje las partidas nuevas de Fox (`POST /fox/import`, lo mismo que el botón ⟳) y espera a que acabe. Si Fox falla, avisa y sigue con lo que haya (22-dic-2026).

### 9.2 Decisiones

- **En el PC de casa** (RTX 5060 Ti). Desde el portátil, solo a mano y para partidas sueltas.
- **Todo en git menos `mejorar_analisis.ini`**: rutas de ese PC y, si el servidor la pide, la clave. El repo es público.
- **Modelo y visitas iguales en todos los PC**, fijos en el código, para no mezclar calidades. El servidor anota el modelo y rechaza los que no coincidan.
- **Modelo: `kata1-b18c384nbt-s9996604416-d4316597426`.** Los transformers nuevos son más fuertes por visita, pero muy lentos sin una tarjeta gráfica buena. Medido el 17-dic en una CPU de 2 núcleos: b18, 4,7 visitas/s; el transformer pequeño (b10c384h6), 0,6.
- **Visitas: 500 por posición**, confirmadas con la prueba (9.4).
- **Guardado:** una fila por partida en la BD del servidor. La app la pide al abrir la partida; no se sincroniza.
- **Jugadas probadas en el repaso que el PC no miró:** el servidor evalúa esa jugada y la mejor con su propio modelo. Mezclar modelos daría pérdidas falsas.
- El análisis dentro del SGF queda para después.

### 9.3 Orden

**PC1 — Prueba** (rama `mejora-pc-prueba`): `mejorar_analisis.bat --rapida` (velocidad, 8 posiciones) y `--prueba` (partida entera con 100, 500 y 2000 visitas, comparada con el servidor). Solo lee. Pruebas: `python tests/test_mejorar_analisis.py`.

**PC2 — Servidor y app.**
- Esquema v11: tabla `game_analysis` (una fila por partida, datos comprimidos, con el modelo, las visitas y una clave de la partida analizada). Si el SGF cambia, el análisis deja de valer.
- `GET /ai/pc/pending`: partidas pendientes, con la posición ya preparada. `POST /ai/pc/result`: lo guarda tras comprobarlo entero.
- La app manda el id de la partida en `/ai/graph`, `/ai/analyze` y `/ai/mistake_best`; el servidor responde con el análisis del PC si lo tiene. Una variante o una posición que no es de la partida va al motor del servidor.
- Histórico ✓✓ y línea «Análisis del PC» en ⚙. Al arrancar, el servidor no analiza lo que ya hizo el PC.
- Una partida con turnos que no se alternan se queda con el análisis del servidor.

**PC3 — Programa y tarea diaria.** `mejorar_analisis.bat` (todas las pendientes), `--max N`, `--auto`; `mejorar_analisis_programar.bat` (21:37; registro en `mejorar_analisis.log`). Solo una pasada a la vez por PC. Busca primero el KataGo de tarjeta gráfica más nuevo y avisa si solo hay uno de procesador.

Pruebas: `python tests/test_pc_analysis.py` (servidor) y `python tests/test_mejorar_analisis.py` (programa).

### 9.4 Resultado de la prueba (17-dic)

PC de casa, RTX 5060 Ti, una partida de 99 jugadas: 898 visitas/s; una de 130 jugadas a 500 visitas, 73 s. Comparado con 2000 visitas del mismo modelo:

| Análisis | Desviación media | Posiciones con 3 puntos o más | Mis errores (11) |
|---|---|---|---|
| Servidor | 1,1 | 8 | 3 sin ver y 2 falsos |
| PC, 100 visitas | 0,2 | 0 | Los 11 |
| PC, 500 visitas | 0,1 | 0 | Los 11 |

Portátil, solo con el procesador (eigen): 4 visitas/s, casi 5 horas por partida; no es viable. Con OpenCL (Intel Iris Xe): 50 visitas/s, 22 minutos por partida; sirve para partidas sueltas, con `--max 1`.

---

## 10. Bloque 4: estadísticas

### 10.1 Qué se ve

Un bloque plegable «Rendimiento», el mismo en la página de la IA y en la de Fox, encima del histórico. Filtro **Todas · Igualadas · Recibo · Doy** (handicap) y un botón que cambia entre medias y gráfica; se recuerdan los dos.

**Medias:** las últimas 10 partidas frente a las 10 anteriores.

| Métrica | Cómo se calcula |
|---|---|
| Accuracy | Fórmula de KaTrain 1.21 (`game_report`): 100 × 0,75^(pérdida media ponderada). Pesan más las jugadas difíciles |
| Puntos perdidos por jugada: apertura, medio juego, final | Media de mis jugadas 1–60, 61–150 y desde la 151, con un tope de 30 puntos por jugada (los de la referencia de 10.6; antes, los cortes de KaTrain) |
| Errores graves | Despistes míos de 12 puntos o más, por cada 100 jugadas; cada uno cuenta una vez (10.7) |
| Veces sin verlo | Cuántas jugadas mías seguidas, de media, paso con el mismo error grave delante (10.7) |
| Segundos por jugada | IA: lo que pensé yo en cada una. Fox: duración entre jugadas, de los dos, porque Fox no da más; se indica |

**Gráfica:** una métrica cada vez, un punto por partida y la línea de la media de 10. Tocar una fila abre su gráfica; tocar un punto dice qué partida es y deja abrirla.

### 10.2 Reglas

- Las que dependen del análisis usan solo partidas ✓✓; los segundos, todas.
- Se comparan medias de partidas: cada una pesa lo mismo. Una fase cuenta en una partida si tengo al menos 10 jugadas en ella.
- La diferencia sale en verde o rojo solo si supera dos veces el error típico de la diferencia y hay al menos 5 partidas en cada lado; si no, en gris. Con 10 partidas, un cambio pequeño suele ser casualidad.
- Con menos de 20 partidas se enseña lo que haya y cuántas son.
- Handicap 1 = igualada. Las partidas contra otra persona en el mismo tablero no cuentan.
- No cuentan las de menos de 50 jugadas en total (aprobado el 17-dic).

### 10.3 Cambios

**ES1 — Servidor, esquema v12.** Tabla `game_metrics`: los números de cada partida, calculados al guardar el análisis del PC, con la versión de la fórmula. Al arrancar se calculan los que falten, así que las partidas ya analizadas no se repiten. `GET /sync/game_metrics/pull`.

**ES2 — App.** Sincroniza esos números (pocos bytes por partida), así que el bloque funciona sin conexión. Fichero nuevo `js/game_stats.js`, con los cálculos separados de la pintura.

**ES3 — Medias** y filtro. **ES4 — Gráfica:** eje fijo a la izquierda; se desplaza si no caben los puntos.

Los segundos por jugada no llevan color: ni más ni menos es mejor por sí mismo.

### 10.4 Pruebas

La Accuracy y el resto, contra la propia función de KaTrain con los mismos datos; cortes de fase, filtros, menos de 20 partidas, partida borrada o reanalizada; migración v11 a v12; recorrido en Chrome, en móvil y PC.

`python tests/test_game_metrics.py` (incluye los valores que da KaTrain) y `node tests/test_game_stats.js`.

### 10.5 Riesgos

| Riesgo | Qué se hace |
|---|---|
| La Accuracy no coincide con la que enseña KaTrain | Misma fórmula, pero depende del modelo y las visitas. Sirve para compararse con uno mismo |
| Partidas ya decididas: se pierden puntos sin importancia | Entran. Si distorsionan, se pueden excluir después sin repetir análisis |
| Rivales de nivel distinto | Cada servidor va aparte; la IA mezcla niveles. Se revisa con los datos delante |

### 10.6 Lo normal en mi rango (pedido por Victor el 17-dic; rehecho el 22-dic)

En la página de Fox, la tabla de medias lleva una columna con mi rango actual (p. ej. **14k**): los puntos que pierde de media un jugador de ese rango, en toda la partida y en cada fase.

- **Antes se decía un nivel por fase** («Final: 2d»). Se quitó porque no era creíble: perder pocos puntos depende también del rival y de la partida, «final» es solo de la 151 en adelante, en la apertura los rangos están muy juntos y con 10 partidas el margen era muy ancho.
- **Referencia:** GoRankData, copiada en `docs/REFERENCIA_NIVELES.md` con su método y sus límites. La copia no se actualiza sola. Se usa la tabla de medias, porque las mías también lo son.
- **Sin colores ni veredicto.** El tooltip explica de dónde sale y que perder menos no es tener más nivel.
- **Rango:** el que da Fox al abrir la página. Si no se conoce o está fuera de 15k–9d, no hay columna.
- **Para comparar lo mismo:** fases 1–60, 61–150 y 151 en adelante, y tope de 30 puntos por jugada (`METRICS_VERSION` 2).
- **La Accuracy no tiene referencia:** la de GoRankData se calcula de otra forma y no es comparable con la de KaTrain.
- **Contra la IA no sale:** elijo yo el rival y muchas partidas están decididas pronto.

### 10.7 Despistes y filtros (pedido por Victor el 17-dic, al ver sus primeros números)

**El problema:** en una partida ganada por 109 salían unos 50 errores graves. Era el mismo punto sin ver durante muchas jugadas: yo pierdo 30 puntos por no jugarlo, el rival me los devuelve, y así decenas de veces (la sierra de la gráfica).

- **Errores graves:** errores en jugadas mías seguidas con la misma sugerencia de KataGo son un solo despiste, como los puntos huecos de la gráfica y el repaso. Es grave si alguno llega a 12 puntos.
- **Veces sin verlo:** jugadas de media que dura cada despiste grave. 1 = no se repite.
- **Límite:** si KataGo cambia de sugerencia a mitad, cuenta como dos.
- **Las pérdidas por jugada y la Accuracy no cambian:** cuentan cada repetición, como KaTrain y como la referencia de niveles. El nivel usa la mediana, así que una partida así apenas lo mueve.
- **Mismas partidas en toda la tabla:** las dos columnas comparan las últimas 10 partidas analizadas y las 10 anteriores en todas las métricas, también en segundos. Las fechas de cada columna salen en el tooltip de la cabecera (en el móvil, al tocarla), porque cada filtro coge partidas de épocas distintas.
- **Handicap** separado en Recibo y Doy: son situaciones opuestas.
- **El cambio** se calcula con los números redondeados que se ven.

`METRICS_VERSION` 3: el servidor rehace los números al arrancar.

### 10.8 Histórico desplegable (pedido por Victor el 18-dic)

El histórico de la IA y el de Fox, con el mismo código. Cada partida ocupa una línea también en el móvil: fecha corta, color, rival, handicap, resultado, Accuracy, estado del análisis, 🎓 y 👁. Al tocarla se despliega el resto:

- **Números de la partida**, los de Rendimiento, junto a la media de las últimas 10 partidas con todos los handicaps (no sigue al filtro de Rendimiento). Sin colores: una sola partida varía mucho. Los errores graves van en número, no por cada 100 jugadas. Las métricas que la partida no tiene no salen.
- **Datos:** fecha y hora, jugadas, cómo acabó y, según la página, reloj, byoyomi y esperas saltadas (IA) o rival, rangos, duración, komi y reglas (Fox). Sustituyen al tooltip de la fila.
- **⬇ y 🗑.**

Lo desplegado se recuerda mientras la app está abierta, porque la lista se repinta sola. Sin cambios en el servidor.
