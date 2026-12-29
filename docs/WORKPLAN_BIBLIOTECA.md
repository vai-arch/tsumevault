# WORKPLAN_BIBLIOTECA — Biblioteca de libros de Go

Estado: **plan aprobado por Victor el 29-dic-2026, sin la marca «Catalogado». Entrega 1 desplegada y comprobada por Victor en los dos ordenadores ese mismo día. Entrega 2 hecha en la rama `biblioteca-app`, pendiente de desplegar.**
Base revisada: `main` en `4b5b393`.

| Entrega | Qué da | Rama |
|---|---|---|
| 1. Sincronizar | La biblioteca en el servidor y al día en el portátil y en el PC | `biblioteca-sync` |
| 2. App | Página de libros y lector | `biblioteca-app` |
| 3. Sin conexión (opcional) | Descargar en el móvil los libros que elijas | `biblioteca-offline` |

La 1 sirve sin la 2, y la 2 sin la 3.

---

## 1. Punto de partida

- Biblioteca de Calibre en `tsumevault\biblioteca`: 106 libros, todos en PDF, algo más de 1 GB. Fuera de git, que es público.
- Fichas completas: descripción, etiquetas, nota y nivel, en inglés.
- Columnas propias: nivel, leído, catalogado, serie finalizada, doble página, físico, printed, print ready.

## 2. Decisiones

**De Victor**
- Se sube la biblioteca entera, con la base de datos de Calibre.
- El servidor es el original. Se puede mantener desde el portátil y desde el PC.
- `biblioteca.bat` sube los cambios solo, al cerrar Calibre. Pregunta si se van a borrar libros o si hay conflicto.
- El lector va dentro de la app y recuerda la página entre dispositivos.
- Leer sin conexión estaría bien, pero no es esencial.

- La app enseña todos los libros. «Catalogado» servía cuando la biblioteca era un caos; ya no se usa.
- Un libro cuenta como leído si lo marcas en la app o si tiene «Leído» en Calibre. La app nunca escribe en Calibre.
- Lo borrado se guarda 30 días en una papelera del servidor.

---

## 3. Entrega 1: sincronizar

**BB1 — `biblioteca.bat`**, el nuevo modo de abrir Calibre:
1. Baja del servidor lo que haya cambiado.
2. Abre Calibre con esta biblioteca y espera a que se cierre.
3. Sube lo que hayas cambiado.

| Orden | Para qué |
|---|---|
| `biblioteca.bat` | Lo de arriba |
| `biblioteca.bat --bajar` | Solo bajar |
| `biblioteca.bat --subir` | Solo subir; por ejemplo, después de `biblioteca_cortar.bat` o `biblioteca_fichas.bat` |
| `biblioteca.bat --simular` | Enseña lo que haría, sin tocar nada |

**BB2 — Números de versión.** Cada subida aumenta la versión del servidor. Cada ordenador apunta cuál fue la última que tuvo.

| Servidor | Tu copia | Qué pasa |
|---|---|---|
| Igual | Sin cambios | Nada |
| Más nuevo | Sin cambios | Baja |
| Igual | Con cambios | Sube |
| Más nuevo | Con cambios | **Conflicto:** para y pregunta |

En un conflicto eliges cuál vale. La otra se guarda: sus libros y su catálogo no se pierden. Dos catálogos de Calibre no se pueden mezclar.

**BB3 — Solo viaja lo que cambia.** Se compara por contenido. Si corriges un título, Calibre cambia el nombre de la carpeta: el servidor la mueve, sin volver a subir el PDF.

**BB4 — Nada a medias.**
- Primero se suben los libros y al final, de golpe, el catálogo. Si se corta, la app sigue con lo anterior y la próxima vez continúa.
- Dos ordenadores no pueden subir a la vez.
- Lo borrado pasa a la papelera del servidor.
- El servidor guarda copias anteriores del catálogo.

**BB5 — `diario.bat` y `copias_bajar.bat`** bajan también la biblioteca. No tocan nada si Calibre está abierto o si hay cambios sin subir; en ese caso, lo dicen en el resumen.

**BB6 — Qué no se sube:** la papelera de Calibre, su índice de texto completo (se rehace solo) y `biblioteca_revisar`.

**BB7 — Primera vez.**
1. Mirar el espacio libre del servidor.
2. Subir desde el portátil: algo más de 1 GB, una sola vez.
3. En el PC, `biblioteca.bat --bajar` trae todo. Hace falta tener Calibre instalado.
4. En los dos, cambiar el acceso directo de Calibre para que abra `biblioteca.bat`.

**Detalles de lo entregado**
- `tools/biblioteca_sync.py` en los ordenadores y `server/books_store.py` en el servidor, por ssh. Nada que instalar en el VPS.
- El servidor guarda cada versión entera en `/opt/tsumevault/books`; lo que no cambia se comparte y no ocupa más. Las versiones sustituidas se quitan a los 30 días: esa es la papelera.
- Abrir y cerrar Calibre sin cambiar nada no cuenta como cambio (comprobado con Calibre 7.6), aunque Calibre toque su base de datos.
- En un conflicto, si gana la del servidor, lo de ese ordenador se guarda en `biblioteca_revisar\_guardado`.
- Una subida o una bajada cortada sigue por donde iba.
- Si en el servidor fuera a quedar menos de 1 GB libre, no sube y lo dice.
- `tests/test_biblioteca_sync.py`: 50 comprobaciones.
- Los `.bat` salen de git siempre con saltos de línea de Windows (`.gitattributes`): con los de Linux, `_subir_servidor.bat` no se ejecutaba bien y el programa nuevo no llegó al servidor.

## 4. Entrega 2: app

**BB8 — Servidor**, en `server/books_api.py`, como el de vídeos: aparte de los problemas, con la misma clave y sin su candado. Si falla al cargar, lo demás sigue igual.

| Ruta | Para qué |
|---|---|
| `GET /books/list` | Catálogo |
| `GET /books/cover` | Portada, en pequeño para la lista |
| `GET /books/file` | El PDF, por trozos: un libro de 55 MB se abre sin bajarlo entero |
| `POST /books/state` | Página, leído |

- Los PDF solo se sirven con tu clave. No pasan por la carpeta pública de las lecciones.
- Lo propio de la app (página, leído, fecha) va en `books.db`, aparte de Calibre. Subir la biblioteca no lo toca. Entra en la copia de seguridad diaria.
- Se apunta con el identificador interno del libro, que no cambia aunque cambies el título.

**BB9 — Página** `books.html` con `js/books.js`, con el aspecto del archivo de partidas y los vídeos. En `tsumevault.html` solo se añade un botón.
- Arriba, los libros a medias, del último leído al más antiguo. Debajo, los demás.
- Portada, título, autor, nota, nivel y avance.
- Filtros: nivel, etiqueta, serie, idioma, leído y texto.
- Al tocar un libro, su ficha: descripción, serie, año y «Read».
- Pocos textos en pantalla y explicaciones en los tooltips.

**BB10 — Lector**, con PDF.js guardado en el repositorio.
- Se abre por la página donde lo dejaste en cualquier dispositivo.
- Pasar página tocando los lados o deslizando; zoom con dos dedos; ir a una página; índice, si el PDF lo trae.
- Ajustado al ancho en el móvil. En el PC, también dos páginas a la vez.
- «Atrás» vuelve a la lista.

**BB11 — Si cambias el PDF de un libro** por otro con distinto número de páginas (como *Attack and Defense*), la página guardada puede no coincidir. Se avisa al abrirlo.

**BB12 — Service worker.** Se añaden los ficheros nuevos y se excluye `/books/`. Sin conexión se ve la última lista guardada.

**BB13 — Estado del servidor.** En ⚙: versión de la biblioteca, última subida y desde qué ordenador, número de libros y espacio.

**Detalles de lo entregado**
- **PDF.js ajustado** (`tools/pdfjs_ajustar.py`). Tal cual, al abrir un libro lee todas sus páginas, y en los escaneados eso es bajarse casi todo. Ahora *Invincible* (55 MB) se abre con menos de 1 MB. Si algún día se actualiza PDF.js, hay que volver a lanzar el ajuste; si no cuadra, no toca nada y avisa.
- La página por la que vas se apunta primero en el dispositivo y se envía después: ni salir de golpe ni un corte de conexión la pierden. Si has leído en dos sitios, vale lo más reciente.
- Un libro está «a medias» desde la segunda página. Al llegar a la última, ofrece marcarlo como leído. ↺ en la ficha olvida la página.
- Dos páginas a la vez: con la portada sola o emparejadas al revés, según cómo esté hecho el PDF.
- Las portadas se reducen en el dispositivo y se guardan ahí.
- Si un catálogo nuevo de Calibre no se puede leer, la app sigue con el anterior y lo dice.
- `js/page_ui.js`: botones, avisos y peticiones, compartidos con la página de vídeos.
- Pruebas: `test_books_api.py` (29), `test_books_page.js` (17) y `test_books_browser.py` (40, en Chrome, PC y móvil).

## 5. Entrega 3 (opcional): sin conexión

- Botón «Descargar» en cada libro, con lo que ocupa. Se puede quitar.
- El avance ya se guarda en el móvil y se sube al volver la conexión (hecho en la entrega 2).
- Se decide cuando la 2 lleve un tiempo en uso.

---

## 6. Riesgos

| Riesgo | Qué se hace |
|---|---|
| Trabajar sobre una copia vieja | Se baja antes de abrir; si aun así hay conflicto, para y no pisa nada |
| Abrir Calibre por su icono | Los cambios se suben la próxima vez con `biblioteca.bat`; por eso se cambia el acceso directo |
| Una carpeta vacía o un disco sin conectar parecen «todo borrado» | Los borrados siempre se preguntan, y van a la papelera |
| Los libros acaban en git | Ya están en `.gitignore`; una prueba comprueba que no hay PDF en el repositorio |
| Un PDF escaneado y grande va lento en el móvil | Se pintan solo la página actual y las vecinas; se prueba con *Invincible* y *The 1971 Honinbo Tournament* |
| Calibre cambia su base de datos en una versión futura | La app solo lee; si no la entiende, sigue con la última lista buena y avisa |
| Los originales de los libros cortados están solo en `biblioteca_revisar` del portátil | Conviene copiarlos al disco externo |

## 7. Pruebas

- **Sincronizar:** los cuatro casos de la tabla, renombrar, cambiar un PDF, borrar, corte a mitad y dos ordenadores a la vez, con carpetas y servidor de verdad.
- **Servidor:** con una biblioteca de prueba hecha con Calibre; clave obligatoria; PDF por trozos.
- **Página y lector:** recorrido en Chrome, en tamaño PC y móvil.
- Las baterías anteriores tienen que dar lo mismo que en `main`.

**De Victor, en producción**
- Entrega 1: cambiar una nota en el portátil, bajarla en el PC, cambiar otra allí y verla en el portátil.
- Entrega 2: empezar un libro en el PC y seguirlo en el móvil.

## 8. Orden

1. Aprobar el plan (hecho).
2. Entrega 1: desplegar, primera subida y prueba entre los dos ordenadores (hecho).
3. Entrega 2: desplegar y leer un libro de verdad.
4. Decidir si se hace la 3.
