#!/usr/bin/env python3
"""Tests de kifumaster/playgo_leer.py (con una API falsa, sin red) y playgo_cruce.py (con un archive.db mínimo).
    python tests/test_playgo.py"""
import importlib, json, os, shutil, sqlite3, sys, tempfile, urllib.parse

N = F = 0
def check(name, cond, extra=""):
    global N, F
    N += 1
    print(("PASS " if cond else "FAIL ") + name + ("" if cond or not extra else "  " + str(extra)[:700]))
    F += 0 if cond else 1

TMP = tempfile.mkdtemp()
DATA = os.path.join(TMP, "data")
os.makedirs(DATA)
os.environ.update(KIFU_DATA=DATA, KIFU_DELAY="0", KIFU_BACKOFF="0,0", PLAYGO_API="https://api.test/v2/pro-games",
                  KIFU_GOGOD_ALIAS=os.path.join(TMP, "alias.txt"), KIFU_DUPS=os.path.join(TMP, "dups.txt"))
open(os.path.join(TMP, "alias.txt"), "w").write("")
open(os.path.join(TMP, "dups.txt"), "w").write("")
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "kifumaster"))
import playgo_leer as pl, playgo_cruce as pc

SIGNED = "https://baduk-ws-backend-prod-assets.s3.amazonaws.com/pro_games/1/{k}.sgf?AWSAccessKeyId=X&Signature=Y&x-amz-security-token=Z"
def P(pid, en, ko=None):
    return {"id": str(pid), "name": en, "name_i18n": {"en": en, "ko": ko or en}}
def G(k, d, b, w, res="B+R", sgf=True):
    return {"game_key": k, "played_on": d, "black": b, "white": w, "result": res, "has_sgf": sgf, "source": "cyberoro",
            "round_i18n": {"en": "Final"}, "sgf_url": SIGNED.format(k=k) if sgf else None}

SHIN, PARK, IYAMA, ICHI = P(1, "Shin Jinseo", "신진서"), P(2, "Park Junghwan"), P(3, "Iyama Yuta"), P(4, "Ichiriki Ryo")
TOURS = {
    "t-new": {"slug": "t-new", "end": "2026-12-10", "start": "2026-12-01", "games_count": 3, "name_i18n": {"en": "2026 Cup"}},
    "t-mid": {"slug": "t-mid", "end": "2025-03-01", "start": "2025-02-01", "games_count": 1, "name_i18n": {"en": "2025 Cup"}},
    "t-empty": {"slug": "t-empty", "end": "2025-02-01", "start": "2025-02-01", "games_count": 0, "name_i18n": {"en": "Empty"}},
    "t-old": {"slug": "t-old", "end": "2024-06-01", "start": "2024-06-01", "games_count": 2, "name_i18n": {"en": "2024 Cup"}},
}
GAMES = {"t-new": [G("a" * 32, "2026-12-01", SHIN, PARK), G("b" * 32, "2026-12-02", IYAMA, ICHI, "W+R"),
                   G("c" * 32, "2026-12-03", P(9, "Nobody Here"), PARK, sgf=False)],
         "t-mid": [G("d" * 32, "2025-02-10", P(5, "신진서x"), PARK)],
         "t-old": [G("e" * 32, "2024-06-01", SHIN, PARK)]}
ORDER = ["t-new", "t-mid", "t-empty", "t-old"]
CALLS = []

def fake_get(url):
    CALLS.append(url)
    u = urllib.parse.urlsplit(url)
    q = dict(urllib.parse.parse_qsl(u.query))
    path = u.path.replace("/v2/pro-games", "")
    if path == "/tournaments":
        page, size = int(q.get("page", 1)), 2                      # páginas de 2 para probar la paginación
        ts = [TOURS[s] for s in ORDER][(page - 1) * size: page * size]
        return 200, json.dumps({"ok": True, "tournaments": ts, "pagination": {"page": page, "total": len(ORDER),
                                "has_more": page * size < len(ORDER)}}).encode()
    if path.startswith("/tournaments/"):
        s = urllib.parse.unquote(path.split("/")[-1])
        if s not in TOURS:
            return 404, b""
        return 200, json.dumps({"ok": True, "tournament": TOURS[s], "games": GAMES.get(s, []),
                                "pagination": {"has_more": False}}).encode()
    return 404, b""

# ── leer ──
r = pl.main(["--desde", "2025-01-01"], getter=fake_get)
saved = {os.path.basename(p) for p in os.listdir(os.path.join(DATA, "playgo", "torneos"))}
check("leer: termina bien", r == 0)
check("leer: la lista para al pasar de --desde (página 2 tiene uno viejo; no pide la 3)",
      sum("/tournaments?" in c for c in CALLS) == 2, CALLS)
check("leer: solo torneos con partidas y desde --desde", saved == {"t-new.json", "t-mid.json"}, saved)
check("leer: nunca pide SGF ni a S3", not any(".sgf" in c or "amazonaws" in c for c in CALLS), CALLS)
txt = open(os.path.join(DATA, "playgo", "torneos", "t-new.json"), encoding="utf-8").read()
check("leer: guarda la ruta del SGF sin la firma", "AWSAccessKeyId" not in txt and "x-amz" not in txt and "Signature" not in txt
      and f"/pro_games/1/{'a' * 32}.sgf" in txt)
n = len(CALLS)
pl.main(["--desde", "2025-01-01"], getter=fake_get)
check("leer otra vez: no vuelve a pedir torneos sin cambios", not any("/tournaments/" in c for c in CALLS[n:]), CALLS[n:])
TOURS["t-new"]["games_count"] = 4
n = len(CALLS)
pl.main(["--desde", "2025-01-01"], getter=fake_get)
check("leer: el que ha cambiado sí se vuelve a pedir", [c for c in CALLS[n:] if "/tournaments/" in c] == ["https://api.test/v2/pro-games/tournaments/t-new"], CALLS[n:])
try:
    pl.Fetcher(lambda m: None, fake_get)("/x.sgf")
    check("leer: un .sgf está prohibido", False)
except SystemExit:
    check("leer: un .sgf está prohibido", True)
state = {"n": 0}
def flaky(url):
    state["n"] += 1
    return (503, b"") if state["n"] < 3 else (200, b'{"ok": true}')
check("leer: 503 → espera y reintenta", pl.Fetcher(lambda m: None, flaky)("/tournaments?page=1") == {"ok": True} and state["n"] == 3)

# ── cruce ──
db = sqlite3.connect(os.path.join(DATA, "archive.db"))
db.executescript("""
CREATE TABLE ar_players (id INTEGER PRIMARY KEY, name TEXT);
CREATE TABLE ar_player_aliases (alias TEXT, player_id INTEGER);
CREATE TABLE ar_tournaments (slug TEXT PRIMARY KEY, name TEXT, seguido INTEGER);
CREATE TABLE ar_editions (id INTEGER PRIMARY KEY, tournament_slug TEXT, slug TEXT);
CREATE TABLE ar_games (id TEXT PRIMARY KEY, date TEXT, black_id INTEGER, white_id INTEGER, result TEXT, visible INTEGER,
  sgf_path TEXT, edition_id INTEGER, kifubara TEXT, fuente TEXT);
INSERT INTO ar_players VALUES (1, 'Shin Jinseo'), (2, 'Park Junghwan'), (3, 'Iyama Yuta'), (4, 'Ichiriki Ryo');
INSERT INTO ar_player_aliases VALUES ('신진서x', 1);
INSERT INTO ar_tournaments VALUES ('cup', 'Some Cup', 1), ('other', 'Other', 0);
INSERT INTO ar_editions VALUES (1, 'cup', '2026'), (2, 'other', '2025');
INSERT INTO ar_games VALUES
 ('g1', '2026-12-01', 1, 2, 'B+R', 1, 'cup/2026/g1.sgf', 1, NULL, 'kifumaster'),     -- tiene SGF; PlayGo también
 ('g2', '2026-12-02', 3, 4, 'W+R', 1, 'cup/2026/g2.sgf', 1, 'uuid2', 'kifubara'),    -- de kifubara, pendiente; PlayGo con SGF
 ('g3', '2025-02-11', 1, 2, 'B+R', 1, 'other/2025/g3.sgf', 2, NULL, 'gte'),          -- sin SGF; PlayGo (±1 día, alias ko) con SGF
 ('g4', '2026-11-01', 1, 4, 'B+R', 1, 'cup/2026/g4.sgf', 1, NULL, 'gte');            -- sin SGF; PlayGo no la tiene
""")
db.commit(); db.close()
os.makedirs(os.path.join(DATA, "lists", "cup", "2026"))
open(os.path.join(DATA, "lists", "cup", "2026", "g1.sgf"), "w").write("(;)")
importlib.reload(pc)
r = pc.main(["--desde", "2025-01-01"])
med = open(os.path.join(DATA, "playgo", "medicion.txt"), encoding="utf-8").read()
cas = open(os.path.join(DATA, "playgo", "casadas.tsv"), encoding="utf-8").read()
check("cruce: termina bien", r == 0)
check("cruce: casa por fecha y pareja (incluida ±1 día con el nombre coreano)", all(x in cas for x in ("g1\t", "g2\t", "g3\t")) and "g4\t" not in cas, cas)
check("cruce: sin SGF 3, PlayGo tiene 2", "1. Sin SGF: 3; PlayGo tiene SGF de 2" in med, med)
check("cruce: de kifubara 1, PlayGo con SGF 1", "2. Con enlace de kifubara: 1; PlayGo tiene SGF de 1" in med, med)
check("cruce: la de un jugador desconocido sale como extra y en desconocidos", "3. En PlayGo y no en el archivo: 1 (0 con SGF)" in med
      and "Nobody Here" in med, med)
check("cruce: la de 2024 no cuenta", "e" * 32 not in cas)
check("cruce: tabla de seguidos", "Some Cup" in med and "(no seguidos, todos juntos)" in med)

shutil.rmtree(TMP)
print(f"\n{N - F}/{N} " + ("TODO OK" if not F else f" {F} FALLOS"))
sys.exit(1 if F else 0)
