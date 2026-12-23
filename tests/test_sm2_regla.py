#!/usr/bin/env python3
"""NF: la regla del SM-2 esta escrita en tres sitios (updateSm2 en la app,
_replay_sm2 en el servidor y replay_sm2 en tools) y los tres tienen que dar lo
mismo, tambien a caballo de SM2_AHEAD_SINCE. Ejecuta el codigo REAL de la app en
Node y lo compara con las dos copias de Python en todas las secuencias de hasta
7 respuestas. Uso: python tests/test_sm2_regla.py"""
import itertools, json, os, re, subprocess, sys
_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(_HERE)
sys.path[:0] = [_HERE, os.path.join(_ROOT, "tools"), os.path.join(_ROOT, "server")]
from page_source import page_source
import sm2_replay
import tsumevault_server as srv

fails = []
def check(name, cond, extra=""):
    print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"  {extra}"))
    if not cond: fails.append(name)

page = page_source(_ROOT).replace("\r\n", "\n")
def grab(start):
    i = page.index("    " + start)
    return page[i:page.index("\n    }\n", i) + 7]
since = re.search(r"const SM2_AHEAD_SINCE = '([^']+)'", page).group(1)
JS = f"const SM2_AHEAD_SINCE = '{since}';\n" + "\n".join(grab(f) for f in (
    "function sm2NextBase(", "function updateSm2(", "function predictNextInterval(")) + r"""
const RealDate = Date; let NOW, RAND, row;
Date = class extends RealDate { constructor(...a) { a.length ? super(...a) : super(NOW); } };
Math.random = () => RAND;
const dbQueryOne = () => row;
const localDateStr = (d = new Date()) => d.toISOString().slice(0, 10);
const dbExec = (sql, p) => { row = { due: p[2], interval: p[3], easiness: p[4], repetitions: p[5] }; };
const out = JSON.parse(require('fs').readFileSync(0, 'utf8')).map(c => {
  row = null; let pred = null, days = null;
  c.results.forEach((r, i) => {
    NOW = c.dates[i]; RAND = c.rand;
    pred = r === 'correct' ? predictNextInterval('s', 1) : null;
    updateSm2('s', 1, r);
    days = Math.round((new RealDate(row.due) - new RealDate(NOW.slice(0, 10))) / 864e5);
  });
  return [row.interval, row.easiness, row.repetitions, days, pred && pred.min, pred && pred.max];
});
console.log(JSON.stringify(out));
"""
VIEJO, NUEVO = "2026-12-01T10:00:00Z", "2027-01-10T10:00:00Z"
cases = [{"results": list(seq), "dates": [VIEJO] * k + [NUEVO] * (n - k), "rand": rnd}
         for n in range(1, 8) for seq in itertools.product(("correct", "wrong"), repeat=n)
         for k in range(n + 1) for rnd in (0.0, 0.5, 0.999)]
env = dict(os.environ, TZ="UTC")
r = subprocess.run(["node", "-e", JS], input=json.dumps(cases), capture_output=True, text=True, env=env)
if r.returncode: sys.exit("FALLO node: " + r.stderr[-1500:])
app = json.loads(r.stdout)
check("anti-vacuo: hay miles de secuencias", len(app) == len(cases) > 4000, len(app))
check("misma fecha de inicio en los tres sitios", since == srv.SM2_AHEAD_SINCE == sm2_replay.SM2_AHEAD_SINCE)

def distintos(fn):
    return [(c, a, p) for c, a in zip(cases, app)
            for p in [fn(c["results"], c["dates"], lambda: c["rand"])]
            if any(abs(x - y) > 1e-9 for x, y in zip(a[:4], p))]
for nombre, fn in (("servidor", srv._replay_sm2), ("tools", sm2_replay.replay_sm2)):
    d = distintos(fn)
    check(f"app = {nombre} en intervalo, facilidad, racha y dias", not d, d[:1])
mal = [(c, a) for c, a in zip(cases, app) if a[4] is not None and not a[4] <= a[3] <= a[5]]
check("la fecha cae siempre dentro de la prevista en pantalla", not mal, mal[:1])

def dias(results, dates):
    return tuple(srv._replay_sm2(results, dates, lambda: x)[3] for x in (0.0, 0.999999))
C, W = "correct", "wrong"
check("nunca fallado: 15-37, 38-94, 95-237", [dias([C] * n, [NUEVO] * n) for n in (1, 2, 3)] == [(15, 37), (38, 94), (95, 237)],
      [dias([C] * n, [NUEVO] * n) for n in (1, 2, 3)])
check("antes de la fecha: 6-14, 15-37, 38-94", [dias([C] * n, [VIEJO] * n) for n in (1, 2, 3)] == [(6, 14), (15, 37), (38, 94)])
check("ya programado: salta al acertarlo despues de la fecha", dias([C, C], [VIEJO, NUEVO]) == (38, 94))
check("fallado alguna vez: intervalos de siempre",
      all(srv._replay_sm2([W] + [C] * n, [NUEVO] * (n + 1), lambda: 0.3) == srv._replay_sm2([W] + [C] * n, [VIEJO] * (n + 1), lambda: 0.3) for n in range(1, 7)))
check("fallar tras ir por delante devuelve a los intervalos de siempre",
      srv._replay_sm2([C, C, W, C], [NUEVO] * 4, lambda: 0.3) == srv._replay_sm2([C, C, W, C], [VIEJO] * 4, lambda: 0.3))
print("\nRESULTADO: " + ("TODO OK" if not fails else f"{len(fails)} FALLOS"))
sys.exit(bool(fails))
