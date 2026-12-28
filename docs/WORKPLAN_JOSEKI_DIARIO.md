# WORKPLAN_JOSEKI_DIARIO — Josekis del día en Review

Estado: **desplegado el 28-dic-2026 (rama `joseki-fotos`); el aviso de tenuki, en la rama `joseki-tenuki-icono`. Pendiente de que Victor lo dé por bueno.**

## 1. Para qué

El modo «foto final» de la pestaña Joseki es útil, pero no se usa porque no se recuerda. Review se mira todos los días: unos pocos josekis salen ahí.

## 2. Cómo se usa

- Fila `joseki 🖼` en los pendientes de Review, entre `focus` y `counting`. La fila `joseki` a secas es la de los problemas del SM-2. No suma en «All».
- Sale la foto final de una rama limpia y se reproduce en la esquina opuesta, **con los dos colores**. Al completarla, ▶ pasa a la siguiente; tras la última, vuelve a Review.
- **3 al día**, configurable en ⚙ («Josekis al día», compartido entre dispositivos; con 0 no sale la fila). Un cambio cuenta desde ese día. Lo que no se hace **se acumula**.
- Con las de hoy hechas, tocar «✓ done» da josekis de más: cuentan para saber cuál toca, pero no adelantan los de mañana.
- **Es fallo**: una piedra que no está en la rama, una antes de tiempo («esa va más tarde») o pedir pista. Se sigue jugando hasta completarla. «Repetir» no borra el fallo.
- Salir con ✕ no guarda nada; la misma rama espera. Si solo se cambia de pestaña, sigue por donde iba.

## 3. Cuál toca

Se **alternan** una fallada (la que más lleva esperando) y una por turno: primero las que no han salido nunca, luego la que más lleva sin salir. Una fallada deja de serlo al completarla sin fallos. Las de hoy no se repiten mientras quede otra. Sin SM-2.

La rama se identifica por su secuencia de jugadas: cambiar comentarios no la afecta; alargarla en el SGF la convierte en una nueva.

## 4. Orientación

- La foto sale en una de las 8 orientaciones, al azar.
- **Valen los dos lados** de la diagonal: mientras la posición es simétrica, la jugada que rompe la simetría fija el lado del resto. Sin indicador. También en la práctica de la pestaña Joseki.
- La barra de la práctica avisa con ⤳● o ⤳○ si en la rama hay tenuki y de quién, sin decir cuándo.
- Si una piedra de contexto rompe antes la simetría, esa ya marca el lado (hoy, una rama de 4-4).

## 5. Piezas

- App: `js/joseki_daily.js` (qué toca, registro, fila y sesión). La práctica es la de siempre (`jsPr…` en `tsumevault.html`), con `from = 'review'`.
- Servidor: tabla `joseki_log` (esquema v15) y `/sync/joseki_log/pull` y `/push`. Solo se añade: `try` (rama y si fue limpia) y `perday` (cambio del número al día).
- De paso: al girar el móvil con una práctica abierta se repintaba el visor en su lugar. Arreglado.

## 6. Pruebas

`python tests/extract_joseki.py && node tests/test_joseki_daily.js` (orden, acumulado y los dos lados con los josekis del repo) y `python tests/test_joseki_daily.py` (servidor de verdad y Chrome, móvil y PC).
