
import re
from playwright.sync_api import sync_playwright

with sync_playwright() as p:
    browser = p.chromium.connect_over_cdp(
        "http://127.0.0.1:9222"
    )

    context = browser.contexts[0]
    page = context.new_page()

    page.goto(
        "https://kifubara.app/games",
        wait_until="domcontentloaded"
    )

    page.wait_for_timeout(3000)

    print("\n--- TITLE ---")
    print(page.title())

    print("\n--- URL ---")
    print(page.url)

    print("\n--- BOTONES ---")
    for button in page.locator("button").all():
        try:
            if button.is_visible():
                print(button.inner_text().strip())
        except:
            pass

    print("\n--- ENLACES DE PARTIDAS ---")
    links = page.locator("a[href*='/games/']").evaluate_all(
        "(els) => els.map(e => e.href)"
    )

    uuids = set()

    for link in links:
        match = re.search(
            r"/games/([0-9a-f-]{36})",
            link,
            re.I
        )
        if match:
            uuids.add(match.group(1))

    print("UUID encontrados:", len(uuids))

    for uuid in list(uuids)[:15]:
        print(uuid)

    print("\n--- TEXTO DEL CATÁLOGO ---")
    print(page.locator("body").inner_text()[:5000])

    page.close()
    print("\nInspección terminada.")
