# WORKPLAN_CONTEO — Entrenar el conteo

Estado: **programado y probado el 23-dic-2026: L1–L5 en la rama `conteo`; L6 y L7, en `conteo-valorar`, que la incluye. Pendiente de desplegar y de que Victor lo pruebe.**

## 1. Para qué

Contar una zona suelta es fácil; lo difícil es el tablero entero: muchas zonas de dos colores y llevar la cuenta de cabeza. El método que se entrena es **llevar un solo número** (suma negras, resta blancas) con un recorrido fijo.

## 2. Cómo se usa

- Fila `counting` al final de los pendientes de Review: nivel, ★ y pendientes. No suma en «All» ni usa el SM-2.
- 3 tableros al día. Lo que no se hace **se acumula**, desde el día de la primera respuesta.
- Con los de hoy hechos, tocar «✓ done» da tableros de más, hasta que se sale. Cuentan para la ★ y la evolución, pero no adelantan los de mañana.
- El ejercicio se abre en su ventana: tablero, teclado propio y ● / ○ (½ en L5). Mientras se cuenta no sale ninguna suma. Al salir a medias, el mismo tablero espera.
- Corrección: lo que vale cada zona, las piedras muertas con ✕ y lo que se debía llevar tras cada zona. ✕ quita un tablero mal contado: no cuenta y queda anotado.
- Al tocar `counting` se despliega la evolución (aciertos, desvío medio, tiempo) y los niveles.

| Nivel | Qué se cuenta | Margen |
|---|---|---|
| L1 | 3 zonas marcadas, de los dos colores (de 4 a 30 puntos) | 0 |
| L2 | 5 zonas marcadas | 0 |
| L3 | Todas las de 3 puntos o más, marcadas | 2 |
| L4 | Todas, sin marcar | 2 |
| L5 | Resultado final: todas, prisioneros y komi | 2 |
| L6 | **Valorar**: ¿cómo vas? Jugada 150 en adelante | 2 |
| L7 | **Valorar**: ¿cómo vas? Jugada 100 en adelante | 2 |

- El margen de cada nivel se cambia en ⚙ («Conteo ±»), por dispositivo.
- ★ con 8 aciertos en las últimas 10 del nivel, aunque entre medias haya pasado por otros. La app sugiere; sube y baja él.
- Los tableros salen girados o en espejo al azar. Primero los que no han salido (los suyos antes que los del archivo) y, si se acaban, el que lleve más tiempo sin salir, con otras zonas. Desde L3, antes los que tienen menos zonas.

### Valorar (L6 y L7)

No se da un número, sino una de cinco respuestas, desde el lado de un jugador («eres ●»):

| Respuesta | Ventaja | Qué hacer |
|---|---|---|
| `++` gano claro | más de 15 | simplificar, no meterse en líos |
| `+` gano por poco | 5 a 15 | jugar sólido |
| `=` igualada | menos de 5 | buscar la jugada más grande |
| `−` pierdo por poco | 5 a 15 | apretar, sin locuras |
| `−−` pierdo claro | más de 15 | arriesgar: invadir, complicar |

- Los cortes (5 y 15) se cambian en ⚙. El margen es lo cerca que hay que estar de un corte para que valga también el escalón de al lado.
- Al corregir: la ventaja de KataGo, qué hacer y su mapa de territorio. Tocar el tablero quita y pone el mapa.
- Se elige antes el escalón que la posición; si no, casi todas saldrían igualadas.

## 3. De dónde salen los tableros (`server/counting.py`)

Todo en el servidor; el PC no hace falta. Un hilo mira partidas **terminadas contando**, de una en una y cediendo el motor:

1. Resultado oficial por puntos y komi.
2. KataGo dice de quién es cada punto del tablero final (una sola evaluación). Un grupo o una zona dudosos: fuera.
3. Se quitan las piedras muertas. Zona = hueco que solo toca un color. Vale los vacíos más 2 por piedra muerta.
4. La suma tiene que dar el resultado oficial, exacto, **con las reglas de esa partida**. Aceptar el recuento japonés o el chino indistintamente dejaba pasar partidas mal contadas.
5. Un segundo detector (160 finales al azar, en otro proceso y con prioridad baja) tiene que encontrar las mismas piedras muertas.

Primero todas las suyas (IA terminadas con pases y servidores). Si quedan menos de 60 sin usar, partidas al azar del archivo, sin tope de intentos. Cada partida mirada queda en `count_positions` con `ok` o el motivo del descarte, y no se repite.

**Prueba (28 partidas contra la IA, hasta el 26-nov):** con el segundo detector haciendo también de KataGo, unas 22 o 23 de 27 cuadran.

**Para valorar** vale cualquier partida, también por abandono. De cada una, un momento desde la jugada 150 y otro desde la 100: tranquilo (la ventaja cambia 6 u 8 puntos como mucho entre 4 jugadas antes y 4 después), con 50 puntos de ventaja como mucho y con la evaluación instantánea y una búsqueda de 100 visitas de acuerdo (5 puntos). Se prueban hasta 4 momentos por partida. Primero las suyas; con menos de 40 sin usar en una etapa, del archivo. Los dos tipos se turnan.

## 4. Datos (esquema v14)

- `count_positions`: `id` (`ai:`, `fox:`, `ar:`), `source`, `state`, `data` (tablero, zonas, prisioneros, komi, `exact`). Baja a la app.
- `count_judge` (v14): `id`, `stage` (150 o 100), `source`, `state`, `data` (tablero, ventaja de negras, mapa). En el registro, `id@etapa`.
- `count_log`: `try` (respuesta), `level` (cambio de nivel), `bad` (tablero mal). Solo se añade.
- `GET /sync/counting/pull`, `POST /sync/counting/push`. Números en `/server/status` → `conteo`.
- App: `js/counting.js`.

## 5. Límites

- Dos errores que se compensen darían una suma correcta. Con los dos detectores es muy improbable. Para eso está ✕.
- En las partidas contra la IA, el resultado oficial lo puso el propio KataGo.
- Sin comprobar: cuántas partidas del archivo sirven. Muchas acaban por abandono o están guardadas sin las últimas jugadas.
- La ventaja supone juego perfecto a partir de ahí: es una referencia de quién va mejor, no de quién ganará.
- Idea para después: hacer la misma pregunta en plena partida contra la IA.

## 6. Pruebas

`python tests/test_counting.py [carpeta para capturas]`: partidas reales, hilo, servidor con el KataGo falso y la app en Chrome, móvil y PC.
