#!/usr/bin/env python3
"""SB1/SB2 — limpieza de sm2_state "sin ningun attempt de run de estudio" (check 13n del audit).

Contexto: hasta SB1, al borrar un run, un problema que se quedaba sin ningun
attempt de run conservaba su sm2_state (criterio original de T19) y seguia
apareciendo en Review. Desde SB1 el servidor borra esa fila y deja un
tombstone en sm2_tombstones, que propaga el borrado a todos los dispositivos.
Este script aplica lo mismo a las filas heredadas de antes de SB1.

Criterio (SB2): fila de sm2_state cuyo (source, problem_id) no tiene ningun
attempt en un run de ESTUDIO (cualquier tipo salvo 'review'), comparando
problem_id como TEXT, igual que el audit. Incluye los que no tienen ningun
attempt de run (SB1) y los que solo tienen attempts de sesiones de Review.
No se toca nada mas: ni attempts, ni runs (las sesiones de Review se
conservan con sus attempts), ni problemas.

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

# SB2: mismo SQL que STUDY_ATTEMPT_SQL en server/tsumevault_server.py.
# Attempt en un run de estudio (cualquier tipo salvo 'review'); un run_id que
# apunta a un run inexistente cuenta como estudio (ante la duda, no se borra).
STUDY_ATTEMPT_SQL = """
    SELECT a.source, a.problem_id FROM attempts a
    LEFT JOIN runs r ON r.id = a.run_id
    WHERE a.run_id IS NOT NULL AND (r.id IS NULL OR r.type <> 'review')"""


def find_orphans(con):
    """Filas de sm2_state sin attempt de run de estudio. Cada una lleva al
    final el numero de attempts de Review que tiene (0 = sin ningun run)."""
    study = {(r[0], str(r[1]).strip()) for r in con.execute(STUDY_ATTEMPT_SQL)}
    n_run = {}
    for r in con.execute("SELECT source, problem_id FROM attempts WHERE run_id IS NOT NULL"):
        k = (r[0], str(r[1]).strip())
        n_run[k] = n_run.get(k, 0) + 1
    out = []
    for r in con.execute(
            "SELECT source, problem_id, due_date, repetitions, updated_at FROM sm2_state ORDER BY source, problem_id"):
        k = (r[0], str(r[1]).strip())
        if k not in study:
            out.append(tuple(r) + (n_run.get(k, 0),))
    return out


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
        d = by_src.setdefault(o[0], [0, 0])
        d[0 if o[-1] else 1] += 1
    print(f"sm2_state sin ningun attempt de run de estudio: {len(orphans)}")
    for src, (solo_review, sin_run) in sorted(by_src.items()):
        print(f"  {src}: {solo_review + sin_run}  (solo Review: {solo_review}, sin ningun run: {sin_run})")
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
