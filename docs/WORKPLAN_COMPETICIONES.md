# Orden de las competiciones, una a una (plan, 19-dic-2026)

Estado: **aprobado por Victor el 19-dic-2026**. Hecho: el script del informe (CO0). Primera competición: World Go Immortal (Shinhan Bank).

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
| ganador distinto en GtE y en otra fuente | gana GtE y sale en Audit |

Esto solo se aplica a las competiciones ya configuradas. Las demás siguen como hoy hasta que les toque.

## 3. Configuración: un fichero por competición

`kifumaster/competiciones/<torneo>.json`, en git. Lo escribe Claude y lo supervisa Victor. Borrador del primero:

```json
{
  "torneo": "world-go-immortal",
  "nombre": "World Go Immortal",
  "nombre_local": "신한은행 세계 기선전",
  "ficha": {
    "patrocinador": "Shinhan Bank",
    "organizador": "Maekyung Media Group",
    "gestion": "Hanguk Kiwon",
    "reloj": "Fischer, 30 min + 20 s",
    "premios": "400M KRW / 100M KRW"
  },
  "fases": [
    {"id": "final", "nombre": "Final", "nivel": "titulo", "al_mejor_de": 3},
    {"id": "sf", "nombre": "Semifinals", "nivel": "principal", "partidas": 2},
    {"id": "qf", "nombre": "Quarterfinals", "nivel": "principal", "partidas": 4},
    {"id": "r16", "nombre": "Round of 16", "nivel": "principal", "partidas": 8},
    {"id": "r32", "nombre": "Round of 32", "nivel": "principal", "partidas": 16},
    {"id": "pre", "nombre": "Preliminary", "nivel": "preliminar", "por_pais": true}
  ],
  "traducciones": [
    {"fuente": "kifubara", "ronda": "Chinese Qualifier", "fase": "pre", "pais": "China"}
  ],
  "ediciones": {}
}
```

- `traducciones`: solo lo que no cubran unas reglas comunes a todas las competiciones («Semifinal», «Best 4», «4강»…).
- `ediciones`: solo excepciones (otro premio, otro formato). Vacío si no hay ninguna.
- El komi no está en el borrador: hay que confirmarlo antes de ponerlo.

**Sale solo, sin escribirlo:** fechas, campeón, partidas por fase, huecos y participantes. Los participantes son los
jugadores de la primera ronda; quien ganó la final de su preliminar aparece como clasificado y el resto como directo.

### Nombres de la competición

Cada fuente la llama a su manera («Shinhan Bank Cup», «World Go Immortal Championship», «Shinhan Bank World Baduk
Immortal»…). Hoy esas equivalencias están en tres ficheros (`promocionados.txt`, `gte_torneos.txt` y
`kifubara_torneos.txt`). Al configurar una competición pasan a su JSON, en `nombres`, por fuente, y se quitan de los otros.

- En la app solo se ve **nuestro** nombre.
- Los números de edición se ignoran al comparar («2nd …» y «3rd …» son el mismo nombre).
- **Nombre nuevo** (cambia el patrocinador, por ejemplo): se detecta porque se parece o porque trae partidas que ya
  tenemos de esa competición. Sale en Audit con un botón para aceptarlo; nunca se une solo, porque hay torneos distintos
  con nombres casi iguales (Kiseon / Kiseong, Lanke Cup nacional / mundial).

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
