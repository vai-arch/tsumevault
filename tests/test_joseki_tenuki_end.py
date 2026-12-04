#!/usr/bin/env python3
"""TVREQ-80: ningún problema de joseki generado puede terminar en un tenuki malo.

    python tests/test_joseki_tenuki_end.py

Un problema termina en un tenuki malo si:
  - acaba en «→ Ahora tenuki» (lo siguiente sería TU pase) y ese pase está marcado BM, o
  - su última jugada es un pase marcado BM (p. ej. un tenuki malo del rival que nadie castiga).

1. Genera los problemas de los maestros reales del repo (joseki/*.sgf) y comprueba que no hay
   ninguno así, y que los dos finales con tenuki existen (si no, la prueba no probaría nada).
2. Variantes de esos maestros, hechas en memoria: el tenuki con el que acaba cada problema se
   marca BM. El generador no debe sacar ningún problema que termine en él.
"""
import glob
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "tools"))
import generate_joseki_problems as G   # noqa: E402

FAILS, N = [], [0]


def check(name, cond, extra=""):
    N[0] += 1
    print(("PASS " if cond else "FAIL ") + name + (("  " + str(extra)) if extra and not cond else ""))
    if not cond:
        FAILS.append(name)


def own_pass_after(node, color):
    """El pase de `color` que sigue a `node` en el maestro (el de «→ Ahora tenuki»)."""
    return next((k for k in node["ch"] if k["c"] == color and G.is_pass(k) and not k.get("implicit")), None)


def endings(an):
    """Por problema: (id, tipo de final con tenuki, nodo del tenuki). tipo: 'own' | 'last' | None."""
    out = []
    root = an["res"]["data"]["root"]
    for p in an["problems"]:
        path = G.resolve(root, p["tokens"])
        last = path[-1]
        if "→ Ahora tenuki" in p["sgf"]:
            out.append((p["problem_id"], "own", own_pass_after(last, p["color"])))
        elif G.is_pass(last):
            out.append((p["problem_id"], "last", last))
        else:
            out.append((p["problem_id"], None, None))
    return out


def bad_endings(an):
    bad = []
    for pid, kind, node in endings(an):
        if kind == "own" and node is None:
            bad.append(pid + ": «→ Ahora tenuki» sin tu pase después en el maestro")
        elif kind and node.get("q") == "bad":
            bad.append(pid + (": acaba en «→ Ahora tenuki» y ese tenuki tuyo es malo (BM)" if kind == "own"
                              else ": acaba en un tenuki malo (BM) sin castigo"))
    return bad


def mark_bm(text, tokens):
    """El maestro con BM[1] en la jugada de `tokens` (y sin TE, que no puede ir con BM)."""
    node = G.raw_node_at(tokens, G.sgf_positions(text))
    assert node is not None, "no encontrado en el fichero: %s" % tokens
    edits = [(node.end, node.end, "BM[1]")]
    if "TE" in node.spans:
        a, b = node.spans["TE"][0]
        start = text.rfind("TE", 0, a)
        edits.append((start, b + 1, ""))
    for a, b, txt in sorted(edits, reverse=True):
        text = text[:a] + txt + text[b:]
    return text


masters = sorted(glob.glob(os.path.join(ROOT, "joseki", "*.sgf")))
check("hay maestros de josekis en el repo", len(masters) >= 2, masters)
n_own = n_last = n_mut = 0
for path in masters:
    stem = os.path.splitext(os.path.basename(path))[0]
    raw = open(path, "rb").read()
    an = G.analyze(raw, stem)
    check("%s: compila y genera problemas" % stem, an["res"]["ok"] and len(an["problems"]) > 0)
    bad = bad_endings(an)
    check("%s: ningún problema termina en un tenuki malo" % stem, not bad, " | ".join(bad))
    ends = [e for e in endings(an) if e[1]]
    n_own += sum(1 for e in ends if e[1] == "own")
    n_last += sum(1 for e in ends if e[1] == "last")

    # 2. Cada tenuki con el que acaba un problema, marcado BM en una copia del maestro
    text = raw.decode("utf-8")
    for pid, kind, node in ends:
        p = next(x for x in an["problems"] if x["problem_id"] == pid)
        tokens = p["tokens"] + (["pass"] if kind == "own" else [])
        an2 = G.analyze(mark_bm(text, tokens).encode("utf-8"), stem)
        n_mut += 1
        marked = an2["res"]["ok"] and G.resolve(an2["res"]["data"]["root"], tokens)[-1].get("q") == "bad"
        check("%s: anti-vacío: el tenuki de %s queda marcado BM en la copia" % (stem, pid), marked)
        if kind == "last":
            warn = [it for it in an2["items"] if "tenuki malo del rival" in (it.get("problem") or it.get("msg") or str(it))]
            check("%s: con el tenuki del rival de %s marcado BM, avisa (sin #ok) de que falta tu castigo" % (stem, pid),
                  len(warn) == 1 and not warn[0].get("okable"), warn)
            check("%s: anti-vacío: ese problema ya no se genera" % stem, all(x["problem_id"] != pid for x in an2["problems"]))
        bad2 = bad_endings(an2)
        check("%s: con el tenuki de %s marcado BM, ningún problema termina en él" % (stem, pid),
              not bad2, " | ".join(bad2))

check("anti-vacío: hay problemas que acaban en «→ Ahora tenuki» (%d)" % n_own, n_own > 0)
check("anti-vacío: hay problemas cuya última jugada es un tenuki (%d)" % n_last, n_last > 0)
check("anti-vacío: se probaron variantes con el tenuki marcado BM (%d)" % n_mut, n_mut == n_own + n_last)

print("\n%d/%d PASS" % (N[0] - len(FAILS), N[0]))
print("RESULTADO JOSEKI TENUKI: " + ("TODO OK" if not FAILS else "%d FALLOS" % len(FAILS)))
sys.exit(1 if FAILS else 0)
