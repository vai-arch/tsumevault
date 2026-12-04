# jp_fixtures — ficheros de prueba de los josekis

Los usan `tests/test_generate_joseki.py` (que además deja los SGF generados en
`tests/jp_test_out/` para `tests/test_joseki_problems_client.js`) y
`tests/test_joseki_lib.py`. No son tus maestros de `joseki/`: están congelados para que
los tests no cambien cuando editas los josekis. No los sustituyas por versiones nuevas.

Reconstruidos el 4-dic-2026 (los originales de octubre solo existían en el PC y se perdieron):

| Fichero | Origen |
|---|---|
| `4-4 Joseki.sgf` | Tu `joseki/4-4 Joseki.sgf` del 15-oct (git 31db265a6) + nombre «Corner Hane» en la R18 ¿y si? de blanco. Sin CA[UTF-8] a propósito (aviso del informe). |
| `3-3 Test.sgf` | Sintético: jugadas malas (BM), dudosas (DO), comentario que empieza por RIGHT, `]` escapado, rama ¿y si? tras un pase implícito. |
| `5-5 Ctx.sgf` | Sintético: piedras de contexto (AB/AW) al principio y a mitad de línea, letras L[] y LB[]. |
| `6-6 Errores.sgf` | Sintético: errores de los dos colores (castigo, tramo bueno antes del error, sin «limitar daños»). |
| `report/3-4 Joseki (Drago).sgf` | Tu `joseki/3-4 Joseki.sgf` del 19-oct (git 7530dbd78) con los errores del fichero original de Drago reintroducidos: piedra inicial con AB, familia R17 sin nombre, Q16/R18 sin nombre, nombre repetido «From 2 extend 3», tenuki IT «If Black Tenuki». |
| `report/4-4 Joseki (GoGrinari).sgf` | Tu `joseki/4-4 Joseki.sgf` del 19-oct (git 7530dbd78) sin los tres `#ok` que se añadieron después. |
