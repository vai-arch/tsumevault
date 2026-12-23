"""Mide si Review te pregunta los problemas demasiado pronto (solo lectura).

Calcula cuanto aciertas segun los dias que han pasado desde la ultima vez que
viste el problema. Si el acierto no baja con los dias, los intervalos del SM-2
se podrian alargar sin perder nada. Al final simula cuanta carga se quitaria.

Uso (desde la raiz del repo, tras bajar_BD_de_Hetzner.bat):

    python tools/stats_intervalos.py                      # usa server/tsumeVault.db
    python tools/stats_intervalos.py ruta/a/otra.db

Abre la base de datos en modo solo lectura: no modifica nada.

Como se cuenta:
- Solo respuestas de sesiones de Review a problemas no ocultos cuya respuesta
  anterior en un run fue un acierto (tras un fallo se repiten al dia siguiente).
- Los dias van desde la ultima vez que lo viste, tambien en Free o en Focus.
- "Nunca fallado" = sin ningun fallo en runs ni en Review antes de esa respuesta.
"""
import math
import random
import sqlite3
import sys
from collections import defaultdict
from datetime import date, datetime

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

DB = sys.argv[1] if len(sys.argv) > 1 else "server/tsumeVault.db"
TRAMOS = [(2, 6), (6, 10), (10, 15), (15, 25), (25, 38), (38, 60), (60, 95), (95, 9999)]
MIN_CASOS = 30          # con menos casos, el % sale entre parentesis
SEMANAS = 12            # duracion de la simulacion
VUELTAS = 20            # repeticiones de la simulacion (se hace la media)


def cargar(con):
    """Intentos de cada problema no oculto, en orden: (fecha, tipo de run o None, acierto)."""
    hist = defaultdict(list)
    for src, pid, run, res, creado, tipo in con.execute("""
            SELECT a.source, a.problem_id, a.run_id, a.result, a.created_at, r.type
            FROM attempts a
            JOIN problems p ON p.source = a.source AND p.problem_id = a.problem_id
            LEFT JOIN runs r ON r.id = a.run_id
            WHERE p.hidden = 0
            ORDER BY a.created_at, a.id"""):
        cuando = datetime.fromisoformat(creado.replace("Z", "+00:00"))
        en_run = None if run is None else (tipo or "?")
        hist[(src, str(pid))].append((cuando, en_run, res in ("correct", 1)))
    return hist


def respuestas(hist):
    """Una fila por respuesta de Review que sirve para medir."""
    out = []
    for (src, _), intentos in hist.items():
        seguidos = fallos = 0
        ultima = None
        for cuando, en_run, ok in intentos:
            if en_run == "review" and seguidos > 0:
                dias = (cuando - ultima).total_seconds() / 86400
                out.append({"src": src, "dias": dias, "ok": ok, "seguidos": seguidos, "fallado": fallos > 0})
            if en_run is not None:
                seguidos = seguidos + 1 if ok else 0
                fallos += not ok
            ultima = cuando
    return out


def margen(ok, n):
    """Intervalo de confianza del 95 % (Wilson), en %."""
    z, p = 1.96, ok / n
    centro = (p + z * z / (2 * n)) / (1 + z * z / n)
    radio = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return 100 * (centro - radio), 100 * (centro + radio)


def nombre(t):
    return f"{t[0]}+ dias" if t[1] == 9999 else f"{t[0]}-{t[1]} dias"


def celda(filas):
    if not filas:
        return "-"
    p = 100 * sum(f["ok"] for f in filas) / len(filas)
    s = f"{p:.1f}%"
    return f"{s} de {len(filas)}" if len(filas) >= MIN_CASOS else f"({s} de {len(filas)})"


def en_tramo(filas, t):
    return [f for f in filas if t[0] <= f["dias"] < t[1]]


def simular(estado, nuevos_dia, p_nuevo, acierto, saltar, rng):
    """Respuestas de Review en SEMANAS semanas. Misma regla que updateSm2() de la app.

    saltar=False es la regla anterior al 25-dic-2026; saltar=True, la actual: a un problema nunca fallado se le adelanta un paso (la primera
    vez vuelve en 15-37 dias en vez de 6-14, y asi en adelante).
    """
    fin = SEMANAS * 7
    total = 0
    agenda = [[] for _ in range(fin)]
    for due, interval, easiness, reps, fallado in estado:
        if due < fin:
            agenda[max(0, due)].append((interval, easiness, reps, fallado))

    def responder(dia, interval, easiness, reps, fallado, ok):
        if ok:
            reps += 1
            base = 6 if reps == 1 else round(interval * easiness)
            if saltar and not fallado:
                base = max(base, round(6 * easiness ** reps))
            dias = base + rng.randrange(max(1, round(base * easiness) - base))
            interval = base
        else:
            reps, interval, dias, fallado = 0, 1, 1, True
            easiness = max(1.3, easiness - 0.2)
        if dia + dias < fin:
            agenda[dia + dias].append((interval, easiness, reps, fallado))

    for dia in range(fin):
        total += len(agenda[dia])
        for interval, easiness, reps, fallado in agenda[dia]:
            grupo = "recien" if reps == 0 else ("fallado" if fallado else "limpio")
            responder(dia, interval, easiness, reps, fallado, rng.random() < acierto[grupo])
        for _ in range(int(nuevos_dia) + (rng.random() < nuevos_dia % 1)):
            responder(dia, 6, 2.5, 0, False, rng.random() < p_nuevo)
    return total / fin


def main():
    con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    hist = cargar(con)
    resp = respuestas(hist)
    print(f"Base de datos: {DB}")
    if not resp:
        print("No hay respuestas de Review que medir.")
        return
    ultimo = max(i[-1][0] for i in hist.values())
    print(f"Ultimo intento guardado: {ultimo:%Y-%m-%d}   Respuestas de Review medidas: {len(resp)}")

    limpios = [f for f in resp if not f["fallado"]]
    fallados = [f for f in resp if f["fallado"]]

    print("\n== 1. Acierto segun los dias sin ver el problema ==")
    print("   (entre corchetes, el margen de error; entre parentesis, muy pocos casos)")
    print(f"   {'':<12} {'nunca fallados':>17} {'':<13} {'fallados alguna vez':>21}")
    for t in TRAMOS:
        linea = f"   {nombre(t):<12}"
        for filas, ancho in ((limpios, 17), (fallados, 21)):
            c = en_tramo(filas, t)
            m = "[{:.0f}-{:.0f}]".format(*margen(sum(f["ok"] for f in c), len(c))) if c else ""
            linea += f" {celda(c):>{ancho}} {m:<13}"
        print(linea.rstrip())

    for i, (titulo, filas) in enumerate((("nunca fallados", limpios), ("fallados alguna vez", fallados)), 2):
        print(f"\n== {i}. Lo mismo, por aciertos seguidos que llevaba: {titulo} ==")
        print("   (cada columna compara problemas en el mismo punto del SM-2)")
        print("   " + " " * 12 + "".join(f"{x:>18}" for x in ("1 acierto", "2 aciertos", "3 aciertos", "4 o mas")))
        for t in TRAMOS:
            c = en_tramo(filas, t)
            print(f"   {nombre(t):<12}" + "".join(
                f"{celda([f for f in c if min(f['seguidos'], 4) == n]):>18}" for n in (1, 2, 3, 4)))

    print("\n== 4. Por fuente, nunca fallados ==")
    print(f"   {'fuente':<18} {'6-15 dias':>18} {'15-38 dias':>18} {'38-95 dias':>18}")
    por_src = defaultdict(list)
    for f in limpios:
        por_src[f["src"]].append(f)
    for src, filas in sorted(por_src.items(), key=lambda x: -len(x[1])):
        print(f"   {src:<18}" + "".join(f" {celda(en_tramo(filas, t)):>18}" for t in ((6, 15), (15, 38), (38, 95))))

    # 5. Simulacion
    hoy = ultimo.date()
    ha_fallado = {k: any(r is not None and not ok for _, r, ok in v) for k, v in hist.items()}
    estado = [((date.fromisoformat(due[:10]) - hoy).days, interval, e, reps, ha_fallado[(src, str(pid))])
              for src, pid, due, interval, e, reps in con.execute(
                  """SELECT s.source, s.problem_id, s.due_date, s.interval, s.easiness, s.repetitions
                     FROM sm2_state s
                     JOIN problems p ON p.source = s.source AND p.problem_id = CAST(s.problem_id AS INTEGER)
                     JOIN chapters ch ON ch.id = p.chapter_id
                     WHERE p.hidden = 0 AND ch.mostrar = 1""")   # los mismos que entran en Review
              if (src, str(pid)) in hist]
    primeros = []
    for intentos in hist.values():
        de_run = [(c, ok) for c, r, ok in intentos if r is not None]
        if de_run and (ultimo - de_run[0][0]).days < 28:
            primeros.append(de_run[0][1])
    tras_fallo = []
    for intentos in hist.values():
        de_run = [(r, ok) for _, r, ok in intentos if r is not None]
        tras_fallo += [b[1] for a, b in zip(de_run, de_run[1:]) if not a[1] and b[0] == "review"]

    def media(v):
        return sum(v) / len(v) if v else 0.0

    acierto = {"limpio": media([f["ok"] for f in limpios]), "fallado": media([f["ok"] for f in fallados]),
               "recien": media(tras_fallo)}
    nuevos_dia, p_nuevo = len(primeros) / 28, media(primeros)
    print(f"\n== 5. Simulacion: media de problemas de Review al dia, proximas {SEMANAS} semanas ==")
    print(f"   Con tu ritmo de las ultimas 4 semanas: {nuevos_dia:.0f} problemas nuevos al dia, "
          f"{100 * p_nuevo:.0f}% acertados a la primera.")
    print(f"   Acierto usado: {100 * acierto['limpio']:.0f}% nunca fallados, {100 * acierto['fallado']:.0f}% "
          f"fallados alguna vez, {100 * acierto['recien']:.0f}% justo tras un fallo.")
    for titulo, nuevos in (("con problemas nuevos", nuevos_dia), ("sin ninguno nuevo", 0)):
        a, b = (media([simular(estado, nuevos, p_nuevo, acierto, s, random.Random(v)) for v in range(VUELTAS)])
                for s in (False, True))
        print(f"   {titulo:<21} regla antigua: {a:6.1f}   regla actual (un paso por delante los nunca fallados): {b:6.1f}   "
              f"({100 * (b - a) / a if a else 0:+.0f}%)")


if __name__ == "__main__":
    main()
