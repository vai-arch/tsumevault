#!/usr/bin/env python3
"""Run desde Review: extrae del cliente real los grupos de fuentes, el candidato
"Needs work" por fuente y el limite diario, para probarlos en Node contra un
sql.js real. Mismo patron que extract_focus.py.
Uso: python3 extract_review_run.py && node test_review_run.js"""
import io, re, os, sys
_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(_HERE)
sys.path.insert(0, _HERE)
from page_source import page_source
_html = page_source(_ROOT)
src = max(re.findall(r"<script>(.*?)</script>", _html, re.S), key=len)
lines = src.replace("\r\n", "\n").split("\n")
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
            if ch in "{[": depth += 1; started = True
            elif ch in "}]": depth -= 1
        if started and depth == 0:
            return "\n".join(out), i
    raise SystemExit(f"bloque sin cerrar desde linea {start_idx}")
chunks = ["var PCT_GREEN = 90;"]
def grab(marker):
    i = find_line(marker); block, _ = extract_block(i)
    chunks.append(f"// -- {marker} --\n" + block)
chunks.append(lines[find_line("const CH_HAS_VISIBLE =")].strip())
for m in ("function dbExec(", "function dbQuery(", "function dbQueryOne(", "function createSchema(",
          "function localDateStr(", "function diffLabel(", "function runItemCounts(", "function localGetLastRunStatsAll(",
          "const SOURCE_GROUPS =", "function sourceGroupRank(", "function sortSourcesByGroup(",
          "function isRunFromReviewSource(", "function localRunCandidates(", "function localSourceRunDoneToday(",
          "function runCandidateTitle(", "function rvRunButton("):
    grab(m)
bundle = "\n\n".join(chunks)
io.open(os.path.join(_HERE, "review_run_bundle.js"), "w", encoding="utf-8", newline="").write(bundle)
print(f"review_run_bundle: {len(bundle)} chars, {len(chunks)} bloques")
