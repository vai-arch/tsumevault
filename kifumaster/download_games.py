import time
import random
import requests
from pathlib import Path
from playwright.sync_api import sync_playwright, TimeoutError as PlaywrightTimeoutError
from playwright_stealth import Stealth

# --------------------------------------------------
# CONFIGURACIÓN
# --------------------------------------------------

ROOT_DIR = Path(__file__).resolve().parent
LIST_DIR = ROOT_DIR / "data" / "lists"
USER_DATA_DIR = ROOT_DIR / "browser_profile_v2"
FORBIDDEN_FILE = ROOT_DIR / "data" / "forbidden_games.txt"

BASE_DELAY = 4
INITIAL_ERROR_DELAY = 20
MAX_ERROR_DELAY = 900
TIMEOUT = 60

PAUSE_EVERY = 25
PAUSE_MIN = 40
PAUSE_MAX = 90

RESTART_EVERY = 300


# --------------------------------------------------
# UTILIDADES
# --------------------------------------------------

def find_pending_files():
    pending_files = []
    if not LIST_DIR.exists():
        print(f"[ERROR] No existe la carpeta: {LIST_DIR}")
        return pending_files

    for competition_dir in sorted(LIST_DIR.iterdir()):
        if not competition_dir.is_dir():
            continue
        if competition_dir.name.lower().startswith("otros-"):
            continue

        root_list = competition_dir / "games_pendientes.txt"
        if root_list.exists():
            pending_files.append(root_list)
            continue

        for edition_dir in sorted(competition_dir.iterdir()):
            if not edition_dir.is_dir():
                continue
            edition_list = edition_dir / "games_pendientes.txt"
            if edition_list.exists():
                pending_files.append(edition_list)

    return pending_files


def human_delay(base=BASE_DELAY):
    return base + random.uniform(1.0, 3.5)


def calculate_error_delay(consecutive_errors):
    delay = INITIAL_ERROR_DELAY * (2 ** (consecutive_errors - 1))
    return min(delay, MAX_ERROR_DELAY) + random.uniform(0, 10)


def load_forbidden():
    if not FORBIDDEN_FILE.exists():
        return set()
    return set(
        line.strip()
        for line in FORBIDDEN_FILE.read_text(encoding="utf-8").splitlines()
        if line.strip()
    )


def save_forbidden(game_id):
    FORBIDDEN_FILE.parent.mkdir(parents=True, exist_ok=True)
    with FORBIDDEN_FILE.open("a", encoding="utf-8") as f:
        f.write(game_id + "\n")


# --------------------------------------------------
# STEALTH + CONTEXTO
# --------------------------------------------------

def create_stealth_context(playwright):
    stealth = Stealth()

    context = playwright.chromium.launch_persistent_context(
        user_data_dir=str(USER_DATA_DIR),
        headless=False,
        channel="chrome",
        args=[
            "--disable-blink-features=AutomationControlled",
            "--no-sandbox",
            "--disable-dev-shm-usage",
            "--disable-infobars",
        ],
        ignore_default_args=["--enable-automation"],
        viewport={"width": 1366, "height": 768},
        locale="es-ES",
        timezone_id="Europe/Madrid",
        user_agent=(
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/131.0.0.0 Safari/537.36"
        ),
        extra_http_headers={
            "Accept-Language": "es-ES,es;q=0.9,en;q=0.8",
        },
    )

    stealth.apply_stealth_sync(context)
    page = context.pages[0] if context.pages else context.new_page()
    return context, page


# --------------------------------------------------
# TOKEN DE FIREBASE
# --------------------------------------------------

def get_firebase_token(page):
    token = page.evaluate("""() => {
        return new Promise((resolve) => {
            const request = indexedDB.open('firebaseLocalStorageDb');
            request.onsuccess = function(e) {
                const db = e.target.result;
                const tx = db.transaction('firebaseLocalStorage', 'readonly');
                const store = tx.objectStore('firebaseLocalStorage');
                store.getAll().onsuccess = function(ev) {
                    const data = ev.target.result;
                    if (data && data.length > 0) {
                        resolve(data[0].value.stsTokenManager.accessToken);
                    } else {
                        resolve(null);
                    }
                };
            };
            request.onerror = () => resolve(null);
        });
    }""")
    return token


# --------------------------------------------------
# DESCARGA DIRECTA POR TOKEN
# --------------------------------------------------

def download_game(page, game_id, output_dir, competition="", position="", access_token=None):
    extra = ""
    if competition:
        extra += f"  |  {competition}"
    if position:
        extra += f"  ({position})"

    print(f"\n[DOWNLOAD] {game_id}{extra}")

    if not access_token:
        print("[ERROR] No hay access_token")
        return False

    url = (
        f"https://firebasestorage.googleapis.com/v0/b/"
        f"kifumaster-15cad.firebasestorage.app/o/"
        f"sgfdata%2F{game_id}.sgf?alt=media"
    )

    headers = {
        "Authorization": f"Bearer {access_token}",
        "Origin": "https://kifumaster.org",
        "Referer": "https://kifumaster.org/",
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/131.0.0.0 Safari/537.36"
        ),
    }

    try:
        r = requests.get(url, headers=headers, timeout=30)

        if r.status_code == 403:
            print("[FORBIDDEN] Firebase 403")
            return "forbidden"

        if r.status_code != 200:
            print(f"[ERROR] HTTP {r.status_code}")
            try:
                print(r.text[:300])
            except Exception:
                pass
            return False

        content = r.content
        if not content.lstrip().startswith(b"(;"):
            print("[ERROR] No es un SGF válido")
            return False

        output_file = output_dir / f"{game_id}.sgf"
        output_file.write_bytes(content)
        print(f"[OK] Guardado: {output_file}")
        return True

    except Exception as e:
        print(f"[ERROR] {e}")
        return False


# --------------------------------------------------
# PROCESAR LISTA
# --------------------------------------------------

def process_pending_file(page, pending_file, global_stats, access_token):
    output_dir = pending_file.parent

    game_ids = [
        line.strip()
        for line in pending_file.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.strip().startswith("#")
    ]

    forbidden_ids = load_forbidden()

    print("\n" + "=" * 65)
    print(f"COMPETICIÓN / EDICIÓN: {pending_file.parent.relative_to(ROOT_DIR)}")
    print(f"Partidas en lista: {len(game_ids)}")
    print("=" * 65)

    consecutive_errors = 0
    attempted_games = 0

    for index, game_id in enumerate(game_ids, start=1):
        output_file = output_dir / f"{game_id}.sgf"

        if output_file.exists() and output_file.stat().st_size > 0:
            global_stats["skipped"] += 1
            global_stats["processed"] += 1
            print(f"[SKIP] {game_id} ({index}/{len(game_ids)})")
            continue

        if game_id in forbidden_ids:
            global_stats["skipped"] += 1
            global_stats["processed"] += 1
            print(f"[SKIP FORBIDDEN PREVIO] {game_id}")
            continue

        if attempted_games > 0:
            if consecutive_errors == 0:
                delay = human_delay(BASE_DELAY)
                print(f"[WAIT] {delay:.1f}s")
            else:
                delay = calculate_error_delay(consecutive_errors)
                print(f"[BACKOFF] {consecutive_errors} errores → {delay:.1f}s")
            time.sleep(delay)

        attempted_games += 1
        result = download_game(
            page,
            game_id,
            output_dir,
            competition=str(pending_file.parent.relative_to(ROOT_DIR)),
            position=f"{index}/{len(game_ids)}",
            access_token=access_token,
        )

        global_stats["processed"] += 1
        global_stats["download_attempts"] += 1

        if result is True:
            global_stats["downloaded"] += 1
            consecutive_errors = 0

            if global_stats["downloaded"] % PAUSE_EVERY == 0:
                pause = random.uniform(PAUSE_MIN, PAUSE_MAX)
                print(f"[PAUSA LARGA] {pause:.0f}s...")
                time.sleep(pause)

        elif result == "forbidden":
            global_stats["errors"] += 1
            print(f"[SKIP FORBIDDEN] {game_id}")
            save_forbidden(game_id)
            forbidden_ids.add(game_id)
            # no aumentamos consecutive_errors

        else:
            global_stats["errors"] += 1
            consecutive_errors += 1

        print(
            f"Progreso → Procesadas: {global_stats['processed']} | "
            f"OK: {global_stats['downloaded']} | "
            f"Error: {global_stats['errors']} | "
            f"Omitidas: {global_stats['skipped']}"
        )


# --------------------------------------------------
# MAIN
# --------------------------------------------------

def main():
    pending_files = find_pending_files()
    if not pending_files:
        print("[INFO] No se han encontrado archivos games_pendientes.txt")
        return

    print(f"Archivos de listas encontrados: {len(pending_files)}")
    print(f"Usando perfil: {USER_DATA_DIR}")

    global_stats = {
        "processed": 0,
        "downloaded": 0,
        "errors": 0,
        "skipped": 0,
        "download_attempts": 0,
    }

    USER_DATA_DIR.mkdir(exist_ok=True)

    with sync_playwright() as p:
        context, page = create_stealth_context(p)

        app_check_tokens = []

        def capture_app_check(request):
            try:
                headers = request.all_headers()

                token = (
                    headers.get("x-firebase-appcheck")
                    or headers.get("X-Firebase-AppCheck")
                )

                if token:
                    if token not in app_check_tokens:
                        app_check_tokens.append(token)
                        print("[OK] Token Firebase App Check capturado")
            except Exception:
                pass

        page.on("request", capture_app_check)

        input(
            "\n>>> Haz login si es necesario.\n"
            ">>> Cuando estés logueado y veas la web normal, pulsa Enter...\n"
        )

        # Obtener token
        access_token = get_firebase_token(page)
        if not access_token:
            print("[ERROR] No se pudo obtener el token de Firebase. ¿Estás logueado?")
            context.close()
            return

        print(f"[TEST] Tokens App Check capturados: {len(app_check_tokens)}")

        try:
            for pending_file in pending_files:
                process_pending_file(page, pending_file, global_stats, access_token)
        finally:
            context.close()

    print("\n" + "=" * 65)
    print("DESCARGA FINALIZADA")
    print("=" * 65)
    print(f"Partidas procesadas: {global_stats['processed']}")
    print(f"Descargadas:         {global_stats['downloaded']}")
    print(f"Errores:             {global_stats['errors']}")
    print(f"Omitidas:            {global_stats['skipped']}")
    print("=" * 65)


if __name__ == "__main__":
    main()