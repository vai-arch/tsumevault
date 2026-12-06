#!/usr/bin/env python3
"""SB1: extrae del cliente real applySm2Tombstones (y el esquema local) para
probarlo en Node contra un sql.js real, y el bloque "Sync SM-2" de doSync para
comprobar el orden pull -> tombstones -> push. Mismo patron que extract_focus.py.
Uso: python3 extract_sm2_tomb.py && node test_sm2_tomb.js"""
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
chunks = []
for m in ("function dbExec(", "function dbQuery(", "function dbQueryOne(", "function createSchema(",
          "function applySm2Tombstones("):
    block, _ = extract_block(find_line(m))
    chunks.append(f"// -- {m} --\n" + block)
bundle = "\n\n".join(chunks)
io.open(os.path.join(_HERE, "sm2_tomb_bundle.js"), "w", encoding="utf-8", newline="").write(bundle)
# Texto (no ejecutable) del bloque Sync SM-2 de doSync y de pullSm2State.
i0 = find_line("// ── Sync SM-2 ──")
i1 = find_line("} catch (e) { console.warn('[sync] sm2 sync failed', e); }", i0)
p0 = find_line("async function pullSm2State(")
pblock, _ = extract_block(p0)
io.open(os.path.join(_HERE, "sm2_tomb_sync.txt"), "w", encoding="utf-8", newline="").write(
    "\n".join(lines[i0:i1 + 1]) + "\n//@@PULL@@\n" + pblock)
print(f"sm2_tomb_bundle: {len(bundle)} chars, {len(chunks)} bloques")
