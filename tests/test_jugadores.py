#!/usr/bin/env python3
"""Tests de las fichas de jugadores: kifumaster/jugadores.py (leer goratings, enlazar con Wikidata, tablas) y
jugadores_bajar.py (qué toca bajar, sin red: se sustituye get).   python tests/test_jugadores.py"""
import json, os, sqlite3, sys, tempfile

N = F = 0
def check(name, cond, extra=""):
    global N, F
    N += 1
    print(("PASS " if cond else "FAIL ") + name + ("" if cond or not extra else "  " + str(extra)[:900]))
    F += 0 if cond else 1

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TMP = tempfile.mkdtemp()
DATA = os.path.join(TMP, "data")
os.makedirs(os.path.join(DATA, "goratings")); os.makedirs(os.path.join(DATA, "wikidata")); os.makedirs(os.path.join(DATA, "wikipedia"))
IDS = os.path.join(TMP, "ids.txt")
os.environ.update(KIFU_DATA=DATA, KIFU_JUGADORES_IDS=IDS, JUGADORES_PAUSA="0")
sys.path.insert(0, os.path.join(ROOT, "kifumaster"))
import jugadores, jugadores_bajar as jb

# ── goratings: la tabla, como la da la página (orden Rank | Name | ♂♀ | Flag | Elo) ──
def fila(rank, gid, name, sex, cc, elo):
    return (f'<tr><td>{rank}</td><td><a href="players/{gid}.html">{name}</a></td><td>{sex}</td>'
            f'<td><img src="../flags/{cc}.svg" alt="{cc}" width="24"></td><td>{elo}</td></tr>\n')

LISTA1 = ("<html><body><h1>Go Ratings</h1><table><tr><th>Rank</th><th>Name</th><th>♂♀</th><th>Flag</th><th>Elo</th></tr>\n"
          + fila(1, "1313", "Shin Jinseo", "♂", "kr", 3912) + fila(2, "1195", "Iyama Yuta", "♂", "jp", 3600)
          + fila(3, "2001", "Wang Lei", "♂", "cn", 3300) + fila(4, "cwa_CWA000704", "Choi Jeong", "♀", "kr", 3400)
          + fila(5, "9999", "Nadie Conocido", "♂", "cn", 3000)
          + "</table><table><tr><td>Statistics</td><td>2026</td></tr></table></body></html>")
filas = jugadores.parse_goratings(LISTA1)
check("goratings: lee las filas con id, nombre, bandera, sexo y Elo", len(filas) == 5 and filas[0] == {
    "rank": 1, "id": "1313", "name": "Shin Jinseo", "sex": "M", "cc": "kr", "elo": 3912}, filas[:2])
check("goratings: ids raros (cwa_…) y mujeres", filas[3]["id"] == "cwa_CWA000704" and filas[3]["sex"] == "F")
check("goratings: una página sin la tabla no da filas", jugadores.parse_goratings("<html><p>Error</p></html>") == [])

# ── claves de nombre ──
check("clave latina: orden y guiones dan igual", jugadores.clave_latina("Shin Jin-seo") == jugadores.clave_latina("Jinseo Shin")
      == jugadores.clave_latina("Shin Jinseo"))
check("clave latina: acentos y paréntesis fuera", jugadores.clave_latina("Iyama Yūta (Kisei)") == jugadores.clave_latina("Yuta Iyama"))
check("clave nativa: sin espacios", jugadores.clave_nativa("井山 裕太") == "井山裕太")

# ── un archivo pequeño ──
DB = os.path.join(DATA, "archive.db")
con = sqlite3.connect(DB)
con.executescript("""
CREATE TABLE ar_players (id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE, nationality TEXT);
CREATE TABLE ar_player_aliases (alias TEXT NOT NULL, player_id INTEGER NOT NULL, script TEXT, PRIMARY KEY (alias, player_id));
CREATE TABLE ar_games (id TEXT PRIMARY KEY, black_id INTEGER, white_id INTEGER, visible INTEGER NOT NULL DEFAULT 1);
INSERT INTO ar_players VALUES (1, 'Shin Jinseo', 'KR'), (2, 'Iyama Yuta', 'JP'), (3, 'Wang Lei', 'CN'), (4, 'Wang Lei (2)', 'CN'),
  (5, 'Choi Jeong', 'KR'), (6, 'Ke Jie', 'CN'), (7, 'Sin Partidas', 'JP');
INSERT INTO ar_player_aliases VALUES ('Shin Jinseo','1','canonical'),('신진서',1,'korean'),('申眞諝',1,''),
  ('Iyama Yuta',2,'canonical'),('井山 裕太',2,'japanese'),('Wang Lei',3,'canonical'),('Wang Lei',4,'latin'),('王磊',3,'chinese'),
  ('Choi Jeong',5,'canonical'),('최정',5,'korean'),('Ke Jie',6,'canonical'),('柯洁',6,'chinese'),('Sin Partidas',7,'canonical');
""")
gid = 0
for a, b, n in ((1, 2, 12), (3, 6, 12), (4, 5, 3), (6, 1, 3)):
    for _ in range(n):
        gid += 1
        con.execute("INSERT INTO ar_games VALUES (?,?,?,1)", (f"g{gid}", a, b))
con.commit()

WD = [{"q": "Q1", "en": "Shin Jin-seo", "alts": ["Jinseo Shin"], "natives": ["신진서", "申真諝"], "birth": "2000-03-17", "death": None,
       "birthplace": "Busan", "citizenship": "South Korea", "sex": "M", "wiki": "Shin Jin-seo", "goratings": "1313"},
      {"q": "Q2", "en": "Yuta Iyama", "alts": [], "natives": ["井山裕太"], "birth": "1989-05-24", "death": None, "birthplace": "Higashiōsaka",
       "citizenship": "Japan", "sex": "M", "wiki": "Iyama Yuta", "goratings": None},
      {"q": "Q3", "en": "Wang Lei", "alts": [], "natives": [], "birth": "1977-01-01", "death": None, "birthplace": None,
       "citizenship": "People's Republic of China", "sex": "M", "wiki": None, "goratings": None},
      {"q": "Q6", "en": "Ke Jie", "alts": [], "natives": ["柯洁"], "birth": "1997-08-02", "death": None, "birthplace": "Lishui",
       "citizenship": "People's Republic of China", "sex": "M", "wiki": "Ke Jie", "goratings": None},
      {"q": "Q66", "en": "Ke Jie", "alts": [], "natives": [], "birth": None, "death": None, "birthplace": None,
       "citizenship": None, "sex": None, "wiki": None, "goratings": None}]
json.dump({"fecha": "2026-12-14", "jugadores": WD}, open(os.path.join(DATA, "wikidata", "jugadores_2026-12-14.json"), "w"))
open(os.path.join(DATA, "goratings", "lista_2026-12-14.html"), "w").write(LISTA1.replace(">3912<", ">3890<"))
open(os.path.join(DATA, "goratings", "lista_2026-12-21.html"), "w").write(LISTA1)
json.dump({"q": "Q1", "title": "Shin Jin-seo", "title_wikidata": "Shin Jin-seo", "extract": "Shin Jin-seo is a South Korean professional Go player.",
           "url": "https://en.wikipedia.org/wiki/Shin_Jin-seo", "fetched": "2026-12-15"}, open(os.path.join(DATA, "wikipedia", "Q1.json"), "w"))
open(IDS, "w").write("Iyama Yuta = goratings:1195\nNo Existe = Q9\n")

avisos = []
res = jugadores.aplicar(con, DATA, avisos.append)
info = {r[0]: r for r in con.execute("SELECT player_id, wikidata, goratings, rank, elo, rating_date, bio, birth, manual FROM ar_player_info")}
check("Shin Jinseo: Wikidata por el nombre nativo, goratings y biografía", info.get(1) and info[1][1:7] == (
    "Q1", "1313", 1, 3912, "2026-12-21", "Shin Jin-seo is a South Korean professional Go player.") and info[1][7] == "2000-03-17", info.get(1))
check("Iyama Yuta: «Yuta Iyama» en Wikidata (orden occidental) y goratings a mano", info.get(2) and info[2][1:3] == ("Q2", "1195") and info[2][8] == 1, info.get(2))
check("Wang Lei: dos jugadores nuestros con ese nombre → Wikidata no se enlaza por el latino solo, pero sí por 王磊? (no lo tiene) → pendiente",
      3 not in info or info[3][1] is None, info.get(3))
pend = {(r[0], r[1], r[3]) for r in con.execute("SELECT fuente, nombre, ref, motivo FROM ar_player_pending")}
check("Wang Lei (goratings): ambiguo, pero la bandera no desempata (los dos son CN) → pendiente", ("goratings", "Wang Lei", "ambiguo") in pend, pend)
check("Ke Jie: dos fichas de Wikidata para él → no se enlaza, queda como repetido", 6 not in info and ("wikidata", "Ke Jie", "repetido") in pend, pend)
check("Choi Jeong: solo goratings (no está en Wikidata)", info.get(5) and info[5][1] is None and info[5][2] == "cwa_CWA000704")
check("goratings sin jugador nuestro: pendiente", ("goratings", "Nadie Conocido", "sin_jugador") in pend)
check("ids: un nombre que no existe se avisa", ("ids", "No Existe", "no_existe") in pend)
hist = con.execute("SELECT date, elo FROM ar_player_ratings WHERE player_id = 1 ORDER BY date").fetchall()
check("historia: un Elo por lista guardada", hist == [("2026-12-14", 3890), ("2026-12-21", 3912)], hist)
check("resumen", res["con_wikidata"] == 2 and res["con_goratings"] == 3 and res["ultima_lista"] == "2026-12-21", res)
res2 = jugadores.aplicar(con, DATA, avisos.append)
check("se puede rehacer (borra y vuelve a llenar)", con.execute("SELECT COUNT(*) FROM ar_player_info").fetchone()[0] == len(info))

# ── enlaces de la página de jugador de goratings ──
PAG = ('<html><a href="../index.html">Ratings</a><a href="https://www.goratings.org/en/players/1313.html">x</a>'
       '<a href="https://www.baduk.or.kr/record/player_view.asp?pkey=10000735&amp;x=1">Korea Baduk Association</a>'
       "<a href='http://www.nihonkiin.or.jp/player/htm/ki000001.htm'>Nihon Ki-in</a>"
       '<a href="https://www.baduk.or.kr/record/player_view.asp?pkey=10000735&amp;x=1">otra vez</a>'
       '<a href="https://www.go4go.net/">go4go</a><a href="https://play.google.com/store/apps/x">app</a><a href="mailto:a@b">m</a></html>')
check("enlaces: solo los de baduk.or.kr, sin repetir, con &amp; bien",
      jugadores.enlaces_externos(PAG) == ["https://www.baduk.or.kr/record/player_view.asp?pkey=10000735&x=1"],
      jugadores.enlaces_externos(PAG))
open(os.path.join(DATA, "goratings", "enlaces.tsv"), "w").write(
    'id\tfecha\tenlaces\n1313\t2026-12-20\t["https://www.baduk.or.kr/record/player_view.asp?pkey=10000735"]\n')
jugadores.aplicar(con, DATA, avisos.append)
lk = con.execute("SELECT links FROM ar_player_info WHERE player_id = 1").fetchone()[0]
check("enlaces: van a la ficha del jugador", json.loads(lk) == ["https://www.baduk.or.kr/record/player_view.asp?pkey=10000735"], lk)

# ── dirección de la foto en la ficha de baduk.or.kr ──
FICHA = "https://www.baduk.or.kr/record/player_view.asp?pkey=10000735"
IMG = '<img src="/FileUpDown/player/{}">'
def ficha(propia, rivales=("AnSungJ.jpg",)):
    return ('<html><li>기사정보</li><li>최근대국</li><img src="/FileUpDown/homepage/banner/x.png"><h3>기사정보 상세</h3>' + propia
            + "<p>신진서 9단</p><h4>최근뉴스</h4><h4>최근대국</h4>" + "".join(IMG.format(r) for r in rivales) + "</html>")
BASE = "https://www.baduk.or.kr/FileUpDown/player/"
check("foto: la suya, con la dirección completa", jugadores.url_foto(ficha(IMG.format("SinJinS.jpg")), FICHA) == BASE + "SinJinS.jpg")
check("foto: espacios y coreano, codificados", jugadores.url_foto(ficha(IMG.format("신 a.jpg")), FICHA) == BASE + "%EC%8B%A0%20a.jpg")
check("foto: sin la suya no coge la de un rival", jugadores.url_foto(ficha(""), FICHA) is None)
check("foto: la carpeta sola es que no tiene", jugadores.url_foto(ficha(IMG.format("")), FICHA) is None)
check("foto: una ficha sin ninguna foto", jugadores.url_foto(ficha("", ()), FICHA) is None)
try:
    jugadores.url_foto("<html>점검중</html>", FICHA); ok = False
except ValueError:
    ok = True
check("foto: una página que no es una ficha da error", ok)
_get, pedidas_f, resp = jb.get, [], {FICHA: "<html>점검중</html>".encode()}
def get_foto(url, *a, **k):
    pedidas_f.append(url)
    return resp[url]
jb.get = get_foto
nada = lambda *a: None
check("fotos_url: lo que no se entiende no se apunta", jb.bajar_fotos_url(DATA, "2026-12-21", log=nada) == 0 and jugadores.leer_fotos_url(DATA) == {})
resp[FICHA] = ficha(IMG.format("SinJinS.jpg")).encode("cp949")
check("fotos_url: al día siguiente se repite (y lee cp949)", jb.bajar_fotos_url(DATA, "2026-12-22", log=nada) == 1
      and jugadores.leer_fotos_url(DATA) == {FICHA: ("2026-12-22", BASE + "SinJinS.jpg")}, jugadores.leer_fotos_url(DATA))
check("fotos_url: ya apuntada no se pide; al año, sí", jb.bajar_fotos_url(DATA, "2026-12-23", log=nada) == 0 and len(pedidas_f) == 2
      and jb.bajar_fotos_url(DATA, "2027-12-23", log=nada) == 1)
check("fotos_url: solo se piden fichas, nunca la foto", set(pedidas_f) == {FICHA}, pedidas_f)
# una ficha rota en la web (HTTP 500) no para a las de detrás; un 429 sí. Con el get de verdad y un urlopen falso
import io, urllib.error
D2 = os.path.join(TMP, "rota"); os.makedirs(os.path.join(D2, "goratings"))
ROTA, BUENA = FICHA.replace("10000735", "1"), FICHA
_le, _uo, _pausa = jugadores.leer_enlaces, jb.urllib.request.urlopen, jb.PAUSA
jugadores.leer_enlaces = lambda d: {1: ("2026-12-23", [ROTA]), 2: ("2026-12-23", [BUENA])}
jb.get, jb.PAUSA = _get, 0
class Resp(io.BytesIO):
    headers = {}
def web(codigo):
    def abrir(req, timeout=None):
        if req.full_url == ROTA:
            raise urllib.error.HTTPError(ROTA, codigo, "x", {}, io.BytesIO(b"<html>"))
        return Resp(ficha(IMG.format("SinJinS.jpg")).encode())
    return abrir
jb.urllib.request.urlopen = web(429)
try:
    jb.bajar_fotos_url(D2, "2026-12-23", log=nada); paro = False
except jb.Parar:
    paro = True
check("fotos_url: con un 429 se para", paro and jugadores.leer_fotos_url(D2) == {})
jb.urllib.request.urlopen = web(500)
check("fotos_url: una ficha rota (500) se salta, sin apuntarla, y se leen las demás", jb.bajar_fotos_url(D2, "2026-12-23", log=nada) == 1
      and set(jugadores.leer_fotos_url(D2)) == {BUENA}, jugadores.leer_fotos_url(D2))
jugadores.leer_enlaces, jb.urllib.request.urlopen, jb.PAUSA = _le, _uo, _pausa
jb.get = _get
jugadores.aplicar(con, DATA, avisos.append)
fu = dict(con.execute("SELECT player_id, photo_url FROM ar_player_info"))
check("fotos_url: va a la base de datos; sin enlace, vacío", fu[1] == BASE + "SinJinS.jpg" and fu[2] is None, fu)

# ── claves de las fotos: fijas para siempre ──
check("clave de foto: sencilla", jugadores.clave_foto("Fujisawa Shūko") == "fujisawa-shuko" and jugadores.clave_foto("Wang Lei (2)") == "wang-lei-2"
      and jugadores.clave_foto("井山裕太") == "jugador")
import shutil
con.commit()
KDB, VIEJA, VIEJA2 = (os.path.join(TMP, x) for x in ("claves.db", "vieja.db", "vieja2.db"))
shutil.copy(DB, KDB)
kc = sqlite3.connect(KDB)
n = jugadores.claves_foto(kc, None, "2026-12-21"); kc.commit()
k1 = dict(kc.execute("SELECT player_id, key FROM ar_photo_keys"))
check("claves: una por jugador, sin repetir", n == 7 and k1[1] == "shin-jinseo" and k1[3] == "wang-lei" and k1[4] == "wang-lei-2"
      and len(set(k1.values())) == 7, k1)
kc.close(); shutil.copy(KDB, VIEJA); kc = sqlite3.connect(KDB)
# reconstrucción: los ids cambian, Shin Jinseo pasa a llamarse «Shin Jin-seo» (con el nombre viejo como alias), «Sin Partidas»
# desaparece y aparece un jugador nuevo
kc.executescript("""DELETE FROM ar_players; DELETE FROM ar_player_aliases;
INSERT INTO ar_players VALUES (11, 'Wang Lei (2)', 'CN'), (12, 'Wang Lei', 'CN'), (13, 'Shin Jin-seo', 'KR'), (14, 'Iyama Yuta', 'JP'), (15, 'Nuevo Jugador', 'CN');
INSERT INTO ar_player_aliases VALUES ('Shin Jinseo', 13, 'latin');""")
n = jugadores.claves_foto(kc, VIEJA, "2026-12-28"); kc.commit()
k2 = {r[0]: r[1:] for r in kc.execute("SELECT key, player_id, name, since FROM ar_photo_keys")}
check("claves: se conservan aunque cambien los ids", k2["wang-lei"][0] == 12 and k2["wang-lei-2"][0] == 11 and k2["iyama-yuta"][0] == 14)
check("claves: renombrado (el nombre viejo es ahora un alias) → hereda la suya", k2["shin-jinseo"][0] == 13 and "shin-jin-seo" not in k2, k2)
check("claves: la de quien ya no está se guarda sin jugador (nadie más la usa)", k2["sin-partidas"][0] is None and k2["sin-partidas"][1] == "Sin Partidas")
check("claves: el nuevo recibe la suya con fecha", n == 1 and k2["nuevo-jugador"] == (15, "Nuevo Jugador", "2026-12-28"), (n, k2.get("nuevo-jugador")))
kc.close(); shutil.copy(KDB, VIEJA2); kc = sqlite3.connect(KDB)
kc.executescript("INSERT INTO ar_players VALUES (16, 'Sin Partidas', 'JP');")
n = jugadores.claves_foto(kc, VIEJA2, "2027-01-04")
check("claves: si vuelve, recupera la suya", n == 0 and kc.execute("SELECT player_id FROM ar_photo_keys WHERE key = 'sin-partidas'").fetchone()[0] == 16)
kc.close()

# fotos_faltan.csv, como lo hace diario.bat (sin ssh: se sustituye)
import csv, diario, kifu_upload
c = sqlite3.connect(DB)
jugadores.claves_foto(c, None, "2026-12-21")
c.execute("UPDATE ar_player_info SET photo_url = ? WHERE player_id = 5", (BASE + "ChoiJ.png",)); c.commit(); c.close()
_ssh, _data, diario.DATA = kifu_upload.ssh, diario.DATA, DATA
def faltan(ls):
    kifu_upload.ssh = lambda cmd, **k: ls
    cod = diario.fotos_faltan(lambda *a: None)
    with open(os.path.join(DATA, "fotos_faltan.csv"), encoding="utf-8-sig", newline="") as f:
        return cod, list(csv.reader(f, delimiter=";"))
cod, filas_f = faltan("")
check("fotos_faltan: nombre y dirección, por ranking, con la extensión de la foto; sin foto en la web no sale", cod == 0 and filas_f[1:] == [
    ["shin-jinseo.jpg", BASE + "SinJinS.jpg", "Shin Jinseo", "1", FICHA], ["choi-jeong.png", BASE + "ChoiJ.png", "Choi Jeong", "4", ""]], filas_f)
check("fotos_faltan: la que ya está en el servidor no sale", [r[0] for r in faltan("shin-jinseo.JPG\nnotas.txt\n")[1][1:]] == ["choi-jeong.png"])
# subir_fotos: de data/fotos a un «servidor» que es otra carpeta (las órdenes de shell se ejecutan de verdad)
import subprocess
REM, PCF = os.path.join(TMP, "remoto"), os.path.join(DATA, "fotos")
os.makedirs(os.path.join(REM, "fotos")); os.makedirs(PCF)
_scp, _rem = kifu_upload.scp, kifu_upload.REMOTE
kifu_upload.REMOTE = REM
kifu_upload.ssh = lambda cmd, **k: subprocess.run(["sh", "-c", cmd], check=True, capture_output=True, text=True).stdout
kifu_upload.scp = lambda fs, dest, **k: [shutil.copy(f, dest) for f in fs]
def pon(d, f, t="nueva"):
    with open(os.path.join(d, f), "w") as h:
        h.write(t)
pon(os.path.join(REM, "fotos"), "iyama-yuta.jpg", "la de antes")
for f in ("shin-jinseo.jpg", "iyama-yuta.png", "SinJinS.jpg", "ke-jie.gif", "Thumbs.db"):
    pon(PCF, f)
pon(PCF, "choi-jeong.jpg", "x" * (jugadores.FOTO_MAX + 1)); pon(PCF, "ke-jie.jpg", "")
ls = []
cod = diario.subir_fotos(ls.append)
check("subir_fotos: sube solo la que falta y vale; no toca la que ya estaba", cod == 0 and sorted(os.listdir(os.path.join(REM, "fotos"))) == [
    "iyama-yuta.jpg", "shin-jinseo.jpg"] and open(os.path.join(REM, "fotos", "iyama-yuta.jpg")).read() == "la de antes"
    and os.listdir(REM) == ["fotos"], (os.listdir(REM), os.listdir(os.path.join(REM, "fotos"))))
check("subir_fotos: avisa de nombre desconocido, extensión, tamaño y vacía", sum("no se sube" in x for x in ls) == 4
      and all(any(f in x for x in ls) for f in ("SinJinS.jpg", "ke-jie.gif", "choi-jeong.jpg", "ke-jie.jpg")), ls)
ls.clear(); diario.subir_fotos(ls.append)
check("subir_fotos: la segunda vez no sube nada", "0 subidas" in ls[-1], ls)
kifu_upload.scp, kifu_upload.REMOTE = _scp, _rem
kifu_upload.ssh, diario.DATA = _ssh, _data

# has_photo: si la foto está en la carpeta
FD = os.path.join(TMP, "fotos"); os.makedirs(os.path.join(FD, "nuevo-jugador.jpg"))      # una carpeta no es una foto
for f in ("shin-jin-seo.jpg", "shin-jinseo.JPG", "wang-lei-2.webp", "iyama-yuta.txt"):
    open(os.path.join(FD, f), "w").close()
def con_foto(d):
    c = sqlite3.connect(KDB)
    jugadores.claves_foto(c, VIEJA2, "2027-01-05", fotos_dir=d)
    r = {k for (k,) in c.execute("SELECT key FROM ar_photo_keys WHERE has_photo = 1")}
    c.close()
    return r
check("has_photo: solo las que están, con su nombre exacto y extensión válida", con_foto(FD) == {"shin-jinseo", "wang-lei-2"}, con_foto(FD))
os.remove(os.path.join(FD, "wang-lei-2.webp"))
check("has_photo: si se borra la foto, vuelve a 0", con_foto(FD) == {"shin-jinseo"})
check("has_photo: sin carpeta, ninguna (y no falla)", con_foto(None) == set() and con_foto(os.path.join(TMP, "no")) == set())

# ── jugadores_bajar, sin red ──
pedidas = []
def falso_get(url, accept="text/html", data=None, timeout=90):
    pedidas.append(url)
    if url == jb.GORATINGS:
        return LISTA1.encode()
    if url.startswith(jb.WIKI_API):
        return json.dumps({"title": "Ke Jie", "extract": "Ke Jie is a Chinese professional Go player.", "description": "Go player",
                           "thumbnail": {"source": "x.jpg"}, "content_urls": {"desktop": {"page": "https://en.wikipedia.org/wiki/Ke_Jie"}}}).encode()
    raise AssertionError(url)
jb.get = falso_get
log = []
check("goratings: con una lista de hace 0 días no toca", jb.bajar_goratings(DATA, "2026-12-21", log=log.append) == 0 and not pedidas)
check("goratings: a los 7 días sí, y deja registro", jb.bajar_goratings(DATA, "2026-12-28", log=log.append) == 1
      and os.path.exists(os.path.join(DATA, "goratings", "lista_2026-12-28.html"))
      and open(os.path.join(DATA, "goratings", "descargas.tsv")).read().splitlines()[1].startswith("2026-12-28\t"))
jb.get = lambda *a, **k: b"<html>mantenimiento</html>"
try:
    jb.bajar_goratings(DATA, "2027-01-10", log=log.append); ok = False
except RuntimeError:
    ok = not os.path.exists(os.path.join(DATA, "goratings", "lista_2027-01-10.html"))
check("goratings: una página sin tabla no se guarda", ok)

jb.get = falso_get
os.remove(os.path.join(DATA, "wikipedia", "Q1.json"))
json.dump({"fecha": "2026-12-14", "jugadores": [dict(WD[0]), dict(WD[3])]}, open(os.path.join(DATA, "wikidata", "jugadores_2026-12-14.json"), "w"))
pedidas.clear()
n = jb.bajar_wikipedia(DATA, "2026-12-21", db=DB, log=log.append)
check("Wikipedia: pide los enlazados con artículo y al menos 10 partidas (Shin, Ke Jie)", n == 2 and len(pedidas) == 2, pedidas)
kj = json.load(open(os.path.join(DATA, "wikipedia", "Q6.json")))
check("Wikipedia: guarda el texto y el enlace, sin imágenes", kj["extract"].startswith("Ke Jie") and "thumbnail" not in kj and kj["fetched"] == "2026-12-21")
pedidas.clear()
check("Wikipedia: lo reciente no se vuelve a pedir", jb.bajar_wikipedia(DATA, "2027-01-01", db=DB, log=log.append) == 0 and not pedidas)
check("Wikipedia: a los 180 días sí", jb.bajar_wikipedia(DATA, "2027-07-01", db=DB, log=log.append) == 2)

# páginas de jugador de goratings: las de la última lista que faltan, hasta el máximo
pedidas.clear()
def get_ficha(url, accept="text/html", data=None, timeout=90):
    pedidas.append(url)
    return (PAG if "1313" in url else "<html>sin enlaces</html>").encode()
jb.get = get_ficha
os.remove(os.path.join(DATA, "goratings", "enlaces.tsv"))
n = jb.bajar_goratings_fichas(DATA, "2026-12-28", log=log.append, maximo=3)
check("fichas de goratings: hasta el máximo del día", n == 3 and pedidas[0] == "https://www.goratings.org/en/players/1313.html", pedidas)
n = jb.bajar_goratings_fichas(DATA, "2026-12-29", log=log.append)
e = jugadores.leer_enlaces(DATA)
check("fichas de goratings: al día siguiente, las que faltan; luego, ninguna", n == 2 and len(e) == 5 and e["1313"][1][0].startswith("https://www.baduk.or.kr")
      and e["9999"][1] == [] and jb.bajar_goratings_fichas(DATA, "2026-12-30", log=log.append) == 0, e)
check("fichas de goratings: al año se vuelven a mirar", jb.bajar_goratings_fichas(DATA, "2027-12-29", log=log.append) == 5)
jb.get = falso_get

# Wikidata: la consulta (se sustituye sparql)
consultas = []
def falso_sparql(q):
    consultas.append(q)
    if "GoRatings ID" in q:
        return [{"k": {"value": "occ"}, "x": {"value": "http://www.wikidata.org/entity/Q100"}},
                {"k": {"value": "go"}, "x": {"value": "http://www.wikidata.org/entity/Q200"}},
                {"k": {"value": "gr"}, "x": {"value": "http://www.wikidata.org/prop/direct/P9999"}}]
    if "SELECT DISTINCT ?item" in q:
        assert "wd:Q100" in q and "wdt:P641 wd:Q200" in q, q
        return [{"item": {"value": f"http://www.wikidata.org/entity/Q{i}"}} for i in range(320)]
    assert "wdt:P9999" in q and "VALUES ?item" in q
    import re as _re
    return [{"item": {"value": f"http://www.wikidata.org/entity/{x}"}, "en": {"value": f"Player {x}"}, "natives": {"value": "井山裕太|이야마 유타"},
             "birth": {"value": "1989-05-24T00:00:00Z"}, "sex": {"value": "female"}, "gr": {"value": x[1:]}} for x in _re.findall(r"wd:(Q\d+)", q)]
jb.sparql = falso_sparql
for k in range(4):
    open(os.path.join(DATA, "wikidata", f"jugadores_2026-11-0{k + 1}.json"), "w").write("{}")
check("Wikidata: hace la consulta, con el id de goratings", jb.bajar_wikidata(DATA, "2026-12-28", log=log.append) == 1)
d = json.load(open(os.path.join(DATA, "wikidata", "jugadores_2026-12-28.json")))
j = next(x for x in d["jugadores"] if x["q"] == "Q5")
check("Wikidata: en lotes pequeños (320 jugadores → 7 consultas de datos)", len(d["jugadores"]) == 320 and len(consultas) == 9, len(consultas))
check("Wikidata: guarda los datos limpios", j["q"] == "Q5" and j["birth"] == "1989-05-24" and j["sex"] == "F" and j["natives"] == ["井山裕太", "이야마 유타"]
      and j["goratings"] == "5", j)
check("Wikidata: se quedan las 4 últimas", len(os.listdir(os.path.join(DATA, "wikidata"))) == 4, os.listdir(os.path.join(DATA, "wikidata")))
# un lote que falla dos veces y luego va; otro que no va nunca (se parte y se pierde solo ese jugador)
fallos = {"n": 0}
def sparql_a_ratos(q):
    if "VALUES ?item" in q and "wd:Q0 " in q + " " and fallos["n"] < 2:
        fallos["n"] += 1
        raise jb.Parar("HTTP 502")
    if "VALUES ?item" in q and "wd:Q77 " in q + " ":
        raise jb.Parar("HTTP 500")
    return falso_sparql(q)
jb.sparql = sparql_a_ratos
check("Wikidata: reintenta un lote que falla a ratos y parte el que no va", jb.bajar_wikidata(DATA, "2027-01-05", log=log.append) == 1)
d = json.load(open(os.path.join(DATA, "wikidata", "jugadores_2027-01-05.json")))
qs = {x["q"] for x in d["jugadores"]}
check("Wikidata: solo se pierden los del trozo que no va", "Q0" in qs and "Q77" not in qs and 300 <= len(qs) < 320, len(qs))
jb.sparql = lambda q: ([{"k": {"value": "occ"}, "x": {"value": "http://www.wikidata.org/entity/Q100"}}] if "GoRatings" in q
                       else [{"item": {"value": "http://www.wikidata.org/entity/Q1"}}])
try:
    jb.bajar_wikidata(DATA, "2027-01-20", log=log.append); ok = False
except RuntimeError:
    ok = True
check("Wikidata: un resultado demasiado corto no pisa el anterior", ok)

print(f"\nRESULTADO JUGADORES: {'TODO OK' if not F else f'{F} FALLOS'} ({N - F}/{N})")
sys.exit(1 if F else 0)
