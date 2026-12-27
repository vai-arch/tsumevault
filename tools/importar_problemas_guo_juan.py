#!/usr/bin/env python3
"""Mete en la BD los problemas de guo_juan/importar_problemas.json.

    python3 importar_problemas_guo_juan.py importar_problemas.json --db /opt/tsumevault/tsumeVault.db
    ... --apply

- Sin --apply solo ensena lo que haria. Con --apply, una sola transaccion: o todo o nada.
- Si el grupo ya tiene chapter, los problemas van al final (si esta en trozos, del ultimo) con el
  nivel de ese chapter. Si no, chapter nuevo, oculto, con el nivel de la web (dificultad 1 = 15k).
- Un grupo con algun chapter ya empezado (intentos, runs, repasos o Focus) no se toca: se avisa.
- Solo anade problemas y chapters. No toca intentos, runs, SM-2 ni mostrar. Repetirlo no duplica.
"""
import argparse
import json
import re
import sqlite3
import sys
from collections import Counter

SOURCE = 'guo_juan'


def num_of_kyu(k):
    return 2000 - (k - 1) * 100


def label_of_num(num):
    return f'{round((2000 - num) / 100) + 1}k' if num <= 2000 else f'{round((num - 2000) / 100)}d'


def grupo(nombre):
    """'Lesson 01 (2/4)' -> 'Lesson 01'"""
    return re.sub(r' \(\d+/\d+\)$', '', nombre or '')


def empezado(con, cid):
    dentro = 'IN (SELECT problem_id FROM problems WHERE source=? AND chapter_id=?)'
    consultas = [('intentos', f'attempts WHERE source=? AND problem_id {dentro}', (SOURCE, SOURCE, cid)),
                 ('repasos', f'sm2_state WHERE source=? AND problem_id {dentro}', (SOURCE, SOURCE, cid)),
                 ('runs', 'runs WHERE chapter_id=?', (cid,)),
                 ('Focus', 'focus_chapters WHERE active=1 AND chapter_id=?', (cid,))]
    return [n for n, q, a in consultas if con.execute(f'SELECT COUNT(*) FROM {q}', a).fetchone()[0]]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('json')
    ap.add_argument('--db', required=True)
    ap.add_argument('--apply', action='store_true')
    args = ap.parse_args()
    with open(args.json, encoding='utf-8') as f:
        entrada = json.load(f)
    con = sqlite3.connect(f'file:{args.db}?mode=rw', uri=True, timeout=30, isolation_level=None)
    con.execute('PRAGMA foreign_keys=ON')
    con.execute('BEGIN IMMEDIATE')

    hay = {r[0] for r in con.execute('SELECT problem_id FROM problems WHERE source=?', (SOURCE,))}
    grupos = {}
    for p in entrada:
        if p['problem_id'] not in hay:
            grupos.setdefault((p['set_id'], p['collection'], p['chapter']), []).append(p)
    print(f'{len(entrada)} problemas en el fichero, {sum(map(len, grupos.values()))} por importar.\n')

    nuevos = ampliados = metidos = 0
    saltados, sets = [], set()
    for (set_id, coleccion, nombre), probs in sorted(grupos.items()):
        caps = [c for c in con.execute('SELECT id, name, diff_avg FROM chapters WHERE source=? AND set_id=? '
                                       'ORDER BY chapter_num', (SOURCE, set_id))
                if grupo(c[1]).strip() == nombre.strip()]
        # Hay grupos repetidos con un espacio al final ("Joseki" y "Joseki "): mejor el que coincide del todo
        caps = [c for c in caps if grupo(c[1]) == nombre] or caps
        estado = {c[1]: e for c in caps if (e := empezado(con, c[0]))}
        if estado:
            saltados.append(f'{coleccion.strip()} / {nombre.strip()} ({len(probs)} problemas): {estado}')
            continue
        if not con.execute('SELECT 1 FROM collections WHERE source=? AND set_id=?', (SOURCE, set_id)).fetchone():
            con.execute('INSERT INTO collections (source, set_id, name, folder, difficulty_raw, difficulty_num, '
                        'num_problems, on_disk, chapter_count) VALUES (?,?,?,?,NULL,NULL,0,0,0)',
                        (SOURCE, set_id, coleccion, str(set_id)))
        if caps:
            cid, cap, num = caps[-1]
            ampliados += 1
        else:
            d = Counter(p['difficulty'] for p in probs)      # un chapter, un nivel: el de mas problemas
            num, cap = num_of_kyu(16 - min(d, key=lambda k: (-d[k], k))), nombre
            n = con.execute('SELECT COALESCE(MAX(chapter_num), 0) + 1 FROM chapters WHERE source=? AND set_id=?',
                            (SOURCE, set_id)).fetchone()[0]
            cid = con.execute('INSERT INTO chapters (source, set_id, chapter_num, name, diff_min, diff_max, diff_avg, '
                              'problem_count, mostrar) VALUES (?,?,?,?,?,?,?,0,0)',
                              (SOURCE, set_id, n, nombre, num, num, num)).lastrowid
            nuevos += 1
        orden = con.execute('SELECT COALESCE(MAX(order_in_chapter), 0) FROM problems WHERE chapter_id=?', (cid,)).fetchone()[0]
        con.executemany('INSERT INTO problems (source, problem_id, set_id, chapter_id, order_in_chapter, sgf_path, '
                        'sgf_exists, difficulty_raw, difficulty_num, color_to_play, hidden) VALUES (?,?,?,?,?,?,1,?,?,?,0)',
                        [(SOURCE, p['problem_id'], set_id, cid, orden + i, p['sgf_path'], label_of_num(num), num,
                          p['color_to_play']) for i, p in enumerate(probs, 1)])
        total = con.execute('SELECT COUNT(*) FROM problems WHERE chapter_id=?', (cid,)).fetchone()[0]
        con.execute('UPDATE chapters SET problem_count=? WHERE id=?', (total, cid))
        metidos += len(probs)
        sets.add(set_id)
        print(f'{"AMPLIA" if caps else "NUEVO ":<7} {label_of_num(num):>4}  +{len(probs):<3} (total {total:>3})  '
              f'{coleccion.strip()} / {cap.strip()}')
    for s in sets:
        n, media = con.execute('SELECT COUNT(*), AVG(difficulty_num) FROM problems WHERE source=? AND set_id=?', (SOURCE, s)).fetchone()
        con.execute('UPDATE collections SET num_problems=?, on_disk=?, difficulty_num=?, chapter_count='
                    '(SELECT COUNT(*) FROM chapters WHERE source=? AND set_id=?) WHERE source=? AND set_id=?',
                    (n, n, round(media / 100) * 100, SOURCE, s, SOURCE, s))

    print(f'\n{metidos} problemas: {nuevos} chapters nuevos y {ampliados} ampliados.')
    if saltados:
        print('NO SE TOCAN, ya empezados:\n  ' + '\n  '.join(saltados))
    if con.execute('PRAGMA foreign_key_check(problems)').fetchone() or con.execute('PRAGMA foreign_key_check(chapters)').fetchone():
        con.execute('ROLLBACK')
        sys.exit('ABORTADO: referencias rotas. No se ha escrito nada.')
    con.execute('COMMIT' if args.apply else 'ROLLBACK')
    print('Aplicado.' if args.apply else 'Ensayo: no se ha escrito nada. Repite con --apply para aplicarlo.')


if __name__ == '__main__':
    main()
