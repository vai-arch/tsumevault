#!/usr/bin/env python3
"""Baja lo de las fichas de jugadores (docs/WORKPLAN_JUGADORES.md). En el servidor, en la pasada diaria (diario.py):

    python3 kifumaster/jugadores_bajar.py            lo que toque hoy (ver abajo)
    python3 kifumaster/jugadores_bajar.py --forzar   goratings y Wikidata aunque no haya pasado una semana
    python3 kifumaster/jugadores_bajar.py --simular  dice qué bajaría, sin pedir nada

Qué baja y cada cuánto:
  - goratings (www.goratings.org/en/, la lista de ratings): una vez por semana → goratings/lista_AAAA-MM-DD.html y una
    línea en goratings/descargas.tsv. Una sola página; su robots.txt lo permite todo. Las listas viejas no se pueden
    volver a bajar: se guardan todas (van al backup del servidor y al PC).
  - goratings, la página de cada jugador de la lista (/en/players/<id>.html): solo para guardar su enlace a su ficha de la
    asociación coreana (baduk.or.kr; jugadores.ENLACES_DOMINIOS) en goratings/enlaces.tsv. Hasta 500 al día, una vez por jugador y al año otra.
  - baduk.or.kr, la ficha de cada jugador con enlace: solo para apuntar la dirección de su foto en goratings/fotos_url.tsv
    (la foto no se baja). Todas las que falten, una por segundo; una vez por jugador y al año otra.
  - Wikidata (query.wikidata.org: la lista de jugadores de Go y sus datos en lotes de 150): una vez por semana →
    wikidata/jugadores_AAAA-MM-DD.json. Se quedan las 4 últimas. Sin fotos (no se pide la imagen).
  - Wikipedia en inglés (API REST, /page/summary/): el resumen del artículo de los jugadores enlazados con al menos 10
    partidas, si no lo tenemos o tiene más de 180 días → wikipedia/Q<n>.json (solo texto y enlace; las imágenes se
    quitan). Como mucho 300 al día, uno por segundo.
Cortesía: User-Agent con contacto (lo pide Wikimedia), de una en una; ante 429 o 5xx se para y lo intenta mañana.
"""
import argparse, datetime, glob, gzip, hashlib, json, os, sqlite3, sys, time, urllib.error, urllib.parse, urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import jugadores

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.environ.get("KIFU_DATA", os.path.join(HERE, "data"))
DB = os.path.join(DATA, "archive.db")
UA = "TsumeVault-archive/0.1 (estudio personal de Go; +https://github.com/vai-arch/tsumevault)"
GORATINGS = os.environ.get("GORATINGS_URL", "https://www.goratings.org/en/")
SPARQL = os.environ.get("WIKIDATA_SPARQL", "https://query.wikidata.org/sparql")
WIKI_API = os.environ.get("WIKIPEDIA_API", "https://en.wikipedia.org/api/rest_v1/page/summary/")
SEMANA = 7
BIO_DIAS = 180
BIO_MAX = 300
GR_FICHAS_MAX = 500          # páginas de jugador de goratings al día (para sus enlaces a baduk.or.kr y demás)
GR_FICHAS_DIAS = 365         # se vuelven a mirar al año
GR_PLAYER = os.environ.get("GORATINGS_PLAYER", "https://www.goratings.org/en/players/{}.html")
WD_GUARDAR = 4
PAUSA = float(os.environ.get("JUGADORES_PAUSA", "1"))

# Jugadores de Go: profesión «Go player» / «Go professional», o deporte = el Go (el elemento del artículo «Go (game)»).
# Se busca por etiqueta y no por número de elemento: así no depende de ningún Q escrito aquí. Va en pasos pequeños (una
# consulta grande con todos los datos se pasa del minuto que da Wikidata y devuelve 500):
#   1. los elementos de la profesión y del Go;  2. la lista de jugadores;  3. sus datos, de LOTE en LOTE.
Q_BASE = """SELECT ?k ?x WHERE {
  { VALUES ?l { "Go player"@en "Go professional"@en "professional Go player"@en } ?x rdfs:label ?l . BIND("occ" AS ?k) }
  UNION { ?a schema:about ?x ; schema:isPartOf <https://en.wikipedia.org/> ; schema:name "Go (game)"@en . BIND("go" AS ?k) }
  UNION { ?p rdfs:label "GoRatings ID"@en ; wikibase:directClaim ?x . BIND("gr" AS ?k) }
}"""
Q_LISTA = """SELECT DISTINCT ?item WHERE { %FILTRO% ?item wdt:P31 wd:Q5 . }"""
Q_DATOS = """
SELECT ?item (SAMPLE(?en_) AS ?en) (GROUP_CONCAT(DISTINCT ?alt_; separator="|") AS ?alts)
       (GROUP_CONCAT(DISTINCT ?nat_; separator="|") AS ?natives)
       (SAMPLE(?birth_) AS ?birth) (SAMPLE(?death_) AS ?death) (SAMPLE(?bplace_) AS ?bplace)
       (GROUP_CONCAT(DISTINCT ?cit_; separator="|") AS ?cit) (SAMPLE(?sex_) AS ?sex) (SAMPLE(?wiki_) AS ?wiki)
       (SAMPLE(?gr_) AS ?gr)
WHERE {
  VALUES ?item { %ITEMS% }
  OPTIONAL { ?item rdfs:label ?en_ FILTER(LANG(?en_) = "en") }
  OPTIONAL { ?item skos:altLabel ?alt_ FILTER(LANG(?alt_) = "en") }
  OPTIONAL { ?item rdfs:label ?nat_ FILTER(LANG(?nat_) IN ("ja", "ko", "zh", "zh-hans", "zh-hant", "zh-tw", "zh-cn")) }
  OPTIONAL { ?item wdt:P569 ?birth_ }
  OPTIONAL { ?item wdt:P570 ?death_ }
  OPTIONAL { ?item wdt:P19 ?bp . ?bp rdfs:label ?bplace_ FILTER(LANG(?bplace_) = "en") }
  OPTIONAL { ?item wdt:P27 ?c . ?c rdfs:label ?cit_ FILTER(LANG(?cit_) = "en") }
  OPTIONAL { ?item wdt:P21 ?s . ?s rdfs:label ?sex_ FILTER(LANG(?sex_) = "en") }
  OPTIONAL { ?art schema:about ?item ; schema:isPartOf <https://en.wikipedia.org/> ; schema:name ?wiki_ . }
  %GORATINGS%
}
GROUP BY ?item
"""
LOTE = 50
REINTENTOS = (10, 30, 60)          # segundos de espera antes de cada reintento de un lote


class Parar(Exception):
    """El sitio pide que paremos (429, 5xx): se deja para mañana."""


def get(url, accept="text/html", data=None, timeout=90):
    req = urllib.request.Request(url, data=data, headers={"User-Agent": UA, "Accept": accept, "Accept-Encoding": "gzip"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            b = r.read()
            if r.headers.get("Content-Encoding") == "gzip":
                b = gzip.decompress(b)
            return b
    except urllib.error.HTTPError as e:
        if e.code == 429 or e.code >= 500:
            try:
                txt = e.read()[:4000].decode("utf-8", "replace")
            except Exception:
                txt = ""
            motivo = "la consulta tarda demasiado (TimeoutException)" if "TimeoutException" in txt else " ".join(txt.split())[:160]
            p = Parar(f"{url}: HTTP {e.code}{' · ' + motivo if motivo else ''}")
            p.codigo = e.code
            raise p
        raise


def sparql(q):
    b = get(SPARQL, "application/sparql-results+json", data=urllib.parse.urlencode({"query": q, "format": "json"}).encode(), timeout=120)
    return json.loads(b.decode("utf-8"))["results"]["bindings"]


def _hoy():
    return datetime.date.today().isoformat()


def _toca(ultima, dias, hoy):
    return not ultima or (datetime.date.fromisoformat(hoy) - datetime.date.fromisoformat(ultima)).days >= dias


def _escribir(ruta, datos):
    os.makedirs(os.path.dirname(ruta), exist_ok=True)
    tmp = ruta + ".tmp"
    with open(tmp, "wb") as f:
        f.write(datos)
    os.replace(tmp, ruta)


def bajar_goratings(data_dir, hoy, forzar=False, simular=False, log=print):
    listas = jugadores.listas_goratings(data_dir)
    ultima = listas[-1][0] if listas else None
    if not forzar and not _toca(ultima, SEMANA, hoy):
        log(f"goratings: la última lista es del {ultima}; toca a los {SEMANA} días")
        return 0
    if simular:
        log(f"goratings: bajaría {GORATINGS}")
        return 0
    b = get(GORATINGS)
    filas = jugadores.parse_goratings(b.decode("utf-8", "replace"))
    if not filas:                       # no se guarda una página que no se entiende: mejor mirarlo que llenar el archivo de ruido
        raise RuntimeError("goratings: la página no tiene la tabla de ratings (¿ha cambiado?); no se guarda")
    d = os.path.join(data_dir, "goratings")
    _escribir(os.path.join(d, f"lista_{hoy}.html"), b)
    nuevo = not os.path.exists(os.path.join(d, "descargas.tsv"))
    with open(os.path.join(d, "descargas.tsv"), "a", encoding="utf-8") as f:
        if nuevo:
            f.write("fecha\turl\tbytes\tsha1\tjugadores\n")
        f.write(f"{hoy}\t{GORATINGS}\t{len(b)}\t{hashlib.sha1(b).hexdigest()}\t{len(filas)}\n")
    log(f"goratings: lista del {hoy} guardada ({len(filas)} jugadores; 1.º {filas[0]['name']} {filas[0]['elo']})")
    return 1


def bajar_goratings_fichas(data_dir, hoy, simular=False, log=print, maximo=GR_FICHAS_MAX):
    """De cada jugador de la última lista, su página de goratings, para guardar sus enlaces a otras webs (la ficha de la
    asociación coreana en baduk.or.kr, la de la Nihon Ki-in…) en goratings/enlaces.tsv. Una vez, y al año otra vez."""
    listas = jugadores.listas_goratings(data_dir)
    if not listas:
        log("goratings (fichas): aún no hay lista")
        return 0
    with open(listas[-1][1], encoding="utf-8", errors="replace") as f:
        filas = jugadores.parse_goratings(f.read())
    hechos = jugadores.leer_enlaces(data_dir)
    falta = [r["id"] for r in filas if r["id"] not in hechos or _toca(hechos[r["id"]][0], GR_FICHAS_DIAS, hoy)]
    log(f"goratings (fichas): {len(filas)} jugadores, faltan {len(falta)}; hoy hasta {maximo}")
    if simular or not falta:
        return 0
    p = os.path.join(data_dir, "goratings", jugadores.ENLACES_TSV)
    nuevo = not os.path.exists(p)
    n = con_enlace = 0
    with open(p, "a", encoding="utf-8") as out:
        if nuevo:
            out.write("id\tfecha\tenlaces\n")
        for gid in falta[:maximo]:
            try:
                b = get(GR_PLAYER.format(urllib.parse.quote(gid, safe="")))
            except urllib.error.HTTPError as e:
                log(f"  {gid}: HTTP {e.code}")
                continue
            en = jugadores.enlaces_externos(b.decode("utf-8", "replace"))
            out.write(f"{gid}\t{hoy}\t{json.dumps(en, ensure_ascii=False)}\n")
            out.flush()
            n += 1
            con_enlace += bool(en)
            time.sleep(PAUSA)
    log(f"goratings (fichas): {n} páginas leídas, {con_enlace} con enlaces a otras webs")
    return n


def bajar_fotos_url(data_dir, hoy, simular=False, log=print):
    """De cada ficha de baduk.or.kr que hay en enlaces.tsv, la dirección de la foto → goratings/fotos_url.tsv. Solo se lee la
    página; la foto no se pide. Una vez, y al año otra. Una página que no se entiende no se apunta (se repite mañana)."""
    fichas = list(dict.fromkeys(u for _, us in jugadores.leer_enlaces(data_dir).values() for u in us if jugadores.es_ficha_baduk(u)))
    hechas = jugadores.leer_fotos_url(data_dir)
    falta = [u for u in fichas if u not in hechas or _toca(hechas[u][0], GR_FICHAS_DIAS, hoy)]
    log(f"baduk.or.kr (dirección de la foto): {len(fichas)} fichas, faltan {len(falta)}")
    if simular or not falta:
        return 0
    p = os.path.join(data_dir, "goratings", jugadores.FOTOS_URL_TSV)
    nuevo = not os.path.exists(p)
    n = con_foto = 0
    with open(p, "a", encoding="utf-8") as out:
        if nuevo:
            out.write("ficha\tfecha\tfoto\n")
        for u in falta:
            try:
                b = get(u)
                try:
                    t = b.decode("utf-8")
                except UnicodeDecodeError:
                    t = b.decode("cp949", "replace")
                foto = jugadores.url_foto(t, u)
            except Parar as e:
                if getattr(e, "codigo", None) != 500:      # 429, 503…: la web pide parar
                    raise
                log(f"  {u}: HTTP 500 (esa ficha está rota en la web; se sigue con las demás)")
            except urllib.error.HTTPError as e:
                log(f"  {u}: HTTP {e.code}")
            except ValueError as e:
                log(f"  {u}: {e}")
            else:
                out.write(f"{u}\t{hoy}\t{foto or ''}\n")
                out.flush()
                n += 1
                con_foto += bool(foto)
            time.sleep(PAUSA)
    log(f"baduk.or.kr (dirección de la foto): {n} fichas leídas, {con_foto} con foto")
    return n


def _v(b, k):
    return (b.get(k) or {}).get("value") or None


def _fecha(v):
    return v[:10].lstrip("+") if v else None


def bajar_wikidata(data_dir, hoy, forzar=False, simular=False, log=print):
    ultima, _ = jugadores.ultimo_wikidata(data_dir)
    if not forzar and not _toca(ultima, SEMANA, hoy):
        log(f"Wikidata: la última consulta es del {ultima}; toca a los {SEMANA} días")
        return 0
    if simular:
        log("Wikidata: haría la consulta de jugadores de Go")
        return 0
    base = sparql(Q_BASE)
    ids = lambda k: sorted({_v(b, "x").rsplit("/", 1)[-1] for b in base if _v(b, "k") == k and _v(b, "x")})
    occ, go, gr = ids("occ"), ids("go"), ids("gr")
    prop = gr[0] if gr else None
    partes = ([f"{{ VALUES ?occ {{ {' '.join('wd:' + q for q in occ)} }} ?item wdt:P106 ?occ . }}"] if occ else []) + \
             [f"{{ ?item wdt:P641 wd:{q} . }}" for q in go]
    if not partes:
        raise RuntimeError("Wikidata: no encuentro la profesión «Go player» ni el elemento del Go")
    lista = sorted({_v(b, "item").rsplit("/", 1)[-1] for b in sparql(Q_LISTA.replace("%FILTRO%", " UNION ".join(partes)))})
    log(f"Wikidata: {len(lista)} jugadores (profesión {', '.join(occ) or '—'}, Go {', '.join(go) or '—'}, goratings {prop or '—'})")
    out, perdidos = [], []

    def datos(items):
        q = Q_DATOS.replace("%ITEMS%", " ".join("wd:" + x for x in items)) \
                   .replace("%GORATINGS%", f"OPTIONAL {{ ?item wdt:{prop} ?gr_ }}" if prop else "")
        for espera in REINTENTOS + (None,):
            try:
                return sparql(q)
            except Parar as e:                 # Wikidata falla a ratos (500, 502): se espera y se reintenta
                if espera is None:
                    if len(items) > 10:        # sigue fallando: en dos mitades, por si es un jugador con demasiados datos
                        m = len(items) // 2
                        return datos(items[:m]) + datos(items[m:])
                    log(f"  lote de {len(items)} perdido ({e})")
                    perdidos.extend(items)
                    return []
                time.sleep(espera * PAUSA)

    for k in range(0, len(lista), LOTE):
        for b in datos(lista[k:k + LOTE]):
            alts = [x for x in (_v(b, "alts") or "").split("|") if x]
            out.append({"q": _v(b, "item").rsplit("/", 1)[-1], "en": _v(b, "en"), "alts": alts,
                        "natives": [x for x in (_v(b, "natives") or "").split("|") if x],
                        "birth": _fecha(_v(b, "birth")), "death": _fecha(_v(b, "death")), "birthplace": _v(b, "bplace"),
                        "citizenship": _v(b, "cit"), "sex": {"male": "M", "female": "F"}.get(_v(b, "sex") or "", _v(b, "sex")),
                        "wiki": _v(b, "wiki"), "goratings": _v(b, "gr")})
        time.sleep(PAUSA)
    if len(perdidos) > len(lista) // 10:      # más de un 10 % sin datos: Wikidata no está para esto hoy
        raise Parar(f"{len(perdidos)} de {len(lista)} jugadores sin datos tras reintentar")
    if len(out) < 100:                  # un resultado tan corto es que algo ha ido mal: no se pisa el anterior
        raise RuntimeError(f"Wikidata: solo {len(out)} jugadores; no se guarda")
    d = os.path.join(data_dir, "wikidata")
    _escribir(os.path.join(d, f"jugadores_{hoy}.json"),
              json.dumps({"fecha": hoy, "propiedad_goratings": prop, "jugadores": out}, ensure_ascii=False, indent=0).encode("utf-8"))
    viejas = sorted(glob.glob(os.path.join(d, "jugadores_*.json")))[:-WD_GUARDAR]
    for p in viejas:
        os.remove(p)
    log(f"Wikidata: {len(out)} jugadores de Go{f' ({len(perdidos)} sin datos: se piden la semana que viene)' if perdidos else ''} ({sum(1 for j in out if j['wiki'])} con artículo en inglés, "
        f"{sum(1 for j in out if j['goratings'])} con id de goratings){f'; {len(viejas)} consultas viejas borradas' if viejas else ''}")
    return 1


def bajar_wikipedia(data_dir, hoy, db=DB, simular=False, log=print, maximo=BIO_MAX):
    if not os.path.exists(db):
        log("Wikipedia: aún no hay archive.db; nada")
        return 0
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    try:
        lista = jugadores.a_enlazar_wikipedia(con, data_dir)
    finally:
        con.close()
    falta = []
    for q, titulo in lista:
        v = jugadores.leer_wikipedia(data_dir, q)
        if not v or v.get("title_wikidata") != titulo or _toca(v.get("fetched"), BIO_DIAS, hoy):
            falta.append((q, titulo))
    log(f"Wikipedia: {len(lista)} jugadores con artículo y partidas; faltan o caducan {len(falta)}; hoy hasta {maximo}")
    if simular:
        return 0
    n = 0
    for q, titulo in falta[:maximo]:
        try:
            b = get(WIKI_API + urllib.parse.quote(titulo.replace(" ", "_"), safe=""), "application/json")
        except urllib.error.HTTPError as e:
            log(f"  {q} {titulo}: HTTP {e.code}")
            continue
        d = json.loads(b.decode("utf-8"))
        url = ((d.get("content_urls") or {}).get("desktop") or {}).get("page")
        _escribir(os.path.join(data_dir, "wikipedia", f"{q}.json"), json.dumps(
            {"q": q, "title": d.get("title"), "title_wikidata": titulo, "description": d.get("description"),
             "extract": d.get("extract"), "url": url, "timestamp": d.get("timestamp"), "fetched": hoy,
             "licencia": "CC BY-SA 4.0 (Wikipedia)"}, ensure_ascii=False).encode("utf-8"))   # sin thumbnail ni originalimage
        n += 1
        time.sleep(PAUSA)
    log(f"Wikipedia: {n} resúmenes guardados")
    return n


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--forzar", action="store_true")
    ap.add_argument("--simular", action="store_true")
    ap.add_argument("--solo", choices=("goratings", "fichas", "fotos_url", "wikidata", "wikipedia"))
    a = ap.parse_args(argv)
    hoy = _hoy()
    fallos = 0
    for nombre, f in (("goratings", lambda: bajar_goratings(DATA, hoy, a.forzar, a.simular)),
                      ("fichas", lambda: bajar_goratings_fichas(DATA, hoy, simular=a.simular)),
                      ("fotos_url", lambda: bajar_fotos_url(DATA, hoy, simular=a.simular)),
                      ("wikidata", lambda: bajar_wikidata(DATA, hoy, a.forzar, a.simular)),
                      ("wikipedia", lambda: bajar_wikipedia(DATA, hoy, simular=a.simular))):
        if a.solo and a.solo != nombre:
            continue
        try:
            f()
        except Parar as e:
            print(f"{nombre}: el sitio pide parar ({e}); se intenta mañana")
        except Exception as e:          # uno que falla no para a los otros
            print(f"{nombre}: ERROR {type(e).__name__}: {e}")
            fallos += 1
    return 1 if fallos else 0


if __name__ == "__main__":
    sys.exit(main())
