#!/usr/bin/env python3
"""Prepara para el movil los PDF de la biblioteca de Calibre: separa las paginas
dobles y quita los bordes. No toca las imagenes (solo mueve el marco de cada
pagina, sin perder calidad) ni la base de datos de Calibre.

    biblioteca_cortar.bat 94             analiza el libro 94 de Calibre y abre la vista previa
    biblioteca_cortar.bat 94 --aplicar   guarda el original, crea el PDF cortado y lo pone en Calibre
    biblioteca_cortar.bat 94 --deshacer  devuelve a Calibre el original
    biblioteca_cortar.bat --todos        analiza todos los que parecen de pagina doble
    biblioteca_cortar.bat C:\\ruta\\libro.pdf

Todo se escribe en biblioteca_revisar\\<libro>\\. Las correcciones a mano van en
correcciones.txt, en esa misma carpeta (las instrucciones estan dentro).
El original queda en la subcarpeta original\\: si ya esta ahi, se parte siempre de
el, porque en Calibre puede estar ya el PDF cortado.
"""
import argparse
import filecmp
import hashlib
import html
import io
import json
import os
import re
import shutil
import sqlite3
import sys
from pathlib import Path
from urllib.parse import quote

import numpy as np
import pypdfium2 as pdfium
from PIL import Image, ImageDraw
from pypdf import PdfReader, PdfWriter
from pypdf.generic import NameObject, RectangleObject
from scipy import ndimage

RAIZ = Path(__file__).resolve().parent.parent
BIBLIOTECA = RAIZ / "biblioteca"
SALIDA = RAIZ / "biblioteca_revisar"

ALTO = 900             # pixeles de alto con los que se analiza cada pagina
DOBLE = 1.12           # ancho/alto a partir del cual una pagina es doble
CENTRO = (0.38, 0.62)  # franja en la que puede estar el lomo
MARGEN = 0.012         # aire que se deja alrededor del contenido (parte del alto)

AYUDA = """\
# Correcciones a mano: una por linea, con el numero de pagina del PDF original.
# Quita la almohadilla para usarlas y vuelve a lanzar biblioteca_cortar.bat.
#
#   12 sencilla        no separar esta pagina
#   12 doble           separarla aunque no lo parezca
#   12 lomo 53         cortar al 53 % del ancho
#   12 entera          dejarla tal cual, sin separar ni recortar
#   12 quitar          no incluirla
#   12i quitar         quitar solo la mitad izquierda (12d, la derecha)
#   12i poner          incluir una mitad que se ha dado por vacia
#   todas derecha      el libro se lee de derecha a izquierda
#   todas sencilla     el libro es apaisado, no de pagina doble: solo quitar bordes
"""


# ---------------------------------------------------------------- analisis

def pintar(pagina):
    """La pagina tal como se ve (ya girada), en gris."""
    _, alto = pagina.get_size()
    return pagina.render(scale=ALTO / alto).to_pil().convert("L")


def tinta(gris):
    """Lo que parece contenido: sin sombras del escaner, lomo, espiral ni motas.

    Devuelve (contenido, el mismo sin las manchas pequenas, si es una portada oscura)."""
    a = np.asarray(gris)
    h, w = a.shape
    oscuro = a < np.percentile(a, 80) - 60
    nada = np.zeros_like(oscuro)
    piezas, n = ndimage.label(oscuro, np.ones((3, 3)))
    if not n:
        return nada, nada, False
    # 1. Fuera lo que esta pegado al canto (marco negro) y las rayas largas del lomo.
    cuenta = np.bincount(piezas.ravel())
    malas = cuenta < 8                                       # punteado de fotocopia
    pegado = 0
    for i, (sy, sx) in enumerate(ndimage.find_objects(piezas), 1):
        bh, bw = sy.stop - sy.start, sx.stop - sx.start
        if sx.start <= 3 or sy.start <= 3 or sx.stop >= w - 3 or sy.stop >= h - 3:
            malas[i] = True
            pegado += cuenta[i]
        elif bh > 0.2 * h and bw < 0.045 * w:
            malas[i] = True
    if pegado > 0.15 * h * w:
        return oscuro, oscuro, True
    limpio = oscuro & ~malas[piezas]
    # 2. Fuera la espiral: una tira estrecha junto al canto que recorre la pagina.
    for espejo in (False, True):
        v = limpio[:, ::-1] if espejo else limpio
        cols = np.flatnonzero(ndimage.binary_closing(np.pad(v.sum(0) > 2, 8), np.ones(int(0.006 * w) | 1))[8:-8])
        for tira in np.split(cols, np.flatnonzero(np.diff(cols) > 1) + 1):
            if not len(tira) or tira[-1] >= 0.08 * w or len(tira) >= 0.045 * w:
                break
            filas = np.flatnonzero(v[:, tira[0]:tira[-1] + 1].any(1))
            if filas[-1] - filas[0] > 0.5 * h:
                v[:, :tira[-1] + 1] = False
    # 3. Fuera las motas. Las letras se unen en bloques para juzgarlos enteros.
    bloques, _ = ndimage.label(ndimage.binary_dilation(limpio, np.ones((5, 11))))
    peso = np.bincount(bloques.ravel(), weights=limpio.ravel())
    return limpio & (peso >= 14)[bloques], limpio & (peso >= 45)[bloques], False


def lomo_del_libro(perfiles):
    """Donde cae el lomo en el conjunto del libro (0-1): la franja central con menos texto."""
    if not perfiles:
        return 0.5
    media = ndimage.uniform_filter1d(np.mean(perfiles, axis=0), 9)
    m = len(media)
    i0, i1 = int(CENTRO[0] * m), int(CENTRO[1] * m)
    zona = media[i0:i1]
    cerca = np.flatnonzero(zona <= zona.min() + 0.04 * max(media.max(), 1e-6))
    # el hueco que contiene el minimo, no huecos sueltos
    j = int(zona.argmin())
    a = b = j
    quedan = set(cerca.tolist())
    while a - 1 in quedan:
        a -= 1
    while b + 1 in quedan:
        b += 1
    return (i0 + (a + b) / 2) / m


def lomo_de_pagina(col, comun):
    """Lomo de una pagina, cerca del comun: donde menos texto hay, sin pegarse a el.

    Devuelve (posicion, si corta algo)."""
    w = len(col)
    c = comun * w
    r = 0.055 * w
    x = np.arange(max(0, int(c - r)), min(w, int(c + r) + 1))
    suave = ndimage.uniform_filter1d(col, int(0.014 * w) | 1)
    k = int(x[(suave[x] + 0.004 * np.abs(x - c) / r).argmin()])
    return k / w, bool(col[max(0, k - 1):k + 2].max() > 0.006)


def caja(m, x0, x1):
    """Limites del contenido entre dos columnas, en pixeles, o None si no hay nada."""
    z = m[:, x0:x1]
    if z.sum() < 60:
        return None
    ys, xs = np.flatnonzero(z.any(1)), np.flatnonzero(z.any(0))
    return [x0 + xs[0], ys[0], x0 + xs[-1] + 1, ys[-1] + 1]


def leer_correcciones(ruta):
    corr, derecha = {}, False
    if ruta.exists():
        for linea in ruta.read_text(encoding="utf-8-sig").splitlines():
            linea = linea.split("#")[0].strip().lower()
            if not linea:
                continue
            if re.fullmatch(r"todas\s+derecha", linea):
                derecha = True
                continue
            if re.fullmatch(r"todas\s+sencilla", linea):
                corr[0] = {"sencilla": True}                 # 0: las que no digan otra cosa
                continue
            m = re.fullmatch(r"(\d+)([id]?)\s+(sencilla|doble|entera|quitar|poner|lomo)(?:\s+(\d+(?:[.,]\d+)?)\s*%?)?", linea)
            if (not m or (m[3] == "lomo") != bool(m[4]) or (m[2] and m[3] not in ("quitar", "poner"))
                    or (m[3] == "poner" and not m[2])):
                sys.exit(f"No entiendo esta correccion: «{linea}»")
            valor = float(m[4].replace(",", ".")) / 100 if m[4] else True
            if m[3] == "lomo" and not 0.05 < valor < 0.95:
                sys.exit(f"El lomo tiene que estar entre 5 y 95: «{linea}»")
            corr.setdefault(int(m[1]), {})[m[3] + m[2]] = valor
    return corr, derecha


def analizar(ruta, corr):
    """Lista de paginas: {n, trozos: [(lado, caja 0-1)], vacios, lomo, dudas}."""
    pdf = pdfium.PdfDocument(Path(ruta).read_bytes())
    total = len(pdf)
    fuera = [n for n in corr if not 0 <= n <= total]
    if fuera:
        sys.exit(f"Las correcciones hablan de paginas que no existen: {fuera}")
    datos, perfiles = [], []
    for i in range(total):
        gris = pintar(pdf[i])
        m, m2, portada = tinta(gris)
        c = corr.get(i + 1, corr.get(0, {}))
        w, h = gris.size
        doble = w / h > DOBLE
        if "doble" in c or "lomo" in c:
            doble = True
        if "sencilla" in c or "entera" in c:
            doble = False
        # para buscar el lomo, solo trazos con cuerpo: el punteado de las fotocopias no cuenta
        col = (m & (ndimage.uniform_filter(m.astype(np.float32), 3) > 0.4)).mean(0)
        if doble and m.any() and not portada:
            perfiles.append(np.interp(np.linspace(0, w - 1, 1000), np.arange(w), col > 0))
        datos.append({"n": i + 1, "m": m, "m2": m2, "portada": portada, "w": w, "h": h, "doble": doble, "col": col, "c": c, "dudas": []})
        if (i + 1) % 25 == 0 or i + 1 == total:
            print(f"  analizadas {i + 1} de {total}", flush=True)
    comun = lomo_del_libro(perfiles)
    sencillas = sum(not d["doble"] for d in datos)

    grupos = {}
    for d in datos:
        w, h, m, m2 = d["w"], d["h"], d["m"], d["m2"]
        d["partes"] = []
        if not d["doble"]:
            d["lomo"] = None
            partes = [("", 0, w)]
            if 0 < sencillas < len(datos) / 2 and not d["c"]:
                d["dudas"].append("no parece doble y las demas si")
        else:
            if "lomo" in d["c"]:
                d["lomo"] = d["c"]["lomo"]
            else:
                d["lomo"], corta = lomo_de_pagina(d["col"], comun)
                if d["portada"]:
                    d["lomo"] = comun
                    d["dudas"].append("pagina oscura: comprueba el corte")
                elif corta:
                    d["dudas"].append("el corte pasa por encima de algo")
            x = round(d["lomo"] * w)
            partes = [("i", 0, x), ("d", x, w)]
        for lado, a, b in partes:
            k = caja(m, a, b)
            k2 = caja(m2, a, b)
            d["partes"].append([lado, a, b, k, k2])
            if k2 and not d["portada"]:
                # medidas en partes del alto, desde el lomo: asi valen para todo el libro
                ref = b if lado == "i" else a
                grupos.setdefault(lado, []).append([(k2[0] - ref) / h, k2[1] / h, (k2[2] - ref) / h, k2[3] / h])

    comunes = {}
    for lado, v in grupos.items():
        v = np.array(v)
        comunes[lado] = [np.percentile(v[:, 0], 25), np.percentile(v[:, 1], 25),
                         np.percentile(v[:, 2], 75), np.percentile(v[:, 3], 75)]

    for d in datos:
        w, h, c = d["w"], d["h"], d["c"]
        d["trozos"], d["vacios"] = [], []
        for lado, a, b, k, k2 in d.pop("partes"):
            entera = [a / w, 0.0, b / w, 1.0]
            if "quitar" in c or "quitar" + lado in c and lado:
                d["vacios"].append((lado, entera, "quitada"))
                continue
            if k is None and "poner" + lado not in c and "entera" not in c and lado:
                d["vacios"].append((lado, entera, "vacia"))
                continue
            if "entera" in c or k is None or d["portada"] or lado not in comunes:
                d["trozos"].append((lado, entera))
                continue
            ref = b if lado == "i" else a
            z = comunes[lado]
            g = MARGEN * h
            k = k2 or [w, h, 0, 0]
            # la caja comun del libro, ampliada si esta pagina tiene algo fuera
            x0 = min(ref + z[0] * h, k[0]) - g
            y0 = min(z[1] * h, k[1]) - g
            x1 = max(ref + z[2] * h, k[2]) + g
            y1 = max(z[3] * h, k[3]) + g
            x0, x1, y0, y1 = max(a, x0), min(b, x1), max(0, y0), min(h, y1)
            d["trozos"].append((lado, [x0 / w, y0 / h, x1 / w, y1 / h]))
        del d["m"], d["m2"], d["col"]
    return datos, comun


# ---------------------------------------------------------------- vista previa

def vista_previa(ruta, datos, carpeta, titulo, derecha):
    dest = carpeta / "vista"
    dest.mkdir(parents=True, exist_ok=True)
    for viejo in dest.glob("*.jpg"):
        viejo.unlink()
    pdf = pdfium.PdfDocument(Path(ruta).read_bytes())
    fichas = []
    for d in datos:
        pag = pdf[d["n"] - 1]
        _, alto = pag.get_size()
        im = pag.render(scale=520 / alto).to_pil().convert("RGB")
        w, h = im.size
        velo = Image.new("RGB", im.size, (120, 120, 120))
        mascara = Image.new("L", im.size, 120)
        dm = ImageDraw.Draw(mascara)
        for _, b in d["trozos"]:
            dm.rectangle((b[0] * w, b[1] * h, b[2] * w, b[3] * h), fill=0)
        im = Image.composite(velo, im, mascara)
        dr = ImageDraw.Draw(im)
        for _, b in d["trozos"]:
            dr.rectangle((b[0] * w, b[1] * h, b[2] * w - 1, b[3] * h - 1), outline=(0, 150, 60), width=2)
        for _, b, _ in d["vacios"]:
            dr.line((b[0] * w, 0, b[2] * w, h), fill=(200, 0, 0), width=2)
        if d["lomo"] is not None:
            dr.line((d["lomo"] * w, 0, d["lomo"] * w, h), fill=(220, 0, 0), width=2)
        nombre = f"{d['n']:04d}.jpg"
        im.save(dest / nombre, quality=72)
        notas = list(d["dudas"]) + [f"mitad {'izquierda' if l == 'i' else 'derecha'} {q}" if l else q
                                   for l, _, q in d["vacios"]]
        lomo = f" · lomo {d['lomo'] * 100:.1f}" if d["lomo"] is not None else ""
        fichas.append((bool(d["dudas"]),
                       f"<figure class='{'duda' if d['dudas'] else ''}'><img loading=lazy src='vista/{nombre}'>"
                       f"<figcaption><b>{d['n']}</b>{lomo}<br>{html.escape('; '.join(notas))}</figcaption></figure>"))
    dudosas = [f for x, f in fichas if x]
    salen = sum(len(d["trozos"]) for d in datos)
    orden = " Se lee de derecha a izquierda." if derecha else ""
    cuerpo = (f"<h1>{html.escape(titulo)}</h1><p>{len(datos)} páginas del PDF &rarr; {salen} páginas. "
              f"Dudosas: {len(dudosas)}.{orden}<br>Verde: lo que queda. Rojo: el corte, o una mitad que no se incluye. "
              "Para corregir, edita <code>correcciones.txt</code>.</p>")
    if dudosas:
        cuerpo += "<h2>Dudosas</h2><main>" + "".join(dudosas) + "</main>"
    cuerpo += "<h2>Todas</h2><main>" + "".join(f for _, f in fichas) + "</main>"
    pagina = ("<!doctype html><meta charset=utf-8><meta name=viewport content='width=device-width'>"
              f"<title>{html.escape(titulo)}</title><style>body{{font:15px system-ui;margin:16px;background:#eee;color:#222}}"
              "main{display:grid;grid-template-columns:repeat(auto-fill,minmax(330px,1fr));gap:12px}"
              "figure{margin:0;background:#fff;padding:6px}figure.duda{outline:3px solid #e90}"
              "img{width:100%}figcaption{min-height:2.6em}</style>" + cuerpo)
    (carpeta / "vista.html").write_text(pagina, encoding="utf-8")
    pisan = sum("el corte pasa por encima de algo" in d["dudas"] for d in datos)
    return salen, len(dudosas), pisan > 0.25 * len(datos)


# ---------------------------------------------------------------- PDF nuevo

def a_pdf(b, marco, giro):
    """Caja vista en pantalla (0-1, y hacia abajo) -> coordenadas del PDF."""
    x0, y0, x1, y1 = b
    if giro == 90:
        x0, y0, x1, y1 = y0, 1 - x1, y1, 1 - x0
    elif giro == 180:
        x0, y0, x1, y1 = 1 - x1, 1 - y1, 1 - x0, 1 - y0
    elif giro == 270:
        x0, y0, x1, y1 = 1 - y1, x0, 1 - y0, x1
    izq, aba, der, arr = marco
    an, al = der - izq, arr - aba
    return RectangleObject([izq + x0 * an, arr - y1 * al, izq + x1 * an, arr - y0 * al])


def marco_visible(p):
    m, c = p.mediabox, p.cropbox
    return (max(float(m.left), float(c.left)), max(float(m.bottom), float(c.bottom)),
            min(float(m.right), float(c.right)), min(float(m.top), float(c.top)))


def crear_pdf(ruta, datos, destino, derecha):
    lector = PdfReader(io.BytesIO(Path(ruta).read_bytes()))
    sal = PdfWriter()
    primera, puestas = {}, 0
    for d in datos:
        p = lector.pages[d["n"] - 1]
        marco, giro = marco_visible(p), p.rotation % 360
        primera[d["n"] - 1] = puestas
        trozos = d["trozos"][::-1] if derecha else d["trozos"]
        for _, b in trozos:
            q = sal.add_page(p)
            r = a_pdf(b, marco, giro)
            for nombre in ("/MediaBox", "/CropBox"):
                q[NameObject(nombre)] = RectangleObject(r)
            for nombre in ("/TrimBox", "/BleedBox", "/ArtBox"):
                if nombre in q:
                    del q[nombre]
            puestas += 1
    if not puestas:
        sys.exit("No queda ninguna pagina: no se crea el PDF.")
    copiar_indice(lector, sal, primera, puestas)
    if lector.metadata:
        sal.add_metadata({k: v for k, v in lector.metadata.items() if isinstance(v, str)})
    tmp = destino.with_suffix(".tmp")
    with open(tmp, "wb") as f:
        sal.write(f)
    if len(PdfReader(str(tmp)).pages) != puestas:
        sys.exit("El PDF nuevo no se ha escrito bien.")
    os.replace(tmp, destino)
    return puestas


def copiar_indice(lector, sal, primera, total):
    def copiar(items, padre):
        ultimo = padre
        for it in items:
            if isinstance(it, list):
                copiar(it, ultimo)
                continue
            n = lector.get_destination_page_number(it)
            if n is None or n < 0:
                continue
            ultimo = sal.add_outline_item(str(it.title), min(primera[n], total - 1), parent=padre)
    try:
        copiar(lector.outline, None)
    except Exception as e:                      # un indice roto no debe impedir el corte
        print(f"  Aviso: no se ha podido copiar el indice ({e}).")


# ---------------------------------------------------------------- programa

def buscar_libro(que):
    """Numero de Calibre o ruta -> (pdf, titulo)."""
    if not que.isdigit():
        p = Path(que)
        if not p.is_file():
            sys.exit(f"No existe el archivo: {p}")
        return p, p.stem
    bd = BIBLIOTECA / "metadata.db"
    if not bd.is_file():
        sys.exit(f"No encuentro la biblioteca de Calibre: {bd}")
    con = sqlite3.connect(bd.as_uri() + "?mode=ro", uri=True)
    try:
        fila = con.execute("SELECT b.path, d.name, b.title FROM books b JOIN data d ON d.book = b.id "
                           "WHERE b.id = ? AND d.format = 'PDF'", (int(que),)).fetchone()
    finally:
        con.close()
    if not fila:
        sys.exit(f"El libro {que} no esta en Calibre o no tiene PDF.")
    p = BIBLIOTECA / fila[0] / (fila[1] + ".pdf")
    if not p.is_file():
        sys.exit(f"Calibre lo tiene apuntado, pero falta el archivo: {p}")
    return p, f"{fila[2]} ({que})"


def carpeta_de(que, titulo):
    """La carpeta del libro; por su numero, aunque se le haya cambiado el titulo en Calibre."""
    if que.isdigit():
        hechas = sorted(p for p in SALIDA.glob(f"* ({que})") if p.is_dir())
        if hechas:
            return hechas[0]
        titulo = titulo.rsplit(" (", 1)[0][:80] + f" ({que})"
    return SALIDA / re.sub(r"[^\w .()-]", "_", titulo).strip(" .")


def original_guardado(carpeta):
    pdfs = sorted((carpeta / "original").glob("*.pdf"))
    if len(pdfs) > 1:
        sys.exit(f"Hay mas de un PDF en {carpeta / 'original'}: deja solo el original.")
    return pdfs[0] if pdfs else None


def guardar_original(ruta, carpeta):
    destino = carpeta / "original" / ruta.name
    destino.parent.mkdir(exist_ok=True)
    tmp = destino.with_suffix(".tmp")
    shutil.copy2(ruta, tmp)
    if tmp.read_bytes() != ruta.read_bytes():
        sys.exit("El original no se ha copiado bien: no sigo.")
    os.replace(tmp, destino)
    return destino


def poner_en_calibre(origen, destino):
    """Cambia de una vez el PDF que tiene Calibre: mismo sitio y mismo nombre, sin tocar su base de datos."""
    tmp = destino.with_suffix(".tmp")
    shutil.copyfile(origen, tmp)
    try:
        if not filecmp.cmp(origen, tmp, shallow=False):
            sys.exit("La copia a Calibre no ha salido bien: no se cambia nada.")
        os.replace(tmp, destino)
    except PermissionError:
        sys.exit(f"No puedo cambiar el PDF de Calibre. ¿Lo tienes abierto? Cierralo y repite: {destino}")
    finally:
        tmp.unlink(missing_ok=True)


def igual(a, b):
    return a.is_file() and b.is_file() and filecmp.cmp(a, b, shallow=False)


def preparar(que):
    en_calibre, titulo = buscar_libro(que)
    carpeta = carpeta_de(que, titulo)
    carpeta.mkdir(parents=True, exist_ok=True)
    f_corr = carpeta / "correcciones.txt"
    if not f_corr.exists():
        f_corr.write_text(AYUDA, encoding="utf-8")
    return en_calibre, titulo, carpeta, original_guardado(carpeta)


def firma(ruta, carpeta):
    """Cambia si cambian el PDF, las correcciones o este programa."""
    h = hashlib.md5()
    for f in (ruta, carpeta / "correcciones.txt", Path(__file__)):
        h.update(hashlib.md5(f.read_bytes()).digest())
    return h.hexdigest()


def cortar(que, aplicar):
    """Analiza un libro y, si se pide, crea el PDF cortado. Devuelve el resumen."""
    en_calibre, titulo, carpeta, guardado = preparar(que)
    print(titulo)
    ruta = guardado or en_calibre
    if guardado:
        print(f"  Uso el original guardado: {guardado}")
    if aplicar and guardado and que.isdigit():
        conocidos = [guardado, *carpeta.glob("*.pdf")]
        if not any(igual(en_calibre, p) for p in conocidos):
            sys.exit("El PDF de Calibre no es ni el original guardado ni el cortado: no lo sustituyo.")
    corr, derecha = leer_correcciones(carpeta / "correcciones.txt")
    marca = firma(ruta, carpeta)
    datos, comun = analizar(ruta, corr)
    salen, dudosas, raro = vista_previa(ruta, datos, carpeta, titulo, derecha)
    print(f"  {len(datos)} paginas -> {salen}. Dudosas: {dudosas}. Lomo del libro: {comun * 100:.1f} %")
    if raro:
        print("  OJO: el corte pisa texto en muchas paginas. ¿Seguro que es de pagina doble?")
    resumen = {"firma": marca, "raro": raro, "paginas": len(datos), "salen": salen, "dudosas": dudosas}
    (carpeta / "resumen.json").write_text(json.dumps(resumen), encoding="utf-8")
    if aplicar:
        if not guardado:
            guardado = guardar_original(ruta, carpeta)
            print(f"  Original guardado: {guardado}")
        destino = carpeta / (re.sub(r"[^\w .()-]", "_", en_calibre.stem) + ".pdf")
        n = crear_pdf(guardado, datos, destino, derecha)
        print(f"  PDF nuevo, {n} paginas: {destino}")
        if que.isdigit():
            poner_en_calibre(destino, en_calibre)
            print("  Puesto en Calibre.")
    else:
        print(f"  Vista previa: {carpeta / 'vista.html'}")
    return carpeta


def deshacer(que):
    en_calibre, titulo, carpeta, guardado = preparar(que)
    print(titulo)
    if not que.isdigit() or not guardado:
        sys.exit("No hay ningun original guardado de ese libro.")
    if not any(igual(en_calibre, p) for p in [guardado, *carpeta.glob("*.pdf")]):
        sys.exit("El PDF de Calibre no es el que puso este programa: no lo sustituyo.")
    poner_en_calibre(guardado, en_calibre)
    print("  Calibre vuelve a tener el original.")


def parece_doble(ruta):
    pdf = pdfium.PdfDocument(ruta.read_bytes())
    n = len(pdf)
    muestra = {round(k * (n - 1) / 11) for k in range(12)}
    anchas = sum(w / h > DOBLE for w, h in (pdf[i].get_size() for i in muestra))
    return anchas > len(muestra) / 2


def todos():
    """Analiza los libros de Calibre que parecen de pagina doble y hace una pagina con la lista."""
    con = sqlite3.connect((BIBLIOTECA / "metadata.db").as_uri() + "?mode=ro", uri=True)
    try:
        ids = [str(i) for (i,) in con.execute(
            "SELECT b.id FROM books b JOIN data d ON d.book = b.id WHERE d.format = 'PDF' ORDER BY b.title")]
    finally:
        con.close()
    filas, fallos = [], []
    print(f"Buscando paginas dobles en {len(ids)} libros...")
    for que in ids:
        try:
            en_calibre, titulo = buscar_libro(que)
            if not parece_doble(en_calibre):
                continue
            _, _, carpeta, guardado = preparar(que)
            f = carpeta / "resumen.json"
            r = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
            if r.get("firma") != firma(guardado or en_calibre, carpeta) or not (carpeta / "vista.html").exists():
                cortar(que, False)
                r = json.loads(f.read_text(encoding="utf-8"))
            filas.append((que, titulo.rsplit(" (", 1)[0], carpeta, r))
        except (SystemExit, Exception) as e:
            print(f"  FALLO: {e}")
            fallos.append((que, str(e)))
    t = "".join(
        f"<tr><td>{q}<td><a href='{quote(c.name)}/vista.html'>{html.escape(ti)}</a>"
        f"{' <b class=d>¿seguro que es doble?</b>' if r['raro'] else ''}"
        f"<td>{r['paginas']} &rarr; {r['salen']}<td class='{'d' if r['dudosas'] else ''}'>{r['dudosas']}</tr>"
        for q, ti, c, r in filas)
    t2 = "".join(f"<li>{q}: {html.escape(e)}</li>" for q, e in fallos)
    pagina = ("<!doctype html><meta charset=utf-8><meta name=viewport content='width=device-width'>"
              "<title>Libros por cortar</title><style>body{font:16px system-ui;margin:24px;color:#222}"
              "td,th{padding:6px 14px;border-bottom:1px solid #ddd;text-align:left}.d{color:#b50;font-weight:bold}</style>"
              f"<h1>Libros por cortar: {len(filas)}</h1><p>Cuando un libro te guste: "
              "<code>.\\biblioteca_cortar.bat 12 14 17 --aplicar</code></p>"
              f"<table><tr><th>N.º<th>Libro<th>Páginas<th>Dudosas</tr>{t}</table>"
              + (f"<h2>Con problemas</h2><ul>{t2}</ul>" if fallos else ""))
    SALIDA.mkdir(exist_ok=True)
    (SALIDA / "lista.html").write_text(pagina, encoding="utf-8")
    print(f"\n{len(filas)} libros por cortar, {len(fallos)} con problemas. Lista: {SALIDA / 'lista.html'}")
    return bool(fallos)


def main():
    ap = argparse.ArgumentParser(description="Separa paginas dobles y quita bordes de los PDF.")
    ap.add_argument("libros", nargs="*", help="numeros de Calibre, o rutas de PDF")
    ap.add_argument("--todos", action="store_true", help="analizar todos los que parecen de pagina doble")
    ap.add_argument("--aplicar", action="store_true", help="crear el PDF cortado y ponerlo en Calibre")
    ap.add_argument("--deshacer", action="store_true", help="devolver a Calibre el original")
    ap.add_argument("--no-abrir", action="store_true", help="no abrir la vista previa")
    a = ap.parse_args()
    if a.todos == bool(a.libros) or (a.todos or a.aplicar) and a.deshacer or a.todos and a.aplicar:
        ap.error("di que libros (con --aplicar o --deshacer si quieres), o solo --todos")
    abrir = None if a.no_abrir else getattr(os, "startfile", None)
    if a.todos:
        mal = todos()
        if abrir:
            abrir(SALIDA / "lista.html")
        sys.exit(int(mal))
    fallos = []
    for que in dict.fromkeys(a.libros):
        try:
            if a.deshacer:
                deshacer(que)
                continue
            carpeta = cortar(que, a.aplicar)
            if abrir and not (a.aplicar and que.isdigit()):
                abrir(carpeta if a.aplicar else carpeta / "vista.html")
        except (SystemExit, Exception) as e:            # un libro con problemas no para los demas
            print(f"  FALLO: {e}")
            fallos.append(que)
    if len(a.libros) > 1:
        print(f"\nHechos: {len(dict.fromkeys(a.libros)) - len(fallos)}. Con problemas: {', '.join(fallos) or 'ninguno'}.")
    sys.exit(int(bool(fallos)))


if __name__ == "__main__":
    main()
