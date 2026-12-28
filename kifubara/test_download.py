
from pathlib import Path
from playwright.sync_api import sync_playwright

GAME_ID = "971263b8-22b1-4686-88b5-dc9bc5534607"
URL = f"https://kifubara.app/games/{GAME_ID}/sgf"

OUTPUT = Path("sgf_test")
OUTPUT.mkdir(exist_ok=True)

with sync_playwright() as p:
    browser = p.chromium.connect_over_cdp(
        "http://127.0.0.1:9222"
    )

    context = browser.contexts[0]

    response = context.request.get(URL, timeout=30000)

    print("HTTP:", response.status)
    print("Content-Type:", response.headers.get("content-type"))

    if response.status == 200:
        content = response.body()

        if content.lstrip().startswith(b"(;"):
            destination = OUTPUT / f"{GAME_ID}.sgf"
            destination.write_bytes(content)

            print("SGF descargado correctamente.")
            print("Archivo:", destination.resolve())
            print("Tamaño:", len(content), "bytes")
        else:
            print("La respuesta no parece un SGF.")
            print(content[:200])
    else:
        print("Error de descarga:", response.status)

    browser.close()
