# WORKPLAN_TAREAS — Control de las tareas automáticas

Estado: **desplegado el 22-dic-2026. Pendiente: ver las primeras ejecuciones automáticas.**

## 1. Para qué

Saber de un vistazo, desde el móvil o el PC, si cada tarea automática se ha ejecutado, dónde y cómo ha ido.

## 2. Reparto (decidido con Victor el 22-dic)

El portátil es de la empresa: lo importante vive en el PC de casa y el portátil tiene que ser prescindible.

| Tarea | Dónde | Hora |
|---|---|---|
| Vigilante del servidor | Servidor (cron) | cada 2 min |
| Copia de seguridad | Servidor (cron) | 03:07 UTC |
| Partidas de Fox | Servidor (hilo) | 04:30 UTC |
| Canales de vídeos | Servidor (hilo) | 05:05 UTC |
| Archivo de partidas | Servidor (cron) | 05:37 UTC |
| Copias y kifubara (`diario.bat`) | PC de casa | 21:07 |
| Análisis de partidas | PC de casa | 21:37 |
| Copia de vídeos | PC de casa | 22:13 |
| Solo copias del servidor (`copias_bajar.bat`) | Portátil | 13:21 |

`diario.bat` va en **un solo ordenador**: cada uno lleva su cuenta de kifubara, y entre dos podrían pasar de las 100 partidas diarias pactadas. El cuadro avisa si lo hacen dos.

## 3. Cómo funciona

- **Servidor** (`server/tasks_api.py`): junta las nueve en `tareas`, dentro de `/server/status`. Las suyas las mira donde ya dejan su resultado. Las de los ordenadores avisan con `POST /tasks/report` al empezar y al acabar; se guarda en `/opt/tsumevault/tareas.json`.
- **Ordenadores** (`tools/informe.py`): manda el aviso. Nunca hace fallar la tarea. En las automáticas espera hasta 10 minutos a que haya conexión.
- **App**: cuadro en ⚙ → Servidor. Al tocar una línea sale el detalle. El punto sobre ⚙ aparece solo si hay algo que mirar; se comprueba al abrir la app y, como mucho, cada media hora al volver a ella.

| Estado | Cuándo |
|---|---|
| 🟢 | Bien |
| 🟡 | Atrasada (2 días las del servidor, 3 las de los ordenadores), a medias (5 h sin acabar), con algún problema o con el código atrasado |
| 🔴 | Falló |
| ⚪ | Nunca se ha ejecutado; avisa a los 3 días |

- **Código atrasado:** al acabar, cada tarea mira si en `main` hay cambios que le afecten (`tools`, `kifumaster`, `server/ai_engines.py`, `*.bat`). El aviso se va en la primera ejecución después del `git pull`.
- **Quitar de la lista:** para una tarea que ya no se usa. Vuelve sola si se ejecuta otra vez.
- **Nombre del ordenador:** el de Windows, o el que se ponga en `mejorar_analisis.ini`, sección `[pc]`, `nombre = PC de casa`.

## 4. Arreglos que van con esto

- **kifubara daba por buena una pasada parada.** El programa acababa con 0 aunque se parara en la primera partida; así estuvo del 18 al 21-dic en el portátil sin que se notara. Ahora acaba con error.
- **Si kifubara pide parar (429), no se le pregunta más hasta el día siguiente** y sale en 🟡. Si el aviso es de una partida de GoGoD, se salta esa y sigue. El registro guarda qué contestó.
- **Unos 100 SGF iban y venían cada día:** el servidor apartaba los repetidos en `sgf_sobrantes/` y el PC se los volvía a subir. Ya no los sube.
- **Tareas de Windows:** se lanzan también con batería, no se cortan al desenchufar y esperan a tener red.

## 5. Límites

- Si el servidor entero se cae, el cuadro no puede avisar: se ve al abrir la app, porque no sincroniza.
- No hay avisos al móvil ni por correo. Se pueden añadir después sobre lo mismo.
- Los `.bat` no se han podido probar en Windows desde aquí.

## 6. Pruebas

`tests/test_tareas.py`: reglas, servidor de verdad, avisos, pasada del PC y cuadro en Chrome (PC y móvil). Casos nuevos en `test_ai.js`, `test_kifu_sync.py`, `test_kifubara_bajar.py` y `test_mejorar_analisis.py`.
