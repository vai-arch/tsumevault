"""Reconstruccion en Python de updateSm2() (version T16 ya corregida) de
tsumevault.html, fiel al codigo real. Usada tanto por el script de reparacion
como por su propia validacion cruzada contra el JS real."""
import math

def js_round(x):
    """Replica Math.round de JS: redondea .5 siempre hacia arriba (no banker's
    rounding como el round() nativo de Python)."""
    return math.floor(x + 0.5)

# NF: un problema nunca fallado (easiness intacta) va un paso por delante, solo
# en respuestas desde esta fecha. Misma regla y fecha que sm2NextBase() en
# tsumevault.html y server/tsumevault_server.py.
SM2_AHEAD_SINCE = "2026-12-25T00:00:00Z"


def sm2_next_base(interval, easiness, repetitions, answered_at):
    base = 6.0 if repetitions == 1 else js_round(interval * easiness)
    if easiness < 2.5 or answered_at < SM2_AHEAD_SINCE:
        return base
    ahead = 6
    for _ in range(repetitions):
        ahead = js_round(ahead * easiness)
    return max(base, ahead)


def replay_sm2(results, dates, rand_source):
    """results: lista de 'correct'/'wrong' en orden cronologico.
    dates: created_at de cada resultado.
    rand_source: funcion sin argumentos que devuelve un float en [0,1),
    llamada una vez por cada resultado 'correct' (nunca por 'wrong').
    Devuelve (interval, easiness, repetitions, days_until_due)."""
    interval = 6.0
    easiness = 2.5
    repetitions = 0
    days_until_due = 6.0
    for result, answered_at in zip(results, dates):
        if result == 'correct':
            repetitions += 1
            next_base = sm2_next_base(interval, easiness, repetitions, answered_at)
            next_next = js_round(next_base * easiness)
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
