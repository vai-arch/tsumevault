#!/usr/bin/env python3
"""
Recalibra la dificultad de lecciones de guo_juan a partir de un CSV (6-dic-2026).

El CSV es el export del Excel de Victor (guo_juan/dificultades_guo_juan.csv).
Solo se leen dos columnas, por nombre:
    ID             lessonId de Guo Juan (carpeta guo_juan/problems_std/<ID>/)
    My Difficulty  nivel en kyu (18 -> 18k)
El resto de columnas se ignora. Para recalibrar otras lecciones en el futuro
basta con cambiar el Excel, exportar el CSV y volver a ejecutar el script.

Regla: un chapter (cada trozo "(i/n)" en la BD, cada chapter en el JSON)
tiene un solo nivel. Si tras aplicar el CSV algun chapter quedara con
problemas de niveles distintos, el script aborta sin tocar nada.

La leccion de cada problema se saca de sgf_path, no de problem_id (hay ids
como "1028-01" o "6C-01").

Que toca (solo source guo_juan, solo lo que cambia):
  BD:   problems.difficulty_num/raw ("15k", 600)
        chapters.diff_min/max/avg de los chapters afectados
        collections.difficulty_num de las colecciones afectadas
        (media de sus problemas redondeada al rango, como el importador)
  JSON: problems, chapters y colecciones de guo_juan/all_collections.json
No toca intentos, runs, SM-2, mostrar ni nombres. Los dispositivos se
enteran solos: /sync/static/version incluye un checksum de las dificultades.

Es idempotente: si ya esta aplicado, informa de 0 cambios.
Lecciones del CSV sin problemas (p. ej. Terminology) se avisan y se ignoran.

USO:
  Dry-run (por defecto, NO escribe nada):
    python3 recalibrar_guo_juan.py dificultades_guo_juan.csv --db /opt/tsumevault/tsumeVault.db
    python3 recalibrar_guo_juan.py guo_juan/dificultades_guo_juan.csv --json guo_juan/all_collections.json

  Aplicar de verdad (BD en una sola transaccion):
    ... --apply
"""
import argparse
import csv
import json
import re
import sqlite3
import sys
from collections import defaultdict

SOURCE = 'guo_juan'
COL_ID = 'ID'
COL_LEVEL = 'My Difficulty'
SGF_RE = re.compile(r'^guo_juan/problems_std/(\d+)/[^/]+$')


def num_of_kyu(k):
    """18 -> 300 (misma escala que diffLabel: 1k = 2000, 30k = -900)."""
    return 2000 - (k - 1) * 100


def label_of_num(num):
    """Equivalente a diffLabel() del cliente."""
    if num is None:
        return None
    if num <= 2000:
        return f'{round((2000 - num) / 100) + 1}k'
    return f'{round((num - 2000) / 100)}d'


def snap_to_rank(r):
    return round(r / 100) * 100


def read_csv(path):
    """{lessonId: kyu}. Aborta (SystemExit) si el CSV no es valido."""
    with open(path, encoding='utf-8-sig', newline='') as f:
        reader = csv.DictReader(f)
        missing = [c for c in (COL_ID, COL_LEVEL) if c not in (reader.fieldnames or [])]
        if missing:
            sys.exit(f'ABORTADO: faltan columnas en el CSV: {missing}')
        levels, errors = {}, []
        for line_no, row in enumerate(reader, start=2):
            sid = (row.get(COL_ID) or '').strip()
            slv = (row.get(COL_LEVEL) or '').strip()
            if not sid:
                continue                      # filas vacias / de resumen
            if not sid.isdigit() or not slv.isdigit():
                errors.append(f'linea {line_no}: ID={sid!r} nivel={slv!r} no son numeros')
                continue
            lid, kyu = int(sid), int(slv)
            if not 1 <= kyu <= 30:
                errors.append(f'linea {line_no}: nivel {kyu} fuera de 1..30 (kyu)')
            elif lid in levels and levels[lid] != kyu:
                errors.append(f'linea {line_no}: ID {lid} repetido con otro nivel '
                              f'({levels[lid]} y {kyu})')
            else:
                levels[lid] = kyu
    if errors:
        sys.exit('ABORTADO: errores en el CSV:\n  ' + '\n  '.join(errors))
    return levels


def describe_mixed(mixed):
    lines = []
    for name, lv in mixed:
        lines.append(f'{name}: {", ".join(label_of_num(n) for n in sorted(lv, reverse=True))}')
    return 'ABORTADO: estos chapters quedarian con niveles distintos (corrige el CSV):\n  ' \
        + '\n  '.join(lines)


# ── BD ────────────────────────────────────────────────────────────────────────

def run_db(db_path, levels, apply):
    con = sqlite3.connect(db_path)
    rows = con.execute(
        'SELECT problem_id, sgf_path, chapter_id, set_id, difficulty_num, difficulty_raw '
        'FROM problems WHERE source=?', (SOURCE,)).fetchall()
    bad = [r[1] for r in rows if not SGF_RE.match(r[1] or '')]
    if bad:
        sys.exit(f'ABORTADO: sgf_path inesperado en {len(bad)} problemas, p. ej. {bad[:3]}')

    seen_lessons = set()
    new_num = {}                       # problem_id -> difficulty_num final
    changed = []                       # (problem_id, num, raw)
    by_chapter = defaultdict(list)     # chapter_id -> [num final]
    touched_chapters, touched_sets = set(), set()
    for pid, path, cid, set_id, dnum, draw in rows:
        lid = int(SGF_RE.match(path).group(1))
        seen_lessons.add(lid)
        if lid in levels:
            num = num_of_kyu(levels[lid])
            raw = f'{levels[lid]}k'
            touched_chapters.add(cid)
            if dnum != num or draw != raw:
                changed.append((pid, num, raw))
                touched_sets.add(set_id)
        else:
            num = dnum
        new_num[pid] = num
        by_chapter[cid].append(num)

    for lid in sorted(set(levels) - seen_lessons):
        print(f'AVISO: la leccion {lid} del CSV no tiene problemas en la BD; se ignora')

    names = dict(con.execute('SELECT id, name FROM chapters WHERE source=?', (SOURCE,)))
    mixed = [(names.get(cid, cid), set(by_chapter[cid])) for cid in sorted(touched_chapters)
             if len(set(by_chapter[cid])) > 1]
    if mixed:
        sys.exit(describe_mixed(mixed))

    # Chapters cuyo valor cambia (los de un set con algun problema cambiado)
    chap_rows = con.execute(
        'SELECT id, set_id, name, diff_min, diff_max, diff_avg FROM chapters '
        'WHERE source=? ORDER BY set_id, chapter_num', (SOURCE,)).fetchall()
    chap_updates = []
    print(f"\n{'chapter':<45} {'antes':>6} -> {'despues':<7} {'probs':>5}")
    for cid, set_id, name, dmin, dmax, davg in chap_rows:
        if cid not in touched_chapters:
            continue
        nums = [n for n in by_chapter[cid] if n is not None]
        tgt = (min(nums), max(nums), snap_to_rank(sum(nums) / len(nums))) if nums else (None,) * 3
        mark = '' if tgt == (dmin, dmax, davg) else '  *'
        print(f'{name[:45]:<45} {label_of_num(davg) or "-":>6} -> '
              f'{label_of_num(tgt[2]) or "-":<7} {len(by_chapter[cid]):>5}{mark}')
        if mark:
            chap_updates.append((tgt[0], tgt[1], tgt[2], cid))

    # Colecciones afectadas: media de todos sus problemas, redondeada al rango
    set_nums = defaultdict(list)
    for pid, path, cid, set_id, dnum, draw in rows:
        if new_num[pid] is not None:
            set_nums[set_id].append(new_num[pid])
    col_updates = []
    print(f"\n{'coleccion':<45} {'antes':>6} -> {'despues':<7}")
    for set_id, name, dnum in con.execute(
            'SELECT set_id, name, difficulty_num FROM collections WHERE source=? '
            'ORDER BY set_id', (SOURCE,)):
        if set_id not in touched_sets or not set_nums[set_id]:
            continue
        tgt = snap_to_rank(sum(set_nums[set_id]) / len(set_nums[set_id]))
        print(f'{name[:45]:<45} {label_of_num(dnum) or "-":>6} -> {label_of_num(tgt):<7}')
        if tgt != dnum:
            col_updates.append((tgt, SOURCE, set_id))

    print(f'\nBD: {len(changed)} problemas, {len(chap_updates)} chapters (*), '
          f'{len(col_updates)} colecciones cambian.')
    if not apply:
        print('Dry-run: no se ha escrito nada en la BD. Repite con --apply para aplicarlo.')
        return
    with con:   # una sola transaccion: o todo o nada
        con.executemany('UPDATE problems SET difficulty_num=?, difficulty_raw=? '
                        'WHERE source=? AND problem_id=?',
                        [(num, raw, SOURCE, pid) for pid, num, raw in changed])
        con.executemany('UPDATE chapters SET diff_min=?, diff_max=?, diff_avg=? WHERE id=?',
                        chap_updates)
        con.executemany('UPDATE collections SET difficulty_num=? WHERE source=? AND set_id=?',
                        col_updates)
    print('BD: aplicado.')


# ── JSON (guo_juan/all_collections.json del repo) ─────────────────────────────

def run_json(json_path, levels, apply):
    with open(json_path, encoding='utf-8') as f:
        data = json.load(f)

    seen_lessons = {p['lessonId'] for s in data for c in s['chapters'] for p in c['problems']}
    for lid in sorted(set(levels) - seen_lessons):
        print(f'AVISO: la leccion {lid} del CSV no tiene problemas en el JSON; se ignora')

    mixed, n_probs, n_chaps, n_sets = [], 0, 0, 0
    for s in data:
        set_changed = False
        for c in s['chapters']:
            if not any(p['lessonId'] in levels for p in c['problems']):
                continue
            for p in c['problems']:
                if p['lessonId'] in levels:
                    k = levels[p['lessonId']]
                    if (p['difficulty_num'], p['difficulty_raw']) != (num_of_kyu(k), f'{k}k'):
                        p['difficulty_num'], p['difficulty_raw'] = num_of_kyu(k), f'{k}k'
                        n_probs += 1
                        set_changed = True
            nums = {p['difficulty_num'] for p in c['problems']}
            if len(nums) > 1:
                mixed.append((f"{s['name']} / {c['name']}", nums))
                continue
            num = nums.pop()
            if (c['difficulty_num'], c['difficulty_raw']) != (num, label_of_num(num)):
                c['difficulty_num'], c['difficulty_raw'] = num, label_of_num(num)
                n_chaps += 1
        if set_changed:
            # Igual que generar_collections_guojuan.py: media redondeada, etiqueta diffLabel
            nums = [p['difficulty_num'] for c in s['chapters'] for p in c['problems']
                    if p['difficulty_num'] is not None]
            num = round(sum(nums) / len(nums))
            if (s['difficulty_num'], s['difficulty_raw']) != (num, label_of_num(num)):
                s['difficulty_num'], s['difficulty_raw'] = num, label_of_num(num)
                n_sets += 1
    if mixed:
        sys.exit(describe_mixed(mixed))

    print(f'JSON: {n_probs} problemas, {n_chaps} chapters, {n_sets} colecciones cambian.')
    if not apply:
        print('Dry-run: no se ha escrito el JSON.')
        return
    with open(json_path, 'w', encoding='utf-8', newline='') as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    print('JSON: escrito.')


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('csv_path', help='CSV con columnas ID y My Difficulty')
    ap.add_argument('--db', help='Ruta a tsumeVault.db')
    ap.add_argument('--json', help='Ruta a guo_juan/all_collections.json')
    ap.add_argument('--apply', action='store_true', help='Escribe los cambios (por defecto: dry-run)')
    args = ap.parse_args()
    if not args.db and not args.json:
        ap.error('indica --db, --json o los dos')

    levels = read_csv(args.csv_path)
    print(f'CSV: {len(levels)} lecciones.')
    if args.json:
        run_json(args.json, levels, args.apply)
    if args.db:
        run_db(args.db, levels, args.apply)
    return 0


if __name__ == '__main__':
    sys.exit(main())
