#!/usr/bin/env python3
"""FC2: extrae del cliente real la API local de Focus (y lo que necesita) para
probarla en Node contra un sql.js real. Mismo patrón que extract_tags.py.
Uso: python3 extract_focus.py && node test_focus.js"""
import io, re
import os
_HERE = os.path.dirname(os.path.abspath(__file__))   # tests/: el bundle queda aquí
_ROOT = os.path.dirname(_HERE)                         # raíz del repo: tsumevault.html
import sys as _sys; _sys.path.insert(0, _HERE)
from page_source import page_source   # AR3a: la página tal como era (con board_core.js y ai_pure.js dentro)
_html = page_source(_ROOT)
src = max(re.findall(r"<script>(.*?)</script>", _html, re.S), key=len)
lines = src.replace("\r\n", "\n").split("\n")   # vale con LF (repo) y con CRLF (checkout de Windows)
def find_line(startswith, from_line=0):
    for i in range(from_line, len(lines)):
        if lines[i].strip().startswith(startswith):
            return i
    raise SystemExit(f"no encontrado: {startswith!r}")
def extract_block(start_idx):
    depth = 0; out = []; started = False
    for i in range(start_idx, len(lines)):
        line = lines[i]; out.append(line)
        for ch in line:
            if ch == "{": depth += 1; started = True
            elif ch == "}": depth -= 1
        if started and depth == 0:
            return "\n".join(out), i
    raise SystemExit(f"bloque sin cerrar desde línea {start_idx}")
chunks = []
def grab(marker):
    i = find_line(marker); block, _ = extract_block(i)
    chunks.append(f"// ── {marker} ──\n" + block)
for m in ("function dbExec(", "function dbQuery(", "function dbQueryOne(", "function createSchema(",
          "function makeUUID(", "function localDateStr(", "function localInsertAttempt(", "function setChapterMostrar(",
          "function focusNorm(", "function focusStamp(", "function localFocusGet(", "function localFocusList(",
          "function localFocusNameTaken(", "function focusTouch(", "function focusSetChapterRow(",
          "function localFocusCreate(", "function localFocusRename(", "function localFocusDelete(",
          "function localFocusOfChapter(", "function localFocusChapterMap(", "function localFocusChapterBadges(", "function localFocusAddChapter(",
          "function localFocusRemoveChapter(", "function localChapterHasCompletedRun(", "function focusChapterState(",
          "function localFocusSetPromoted(", "function localFocusChapters(", "function localFocusArchiveCheck(",
          "function localFocusArchive(", "function localFocusReopen(", "function localFocusSessionProblems(",
          "function localFocusSessionStart(", "function localFocusSessionComplete(", "function focusFirstAttempts(",
          "function focusPct(", "function localFocusSessionStats(", "function localFocusProgress(",
          "function localFocusLevels(", "function localFocusLevelInfo(", "function focusDaysSince(",
          "function localFocusTodayStatus(", "function focusIsStuck(", "function localFocusSplit(", "function localChapterFresh(", "function localFreshCounts(",
          "function localChapterMastered(", "function localChapterLastRunAt(", "function localFocusTargets(", "function localGetLastRunStats(", "function runItemCounts(", "function localInsertRun(",
          "function focusPendingOrder(", "function focusRunQueue("):
    grab(m)
for c in ("const RUN_COMPLETED = ", "const PROBLEM_FRESH = "):   # hasta el cierre de la plantilla
    i = find_line(c); j = i
    while not lines[j].rstrip().endswith("`;"): j += 1
    chunks.append("\n".join(lines[i:j + 1]).replace("const ", "var ", 1))
bundle = "\n\n".join(chunks)
io.open(os.path.join(_HERE, "focus_bundle.js"), "w", encoding="utf-8", newline="").write(bundle)
print(f"focus_bundle: {len(bundle)} chars, {len(chunks)} bloques")
