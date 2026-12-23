"""counting.py — tableros para entrenar el conteo (docs/WORKPLAN_CONTEO.md).

De una partida terminada saca el tablero final dividido en zonas y cuánto vale cada una. La partida solo sirve si:
  1. KataGo y un detector propio (finales jugados al azar) coinciden en qué piedras están muertas y nada es dudoso;
  2. la suma de las zonas, los prisioneros y el komi da el resultado oficial, exacto (con reglas chinas, el recuento
     por área; entonces el resultado por territorio puede bailar un punto y el tablero no se usa en L5: exact).

El tablero es una cadena de 361 letras (. b w), fila a fila desde arriba: índice = x + 19*y, como WGo y KataGo.
Con '--playouts' lee tableros de la entrada y devuelve de quién acaba siendo cada punto: así el cálculo va en su
propio proceso y no frena al servidor.
"""
import json
import logging
import os
import random
import re
import subprocess
import sys
import threading

log = logging.getLogger("tsumevault")

N, P = 19, 361
SURE = 0.7            # KataGo: por debajo de esto (en media, por grupo o zona) es dudoso. Los finales al azar tienen
                      # mucho más ruido: de ellos solo cuenta de qué lado cae cada grupo
PLAYOUTS = 160        # finales al azar por tablero
PLAYOUTS_TIMEOUT_S = 180
_COLS = "ABCDEFGHJKLMNOPQRST"
NB = [[q for q, ok in ((p - 1, p % N > 0), (p + 1, p % N < N - 1), (p - N, p >= N), (p + N, p < P - N)) if ok] for p in range(P)]
DG = [[q for q, ok in ((p - N - 1, p >= N and p % N > 0), (p - N + 1, p >= N and p % N < N - 1),
                       (p + N - 1, p < P - N and p % N > 0), (p + N + 1, p < P - N and p % N < N - 1)) if ok] for p in range(P)]


class NotUsable(Exception):
    """La partida no vale para el ejercicio (el texto dice por qué)."""


def group(b, p):
    """Piedras del grupo de p y si tiene alguna libertad."""
    c, seen, todo, free = b[p], {p}, [p], False
    while todo:
        for r in NB[todo.pop()]:
            if not b[r]:
                free = True
            elif b[r] == c and r not in seen:
                seen.add(r); todo.append(r)
    return seen, free


def _idx(v):
    return _COLS.index(v[0]) + N * (N - int(v[1:]))


def final_board(pos):
    """Tablero final (1 negra, -1 blanca) y prisioneros [los que hizo negro, los que hizo blanco]."""
    b, caps = [0] * P, [0, 0]
    for v in pos["handicap_stones"]:
        b[_idx(v)] = 1
    for color, v in pos["moves"]:
        if v == "pass":
            continue
        c, p = (1 if color == "B" else -1), _idx(v)
        if b[p]:
            raise NotUsable("jugada sobre una piedra")
        b[p] = c
        for r in NB[p]:
            if b[r] == -c:
                g, free = group(b, r)
                if not free:
                    for s in g:
                        b[s] = 0
                    caps[0 if c == 1 else 1] += len(g)
        if not group(b, p)[1]:
            raise NotUsable("suicidio")
    return b, caps


# ── finales al azar ──
def _own_eye(b, p, c):
    for r in NB[p]:
        if b[r] != c:
            return False
    return sum(b[r] == -c for r in DG[p]) + (len(DG[p]) < 4) < 2


def _play(b, p, c, ko):
    """Juega; devuelve (legal, nuevo punto de ko)."""
    if p == ko:
        return False, ko
    b[p] = c
    cap = []
    for r in NB[p]:
        if b[r] == -c:
            g, free = group(b, r)
            if not free:
                for s in g:
                    b[s] = 0
                cap += g
    if not cap:
        for r in NB[p]:
            if not b[r]:
                return True, -1
        if not group(b, p)[1]:
            b[p] = 0
            return False, ko
        return True, -1
    if len(cap) == 1 and all(b[r] == -c or r == cap[0] for r in NB[p]):
        return True, cap[0]
    return True, -1


def playouts(board, n=PLAYOUTS, seed=1):
    """De quién acaba siendo cada punto, de -1 (blanco) a 1 (negro), en n finales jugados al azar."""
    rng, tot = random.Random(seed), [0] * P
    for k in range(n):
        b, c, ko, passes, t = list(board), (1 if k % 2 else -1), -1, 0, 0
        while passes < 2 and t < 900:
            t += 1
            empty = [p for p in range(P) if not b[p]]
            rng.shuffle(empty)
            for p in empty:
                if _own_eye(b, p, c):
                    continue
                ok, k2 = _play(b, p, c, ko)
                if ok:
                    ko, passes = k2, 0
                    break
            else:
                passes, ko = passes + 1, -1
            c = -c
        for p in range(P):
            tot[p] += b[p] or next((b[r] for r in NB[p] if b[r]), 0)
    return [x / n for x in tot]


def playouts_apart(board):
    """Lo mismo, en otro proceso y con prioridad baja."""
    cmd = [sys.executable, __file__, "--playouts"]
    r = subprocess.run((["nice", "-n", "15"] if sys.platform.startswith("linux") else []) + cmd, input=json.dumps(board),
                       capture_output=True, text=True, timeout=PLAYOUTS_TIMEOUT_S, check=True)
    return json.loads(r.stdout)


# ── zonas ──
def dead_stones(b, own, sure=SURE):
    """Piedras muertas según 'own' (+1 negro). NotUsable si algún grupo no está claro."""
    dead, seen = set(), set()
    for p in range(P):
        if b[p] and p not in seen:
            g, _ = group(b, p)
            seen |= g
            m = b[p] * sum(own[s] for s in g) / len(g)
            if abs(m) <= sure:
                raise NotUsable("grupo dudoso")
            if m < 0:
                dead |= g
    return dead


def zones(b, dead):
    """Zonas de un solo color: [{c, v, p: puntos, d: piedras muertas}]. v = vacíos + 2 por piedra muerta."""
    clean, out, seen = [0 if p in dead else b[p] for p in range(P)], [], set()
    for p in range(P):
        if clean[p] or p in seen:
            continue
        area, todo, edge = {p}, [p], set()
        while todo:
            for r in NB[todo.pop()]:
                if clean[r]:
                    edge.add(clean[r])
                elif r not in area:
                    area.add(r); todo.append(r)
        seen |= area
        if len(edge) != 1:
            continue
        c = edge.pop()
        d = sorted(s for s in area if s in dead)
        if any(b[s] == c for s in d):
            raise NotUsable("piedra muerta en zona propia")
        out.append({"c": c, "v": len(area) + len(d), "p": sorted(area), "d": d})
    return out


def territory_score(zs, caps, komi):
    return sum(z["c"] * z["v"] for z in zs) + caps[0] - caps[1] - komi


def area_score(b, dead, zs, komi):
    return sum(b[p] for p in range(P) if p not in dead) + sum(z["c"] * len(z["p"]) for z in zs) - komi


def official(result):
    """'B+12.5' → 12.5; 'W+3' → -3.0; None si no acabó contando."""
    m = re.match(r"^\s*([BW])\+(\d+(?:\.\d+)?)\s*$", (result or "").upper())
    return None if not m else (1 if m.group(1) == "B" else -1) * float(m.group(2))


def build(pos, result, komi, ownership, second):
    """El ejercicio de una partida. ownership: lo que dice KataGo (+1 blanco) del tablero final; second: función
    tablero → lo que dicen los finales al azar (solo se llama si lo demás cuadra). NotUsable si no sirve."""
    real = official(result)
    if real is None:
        raise NotUsable("sin resultado por puntos")
    b, caps = final_board(pos)
    own = [-x for x in ownership]
    dead = dead_stones(b, own)
    zs = zones(b, dead)
    if not zs:
        raise NotUsable("sin zonas")
    if any(abs(sum(own[p] for p in z["p"]) / len(z["p"])) < SURE for z in zs):
        raise NotUsable("zona dudosa")
    by_territory = abs(territory_score(zs, caps, komi) - real) < 0.01
    # cada partida, con sus reglas: aceptar cualquiera de los dos recuentos dejaba pasar partidas mal contadas
    if not (abs(area_score(b, dead, zs, komi) - real) < 0.01 if pos["rules"] == "chinese" else by_territory):
        raise NotUsable("la suma no da el resultado")
    if dead_stones(b, second(b), 0) != dead:
        raise NotUsable("los dos detectores no coinciden")
    return {"board": "".join(".bw"[c] for c in b), "zones": zs, "caps": caps, "komi": komi, "exact": by_territory}


# ── preparación en segundo plano ──
RESERVE = 60          # tableros sin usar: por debajo, se buscan en el archivo
PAUSE_S = float(os.environ.get("TSUMEVAULT_COUNT_PAUSE") or 5)      # entre partida y partida
IDLE_S = float(os.environ.get("TSUMEVAULT_COUNT_IDLE") or 600)      # cuando no hay nada que hacer
ZI = {2.75, 3.25, 3.75}   # komi contado en piedras (recuento chino antiguo): komi y resultado van a la mitad


def sgf_root(nodes):
    """(resultado, komi) de la raíz; con komi en piedras, los dos por 2. komi None si no viene."""
    root = nodes[0]
    res = root.get("RE", [""])[0]
    try:
        komi = float(root.get("KM", [""])[0])
    except ValueError:
        return res, None
    if komi in ZI:
        v = official(res)
        return ("" if v is None else f"{'B' if v > 0 else 'W'}+{abs(v) * 2:g}"), komi * 2
    return res, komi


# ── valorar a mitad de partida (L6 y L7) ──
STAGES = {150: (150, 220), 100: (100, 149)}   # etapa → jugadas entre las que se elige el momento
JUDGE_RESERVE = 40    # posiciones sin usar de cada etapa: por debajo, se buscan en el archivo
JUDGE_TRIES = 4       # momentos que se prueban en cada partida
CALM = {150: 6.0, 100: 8.0}   # cuánto puede cambiar la ventaja alrededor del momento para que sea tranquilo
AGREE = 5.0           # diferencia máxima entre la evaluación instantánea y la búsqueda
LEAD_MAX = 50.0       # partidas decididas por más: no enseñan nada
OFFSETS = (-4, -2, 0, 2, 4)   # de dos en dos: juega siempre el mismo


def pack_map(own):
    """361 valores de -1 a 1 → 361 letras, de 'a' (-9) a 's' (9)."""
    return "".join(chr(97 + 9 + max(-9, min(9, round(v * 9)))) for v in own)


class JudgeMaker:
    """Posiciones a mitad de partida para valorar quién va ganando. Vale cualquier partida, también por abandono.

    next_game(etapa, archivo) → {id, source, sgf[, komi, side]} o None · unused(etapa) · root(sgf) → komi o None
    position(sgf, komi) → posición · look(pos, n) → (ventaja de blancas, mapa) · search(pos, n) → ventaja de blancas"""

    def __init__(self, next_game, unused, nodes, position, look, search, save, rng=random):
        self.next_game, self.unused, self.nodes, self.position = next_game, unused, nodes, position
        self.look, self.search, self.save, self.rng = look, search, save, rng

    def find(self, pos, stage):
        """El momento tranquilo de una partida: (n, ventaja de negras, mapa +1 negro)."""
        lo, hi = STAGES[stage]
        hi = min(hi, len(pos["moves"]) - 10)
        if hi < lo:
            raise NotUsable("partida corta")
        for n in self.rng.sample(range(lo, hi + 1), min(JUDGE_TRIES, hi - lo + 1)):
            seen = []
            for o in OFFSETS:
                seen.append(self.look(pos, n + o))
                leads = [x[0] for x in seen]
                if max(leads) - min(leads) > CALM[stage] or abs(leads[0]) > LEAD_MAX:
                    break
            else:
                lead = self.search(pos, n)
                if abs(lead - leads[2]) <= AGREE and abs(lead) <= LEAD_MAX:
                    return n, -lead, [-v for v in seen[2][1]]
        raise NotUsable("sin un momento tranquilo e igualado")

    def step(self):
        return any([self._one(s) for s in STAGES])

    def _one(self, stage):
        g = self.next_game(stage, False) or (self.next_game(stage, True) if self.unused(stage) < JUDGE_RESERVE else None)
        if not g:
            return False
        try:
            try:
                komi = sgf_root(self.nodes(g["sgf"]))[1] if g.get("komi") is None else g["komi"]
                if komi is None:
                    raise NotUsable("sin komi")
                pos = self.position(g["sgf"], komi)
                n, lead, own = self.find(pos, stage)
                b, caps = final_board(dict(pos, moves=pos["moves"][:n]))
            except (ValueError, IndexError) as e:
                raise NotUsable(str(e) or "SGF ilegible") from None
            last = pos["moves"][n - 1][1]
            data = {"board": "".join(".bw"[c] for c in b), "caps": caps, "komi": komi, "n": n, "lead": round(lead, 1), "own": pack_map(own),
                    "last": None if last == "pass" else _idx(last), "play": pos["moves"][n][0], "side": g.get("side")}
        except NotUsable as e:
            self.save(g["id"], stage, g["source"], str(e), None)
        else:
            self.save(g["id"], stage, g["source"], "ok", data)
        return True


class Maker:
    """Un hilo que convierte partidas en tableros, de una en una: primero todas las mías y, si quedan pocos sin
    usar, partidas al azar del archivo. Cada partida mirada queda guardada (valga o no) y no se repite.

    next_mine() / next_archive() → {id, source, sgf[, result, komi]} o None · unused() → nº de tableros sin usar
    own(sgf, komi) → (posición, ownership de KataGo) · save(id, source, estado, datos o None)"""

    def __init__(self, next_mine, next_archive, unused, nodes, own, save, second=playouts_apart):
        self.next_mine, self.next_archive, self.unused = next_mine, next_archive, unused
        self.nodes, self.own, self.save, self.second = nodes, own, save, second
        self.wake = threading.Event()

    def step(self):
        """Mira una partida. False si no hay ninguna que mirar."""
        g = self.next_mine() or (self.next_archive() if self.unused() < RESERVE else None)
        if not g:
            return False
        try:
            try:
                res, komi = sgf_root(self.nodes(g["sgf"]))
            except (ValueError, IndexError):
                raise NotUsable("SGF ilegible") from None
            res = g.get("result") or res
            komi = komi if g.get("komi") is None else g["komi"]
            if official(res) is None:   # antes de molestar al motor
                raise NotUsable("sin resultado por puntos")
            if komi is None:
                raise NotUsable("sin komi")
            try:
                pos, own = self.own(g["sgf"], komi)
            except ValueError as e:
                raise NotUsable(str(e)) from None
            try:
                data = build(pos, res, komi, own, self.second)
            except subprocess.TimeoutExpired:
                raise NotUsable("finales al azar: tarda demasiado") from None
        except NotUsable as e:
            self.save(g["id"], g["source"], str(e), None)
        else:
            self.save(g["id"], g["source"], "ok", data)
        return True

    def loop(self, *others):
        """others: más pasos (JudgeMaker.step) que se turnan con este, para que ninguno espere a que acabe el otro."""
        while True:
            try:
                wait = PAUSE_S if any([step() for step in (self.step, *others)]) else IDLE_S
            except Exception:  # noqa: BLE001 — motor ocupado o caído: se reintenta la misma partida más tarde
                log.exception("[conteo] preparar tableros")
                wait = IDLE_S
            self.wake.wait(wait)
            self.wake.clear()


if __name__ == "__main__" and sys.argv[1:] == ["--playouts"]:
    print(json.dumps(playouts(json.load(sys.stdin))))
