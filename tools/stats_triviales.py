"""Estadisticas de problemas "triviales" en Review (solo lectura).

Cuenta cuantos problemas del SM-2 llevan todo aciertos, con cuantos intentos
y en cuanto tiempo, y cuantos de ellos te vencen en las proximas semanas.
Sirve para decidir con datos si merece la pena hacer algo con ellos.
Solo cuenta intentos de Runs y Review (ni Focus ni Free), como la app.

Uso (desde la raiz del repo, tras bajar_BD_de_Hetzner.bat):

    python tools/stats_triviales.py                       # usa server/tsumeVault.db
    python tools/stats_triviales.py ruta/a/otra.db

Abre la base de datos en modo solo lectura: no modifica nada.
"""
import sqlite3
import statistics
import sys
from collections import Counter, defaultdict
from datetime import date, timedelta

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

DB = sys.argv[1] if len(sys.argv) > 1 else "server/tsumeVault.db"
HORIZONTES = (7, 14, 28)          # dias hacia delante
MIN_INTENTOS = (1, 2, 3, 4)       # "todo aciertos en al menos N intentos"
MAX_SEG = (5, 10, 15, 20, 30)     # mediana de tiempo por debajo de X segundos


def cargar(con):
    """Un registro por problema que esta en el SM-2 y no esta oculto."""
    filas = con.execute("""
        SELECT s.source, s.problem_id, s.due_date, s.repetitions
        FROM sm2_state s
        LEFT JOIN problems p ON p.source = s.source AND p.problem_id = CAST(s.problem_id AS INTEGER)
        WHERE COALESCE(p.hidden, 0) = 0
    """).fetchall()   # CAST sobre s y no sobre p: asi usa la clave primaria de problems
    probs = {(src, pid): {"src": src, "due": due, "reps": reps, "res": [], "t": []}
             for src, pid, due, reps in filas}

    for src, pid, res, t in con.execute(
            "SELECT source, CAST(problem_id AS TEXT), result, time_ms FROM attempts "
            "WHERE run_id IS NOT NULL ORDER BY created_at"):
        p = probs.get((src, pid))
        if p is None:
            continue
        p["res"].append(res)
        if t is not None and t > 0:
            p["t"].append(t / 1000.0)
    for p in probs.values():
        p["n"] = len(p["res"])
        # la app guarda 'correct'/'wrong' (el comentario de db_schema.sql dice 1/0)
        p["perfecto"] = p["n"] > 0 and all(r in ("correct", 1) for r in p["res"])
        p["mediana"] = statistics.median(p["t"]) if p["t"] else None
    return list(probs.values())


def dias_hasta(due, hoy):
    try:
        return (date.fromisoformat(due[:10]) - hoy).days
    except ValueError:
        return None


def pct(a, b):
    return f"{(100.0 * a / b):5.1f}%" if b else "    -"


def main():
    con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    hoy = date.today()
    probs = cargar(con)
    for p in probs:
        p["dias"] = dias_hasta(p["due"], hoy)

    total = len(probs)
    print(f"Base de datos: {DB}")
    print(f"Hoy: {hoy}   Problemas en Review (SM-2, no ocultos): {total}")
    if not total:
        return

    def vence(p, h):  # vencido o vence dentro de h dias
        return p["dias"] is not None and p["dias"] <= h

    # 1. Carga de las proximas semanas
    print("\n== 1. Carga de Review en las proximas semanas ==")
    print("   (incluye lo ya vencido)")
    for h in HORIZONTES:
        en_h = [p for p in probs if vence(p, h)]
        perf = sum(1 for p in en_h if p["perfecto"])
        print(f"   proximos {h:2d} dias: {len(en_h):5d} problemas"
              f"  ({len(en_h) / (h + 1):5.1f}/dia)  de ellos sin ningun fallo: {perf:5d} {pct(perf, len(en_h))}")

    # 2. Por numero de intentos
    print("\n== 2. Problemas sin ningun fallo, por numero de intentos ==")
    print(f"   {'intentos':>8} {'total':>7} {'sin fallo':>10} {'':>6}   " +
          "  ".join(f"vence<={h}d" for h in HORIZONTES))
    por_n = defaultdict(list)
    for p in probs:
        por_n[min(p["n"], 6)].append(p)
    for n in sorted(por_n):
        grupo = por_n[n]
        perf = [p for p in grupo if p["perfecto"]]
        etiqueta = f"{n}+" if n == 6 else str(n)
        print(f"   {etiqueta:>8} {len(grupo):7d} {len(perf):10d} {pct(len(perf), len(grupo))}   " +
              "  ".join(f"{sum(1 for p in perf if vence(p, h)):9d}" for h in HORIZONTES))

    # 3. Tiempos de los que no han fallado nunca
    perf = [p for p in probs if p["perfecto"] and p["mediana"] is not None]
    print("\n== 3. Tiempo mediano de respuesta de los problemas sin fallo ==")
    tramos = [(0, 5), (5, 10), (10, 15), (15, 20), (20, 30), (30, 60), (60, None)]
    for lo, hi in tramos:
        n = sum(1 for p in perf if p["mediana"] >= lo and (hi is None or p["mediana"] < hi))
        nombre = f"{lo:>3}-{hi:<3} s" if hi else f"{lo:>3}+    s"
        barra = "#" * round(50 * n / len(perf)) if perf else ""
        print(f"   {nombre} {n:6d} {pct(n, len(perf))} {barra}")

    # 4. Matriz de candidatos a "trivial": todo aciertos, >= N intentos, mediana < X s
    print("\n== 4. Candidatos a trivial: sin fallo, >= N intentos y mediana < X s ==")
    print("   cada celda: total  /  los que vencen en los proximos 28 dias")
    print("   " + " " * 10 + "".join(f"{'< ' + str(s) + ' s':>16}" for s in MAX_SEG))
    for n in MIN_INTENTOS:
        celdas = []
        for s in MAX_SEG:
            c = [p for p in perf if p["n"] >= n and p["mediana"] < s]
            celdas.append(f"{len(c):6d} / {sum(1 for p in c if vence(p, 28)):5d}")
        print(f"   >= {n} int. " + "".join(f"{x:>16}" for x in celdas))

    # 5. Por fuente (criterio intermedio: >= 2 intentos, < 15 s)
    print("\n== 5. Por fuente (sin fallo, >= 2 intentos, mediana < 15 s) ==")
    tot_src = Counter(p["src"] for p in probs)
    triv = Counter(p["src"] for p in perf if p["n"] >= 2 and p["mediana"] < 15)
    triv28 = Counter(p["src"] for p in perf if p["n"] >= 2 and p["mediana"] < 15 and vence(p, 28))
    print(f"   {'fuente':<22} {'en Review':>9} {'triviales':>10} {'':>6} {'vencen<=28d':>12}")
    for src, n in tot_src.most_common():
        print(f"   {src:<22} {n:9d} {triv[src]:10d} {pct(triv[src], n)} {triv28[src]:12d}")

    sin_t = sum(1 for p in probs if p["perfecto"] and p["mediana"] is None)
    if sin_t:
        print(f"\n   Nota: {sin_t} problemas sin fallo no tienen tiempo guardado y no entran en 3-5.")


if __name__ == "__main__":
    main()
