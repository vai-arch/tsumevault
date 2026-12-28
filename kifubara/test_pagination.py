
import re
from playwright.sync_api import sync_playwright

with sync_playwright() as p:
    browser = p.chromium.connect_over_cdp(
        "http://127.0.0.1:9222"
    )

    page = browser.contexts[0].new_page()
    page.goto(
        "https://kifubara.app/games",
        wait_until="domcontentloaded"
    )

    page.wait_for_timeout(2000)

    def get_uuids():
        links = page.locator(
            "a[href*='/games/']"
        ).evaluate_all("(els) => els.map(e => e.href)")

        result = set()
        for link in links:
            match = re.search(
                r"/games/([0-9a-f-]{36})",
                link,
                re.I
            )
            if match:
                result.add(match.group(1))
        return result

    before = get_uuids()
    print("Antes:", len(before))

    button = page.get_by_text(
        "Cargar más", exact=True
    )

    print("Botón encontrado:", button.count())

    if button.count():
        button.first.click()
        page.wait_for_timeout(3000)

        after = get_uuids()
        new_ids = after - before

        print("Después:", len(after))
        print("UUID nuevos:", len(new_ids))

        for uuid in list(new_ids)[:10]:
            print(uuid)
    else:
        print("No se encontró el botón.")

    page.close()
