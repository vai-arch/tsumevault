#!/usr/bin/env python3
"""Pruebas de tools/biblioteca_cortar.py con PDF inventados.   python tests/test_biblioteca_cortar.py"""
import contextlib
import hashlib
import io
import sqlite3
import sys
import tempfile
from pathlib import Path

import numpy as np
import pypdfium2 as pdfium
from PIL import Image, ImageDraw
from pypdf import PdfReader, PdfWriter

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import biblioteca_cortar as B  # noqa: E402

ok = mal = 0


def prueba(nombre, cond):
    global ok, mal
    ok, mal = ok + bool(cond), mal + (not cond)
    print(("PASS " if cond else "FAIL ") + nombre)


def texto(d, x0, y0, x1, y1):
    for y in range(y0, y1 - 12, 24):
        for x in range(x0, x1 - 14, 20):
            d.rectangle((x, y, x + 14, y + 12), fill=0)


def doble(lomo=0.5, izq=True, der=True, marco=False):
    im = Image.new("L", (1400, 1000), 255)
    d = ImageDraw.Draw(im)
    x = int(1400 * lomo)
    if izq:
        texto(d, x - 540, 120, x - 60, 860)
    if der:
        texto(d, x + 60, 160, x + 540, 900)       # la derecha, 40 px mas abajo
    if marco:
        d.rectangle((0, 0, 1400, 25), fill=0)
        d.rectangle((x - 8, 0, x + 8, 1000), fill=0)
    return im


def pdf(ruta, imagenes, giro=0, indice=False):
    imagenes = [i.rotate(giro, expand=True) for i in imagenes]    # al girar la pagina se ve derecha
    imagenes[0].save(ruta, save_all=True, append_images=imagenes[1:], resolution=100)
    if giro or indice:
        w = PdfWriter(clone_from=str(ruta))
        for p in w.pages:
            p.rotate(giro)
        if indice:
            w.add_outline_item("Uno", 0)
            w.add_outline_item("Cinco", 4)
        w.write(str(ruta))


def cortar(ruta, corr=None, derecha=False):
    sal = ruta.with_name("sal.pdf")
    with contextlib.redirect_stdout(io.StringIO()):
        datos, comun = B.analizar(ruta, corr or {})
        n = B.crear_pdf(ruta, datos, sal, derecha)
    return datos, comun, n, sal


def ver(ruta, i):
    doc = pdfium.PdfDocument(ruta.read_bytes())
    return np.asarray(doc[i].render(scale=1).to_pil().convert("L")).copy()


tmp = Path(tempfile.mkdtemp())

for giro in (0, 90, 180, 270):
    f = tmp / f"g{giro}.pdf"
    pdf(f, [doble() for _ in range(4)], giro)
    antes = hashlib.md5(f.read_bytes()).hexdigest()
    datos, comun, n, sal = cortar(f)
    prueba(f"giro {giro}: 4 dobles dan 8 paginas", n == 8 and len(PdfReader(str(sal)).pages) == 8)
    a = ver(sal, 0)
    prueba(f"giro {giro}: pagina vertical", a.shape[0] > a.shape[1] * 1.3)
    ys, xs = np.nonzero(a < 100)
    aire = tuple(int(v) for v in (ys.min(), xs.min(), a.shape[0] - ys.max(), a.shape[1] - xs.max()))
    prueba(f"giro {giro}: todo el texto y poco borde {aire}", min(aire) >= 3 and max(aire) <= 20)
    prueba(f"giro {giro}: el original no cambia", hashlib.md5(f.read_bytes()).hexdigest() == antes)

f = tmp / "lomo.pdf"
pdf(f, [doble(0.56, marco=True) for _ in range(4)])
datos, comun, n, sal = cortar(f)
prueba("lomo descentrado y con sombra negra", all(abs(d["lomo"] - 0.56) < 0.04 for d in datos) and n == 8)
prueba("el marco negro de arriba se queda fuera", all(t[1][1] > 0.03 for d in datos for t in d["trozos"]))

f = tmp / "mixto.pdf"
simple = Image.new("L", (700, 1000), 255)
texto(ImageDraw.Draw(simple), 100, 100, 600, 900)
pdf(f, [simple, doble(izq=False), doble(), doble(), doble()], indice=True)
datos, comun, n, sal = cortar(f)
prueba("sencilla entera, mitad vacia fuera", n == 1 + 1 + 2 * 3)
prueba("la sencilla entre dobles se marca como dudosa", datos[0]["dudas"] and not datos[2]["dudas"])
r = PdfReader(str(sal))
prueba("el indice apunta a las paginas nuevas",
       [(o.title, r.get_destination_page_number(o)) for o in r.outline] == [("Uno", 0), ("Cinco", 6)])

fc = tmp / "c.txt"
fc.write_text(B.AYUDA, encoding="utf-8")
prueba("el fichero de ayuda no corrige nada", B.leer_correcciones(fc) == ({}, False))
fc.write_text("1 quitar\n2i poner  # nota\n3 sencilla\n4 lomo 45,5\n5d quitar\ntodas derecha\n", encoding="utf-8")
corr, derecha = B.leer_correcciones(fc)
datos, comun, n, sal = cortar(f, corr, derecha)
prueba("correcciones: cuantas paginas", derecha and n == 0 + 2 + 1 + 2 + 1)
prueba("correcciones: lomo a mano", abs(datos[3]["lomo"] - 0.455) < 1e-9)
r = PdfReader(str(cortar(tmp / "mixto.pdf", {3: {"quitar": True}})[3]))
prueba("el indice sigue bien al quitar paginas",
       [r.get_destination_page_number(o) for o in r.outline] == [0, 4])
fc.write_text("3 lomo\n", encoding="utf-8")
try:
    B.leer_correcciones(fc)
    prueba("una correccion mal escrita se rechaza", False)
except SystemExit:
    prueba("una correccion mal escrita se rechaza", True)

# de derecha a izquierda: las mitades se distinguen por la altura del texto
f = tmp / "orden.pdf"
im = Image.new("L", (1400, 1000), 255)
texto(ImageDraw.Draw(im), 160, 120, 640, 860)
texto(ImageDraw.Draw(im), 760, 120, 1240, 300)
pdf(f, [im] * 4)
negro = lambda p: int((ver(p, 0) < 100).sum())  # noqa: E731
normal = negro(cortar(f)[3])
prueba("de derecha a izquierda: primero la derecha", normal > 2 * negro(cortar(f, derecha=True)[3]))

f = tmp / "g0.pdf"
B.BIBLIOTECA = tmp / "bib"
(B.BIBLIOTECA / "Autor/Libro (7)").mkdir(parents=True)
(B.BIBLIOTECA / "Autor/Libro (7)/Libro - Autor.pdf").write_bytes(f.read_bytes())
con = sqlite3.connect(B.BIBLIOTECA / "metadata.db")
con.executescript("CREATE TABLE books(id INTEGER, title, path); CREATE TABLE data(book INTEGER, format, name);"
                  "INSERT INTO books VALUES(7,'Libro','Autor/Libro (7)'); INSERT INTO data VALUES(7,'PDF','Libro - Autor');")
con.close()
prueba("busca el libro por su numero de Calibre", B.buscar_libro("7")[0].is_file() and B.buscar_libro("7")[1] == "Libro (7)")
try:
    B.buscar_libro("8")
    prueba("un numero que no existe avisa", False)
except SystemExit:
    prueba("un numero que no existe avisa", True)

# El programa entero: guarda el original y, si se repite, parte de el y no del ya cortado
B.SALIDA = tmp / "revisar"


def lanzar(*args):
    sys.argv = ["x", *args, "--no-abrir"]
    s = io.StringIO()
    with contextlib.redirect_stdout(s):
        B.main()
    return s.getvalue()


en_calibre = B.BIBLIOTECA / "Autor/Libro (7)/Libro - Autor.pdf"
original = en_calibre.read_bytes()
lanzar("7")
prueba("sin --aplicar no se crea ni se guarda ningun PDF", not list(B.SALIDA.rglob("*.pdf")))
lanzar("7", "--aplicar")
guardado = B.SALIDA / "Libro (7)/original/Libro - Autor.pdf"
nuevo = B.SALIDA / "Libro (7)/Libro - Autor.pdf"
prueba("guarda el original identico y no toca Calibre", guardado.read_bytes() == original == en_calibre.read_bytes())
prueba("crea el cortado", len(PdfReader(str(nuevo)).pages) == 8)
en_calibre.write_bytes(nuevo.read_bytes())                    # se arrastra el nuevo a Calibre
con = sqlite3.connect(B.BIBLIOTECA / "metadata.db")
con.execute("UPDATE books SET title = 'Otro titulo'")         # y se le cambia el titulo
con.commit()
con.close()
sale = lanzar("7", "--aplicar")
prueba("al repetir parte del original, no del cortado", "Uso el original" in sale and "4 paginas -> 8" in sale)
prueba("el original guardado no se pisa", guardado.read_bytes() == original and len(list(B.SALIDA.iterdir())) == 1)

print(f"\n{ok} PASS, {mal} FAIL")
sys.exit(bool(mal))
