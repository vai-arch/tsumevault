# Puntos perdidos por jugada según el rango (Fox)

Copia de los datos que usa la columna de mi rango en Rendimiento (docs/WORKPLAN_PARTIDAS.md, 10.6), por si la fuente desaparece.

- **Fuente:** https://github.com/JJLDonley/GoRankData (commit `e0fd710`; tablas del 2026-12-15, curvas del 2026-12-10). Es el proyecto de un particular, no un estudio revisado.
- **Se actualiza:** sí, varias veces en diciembre de 2026. Esta copia no cambia sola.
- **Partidas:** Fox, 19×19, de 100 jugadas o más y con dos rangos de diferencia como mucho entre los jugadores. Los profesionales son las de Fox.
- **Análisis:** KataGo b18c384nbt a 1.000 visitas por jugada (nosotros, la misma red a 500).
- **Pérdida:** ventaja antes de la jugada menos ventaja después; las que mejoran cuentan 0.
- **Tope:** 30 puntos por jugada. No lo dicen; sale de recalcular las 108 medias de sus 14 partidas publicadas jugada a jugada (error máximo, 0,005).
- **Su «Accuracy» no es la de KaTrain** ni la de nuestra app: mide las visitas de la jugada hecha frente a las de la mejor. No se puede comparar con la nuestra, y por eso no está aquí.

## Mediana de las partidas de cada rango

| Rango | Toda la partida | Apertura (1–60) | Medio juego (61–150) | Final (151 y después) |
|---|---|---|---|---|
| 15k | 4,25 | 2,37 | 4,92 | 4,75 |
| 14k | 3,96 | 2,18 | 4,62 | 4,63 |
| 13k | 3,85 | 2,00 | 4,56 | 4,39 |
| 12k | 3,62 | 1,85 | 4,14 | 4,39 |
| 11k | 3,62 | 1,83 | 4,14 | 4,03 |
| 10k | 3,44 | 1,75 | 3,99 | 4,03 |
| 9k | 3,27 | 1,69 | 3,73 | 4,03 |
| 8k | 3,18 | 1,61 | 3,65 | 3,79 |
| 7k | 3,17 | 1,53 | 3,54 | 3,75 |
| 6k | 3,11 | 1,50 | 3,48 | 3,74 |
| 5k | 2,97 | 1,41 | 3,37 | 3,68 |
| 4k | 2,97 | 1,35 | 3,37 | 3,63 |
| 3k | 2,84 | 1,33 | 3,19 | 3,42 |
| 2k | 2,79 | 1,27 | 3,17 | 3,42 |
| 1k | 2,75 | 1,21 | 3,05 | 3,42 |
| 1d | 2,53 | 1,09 | 2,90 | 3,13 |
| 2d | 2,36 | 1,02 | 2,62 | 2,98 |
| 3d | 2,12 | 0,92 | 2,44 | 2,71 |
| 4d | 1,99 | 0,83 | 2,18 | 2,56 |
| 5d | 1,76 | 0,74 | 1,92 | 2,21 |
| 6d | 1,58 | 0,64 | 1,74 | 2,03 |
| 7d | 1,45 | 0,56 | 1,63 | 2,03 |
| 8d | 1,09 | 0,41 | 1,28 | 1,48 |
| 9d | 0,80 | 0,29 | 0,96 | 0,95 |
| Pro | 0,57 | 0,25 | 0,76 | 0,48 |
| Top pro | 0,47 | 0,20 | 0,61 | 0,43 |

## Media

La que usa la app, de 15k a 9d: mis números de Rendimiento también son medias.

| Rango | Toda la partida | Apertura (1–60) | Medio juego (61–150) | Final (151 y después) | Partidas |
|---|---|---|---|---|---|
| 15k | 4,64 | 2,49 | 5,46 | 5,49 | 687 |
| 14k | 4,44 | 2,31 | 5,10 | 5,59 | 683 |
| 13k | 4,36 | 2,18 | 5,07 | 5,43 | 734 |
| 12k | 4,07 | 2,03 | 4,61 | 5,31 | 726 |
| 11k | 4,04 | 2,00 | 4,74 | 4,91 | 796 |
| 10k | 3,87 | 1,89 | 4,40 | 5,02 | 780 |
| 9k | 3,80 | 1,83 | 4,26 | 4,88 | 802 |
| 8k | 3,66 | 1,74 | 4,18 | 4,62 | 831 |
| 7k | 3,57 | 1,67 | 4,09 | 4,51 | 845 |
| 6k | 3,53 | 1,62 | 3,97 | 4,51 | 866 |
| 5k | 3,43 | 1,52 | 3,82 | 4,58 | 871 |
| 4k | 3,44 | 1,48 | 3,94 | 4,43 | 879 |
| 3k | 3,23 | 1,49 | 3,71 | 4,06 | 894 |
| 2k | 3,20 | 1,41 | 3,62 | 4,14 | 909 |
| 1k | 3,13 | 1,31 | 3,42 | 4,26 | 897 |
| 1d | 2,86 | 1,20 | 3,34 | 3,69 | 895 |
| 2d | 2,71 | 1,14 | 3,00 | 3,69 | 916 |
| 3d | 2,41 | 1,01 | 2,85 | 3,11 | 934 |
| 4d | 2,23 | 0,92 | 2,55 | 3,01 | 928 |
| 5d | 1,98 | 0,82 | 2,26 | 2,69 | 929 |
| 6d | 1,79 | 0,73 | 2,00 | 2,55 | 936 |
| 7d | 1,69 | 0,63 | 1,87 | 2,55 | 911 |
| 8d | 1,31 | 0,48 | 1,50 | 2,00 | 901 |
| 9d | 0,98 | 0,36 | 1,15 | 1,44 | 2038 |
| Pro | 0,67 | 0,30 | 0,87 | 0,75 | 2377 |
| Top pro | 0,55 | 0,23 | 0,69 | 0,65 | 1900 |
