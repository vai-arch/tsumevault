#!/usr/bin/env python3
"""
Remapeo de dificultades de la fuente go_problems (29-nov-2026).

Motivo: Victor estudia Collections nivel a nivel, sin importar la fuente, y
go_problems empieza en 30k, que es demasiado basico frente al resto. Se
comprime el tramo bajo 2 a 1: 30k-7k (24 niveles) pasa a 18k-7k (12 niveles).
De 6k para arriba no cambia nada.

    30k, 29k -> 18k     28k, 27k -> 17k     ...     8k, 7k -> 7k

Solo toca go_problems:
  - problems:    difficulty_num, difficulty_raw   ("18kyu (300)")
  - chapters:    diff_min, diff_max, diff_avg
  - collections: difficulty_num, difficulty_raw y name
                 ("30k" -> "18k-1", "29k" -> "18k-2", "28k" -> "17k-1", ...)

No toca intentos, runs, SM-2 ni mostrar. Los dispositivos se enteran solos:
/sync/static/version incluye un checksum de las dificultades.

Proteccion: antes de escribir comprueba que las 39 colecciones de go_problems
siguen con su nombre y dificultad originales ("30k"/-900 ... "9d"/2900). Si
alguna no coincide (por ejemplo, porque el script ya se aplico), aborta sin
tocar nada.

USO:
  Dry-run (por defecto, NO escribe nada):
    python3 remap_go_problems.py /opt/tsumevault/tsumeVault.db

  Aplicar de verdad (en una sola transaccion):
    python3 remap_go_problems.py /opt/tsumevault/tsumeVault.db --apply
"""
import argparse
import sqlite3
import sys

SOURCE = 'go_problems'


def num_of(label):
    """'30k' -> -900, '1k' -> 2000, '1d' -> 2100 (misma escala que diffLabel)."""
    n, kind = int(label[:-1]), label[-1]
    return 2000 - (n - 1) * 100 if kind == 'k' else 2000 + n * 100


def original_levels():
    """Las 39 colecciones originales, de mas facil a mas dificil."""
    return [f'{k}k' for k in range(30, 0, -1)] + [f'{d}d' for d in range(1, 10)]


def build_mapping():
    """{nombre_original: (nombre_nuevo, num_nuevo, raw_coleccion, raw_problema)}"""
    m = {}
    for k in range(30, 6, -1):                    # 30k .. 7k: 2 a 1
        new_k = 18 - (30 - k) // 2
        suffix = 1 + (30 - k) % 2                 # el mas facil de la pareja es -1
        num = num_of(f'{new_k}k')
        m[f'{k}k'] = (f'{new_k}k-{suffix}', num, f'{new_k}k', f'{new_k}kyu ({num})')
    return m


def check_original_state(con):
    rows = con.execute(
        'SELECT name, difficulty_num FROM collections WHERE source=? ORDER BY difficulty_num',
        (SOURCE,)).fetchall()
    expected = [(lbl, num_of(lbl)) for lbl in original_levels()]
    got = [(r[0], r[1]) for r in rows]
    if got != expected:
        bad = [g for g, e in zip(got, expected) if g != e][:5]
        print('ABORTADO: las colecciones de go_problems no estan en su estado original.')
        print(f'  esperadas {len(expected)}, encontradas {len(got)}; primeras diferencias: {bad}')
        print('  (¿ya se aplico el remapeo?) No se ha tocado nada.')
        return False
    return True


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('db_path', help='Ruta a tsumeVault.db')
    ap.add_argument('--apply', action='store_true', help='Escribe los cambios (por defecto: dry-run)')
    args = ap.parse_args()

    con = sqlite3.connect(args.db_path)
    if not check_original_state(con):
        return 1

    mapping = build_mapping()
    cols = {r[1]: r[0] for r in con.execute(
        'SELECT set_id, name FROM collections WHERE source=?', (SOURCE,))}

    print(f"{'antes':>6} -> {'despues':<8} {'dificultad':<10} {'set_id':>6} {'probs':>6} {'caps':>5}")
    plan = []
    for old in original_levels():
        set_id = cols[old]
        n_probs = con.execute('SELECT COUNT(*) FROM problems WHERE source=? AND set_id=?',
                              (SOURCE, set_id)).fetchone()[0]
        n_caps = con.execute('SELECT COUNT(*) FROM chapters WHERE source=? AND set_id=?',
                             (SOURCE, set_id)).fetchone()[0]
        if old in mapping:
            new_name, new_num, col_raw, prob_raw = mapping[old]
            plan.append((set_id, new_name, new_num, col_raw, prob_raw))
            print(f'{old:>6} -> {new_name:<8} {col_raw:<10} {set_id:>6} {n_probs:>6} {n_caps:>5}')
        else:
            print(f'{old:>6} -> {"(igual)":<8} {old:<10} {set_id:>6} {n_probs:>6} {n_caps:>5}')

    if not args.apply:
        print('\nDry-run: no se ha escrito nada. Repite con --apply para aplicarlo.')
        return 0

    with con:   # una sola transaccion: o todo o nada
        for set_id, new_name, new_num, col_raw, prob_raw in plan:
            con.execute('UPDATE problems SET difficulty_num=?, difficulty_raw=? '
                        'WHERE source=? AND set_id=?', (new_num, prob_raw, SOURCE, set_id))
            con.execute('UPDATE chapters SET diff_min=?, diff_max=?, diff_avg=? '
                        'WHERE source=? AND set_id=?', (new_num, new_num, new_num, SOURCE, set_id))
            con.execute('UPDATE collections SET name=?, difficulty_num=?, difficulty_raw=? '
                        'WHERE source=? AND set_id=?', (new_name, new_num, col_raw, SOURCE, set_id))
    print(f'\nAplicado: {len(plan)} colecciones remapeadas.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
