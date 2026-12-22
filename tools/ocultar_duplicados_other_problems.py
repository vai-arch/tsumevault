#!/usr/bin/env python3
"""
Oculta los problemas de many_faces "Other Problems" que ya estan en otra
fuente (22-dic-2026).

Motivo: esos capitulos (level_15k ... level_1k) mezclan niveles muy distintos.
797 de sus 1197 problemas son copia exacta (misma posicion y mismo turno,
salvo giro, reflejo o cambio de colores) de otro problema de otra fuente. Se
ocultan esos y quedan los 400 unicos.

La lista esta en duplicados_other_problems.json: {problem_id: [[fuente, id], ...]}.
Un problema solo se oculta si al menos una de sus copias sigue visible.

Pone problems.hidden=1, igual que el boton Hide. No borra nada ni toca
intentos, runs ni SM-2. Los dispositivos se enteran al sincronizar.

USO (sin opciones no escribe nada):
  python3 ocultar_duplicados_other_problems.py /opt/tsumevault/tsumeVault.db
  python3 ocultar_duplicados_other_problems.py /opt/tsumevault/tsumeVault.db --apply

Deshacer (vuelve a mostrar toda la lista, tambien lo que se hubiera ocultado a mano):
  python3 ocultar_duplicados_other_problems.py /opt/tsumevault/tsumeVault.db --deshacer
"""
import argparse
import json
import os
import sqlite3
import sys

SOURCE = 'many_faces'
LISTA = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'duplicados_other_problems.json')


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('db_path', help='Ruta a tsumeVault.db')
    g = ap.add_mutually_exclusive_group()
    g.add_argument('--apply', action='store_true', help='Oculta los duplicados')
    g.add_argument('--deshacer', action='store_true', help='Vuelve a mostrar los de la lista')
    args = ap.parse_args()

    if not os.path.isfile(args.db_path):
        print(f'No existe {args.db_path}')
        return 1
    with open(LISTA, encoding='utf-8') as f:
        copias = json.load(f)

    con = sqlite3.connect(args.db_path, timeout=30)

    if args.deshacer:
        with con:
            n = sum(con.execute('UPDATE problems SET hidden=0 WHERE source=? AND problem_id=? AND hidden=1',
                                (SOURCE, pid)).rowcount for pid in copias)
        print(f'Deshecho: {n} problemas visibles de nuevo.')
        return 0

    def visible(source, pid):
        return con.execute('SELECT 1 FROM problems WHERE source=? AND problem_id=? AND hidden=0',
                           (source, pid)).fetchone() is not None

    ocultar = {pid for pid, tw in copias.items()
               if visible(SOURCE, pid) and any(visible(s, p) for s, p in tw)}
    sin_copia = sum(1 for pid, tw in copias.items()
                    if visible(SOURCE, pid) and not any(visible(s, p) for s, p in tw))
    hechos = {r[0] for r in con.execute('SELECT DISTINCT problem_id FROM attempts WHERE source=?', (SOURCE,))}
    repaso = {r[0] for r in con.execute('SELECT problem_id FROM sm2_state WHERE source=?', (SOURCE,))}

    print(f"{'capitulo':<10} {'visibles':>8} {'ocultar':>8} {'quedan':>7} {'ya hechos':>10} {'en Review':>10}")
    total = [0] * 5
    for cid, name in con.execute(
            "SELECT id, name FROM chapters WHERE source=? AND name LIKE 'level%' ORDER BY diff_avg", (SOURCE,)).fetchall():
        vis = {r[0] for r in con.execute('SELECT problem_id FROM problems WHERE chapter_id=? AND hidden=0', (cid,))}
        oc = vis & ocultar
        fila = [len(vis), len(oc), len(vis - oc), len(oc & hechos), len(oc & repaso)]
        total = [a + b for a, b in zip(total, fila)]
        print('{:<10} {:>8} {:>8} {:>7} {:>10} {:>10}'.format(name, *fila))
    print('{:<10} {:>8} {:>8} {:>7} {:>10} {:>10}'.format('TOTAL', *total))
    print('("ya hechos" y "en Review" se refieren a los que se van a ocultar)')
    if sin_copia:
        print(f'{sin_copia} se dejan visibles porque su copia no existe o esta oculta.')

    if not args.apply:
        print('\nPrueba: no se ha escrito nada. Repite con --apply para aplicarlo.')
        return 0

    with con:
        n = sum(con.execute('UPDATE problems SET hidden=1 WHERE source=? AND problem_id=? AND hidden=0',
                            (SOURCE, pid)).rowcount for pid in ocultar)
    print(f'\nAplicado: {n} problemas ocultados.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
