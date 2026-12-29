#!/usr/bin/env python3
"""Ajusta js/pdfjs/pdf.worker.min.mjs para no bajarse un libro entero al abrirlo (docs/WORKPLAN_BIBLIOTECA.md, BB10).

PDF.js, al abrir, busca la última página y para eso lee una a una todas las anteriores; en un libro escaneado cada una
está junto a su imagen, así que se baja casi todo (Invincible: 55 MB). Los dos ajustes dicen lo mismo: si un nodo del
árbol de páginas anuncia tantas páginas como hijos tiene, cada hijo es una página y se va directamente a la que toca.
Si resulta que no lo es, sigue el camino de siempre.

    python tools/pdfjs_ajustar.py        después de copiar una versión nueva de PDF.js. Si algo no cuadra, no toca nada.
"""
import os, sys

F = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "js", "pdfjs", "pdf.worker.min.mjs")
CAMBIOS = [
    ('throw new FormatError("Page dictionary kids object is not an array.")}for(let e=h.length-1;e>=0;e--){',
     'throw new FormatError("Page dictionary kids object is not an array.")}'
     'if(c===h.length&&h[e-l]instanceof Ref){const t=h[e-l],n=await r.fetchAsync(t);if(n instanceof Dict&&!n.has("Kids")){s.has(t)||s.put(t,1);i.has(t)||i.put(t,e);return[n,t]}}'
     'for(let e=h.length-1;e>=0;e--){'),
    ('if(isRefsEqual(e,r)){c=!0;break}f.push(', 'if(isRefsEqual(e,r)){c=!0;break}if(o.get("Count")===l.length){a++;continue}f.push('),
]


def main():
    s = open(F, encoding="utf-8", newline="").read()
    for viejo, nuevo in CAMBIOS:
        if s.count(nuevo) == 1:
            continue
        if s.count(viejo) != 1:
            sys.exit("Esta versión de PDF.js es distinta: hay que revisar los ajustes. No se ha tocado nada.")
        s = s.replace(viejo, nuevo)
    open(F, "w", encoding="utf-8", newline="").write(s)
    print("PDF.js ajustado.")


if __name__ == "__main__":
    main()
