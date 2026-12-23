#!/usr/bin/env python3
"""Resultados del archivo en Chrome (móvil y PC): botón 👁 por competición y resultado en la última jugada.
Usa la base de ejemplo de test_archive_follow.py y contesta las peticiones sin servidor.
    python tests/test_archive_reveal.py"""
import contextlib, io, json, os, sys
from urllib.parse import urlparse, parse_qs
from playwright.sync_api import sync_playwright

HERE = os.path.dirname(os.path.abspath(__file__))
src = open(os.path.join(HERE, "test_archive_follow.py"), encoding="utf-8").read().split("# ── campeón ──")[0]
fx = {"__file__": os.path.join(HERE, "test_archive_follow.py"), "__name__": "fx"}
with contextlib.redirect_stdout(io.StringIO()):
    exec(src, fx)
ROOT, aa, af, con = fx["ROOT"], fx["aa"], fx["af"], fx["con"]
con.execute("UPDATE ar_games SET has_sgf = 1"); con.commit()
ROUTES = dict(aa.GET_ROUTES)
SGF = "(;GM[1]SZ[19]PB[x]PW[y]RE[W+R];B[pd];W[dd](;B[pp];W[dp])(;B[dp]))"
N = F = 0
def check(name, cond, extra=""):
    global N, F
    N += 1
    F += 0 if cond else 1
    print(("PASS " if cond else "FAIL ") + name + ("" if cond or not extra else "  " + str(extra)[:600]))

def serve(route):
    u = urlparse(route.request.url)
    if u.path == "/archive/sgf":
        return route.fulfill(json={"sgf": SGF})
    if u.path in ROUTES:
        r = ROUTES[u.path](parse_qs(u.query, keep_blank_values=True))
        return route.fulfill(json=r[0] if isinstance(r, tuple) else r)
    p = os.path.join(ROOT, u.path.lstrip("/"))
    if u.hostname == "app.test" and os.path.isfile(p):
        kind = {"js": "text/javascript", "html": "text/html", "css": "text/css"}.get(p.rsplit(".", 1)[-1])
        return route.fulfill(path=p, content_type=kind) if kind else route.fulfill(path=p)
    route.fulfill(status=404, body="")

with sync_playwright() as pw:
    br = pw.chromium.launch()
    for name, vp in (("móvil", {"width": 390, "height": 800}), ("PC", {"width": 1400, "height": 850})):
        mob = name == "móvil"
        ctx = br.new_context(viewport=vp, service_workers="block")
        ctx.route("**/*", serve)
        p = ctx.new_page()
        errors = []
        p.on("pageerror", lambda e: errors.append(str(e)))
        p.goto("http://app.test/archive.html")
        p.wait_for_selector("#tree .tr-country")
        view = "#f-view"
        results = lambda: [t for t in p.locator("#f-view .fv-g .r").all_inner_texts() if t.strip()]
        eye = p.locator("#f-view .fv-reveal")
        def open_view(fv):
            p.evaluate("fv => arOpenView(fv, true)", fv)
            p.wait_for_function("() => arViewDone && document.querySelector('#f-view h2')")
        def game():
            p.locator("#f-view .gl.has").first.click()
            p.wait_for_selector("#board-wrap", state="visible")
            p.wait_for_function("() => document.querySelector('#board-hint a, #board-hint span')")
        def back():
            p.evaluate("history.back()"); p.wait_for_timeout(350)
        shown = lambda: p.locator("#board-hint .ar-res").count()
        def to_end():
            for _ in range(4): p.click("#gm-btn-next")
        e51, e53 = fx["e51"], fx["e53"]
        ed = {"k": "edition", "id": e51}

        open_view(ed)
        check(f"{name}: con resultados a la vista no hay botón 👁", eye.count() == 0 and results(), results())
        p.evaluate("() => { document.getElementById('show-res').checked = false; arState.res = false; arSaveState(); arApplyResults(); }")
        p.wait_for_timeout(400)
        check(f"{name}: ocultos: sin resultados y con botón", eye.count() == 1 and eye.is_visible() and not results(), results())
        eye.click(); p.wait_for_timeout(400)
        check(f"{name}: 👁 muestra los de la edición sin tocar el ajuste general", results() and not p.evaluate("arState.res"), results())
        game()
        check(f"{name}: partida de la edición destapada: sin resultado en la barra hasta el final", shown() == 0)
        back(); p.wait_for_selector(view, state="visible")
        check(f"{name}: al volver de la partida siguen a la vista", results() and "active" in eye.get_attribute("class"))
        back()
        open_view(ed)
        check(f"{name}: tras salir a la lista, al volver a entrar están ocultos", not results(), results())

        game()
        check(f"{name}: oculto en la primera jugada", shown() == 0)
        to_end()
        check(f"{name}: en la última jugada sale el resultado", shown() == 1 and p.locator("#board-hint .ar-res").is_visible(), p.inner_text("#board-hint"))
        if not mob:
            check("PC: y en la ficha lateral", "Resultado" in p.inner_text("#gm-info-rows"))
        p.click("#gm-btn-prev")
        check(f"{name}: al retroceder desaparece", shown() == 0 and "Resultado" not in (p.text_content("#gm-info-rows") or ""))
        p.evaluate("() => { while (gmNodeStack.length) document.getElementById('gm-btn-prev').click(); }")
        p.evaluate("""() => { document.getElementById('gm-btn-next').click(); document.getElementById('gm-btn-next').click();
          gmNodeStack.push(gmCurrentNode); gmCurrentNode = gmCurrentNode.children[1]; gmRenderCurrentNode(); }""")
        check(f"{name}: al final de una variante no sale", shown() == 0)

        open_view({"k": "champions", "t": "meijin"})
        check(f"{name}: campeones ocultos", "Results hidden" in p.inner_text(view) and eye.count() == 1)
        eye.click(); p.wait_for_timeout(400)
        check(f"{name}: 👁 en la página del torneo", "Results hidden" not in p.inner_text(view))
        open_view(ed)
        check(f"{name}: …vale también para sus ediciones", results() and "active" in eye.get_attribute("class"), results())
        open_view({"k": "champions", "t": "copa"})
        check(f"{name}: …pero no para otro torneo", "Results hidden" in p.inner_text(view))
        open_view(ed)
        check(f"{name}: …y al volver al primero está oculto otra vez", not results(), results())
        eye.click(); p.wait_for_timeout(400)
        open_view({"k": "edition", "id": e53})
        check(f"{name}: destapar una edición no destapa otra", not results(), results())
        eye.click(); p.wait_for_timeout(400)
        p.reload(); p.wait_for_selector("#tree .tr-country", state="attached"); p.wait_for_timeout(500)
        check(f"{name}: al recargar la página, ocultos", p.evaluate("!arRes()"))
        check(f"{name}: sin errores de JavaScript", not errors, errors)
        p.screenshot(path=f"/tmp/{name}.png")
        ctx.close()
    br.close()
print(f"\n{N - F}/{N} " + ("TODO OK" if not F else "HAY FALLOS"))
sys.exit(1 if F else 0)
