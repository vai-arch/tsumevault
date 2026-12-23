#!/usr/bin/env python3
"""Extrae del cliente las funciones de sync a tests/harness_bundle.js para probarlas
en Node con harness.js (contra el servidor real).

Extracción por emparejamiento de llaves desde la línea de inicio de cada
función/bloque. Si algo no se encuentra, aborta: el arnés debe probar el
código real, no una copia divergente. Usa page_source (AR3a): la página tal
como era, con js/board_core.js y js/ai_pure.js dentro.
"""
import io, os, re, sys

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(_HERE)
sys.path.insert(0, _HERE)
from page_source import page_source

html = page_source(_ROOT, newline_crlf=False)
src = max(re.findall(r"<script>(.*?)</script>", html, re.S), key=len)
lines = src.split("\n")


def find_line(startswith, from_line=0):
    for i in range(from_line, len(lines)):
        if lines[i].strip().startswith(startswith):
            return i
    raise SystemExit(f"no encontrado: {startswith!r}")


def extract_block(start_idx):
    """Desde la línea start_idx, devuelve el bloque hasta cerrar llaves."""
    depth = 0
    out = []
    started = False
    for i in range(start_idx, len(lines)):
        line = lines[i]
        out.append(line)
        for ch in line:
            if ch == "{":
                depth += 1
                started = True
            elif ch == "}":
                depth -= 1
        if started and depth == 0:
            return "\n".join(out), i
    raise SystemExit(f"bloque sin cerrar desde línea {start_idx}")


chunks = []


def grab(marker, label=None):
    i = find_line(marker)
    block, _ = extract_block(i)
    chunks.append(f"// ── {label or marker} ──\n" + block)


def grab_line(marker):
    chunks.append(f"// ── {marker} ──\n" + lines[find_line(marker)])


# Orden de dependencias
grab_line("const SYNC_TOKEN_KEY")
grab_line("const SYNC_CLIENT_VERSION")   # SV1: cabecera X-Sync-Client
grab("function syncFetch(")
grab("function localDateStr(")
grab("function localCountReviewPending(")
grab("function makeUUID(")
grab("function dbExec(")
grab("function dbQuery(")
grab("function dbQueryOne(")
grab("async function saveDB(")
# bloque de debounce: desde 'let saveDBTimer' hasta el listener de pagehide
i0 = find_line("let saveDBTimer")
i1 = find_line("window.addEventListener('pagehide'")
chunks.append("// ── debounce saveDB ──\n" + "\n".join(lines[i0:i1 + 1]))
grab("function localGetMaturity(")
grab("function snapshotDailyStats(")
grab("function applyMostrarUpTo(")
grab("function countPendingSync(")
grab("function getSyncMeta(")
grab("function setSyncMeta(")
grab("function migrateSyncMeta(")
grab("function migrateSyncColumns(")
grab("function createSchema(")
grab("function localInsertAttempt(")
grab_line("const SM2_AHEAD_SINCE")
grab("function sm2NextBase(")
grab("function updateSm2(")
grab("function localInsertRun(")
grab("function localUpdateRunStatus(")
grab("async function purgeEmptyRuns(")
# SV1: aviso de datos rancios (bloque entre marcadores)
a = find_line("// ── SV1: aviso de datos rancios")
b = find_line("// ── fin SV1 ──")
chunks.append("// ── SV1 ──\n" + "\n".join(lines[a:b + 1]))
grab("async function tryAutoSync(")
grab("async function doSync(")
grab("async function syncDeletedRuns(")
grab("async function deleteRun(")
grab("function localGetRunItems(")
grab("async function resumeRun(")

bundle = "\n\n".join(chunks)
io.open(os.path.join(_HERE, "harness_bundle.js"), "w", encoding="utf-8", newline="").write(bundle)
print(f"bundle: {len(bundle)} chars, {len(chunks)} bloques")
