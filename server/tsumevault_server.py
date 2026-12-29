"""
tsumevault_server.py — Servidor API para TsumeVault.

Uso:
    python tsumevault_server.py [puerto]

Por defecto puerto: 3002
DB: tsumeVault.db (mismo directorio que este script)

Endpoints:
    GET  /db/collections
    GET  /db/chapters?set_id=X&source=X
    GET  /db/problems?chapter_id=X
    GET  /db/problem?source=X&problem_id=Y
    GET  /db/runs?source=X&status=X
    GET  /db/run/items?run_id=X
    GET  /db/last_run_stats?source=X&set_id=X
    GET  /db/last_run_stats_all?source=X
    GET  /db/struggling?source=X[&set_id=X][&chapter_id=X]
    GET  /sync/player_state            -> {studied:[ids], recorded:[ids]}
    POST /sync/player_state            {kind,id,value[,t]} | {ops:[...]}
    GET  /sync/chapter_mostrar_by_name?source=X -> {chapters:[{collection, chapter, mostrar}]}   (LP1)
    PUT  /sync/chapter_mostrar_by_name {source, collection, chapter, mostrar} -> {collection, chapter, mostrar}  (LP1)
    GET  /sync/chapter_mostrar_by_lesson?source=X -> {lessons:{lessonId:[chapterId]}, mostrar:{chapterId:0/1}}   (LP2)
    PUT  /sync/chapter_mostrar_by_lesson {source, lesson_ids:[...], mostrar} -> {mostrar:{chapterId:0/1}}       (LP2)
    POST /db/attempt   { source, problem_id, run_id?, result, time_ms? }
    POST /db/run       { source, set_id?, chapter_id?, vc_id?, type }
    PUT  /db/run       { id, status? }

    J2 (josekis — solo progreso; el contenido vive en joseki/*.json):
    GET  /sync/joseki_sm2/pull?since=ISO
    POST /sync/joseki_sm2/push        { joseki_sm2: [...] }
    GET  /sync/joseki_attempts/pull?since_id=N
    POST /sync/joseki_attempts/push   { joseki_attempts: [...] }

    FC1 (Focus):
    GET  /sync/focus/pull?since=ISO   -> {focus, focus_chapters, focus_sessions}
    POST /sync/focus/push             {focus:[...], focus_chapters:[...], focus_sessions:[...]}

    IA2 (partidas contra la IA; LWW por updated_at, cursor por server_at):
    GET  /sync/ai_games/pull?since=ISO -> {ai_games:[...]}   (server_at >= since)
    POST /sync/ai_games/push           {ai_games:[...]}

    FP (mis partidas en servidores de Go; WORKPLAN_PARTIDAS.md; las crea el servidor, la app solo borra):
    GET  /sync/my_games/pull?since=ISO -> {my_games:[...]}   (server_at >= since)
    POST /sync/my_games/push           {my_games:[{id, deleted, updated_at}]}
    GET  /fox/account                  -> {account, last_ok_at, last_try_at, last_error, last_new, import}
    POST /fox/account                  {account: "UID" | ""}
    GET  /fox/import                   -> {running, done, total, new, skipped, error}
    POST /fox/import                   {} -> {started, import}          (en segundo plano, SIN DB_LOCK)

    RP (repaso de los 3 errores más caros; id = uuid de ai_games o id de my_games):
    POST /ai/review       {id} -> {state: pending} | {state: ready, ok_loss, mistakes:[{n, color, played, loss, candidates}]}
    POST /ai/review_move  {id, n, move} -> {move, loss, ok, cached}
    GET  /sync/game_reviews/pull?since=ISO -> {game_reviews:[...]}
    POST /sync/game_reviews/push           {game_reviews:[{id, reviewed_at, result, updated_at}]}   (LWW)
    GET  /sync/counting/pull?since=&log_since= -> {positions:[...], judge:[...], log:[...]}   (CT1/CT3, conteo; judge_since=)
    POST /sync/counting/push               {log:[{uuid, at, day, kind, position_id, level, data}]}   (solo añade)
    GET  /sync/joseki_log/pull?since=ISO   -> {log:[...]}   (JD2, josekis del día)
    POST /sync/joseki_log/push             {log:[{uuid, at, day, kind, branch, data}]}   (solo añade)

    PC (análisis hecho en el PC con tools/mejorar_analisis.py; tabla game_analysis):
    GET  /ai/pc/pending   -> {model, visits, games:[{id, label, key, pos}], skipped}   (las más recientes primero)
    GET  /sync/game_metrics/pull?since=ISO -> {game_metrics:[{id, data, server_at}]}   (números para las estadísticas)
    POST /ai/pc/result    {id, key, model, visits, engine, turns} -> {ok, bytes}
    /ai/graph, /ai/analyze y /ai/mistake_best lo usan si la app manda "game": id de la partida que está viendo.

    IA1 (jugar contra la IA; motor en ai_engines.py, SIN DB_LOCK):
    GET  /ai/status                   -> {available, engines, levels, labels}
    POST /ai/move    {level, rules, komi, handicap_stones, moves, to_play} -> {move, model, ms}
    POST /ai/score   {mode: final|estimate, rules, komi, handicap_stones, moves} -> {result, score_white, dead}
    POST /ai/graph   {rules, komi, handicap_stones, moves} -> {white_leads: [jugadas+1]}            (AN1)
                     con from/to: tramo con búsqueda corta y caché; con cached_only: solo lo guardado (AN3/AN4)
    POST /ai/graph_job {rules, komi, handicap_stones, moves, label} -> encola la gráfica en segundo plano (AN4)
    POST /ai/analysis_status {uuids: [...]} -> {status: {uuid: {state: done|running|queued|none, ...}}} (PA6)
    POST /ai/mistake_best {rules, komi, handicap_stones, moves, mistakes: [nº]} -> {best: {nº: vértice}} solo de la caché
    GET  /server/status -> estado del servidor para ⚙ (ST1)

    BB8 (biblioteca de libros, books/, SIN DB_LOCK): GET y POST /books/* en books_api.py; /books/file y /books/cover son ficheros
    VS3 (biblioteca de vídeos, con su propia BD videos/videos.db, SIN DB_LOCK): GET y POST /videos/* en videos_api.py
    AR2 (archivo de partidas; solo lectura de archive/archive.db, en archive_api.py, SIN DB_LOCK):
    GET  /archive/tree | /archive/games?… | /archive/players?q= | /archive/game?id= | /archive/sgf?id=
    POST /ai/analyze {rules, komi, handicap_stones, moves, to_play, visits?, played?}
                     -> {candidates:[{move, scoreLead, winrate, visits, pv}], root, played:{loss}}  (AN1)
"""

import gzip
import json
import logging
import math
import os
import random
import re
import signal
import sqlite3
import sys
import shutil
import threading
import time
import zlib
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

# ── Config ────────────────────────────────────────────────────────────────────
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 3002
DB_PATH = os.path.join(SCRIPT_DIR, "tsumeVault.db")

# Token estático de autenticación (Fase 1, §4.1). Si la variable de entorno
# TSUMEVAULT_TOKEN no está definida, la autenticación queda DESACTIVADA
# (modo compatibilidad: clientes antiguos siguen funcionando).
AUTH_TOKEN = os.environ.get("TSUMEVAULT_TOKEN", "").strip()

# Orígenes permitidos para CORS y para la verificación de Origin en escrituras.
# Sobreescribible con TSUMEVAULT_ORIGINS (lista separada por comas).
ALLOWED_ORIGINS = {
    o.strip()
    for o in os.environ.get(
        "TSUMEVAULT_ORIGINS",
        "https://vai-arch.github.io,http://localhost:3000,http://127.0.0.1:3000",
    ).split(",")
    if o.strip()
}

# SV1: versión mínima del cliente de sync. Las escrituras de datos que llegan
# desde un navegador (traen Origin) deben llevar X-Sync-Client >= este valor; si
# no, 426. Cierra la puerta a versiones antiguas de la app en caché (p. ej. una
# tablet olvidada meses), que no tienen el aviso de datos rancios y subirían su
# historial viejo. Los scripts propios (sin Origin) no se ven afectados. Subir
# este número solo cuando un cambio del sync haga peligrosos a los clientes
# anteriores.
SYNC_CLIENT_MIN = 1
# Escrituras que NO son del sync de la app principal (lecciones/player y
# administración): no se les exige la cabecera.
SYNC_CLIENT_EXEMPT = {"/sync/player_state", "/sync/chapter_mostrar_by_name",
                      "/sync/chapter_mostrar_by_lesson"}
# SV1: un run cerrado hace más de estos días ya no admite cambios por push
# (status/done/closed_at ni resultados de run_items). La repesca de fallos sigue
# modificando runs recién cerrados en la misma sesión, por eso no es inmutable
# desde el cierre.
RUN_FROZEN_DAYS = 7

# Límite de tamaño del body (Fase 1, §4.2): rechaza payloads absurdos con 413.
MAX_BODY_BYTES = 10 * 1024 * 1024  # 10 MB

# El servidor pasa a ThreadingHTTPServer (una conexión lenta ya no bloquea el
# servicio). Este lock serializa TODO el acceso a SQLite, preservando
# exactamente la semántica single-thread previa: cero carreras SQL nuevas.
DB_LOCK = threading.Lock()
START_MONO = time.monotonic()  # ST1: tiempo en marcha para /server/status


def _read_server_version():
    """Versión del código desplegado: la escribe _subir_servidor.bat (fecha y commit del último cambio
    de server/). Se lee al arrancar: es la versión que está corriendo. None si no existe."""
    try:
        with open(os.path.join(SCRIPT_DIR, "server_version.txt"), encoding="utf-8", errors="replace") as f:
            return f.read(200).strip()[:60] or None
    except OSError:
        return None


SERVER_VERSION = _read_server_version()

log = logging.getLogger("tsumevault")


class _BodyError(Exception):
    """Body HTTP inválido (demasiado grande o JSON malformado)."""

    def __init__(self, code, msg):
        super().__init__(msg)
        self.code = code


# ─────────────────────────────────────────────────────────────────────────────


def handle_delete_runs(body):
    ids = body.get("ids", [])
    uuids = body.get("uuids", [])
    if not isinstance(ids, list) or not isinstance(uuids, list):
        return {"error": "ids/uuids must be lists"}, 400
    if not ids and not uuids:
        return {"error": "ids or uuids required"}, 400
    with db_connect() as con:
        # T19: pares (source, problem_id) con attempts afectados por el
        # borrado, capturados ANTES de desvincularlos (UPDATE de T18) para
        # poder recalcular sm2_state con el historial que queda.
        affected_pairs = set()
        if ids:
            # TODO(Fase 2): retirar la ruta por ids locales cuando todos los
            # clientes usen uuids (bug 3.3 de la auditoría: los ids del cliente
            # no se corresponden con los del servidor). Se mantiene solo por
            # compatibilidad con clientes antiguos durante la transición.
            try:
                ids = [int(i) for i in ids]
            except (TypeError, ValueError):
                return {"error": "invalid ids"}, 400
            placeholders = ",".join("?" * len(ids))
            # T19: capturar pares afectados ANTES del UPDATE de T18.
            rows = con.execute(
                f"SELECT DISTINCT source, problem_id FROM attempts WHERE run_id IN (SELECT id FROM runs WHERE id IN ({placeholders}))",
                ids,
            ).fetchall()
            affected_pairs.update((r["source"], r["problem_id"]) for r in rows)
            # T18: los attempts de un run borrado NO se eliminan (perderian
            # historial real de seen/correct/streak); se desvinculan a NULL y
            # pasan a contar como Free Practice. Decision de producto: T18.
            con.execute(
                f"UPDATE attempts SET run_id=NULL WHERE run_id IN (SELECT id FROM runs WHERE id IN ({placeholders}))",
                ids,
            )
            con.execute(
                f"DELETE FROM run_items WHERE run_id IN (SELECT id FROM runs WHERE id IN ({placeholders}))",
                ids,
            )
            con.execute(f"DELETE FROM runs WHERE id IN ({placeholders})", ids)
        if uuids:
            placeholders = ",".join("?" * len(uuids))
            # T19: capturar pares afectados ANTES del UPDATE de T18.
            rows = con.execute(
                f"SELECT DISTINCT source, problem_id FROM attempts WHERE run_id IN (SELECT id FROM runs WHERE uuid IN ({placeholders}))",
                uuids,
            ).fetchall()
            affected_pairs.update((r["source"], r["problem_id"]) for r in rows)
            # T18: mismo tratamiento que arriba para la rama por uuids.
            con.execute(
                f"UPDATE attempts SET run_id=NULL WHERE run_id IN (SELECT id FROM runs WHERE uuid IN ({placeholders}))",
                uuids,
            )
            con.execute(
                f"DELETE FROM run_items WHERE run_id IN (SELECT id FROM runs WHERE uuid IN ({placeholders}))",
                uuids,
            )
            con.execute(f"DELETE FROM runs WHERE uuid IN ({placeholders})", uuids)
        # T19: recalcular sm2_state para los pares afectados, coherente con
        # los attempts que quedan (run_id IS NOT NULL) tras el borrado. Dentro
        # de la MISMA transaccion que el borrado (atomicidad).
        if affected_pairs:
            _recalc_sm2_for_pairs(con, affected_pairs)
        con.commit()
    log.info("delete_runs: %d ids, %d uuids", len(ids), len(uuids))
    return {"ok": True}


def _js_round(x):
    """T19: replica Math.round de JS (redondeo .5 siempre hacia arriba, no
    banker's rounding como el round() nativo de Python). Portado literal de
    sm2_replay.py::js_round (T17) -- NO modificar sin re-validar contra
    updateSm2() real en tsumevault.html."""
    return math.floor(x + 0.5)


# NF: un problema nunca fallado (easiness intacta) va un paso por delante, solo
# en respuestas desde esta fecha. Misma regla y fecha que sm2NextBase() en
# tsumevault.html y tools/sm2_replay.py.
SM2_AHEAD_SINCE = "2026-12-25T00:00:00Z"


def _sm2_next_base(interval, easiness, repetitions, answered_at):
    base = 6.0 if repetitions == 1 else _js_round(interval * easiness)
    if easiness < 2.5 or answered_at < SM2_AHEAD_SINCE:
        return base
    ahead = 6
    for _ in range(repetitions):
        ahead = _js_round(ahead * easiness)
    return max(base, ahead)


def _replay_sm2(results, dates, rand_source):
    """T19: portado VERBATIM de sm2_replay.py::replay_sm2 (T17, ya validado
    campo a campo contra updateSm2() real). results: lista de
    'correct'/'wrong' en orden cronologico (created_at ASC, id ASC como
    desempate). dates: created_at de cada resultado. rand_source: funcion sin argumentos que devuelve un float en
    [0,1), llamada una vez por cada resultado 'correct'. Devuelve
    (interval, easiness, repetitions, days_until_due)."""
    interval = 6.0
    easiness = 2.5
    repetitions = 0
    days_until_due = 6.0
    for result, answered_at in zip(results, dates):
        if result == "correct":
            repetitions += 1
            next_base = _sm2_next_base(interval, easiness, repetitions, answered_at)
            next_next = _js_round(next_base * easiness)
            span = max(1, next_next - next_base)
            jitter = next_base + math.floor(rand_source() * span)
            days_until_due = jitter
            interval = next_base
        else:
            repetitions = 0
            interval = 1.0
            days_until_due = interval
            easiness = max(1.3, easiness - 0.2)
    return interval, easiness, repetitions, days_until_due


def _delete_sm2_with_tombstone(con, source, problem_id, deleted_at):
    """SB1: borra la fila de sm2_state de (source, problem_id), si existe, y
    deja su tombstone con `deleted_at` (hora del servidor). Si no habia fila
    no hace nada: no hay nada que propagar. problem_id se normaliza a TEXT
    (sm2_state.problem_id es TEXT; attempts.problem_id puede llegar como
    entero). Debe llamarse dentro de la transaccion del llamante."""
    pid = str(problem_id)
    cur = con.execute(
        "DELETE FROM sm2_state WHERE source=? AND problem_id=?", (source, pid)
    )
    if cur.rowcount:
        con.execute(
            """INSERT INTO sm2_tombstones (source, problem_id, deleted_at)
               VALUES (?, ?, ?)
               ON CONFLICT(source, problem_id) DO UPDATE SET
                   deleted_at = excluded.deleted_at""",
            (source, pid, deleted_at),
        )
    return cur.rowcount


# SB2: criterio unico de "sigue en SM-2". Un problema solo conserva su
# sm2_state si le queda al menos un attempt en un run de ESTUDIO (cualquier
# tipo que no sea 'review': chapter, collection, virtual...). Las sesiones de
# Review mantienen y ajustan el calendario (cuentan en el replay), pero por si
# solas no lo sostienen. Un attempt cuyo run_id apunta a un run inexistente
# (huerfano, check 1 del audit) cuenta como estudio: ante la duda, no se borra.
# Mismo SQL en tools/purge_orphan_sm2.py y tools/recalc_sm2.py.
STUDY_ATTEMPT_SQL = """
    SELECT a.source, a.problem_id FROM attempts a
    LEFT JOIN runs r ON r.id = a.run_id
    WHERE a.run_id IS NOT NULL AND (r.id IS NULL OR r.type <> 'review')"""


def _has_study_run_attempt(con, source, problem_id):
    """SB2: True si (source, problem_id) tiene algun attempt en un run de
    estudio (ver STUDY_ATTEMPT_SQL). problem_id se compara tal cual llega de
    attempts (mismo valor que usa el replay)."""
    return con.execute(
        STUDY_ATTEMPT_SQL + " AND a.source=? AND a.problem_id=? LIMIT 1",
        (source, problem_id),
    ).fetchone() is not None


def _recalc_sm2_for_pairs(con, pairs):
    """T19: recalcula sm2_state para cada (source, problem_id) en `pairs`,
    reproduciendo _replay_sm2 sobre el historial COMPLETO que queda
    (attempts WHERE run_id IS NOT NULL), igual que recalc_sm2.py (T17). Debe
    llamarse DENTRO de la misma transaccion que el borrado de runs que la
    origina (atomicidad: si el recalculo fallara, el borrado no debe quedar
    a medias).

    SB1 (dic. 2026, sustituye el criterio original de T19): si un par se
    queda sin ningun attempt con run_id IS NOT NULL tras el borrado, su fila
    de sm2_state se BORRA (el problema sale de Review y vuelve a contar como
    no visto para SM-2) y se deja un tombstone para propagarlo al resto de
    dispositivos. Antes se dejaba intacta y quedaba como "sm2_state sin
    ningun attempt de run" (check 13n del audit).

    SB2 (dic. 2026): el borrado se aplica tambien si solo le quedan attempts
    de sesiones de Review (ningun run de estudio): ver STUDY_ATTEMPT_SQL. Si
    queda algun run de estudio, el replay sigue usando TODO el historial de
    run, Review incluido (sin cambios).

    Filtro anti-churn (igual que recalc_sm2.py): due_date solo se re-sortea
    si repetitions/interval/easiness cambian de verdad respecto al valor ya
    guardado; si no, se deja la fila tal cual (evita barajar fechas de
    repaso que nunca estuvieron mal solo porque el jitter aleatorio dio un
    numero distinto)."""
    rng = random.Random()
    now = now_iso()
    for source, problem_id in pairs:
        rows = con.execute(
            """SELECT result, created_at FROM attempts
               WHERE source=? AND problem_id=? AND run_id IS NOT NULL
               ORDER BY created_at ASC, id ASC""",
            (source, problem_id),
        ).fetchall()
        if not rows or not _has_study_run_attempt(con, source, problem_id):
            _delete_sm2_with_tombstone(con, source, problem_id, now)  # SB1 / SB2
            continue

        results = [r["result"] for r in rows]
        # T19: aproximacion UTC (created_at[:10]), igual que recalc_sm2.py --
        # el margen de error frente a la fecha local exacta es insignificante
        # frente a intervalos de 6+ dias.
        last_date = rows[-1]["created_at"][:10]

        interval, easiness, repetitions, days_until_due = _replay_sm2(
            results, [r["created_at"] for r in rows], rng.random)
        # T19: el ancla de due_date es la fecha del ULTIMO intento real que
        # queda, no "hoy" (recalc_sm2.py documenta que anclar en "hoy" fue un
        # bug real detectado antes).
        anchor = datetime.strptime(last_date, "%Y-%m-%d")
        due_date = (anchor + timedelta(days=round(days_until_due))).strftime("%Y-%m-%d")

        current = con.execute(
            "SELECT due_date, interval, easiness, repetitions FROM sm2_state WHERE source=? AND problem_id=?",
            (source, problem_id),
        ).fetchone()

        needs_fix = (
            current is None
            or current["repetitions"] != repetitions
            or abs((current["interval"] or 0) - interval) > 0.01
            or abs((current["easiness"] or 0) - easiness) > 0.001
        )
        if not needs_fix:
            continue

        con.execute(
            """INSERT INTO sm2_state (source, problem_id, due_date, interval, easiness, repetitions, updated_at)
               VALUES (?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT(source, problem_id) DO UPDATE SET
                   due_date=excluded.due_date, interval=excluded.interval,
                   easiness=excluded.easiness, repetitions=excluded.repetitions,
                   updated_at=excluded.updated_at""",
            (source, problem_id, due_date, interval, easiness, repetitions, now),
        )


# ─────────────────────────────────────────────────────────────────────────────
# T20: Auditoría de integridad — GET /db/audit
#
# Solo lectura: el handler abre su PROPIA conexión en modo ro (file:...?mode=ro,
# nunca db_connect) y run_audit solo ejecuta SELECT/PRAGMA. Reutiliza
# _replay_sm2 (T17/T19) para verificar sm2_state contra el historial real de
# attempts de run, de modo que auditor y código de producción no puedan
# divergir. Corre bajo DB_LOCK vía _dispatch como cualquier ruta (decisión T20).
#
# Severidades: ERROR (inconsistencia real), WARNING (anomalía probablemente
# histórica o ventana de sync), INFO (diagnóstico, no es fallo), PASS (sin
# hallazgos), SKIP (check omitido por parámetro).

_AUDIT_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_AUDIT_ISO_RE = re.compile(r"^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}")
_AUDIT_RUN_STATUS = ("open", "closed")
# 'review' es un tipo REAL creado por startReview() en el cliente (corrección
# T20 sobre el spec original, que solo listaba chapter/collection/virtual).
_AUDIT_RUN_TYPES = ("chapter", "collection", "virtual", "review", "new")   # new (FC22): solo los problemas nuevos de un capítulo; no cuenta para su %


def _audit_has_table(con, name):
    return bool(
        con.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)
        ).fetchone()
    )


def run_audit(con, limit=20, skip_integrity=False):
    """T20: ejecuta todas las comprobaciones de integridad y devuelve un dict
    JSON-able. `con` debe ser una conexión de SOLO LECTURA. `limit` acota los
    ejemplos por check (None = todos, modo verbose). Los ejemplos se diseñan
    autosuficientes: deben bastar para diagnosticar sin volver a la BD."""
    t_all = time.perf_counter()
    checks = []

    def _ms(t):
        return round((time.perf_counter() - t) * 1000.0, 1)

    def add(check_id, section, title, findings, severity, note="", t=None, skipped=False):
        entry = {
            "id": check_id,
            "section": section,
            "title": title,
            "severity": "SKIP" if skipped else (severity if findings else "PASS"),
            "count": len(findings),
            "examples": findings if limit is None else findings[:limit],
            "note": note,
            "elapsed_ms": _ms(t) if t is not None else 0.0,
        }
        checks.append(entry)
        return entry

    def q(sql, params=()):
        return [dict(r) for r in con.execute(sql, params).fetchall()]

    has_collections = _audit_has_table(con, "collections")

    # ── [DB] integridad física ──
    t = time.perf_counter()
    if skip_integrity:
        add("A1", "DB", "PRAGMA integrity_check", [], "ERROR",
            note="omitido (skip_integrity=1)", t=t, skipped=True)
    else:
        rows = [r[0] for r in con.execute("PRAGMA integrity_check").fetchall()]
        bad = [] if rows == ["ok"] else [{"detail": r} for r in rows]
        add("A1", "DB", "PRAGMA integrity_check", bad, "ERROR",
            note="corrupción física del fichero SQLite", t=t)

    t = time.perf_counter()
    fk = q("PRAGMA foreign_key_check")
    add("A2", "DB", "PRAGMA foreign_key_check", fk, "ERROR",
        note="violaciones de claves foráneas declaradas en el esquema", t=t)

    # ── [PROBLEMS] ──
    if has_collections:
        t = time.perf_counter()
        rows = q("""SELECT p.source, p.set_id, COUNT(*) AS problems
                    FROM problems p LEFT JOIN collections c
                      ON c.source=p.source AND c.set_id=p.set_id
                    WHERE c.set_id IS NULL GROUP BY p.source, p.set_id""")
        add(20, "PROBLEMS", "problems(source,set_id) sin collection", rows, "ERROR", t=t)

    t = time.perf_counter()
    rows = q("""SELECT p.source, p.problem_id, p.chapter_id
                FROM problems p LEFT JOIN chapters ch ON ch.id=p.chapter_id
                WHERE p.chapter_id IS NOT NULL AND ch.id IS NULL""")
    add(19, "PROBLEMS", "problems.chapter_id sin chapter", rows, "ERROR", t=t)

    t = time.perf_counter()
    rows = q("SELECT source, problem_id, hidden FROM problems WHERE hidden NOT IN (0,1)")
    add("A3", "PROBLEMS", "problems.hidden fuera de {0,1} en servidor", rows, "ERROR",
        note="hidden=2 es estado transitorio SOLO de cliente (T13); en servidor indica bug de sync", t=t)

    # ── [CHAPTERS] ──
    if has_collections:
        t = time.perf_counter()
        rows = q("""SELECT ch.id, ch.source, ch.set_id, ch.chapter_num
                    FROM chapters ch LEFT JOIN collections c
                      ON c.source=ch.source AND c.set_id=ch.set_id
                    WHERE c.set_id IS NULL""")
        add("19b", "CHAPTERS", "chapters(source,set_id) sin collection", rows, "ERROR", t=t)

    t = time.perf_counter()
    rows = q("SELECT id, source, set_id, chapter_num, mostrar FROM chapters WHERE mostrar NOT IN (0,1)")
    add("A4", "CHAPTERS", "chapters.mostrar fuera de {0,1}", rows, "ERROR", t=t)

    # ── [ATTEMPTS] ──
    t = time.perf_counter()
    rows = q("""SELECT a.source, a.problem_id, COUNT(*) AS attempts
                FROM attempts a LEFT JOIN problems p
                  ON p.source=a.source AND p.problem_id=a.problem_id
                WHERE p.problem_id IS NULL GROUP BY a.source, a.problem_id""")
    add(1, "ATTEMPTS", "attempts sin problem", rows, "WARNING",
        note="pueden ser históricos de problemas eliminados de la BD; hidden=1 NO produce esto (la fila sigue en problems)", t=t)

    t = time.perf_counter()
    rows = q("""SELECT a.id, a.source, a.problem_id, a.run_id, a.result, a.created_at
                FROM attempts a LEFT JOIN runs r ON r.id=a.run_id
                WHERE a.run_id IS NOT NULL AND r.id IS NULL""")
    add(4, "ATTEMPTS", "attempts de run sin run", rows, "ERROR",
        note="T18 desvincula (run_id=NULL) al borrar runs, así que esto no debería existir", t=t)

    t = time.perf_counter()
    rows = q("""SELECT a.id, a.source, a.problem_id, a.run_id, a.result, a.created_at
                FROM attempts a JOIN runs r ON r.id=a.run_id
                LEFT JOIN run_items ri ON ri.run_id=a.run_id
                  AND ri.source=a.source AND ri.problem_id=a.problem_id
                WHERE ri.run_id IS NULL""")
    add(5, "ATTEMPTS", "attempt de run sin run_item correspondiente", rows, "ERROR",
        note="T20.1: posible cicatriz de colisión de ids pre-fix: el run referido puede no ser el run real del attempt (p.ej. source distinto). Reparable con repair_t21.py", t=t)

    t = time.perf_counter()
    rows = q("""SELECT id, source, problem_id, run_id, result, created_at
                FROM attempts WHERE result NOT IN ('correct','wrong')""")
    add("A5", "ATTEMPTS", "attempts.result fuera de {'correct','wrong'}", rows, "ERROR",
        note="detectaría filas legacy con 1/0 (el comentario del esquema es engañoso: los datos reales son TEXT)", t=t)

    t = time.perf_counter()
    bad_dates = []
    for r in con.execute("SELECT id, source, problem_id, created_at FROM attempts"):
        ca = r["created_at"]
        if not ca or not _AUDIT_ISO_RE.match(str(ca)):
            bad_dates.append(dict(r))
    add("A6", "ATTEMPTS", "attempts.created_at vacío o con formato inválido", bad_dates, "WARNING", t=t)

    t = time.perf_counter()
    rows = q("""SELECT uuid, COUNT(*) AS n, GROUP_CONCAT(id) AS ids FROM attempts
                WHERE uuid IS NOT NULL GROUP BY uuid HAVING n > 1""")
    add("17a", "UUIDS", "attempts.uuid duplicado", rows, "ERROR",
        note="el índice único parcial idx_attempts_uuid debería impedirlo", t=t)

    # ── [RUNS] ──
    t = time.perf_counter()
    ph_s = ",".join("?" * len(_AUDIT_RUN_STATUS))
    rows = q("SELECT id, uuid, type, status, started_at FROM runs WHERE status NOT IN (%s)" % ph_s,
             _AUDIT_RUN_STATUS)
    add("9a", "RUNS", "runs.status con valor inesperado", rows, "ERROR",
        note="valores conocidos: open, closed", t=t)

    t = time.perf_counter()
    ph_t = ",".join("?" * len(_AUDIT_RUN_TYPES))
    rows = q("SELECT id, uuid, type, status, started_at FROM runs WHERE type NOT IN (%s)" % ph_t,
             _AUDIT_RUN_TYPES)
    add("9b", "RUNS", "runs.type con valor inesperado", rows, "WARNING",
        note="valores conocidos: chapter, collection, virtual, review, new", t=t)

    t = time.perf_counter()
    rows = q("""SELECT id, uuid, type, status, started_at, closed_at FROM runs
                WHERE status='closed' AND (closed_at IS NULL OR closed_at='')""")
    add("9c", "RUNS", "run closed sin closed_at", rows, "ERROR", t=t)

    t = time.perf_counter()
    rows = q("""SELECT id, uuid, type, status, started_at, closed_at FROM runs
                WHERE status='open' AND closed_at IS NOT NULL""")
    add("9d", "RUNS", "run open con closed_at", rows, "WARNING", t=t)

    t = time.perf_counter()
    mism = q("""SELECT r.id, r.uuid, r.type, r.status, r.total, r.done,
                       COUNT(ri.run_id) AS run_items
                FROM runs r LEFT JOIN run_items ri ON ri.run_id=r.id
                GROUP BY r.id HAVING r.total <> COUNT(ri.run_id)""")
    add(7, "RUNS", "runs.total ≠ COUNT(run_items) (runs no-review)",
        [m for m in mism if m["type"] != "review"], "ERROR", t=t)
    add("7r", "RUNS", "runs.total ≠ COUNT(run_items) (runs de review)",
        [m for m in mism if m["type"] == "review"], "WARNING",
        note="los run_items de reviews pre-T19 se crearon retroactivamente desde attempts: reviews parciales pueden tener menos items que total", t=t)

    t = time.perf_counter()
    rows = q("""SELECT r.id, r.uuid, r.type, r.status, r.total, r.done,
                       SUM(CASE WHEN ri.result IS NOT NULL THEN 1 ELSE 0 END) AS answered
                FROM runs r LEFT JOIN run_items ri ON ri.run_id=r.id
                GROUP BY r.id
                HAVING r.done <> SUM(CASE WHEN ri.result IS NOT NULL THEN 1 ELSE 0 END)""")
    add(8, "RUNS", "runs.done ≠ run_items contestados", rows, "WARNING",
        note="un run parcial (done<total) es VÁLIDO; esto compara done contra items con result", t=t)

    t = time.perf_counter()
    rows = q("SELECT id, uuid, type, status, total, done FROM runs WHERE done > total")
    add("A8", "RUNS", "runs.done > runs.total", rows, "WARNING",
        note="bug histórico T4/3.8 (reviews con total=0); filas antiguas pueden persistir", t=t)

    t = time.perf_counter()
    bad_dates = []
    for r in con.execute("SELECT id, uuid, type, started_at, closed_at FROM runs"):
        sa, ca = r["started_at"], r["closed_at"]
        if not sa or not _AUDIT_ISO_RE.match(str(sa)):
            d = dict(r); d["campo"] = "started_at"; bad_dates.append(d)
        if ca is not None and not _AUDIT_ISO_RE.match(str(ca)):
            d = dict(r); d["campo"] = "closed_at"; bad_dates.append(d)
    add("A6r", "RUNS", "runs.started_at/closed_at con formato inválido", bad_dates, "WARNING", t=t)

    t = time.perf_counter()
    rows = q("""SELECT uuid, COUNT(*) AS n, GROUP_CONCAT(id) AS ids FROM runs
                WHERE uuid IS NOT NULL GROUP BY uuid HAVING n > 1""")
    add("17b", "UUIDS", "runs.uuid duplicado", rows, "ERROR",
        note="el índice único parcial idx_runs_uuid debería impedirlo", t=t)

    t = time.perf_counter()
    a_no = con.execute("SELECT COUNT(*) FROM attempts WHERE uuid IS NULL").fetchone()[0]
    r_no = con.execute("SELECT COUNT(*) FROM runs WHERE uuid IS NULL").fetchone()[0]
    inf = [{"attempts_sin_uuid": a_no, "runs_sin_uuid": r_no}] if (a_no or r_no) else []
    add("A7", "UUIDS", "filas legacy sin uuid", inf, "INFO",
        note="anteriores al sync por uuid; no es un fallo, solo inventario", t=t)

    # ── [RUN_ITEMS] ──
    t = time.perf_counter()
    rows = q("""SELECT ri.run_id, ri.source, ri.problem_id, ri.result
                FROM run_items ri LEFT JOIN runs r ON r.id=ri.run_id
                WHERE r.id IS NULL""")
    add(2, "RUN_ITEMS", "run_items sin run", rows, "ERROR", t=t)

    t = time.perf_counter()
    rows = q("""SELECT ri.run_id, ri.source, ri.problem_id, ri.result
                FROM run_items ri LEFT JOIN problems p
                  ON p.source=ri.source AND p.problem_id=ri.problem_id
                WHERE p.problem_id IS NULL""")
    add(3, "RUN_ITEMS", "run_items sin problem", rows, "WARNING",
        note="pueden ser históricos de problemas eliminados", t=t)

    t = time.perf_counter()
    rows = q("""SELECT ri.run_id, ri.source, ri.problem_id, ri.result,
                       EXISTS(SELECT 1 FROM attempts ax WHERE ax.source=ri.source
                              AND ax.problem_id=ri.problem_id) AS attempt_elsewhere
                FROM run_items ri LEFT JOIN attempts a ON a.run_id=ri.run_id
                  AND a.source=ri.source AND a.problem_id=ri.problem_id
                WHERE ri.result IS NOT NULL AND a.id IS NULL""")
    add(6, "RUN_ITEMS", "run_item contestado sin attempt en NINGUNA parte",
        [r for r in rows if not r["attempt_elsewhere"]], "ERROR",
        note="basta existencia; NO se exige 1:1. Esperado 0: indicaría pérdida real de historial", t=t)
    add("6c", "RUN_ITEMS", "run_item contestado cuyo attempt vive en OTRO run",
        [r for r in rows if r["attempt_elsewhere"]], "WARNING",
        note="T20.1: cicatriz de la colisión de ids de sync pre-fix (runs mayo-2026): el historial existe, colgado de otro run_id. Reparable con repair_t21.py")

    t = time.perf_counter()
    rows = q("""SELECT run_id, source, problem_id, result FROM run_items
                WHERE result IS NOT NULL AND result NOT IN ('correct','wrong')""")
    add("A9", "RUN_ITEMS", "run_items.result fuera de {NULL,'correct','wrong'}", rows, "ERROR", t=t)

    # ── [TAGS] (T23) ──
    if _audit_has_table(con, "problem_tags"):
        t = time.perf_counter()
        rows = q("""SELECT pt.source, pt.problem_id, pt.tag, pt.active FROM problem_tags pt
                    LEFT JOIN tags tg ON tg.tag = pt.tag COLLATE NOCASE WHERE tg.tag IS NULL""")
        add("T23a", "TAGS", "problem_tags.tag sin fila en tags (etiqueta huérfana)", rows, "ERROR",
            note="el push la auto-crea y el borrado exige in_use=0: indicaría edición manual", t=t)
        t = time.perf_counter()
        rows = q("""SELECT pt.source, pt.problem_id, pt.tag, pt.active FROM problem_tags pt
                    LEFT JOIN problems p ON p.source = pt.source AND CAST(p.problem_id AS TEXT) = pt.problem_id
                    WHERE p.source IS NULL""")
        add("T23b", "TAGS", "problem_tags apunta a un problem inexistente", rows, "WARNING",
            note="el push ignora problems desconocidos: indicaría borrado físico de problems", t=t)
        t = time.perf_counter()
        rows = q("SELECT source, problem_id, tag, active, updated_at FROM problem_tags WHERE active NOT IN (0,1)")
        add("T23c", "TAGS", "problem_tags.active fuera de {0,1}", rows, "ERROR", t=t)

    # ── [JOSEKI] (J2) ──
    if _audit_has_table(con, "joseki_sm2"):
        t = time.perf_counter()
        sosp_j = []
        for s in q("SELECT card_id, due_date, interval, easiness, repetitions, updated_at FROM joseki_sm2"):
            reasons = []
            if s["interval"] is None or s["interval"] < 0:
                reasons.append("interval < 0")
            if s["repetitions"] is None or s["repetitions"] < 0:
                reasons.append("repetitions < 0")
            if s["easiness"] is None or s["easiness"] < 1.3 - 1e-9:
                reasons.append("easiness < 1.3")
            if not s["due_date"] or not _AUDIT_DATE_RE.match(str(s["due_date"])):
                reasons.append("due_date vacío o inválido")
            if not s["updated_at"] or not _AUDIT_ISO_RE.match(str(s["updated_at"])):
                reasons.append("updated_at vacío o inválido")
            if reasons:
                s["reasons"] = reasons
                sosp_j.append(s)
        add("J2a", "JOSEKI", "valores sospechosos en joseki_sm2", sosp_j, "ERROR",
            note="mismos límites que el check 12 (el SM-2 de josekis es el mismo algoritmo)", t=t)
    if _audit_has_table(con, "joseki_attempts"):
        t = time.perf_counter()
        rows = q("""SELECT id, uuid, card_id, result, hint, created_at FROM joseki_attempts
                    WHERE result NOT IN ('correct','wrong') OR hint NOT IN (0,1)""")
        add("J2b", "JOSEKI", "joseki_attempts con result o hint fuera de dominio", rows, "ERROR",
            note="el push valida ambos campos: indicaría edición manual", t=t)
        if _audit_has_table(con, "joseki_sm2"):
            t = time.perf_counter()
            rows = q("""SELECT ja.card_id, COUNT(*) AS attempts, MAX(ja.created_at) AS last_attempt
                        FROM joseki_attempts ja LEFT JOIN joseki_sm2 js ON js.card_id = ja.card_id
                        WHERE js.card_id IS NULL GROUP BY ja.card_id""")
            add("J2c", "JOSEKI", "tarjeta con intentos y SIN joseki_sm2", rows, "WARNING",
                note="los intentos y el estado SM-2 viajan en pushes distintos: puede ser ventana de sync", t=t)

    # ── [AI_GAMES] (IA2) ──
    if _audit_has_table(con, "ai_games"):
        t = time.perf_counter()
        rows = q("""SELECT uuid, played_at, my_color, ai_level, handicap, rules, end_type, deleted FROM ai_games
                    WHERE my_color NOT IN ('B','W') OR rules NOT IN ('japanese','chinese')
                       OR end_type NOT IN ('passes','resign_me','resign_ai')
                       OR deleted NOT IN (0,1) OR handicap NOT BETWEEN -9 AND 9""")
        add("IA2a", "AI_GAMES", "ai_games con campos fuera de dominio", rows, "ERROR",
            note="el push valida todos estos campos: indicaría edición manual", t=t)
        t = time.perf_counter()
        rows = q("""SELECT uuid, played_at, end_type, score FROM ai_games
                    WHERE deleted = 0 AND ((end_type = 'resign_me' AND score >= 0)
                       OR (end_type = 'resign_ai' AND score <= 0))""")
        add("IA2b", "AI_GAMES", "abandono con score de signo contrario", rows, "WARNING",
            note="quien abandona pierde (WORKPLAN_IA): el cliente fuerza el signo; indicaría un cliente con bug", t=t)

    # ── [MY_GAMES] (FP1) ──
    if _audit_has_table(con, "my_games"):
        t = time.perf_counter()
        rows = q("""SELECT id, source, played_at, my_color, end_type, won, score, deleted FROM my_games
                    WHERE my_color NOT IN ('B','W') OR end_type NOT IN ('resign','time','score','other')
                       OR deleted NOT IN (0,1) OR analyze NOT IN (0,1) OR id NOT LIKE source || ':%'
                       OR (won IS NOT NULL AND won NOT IN (0,1))
                       OR (score IS NOT NULL AND (won IS NULL OR (score > 0) <> (won = 1)))""")
        add("FP1a", "MY_GAMES", "my_games con campos fuera de dominio o puntos que no cuadran con el resultado", rows, "ERROR",
            note="las filas las crea el servidor al bajarlas: indicaría un fallo de lectura o edición manual", t=t)
        t = time.perf_counter()
        rows = q("SELECT id, played_at, rules, komi, handicap, size, moves FROM my_games WHERE deleted = 0 AND analyze = 0")
        add("FP1b", "MY_GAMES", "partidas guardadas que no se analizan", rows, "WARNING",
            note="reglas, komi, handicap o tamaño que no se reconocen (fox_api.build_game)", t=t)

    # ── [GAME_REVIEWS] (RP1) ──
    if _audit_has_table(con, "game_reviews"):
        t = time.perf_counter()
        rows = q("""SELECT r.id, r.reviewed_at FROM game_reviews r
                    WHERE NOT EXISTS (SELECT 1 FROM my_games g WHERE g.id = r.id)
                      AND NOT EXISTS (SELECT 1 FROM ai_games g WHERE g.uuid = r.id)""")
        add("RP1a", "GAME_REVIEWS", "repasos de una partida que no existe", rows, "WARNING",
            note="puede ser ventana de sync: el repaso y la partida viajan por separado", t=t)

    # ── [GAME_ANALYSIS] (PC2) ──
    if _audit_has_table(con, "game_analysis"):
        t = time.perf_counter()
        rows = q("""SELECT r.id, r.created_at FROM game_analysis r
                    WHERE NOT EXISTS (SELECT 1 FROM my_games g WHERE g.id = r.id)
                      AND NOT EXISTS (SELECT 1 FROM ai_games g WHERE g.uuid = r.id)""")
        add("PC2a", "GAME_ANALYSIS", "análisis del PC de una partida que no existe", rows, "WARNING",
            note="el servidor solo los guarda de partidas que tiene: indicaría una edición manual", t=t)

    # ── [VIRTUAL] ──
    if _audit_has_table(con, "virtual_items"):
        t = time.perf_counter()
        rows = q("""SELECT vi.vc_id, vi.source, vi.problem_id
                    FROM virtual_items vi LEFT JOIN virtual_collections vc ON vc.id=vi.vc_id
                    WHERE vc.id IS NULL""")
        add("18a", "VIRTUAL", "virtual_items sin virtual_collection", rows, "ERROR", t=t)

        t = time.perf_counter()
        rows = q("""SELECT vi.vc_id, vi.source, vi.problem_id
                    FROM virtual_items vi LEFT JOIN problems p
                      ON p.source=vi.source AND p.problem_id=vi.problem_id
                    WHERE p.problem_id IS NULL""")
        add("18b", "VIRTUAL", "virtual_items sin problem", rows, "WARNING", t=t)

        t = time.perf_counter()
        rows = q("""SELECT r.id, r.uuid, r.vc_id, r.status, r.started_at
                    FROM runs r LEFT JOIN virtual_collections vc ON vc.id=r.vc_id
                    WHERE r.type='virtual' AND (r.vc_id IS NULL OR vc.id IS NULL)""")
        add("18c", "VIRTUAL", "run virtual sin vc_id válido", rows, "WARNING",
            note="la VC pudo borrarse después del run; no se asume regla no demostrada", t=t)

        t = time.perf_counter()
        rows = q("SELECT id, uuid, type, vc_id FROM runs WHERE type<>'virtual' AND vc_id IS NOT NULL")
        add("18d", "VIRTUAL", "run no-virtual con vc_id", rows, "INFO", t=t)

    # ── [SM2] preparación compartida: historial de attempts de run ──
    t_prep = time.perf_counter()
    attempts_by_key = {}
    for r in con.execute(
        """SELECT source, problem_id, result, created_at, id, run_id FROM attempts
           WHERE run_id IS NOT NULL ORDER BY created_at ASC, id ASC"""
    ):
        attempts_by_key.setdefault((r["source"], str(r["problem_id"])), []).append(
            {"created_at": r["created_at"], "result": r["result"], "run_id": r["run_id"]}
        )
    # SB2: claves con algun attempt en un run de estudio (no Review)
    study_keys = {(r["source"], str(r["problem_id"]).strip())
                  for r in con.execute(STUDY_ATTEMPT_SQL)}
    sm2_rows = q("SELECT source, problem_id, due_date, interval, easiness, repetitions, updated_at FROM sm2_state")
    sm2_keys = {(s["source"], str(s["problem_id"]).strip()) for s in sm2_rows}
    prep_ms = _ms(t_prep)

    # ── [SM2] ──
    t = time.perf_counter()
    faltan = []
    for r in con.execute(
        """SELECT p.source, p.problem_id FROM problems p
           JOIN chapters ch ON ch.id=p.chapter_id
           WHERE ch.mostrar=1 AND p.hidden=0"""
    ):
        key = (r["source"], str(r["problem_id"]))
        hist = attempts_by_key.get(key)
        if hist and key in study_keys and key not in sm2_keys:  # SB2: solo Review -> sin sm2 es correcto
            faltan.append({"source": r["source"], "problem_id": r["problem_id"],
                           "run_attempts": len(hist), "last_attempt": hist[-1]})
    add(10, "SM2", "problema activo con attempts de run de estudio y SIN sm2_state", faltan, "WARNING",
        note="POST /db/attempt no toca sm2_state (llega por sync del cliente): puede ser ventana de sync. Se usan attempts de RUN (Free no crea sm2); SB2: un problema con solo attempts de Review no debe tener sm2", t=t)

    t = time.perf_counter()
    rows = q("""SELECT source, problem_id, COUNT(*) AS n FROM sm2_state
                GROUP BY source, problem_id HAVING n > 1""")
    add("10b", "SM2", "sm2_state con más de una fila por (source,problem_id)", rows, "ERROR",
        note="el PRIMARY KEY debería impedirlo: si aparece, la BD está corrupta", t=t)

    t = time.perf_counter()
    # T20.2: el join SQL con CAST(... AS TEXT) impedía usar el índice (escaneo
    # cruzado, ~14 s en la BD real). Misma semántica en Python con un set de
    # claves: los ids de texto (p.ej. many_faces) casan igual, en milisegundos.
    prob_keys = {(r[0], str(r[1]).strip())
                 for r in con.execute("SELECT source, problem_id FROM problems")}
    rows = [{"source": s["source"], "problem_id": s["problem_id"],
             "repetitions": s["repetitions"], "interval": s["interval"],
             "due_date": s["due_date"], "updated_at": s["updated_at"]}
            for s in sm2_rows
            if (s["source"], str(s["problem_id"]).strip()) not in prob_keys]
    add(11, "SM2", "sm2_state sin problem", rows, "WARNING",
        note="T20.1: comparación como TEXT en ambos lados (fuentes con ids de texto, p.ej. many_faces, son válidas; el CAST a INTEGER original las marcaba huérfanas falsamente)", t=t)

    # SB1: un tombstone debe ganar a toda fila igual o anterior; si convive
    # con una, el borrado no se aplico o el guard del push fallo.
    t = time.perf_counter()
    rows = q("""SELECT s.source, s.problem_id, s.updated_at, t.deleted_at
                FROM sm2_state s JOIN sm2_tombstones t
                  ON t.source=s.source AND t.problem_id=s.problem_id
                WHERE s.updated_at <= t.deleted_at""")
    add("11t", "SM2", "sm2_state no posterior a su tombstone (borrado no aplicado)", rows, "ERROR",
        note="SB1: al borrar runs, el sm2_state de un problema sin historial de run se borra con tombstone; solo puede coexistir una fila MAS NUEVA que el tombstone", t=t)

    t = time.perf_counter()
    sospechosos = []
    for s in sm2_rows:
        reasons = []
        if s["interval"] is None or s["interval"] < 0:
            reasons.append("interval < 0")
        if s["repetitions"] is None or s["repetitions"] < 0:
            reasons.append("repetitions < 0")
        if s["easiness"] is None or s["easiness"] < 1.3 - 1e-9:
            reasons.append("easiness < 1.3")
        if not s["due_date"] or not _AUDIT_DATE_RE.match(str(s["due_date"])):
            reasons.append("due_date vacío o inválido")
        if not s["updated_at"] or not _AUDIT_ISO_RE.match(str(s["updated_at"])):
            reasons.append("updated_at vacío o inválido")
        if reasons:
            d = dict(s); d["reasons"] = reasons; sospechosos.append(d)
    add(12, "SM2", "valores sospechosos en sm2_state", sospechosos, "ERROR",
        note="límites del propio algoritmo: easiness nunca baja de 1.3, interval/repetitions nunca negativos", t=t)

    # ── [REPETITIONS] reconstrucción con _replay_sm2 REAL ──
    t = time.perf_counter()
    hist_cap = None if limit is None else 50

    def _hist_view(hist):
        if hist_cap is not None and len(hist) > hist_cap:
            return {"attempt_history": hist[-hist_cap:], "history_truncated": True,
                    "history_total": len(hist)}
        return {"attempt_history": hist, "history_truncated": False,
                "history_total": len(hist)}

    err_reps, warn_ties, warn_ie, info_sin_hist = [], [], [], []
    diag_wrong_pos, diag_correct_cero = [], []
    for s in sm2_rows:
        key = (s["source"], str(s["problem_id"]).strip())
        hist = attempts_by_key.get(key)
        stored = {"repetitions": s["repetitions"], "interval": s["interval"],
                  "easiness": s["easiness"], "due_date": s["due_date"],
                  "updated_at": s["updated_at"]}
        if not hist or key not in study_keys:  # SB2: sin run de estudio (solo Review o nada)
            info_sin_hist.append({"source": s["source"], "problem_id": s["problem_id"],
                                  "stored": stored, "review_attempts": len(hist or [])})
            continue
        results = [h["result"] for h in hist]
        rng = random.Random(0)  # el jitter solo afecta a due_date, que no se compara
        interval, easiness, repetitions, _ = _replay_sm2(results, [h["created_at"] for h in hist], rng.random)
        recon = {"repetitions": repetitions, "interval": interval, "easiness": easiness}
        # Desempate created_at+id: los ids del SERVIDOR se asignan en orden de
        # push y pueden diferir del orden local si dos attempts comparten
        # timestamp con resultados distintos -> el replay no es concluyente.
        ts_seen, ties = {}, False
        for h in hist:
            prev = ts_seen.get(h["created_at"])
            if prev is not None and prev != h["result"]:
                ties = True
                break
            ts_seen[h["created_at"]] = h["result"]
        base = {"source": s["source"], "problem_id": s["problem_id"],
                "stored": stored, "reconstructed": recon}
        base.update(_hist_view(hist))
        if s["repetitions"] != repetitions:
            base["timestamp_ties"] = ties
            (warn_ties if ties else err_reps).append(base)
        elif (abs((s["interval"] or 0) - interval) > 0.01
              or abs((s["easiness"] or 0) - easiness) > 0.001):
            base["note"] = "repetitions coincide; difieren interval/easiness"
            warn_ie.append(base)
        # Check 14: diagnóstico del último attempt relevante
        last = hist[-1]
        d14 = {"source": s["source"], "problem_id": s["problem_id"],
               "last_attempt": last, "sm2_updated_at": s["updated_at"],
               "repetitions": s["repetitions"]}
        if last["result"] == "wrong" and (s["repetitions"] or 0) > 0:
            diag_wrong_pos.append(d14)
        elif last["result"] == "correct" and (s["repetitions"] or 0) == 0:
            diag_correct_cero.append(d14)
    add(13, "REPETITIONS", "repetitions ≠ reconstrucción del historial", err_reps, "ERROR",
        note="reconstruido con _replay_sm2 REAL sobre attempts con run_id, orden created_at ASC, id ASC; racha, NO recuento total. elapsed incluye la preparación compartida (%.1f ms)" % prep_ms, t=t)
    add("13t", "REPETITIONS", "repetitions ≠ reconstrucción, con empates de timestamp", warn_ties, "WARNING",
        note="hay attempts con el mismo created_at y distinto result: el orden por id de servidor puede diferir del orden local real")
    add("13i", "REPETITIONS", "interval/easiness ≠ reconstrucción (repetitions coincide)", warn_ie, "WARNING",
        note="tolerancias 0.01/0.001 (las de _recalc_sm2_for_pairs); legado pre-T16 posible si recalc_sm2 no visitó la fila")
    add("13n", "REPETITIONS", "sm2_state sin ningún attempt de run de estudio (solo Review o nada)", info_sin_hist, "INFO",
        note="desde SB1/SB2 el borrado de runs elimina estas filas (con tombstone); lo que quede es herencia anterior: limpiar con tools/purge_orphan_sm2.py")
    add("14a", "REPETITIONS", "último attempt = wrong con repetitions > 0", diag_wrong_pos, "WARNING",
        note="diagnóstico del spec; si el check 13 coincide, no debería aparecer")
    add("14b", "REPETITIONS", "último attempt = correct con repetitions = 0", diag_correct_cero, "INFO",
        note="diagnóstico del spec; si el check 13 coincide, no debería aparecer")

    # ── [LONG_INTERVALS] ──
    t = time.perf_counter()
    largos = []
    for s in sorted((x for x in sm2_rows if (x["interval"] or 0) >= 90),
                    key=lambda x: -(x["interval"] or 0)):
        key = (s["source"], str(s["problem_id"]).strip())
        hist = attempts_by_key.get(key, [])
        d = {"source": s["source"], "problem_id": s["problem_id"],
             "repetitions": s["repetitions"], "interval": s["interval"],
             "easiness": s["easiness"], "due_date": s["due_date"],
             "updated_at": s["updated_at"],
             "last_attempt": hist[-1] if hist else None}
        d.update(_hist_view(hist))
        largos.append(d)
    add(15, "LONG_INTERVALS", "sm2_state con interval >= 90 (investigación, no error)", largos, "INFO",
        note="un intervalo largo puede ser correcto si la secuencia de aciertos lo justifica; se incluye el historial (check 16) para poder verificarlo a mano", t=t)

    # ── Resumen ──
    n_err = sum(1 for c in checks if c["severity"] == "ERROR")
    n_warn = sum(1 for c in checks if c["severity"] == "WARNING")
    n_info = sum(1 for c in checks if c["severity"] == "INFO")
    n_pass = sum(1 for c in checks if c["severity"] == "PASS")
    return {
        "generated_at": now_iso(),
        "elapsed_ms": _ms(t_all),
        "limit_per_check": limit,
        "checks": checks,
        "summary": {"errors": n_err, "warnings": n_warn, "info": n_info,
                    "pass": n_pass, "checks_total": len(checks)},
        "ok": n_err == 0,
    }


def handle_get_audit(qs):
    """T20: GET /db/audit[?verbose=1][&skip_integrity=1]. Auditoría de
    integridad de solo lectura. Abre su propia conexión en modo ro: aunque
    hubiera un bug, escribir es físicamente imposible."""
    verbose = qs.get("verbose", ["0"])[0] == "1"
    skip_integrity = qs.get("skip_integrity", ["0"])[0] == "1"
    summary_only = qs.get("summary", ["0"])[0] == "1"
    check_filter = qs.get("check", [""])[0].strip()
    if not os.path.isfile(DB_PATH):
        return {"error": "db not found"}, 500
    con = sqlite3.connect("file:%s?mode=ro" % DB_PATH, uri=True)
    con.row_factory = sqlite3.Row
    try:
        report = run_audit(con, limit=None if verbose else 20,
                           skip_integrity=skip_integrity)
    finally:
        con.close()
    # T20.1: ?check=6,11 filtra los checks devueltos (el summary global no cambia);
    # ?summary=1 vacía los ejemplos para una vista de panorama ligera.
    if check_filter:
        wanted = {c.strip() for c in check_filter.split(",") if c.strip()}
        report["checks"] = [c for c in report["checks"] if str(c["id"]) in wanted]
    if summary_only:
        for c in report["checks"]:
            c["examples"] = []
    report["db_path"] = DB_PATH
    report["verbose"] = verbose
    report["summary_only"] = summary_only
    return report


def db_connect():
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("PRAGMA foreign_keys=ON")
    return con


def now_iso():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def rows_to_list(rows):
    return [dict(r) for r in rows]


# ── Migration ────────────────────────────────────────────────────────────────


def _migrate_v2_hidden(con):
    """T13: schema v2 — borrado lógico de problemas (columna problems.hidden).

    hidden=0 (default) => visible; hidden=1 => oculto en toda la app sin
    borrar attempts/sm2_state/run_items. Idempotente (PRAGMA table_info).
    """
    cols_p = [r[1] for r in con.execute("PRAGMA table_info(problems)").fetchall()]
    if "hidden" not in cols_p:
        con.execute(
            "ALTER TABLE problems ADD COLUMN hidden INTEGER NOT NULL DEFAULT 0"
        )
        log.info("[migrate] Columna hidden añadida a problems.")
    con.execute("PRAGMA user_version = 2")  # T13: sellar la version
    con.commit()
    log.info("[migrate] Migraciones completadas (schema_version=2).")
    _migrate_v3_tags(con)  # T23: encadenar v3


def _migrate_v3_tags(con):
    """T23: schema v3 — etiquetas de problemas.

    tags: dominio global (clave = texto, case-insensitive).
    problem_tags: asignaciones con LWW por updated_at (active 0/1; el 0 es
    un tombstone que propaga la retirada entre dispositivos). Idempotente.
    """
    con.execute(
        "CREATE TABLE IF NOT EXISTS tags (tag TEXT PRIMARY KEY COLLATE NOCASE, created_at TEXT NOT NULL)"
    )
    con.execute(
        """CREATE TABLE IF NOT EXISTS problem_tags (
            source TEXT NOT NULL, problem_id TEXT NOT NULL,
            tag TEXT NOT NULL COLLATE NOCASE,
            active INTEGER NOT NULL DEFAULT 1, updated_at TEXT NOT NULL,
            PRIMARY KEY (source, problem_id, tag))"""
    )
    con.execute(
        "CREATE INDEX IF NOT EXISTS idx_problem_tags_updated ON problem_tags(updated_at)"
    )
    con.execute("PRAGMA user_version = 3")  # T23: sellar la version
    con.commit()
    log.info("[migrate] Migraciones completadas (schema_version=3).")
    _migrate_v4_joseki(con)  # J2: encadenar v4


def _migrate_v4_joseki(con):
    """J2: schema v4 — progreso de josekis (REQUISITOS_JOSEKI.md J-52..J-54).

    Solo PROGRESO: el contenido (árbol y tarjetas) vive en joseki/*.json y no
    entra en la BD. joseki_sm2 se sincroniza con LWW por updated_at (igual
    que sm2_state); joseki_attempts es historial con dedupe por uuid.
    Nunca se borran filas: una card_id que ya no está en ningún JSON se
    considera archivada en el cliente (J-15). Idempotente.
    """
    con.execute(
        """CREATE TABLE IF NOT EXISTS joseki_sm2 (
            card_id     TEXT PRIMARY KEY,
            due_date    TEXT NOT NULL,
            interval    REAL NOT NULL DEFAULT 6,
            easiness    REAL NOT NULL DEFAULT 2.5,
            repetitions INTEGER NOT NULL DEFAULT 0,
            updated_at  TEXT NOT NULL)"""
    )
    con.execute(
        "CREATE INDEX IF NOT EXISTS idx_joseki_sm2_updated ON joseki_sm2(updated_at)"
    )
    con.execute(
        """CREATE TABLE IF NOT EXISTS joseki_attempts (
            id         INTEGER PRIMARY KEY AUTOINCREMENT,
            uuid       TEXT NOT NULL UNIQUE,
            card_id    TEXT NOT NULL,
            result     TEXT NOT NULL,
            hint       INTEGER NOT NULL DEFAULT 0,
            time_ms    INTEGER,
            created_at TEXT NOT NULL)"""
    )
    con.execute(
        "CREATE INDEX IF NOT EXISTS idx_joseki_attempts_card ON joseki_attempts(card_id, created_at)"
    )
    con.execute("PRAGMA user_version = 4")  # J2: sellar la version
    con.commit()
    log.info("[migrate] Migraciones completadas (schema_version=4).")
    _migrate_v5_focus(con)  # FC1: encadenar v5


def _migrate_v5_focus(con):
    """FC1: schema v5 — sección Focus (REQUISITOS_FOCUS.md + decisiones técnicas).

    focus / focus_chapters / focus_sessions se sincronizan con LWW por
    updated_at (igual que problem_tags). Nunca se borran filas: focus.deleted,
    focus.archived y focus_chapters.active son flags que viajan por LWW.
    attempts.session_uuid vincula un intento a su sesión de Focus (NULL en
    todos los intentos anteriores y en Runs/Review/Free). Idempotente.
    """
    cols_a = [r[1] for r in con.execute("PRAGMA table_info(attempts)").fetchall()]
    if "session_uuid" not in cols_a:
        con.execute("ALTER TABLE attempts ADD COLUMN session_uuid TEXT")
        log.info("[migrate] Columna session_uuid añadida a attempts.")
    con.execute(
        "CREATE INDEX IF NOT EXISTS idx_attempts_session ON attempts(session_uuid) WHERE session_uuid IS NOT NULL"
    )
    con.execute(
        """CREATE TABLE IF NOT EXISTS focus (
            uuid       TEXT PRIMARY KEY,
            name       TEXT NOT NULL,
            archived   INTEGER NOT NULL DEFAULT 0,
            deleted    INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL)"""
    )
    con.execute(
        """CREATE TABLE IF NOT EXISTS focus_chapters (
            focus_uuid TEXT NOT NULL,
            chapter_id INTEGER NOT NULL,
            promoted   INTEGER NOT NULL DEFAULT 0,
            active     INTEGER NOT NULL DEFAULT 1,
            updated_at TEXT NOT NULL,
            PRIMARY KEY (focus_uuid, chapter_id))"""
    )
    con.execute(
        """CREATE TABLE IF NOT EXISTS focus_sessions (
            uuid       TEXT PRIMARY KEY,
            focus_uuid TEXT NOT NULL,
            started_at TEXT NOT NULL,
            ended_at   TEXT,
            completed  INTEGER NOT NULL DEFAULT 0,
            updated_at TEXT NOT NULL)"""
    )
    for t in ("focus", "focus_chapters", "focus_sessions"):
        con.execute(f"CREATE INDEX IF NOT EXISTS idx_{t}_updated ON {t}(updated_at)")
    con.execute("PRAGMA user_version = 5")  # FC1: sellar la version
    con.commit()
    log.info("[migrate] Migraciones completadas (schema_version=5).")
    _migrate_v6_ai_games(con)  # IA2: encadenar v6


def _migrate_v6_ai_games(con):
    """IA2: schema v6 — partidas terminadas contra la IA (WORKPLAN_IA.md).

    LWW por updated_at; el borrado es lógico (deleted=1 viaja por LWW).
    server_at es SOLO del servidor: hora (del servidor) de la última escritura
    aceptada, y es el cursor del pull. No se usa updated_at como cursor porque
    una partida terminada offline llega con un updated_at anterior al cursor
    de los demás dispositivos y se la saltarían. Idempotente.
    """
    con.execute(
        """CREATE TABLE IF NOT EXISTS ai_games (
            uuid       TEXT PRIMARY KEY,
            played_at  TEXT NOT NULL,
            my_color   TEXT NOT NULL,
            ai_level   TEXT NOT NULL,
            model      TEXT NOT NULL,
            handicap   INTEGER NOT NULL,
            rules      TEXT NOT NULL,
            komi       REAL NOT NULL,
            end_type   TEXT NOT NULL,
            score      REAL NOT NULL,
            sgf        TEXT NOT NULL,
            deleted    INTEGER NOT NULL DEFAULT 0,
            updated_at TEXT NOT NULL,
            server_at  TEXT NOT NULL)"""
    )
    con.execute("CREATE INDEX IF NOT EXISTS idx_ai_games_server_at ON ai_games(server_at)")
    con.execute("PRAGMA user_version = 6")  # IA2: sellar la version
    con.commit()
    log.info("[migrate] Migraciones completadas (schema_version=6).")
    _migrate_v7_ai_cache(con)  # AN3: encadenar v7


def _migrate_v7_ai_cache(con):
    """AN3: schema v7 — caché de análisis de KataGo (solo servidor, no se sincroniza).

    Genérica a propósito (WORKPLAN_IA, AN3): cada fila es un resultado identificado por
    'key' = hash de (versión de la caché, modelo, tipo, posición, parámetros). 'kind' dice
    qué es (p. ej. 'pos_eval' para la gráfica, 'analyze' para 🔍; en el futuro, el análisis
    por niveles del modelo humano) y 'params' guarda los parámetros legibles. Idempotente.
    """
    con.execute(
        """CREATE TABLE IF NOT EXISTS ai_analysis_cache (
            key        TEXT PRIMARY KEY,
            kind       TEXT NOT NULL,
            params     TEXT NOT NULL,
            result     TEXT NOT NULL,
            created_at TEXT NOT NULL)"""
    )
    con.execute("PRAGMA user_version = 7")  # AN3: sellar la version
    con.commit()
    log.info("[migrate] Migraciones completadas (schema_version=7).")
    _migrate_v8_sm2_tombstones(con)  # SB1: encadenar v8


def _migrate_v8_sm2_tombstones(con):
    """SB1: schema v8 — tombstones de sm2_state. Al borrar runs, un problema
    que se queda sin ningun attempt de run pierde su sm2_state (sale de
    Review); el tombstone propaga ese borrado al resto de dispositivos via
    /sync/sm2/pull y bloquea en /sync/sm2/push que una copia vieja lo
    resucite (LWW: gana lo mas reciente, borrado o estado). Idempotente.
    """
    con.execute(
        """CREATE TABLE IF NOT EXISTS sm2_tombstones (
            source      TEXT NOT NULL,
            problem_id  TEXT NOT NULL,
            deleted_at  TEXT NOT NULL,
            PRIMARY KEY (source, problem_id))"""
    )
    con.execute("CREATE INDEX IF NOT EXISTS idx_sm2_tomb_deleted ON sm2_tombstones(deleted_at)")
    con.execute("PRAGMA user_version = 8")  # SB1: sellar la version
    con.commit()
    log.info("[migrate] Migraciones completadas (schema_version=8).")
    _migrate_v9_my_games(con)  # FP1: encadenar v9


def _migrate_v9_my_games(con):
    """FP1: schema v9 — mis partidas en servidores de Go (WORKPLAN_PARTIDAS.md).

    my_games: una fila por partida de cualquier servidor ('source'); id = 'source:identificador'.
    Las crea solo el servidor; de la app llegan únicamente borrados lógicos (LWW por updated_at).
    server_at es el cursor del pull, como en ai_games. analyze = 0: se ve pero no se analiza.
    game_accounts: usuario en cada servidor y resultado de la última bajada. Idempotente.
    """
    con.execute(
        """CREATE TABLE IF NOT EXISTS my_games (
            id         TEXT PRIMARY KEY,
            source     TEXT NOT NULL,
            account    TEXT NOT NULL,
            played_at  TEXT NOT NULL,
            duration_s INTEGER,
            my_color   TEXT NOT NULL,
            my_rank    TEXT NOT NULL,
            opp_name   TEXT NOT NULL,
            opp_rank   TEXT NOT NULL,
            handicap   INTEGER NOT NULL,
            komi       REAL,
            rules      TEXT NOT NULL,
            won        INTEGER,
            score      REAL,
            end_type   TEXT NOT NULL,
            moves      INTEGER NOT NULL,
            size       INTEGER NOT NULL,
            ranked     INTEGER NOT NULL,
            analyze    INTEGER NOT NULL,
            sgf        TEXT NOT NULL,
            deleted    INTEGER NOT NULL DEFAULT 0,
            updated_at TEXT NOT NULL,
            server_at  TEXT NOT NULL)"""
    )
    con.execute("CREATE INDEX IF NOT EXISTS idx_my_games_server_at ON my_games(server_at)")
    con.execute(
        """CREATE TABLE IF NOT EXISTS game_accounts (
            source      TEXT PRIMARY KEY,
            account     TEXT NOT NULL,
            last_try_at TEXT,
            last_ok_at  TEXT,
            last_error  TEXT,
            last_new    INTEGER,
            auto_fails  INTEGER NOT NULL DEFAULT 0)"""
    )
    con.execute("PRAGMA user_version = 9")  # FP1: sellar la version
    con.commit()
    log.info("[migrate] Migraciones completadas (schema_version=9).")
    _migrate_v10_game_reviews(con)  # RP1: encadenar v10


def _migrate_v10_game_reviews(con):
    """RP1: schema v10 — repasos de partidas (WORKPLAN_PARTIDAS.md, sección 8).

    id = uuid de ai_games o id de my_games. result = JSON [{n, ok, tries}], un elemento por error
    repasado ([] = la partida no tenía). Uno por partida: el último. LWW por updated_at; server_at es
    el cursor del pull, como en ai_games. Idempotente.
    """
    con.execute(
        """CREATE TABLE IF NOT EXISTS game_reviews (
            id          TEXT PRIMARY KEY,
            reviewed_at TEXT NOT NULL,
            result      TEXT NOT NULL,
            updated_at  TEXT NOT NULL,
            server_at   TEXT NOT NULL)"""
    )
    con.execute("CREATE INDEX IF NOT EXISTS idx_game_reviews_server_at ON game_reviews(server_at)")
    con.execute("PRAGMA user_version = 10")  # RP1: sellar la version
    con.commit()
    _migrate_v11_game_analysis(con)  # PC2: encadenar v11


def _migrate_v11_game_analysis(con):
    """PC2: schema v11 — análisis de partidas hecho en el PC (WORKPLAN_PARTIDAS.md, sección 9).

    Una fila por partida (id = uuid de ai_games o id de my_games). game_key = la partida que se analizó
    (ai_engines.pc_game_key). data = JSON comprimido con zlib, una entrada por posición (pc_turns_ok).
    No se sincroniza: la app lo consulta al abrir la partida. Idempotente.
    """
    con.execute(
        """CREATE TABLE IF NOT EXISTS game_analysis (
            id         TEXT PRIMARY KEY,
            game_key   TEXT NOT NULL,
            model      TEXT NOT NULL,
            visits     INTEGER NOT NULL,
            engine     TEXT NOT NULL,
            created_at TEXT NOT NULL,
            data       BLOB NOT NULL)"""
    )
    con.execute("PRAGMA user_version = 11")  # PC2: sellar la version
    con.commit()
    _migrate_v12_game_metrics(con)  # ES1: encadenar v12


def _migrate_v12_game_metrics(con):
    """ES1: schema v12 — números de cada partida para las estadísticas (WORKPLAN_PARTIDAS.md, sección 10).

    Salen de game_analysis (ai_engines.game_metrics): al guardar un análisis y, al arrancar, los que falten o sean de
    otra versión de la fórmula. data = JSON. Solo bajan a la app, con server_at como cursor. Idempotente.
    """
    con.execute(
        """CREATE TABLE IF NOT EXISTS game_metrics (
            id        TEXT PRIMARY KEY,
            version   INTEGER NOT NULL,
            data      TEXT NOT NULL,
            server_at TEXT NOT NULL)"""
    )
    con.execute("CREATE INDEX IF NOT EXISTS idx_game_metrics_server_at ON game_metrics(server_at)")
    con.execute("PRAGMA user_version = 12")  # ES1: sellar la version
    con.commit()
    _migrate_v13_counting(con)  # CT1: encadenar v13


def _migrate_v13_counting(con):
    """CT1: schema v13 — entrenamiento de conteo (docs/WORKPLAN_CONTEO.md).

    count_positions: una fila por partida mirada; state = 'ok' o por qué no sirve; data = JSON del tablero y sus zonas
    (solo con 'ok'). Baja a la app. count_log: lo que hago en la app (kind: try = respuesta, level = cambio de nivel,
    bad = tablero mal); solo se añade, nunca se cambia. Idempotente.
    """
    con.execute("""CREATE TABLE IF NOT EXISTS count_positions (
            id TEXT PRIMARY KEY, source TEXT NOT NULL, state TEXT NOT NULL, data TEXT, server_at TEXT NOT NULL)""")
    con.execute("CREATE INDEX IF NOT EXISTS idx_count_positions_server_at ON count_positions(server_at)")
    con.execute("""CREATE TABLE IF NOT EXISTS count_log (
            uuid TEXT PRIMARY KEY, at TEXT NOT NULL, day TEXT NOT NULL, kind TEXT NOT NULL, position_id TEXT,
            level INTEGER NOT NULL, data TEXT, server_at TEXT NOT NULL)""")
    con.execute("CREATE INDEX IF NOT EXISTS idx_count_log_server_at ON count_log(server_at)")
    con.execute("PRAGMA user_version = 13")  # CT1: sellar la version
    con.commit()
    _migrate_v14_judge(con)  # CT3: encadenar v14


def _migrate_v14_judge(con):
    """CT3: schema v14 — posiciones a mitad de partida para valorar (niveles L6 y L7 del conteo).

    Una fila por partida y etapa (stage = 150 o 100: desde qué jugada); state y data, como en count_positions. En
    count_log, su position_id es 'id@etapa'. Idempotente.
    """
    con.execute("""CREATE TABLE IF NOT EXISTS count_judge (
            id TEXT NOT NULL, stage INTEGER NOT NULL, source TEXT NOT NULL, state TEXT NOT NULL, data TEXT, server_at TEXT NOT NULL,
            PRIMARY KEY (id, stage))""")
    con.execute("CREATE INDEX IF NOT EXISTS idx_count_judge_server_at ON count_judge(server_at)")
    con.execute("PRAGMA user_version = 14")  # CT3: sellar la version
    con.commit()
    _migrate_v15_joseki_log(con)  # JD2: encadenar v15


def _migrate_v15_joseki_log(con):
    """JD2: schema v15 — josekis del día (docs/WORKPLAN_JOSEKI_DIARIO.md).

    joseki_log: lo que hago en la app (kind: try = rama completada, branch = su secuencia, data = {ok, extra?}; perday =
    cambio de cuántas al día, data = {n}). Solo se añade, nunca se cambia. Idempotente.
    """
    con.execute("""CREATE TABLE IF NOT EXISTS joseki_log (
            uuid TEXT PRIMARY KEY, at TEXT NOT NULL, day TEXT NOT NULL, kind TEXT NOT NULL, branch TEXT,
            data TEXT NOT NULL, server_at TEXT NOT NULL)""")
    con.execute("CREATE INDEX IF NOT EXISTS idx_joseki_log_server_at ON joseki_log(server_at)")
    con.execute("PRAGMA user_version = 15")  # JD2: sellar la version
    con.commit()
    log.info("[migrate] Migraciones completadas (schema_version=15).")


def migrate_db():
    with db_connect() as con:
        # T11: schema_version formal via PRAGMA user_version. Las migraciones
        # historicas (todas idempotentes: comprobaciones de PRAGMA table_info,
        # CREATE ... IF NOT EXISTS y dedup re-ejecutable) quedan bajo la
        # version 1. Migraciones futuras: "if version < N: ...; sellar N".
        version = con.execute("PRAGMA user_version").fetchone()[0]
        if version >= 15:
            log.info("[migrate] schema_version=%d — nada que migrar.", version)
            return
        if version >= 14:
            # JD2: v14 ya aplicada — solo falta v15 (josekis del día).
            _migrate_v15_joseki_log(con)
            return
        if version >= 13:
            # CT3: v13 ya aplicada — solo falta v14 (valorar a mitad de partida).
            _migrate_v14_judge(con)
            return
        if version >= 12:
            # CT1: v12 ya aplicada — solo falta v13 (conteo).
            _migrate_v13_counting(con)
            return
        if version >= 11:
            # ES1: v11 ya aplicada — solo falta v12 (números de las estadísticas).
            _migrate_v12_game_metrics(con)
            return
        if version >= 10:
            # PC2: v10 ya aplicada — solo falta v11 (análisis del PC).
            _migrate_v11_game_analysis(con)
            return
        if version >= 9:
            # RP1: v9 ya aplicada — solo falta v10 (repasos).
            _migrate_v10_game_reviews(con)
            return
        if version >= 8:
            # FP1: v8 ya aplicada — solo falta v9 (mis partidas).
            _migrate_v9_my_games(con)
            return
        if version >= 7:
            # SB1: v7 ya aplicada — solo falta v8 (tombstones de sm2_state).
            _migrate_v8_sm2_tombstones(con)
            return
        if version >= 6:
            # AN3: v6 ya aplicada — solo falta v7 (caché de análisis).
            _migrate_v7_ai_cache(con)
            return
        if version >= 5:
            # IA2: v5 ya aplicada — solo falta v6 (ai_games).
            _migrate_v6_ai_games(con)
            return
        if version >= 4:
            # FC1: v4 ya aplicada — solo falta v5 (Focus).
            _migrate_v5_focus(con)
            return
        if version >= 3:
            # J2: v3 ya aplicada — solo falta v4 (josekis).
            _migrate_v4_joseki(con)
            return
        if version >= 2:
            # T23: v2 ya aplicada — solo falta v3 (tags).
            _migrate_v3_tags(con)
            return
        if version >= 1:
            # T13: v1 ya aplicada — solo falta v2 (problems.hidden) (+ v3 encadenada).
            _migrate_v2_hidden(con)
            return
        cols = [r[1] for r in con.execute("PRAGMA table_info(runs)").fetchall()]
        if "uuid" not in cols:
            con.execute("ALTER TABLE runs ADD COLUMN uuid TEXT")
            con.commit()
            log.info("[migrate] Columna uuid añadida a runs.")
        cols_a = [r[1] for r in con.execute("PRAGMA table_info(attempts)").fetchall()]
        if "uuid" not in cols_a:
            con.execute("ALTER TABLE attempts ADD COLUMN uuid TEXT")
            con.commit()
            log.info("[migrate] Columna uuid añadida a attempts.")

        cols_ch = [r[1] for r in con.execute("PRAGMA table_info(chapters)").fetchall()]
        if "mostrar" not in cols_ch:
            con.execute(
                "ALTER TABLE chapters ADD COLUMN mostrar INTEGER NOT NULL DEFAULT 0"
            )
            con.commit()
            log.info("[migrate] Columna mostrar añadida a chapters.")

        # ── Fase 1 (3.1/§6): dedup por uuid + índices ÚNICOS sobre uuid ──
        # Attempts duplicados con el mismo uuid son copias del mismo intento:
        # se conserva el más antiguo (MIN(id)).
        cur = con.execute(
            """
            DELETE FROM attempts WHERE uuid IS NOT NULL AND id NOT IN (
                SELECT MIN(id) FROM attempts WHERE uuid IS NOT NULL GROUP BY uuid)
            """
        )
        if cur.rowcount:
            log.info(
                "[migrate] %d attempts duplicados por uuid eliminados.", cur.rowcount
            )
        # Runs duplicados por uuid: repuntar attempts al run conservado,
        # eliminar run_items redundantes y borrar los duplicados.
        dup_runs = con.execute(
            """
            SELECT uuid, MIN(id) AS keep_id FROM runs
            WHERE uuid IS NOT NULL GROUP BY uuid HAVING COUNT(*) > 1
            """
        ).fetchall()
        for row in dup_runs:
            keep_id, run_uuid = row["keep_id"], row["uuid"]
            extra = [
                r[0]
                for r in con.execute(
                    "SELECT id FROM runs WHERE uuid=? AND id<>?", (run_uuid, keep_id)
                ).fetchall()
            ]
            if not extra:
                continue
            ph = ",".join("?" * len(extra))
            con.execute(
                f"UPDATE attempts SET run_id=? WHERE run_id IN ({ph})",
                [keep_id] + extra,
            )
            con.execute(f"DELETE FROM run_items WHERE run_id IN ({ph})", extra)
            con.execute(f"DELETE FROM runs WHERE id IN ({ph})", extra)
            log.info(
                "[migrate] run uuid=%s: %d duplicados fusionados en id=%d.",
                run_uuid,
                len(extra),
                keep_id,
            )
        # Índices únicos parciales: garantizan dedup por uuid y aceleran los
        # lookups de handle_sync_push (antes eran full scans, §5.2).
        con.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_attempts_uuid ON attempts(uuid) WHERE uuid IS NOT NULL"
        )
        con.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_runs_uuid ON runs(uuid) WHERE uuid IS NOT NULL"
        )
        con.commit()

        # sm2_state
        con.execute("""
            CREATE TABLE IF NOT EXISTS sm2_state (
                source      TEXT NOT NULL,
                problem_id  TEXT NOT NULL,
                due_date    TEXT NOT NULL,
                interval    REAL NOT NULL DEFAULT 6,
                easiness    REAL NOT NULL DEFAULT 2.5,
                repetitions INTEGER NOT NULL DEFAULT 0,
                updated_at  TEXT NOT NULL,
                PRIMARY KEY (source, problem_id)
            )
        """)
        con.execute(
            "CREATE INDEX IF NOT EXISTS idx_sm2_updated ON sm2_state(updated_at)"
        )
        con.commit()
        # T13: aplicar también v2 y sellar directamente en schema_version=2.
        _migrate_v2_hidden(con)


# ── GET handlers ──────────────────────────────────────────────────────────────


def handle_get_collections(qs):
    source = qs.get("source", ["tsumego_hero"])[0]
    with db_connect() as con:
        rows = con.execute(
            """
            SELECT c.*,
                   COALESCE(s.total_attempts, 0) AS total_attempts,
                   COALESCE(s.total_correct,  0) AS total_correct,
                   COALESCE(v.visible_problems, 0) AS visible_problems
            FROM collections c
            LEFT JOIN (
                SELECT source, set_id, COUNT(*) AS visible_problems
                FROM problems WHERE hidden = 0
                GROUP BY source, set_id
            ) v ON c.source = v.source AND c.set_id = v.set_id
            LEFT JOIN (
                SELECT p.source, p.set_id,
                       SUM(a.total_attempts) AS total_attempts,
                       SUM(a.total_correct)  AS total_correct
                FROM problems p
                LEFT JOIN problem_stats a USING (source, problem_id)
                WHERE p.hidden = 0
                GROUP BY p.source, p.set_id
            ) s ON c.source = s.source AND c.set_id = s.set_id
            WHERE c.source = ?
            ORDER BY c.difficulty_num ASC NULLS LAST, c.name ASC
        """,
            (source,),
        ).fetchall()
    return {"collections": rows_to_list(rows)}


def handle_get_chapters(qs):
    set_id = qs.get("set_id", [None])[0]
    source = qs.get("source", ["tsumego_hero"])[0]
    if not set_id:
        return {"error": "set_id required"}, 400
    with db_connect() as con:
        rows = con.execute(
            """
            SELECT ch.*,
                   COALESCE(s.total_attempts, 0) AS total_attempts,
                   COALESCE(s.total_correct,  0) AS total_correct,
                   COALESCE(v.visible_problems, 0) AS visible_problems
            FROM chapters ch
            LEFT JOIN (
                SELECT chapter_id, COUNT(*) AS visible_problems
                FROM problems WHERE hidden = 0
                GROUP BY chapter_id
            ) v ON ch.id = v.chapter_id
            LEFT JOIN (
                SELECT p.chapter_id,
                       SUM(a.total_attempts) AS total_attempts,
                       SUM(a.total_correct)  AS total_correct
                FROM problems p
                LEFT JOIN problem_stats a USING (source, problem_id)
                WHERE p.hidden = 0
                GROUP BY p.chapter_id
            ) s ON ch.id = s.chapter_id
            WHERE ch.source = ? AND ch.set_id = ?
            ORDER BY ch.chapter_num ASC
        """,
            (source, int(set_id)),
        ).fetchall()
    return {"chapters": rows_to_list(rows)}


def handle_get_problems(qs):
    chapter_id = qs.get("chapter_id", [None])[0]
    set_id = qs.get("set_id", [None])[0]
    source = qs.get("source", ["tsumego_hero"])[0]
    with db_connect() as con:
        if chapter_id:
            rows = con.execute(
                """
                SELECT p.*,
                       COALESCE(s.total_attempts, 0) AS total_attempts,
                       COALESCE(s.total_correct,  0) AS total_correct,
                       COALESCE(s.pct_correct,    0) AS pct_correct,
                       s.last_seen
                FROM problems p
                LEFT JOIN problem_stats s USING (source, problem_id)
                WHERE p.chapter_id = ? AND p.hidden = 0
                ORDER BY p.order_in_chapter ASC
            """,
                (int(chapter_id),),
            ).fetchall()
        elif set_id:
            rows = con.execute(
                """
                SELECT p.*,
                       COALESCE(s.total_attempts, 0) AS total_attempts,
                       COALESCE(s.total_correct,  0) AS total_correct,
                       COALESCE(s.pct_correct,    0) AS pct_correct,
                       s.last_seen
                FROM problems p
                LEFT JOIN problem_stats s USING (source, problem_id)
                WHERE p.source = ? AND p.set_id = ? AND p.hidden = 0
                ORDER BY p.order_in_chapter ASC
            """,
                (source, int(set_id)),
            ).fetchall()
        else:
            rows = con.execute(
                """
                SELECT p.*,
                       COALESCE(s.total_attempts, 0) AS total_attempts,
                       COALESCE(s.total_correct,  0) AS total_correct,
                       COALESCE(s.pct_correct,    0) AS pct_correct,
                       s.last_seen
                FROM problems p
                LEFT JOIN problem_stats s USING (source, problem_id)
                WHERE p.source = ? AND p.hidden = 0
                ORDER BY p.order_in_chapter ASC
            """,
                (source,),
            ).fetchall()
    return {"problems": rows_to_list(rows)}


def handle_get_problem(qs):
    source = qs.get("source", ["tsumego_hero"])[0]
    problem_id = qs.get("problem_id", [None])[0]
    if not problem_id:
        return {"error": "problem_id required"}, 400
    with db_connect() as con:
        row = con.execute(
            """
            SELECT p.*,
                   c.name   AS collection_name,
                   ch.chapter_num,
                   COALESCE(s.total_attempts, 0) AS total_attempts,
                   COALESCE(s.total_correct,  0) AS total_correct,
                   COALESCE(s.pct_correct,    0) AS pct_correct,
                   COALESCE(s.avg_time_ms,    0) AS avg_time_ms,
                   s.last_seen
            FROM problems p
            LEFT JOIN collections c  ON c.source=p.source AND c.set_id=p.set_id
            LEFT JOIN chapters    ch ON ch.id=p.chapter_id
            LEFT JOIN problem_stats s USING (source, problem_id)
            WHERE p.source = ? AND p.problem_id = ?
        """,
            (source, problem_id),
        ).fetchone()
    if not row:
        return {"error": "not found"}, 404
    return {"problem": dict(row)}


def handle_get_runs(qs):
    source = qs.get("source", ["tsumego_hero"])[0]
    status = qs.get("status", [None])[0]
    with db_connect() as con:
        base_sql = """
            SELECT r.*,
                   CASE
                     WHEN r.chapter_id IS NOT NULL
                       THEN c.name || ' · Ch ' || ch.chapter_num
                     WHEN r.set_id IS NOT NULL
                       THEN c.name
                     ELSE 'Run #' || r.id
                   END AS label
            FROM runs r
            LEFT JOIN collections c  ON c.source=r.source AND c.set_id=r.set_id
            LEFT JOIN chapters    ch ON ch.id=r.chapter_id
            WHERE r.source=?
        """
        if status:
            rows = con.execute(
                base_sql + " AND r.status=? ORDER BY r.started_at DESC",
                (source, status),
            ).fetchall()
        else:
            rows = con.execute(
                base_sql + " ORDER BY r.started_at DESC", (source,)
            ).fetchall()
    return {"runs": rows_to_list(rows)}


def handle_get_last_run_stats(qs):
    source = qs.get("source", ["tsumego_hero"])[0]
    set_id = qs.get("set_id", [None])[0]
    if not set_id:
        return {"error": "set_id required"}, 400
    with db_connect() as con:
        # Último run cerrado de colección completa (sin chapter_id)
        col_run = con.execute(
            """
            SELECT id FROM runs
            WHERE source=? AND set_id=? AND chapter_id IS NULL AND status='closed'
            ORDER BY closed_at DESC LIMIT 1
        """,
            (source, int(set_id)),
        ).fetchone()

        # Último run cerrado por capítulo (T8/3.12: SQL estándar, sin bare columns)
        chap_runs = con.execute(
            """
            SELECT chapter_id, MAX(id) AS id FROM runs
            WHERE source=? AND set_id=? AND chapter_id IS NOT NULL AND status='closed' AND type<>'new'
            GROUP BY chapter_id
        """,
            (source, int(set_id)),
        ).fetchall()

        by_chapter = {}
        for row in chap_runs:
            chapter_id, run_id = row[0], row[1]
            items = con.execute(
                """
                SELECT COUNT(*) AS total,
                       SUM(CASE WHEN result='correct' THEN 1 ELSE 0 END) AS ok
                FROM run_items WHERE run_id=?
            """,
                (run_id,),
            ).fetchone()
            total, ok = items[0] or 0, items[1] or 0
            pct = round(ok / total * 100) if total > 0 else None
            by_chapter[chapter_id] = {"ok": ok, "total": total, "pct": pct}

        # Stats de colección completa
        col_stats = {"ok": 0, "total": 0, "pct": None}
        if col_run:
            run_id = col_run[0]
            items = con.execute(
                """
                SELECT COUNT(*) AS total,
                       SUM(CASE WHEN result='correct' THEN 1 ELSE 0 END) AS ok
                FROM run_items WHERE run_id=?
            """,
                (run_id,),
            ).fetchone()
            total, ok = items[0] or 0, items[1] or 0
            col_stats = {
                "ok": ok,
                "total": total,
                "pct": round(ok / total * 100) if total > 0 else None,
            }

    return {"stats": {"by_chapter": by_chapter, "collection": col_stats}}


def handle_get_last_run_stats_all(qs):
    source = qs.get("source", ["tsumego_hero"])[0]
    with db_connect() as con:
        # Último run cerrado por set_id (runs de colección completa)
        col_runs = con.execute(
            """
            SELECT set_id, MAX(id) AS id FROM runs
            WHERE source=? AND status='closed' AND set_id IS NOT NULL AND chapter_id IS NULL
            GROUP BY set_id
        """,
            (source,),
        ).fetchall()

        # Último run cerrado por chapter_id
        chap_runs = con.execute(
            """
            SELECT chapter_id, set_id, id FROM (
              SELECT chapter_id, set_id, id,
                     ROW_NUMBER() OVER (PARTITION BY chapter_id ORDER BY id DESC) rn
              FROM runs
              WHERE source=? AND status='closed' AND chapter_id IS NOT NULL AND type<>'new'
            ) WHERE rn=1
        """,
            (source,),
        ).fetchall()

        result = {}  # set_id → {collection: {pct}, by_chapter: {chapter_id: {pct}}}

        for row in col_runs:
            set_id, run_id = row[0], row[1]
            items = con.execute(
                """
                SELECT COUNT(*) AS total,
                       SUM(CASE WHEN result='correct' THEN 1 ELSE 0 END) AS ok
                FROM run_items WHERE run_id=?
            """,
                (run_id,),
            ).fetchone()
            total, ok = items[0] or 0, items[1] or 0
            pct = round(ok / total * 100) if total > 0 else None
            if set_id not in result:
                result[set_id] = {"collection": None, "by_chapter": {}}
            result[set_id]["collection"] = {"ok": ok, "total": total, "pct": pct}

        for row in chap_runs:
            chapter_id, set_id, run_id = row[0], row[1], row[2]
            items = con.execute(
                """
                SELECT COUNT(*) AS total,
                       SUM(CASE WHEN result='correct' THEN 1 ELSE 0 END) AS ok
                FROM run_items WHERE run_id=?
            """,
                (run_id,),
            ).fetchone()
            total, ok = items[0] or 0, items[1] or 0
            pct = round(ok / total * 100) if total > 0 else None
            if set_id not in result:
                result[set_id] = {"collection": None, "by_chapter": {}}
            result[set_id]["by_chapter"][chapter_id] = {
                "ok": ok,
                "total": total,
                "pct": pct,
            }

    return {"stats": result}


def handle_get_struggling(qs):
    source = qs.get("source", ["tsumego_hero"])[0]
    set_id = qs.get("set_id", [None])[0]
    chapter_id = qs.get("chapter_id", [None])[0]
    n = int(qs.get("n", ["3"])[0])

    with db_connect() as con:
        # T12/P3: una sola query con window function en lugar de una query por
        # problema del scope (mismo cambio y misma equivalencia verificada que
        # en el cliente: compare_struggling.js).
        scope = ""
        params = [source]
        if chapter_id:
            scope = " AND p.chapter_id=?"
            params.append(int(chapter_id))
        elif set_id:
            scope = " AND p.set_id=?"
            params.append(int(set_id))
        params.append(n)
        rows = con.execute(
            f"""
            WITH ranked AS (
              SELECT a.problem_id, a.result,
                     ROW_NUMBER() OVER (PARTITION BY a.problem_id ORDER BY a.created_at DESC, a.id DESC) rn
              FROM attempts a
              JOIN problems p ON p.source = a.source AND p.problem_id = a.problem_id
              WHERE a.source = ?{scope} AND p.hidden = 0
            )
            SELECT problem_id FROM ranked WHERE rn <= ?
            GROUP BY problem_id
            HAVING SUM(result = 'wrong') > 0
        """,
            params,
        ).fetchall()
        struggling = [r[0] for r in rows]
    return {"problem_ids": struggling}


def handle_get_difficulty_range(qs):
    source = qs.get("source", ["tsumego_hero"])[0]
    with db_connect() as con:
        row = con.execute(
            """
            SELECT MIN(difficulty_num), MAX(difficulty_num)
            FROM problems
            WHERE source=? AND difficulty_num IS NOT NULL AND hidden=0
        """,
            (source,),
        ).fetchone()
    if not row or row[0] is None:
        return {"min": None, "max": None}
    return {"min": row[0], "max": row[1]}


def handle_get_run_items(qs):
    run_id = qs.get("run_id", [None])[0]
    if not run_id:
        return {"error": "run_id required"}, 400
    with db_connect() as con:
        rows = con.execute(
            """
            SELECT ri.*, p.sgf_path, p.difficulty_raw, p.difficulty_num, p.color_to_play
            FROM run_items ri
            JOIN problems p USING (source, problem_id)
            WHERE ri.run_id = ?
            ORDER BY ri.order_in_run ASC
        """,
            (int(run_id),),
        ).fetchall()
    return {"items": rows_to_list(rows)}


# ── POST/PUT handlers ─────────────────────────────────────────────────────────


def handle_post_attempt(body):
    for f in ("source", "problem_id", "result"):
        if f not in body:
            return {"error": f"missing: {f}"}, 400
    if body["result"] not in ("correct", "wrong"):
        # Fase 1 (3.11): antes se insertaba cualquier valor sin validar.
        return {"error": "result must be correct|wrong"}, 400
    with db_connect() as con:
        result = body["result"]
        con.execute(
            """
            INSERT INTO attempts (source, problem_id, run_id, result, time_ms, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
        """,
            (
                body["source"],
                int(body["problem_id"]),
                body.get("run_id"),
                result,
                body.get("time_ms"),
                now_iso(),
            ),
        )
        run_id = body.get("run_id")
        if run_id:
            con.execute("UPDATE runs SET done=done+1 WHERE id=?", (int(run_id),))
            con.execute(
                """
                UPDATE runs SET status='closed', closed_at=?
                WHERE id=? AND done>=total AND status='open'
            """,
                (now_iso(), int(run_id)),
            )
            con.execute(
                """
                UPDATE run_items SET result=? WHERE run_id=? AND problem_id=?
            """,
                (result, int(run_id), int(body["problem_id"])),
            )
        con.commit()
    return {"ok": True}


def handle_post_run(body):
    for f in ("source", "type"):
        if f not in body:
            return {"error": f"missing: {f}"}, 400
    run_type = body["type"]
    source = body["source"]
    set_id = body.get("set_id")
    chapter_id = body.get("chapter_id")
    vc_id = body.get("vc_id")

    with db_connect() as con:
        if chapter_id and not set_id:
            row = con.execute(
                "SELECT set_id FROM chapters WHERE id=?", (int(chapter_id),)
            ).fetchone()
            if row:
                set_id = row[0]
        if run_type == "chapter" and chapter_id:
            rows = con.execute(
                "SELECT source, problem_id FROM problems WHERE chapter_id=? AND hidden=0 ORDER BY order_in_chapter",
                (int(chapter_id),),
            ).fetchall()
        elif run_type == "collection" and set_id:
            rows = con.execute(
                "SELECT source, problem_id FROM problems WHERE source=? AND set_id=? AND hidden=0 ORDER BY order_in_chapter",
                (source, int(set_id)),
            ).fetchall()
        elif run_type == "virtual" and vc_id:
            rows = con.execute(
                "SELECT source, problem_id FROM virtual_items WHERE vc_id=?",
                (int(vc_id),),
            ).fetchall()
        else:
            return {"error": "invalid type or missing id"}, 400

        items = list(rows)
        random.shuffle(items)
        total = len(items)

        cur = con.execute(
            """
            INSERT INTO runs (source, set_id, chapter_id, vc_id, type, status, total, done, started_at)
            VALUES (?, ?, ?, ?, ?, 'open', ?, 0, ?)
        """,
            (source, set_id, chapter_id, vc_id, run_type, total, now_iso()),
        )
        run_id = cur.lastrowid

        for order, row in enumerate(items, 1):
            con.execute(
                """
                INSERT INTO run_items (run_id, source, problem_id, order_in_run, result)
                VALUES (?, ?, ?, ?, NULL)
            """,
                (run_id, row[0], row[1], order),
            )
        con.commit()

    return {"ok": True, "run_id": run_id, "total": total}


def handle_put_run(body):
    if "id" not in body:
        return {"error": "id required"}, 400
    if "status" not in body:
        # Fase 1 (3.11): antes respondía {ok:true} sin hacer nada.
        return {"error": "status required"}, 400
    with db_connect() as con:
        closed_at = now_iso() if body["status"] == "closed" else None
        con.execute(
            "UPDATE runs SET status=?, closed_at=? WHERE id=?",
            (body["status"], closed_at, int(body["id"])),
        )
        con.commit()
    return {"ok": True}


# ── HTTP Handler ──────────────────────────────────────────────────────────────

# ── SYNC handlers ────────────────────────────────────────────────────────────


def handle_sync_snapshot(qs):
    """Devuelve todas las tablas estáticas para inicializar el móvil."""
    with db_connect() as con:
        collections = rows_to_list(con.execute("SELECT * FROM collections").fetchall())
        chapters = rows_to_list(con.execute("SELECT * FROM chapters").fetchall())
        problems = rows_to_list(con.execute("SELECT * FROM problems").fetchall())
        game_collections = rows_to_list(
            con.execute("SELECT * FROM game_collections").fetchall()
        )
        games = rows_to_list(con.execute("SELECT * FROM games").fetchall())
        sm2_state = rows_to_list(con.execute("SELECT * FROM sm2_state").fetchall())
    return {
        "collections": collections,
        "chapters": chapters,
        "problems": problems,
        "game_collections": game_collections,
        "games": games,
        "sm2_state": sm2_state,
    }


def handle_admin_import_games(body):
    """Recibe {game_collections: [...], games: [...]} y REEMPLAZA por completo
    el contenido de game_collections/games.

    T-games-1: antes era aditivo (insertaba solo lo que no existía ya), lo que
    dejaba basura si una colección o partida se borraba en disco. games/
    game_collections no se editan nunca desde el cliente (son de solo lectura
    para tsumevault.html), así que un reemplazo total en cada import es seguro
    y más simple que diffear. Ninguna otra tabla referencia estos ids (ver
    db_schema.sql), por lo que no quedan huérfanos.
    """
    game_collections = body.get("game_collections", [])
    games = body.get("games", [])
    if not isinstance(game_collections, list) or not isinstance(games, list):
        return {"error": "game_collections and games must be lists"}, 400
    for col in game_collections:
        if not isinstance(col, dict) or "name" not in col or "folder" not in col:
            return {"error": "invalid game_collections entry"}, 400
    for game in games:
        if (
            not isinstance(game, dict)
            or "collection_name" not in game
            or "name" not in game
            or "sgf_path" not in game
        ):
            return {"error": "invalid games entry"}, 400

    inserted_cols = 0
    inserted_games = 0
    skipped_games = 0
    with db_connect() as con:
        # Orden de borrado: games antes que game_collections (FK, PRAGMA
        # foreign_keys=ON).
        con.execute("DELETE FROM games")
        con.execute("DELETE FROM game_collections")

        col_ids = {}  # name -> id
        for col in game_collections:
            cur = con.execute(
                "INSERT INTO game_collections (name, folder) VALUES (?, ?)",
                (col["name"], col["folder"]),
            )
            col_ids[col["name"]] = cur.lastrowid
            inserted_cols += 1

        for game in games:
            col_id = col_ids.get(game["collection_name"])
            if col_id is None:
                skipped_games += 1
                continue
            con.execute(
                "INSERT INTO games (game_collection_id, name, sgf_path) VALUES (?, ?, ?)",
                (col_id, game["name"], game["sgf_path"]),
            )
            inserted_games += 1
        con.commit()
    return {
        "collections": inserted_cols,
        "games": inserted_games,
        "skipped_games": skipped_games,
    }


def handle_admin_import_my_collection(body):
    """Incremental upsert for a hand-curated local problem source (e.g.
    'my_collection'). Unlike handle_admin_import_games (full wipe+reinsert),
    this MUST preserve existing collections/chapters/problems identity,
    because chapters.id and problem_id are referenced by attempts,
    sm2_state and runs.chapter_id -- a wipe here would orphan study history.
    Nothing is ever deleted; re-running with the same folder contents is
    idempotent.

    Body:
        {"source": "my_collection", "collections": [
            {"folder": str, "chapters": [
                {"folder": str, "difficulty_raw": str|None,
                 "difficulty_num": int|None, "problems": [
                    {"problem_id": str, "sgf_path": str,
                     "order_in_chapter": int, "color_to_play": "B"|"W"|None}
                 ]}
            ]}
        ]}

    Identity / matching rules:
      - collection matched by (source, folder) -> reuses set_id, else the
        next free integer for that source.
      - chapter matched by (source, set_id, name) -> reuses id/chapter_num,
        else inserted fresh. New chapters default to mostrar=1; an existing
        chapter's mostrar is never touched (same convention as the client's
        own importSnapshot()).
      - problem matched by (source, problem_id) -> upserted. hidden is never
        touched here either, preserving any local hide/unhide decision.
      - JP: optional per-collection "retire_missing": true (used only by the
        joseki problem generator, which always sends the COMPLETE list of a
        collection). After the upserts, visible problems of that collection
        (source + set_id) absent from the payload get hidden=1 ("retired");
        nothing is deleted, so attempts/sm2_state survive, and T13's
        /sync/problems_hidden propagates it to the clients. It never sets
        hidden=0. Without the flag the behaviour is exactly the old one.

    Aggregates (chapters.problem_count, collections.num_problems/
    chapter_count/difficulty_num) are computed here from the DB state after
    the upsert, not trusted from the payload.
    """
    source = body.get("source")
    collections_in = body.get("collections")
    if not source or not isinstance(source, str):
        return {"error": "source required"}, 400
    if not isinstance(collections_in, list):
        return {"error": "collections must be a list"}, 400
    for col in collections_in:
        if (not isinstance(col, dict) or "folder" not in col
                or not isinstance(col.get("chapters"), list)):
            return {"error": "invalid collections entry"}, 400
        if "retire_missing" in col and not isinstance(col["retire_missing"], bool):  # JP
            return {"error": "retire_missing must be a boolean"}, 400
        for ch in col["chapters"]:
            if (not isinstance(ch, dict) or "folder" not in ch
                    or not isinstance(ch.get("problems"), list)):
                return {"error": "invalid chapters entry"}, 400
            for p in ch["problems"]:
                if (not isinstance(p, dict) or "problem_id" not in p
                        or "sgf_path" not in p or "order_in_chapter" not in p):
                    return {"error": "invalid problems entry"}, 400
                if p.get("color_to_play") not in (None, "B", "W"):
                    return {"error": "color_to_play must be B, W or null"}, 400

    stats = {"collections": 0, "chapters_new": 0, "chapters_updated": 0,
             "problems_upserted": 0, "problems_retired": 0}  # JP: problems_retired

    with db_connect() as con:
        for col in collections_in:
            col_folder = col["folder"]
            row = con.execute(
                "SELECT set_id FROM collections WHERE source=? AND folder=?",
                (source, col_folder),
            ).fetchone()
            if row:
                set_id = row["set_id"]
            else:
                set_id = con.execute(
                    "SELECT COALESCE(MAX(set_id), 0) + 1 AS n FROM collections WHERE source=?",
                    (source,),
                ).fetchone()["n"]
                # Some deployments have chapters(source,set_id) -> collections
                # FK'd; insert a placeholder row now so the chapter inserts
                # below don't violate it. Real aggregates are filled in by
                # the upsert at the end of this collection's loop.
                con.execute(
                    """INSERT INTO collections
                       (source, set_id, name, folder, difficulty_raw, difficulty_num,
                        num_problems, on_disk, chapter_count)
                       VALUES (?, ?, ?, ?, NULL, NULL, 0, 1, 0)""",
                    (source, set_id, col_folder, col_folder),
                )

            for ch in col["chapters"]:
                ch_folder = ch["folder"]
                diff_num = ch.get("difficulty_num")
                row = con.execute(
                    "SELECT id FROM chapters WHERE source=? AND set_id=? AND name=?",
                    (source, set_id, ch_folder),
                ).fetchone()
                if row:
                    chapter_id = row["id"]
                    con.execute(
                        "UPDATE chapters SET diff_min=?, diff_max=?, diff_avg=? WHERE id=?",
                        (diff_num, diff_num, diff_num, chapter_id),
                    )
                    stats["chapters_updated"] += 1
                else:
                    chapter_num = con.execute(
                        "SELECT COALESCE(MAX(chapter_num), 0) + 1 AS n FROM chapters "
                        "WHERE source=? AND set_id=?",
                        (source, set_id),
                    ).fetchone()["n"]
                    cur = con.execute(
                        """INSERT INTO chapters
                           (source, set_id, chapter_num, name, diff_min, diff_max,
                            diff_avg, problem_count, mostrar)
                           VALUES (?, ?, ?, ?, ?, ?, ?, 0, 1)""",
                        (source, set_id, chapter_num, ch_folder, diff_num, diff_num, diff_num),
                    )
                    chapter_id = cur.lastrowid
                    stats["chapters_new"] += 1

                for p in ch["problems"]:
                    con.execute(
                        """INSERT INTO problems
                           (source, problem_id, set_id, chapter_id, order_in_chapter,
                            sgf_path, sgf_exists, difficulty_raw, difficulty_num,
                            color_to_play, hidden)
                           VALUES (?, ?, ?, ?, ?, ?, 1, ?, ?, ?, 0)
                           ON CONFLICT(source, problem_id) DO UPDATE SET
                             set_id=excluded.set_id,
                             chapter_id=excluded.chapter_id,
                             order_in_chapter=excluded.order_in_chapter,
                             sgf_path=excluded.sgf_path,
                             sgf_exists=excluded.sgf_exists,
                             difficulty_raw=excluded.difficulty_raw,
                             difficulty_num=excluded.difficulty_num,
                             color_to_play=excluded.color_to_play""",
                        # hidden intentionally NOT in the UPDATE SET above:
                        # preserves any local hide/unhide decision, same
                        # convention as tsumevault.html's importSnapshot().
                        (source, p["problem_id"], set_id, chapter_id,
                         p["order_in_chapter"], p["sgf_path"],
                         ch.get("difficulty_raw"), diff_num, p.get("color_to_play")),
                    )
                    stats["problems_upserted"] += 1

                n = con.execute(
                    "SELECT COUNT(*) AS n FROM problems WHERE chapter_id=?", (chapter_id,)
                ).fetchone()["n"]
                con.execute("UPDATE chapters SET problem_count=? WHERE id=?", (n, chapter_id))

            # JP: retirada de los problemas de la coleccion que ya no vienen.
            if col.get("retire_missing") is True:
                keep = {str(p["problem_id"]) for ch in col["chapters"] for p in ch["problems"]}
                visible = con.execute(
                    "SELECT problem_id FROM problems WHERE source=? AND set_id=? AND hidden=0",
                    (source, set_id),
                ).fetchall()
                for r in visible:
                    if str(r["problem_id"]) not in keep:
                        con.execute(
                            "UPDATE problems SET hidden=1 WHERE source=? AND problem_id=?",
                            (source, r["problem_id"]),
                        )
                        stats["problems_retired"] += 1
                # Un problema que cambia de capitulo deja desfasado el contador
                # del capitulo viejo: se recalculan todos los de la coleccion.
                con.execute(
                    """UPDATE chapters SET problem_count =
                         (SELECT COUNT(*) FROM problems WHERE problems.chapter_id = chapters.id)
                       WHERE source=? AND set_id=?""",
                    (source, set_id),
                )

            agg = con.execute(
                """SELECT COUNT(*) AS chapter_count, SUM(problem_count) AS num_problems,
                          AVG(diff_avg) AS avg_diff
                   FROM chapters WHERE source=? AND set_id=?""",
                (source, set_id),
            ).fetchone()
            avg_diff = round(agg["avg_diff"]) if agg["avg_diff"] is not None else None
            con.execute(
                """INSERT INTO collections
                   (source, set_id, name, folder, difficulty_raw, difficulty_num,
                    num_problems, on_disk, chapter_count)
                   VALUES (?, ?, ?, ?, NULL, ?, ?, 1, ?)
                   ON CONFLICT(source, set_id) DO UPDATE SET
                     name=excluded.name, folder=excluded.folder,
                     difficulty_num=excluded.difficulty_num,
                     num_problems=excluded.num_problems,
                     on_disk=excluded.on_disk,
                     chapter_count=excluded.chapter_count""",
                (source, set_id, col_folder, col_folder, avg_diff,
                 agg["num_problems"] or 0, agg["chapter_count"] or 0),
            )
            stats["collections"] += 1

        con.commit()

    return stats


def handle_sync_sm2_pull(qs):
    """Devuelve registros sm2_state actualizados desde el timestamp indicado.

    Fase 1 (3.10): se usa >= en lugar de > para que, con resolución de
    segundo, un registro escrito en el mismo segundo que el cursor no quede
    excluido para siempre. El cliente aplica LWW, así que re-recibir el
    registro frontera es un no-op inocuo.
    """
    since = qs.get("since", ["1970-01-01T00:00:00Z"])[0]
    with db_connect() as con:
        rows = rows_to_list(
            con.execute(
                "SELECT * FROM sm2_state WHERE updated_at >= ? ORDER BY updated_at ASC",
                (since,),
            ).fetchall()
        )
        # SB1: borrados de sm2_state desde el cursor (mismo >= que arriba). Los
        # clientes antiguos ignoran la clave.
        deleted = rows_to_list(
            con.execute(
                "SELECT source, problem_id, deleted_at FROM sm2_tombstones WHERE deleted_at >= ? ORDER BY deleted_at ASC",
                (since,),
            ).fetchall()
        )
    return {"sm2_state": rows, "sm2_deleted": deleted}


def handle_sync_sm2_push(body):
    """Recibe registros sm2_state del cliente y los inserta/actualiza."""
    records = body.get("sm2_state", [])
    # ── Validación de entrada (Fase 1, 3.11) ──
    if not isinstance(records, list):
        return {"error": "sm2_state must be a list"}, 400
    required = (
        "source",
        "problem_id",
        "due_date",
        "interval",
        "easiness",
        "repetitions",
        "updated_at",
    )
    for r in records:
        if not isinstance(r, dict) or any(f not in r for f in required):
            return {"error": "invalid sm2_state entry"}, 400
    with db_connect() as con:
        for r in records:
            existing = con.execute(
                "SELECT updated_at FROM sm2_state WHERE source=? AND problem_id=?",
                (r["source"], r["problem_id"]),
            ).fetchone()
            # SB1: un estado igual o anterior a su tombstone es una copia vieja
            # de un borrado (p.ej. de un dispositivo que aun no ha recibido el
            # tombstone): no se resucita. Uno posterior (el problema vuelve a
            # estudiarse en un run) gana y se inserta con normalidad.
            tomb = con.execute(
                "SELECT deleted_at FROM sm2_tombstones WHERE source=? AND problem_id=?",
                (r["source"], str(r["problem_id"])),
            ).fetchone()
            if tomb is not None and r["updated_at"] <= tomb[0]:
                continue
            # Solo actualizar si el registro del cliente es mas reciente
            if existing is None or r["updated_at"] > existing[0]:
                con.execute(
                    """
                    INSERT INTO sm2_state (source, problem_id, due_date, interval, easiness, repetitions, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(source, problem_id) DO UPDATE SET
                        due_date    = excluded.due_date,
                        interval    = excluded.interval,
                        easiness    = excluded.easiness,
                        repetitions = excluded.repetitions,
                        updated_at  = excluded.updated_at
                """,
                    (
                        r["source"],
                        r["problem_id"],
                        r["due_date"],
                        r["interval"],
                        r["easiness"],
                        r["repetitions"],
                        r["updated_at"],
                    ),
                )
        con.commit()
    return {"ok": True, "count": len(records)}


def handle_sync_static_version(qs):
    # T33: la version cambia si se anaden problemas (MAX(rowid)) O si cambian las
    # dificultades (problems.difficulty_num, chapters.diff_min/max/avg). Antes solo
    # miraba MAX(rowid), asi que un reimport que solo cambiaba dificultades no llegaba
    # a los dispositivos. Checksum ponderado por rowid/id (detecta intercambios) con
    # terminos pequenos para que SUM no desborde; NULL se distingue de cualquier valor.
    with db_connect() as con:
        mx = con.execute("SELECT MAX(rowid) FROM problems").fetchone()[0] or 0
        cp = con.execute(
            "SELECT COALESCE(SUM((rowid % 1009 + 1) * (COALESCE(difficulty_num, -1) + 2)), 0) "
            "FROM problems").fetchone()[0]
        cc = con.execute(
            "SELECT COALESCE(SUM((id % 1009 + 1) * ((COALESCE(diff_min, -1) + 2) "
            "+ 3 * (COALESCE(diff_max, -1) + 2) + 7 * (COALESCE(diff_avg, -1) + 2))), 0) "
            "FROM chapters").fetchone()[0]
    if not mx:
        return {"version": 0}
    return {"version": mx * 2147483647 + (cp * 31 + cc) % 2147483647}


def handle_sync_games(qs):
    """Devuelve todas las game_collections y games."""
    with db_connect() as con:
        game_collections = rows_to_list(
            con.execute("SELECT * FROM game_collections").fetchall()
        )
        games = rows_to_list(con.execute("SELECT * FROM games").fetchall())
    return {"game_collections": game_collections, "games": games}


# ── Estado del player (lecciones estudiadas / grabadas) ──────────────────────
# Fichero JSON junto al .db. Por lección se guarda {"v": bool, "t": ISO}; gana
# la última escritura de cada lección (t mayor o igual), así dos dispositivos no
# se pisan la lista entera y desmarcar una lección no necesita lápidas aparte.
PLAYER_STATE_PATH = os.path.join(SCRIPT_DIR, "player_state.json")
PLAYER_STATE_KINDS = ("studied", "recorded")


def _player_state_load():
    try:
        with open(PLAYER_STATE_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError:
        data = {}
    if not isinstance(data, dict):
        data = {}
    for k in PLAYER_STATE_KINDS:
        if not isinstance(data.get(k), dict):
            data[k] = {}
    return data


def _player_state_save(data):
    tmp = PLAYER_STATE_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)
    os.replace(tmp, PLAYER_STATE_PATH)  # escritura atómica


def handle_get_player_state(qs):
    """Devuelve {studied:[ids], recorded:[ids]} con las lecciones marcadas, y
    studied_recent {id: ISO}: las marcadas desde ayer (UTC), para que la app sepa
    si hoy (día local del cliente) ya se ha estudiado algo."""
    data = _player_state_load()
    out = {
        k: sorted(int(i) for i, e in data[k].items() if e.get("v"))
        for k in PLAYER_STATE_KINDS
    }
    since = (datetime.now(timezone.utc) - timedelta(days=1)).strftime("%Y-%m-%d")
    out["studied_recent"] = {
        i: e["t"] for i, e in data["studied"].items() if e.get("v") and e.get("t", "")[:10] >= since
    }
    return out


def handle_post_player_state(body):
    """Aplica operaciones sueltas: {kind,id,value[,t]} o {ops:[...]}.

    Idempotente y de última escritura por lección. Devuelve el estado final.
    """
    ops = body.get("ops") if "ops" in body else [body]
    if not isinstance(ops, list) or len(ops) > 5000:
        raise ValueError("ops")
    data = _player_state_load()
    now = now_iso()
    for op in ops:
        kind = op["kind"]
        if kind not in PLAYER_STATE_KINDS:
            raise ValueError("kind")
        lesson_id = str(int(op["id"]))
        value = op["value"]
        if not isinstance(value, bool):
            raise ValueError("value")
        t = op.get("t") or now
        if not isinstance(t, str) or len(t) > 40:
            raise ValueError("t")
        cur = data[kind].get(lesson_id)
        if cur is None or t >= cur.get("t", ""):
            data[kind][lesson_id] = {"v": value, "t": t}
    _player_state_save(data)
    return handle_get_player_state({})


def handle_sync_pull(qs):
    """Devuelve attempts y runs nuevos desde los IDs indicados."""
    since_attempt_id = int(qs.get("since_attempt_id", ["0"])[0])
    since_run_id = int(qs.get("since_run_id", ["0"])[0])
    with db_connect() as con:
        # run_uuid acompaña a cada attempt para que los clientes nuevos puedan
        # remapear run_id a su id LOCAL (los ids del servidor ya no se reutilizan
        # como PK local; ver colisión de ids en la auditoría). Los clientes
        # antiguos ignoran la clave extra.
        attempts = rows_to_list(
            con.execute(
                """SELECT a.*, r.uuid AS run_uuid FROM attempts a
                   LEFT JOIN runs r ON r.id = a.run_id
                   WHERE a.id > ? ORDER BY a.id ASC""",
                (since_attempt_id,),
            ).fetchall()
        )
        runs = rows_to_list(
            con.execute(
                "SELECT * FROM runs WHERE id > ? ORDER BY id ASC", (since_run_id,)
            ).fetchall()
        )
        # run_items de los runs devueltos
        run_ids = [r["id"] for r in runs]
        run_items = []
        if run_ids:
            placeholders = ",".join("?" * len(run_ids))
            run_items = rows_to_list(
                con.execute(
                    f"SELECT * FROM run_items WHERE run_id IN ({placeholders})", run_ids
                ).fetchall()
            )
    return {"attempts": attempts, "runs": runs, "run_items": run_items}


def _run_frozen(status, closed_at, now=None):
    """SV1: True si el run está cerrado desde hace más de RUN_FROZEN_DAYS."""
    if status != "closed" or not closed_at:
        return False
    try:
        closed = datetime.strptime(closed_at[:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=timezone.utc)
    except ValueError:
        return False
    now = now or datetime.now(timezone.utc)
    return now - closed > timedelta(days=RUN_FROZEN_DAYS)


def handle_sync_push(body):
    """
    Recibe attempts y runs del móvil e inserta los que no existen.
    - attempts: deduplicados por uuid (si existe) o por (source, problem_id, created_at)
    - runs: deduplicados por uuid
    Devuelve IDs asignados por el servidor para que el móvil actualice su DB.
    """
    attempts_in = body.get("attempts", [])
    runs_in = body.get("runs", [])

    # ── Validación de entrada (Fase 1, 3.11) ──
    if not isinstance(attempts_in, list) or not isinstance(runs_in, list):
        return {"error": "attempts/runs must be lists"}, 400
    for a in attempts_in:
        if not isinstance(a, dict):
            return {"error": "invalid attempt entry"}, 400
        for f in ("source", "problem_id", "result", "created_at"):
            if f not in a:
                return {"error": f"attempt missing field: {f}"}, 400
        if a["result"] not in ("correct", "wrong"):
            return {"error": "invalid attempt result"}, 400
        su = a.get("session_uuid")  # FC1: opcional; los clientes antiguos no lo envían
        if su is not None and (not isinstance(su, str) or not su or len(su) > 64):
            return {"error": "invalid attempt session_uuid"}, 400
    for r in runs_in:
        if not isinstance(r, dict):
            return {"error": "invalid run entry"}, 400
        if not r.get("uuid"):
            continue  # los runs sin uuid se ignoran (comportamiento previo)
        for f in ("source", "type", "status", "total", "done", "started_at"):
            if f not in r:
                return {"error": f"run missing field: {f}"}, 400
        if not isinstance(r.get("run_items", []), list):
            return {"error": "invalid run_items"}, 400

    log.info("sync/push: %d runs, %d attempts", len(runs_in), len(attempts_in))

    inserted_attempts = []  # {client_id, server_id}
    inserted_runs = []  # {client_uuid, server_id}

    with db_connect() as con:
        # ── Runs primero (para poder mapear run_id en attempts) ──
        client_to_server_run_id = {}  # client run_id → server run_id

        # ── Runs ──
        for r in runs_in:
            uuid = r.get("uuid")
            if not uuid:
                continue
            existing = con.execute(
                "SELECT id, status, closed_at FROM runs WHERE uuid=?", (uuid,)
            ).fetchone()
            if existing and _run_frozen(existing[1], existing[2]):
                # SV1: run cerrado hace más de RUN_FROZEN_DAYS: se ignoran los
                # cambios (un dispositivo con datos viejos no reescribe historia).
                server_run_id = existing[0]
                log.info("sync/push: run %s congelado, cambios ignorados", uuid)
            elif existing:
                server_run_id = existing[0]
                # Actualizar status/done/closed_at si ha cambiado
                con.execute(
                    """
                    UPDATE runs SET status=?, done=?, closed_at=?
                    WHERE id=?
                """,
                    (r["status"], r["done"], r.get("closed_at"), server_run_id),
                )
                # Actualizar resultados de run_items
                for item in r.get("run_items", []):
                    if item.get("result"):
                        con.execute(
                            "UPDATE run_items SET result=? WHERE run_id=? AND problem_id=?",
                            (item["result"], server_run_id, item["problem_id"]),
                        )
            else:
                cur = con.execute(
                    """
                    INSERT INTO runs (source, set_id, chapter_id, vc_id, type, status,
                                      total, done, started_at, closed_at, uuid)
                    VALUES (?,?,?,?,?,?,?,?,?,?,?)
                """,
                    (
                        r["source"],
                        r.get("set_id"),
                        r.get("chapter_id"),
                        r.get("vc_id"),
                        r["type"],
                        r["status"],
                        r["total"],
                        r["done"],
                        r["started_at"],
                        r.get("closed_at"),
                        uuid,
                    ),
                )
                server_run_id = cur.lastrowid

                # run_items
                for item in r.get("run_items", []):
                    con.execute(
                        """
                        INSERT OR IGNORE INTO run_items (run_id, source, problem_id, order_in_run, result)
                        VALUES (?,?,?,?,?)
                    """,
                        (
                            server_run_id,
                            item["source"],
                            item["problem_id"],
                            item["order_in_run"],
                            item.get("result"),
                        ),
                    )

            inserted_runs.append({"client_uuid": uuid, "server_id": server_run_id})
            client_run_id = r.get("id") or r.get("client_id")
            if client_run_id is not None:
                client_to_server_run_id[int(client_run_id)] = server_run_id

        # ── Attempts ──
        for a in attempts_in:
            uuid = a.get("uuid")
            if uuid:
                existing = con.execute(
                    "SELECT id FROM attempts WHERE uuid=?", (uuid,)
                ).fetchone()
            else:
                existing = con.execute(
                    "SELECT id FROM attempts WHERE source=? AND problem_id=? AND created_at=?",
                    (a["source"], a["problem_id"], a["created_at"]),
                ).fetchone()
            if existing:
                inserted_attempts.append(
                    {"client_id": a.get("client_id"), "server_id": existing[0]}
                )
                continue

            # mapear run_id del cliente al del servidor
            client_run_id = a.get("run_id")
            if client_run_id is not None:
                server_run_id = client_to_server_run_id.get(int(client_run_id))
                if server_run_id is None:
                    # El run ya existía en el servidor — buscarlo por uuid en el payload
                    run_data = next(
                        (
                            r
                            for r in runs_in
                            if (r.get("id") or r.get("client_id")) == int(client_run_id)
                        ),
                        None,
                    )
                    if run_data and run_data.get("uuid"):
                        row = con.execute(
                            "SELECT id FROM runs WHERE uuid=?", (run_data["uuid"],)
                        ).fetchone()
                        if row:
                            server_run_id = row[0]
                if server_run_id is None and a.get("run_uuid"):
                    # Fase 1 (3.1): los clientes nuevos adjuntan run_uuid a cada
                    # attempt; permite resolver el run aunque ese run no viaje
                    # en este push (p. ej. ya sincronizado). Los clientes
                    # antiguos no envían run_uuid: se conserva el fallback previo.
                    row = con.execute(
                        "SELECT id FROM runs WHERE uuid=?", (a["run_uuid"],)
                    ).fetchone()
                    if row:
                        server_run_id = row[0]
            else:
                server_run_id = None

            cur = con.execute(
                "INSERT INTO attempts (source, problem_id, run_id, result, time_ms, created_at, uuid, session_uuid) VALUES (?,?,?,?,?,?,?,?)",
                (
                    a["source"],
                    a["problem_id"],
                    server_run_id,
                    a["result"],
                    a.get("time_ms"),
                    a["created_at"],
                    uuid,
                    a.get("session_uuid"),  # FC1
                ),
            )
            inserted_attempts.append(
                {"client_id": a.get("client_id"), "server_id": cur.lastrowid}
            )

        con.commit()

    return {"ok": True, "attempts": inserted_attempts, "runs": inserted_runs}


def handle_sync_check_runs(body):
    uuids = body.get("uuids", [])
    if not isinstance(uuids, list):
        return {"error": "uuids must be a list"}, 400
    if not uuids:
        return {"missing": []}
    with db_connect() as con:
        placeholders = ",".join("?" * len(uuids))
        existing = con.execute(
            f"SELECT uuid FROM runs WHERE uuid IN ({placeholders})", uuids
        ).fetchall()
    existing_set = {r[0] for r in existing}
    missing = [u for u in uuids if u not in existing_set]
    log.info(
        "check_runs: recibidos=%d existentes=%d missing=%d",
        len(uuids),
        len(existing_set),
        len(missing),
    )
    return {"missing": missing}


def handle_sync_chapter_visibility(body):
    """T34: sincronización del flag mostrar de chapters.

    El cliente envía SOLO los capítulos que ha cambiado localmente; el servidor
    los aplica y responde con la tabla completa (id, mostrar), que el cliente
    toma como verdad salvo en sus cambios aún pendientes. Sustituye a
    PUT /sync/chapters_mostrar (empujaba la tabla entera y no devolvía nada:
    el último dispositivo en sincronizar pisaba al resto) y a
    PUT /db/chapter/mostrar. No crea filas: un id inexistente se ignora.
    """
    chapters = body.get("chapters")
    if not isinstance(chapters, list):
        return {"error": "chapters (list) required"}, 400
    normalized = []
    for ch in chapters:
        if not isinstance(ch, dict) or "id" not in ch or ch.get("mostrar") not in (0, 1):
            return {"error": "invalid chapter entry"}, 400
        try:
            normalized.append((int(ch["mostrar"]), int(ch["id"])))
        except (TypeError, ValueError):
            return {"error": "invalid chapter entry"}, 400
    updated = 0
    with db_connect() as con:
        for mostrar, chapter_id in normalized:
            cur = con.execute(
                "UPDATE chapters SET mostrar=? WHERE id=? AND mostrar<>?",
                (mostrar, chapter_id, mostrar),
            )
            updated += cur.rowcount
        con.commit()
        rows = rows_to_list(
            con.execute("SELECT id, mostrar FROM chapters ORDER BY id").fetchall()
        )
    if updated:
        log.info("chapter_visibility: %d capítulos cambiados", updated)
    return {"chapters": rows, "updated": updated}


def handle_get_chapter_mostrar_by_name(qs):
    """LP1: flag mostrar de los capítulos de una source, identificados por
    nombre de colección + nombre de capítulo (clave estable entre BDs; los id
    son autoincrementales). Lo usa lessons.html para el botón Show."""
    source = qs.get("source", [None])[0]
    if not source:
        return {"error": "source required"}, 400
    with db_connect() as con:
        rows = rows_to_list(
            con.execute(
                """SELECT col.name AS collection, ch.name AS chapter, ch.mostrar
                   FROM chapters ch
                   JOIN collections col ON col.source = ch.source AND col.set_id = ch.set_id
                   WHERE ch.source = ?
                   ORDER BY col.set_id, ch.chapter_num""",
                (source,),
            ).fetchall()
        )
    return {"chapters": rows}


def handle_put_chapter_mostrar_by_name(body):
    """LP1: cambia mostrar de UN capítulo identificado por source + nombre de
    colección + nombre de capítulo. Mismo UPDATE que T34; el cliente
    tsumevault.html lo recibe en su siguiente sync (/sync/chapter_visibility).
    No crea filas: si no existe (o el nombre es ambiguo) responde 404."""
    source = body.get("source")
    collection = body.get("collection")
    chapter = body.get("chapter")
    mostrar = body.get("mostrar")
    if not all(isinstance(v, str) and v for v in (source, collection, chapter)) \
            or mostrar not in (0, 1) or isinstance(mostrar, bool):
        return {"error": "source, collection, chapter (text) and mostrar (0/1) required"}, 400
    with db_connect() as con:
        ids = [
            r[0]
            for r in con.execute(
                """SELECT ch.id FROM chapters ch
                   JOIN collections col ON col.source = ch.source AND col.set_id = ch.set_id
                   WHERE ch.source = ? AND col.name = ? AND ch.name = ?""",
                (source, collection, chapter),
            ).fetchall()
        ]
        if len(ids) != 1:
            return {"error": "chapter not found"}, 404
        cur = con.execute(
            "UPDATE chapters SET mostrar=? WHERE id=? AND mostrar<>?",
            (mostrar, ids[0], mostrar),
        )
        con.commit()
        final = con.execute("SELECT mostrar FROM chapters WHERE id=?", (ids[0],)).fetchone()[0]
    if cur.rowcount:
        log.info("chapter_mostrar_by_name: %s / %s / %s -> %d", source, collection, chapter, mostrar)
    return {"collection": collection, "chapter": chapter, "mostrar": final}


# LP2: lección -> capítulos por la ruta del SGF ("guo_juan/problems_std/<lessonId>/x.sgf").
# Una lección de Guo Juan puede repartirse entre varios trozos "(i/n)" de la BD.
LESSON_SGF_RE = re.compile(r"^[^/]+/[^/]+/(\d+)/[^/]+$")
LP2_MAX_LESSONS = 500


def lesson_chapters(con, source):
    """{lessonId: [chapter_id, ...]} (ids ordenados) a partir de problems.sgf_path."""
    m = {}
    for path, cid in con.execute(
        "SELECT sgf_path, chapter_id FROM problems WHERE source=? AND chapter_id IS NOT NULL",
        (source,),
    ):
        mt = LESSON_SGF_RE.match(path or "")
        if mt:
            m.setdefault(int(mt.group(1)), set()).add(cid)
    return {lid: sorted(c) for lid, c in m.items()}


def handle_get_chapter_mostrar_by_lesson(qs):
    """LP2: para lessons.html (fuentes cuya lección se deduce de la ruta del SGF,
    p. ej. guo_juan): qué capítulos tiene cada lección y su flag mostrar."""
    source = qs.get("source", [None])[0]
    if not source:
        return {"error": "source required"}, 400
    with db_connect() as con:
        lessons = lesson_chapters(con, source)
        mostrar = {
            str(cid): m
            for cid, m in con.execute("SELECT id, mostrar FROM chapters WHERE source=?", (source,))
        }
    return {"lessons": {str(k): v for k, v in lessons.items()}, "mostrar": mostrar}


def handle_put_chapter_mostrar_by_lesson(body):
    """LP2: pone mostrar en TODOS los capítulos que contienen problemas de esas
    lecciones (un grupo de Guo Juan son varios trozos). Mismo UPDATE que LP1/T34;
    tsumevault.html lo recibe en su siguiente sync. No crea filas: si ninguna
    lección tiene capítulos responde 404."""
    source = body.get("source")
    ids = body.get("lesson_ids")
    mostrar = body.get("mostrar")
    if not (isinstance(source, str) and source) \
            or not isinstance(ids, list) or not 0 < len(ids) <= LP2_MAX_LESSONS \
            or not all(isinstance(i, int) and not isinstance(i, bool) for i in ids) \
            or mostrar not in (0, 1) or isinstance(mostrar, bool):
        return {"error": f"source (text), lesson_ids (1..{LP2_MAX_LESSONS} ints) and mostrar (0/1) required"}, 400
    with db_connect() as con:
        lessons = lesson_chapters(con, source)
        cids = sorted({c for i in ids for c in lessons.get(i, [])})
        if not cids:
            return {"error": "chapter not found"}, 404
        marks = ",".join("?" * len(cids))
        cur = con.execute(
            f"UPDATE chapters SET mostrar=? WHERE source=? AND id IN ({marks}) AND mostrar<>?",
            (mostrar, source, *cids, mostrar),
        )
        con.commit()
        final = {
            str(cid): m
            for cid, m in con.execute(f"SELECT id, mostrar FROM chapters WHERE id IN ({marks})", cids)
        }
    if cur.rowcount:
        log.info("chapter_mostrar_by_lesson: %s / %s -> %d (%d capitulos)", source, ids[:5], mostrar, cur.rowcount)
    return {"mostrar": final}


def handle_sync_problems_hidden(body):
    """T13: merge de problemas ocultos (borrado lógico).

    El cliente envía la lista de sus ocultos locales; el servidor marca
    hidden=1 en esas filas (UNIÓN: este endpoint nunca pone 0 — des-ocultar
    se hace manualmente en la BD) y responde con la lista completa de
    ocultos resultante, que el cliente aplica como verdad absoluta. Así un
    UPDATE manual hidden=0 en el servidor se propaga solo a los clientes.
    No crea filas: un problem_id inexistente en el catálogo se ignora.
    """
    problems = body.get("problems")
    if not isinstance(problems, list):
        return {"error": "problems (list) required"}, 400
    normalized = []
    for pr in problems:
        if not isinstance(pr, dict) or "source" not in pr or "problem_id" not in pr:
            return {"error": "invalid problem entry"}, 400
        normalized.append((str(pr["source"]), str(pr["problem_id"])))
    updated = 0
    with db_connect() as con:
        for source, problem_id in normalized:
            cur = con.execute(
                "UPDATE problems SET hidden=1 WHERE source=? AND problem_id=? AND hidden=0",
                (source, problem_id),
            )
            updated += cur.rowcount
        con.commit()
        rows = rows_to_list(
            con.execute(
                "SELECT source, problem_id FROM problems WHERE hidden=1"
            ).fetchall()
        )
    if updated:
        log.info("problems_hidden: %d problemas ocultados; total ocultos=%d", updated, len(rows))
    return {"hidden": rows, "updated": updated}


def _norm_tag(t):
    """T23: normaliza un nombre de tag; None si no es válido."""
    if not isinstance(t, str):
        return None
    t = " ".join(t.split())
    if not t or len(t) > 40:
        return None
    return t


def handle_sync_tags(body):
    """T23: merge del dominio de tags (UNIÓN: nunca borra). El cliente envía
    sus tags locales; el servidor inserta los que falten y responde con la
    lista completa, que el cliente aplica como verdad (borrando solo tags
    locales ya confirmados que hayan desaparecido, ver doSync)."""
    tags = body.get("tags")
    if not isinstance(tags, list):
        return {"error": "tags (list) required"}, 400
    normalized = []
    for t in tags:
        nt = _norm_tag(t)
        if nt is None:
            return {"error": "invalid tag"}, 400
        normalized.append(nt)
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    added = 0
    with db_connect() as con:
        for t in normalized:
            cur = con.execute("INSERT OR IGNORE INTO tags (tag, created_at) VALUES (?,?)", (t, now))
            added += cur.rowcount
        con.commit()
        rows = [r[0] for r in con.execute("SELECT tag FROM tags ORDER BY tag COLLATE NOCASE").fetchall()]
    if added:
        log.info("tags: %d tags nuevos; total=%d", added, len(rows))
    return {"tags": rows, "added": added}


def handle_sync_tags_delete(body):
    """T23: borra un tag del dominio. 409 si tiene asignaciones activas."""
    tag = _norm_tag(body.get("tag"))
    if tag is None:
        return {"error": "tag required"}, 400
    with db_connect() as con:
        in_use = con.execute(
            "SELECT COUNT(*) FROM problem_tags WHERE tag=? AND active=1", (tag,)
        ).fetchone()[0]
        if in_use:
            return {"error": "tag in use", "in_use": in_use}, 409
        con.execute("DELETE FROM problem_tags WHERE tag=?", (tag,))  # tombstones inactivos
        cur = con.execute("DELETE FROM tags WHERE tag=?", (tag,))
        con.commit()
        rows = [r[0] for r in con.execute("SELECT tag FROM tags ORDER BY tag COLLATE NOCASE").fetchall()]
    log.info("tags: borrado %r (%d filas)", tag, cur.rowcount)
    return {"ok": True, "deleted": cur.rowcount, "tags": rows}


def handle_sync_problem_tags_pull(qs):
    """T23: asignaciones actualizadas desde el cursor (>=, igual que sm2)."""
    since = qs.get("since", ["1970-01-01T00:00:00Z"])[0]
    with db_connect() as con:
        rows = rows_to_list(
            con.execute(
                "SELECT source, problem_id, tag, active, updated_at FROM problem_tags WHERE updated_at >= ? ORDER BY updated_at ASC",
                (since,),
            ).fetchall()
        )
    return {"problem_tags": rows}


def handle_sync_problem_tags_push(body):
    """T23: recibe asignaciones del cliente y aplica LWW por updated_at.
    Inserta en tags el nombre si faltara (defensivo: nunca asignaciones
    huérfanas). No crea problems: una asignación a un problem inexistente
    se ignora (el audit T23b vigila los huérfanos)."""
    records = body.get("problem_tags", [])
    if not isinstance(records, list):
        return {"error": "problem_tags must be a list"}, 400
    required = ("source", "problem_id", "tag", "active", "updated_at")
    normalized = []
    for r in records:
        if not isinstance(r, dict) or any(f not in r for f in required):
            return {"error": "invalid problem_tags entry"}, 400
        tag = _norm_tag(r["tag"])
        if tag is None or r["active"] not in (0, 1) or not isinstance(r["updated_at"], str):
            return {"error": "invalid problem_tags entry"}, 400
        normalized.append((str(r["source"]), str(r["problem_id"]), tag, int(r["active"]), r["updated_at"]))
    applied = 0
    with db_connect() as con:
        for source, problem_id, tag, active, updated_at in normalized:
            exists_p = con.execute(
                "SELECT 1 FROM problems WHERE source=? AND problem_id=?", (source, problem_id)
            ).fetchone()
            if not exists_p:
                continue
            existing = con.execute(
                "SELECT updated_at FROM problem_tags WHERE source=? AND problem_id=? AND tag=?",
                (source, problem_id, tag),
            ).fetchone()
            if existing is None or updated_at > existing[0]:
                con.execute("INSERT OR IGNORE INTO tags (tag, created_at) VALUES (?,?)", (tag, updated_at))
                con.execute(
                    """INSERT INTO problem_tags (source, problem_id, tag, active, updated_at)
                       VALUES (?,?,?,?,?)
                       ON CONFLICT(source, problem_id, tag) DO UPDATE SET
                         active=excluded.active, updated_at=excluded.updated_at""",
                    (source, problem_id, tag, active, updated_at),
                )
                applied += 1
        con.commit()
    return {"ok": True, "applied": applied}


# ── J2: progreso de josekis ──────────────────────────────────────────────────


def handle_sync_joseki_sm2_pull(qs):
    """J2: estado SM-2 de tarjetas de josekis desde el cursor (>=, igual que
    sm2: el registro frontera se reenvía y el LWW del cliente lo hace inocuo)."""
    since = qs.get("since", ["1970-01-01T00:00:00Z"])[0]
    with db_connect() as con:
        rows = rows_to_list(
            con.execute(
                "SELECT * FROM joseki_sm2 WHERE updated_at >= ? ORDER BY updated_at ASC",
                (since,),
            ).fetchall()
        )
    return {"joseki_sm2": rows}


def handle_sync_joseki_sm2_push(body):
    """J2: recibe estado SM-2 de tarjetas y aplica LWW por updated_at."""
    records = body.get("joseki_sm2", [])
    if not isinstance(records, list):
        return {"error": "joseki_sm2 must be a list"}, 400
    required = ("card_id", "due_date", "interval", "easiness", "repetitions", "updated_at")
    for r in records:
        if not isinstance(r, dict) or any(f not in r for f in required):
            return {"error": "invalid joseki_sm2 entry"}, 400
        if not isinstance(r["card_id"], str) or not r["card_id"] or not isinstance(r["updated_at"], str):
            return {"error": "invalid joseki_sm2 entry"}, 400
    applied = 0
    with db_connect() as con:
        for r in records:
            existing = con.execute(
                "SELECT updated_at FROM joseki_sm2 WHERE card_id=?", (r["card_id"],)
            ).fetchone()
            if existing is None or r["updated_at"] > existing[0]:
                con.execute(
                    """INSERT INTO joseki_sm2 (card_id, due_date, interval, easiness, repetitions, updated_at)
                       VALUES (?, ?, ?, ?, ?, ?)
                       ON CONFLICT(card_id) DO UPDATE SET
                         due_date=excluded.due_date, interval=excluded.interval,
                         easiness=excluded.easiness, repetitions=excluded.repetitions,
                         updated_at=excluded.updated_at""",
                    (r["card_id"], r["due_date"], r["interval"], r["easiness"],
                     r["repetitions"], r["updated_at"]),
                )
                applied += 1
        con.commit()
    return {"ok": True, "count": len(records), "applied": applied}


def handle_sync_joseki_attempts_pull(qs):
    """J2: historial de intentos de josekis con id > since_id."""
    since_id = int(qs.get("since_id", ["0"])[0])
    with db_connect() as con:
        rows = rows_to_list(
            con.execute(
                "SELECT * FROM joseki_attempts WHERE id > ? ORDER BY id ASC", (since_id,)
            ).fetchall()
        )
    return {"joseki_attempts": rows}


def handle_sync_joseki_attempts_push(body):
    """J2: inserta intentos nuevos (dedupe por uuid: re-enviar es inocuo).
    result 'correct'|'wrong' (J-26: pista o fallo = wrong); hint 0/1."""
    records = body.get("joseki_attempts", [])
    if not isinstance(records, list):
        return {"error": "joseki_attempts must be a list"}, 400
    normalized = []
    for a in records:
        if not isinstance(a, dict):
            return {"error": "invalid joseki_attempts entry"}, 400
        for f in ("uuid", "card_id", "result", "created_at"):
            if not isinstance(a.get(f), str) or not a.get(f):
                return {"error": f"joseki attempt missing field: {f}"}, 400
        if a["result"] not in ("correct", "wrong"):
            return {"error": "invalid joseki attempt result"}, 400
        hint = a.get("hint", 0)
        if hint not in (0, 1):
            return {"error": "invalid joseki attempt hint"}, 400
        tm = a.get("time_ms")
        if tm is not None and (isinstance(tm, bool) or not isinstance(tm, int)):
            return {"error": "invalid joseki attempt time_ms"}, 400
        normalized.append((a["uuid"], a["card_id"], a["result"], int(hint), tm, a["created_at"]))
    inserted = 0
    with db_connect() as con:
        for row in normalized:
            cur = con.execute(
                """INSERT OR IGNORE INTO joseki_attempts (uuid, card_id, result, hint, time_ms, created_at)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                row,
            )
            inserted += cur.rowcount
        con.commit()
    return {"ok": True, "inserted": inserted, "skipped": len(normalized) - inserted}


# ── FC1: Focus (LWW por updated_at en las tres tablas) ───────────────────────

_FOCUS_TABLES = {
    # tabla: (columnas en orden, columnas clave)
    "focus": (("uuid", "name", "archived", "deleted", "created_at", "updated_at"), ("uuid",)),
    "focus_chapters": (("focus_uuid", "chapter_id", "promoted", "active", "updated_at"),
                       ("focus_uuid", "chapter_id")),
    "focus_sessions": (("uuid", "focus_uuid", "started_at", "ended_at", "completed", "updated_at"),
                       ("uuid",)),
}


def _focus_str(v, maxlen=64):
    return isinstance(v, str) and 0 < len(v) <= maxlen


def _focus_flag(v):
    return not isinstance(v, (bool, float)) and v in (0, 1)


def _focus_validate(table, r):
    """FC1: devuelve la tupla normalizada o None si la fila no es válida."""
    if not isinstance(r, dict) or not _focus_str(r.get("updated_at"), 40):
        return None
    if table == "focus":
        name = r.get("name")
        if not _focus_str(r.get("uuid")) or not isinstance(name, str):
            return None
        name = " ".join(name.split())
        if not name or len(name) > 60:
            return None
        if not _focus_flag(r.get("archived")) or not _focus_flag(r.get("deleted")):
            return None
        if not _focus_str(r.get("created_at"), 40):
            return None
        return (r["uuid"], name, int(r["archived"]), int(r["deleted"]), r["created_at"], r["updated_at"])
    if table == "focus_chapters":
        cid = r.get("chapter_id")
        if not _focus_str(r.get("focus_uuid")) or isinstance(cid, bool) or not isinstance(cid, int):
            return None
        if not _focus_flag(r.get("promoted")) or not _focus_flag(r.get("active")):
            return None
        return (r["focus_uuid"], cid, int(r["promoted"]), int(r["active"]), r["updated_at"])
    # focus_sessions
    ended = r.get("ended_at")
    if not _focus_str(r.get("uuid")) or not _focus_str(r.get("focus_uuid")):
        return None
    if not _focus_str(r.get("started_at"), 40) or not (ended is None or _focus_str(ended, 40)):
        return None
    if not _focus_flag(r.get("completed")):
        return None
    return (r["uuid"], r["focus_uuid"], r["started_at"], ended, int(r["completed"]), r["updated_at"])


def handle_sync_focus_pull(qs):
    """FC1: filas de las tres tablas de Focus con updated_at >= since (la
    frontera se reenvía y el LWW del cliente la hace inocua, igual que sm2)."""
    since = qs.get("since", ["1970-01-01T00:00:00Z"])[0]
    out = {}
    with db_connect() as con:
        for table, (cols, _) in _FOCUS_TABLES.items():
            out[table] = rows_to_list(
                con.execute(
                    f"SELECT {', '.join(cols)} FROM {table} WHERE updated_at >= ? ORDER BY updated_at ASC",
                    (since,),
                ).fetchall()
            )
    return out


def handle_sync_focus_push(body):
    """FC1: recibe filas de Focus y aplica LWW por updated_at (solo gana un
    updated_at estrictamente mayor). Valida todo antes de escribir nada.
    No se exige que el Focus o el capítulo existan: el cliente es la fuente
    de esas reglas y una fila "adelantada" no rompe nada."""
    normalized = {}
    for table in _FOCUS_TABLES:
        rows = body.get(table, [])
        if not isinstance(rows, list):
            return {"error": f"{table} must be a list"}, 400
        norm = []
        for r in rows:
            t = _focus_validate(table, r)
            if t is None:
                return {"error": f"invalid {table} entry"}, 400
            norm.append(t)
        normalized[table] = norm
    applied = {}
    with db_connect() as con:
        for table, (cols, keys) in _FOCUS_TABLES.items():
            n = 0
            where = " AND ".join(f"{k}=?" for k in keys)
            upd = ", ".join(f"{c}=excluded.{c}" for c in cols if c not in keys)
            for t in normalized[table]:
                rec = dict(zip(cols, t))
                existing = con.execute(
                    f"SELECT updated_at FROM {table} WHERE {where}", tuple(rec[k] for k in keys)
                ).fetchone()
                if existing is None or rec["updated_at"] > existing[0]:
                    con.execute(
                        f"""INSERT INTO {table} ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})
                            ON CONFLICT({', '.join(keys)}) DO UPDATE SET {upd}""",
                        t,
                    )
                    n += 1
            applied[table] = n
        con.commit()
    return {"ok": True, "applied": applied}


# ── IA2: partidas contra la IA (tabla ai_games) ──────────────────────────────

_AI_GAME_COLS = ("uuid", "played_at", "my_color", "ai_level", "model", "handicap", "rules",
                 "komi", "end_type", "score", "sgf", "deleted", "updated_at")
_AI_LEVEL_RE = re.compile(r"^[a-z0-9]+:[a-z0-9_]+$")
_AI_SGF_MAX = 200_000


def _ai_num(v, lo, hi):
    return not isinstance(v, bool) and isinstance(v, (int, float)) and lo <= v <= hi


def _ai_game_validate(r):
    """IA2: devuelve la tupla en el orden de _AI_GAME_COLS o None si no es válida."""
    if not isinstance(r, dict):
        return None
    for k in ("uuid", "model"):
        if not _focus_str(r.get(k)):
            return None
    for k in ("played_at", "updated_at"):
        if not _focus_str(r.get(k), 40):
            return None
    lv = r.get("ai_level")
    if not isinstance(lv, str) or len(lv) > 40 or not _AI_LEVEL_RE.match(lv):
        return None
    hc = r.get("handicap")
    if isinstance(hc, bool) or not isinstance(hc, int) or not -9 <= hc <= 9:
        return None
    if (r.get("my_color") not in ("B", "W") or r.get("rules") not in ("japanese", "chinese")
            or r.get("end_type") not in ("passes", "resign_me", "resign_ai")):
        return None
    if not _ai_num(r.get("komi"), -50, 50) or not _ai_num(r.get("score"), -500, 500):
        return None
    sgf = r.get("sgf")
    if not isinstance(sgf, str) or not sgf or len(sgf) > _AI_SGF_MAX:
        return None
    if not _focus_flag(r.get("deleted")):
        return None
    return tuple(int(r[c]) if c == "deleted" else r[c] for c in _AI_GAME_COLS)


def handle_sync_ai_games_pull(qs):
    """IA2: partidas escritas en el servidor desde el cursor (server_at >= since:
    la frontera se reenvía y el LWW del cliente la hace inocua)."""
    since = qs.get("since", ["1970-01-01T00:00:00Z"])[0]
    with db_connect() as con:
        rows = rows_to_list(
            con.execute(
                f"SELECT {', '.join(_AI_GAME_COLS)}, server_at FROM ai_games "
                "WHERE server_at >= ? ORDER BY server_at ASC",
                (since,),
            ).fetchall()
        )
    return {"ai_games": rows}


def handle_sync_ai_games_push(body):
    """IA2: LWW por updated_at (solo gana uno estrictamente mayor). Valida todo
    antes de escribir nada. Cada fila aceptada recibe server_at = ahora."""
    rows = body.get("ai_games", [])
    if not isinstance(rows, list):
        return {"error": "ai_games must be a list"}, 400
    norm = []
    for r in rows:
        t = _ai_game_validate(r)
        if t is None:
            return {"error": "invalid ai_games entry"}, 400
        norm.append(t)
    applied = 0
    to_analyze = []   # AN4
    now = now_iso()
    upd = ", ".join(f"{c}=excluded.{c}" for c in _AI_GAME_COLS[1:]) + ", server_at=excluded.server_at"
    with db_connect() as con:
        for t in norm:
            ex = con.execute("SELECT updated_at FROM ai_games WHERE uuid=?", (t[0],)).fetchone()
            if ex is None or t[_AI_GAME_COLS.index("updated_at")] > ex[0]:
                if not t[_AI_GAME_COLS.index("deleted")]:
                    to_analyze.append(t)
                con.execute(
                    f"""INSERT INTO ai_games ({', '.join(_AI_GAME_COLS)}, server_at)
                        VALUES ({', '.join('?' * (len(_AI_GAME_COLS) + 1))})
                        ON CONFLICT(uuid) DO UPDATE SET {upd}""",
                    t + (now,),
                )
                applied += 1
        con.commit()
    _ai_enqueue_games(to_analyze)   # AN4: análisis automático (nunca afecta a la respuesta)
    if to_analyze and COUNT_MAKER is not None:
        COUNT_MAKER.wake.set()   # CT1: puede salir un tablero nuevo para contar
    return {"ok": True, "applied": applied}


def _ai_game_mine(level, my_color):
    """Color cuyos errores prepara el análisis automático. Partidas contra otro humano
    (ai_level 'human:*'): los dos colores (None)."""
    if str(level or "").startswith("human:"):
        return None
    return my_color if my_color in ("B", "W") else None


def _ai_game_label(t):
    return f"{t[_AI_GAME_COLS.index('played_at')][:10]} · {t[_AI_GAME_COLS.index('ai_level')].split(':')[-1]}"


def _ai_enqueue_games(rows):
    """AN4: pone en la cola de análisis automático las partidas recibidas. Solo memoria
    (sin BD ni motor): rápido aunque se llame con DB_LOCK tomado. Nunca lanza."""
    if not rows or AI_SERVICE is None:
        return
    for t in rows:
        try:
            AI_SERVICE.enqueue_sgf(t[_AI_GAME_COLS.index("sgf")], _ai_game_label(t),   # solo mis errores
                                   mine=_ai_game_mine(t[_AI_GAME_COLS.index("ai_level")], t[_AI_GAME_COLS.index("my_color")]))
        except Exception:  # noqa: BLE001
            logging.getLogger("tsumevault").exception("[ai] encolar partida")


# ── FP: mis partidas en servidores de Go (tabla my_games) ────────────────────

_MY_GAME_COLS = ("id", "source", "account", "played_at", "duration_s", "my_color", "my_rank", "opp_name", "opp_rank",
                 "handicap", "komi", "rules", "won", "score", "end_type", "moves", "size", "ranked", "analyze", "sgf")


def handle_sync_my_games_pull(qs):
    """FP4: partidas escritas en el servidor desde el cursor (server_at >= since), como ai_games."""
    since = qs.get("since", ["1970-01-01T00:00:00Z"])[0]
    with db_connect() as con:
        rows = rows_to_list(con.execute(
            f"SELECT {', '.join(_MY_GAME_COLS)}, deleted, updated_at, server_at FROM my_games "
            "WHERE server_at >= ? ORDER BY server_at ASC", (since,)).fetchall())
    return {"my_games": rows}


def handle_sync_my_games_push(body):
    """FP4: la app solo puede borrar (o recuperar) partidas que ya existen; LWW por updated_at.
    Una partida desconocida se ignora. Valida todo antes de escribir nada."""
    rows = body.get("my_games", [])
    if not isinstance(rows, list):
        return {"error": "my_games must be a list"}, 400
    for r in rows:
        if (not isinstance(r, dict) or not _focus_str(r.get("id")) or not _focus_str(r.get("updated_at"), 40)
                or not _focus_flag(r.get("deleted"))):
            return {"error": "invalid my_games entry"}, 400
    applied, now = 0, now_iso()
    with db_connect() as con:
        for r in rows:
            applied += con.execute("UPDATE my_games SET deleted=?, updated_at=?, server_at=? WHERE id=? AND updated_at < ?",
                                   (int(r["deleted"]), r["updated_at"], now, r["id"], r["updated_at"])).rowcount
        con.commit()
    return {"ok": True, "applied": applied}


def _my_games_enqueue(rows):
    """FP5: a la cola de análisis (solo memoria). rows = [(sgf, played_at, source, opp_name, my_color)]."""
    if AI_SERVICE is None:
        return
    for sgf, played_at, source, opp, color in rows:
        AI_SERVICE.enqueue_sgf(sgf, f"{played_at[:10]} · {source} · {opp}", mine=color)   # nunca lanza; solo mis errores


def _my_games_known():
    with DB_LOCK, db_connect() as con:
        return {r[0] for r in con.execute("SELECT id FROM my_games").fetchall()}   # también las borradas


def _my_games_save(row):
    """FP2: guarda una partida recién bajada y la pone en la cola de análisis."""
    now = now_iso()
    with DB_LOCK, db_connect() as con:
        cols = _MY_GAME_COLS + ("updated_at", "server_at")
        n = con.execute(f"INSERT OR IGNORE INTO my_games ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})",
                        tuple(row[c] for c in _MY_GAME_COLS) + (now, now)).rowcount
        con.commit()
    if n and row["analyze"]:
        _my_games_enqueue([(row["sgf"], row["played_at"], row["source"], row["opp_name"], row["my_color"])])


def _fox_account(con):
    r = con.execute("SELECT account, last_try_at, last_ok_at, last_error, last_new, auto_fails FROM game_accounts WHERE source='fox'").fetchone()
    return dict(r) if r else None


def _fox_finish(uid, ok, error, new, auto):
    """FP2/FP3: resultado de una bajada. Los fallos automáticos se cuentan desde la última hora programada."""
    now = now_iso()
    with DB_LOCK, db_connect() as con:
        a = _fox_account(con)
        if not a or a["account"] != uid:   # el usuario cambió mientras se bajaba
            return
        if ok:
            con.execute("UPDATE game_accounts SET last_try_at=?, last_ok_at=?, last_error=NULL, last_new=?, auto_fails=0 WHERE source='fox'", (now, now, new))
        else:
            slot = fox_api.daily_slot(datetime.now(timezone.utc)).strftime("%Y-%m-%dT%H:%M:%SZ") if fox_api.DAILY_AT != "off" else ""
            prev = a["auto_fails"] if (a["last_try_at"] or "") >= slot else 0
            con.execute("UPDATE game_accounts SET last_try_at=?, last_error=?, last_new=?, auto_fails=? WHERE source='fox'",
                        (now, error, new, prev + (1 if auto else 0)))
        con.commit()


def _fox_public(a):
    a = a or {}
    return {"account": a.get("account") or "", "last_try_at": a.get("last_try_at"), "last_ok_at": a.get("last_ok_at"),
            "last_error": a.get("last_error"), "last_new": a.get("last_new"), "import": FOX_IMPORTER.status()}


def handle_fox_account_get(qs):
    with DB_LOCK, db_connect() as con:
        return _fox_public(_fox_account(con))


def handle_fox_account_post(body):
    """Guarda el UID de Fox ('' lo quita). Con otro usuario se olvida el resultado de la última bajada."""
    uid = body.get("account")
    if not isinstance(uid, str) or not re.match(r"^\d{0,12}$", uid.strip(), re.A):
        return {"error": "account no válido"}, 400
    uid = uid.strip()
    with DB_LOCK, db_connect() as con:
        a = _fox_account(con)
        if not uid:
            con.execute("DELETE FROM game_accounts WHERE source='fox'")
        elif not a or a["account"] != uid:
            con.execute("INSERT OR REPLACE INTO game_accounts (source, account) VALUES ('fox', ?)", (uid,))
        con.commit()
        return _fox_public(_fox_account(con))


def handle_fox_import_get(qs):
    return FOX_IMPORTER.status()


def handle_fox_import_post(body):
    with DB_LOCK, db_connect() as con:
        a = _fox_account(con)
    if not a:
        return {"error": "falta el UID de Fox"}, 400
    started = FOX_IMPORTER.start(a["account"])
    return {"started": started, "import": FOX_IMPORTER.status()}


def fox_daily_loop(tick_s):
    """FP3: mira cada tick si toca la bajada diaria. En su propio hilo; nunca termina ni lanza."""
    while True:
        time.sleep(tick_s)
        try:
            with DB_LOCK, db_connect() as con:
                a = _fox_account(con)
            if a and fox_api.daily_due(datetime.now(timezone.utc), a["last_ok_at"], a["last_try_at"], a["auto_fails"]):
                FOX_IMPORTER.start(a["account"], auto=True)
        except Exception:  # noqa: BLE001
            logging.getLogger("tsumevault").exception("[fox] bajada diaria")


# ── RP: repasos de partidas (tabla game_reviews) ─────────────────────────────

_REVIEW_COLS = ("id", "reviewed_at", "result", "updated_at")


def _review_result_ok(text):
    """result = JSON [{n, ok, tries}] con 0..3 elementos."""
    if not isinstance(text, str) or len(text) > 1000:
        return False
    try:
        v = json.loads(text)
    except ValueError:
        return False
    return isinstance(v, list) and len(v) <= 3 and all(
        isinstance(x, dict) and set(x) == {"n", "ok", "tries"} and isinstance(x["n"], int) and not isinstance(x["n"], bool) and x["n"] > 0
        and isinstance(x["ok"], bool) and not isinstance(x["tries"], bool) and x["tries"] in (0, 1, 2) for x in v)


def handle_sync_game_reviews_pull(qs):
    since = qs.get("since", ["1970-01-01T00:00:00Z"])[0]
    with db_connect() as con:
        return {"game_reviews": rows_to_list(con.execute(
            f"SELECT {', '.join(_REVIEW_COLS)}, server_at FROM game_reviews WHERE server_at >= ? ORDER BY server_at ASC", (since,)).fetchall())}


def handle_sync_game_reviews_push(body):
    """RP1: LWW por updated_at. Valida todo antes de escribir nada."""
    rows = body.get("game_reviews", [])
    if not isinstance(rows, list):
        return {"error": "game_reviews must be a list"}, 400
    if any(not isinstance(r, dict) or not _focus_str(r.get("id")) or not _focus_str(r.get("reviewed_at"), 40)
           or not _focus_str(r.get("updated_at"), 40) or not _review_result_ok(r.get("result")) for r in rows):
        return {"error": "invalid game_reviews entry"}, 400
    applied, now = 0, now_iso()
    with db_connect() as con:
        for r in rows:
            applied += con.execute(
                """INSERT INTO game_reviews (id, reviewed_at, result, updated_at, server_at) VALUES (?,?,?,?,?)
                   ON CONFLICT(id) DO UPDATE SET reviewed_at=excluded.reviewed_at, result=excluded.result,
                       updated_at=excluded.updated_at, server_at=excluded.server_at
                   WHERE excluded.updated_at > game_reviews.updated_at""",
                tuple(r[c] for c in _REVIEW_COLS) + (now,)).rowcount
        con.commit()
    return {"ok": True, "applied": applied}


# ── CT: entrenamiento de conteo (counting.py, docs/WORKPLAN_CONTEO.md) ────────

_COUNT_LOG_COLS = ("uuid", "at", "day", "kind", "position_id", "level", "data")


def handle_sync_counting_pull(qs):
    """Tableros listos (cursor since) y registro (cursor log_since)."""
    since, log_since = (qs.get(k, ["1970-01-01T00:00:00Z"])[0] for k in ("since", "log_since"))
    with db_connect() as con:
        return {"positions": rows_to_list(con.execute(
                    "SELECT id, source, data, server_at FROM count_positions WHERE state='ok' AND server_at >= ? ORDER BY server_at", (since,)).fetchall()),
                "judge": rows_to_list(con.execute(
                    "SELECT id || '@' || stage AS id, stage, source, data, server_at FROM count_judge WHERE state='ok' AND server_at >= ? ORDER BY server_at",
                    (qs.get("judge_since", ["1970-01-01T00:00:00Z"])[0],)).fetchall()),
                "log": rows_to_list(con.execute(
                    f"SELECT {', '.join(_COUNT_LOG_COLS)}, server_at FROM count_log WHERE server_at >= ? ORDER BY server_at", (log_since,)).fetchall())}


def _count_log_ok(r):
    if not isinstance(r, dict) or not _focus_str(r.get("uuid")) or not _focus_str(r.get("at"), 40) or not _AUDIT_DATE_RE.match(str(r.get("day"))):
        return False
    lv, data = r.get("level"), r.get("data")
    if isinstance(lv, bool) or not isinstance(lv, int) or not 1 <= lv <= 7 or r.get("kind") not in ("try", "level", "bad"):
        return False
    if r["kind"] != "level" and not _focus_str(r.get("position_id")):
        return False
    if data is None:
        return r["kind"] != "try"
    try:
        return isinstance(data, str) and len(data) <= 1000 and isinstance(json.loads(data), dict)
    except ValueError:
        return False


def handle_sync_counting_push(body):
    """Solo añade: una fila ya guardada no cambia. Valida todo antes de escribir nada."""
    rows = body.get("log", [])
    if not isinstance(rows, list) or not all(_count_log_ok(r) for r in rows):
        return {"error": "invalid counting log"}, 400
    now = now_iso()
    with db_connect() as con:
        applied = sum(con.execute(
            f"INSERT OR IGNORE INTO count_log ({', '.join(_COUNT_LOG_COLS)}, server_at) VALUES (?,?,?,?,?,?,?,?)",
            tuple(r.get(c) for c in _COUNT_LOG_COLS) + (now,)).rowcount for r in rows)
        con.commit()
    return {"ok": True, "applied": applied}


# ── JD: josekis del día (docs/WORKPLAN_JOSEKI_DIARIO.md) ──────────────────────

_JOSEKI_LOG_COLS = ("uuid", "at", "day", "kind", "branch", "data")


def handle_sync_joseki_log_pull(qs):
    since = qs.get("since", ["1970-01-01T00:00:00Z"])[0]
    with db_connect() as con:
        return {"log": rows_to_list(con.execute(
            f"SELECT {', '.join(_JOSEKI_LOG_COLS)}, server_at FROM joseki_log WHERE server_at >= ? ORDER BY server_at", (since,)).fetchall())}


def _joseki_log_ok(r):
    if not isinstance(r, dict) or not _focus_str(r.get("uuid")) or not _focus_str(r.get("at"), 40) or not _AUDIT_DATE_RE.match(str(r.get("day"))):
        return False
    try:
        data = json.loads(r["data"]) if isinstance(r.get("data"), str) and len(r["data"]) <= 1000 else None
    except ValueError:
        return False
    if not isinstance(data, dict):
        return False
    if r.get("kind") == "try":
        return _focus_str(r.get("branch"), 2000) and isinstance(data.get("ok"), bool)
    n = data.get("n")
    return r.get("kind") == "perday" and r.get("branch") is None and isinstance(n, int) and not isinstance(n, bool) and 0 <= n <= 99


def handle_sync_joseki_log_push(body):
    """Solo añade: una fila ya guardada no cambia. Valida todo antes de escribir nada."""
    rows = body.get("log", [])
    if not isinstance(rows, list) or not all(_joseki_log_ok(r) for r in rows):
        return {"error": "invalid joseki log"}, 400
    now = now_iso()
    with db_connect() as con:
        applied = sum(con.execute(
            f"INSERT OR IGNORE INTO joseki_log ({', '.join(_JOSEKI_LOG_COLS)}, server_at) VALUES (?,?,?,?,?,?,?)",
            tuple(r.get(c) for c in _JOSEKI_LOG_COLS) + (now,)).rowcount for r in rows)
        con.commit()
    return {"ok": True, "applied": applied}


def _count_next_mine():
    """La más reciente de mis partidas terminadas que falte por mirar."""
    with DB_LOCK, db_connect() as con:
        r = con.execute("""SELECT 'ai:' || uuid AS id, 'ai' AS source, sgf, NULL AS result, NULL AS komi, played_at FROM ai_games
                               WHERE deleted=0 AND end_type='passes' AND 'ai:' || uuid NOT IN (SELECT id FROM count_positions)
                           UNION ALL
                           SELECT id, source, sgf, CASE WHEN score IS NULL OR won IS NULL THEN '-' ELSE
                                  (CASE WHEN (my_color='B') = (won=1) THEN 'B+' ELSE 'W+' END) || ABS(score) END, komi, played_at FROM my_games
                               WHERE deleted=0 AND analyze=1 AND id NOT IN (SELECT id FROM count_positions)
                           ORDER BY played_at DESC LIMIT 1""").fetchone()
    return dict(r) if r else None


def _count_next_archive(seen_sql="SELECT id FROM count_positions WHERE source='archive'", args=()):
    """Una partida al azar del archivo que falte por mirar."""
    if not ARCHIVE_GET_ROUTES:
        return None
    paths = archive_api.sgf_map()
    with DB_LOCK, db_connect() as con:
        seen = {r[0] for r in con.execute(seen_sql, args)}
    left = [g for g in paths if "ar:" + g not in seen]
    if not left:
        return None
    gid = random.choice(left)
    try:
        with open(paths[gid], encoding="utf-8", errors="replace") as f:
            sgf = f.read()
    except OSError:
        sgf = ""
    return {"id": "ar:" + gid, "source": "archive", "sgf": sgf}


def _count_unused():
    with DB_LOCK, db_connect() as con:
        return con.execute("SELECT COUNT(*) FROM count_positions WHERE state='ok' AND id NOT IN "
                           "(SELECT position_id FROM count_log WHERE position_id IS NOT NULL)").fetchone()[0]


def _count_save(pid, source, state, data):
    with DB_LOCK, db_connect() as con:
        con.execute("INSERT OR REPLACE INTO count_positions (id, source, state, data, server_at) VALUES (?,?,?,?,?)",
                    (pid, source, state, json.dumps(data, separators=(",", ":")) if data else None, now_iso()))
        con.commit()


def _judge_next(stage, archive):
    """La siguiente partida para valorar en esa etapa: las mías (de la más reciente a la más antigua) o una del archivo."""
    if archive:
        return _count_next_archive("SELECT id FROM count_judge WHERE source='archive' AND stage=?", (stage,))
    with DB_LOCK, db_connect() as con:
        r = con.execute("""SELECT 'ai:' || uuid AS id, 'ai' AS source, sgf, NULL AS komi, my_color AS side, played_at FROM ai_games
                               WHERE deleted=0 AND 'ai:' || uuid NOT IN (SELECT id FROM count_judge WHERE stage=?1)
                           UNION ALL
                           SELECT id, source, sgf, komi, my_color, played_at FROM my_games
                               WHERE deleted=0 AND analyze=1 AND id NOT IN (SELECT id FROM count_judge WHERE stage=?1)
                           ORDER BY played_at DESC LIMIT 1""", (stage,)).fetchone()
    return dict(r, side=r["side"] if r["side"] in ("B", "W") else None) if r else None


def _judge_unused(stage):
    with DB_LOCK, db_connect() as con:
        return con.execute("SELECT COUNT(*) FROM count_judge WHERE state='ok' AND stage=? AND id || '@' || stage NOT IN "
                           "(SELECT position_id FROM count_log WHERE position_id IS NOT NULL)", (stage,)).fetchone()[0]


def _judge_save(pid, stage, source, state, data):
    with DB_LOCK, db_connect() as con:
        con.execute("INSERT OR REPLACE INTO count_judge (id, stage, source, state, data, server_at) VALUES (?,?,?,?,?,?)",
                    (pid, stage, source, state, json.dumps(data, separators=(",", ":")) if data else None, now_iso()))
        con.commit()


def _count_status(con):
    """Para /server/status: tableros listos, sin usar y partidas miradas."""
    if not _audit_has_table(con, "count_positions"):
        return None
    r = con.execute("SELECT COUNT(*), COALESCE(SUM(state='ok'), 0), COALESCE(SUM(state='ok' AND id NOT IN "
                    "(SELECT position_id FROM count_log WHERE position_id IS NOT NULL)), 0) FROM count_positions").fetchone()
    out = {"seen": r[0], "ready": r[1], "unused": r[2]}
    if _audit_has_table(con, "count_judge"):   # CT3: por etapa, [miradas, listas]
        out["judge"] = {str(s): [n, k] for s, n, k in con.execute("SELECT stage, COUNT(*), SUM(state='ok') FROM count_judge GROUP BY stage")}
    return out


def count_start():
    """Arranca el hilo que prepara tableros. Sin KataGo o con KATAGO_BACKGROUND=0 no se preparan."""
    global COUNT_MAKER
    if counting is None or AI_SERVICE is None or not AI_SERVICE.worker.enabled or not AI_SERVICE.status()["available"]:
        return
    COUNT_MAKER = counting.Maker(_count_next_mine, _count_next_archive, _count_unused, ai_engines._sgf_nodes,
                                 AI_SERVICE.final_ownership, _count_save)
    judge = counting.JudgeMaker(_judge_next, _judge_unused, ai_engines._sgf_nodes, AI_SERVICE.count_position,
                                AI_SERVICE.count_look, AI_SERVICE.count_search, _judge_save)
    threading.Thread(target=COUNT_MAKER.loop, args=(judge.step,), name="counting", daemon=True).start()


def _review_game(gid):
    """(sgf, mi color) de una partida de ai_games o my_games que se pueda repasar, o None."""
    if not _focus_str(gid):
        return None
    with DB_LOCK, db_connect() as con:
        r = con.execute("SELECT sgf, my_color FROM my_games WHERE id=? AND deleted=0 AND analyze=1", (gid,)).fetchone()
        if r:
            return r[0], r[1]
        r = con.execute("SELECT sgf, my_color, ai_level FROM ai_games WHERE uuid=? AND deleted=0", (gid,)).fetchone()
    mine = _ai_game_mine(r[2], r[1]) if r else None   # contra otra persona no hay un color mío
    return (r[0], mine) if mine else None


def _review_call(fn_name, body, *args):
    if AI_SERVICE is None:
        return {"error": "ai engine not available"}, 503
    g = _review_game(body.get("id"))
    if not g:
        return {"error": "partida desconocida o que no se puede repasar"}, 404
    try:
        return getattr(AI_SERVICE, fn_name)(g[0], g[1], *args, pc=_pc_analysis(body.get("id")))
    except ai_engines.AiError as e:
        return {"error": str(e)}, e.code


def handle_ai_review(body):  # RP2
    return _review_call("review", body)


def handle_ai_review_move(body):  # RP3
    return _review_call("review_move", body, body.get("n"), body.get("move"))


# ── PC2: análisis hecho en el PC (tabla game_analysis) ────────────────────────
_PC_GAMES_SQL = (   # (id, sgf, fecha, etiqueta) de todas mis partidas, Fox e IA
    "SELECT id, sgf, played_at, source || ' · ' || opp_name AS label FROM my_games WHERE deleted=0 AND analyze=1 "
    "UNION ALL SELECT uuid, sgf, played_at, 'IA · ' || ai_level FROM ai_games WHERE deleted=0")


def _pc_position(sgf):
    """Posición de la partida si el PC la puede analizar; si no, None."""
    try:
        pos = ai_engines.AiService._position(ai_engines.sgf_to_position(sgf))
    except (ValueError, ai_engines.AiError):
        return None
    return pos if ai_engines.pc_position_ok(pos) else None


def _pc_analysis(gid):
    """PcAnalysis de una partida, o None. Nunca lanza: sin él se usa el análisis del servidor."""
    if not _focus_str(gid):
        return None
    try:
        with DB_LOCK, db_connect() as con:
            r = con.execute(f"SELECT a.game_key, a.data, g.sgf FROM game_analysis a JOIN ({_PC_GAMES_SQL}) g ON g.id=a.id WHERE a.id=?", (gid,)).fetchone()
        pos = _pc_position(r[2]) if r else None
        if not pos or ai_engines.pc_game_key(pos) != r[0]:
            return None
        return ai_engines.PcAnalysis(pos, json.loads(zlib.decompress(r[1])))
    except Exception:  # noqa: BLE001
        logging.getLogger("tsumevault").exception("[pc] leer el análisis de %r", gid)
        return None


def _pc_done_ids(con):
    return {r[0] for r in con.execute("SELECT id FROM game_analysis").fetchall()} if _audit_has_table(con, "game_analysis") else set()


def handle_ai_pc_pending(qs):
    """PC2: partidas sin análisis del PC (o hecho con otro modelo o visitas), de la más reciente a la más antigua."""
    if ai_engines is None:
        return {"error": "ai engine not available"}, 503
    with DB_LOCK, db_connect() as con:
        rows = con.execute(f"""SELECT g.id, g.sgf, g.played_at, g.label FROM ({_PC_GAMES_SQL}) g LEFT JOIN game_analysis a ON a.id=g.id
                               WHERE a.id IS NULL OR a.model<>? OR a.visits<>? ORDER BY g.played_at DESC, g.id""",
                           (ai_engines.PC_MODEL, ai_engines.PC_VISITS)).fetchall()
    games, skipped = [], 0
    for gid, sgf, at, label in rows:
        pos = _pc_position(sgf)
        if pos is None:
            skipped += 1
            continue
        games.append({"id": gid, "label": f"{at[:10]} · {label}", "key": ai_engines.pc_game_key(pos),
                      "pos": dict(pos, moves=[list(m) for m in pos["moves"]])})
    return {"model": ai_engines.PC_MODEL, "visits": ai_engines.PC_VISITS, "games": games, "skipped": skipped}


def handle_ai_pc_result(body):
    """PC2: guarda el análisis de una partida. Se comprueba entero antes de escribir."""
    if ai_engines is None:
        return {"error": "ai engine not available"}, 503
    gid = body.get("id") if isinstance(body, dict) else None
    if not _focus_str(gid) or not _focus_str(body.get("engine")):
        return {"error": "invalid id or engine"}, 400
    if body.get("model") != ai_engines.PC_MODEL or body.get("visits") != ai_engines.PC_VISITS:
        return {"error": f"se espera {ai_engines.PC_MODEL} con {ai_engines.PC_VISITS} visitas"}, 409
    with DB_LOCK, db_connect() as con:
        r = con.execute(f"SELECT sgf FROM ({_PC_GAMES_SQL}) WHERE id=?", (gid,)).fetchone()
    pos = _pc_position(r[0]) if r else None
    if pos is None:
        return {"error": "partida desconocida o que no se puede analizar"}, 404
    if body.get("key") != ai_engines.pc_game_key(pos):
        return {"error": "la partida ha cambiado desde que se pidió"}, 409
    if not ai_engines.pc_turns_ok(body.get("turns"), len(pos["moves"])):
        return {"error": "invalid turns"}, 400
    data = zlib.compress(json.dumps(body["turns"], separators=(",", ":")).encode("utf-8"), 9)
    with DB_LOCK, db_connect() as con:
        con.execute("INSERT OR REPLACE INTO game_analysis (id, game_key, model, visits, engine, created_at, data) VALUES (?,?,?,?,?,?,?)",
                    (gid, body["key"], body["model"], body["visits"], body["engine"], now_iso(), data))
        con.commit()
    _metrics_save(gid)
    return {"ok": True, "bytes": len(data)}


# ── ES1: números de cada partida para las estadísticas (tabla game_metrics) ───
def _metrics_save(gid):
    """Calcula y guarda los números de una partida con análisis del PC. Nunca lanza."""
    try:
        g, pc = _review_game(gid), _pc_analysis(gid)
        m = ai_engines.game_metrics(pc, g[1]) if g and pc else None   # contra otra persona no hay un color mío
        if not m:
            return False
        with DB_LOCK, db_connect() as con:
            con.execute("INSERT OR REPLACE INTO game_metrics (id, version, data, server_at) VALUES (?,?,?,?)",
                        (gid, ai_engines.METRICS_VERSION, json.dumps(m, separators=(",", ":")), now_iso()))
            con.commit()
        return True
    except Exception:  # noqa: BLE001
        logging.getLogger("tsumevault").exception("[stats] números de %r", gid)
        return False


def metrics_startup_scan():
    """ES1: al arrancar, los números que falten o sean de otra versión de la fórmula. En su propio hilo."""
    try:
        if ai_engines is None:
            return
        with DB_LOCK, db_connect() as con:
            ids = [r[0] for r in con.execute("SELECT a.id FROM game_analysis a LEFT JOIN game_metrics m ON m.id=a.id "
                                             "WHERE m.id IS NULL OR m.version<>?", (ai_engines.METRICS_VERSION,)).fetchall()]
        n = sum(_metrics_save(i) for i in ids)
        if ids:
            logging.getLogger("tsumevault").info("[stats] números de %d partidas calculados (de %d)", n, len(ids))
    except Exception:  # noqa: BLE001
        logging.getLogger("tsumevault").exception("[stats] revisión al arrancar")


def handle_sync_game_metrics_pull(qs):
    since = qs.get("since", ["1970-01-01T00:00:00Z"])[0]
    with db_connect() as con:
        return {"game_metrics": rows_to_list(con.execute(
            "SELECT id, data, server_at FROM game_metrics WHERE server_at >= ? ORDER BY server_at ASC", (since,)).fetchall())}


def ai_startup_scan():
    """AN4: al arrancar, encola las partidas guardadas (las más recientes primero); las ya
    analizadas se resuelven al instante desde la caché. En su propio hilo y protegido."""
    try:
        if AI_SERVICE is None or not AI_SERVICE.worker.enabled:
            return
        with DB_LOCK, db_connect() as con:
            if not _audit_has_table(con, "ai_games"):
                return
            rows = [tuple(r) for r in con.execute(
                f"SELECT {', '.join(_AI_GAME_COLS)} FROM ai_games WHERE deleted=0 ORDER BY played_at DESC").fetchall()]
            mine = [tuple(r) for r in con.execute(   # FP5
                "SELECT sgf, played_at, source, opp_name, my_color FROM my_games WHERE deleted=0 AND analyze=1 "
                "AND id NOT IN (SELECT id FROM game_analysis) ORDER BY played_at DESC").fetchall()] if _audit_has_table(con, "my_games") else []
            done = _pc_done_ids(con)   # PC2: las que ya analizó el PC no gastan tiempo del servidor
            rows = [t for t in rows if t[_AI_GAME_COLS.index("uuid")] not in done]
        _ai_enqueue_games(rows)
        _my_games_enqueue(mine)
        logging.getLogger("tsumevault").info("[ai] revisión al arrancar: %d partidas a la cola de análisis", len(rows) + len(mine))
    except Exception:  # noqa: BLE001
        logging.getLogger("tsumevault").exception("[ai] revisión al arrancar")


# ── IA1: jugar contra la IA (motor GTP en ai_engines.py) ──────────────────────
# Si ai_engines.py falta o el motor no está configurado (variables KATAGO_*),
# /ai/* responde 503 y el resto del servidor funciona igual.
class AnalysisCache:
    """AN3: caché de análisis en la BD del servidor. Las rutas /ai/* corren fuera de
    DB_LOCK, así que cada acceso toma el candado solo lo justo. Cualquier error se
    registra y se ignora: la caché nunca debe romper un análisis."""

    def get(self, key):
        try:
            with DB_LOCK, db_connect() as con:
                r = con.execute("SELECT result FROM ai_analysis_cache WHERE key=?", (key,)).fetchone()
            return json.loads(r[0]) if r else None
        except Exception:  # noqa: BLE001
            logging.getLogger("tsumevault").exception("[ai] cache get")
            return None

    def get_many(self, keys):
        try:
            out = {}
            with DB_LOCK, db_connect() as con:
                for i in range(0, len(keys), 500):
                    chunk = keys[i:i + 500]
                    q = "SELECT key, result FROM ai_analysis_cache WHERE key IN (%s)" % ",".join("?" * len(chunk))
                    for k, v in con.execute(q, chunk).fetchall():
                        out[k] = json.loads(v)
            return out
        except Exception:  # noqa: BLE001
            logging.getLogger("tsumevault").exception("[ai] cache get_many")
            return {}

    def put(self, key, kind, params, result):
        try:
            with DB_LOCK, db_connect() as con:
                con.execute("INSERT OR REPLACE INTO ai_analysis_cache (key, kind, params, result, created_at) VALUES (?,?,?,?,?)",
                            (key, kind, json.dumps(params, sort_keys=True), json.dumps(result), now_iso()))
                con.commit()
        except Exception:  # noqa: BLE001
            logging.getLogger("tsumevault").exception("[ai] cache put")


try:
    import ai_engines
    AI_SERVICE = ai_engines.AiService(cache=AnalysisCache(), pc=_pc_analysis)
except Exception:  # noqa: BLE001 — un fallo aquí nunca debe tumbar el sync
    logging.getLogger("tsumevault").exception("[ai] ai_engines no disponible")
    ai_engines = None
    AI_SERVICE = None


def _ai_call(fn_name, arg):
    if AI_SERVICE is None:
        return {"error": "ai engine not available"}, 503
    try:
        return getattr(AI_SERVICE, fn_name)(arg)
    except ai_engines.AiError as e:
        return {"error": str(e)}, e.code


def handle_ai_status(qs):
    if AI_SERVICE is None:
        return {"available": False, "engines": {}, "levels": []}
    return AI_SERVICE.status(qs)


def handle_ai_move(body):
    return _ai_call("move", body)


def handle_ai_score(body):
    return _ai_call("score", body)


def handle_ai_graph(body):  # AN1
    return _ai_call("graph", body)


def handle_ai_analyze(body):  # AN1
    return _ai_call("analyze", body)


def handle_ai_graph_job(body):  # AN4
    return _ai_call("graph_job", body)


def handle_ai_mistake_best(body):  # errores repetidos en la gráfica: jugada sugerida de cada error (caché)
    return _ai_call("mistake_best", body)


AI_STATUS_MAX_UUIDS = 200


def handle_ai_analysis_status(body):  # PA6
    """Estado del análisis automático de partidas contra la IA (✓ / ⏳ en la app). Fuera de
    DB_LOCK como el resto de /ai/*: toma el candado solo para leer los SGF de ai_games."""
    if AI_SERVICE is None:
        return {"error": "ai engine not available"}, 503
    uuids = body.get("uuids") if isinstance(body, dict) else None
    if not isinstance(uuids, list) or len(uuids) > AI_STATUS_MAX_UUIDS:
        return {"error": f"uuids must be a list of at most {AI_STATUS_MAX_UUIDS}"}, 400
    if any(not isinstance(u, str) or not u or len(u) > 64 for u in uuids):
        return {"error": "invalid uuid"}, 400
    uuids = list(dict.fromkeys(uuids))
    rows, done = [], set()
    if uuids:
        with DB_LOCK, db_connect() as con:
            done = _pc_done_ids(con)
            if _audit_has_table(con, "ai_games"):
                q = "SELECT uuid, sgf, my_color, ai_level FROM ai_games WHERE deleted=0 AND uuid IN (%s)" % ",".join("?" * len(uuids))
                rows = [(u, s, _ai_game_mine(lv, c)) for u, s, c, lv in con.execute(q, uuids).fetchall()]
            if _audit_has_table(con, "my_games"):   # FP5: los identificadores no chocan ('fox:…')
                q = "SELECT id, sgf, my_color FROM my_games WHERE deleted=0 AND analyze=1 AND id IN (%s)" % ",".join("?" * len(uuids))
                rows += [tuple(r) for r in con.execute(q, uuids).fetchall()]
    try:
        found = AI_SERVICE.analysis_status(rows)
    except Exception:  # noqa: BLE001 — el indicador nunca debe dar un 500
        logging.getLogger("tsumevault").exception("[ai] analysis_status")
        found = {}
    for u in {r[0] for r in rows} & done:   # PC2: ✓✓, aunque el servidor no la haya analizado
        found[u] = {"state": "done", "pc": True}
    return {"status": {u: found.get(u, {"state": "none"}) for u in uuids}}


def _meminfo():
    try:
        with open("/proc/meminfo", encoding="ascii") as f:
            kv = {ln.split(":")[0]: int(ln.split()[1]) * 1024 for ln in f if ln.split()}
        return {"total": kv.get("MemTotal"), "available": kv.get("MemAvailable")}
    except (OSError, ValueError, IndexError):
        return None


# BK1: copias de backup_db.sh (cron diario). Sobreescribible para pruebas.
BACKUP_DIR = os.environ.get("TSUMEVAULT_BACKUP_DIR") or os.path.join(SCRIPT_DIR, "backups")


def _backups_status():
    """BK1: fecha (mtime, UTC) de la copia diaria más reciente y número de copias distintas
    (las semanales y mensuales son enlaces duros de una diaria: se cuentan por inodo)."""
    last, inodes = None, set()
    for sub in ("daily", "weekly", "monthly"):
        d = os.path.join(BACKUP_DIR, sub)
        try:
            names = os.listdir(d)
        except OSError:
            continue
        for n in names:
            if not (n.startswith("tsumeVault_") and n.endswith(".db.gz")):
                continue
            try:
                st = os.stat(os.path.join(d, n))
            except OSError:
                continue
            inodes.add((st.st_dev, st.st_ino))
            if sub == "daily" and (last is None or st.st_mtime > last):
                last = st.st_mtime
    return {"last": datetime.fromtimestamp(last, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ") if last else None,
            "count": len(inodes)}


# Archivo en el servidor: la pasada diaria (kifumaster/diario.py --servidor) deja su resultado en kifudata/.
KIFUDATA_DIR = os.environ.get("TSUMEVAULT_KIFUDATA") or os.path.join(SCRIPT_DIR, "kifudata")


def _archive_daily_status():
    """Resultado de la última pasada diaria del archivo y de la última sincronización del PC; None si el archivo no
    está en este servidor (sin kifudata/)."""
    if not os.path.isdir(KIFUDATA_DIR):
        return None

    def rd(name):
        try:
            with open(os.path.join(KIFUDATA_DIR, name), encoding="utf-8") as f:
                return json.load(f)
        except (OSError, ValueError):
            return None
    p = rd("estado_diario.json")
    if p:
        p = {"fin": p.get("fin"), "ok": bool(p.get("ok")), "gte": p.get("gte") or {}, "playgo": p.get("playgo") or {},
             "fallos": [x.get("paso") for x in p.get("pasos") or [] if x.get("codigo") not in (0, None)]}
    return {"pasada": p, "pc": rd("sincronizacion_pc.json")}


def handle_server_status(qs):
    """ST1: estado del servidor para ⚙ (solo lectura). Pensado para detectar si algo va mal;
    el detalle se mira por ssh."""
    with db_connect() as con:
        uv = con.execute("PRAGMA user_version").fetchone()[0]
        db_bytes = con.execute("PRAGMA page_count").fetchone()[0] * con.execute("PRAGMA page_size").fetchone()[0]
        cache_rows = cache_bytes = None
        if _audit_has_table(con, "ai_analysis_cache"):
            r = con.execute("SELECT COUNT(*), COALESCE(SUM(LENGTH(result) + LENGTH(params) + 120), 0) FROM ai_analysis_cache").fetchone()
            cache_rows, cache_bytes = r[0], r[1]
        n_games = con.execute("SELECT COUNT(*) FROM ai_games WHERE deleted=0").fetchone()[0] if _audit_has_table(con, "ai_games") else 0
        fox = None   # FP6: última bajada de Fox (None sin usuario o sin el módulo)
        if FOX_IMPORTER is not None and _fox_account(con):
            fox = dict(_fox_public(_fox_account(con)),
                       games=con.execute("SELECT COUNT(*) FROM my_games WHERE source='fox' AND deleted=0").fetchone()[0])
        pc = None   # PC2: partidas con análisis del PC
        if _audit_has_table(con, "game_analysis"):
            r = con.execute(f"SELECT COUNT(a.id), COUNT(*), MAX(a.created_at) FROM ({_PC_GAMES_SQL}) g LEFT JOIN game_analysis a ON a.id=g.id").fetchone()
            pc = {"done": r[0], "total": r[1], "last_at": r[2]}
        conteo = _count_status(con)   # CT1
    try:
        du = shutil.disk_usage(os.path.dirname(os.path.abspath(DB_PATH)))
        disk = {"total": du.total, "free": du.free}
    except OSError:
        disk = None
    load = os.getloadavg() if hasattr(os, "getloadavg") else None
    archivo, videos = _archive_daily_status(), _videos_status()
    return {
        "ok": True, "time": now_iso(), "uptime_s": int(time.monotonic() - START_MONO),
        "server_version": SERVER_VERSION, "schema_version": uv, "db_bytes": db_bytes, "ai_games": n_games,
        "cache": {"rows": cache_rows, "bytes": cache_bytes},
        "disk": disk, "mem": _meminfo(), "load": [round(x, 2) for x in load] if load else None,
        "cpus": os.cpu_count(),
        "backups": _backups_status(),  # BK1
        "archivo": archivo,
        "fox": fox,
        "pc": pc,
        "conteo": conteo,
        "videos": videos,   # VS5
        "libros": _books_status(),   # BB13
        "tareas": _tasks_status(fox, videos, archivo),   # TC
        "ai": AI_SERVICE.server_status() if AI_SERVICE is not None else {"available": False, "engine_reason": "ai_engines.py no cargado"},
    }


# AR2: archivo de partidas (archive_api.py). Si falta el módulo, las rutas simplemente no existen.
try:
    import archive_api
    ARCHIVE_GET_ROUTES = archive_api.GET_ROUTES
except Exception:  # noqa: BLE001 — un fallo aquí nunca debe tumbar el sync
    logging.getLogger("tsumevault").exception("[archive] archive_api no disponible")
    ARCHIVE_GET_ROUTES = {}

# FX1 + FP: rango y partidas de Fox (fox_api.py). Van SIN DB_LOCK porque esperan a la web de Fox; las que
# tocan la BD toman el candado solo para eso. Sin el módulo, sin rutas.
FOX_IMPORTER, FOX_POST_ROUTES = None, {}
try:
    import fox_api
    FOX_IMPORTER = fox_api.Importer(_my_games_known, _my_games_save, _fox_finish)
    FOX_GET_ROUTES = dict(fox_api.GET_ROUTES, **{
        "/fox/account": handle_fox_account_get,
        "/fox/import": handle_fox_import_get,
    })
    FOX_POST_ROUTES = {
        "/fox/account": handle_fox_account_post,
        "/fox/import": handle_fox_import_post,
    }
except Exception:  # noqa: BLE001 — un fallo aquí nunca debe tumbar el sync
    logging.getLogger("tsumevault").exception("[fox] fox_api no disponible")
    FOX_GET_ROUTES = {}

# CT1: tableros para entrenar el conteo (counting.py). Sin el módulo no se preparan; la sincronización sigue.
COUNT_MAKER = None
try:
    import counting
except Exception:  # noqa: BLE001 — un fallo aquí nunca debe tumbar el sync
    logging.getLogger("tsumevault").exception("[conteo] counting no disponible")
    counting = None

# VS3: biblioteca de vídeos (videos_api.py), con su propia BD. Si falla al cargar, sin rutas y lo demás sigue igual.
try:
    import videos_api
    VIDEOS_GET_ROUTES, VIDEOS_POST_ROUTES = videos_api.GET_ROUTES, videos_api.POST_ROUTES
except Exception:  # noqa: BLE001 — un fallo aquí nunca debe tumbar el sync
    logging.getLogger("tsumevault").exception("[videos] videos_api no disponible")
    videos_api, VIDEOS_GET_ROUTES, VIDEOS_POST_ROUTES = None, {}, {}

# BB8: biblioteca de libros (books_api.py): lee la de Calibre y guarda aparte por qué página vas. Si falla al cargar, sin rutas.
try:
    import books_api
    BOOKS_GET_ROUTES, BOOKS_POST_ROUTES = books_api.GET_ROUTES, books_api.POST_ROUTES
except Exception:  # noqa: BLE001 — un fallo aquí nunca debe tumbar el sync
    logging.getLogger("tsumevault").exception("[libros] books_api no disponible")
    books_api, BOOKS_GET_ROUTES, BOOKS_POST_ROUTES = None, {}, {}


# TC: control de las tareas automáticas (tasks_api.py). Sin el módulo, sin rutas y sin cuadro en ⚙.
try:
    import tasks_api
    TASKS_POST_ROUTES = tasks_api.POST_ROUTES
except Exception:  # noqa: BLE001 — un fallo aquí nunca debe tumbar el sync
    logging.getLogger("tsumevault").exception("[tareas] tasks_api no disponible")
    tasks_api, TASKS_POST_ROUTES = None, {}


def _tasks_status(fox, videos, archivo):
    """Lista de tareas para ⚙; None si no se puede hacer (el resto del estado sale igual)."""
    if tasks_api is None:
        return None
    try:
        now = tasks_api.utcnow()
        vdb = videos_api.db_path() if videos_api is not None else os.path.join(SCRIPT_DIR, "videos", "videos.db")
        return tasks_api.server_rows(now, backup_dir=BACKUP_DIR, videos_db=vdb, fox=fox, videos=videos, archivo=archivo) + tasks_api.pc_rows(now)
    except Exception:  # noqa: BLE001
        logging.getLogger("tsumevault").exception("[tareas] estado")
        return None


def _videos_status():
    """Un fallo en los vídeos no puede dejar sin estado del servidor."""
    try:
        return videos_api.server_status() if videos_api is not None else None
    except Exception:  # noqa: BLE001
        logging.getLogger("tsumevault").exception("[videos] estado")
        return None


def _books_status():
    try:
        return books_api.server_status() if books_api is not None else None
    except Exception:  # noqa: BLE001
        logging.getLogger("tsumevault").exception("[libros] estado")
        return None


# IA1: estas rutas se despachan SIN DB_LOCK (no tocan la BD y una jugada tarda
# segundos: bajo el candado, cualquier sync esperaria a que la IA piense).
AI_GET_ROUTES = {
    "/ai/status": handle_ai_status,
    "/ai/pc/pending": handle_ai_pc_pending,  # PC2
}

AI_POST_ROUTES = {
    "/ai/move": handle_ai_move,
    "/ai/score": handle_ai_score,
    "/ai/graph": handle_ai_graph,      # AN1
    "/ai/analyze": handle_ai_analyze,  # AN1
    "/ai/graph_job": handle_ai_graph_job,  # AN4
    "/ai/analysis_status": handle_ai_analysis_status,  # PA6
    "/ai/mistake_best": handle_ai_mistake_best,
    "/ai/review": handle_ai_review,            # RP2
    "/ai/review_move": handle_ai_review_move,  # RP3
    "/ai/pc/result": handle_ai_pc_result,      # PC2
}


GET_ROUTES = {
    "/db/collections": handle_get_collections,
    "/db/chapters": handle_get_chapters,
    "/db/problems": handle_get_problems,
    "/db/problem": handle_get_problem,
    "/db/runs": handle_get_runs,
    "/db/last_run_stats": handle_get_last_run_stats,
    "/db/last_run_stats_all": handle_get_last_run_stats_all,
    "/db/struggling": handle_get_struggling,
    "/db/run/items": handle_get_run_items,
    "/db/difficulty_range": handle_get_difficulty_range,
    "/db/audit": handle_get_audit,  # T20
    "/server/status": handle_server_status,  # ST1
    "/sync/snapshot": handle_sync_snapshot,
    "/sync/pull": handle_sync_pull,
    "/sync/static_version": handle_sync_static_version,
    "/sync/games": handle_sync_games,
    "/sync/player_state": handle_get_player_state,  # estado del player
    "/sync/chapter_mostrar_by_name": handle_get_chapter_mostrar_by_name,  # LP1
    "/sync/chapter_mostrar_by_lesson": handle_get_chapter_mostrar_by_lesson,  # LP2
    "/sync/sm2/pull": handle_sync_sm2_pull,
    "/sync/problem_tags/pull": handle_sync_problem_tags_pull,  # T23
    "/sync/joseki_sm2/pull": handle_sync_joseki_sm2_pull,  # J2
    "/sync/joseki_attempts/pull": handle_sync_joseki_attempts_pull,  # J2
    "/sync/focus/pull": handle_sync_focus_pull,  # FC1
    "/sync/ai_games/pull": handle_sync_ai_games_pull,  # IA2
    "/sync/my_games/pull": handle_sync_my_games_pull,  # FP4
    "/sync/game_reviews/pull": handle_sync_game_reviews_pull,  # RP1
    "/sync/counting/pull": handle_sync_counting_pull,  # CT1
    "/sync/joseki_log/pull": handle_sync_joseki_log_pull,  # JD2
    "/sync/game_metrics/pull": handle_sync_game_metrics_pull,  # ES1
}


POST_ROUTES = {
    "/db/attempt": handle_post_attempt,
    "/db/run": handle_post_run,
    "/sync/push": handle_sync_push,
    "/sync/player_state": handle_post_player_state,  # estado del player
    "/db/runs/delete": handle_delete_runs,
    "/sync/check_runs": handle_sync_check_runs,
    "/admin/import_games": handle_admin_import_games,
    "/admin/import_my_collection": handle_admin_import_my_collection,
    "/sync/sm2/push": handle_sync_sm2_push,
    "/sync/tags/delete": handle_sync_tags_delete,  # T23
    "/sync/problem_tags/push": handle_sync_problem_tags_push,  # T23
    "/sync/joseki_sm2/push": handle_sync_joseki_sm2_push,  # J2
    "/sync/joseki_attempts/push": handle_sync_joseki_attempts_push,  # J2
    "/sync/focus/push": handle_sync_focus_push,  # FC1
    "/sync/ai_games/push": handle_sync_ai_games_push,  # IA2
    "/sync/my_games/push": handle_sync_my_games_push,  # FP4
    "/sync/game_reviews/push": handle_sync_game_reviews_push,  # RP1
    "/sync/counting/push": handle_sync_counting_push,  # CT1
    "/sync/joseki_log/push": handle_sync_joseki_log_push,  # JD2
}

PUT_ROUTES = {
    "/db/run": handle_put_run,
    "/sync/chapter_visibility": handle_sync_chapter_visibility,  # T34
    "/sync/chapter_mostrar_by_name": handle_put_chapter_mostrar_by_name,  # LP1
    "/sync/chapter_mostrar_by_lesson": handle_put_chapter_mostrar_by_lesson,  # LP2
    "/sync/problems_hidden": handle_sync_problems_hidden,  # T13
    "/sync/tags": handle_sync_tags,  # T23
}


class Handler(BaseHTTPRequestHandler):
    # Fase 1 (§4.2): timeout de socket — una conexión colgada no retiene el hilo.
    timeout = 30

    def log_message(self, fmt, *args):
        # Log de acceso vía logging (sin bodies — Fase 1, §4.3).
        log.info("%s %s", self.address_string(), fmt % args)

    def _send_cors(self):
        """Fase 1 (§4.1): CORS restringido — solo se refleja un Origin permitido."""
        origin = self.headers.get("Origin", "")
        if origin in ALLOWED_ORIGINS:
            self.send_header("Access-Control-Allow-Origin", origin)
            self.send_header("Vary", "Origin")

    def do_OPTIONS(self):
        self.send_response(200)
        self._send_cors()
        self.send_header("Access-Control-Allow-Methods", "GET, POST, PUT, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, X-Auth-Token, X-Sync-Client, Range")
        self.send_header("Access-Control-Max-Age", "86400")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def _gate(self, write=False):
        """Auth por token + verificación de Origin en escrituras (Fase 1, §4.1).

        Devuelve True si la petición puede continuar; si no, responde y
        devuelve False. Con TSUMEVAULT_TOKEN sin definir la auth se omite
        (modo compatibilidad).
        """
        if AUTH_TOKEN:
            if self.headers.get("X-Auth-Token", "") != AUTH_TOKEN:
                self._respond(401, {"error": "unauthorized"})
                return False
        if write:
            origin = self.headers.get("Origin")
            # Origin ausente = cliente no-navegador (curl, scripts propios): permitido.
            if origin is not None and origin not in ALLOWED_ORIGINS:
                self._respond(403, {"error": "forbidden origin"})
                return False
        return True

    def _sync_client_ok(self, path):
        """SV1: exige X-Sync-Client >= SYNC_CLIENT_MIN a las escrituras de datos
        que vienen de un navegador. Responde 426 y devuelve False si no."""
        if self.headers.get("Origin") is None:
            return True  # cliente no-navegador (scripts propios)
        if path in SYNC_CLIENT_EXEMPT or path.startswith("/admin/"):
            return True
        try:
            v = int(self.headers.get("X-Sync-Client", "0") or 0)
        except ValueError:
            v = 0
        if v >= SYNC_CLIENT_MIN:
            return True
        log.warning("escritura rechazada (cliente de sync antiguo): %s", path)
        self._respond(426, {"error": "client too old", "min": SYNC_CLIENT_MIN})
        return False

    def _dispatch(self, handler, arg, db_lock=True):
        try:
            if db_lock:
                with DB_LOCK:
                    result = handler(arg)
            else:
                result = handler(arg)  # IA1: rutas /ai/* (no tocan la BD)
        except (ValueError, TypeError, KeyError) as e:
            # Parámetros/payload malformados → 400 (Fase 1, 3.11).
            log.warning("bad request %s: %r", self.path, e)
            self._respond(400, {"error": "bad request"})
            return
        except Exception:
            # Fase 1 (§4.3): el detalle queda en el log, no en la respuesta.
            log.exception("error handling %s", self.path)
            self._respond(500, {"error": "internal server error"})
            return
        if books_api is not None and isinstance(result, books_api.File):
            self._send_file(result)
        elif isinstance(result, tuple):
            self._respond(result[1], result[0])
        else:
            self._respond(200, result)

    def do_GET(self):
        parsed = urlparse(self.path)
        ai_handler = AI_GET_ROUTES.get(parsed.path) or ARCHIVE_GET_ROUTES.get(parsed.path) or FOX_GET_ROUTES.get(parsed.path) or VIDEOS_GET_ROUTES.get(parsed.path) or BOOKS_GET_ROUTES.get(parsed.path)  # IA1, AR2, FX1, VS3, BB8: sin DB_LOCK
        handler = ai_handler or GET_ROUTES.get(parsed.path)
        if not handler:
            self._respond(404, {"error": "not found"})
            return
        if not self._gate(write=False):
            return
        # AR2: el archivo necesita los parámetros vacíos (phase= es "tabla principal"); el resto, como siempre
        qs = parse_qs(parsed.query, keep_blank_values=parsed.path in ARCHIVE_GET_ROUTES)
        self._dispatch(handler, qs, db_lock=ai_handler is None)

    def do_POST(self):
        self._handle_write(POST_ROUTES, {**AI_POST_ROUTES, **FOX_POST_ROUTES, **VIDEOS_POST_ROUTES, **BOOKS_POST_ROUTES, **TASKS_POST_ROUTES})   # IA1, FP, VS3, BB8, TC: sin DB_LOCK

    def do_PUT(self):
        self._handle_write(PUT_ROUTES)

    def _handle_write(self, routes, ai_routes=None):
        parsed = urlparse(self.path)
        ai_handler = (ai_routes or {}).get(parsed.path)  # IA1
        handler = ai_handler or routes.get(parsed.path)
        if not handler:
            self._respond(404, {"error": "not found"})
            return
        if not self._gate(write=True):
            return
        if ai_handler is None and not self._sync_client_ok(parsed.path):
            return
        try:
            body = self._read_body()
        except _BodyError as e:
            self._respond(e.code, {"error": str(e)})
            return
        self._dispatch(handler, body, db_lock=ai_handler is None)

    def _read_body(self):
        """Lee y parsea el body JSON. Lanza _BodyError si es inválido.

        Fase 1 (3.11/§4.2): antes un JSON malformado explotaba fuera del try
        del dispatcher (conexión colgada) y no había límite de tamaño.
        """
        try:
            length = int(self.headers.get("Content-Length", 0) or 0)
        except ValueError:
            raise _BodyError(400, "invalid content-length")
        if length > MAX_BODY_BYTES:
            raise _BodyError(413, "body too large")
        if not length:
            return {}
        raw = self.rfile.read(length)
        try:
            body = json.loads(raw)
        except Exception:
            raise _BodyError(400, "invalid json")
        if not isinstance(body, dict):
            raise _BodyError(400, "invalid json")
        return body

    def _send_file(self, f):
        """BB8: un fichero, entero o el trozo que pida la cabecera Range (PDF.js abre así un libro grande sin bajarlo entero)."""
        with open(f.path, "rb") as fh:
            size = os.fstat(fh.fileno()).st_size
            start, end, code = 0, size - 1, 200
            m = re.fullmatch(r"bytes=(\d*)-(\d*)", self.headers.get("Range", "").strip())
            if m and (m[1] or m[2]):
                if m[1]:
                    start, end = int(m[1]), min(int(m[2]) if m[2] else size - 1, size - 1)
                else:                                       # los últimos n bytes
                    start = max(0, size - int(m[2]))
                code = 206 if start <= end else 416
            self.send_response(code)
            self._send_cors()
            self.send_header("Access-Control-Expose-Headers", "Accept-Ranges, Content-Range, Content-Length")
            self.send_header("Accept-Ranges", "bytes")
            if code == 416:
                self.send_header("Content-Range", f"bytes */{size}")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            self.send_header("Content-Type", f.ctype)
            self.send_header("Cache-Control", "private, max-age=86400")
            if code == 206:
                self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
            left = end - start + 1
            self.send_header("Content-Length", str(left))
            self.end_headers()
            fh.seek(start)
            try:
                while left > 0:
                    b = fh.read(min(left, 1 << 18))
                    if not b:
                        break
                    self.wfile.write(b)
                    left -= len(b)
            except (BrokenPipeError, ConnectionResetError, TimeoutError):
                self.close_connection = True                 # el lector ya no lo quiere (ha pasado de página)

    def _respond(self, code, obj):
        body = json.dumps(obj, ensure_ascii=False).encode()
        accept_encoding = self.headers.get("Accept-Encoding", "")
        self.send_response(code)
        self._send_cors()
        self.send_header("Content-Type", "application/json")
        if "gzip" in accept_encoding and len(body) > 1024:
            body = gzip.compress(body, compresslevel=6)
            self.send_header("Content-Encoding", "gzip")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass


if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
    )
    if not os.path.isfile(DB_PATH):
        log.warning(
            "DB no encontrada: %s — ejecuta tsumevault_init.py primero.", DB_PATH
        )

    try:
        import socket

        local_ip = socket.gethostbyname(socket.gethostname())
    except Exception:
        # Fase 1 (§4.6): un host sin resolución de hostname ya no impide arrancar.
        local_ip = "?"
    log.info("TsumeVault API → http://localhost:%d", PORT)
    log.info("Red local      → http://%s:%d", local_ip, PORT)
    log.info("DB             → %s", DB_PATH)
    if AUTH_TOKEN:
        log.info("Auth: X-Auth-Token ACTIVADO")
    else:
        log.warning(
            "Auth: TSUMEVAULT_TOKEN no definido — autenticación DESACTIVADA (modo compatibilidad)"
        )
    log.info("Orígenes permitidos: %s", ", ".join(sorted(ALLOWED_ORIGINS)))
    migrate_db()
    threading.Thread(target=ai_startup_scan, name="ai-startup-scan", daemon=True).start()  # AN4
    threading.Thread(target=metrics_startup_scan, name="metrics-scan", daemon=True).start()  # ES1
    count_start()  # CT1
    if FOX_IMPORTER is not None and fox_api.DAILY_AT != "off":   # FP3
        threading.Thread(target=fox_daily_loop, args=(float(os.environ.get("TSUMEVAULT_FOX_TICK") or 60),),
                         name="fox-daily", daemon=True).start()
    if videos_api is not None:   # VS4
        threading.Thread(target=videos_api.daily_loop, args=(float(os.environ.get("TSUMEVAULT_VIDEOS_TICK") or 60),),
                         name="videos-daily", daemon=True).start()

    server = ThreadingHTTPServer(("0.0.0.0", PORT), Handler)
    server.daemon_threads = True

    # T11: apagado limpio con SIGTERM/SIGINT (systemd/docker). shutdown() debe
    # invocarse desde otro hilo: llamado desde el propio hilo de serve_forever
    # se bloquearia. Tras serve_forever se cierra el socket y se sale con 0.
    def _shutdown(signum, _frame):
        log.info("Señal %d recibida — apagando limpiamente…", signum)
        threading.Thread(target=server.shutdown, daemon=True).start()

    signal.signal(signal.SIGTERM, _shutdown)
    signal.signal(signal.SIGINT, _shutdown)
    server.serve_forever()
    server.server_close()
    if AI_SERVICE is not None:
        AI_SERVICE.shutdown()  # IA1: cerrar el motor (no dejar KataGo huerfano)
    log.info("Servidor detenido.")
    sys.exit(0)
