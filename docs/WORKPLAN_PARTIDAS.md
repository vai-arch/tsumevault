# WORKPLAN_PARTIDAS — Análisis de mis partidas

Estado: **plan del bloque 1 aprobado por Victor el 17-dic-2026. Servidor (FP1–FP6) desplegado el 17-dic. App (FP7–FP10) y versión del servidor desplegadas el 17-dic; 19 partidas bajadas. Volver del visor al listado: rama `volver-al-listado`, pendiente de desplegar.**
Base revisada: `main` en `456f927` (16-dic-2026), esquema de la BD v8.

| Bloque | Qué da | Estado |
|---|---|---|
| **1. Fox en la app** | Partidas de Fox bajadas, analizadas y visibles en Play | Desplegado; en prueba |
| 2. Repaso | Los 3 errores más caros de cada partida, con dos intentos | Requisitos cerrados |
| 3. Mejora desde el PC | Análisis de más calidad, diario y a mano | Requisitos cerrados |
| 4. Estadísticas | Medias y gráfica, con el mismo bloque para cada servidor | Requisitos cerrados |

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
