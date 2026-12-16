# Lección desde Review (16-dic-2026, rama `review-partidas-archivo`)

En «Pending today», las filas de `awesome_lessons` y `guo_juan` llevan **📖 N**, en la misma columna que los ▶ de los Runs.

- **N:** lecciones con algún clip sin Done cuyo capítulo tiene mostrar=1 y problemas visibles. En `guo_juan`, los trozos «(i/n)» son una sola lección, con el nivel del trozo visible más bajo.
- **Orden:** menor nivel (escalón de 100, como los Runs; sin dificultad al final), dentro del nivel las empezadas antes que las no empezadas, y después dificultad y nombre (`localLessonCandidates`).
- **Al pulsar:** abre `player?id=` en el primer clip sin Done, por nombre de clip y, a igual nombre, por el orden del catálogo.
- **Límite diario:** se apaga cuando se marca Done cualquier clip de esa fuente hoy (día local), desde cualquier dispositivo (`llSourceStudiedToday`). `GET /sync/player_state` devuelve `studied_recent` {id: fecha}, con los Done desde ayer (UTC).
- **Refresco:** al entrar en Review y al volver a la app. Si el catálogo o el progreso no se han podido cargar, no hay 📖.
- **Pruebas:** `tests/test_review_lesson.js`, `tests/test_server.py`.
