#!/usr/bin/env python3
"""SB1 — limpieza unica de sm2_state "sin ningun attempt de run" (check 13n del audit).

Contexto: hasta SB1, al borrar un run, un problema que se quedaba sin ningun
attempt de run conservaba su sm2_state (criterio original de T19) y seguia
apareciendo en Review. Desde SB1 el servidor borra esa fila y deja un
tombstone en sm2_tombstones, que propaga el borrado a todos los dispositivos.
Este script aplica lo mismo a las filas heredadas de antes de SB1.

Criterio: fila de sm2_state cuyo (source, problem_id) no tiene ningun attempt
con run_id IS NOT NULL (comparando problem_id como TEXT, igual que el audit).
Los attempts NO se tocan (siguen contando como Free) ni los problemas.

Uso:
    python3 purge_orphan_sm2.py [ruta_db]            -> solo lista (no escribe)
    python3 purge_orphan_sm2.py [ruta_db] --apply    -> borra + tombstones

Sin ruta usa la tsumeVault.db de server/ (en el VPS, la que esta junto al
script, como fix_orphan_attempts.py). Requiere que el servidor con SB1 ya este
desplegado: si no, ningun dispositivo recibiria los tombstones. Idempotente:
una segunda ejecucion no encuentra nada.
"""
import os
import sqlite3
import sys
from datetime import datetime, timezone

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
_SRV = os.path.join(os.path.dirname(SCRIPT_DIR), "server")
SERVER_DIR = _SRV if os.path.isdir(_SRV) else SCRIPT_DIR
DEFAULT_DB_PATH = os.path.join(SERVER_DIR, "tsumeVault.db")


def find_orphans(con):
    with_hist = {(r[0], str(r[1]).strip()) for r in con.execute(
        "SELECT DISTINCT source, problem_id FROM attempts WHERE run_id IS NOT NULL")}
    return [r for r in con.execute(
        "SELECT source, problem_id, due_date, repetitions, updated_at FROM sm2_state ORDER BY source, problem_id")
        if (r[0], str(r[1]).strip()) not in with_hist]


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    apply = "--apply" in sys.argv[1:]
    db_path = args[0] if args else DEFAULT_DB_PATH
    if not os.path.exists(db_path):
        print(f"ERROR: no existe la base de datos: {db_path}")
        sys.exit(1)
    print(f"Base de datos: {db_path}")
    print(f"Modo: {'APLICAR CAMBIOS' if apply else 'SOLO LISTAR (añade --apply para borrar)'}")
    con = sqlite3.connect(db_path)
    con.execute("PRAGMA journal_mode=WAL")
    has_tomb = con.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='sm2_tombstones'").fetchone()
    if not has_tomb:
        print("ERROR: falta la tabla sm2_tombstones: despliega antes el servidor con SB1 (la crea al arrancar).")
        sys.exit(1)
    orphans = find_orphans(con)
    by_src = {}
    for o in orphans:
        by_src[o[0]] = by_src.get(o[0], 0) + 1
    print(f"sm2_state sin ningun attempt de run: {len(orphans)}")
    for src, n in sorted(by_src.items()):
        print(f"  {src}: {n}")
    if not orphans or not apply:
        con.close()
        return
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    with con:
        for source, problem_id, *_ in orphans:
            pid = str(problem_id)
            con.execute("DELETE FROM sm2_state WHERE source=? AND problem_id=?", (source, problem_id))
            con.execute(
                """INSERT INTO sm2_tombstones (source, problem_id, deleted_at) VALUES (?, ?, ?)
                   ON CONFLICT(source, problem_id) DO UPDATE SET deleted_at = excluded.deleted_at""",
                (source, pid, now))
    left = len(find_orphans(con))
    print(f"Borradas {len(orphans)} filas con tombstone ({now}). Quedan: {left}")
    con.close()


if __name__ == "__main__":
    main()
