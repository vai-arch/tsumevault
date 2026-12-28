import argparse
import time
import random
from datetime import datetime
from pathlib import Path

import requests
from playwright.sync_api import sync_playwright
from playwright_stealth import Stealth


# --------------------------------------------------
# CONFIGURACIÓN
# --------------------------------------------------

ROOT_DIR = Path(__file__).resolve().parent
LIST_DIR = ROOT_DIR / "data" / "lists"
USER_DATA_DIR = ROOT_DIR / "browser_profile_test2"
FORBIDDEN_FILE = ROOT_DIR / "data" / "forbidden_games.txt"

BASE_DELAY = 3
INITIAL_ERROR_DELAY = 20
MAX_ERROR_DELAY = 900
TIMEOUT = 60

PAUSE_EVERY = 50
PAUSE_MIN = 40
PAUSE_MAX = 60

RESTART_EVERY = 300  # Se conserva de la versión anterior.

# Cada cuántas descargas exitosas se renuevan las credenciales.
RENEW_EVERY = 100

# URL que fuerza peticiones Firebase App Check al abrirse.
APP_URL = "https://kifumaster.org"


# --------------------------------------------------
# UTILIDADES
# --------------------------------------------------
def find_pending_files():
    pending_files = []

    if not LIST_DIR.exists():
        print(f"[ERROR] No existe la carpeta: {LIST_DIR}")
        return pending_files

    # Buscar todos los games_pendientes.txt, a cualquier profundidad.
    for pending_file in sorted(LIST_DIR.rglob("games_pendientes.txt")):
        # Excluir cualquier ruta que contenga una carpeta "otros-".
        relative_parts = pending_file.relative_to(LIST_DIR).parts

        if any(part.lower().startswith("otros-") for part in relative_parts):
            continue

        pending_files.append(pending_file)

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


def safe_close(context):
    """Evita mostrar una excepción secundaria si Chrome/Playwright ya se cerró."""
    if context is not None:
        try:
            context.close()
        except Exception:
            pass


# --------------------------------------------------
# CHROME + CAPTURA DE TOKENS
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
        extra_http_headers={
            "Accept-Language": "es-ES,es;q=0.9,en;q=0.8",
        },
    )

    stealth.apply_stealth_sync(context)

    page = context.pages[0] if context.pages else context.new_page()
    print("USER AGENT:", page.evaluate("navigator.userAgent"))
    print("PLATFORM:", page.evaluate("navigator.platform"))

    return context, page


def get_firebase_token(page):
    """Obtiene el accessToken de Firebase Authentication desde IndexedDB."""
    try:
        token = page.evaluate("""() => {
            return new Promise((resolve) => {
                const request = indexedDB.open('firebaseLocalStorageDb');

                request.onsuccess = function(e) {
                    const db = e.target.result;

                    if (!db.objectStoreNames.contains('firebaseLocalStorage')) {
                        resolve(null);
                        return;
                    }

                    const tx = db.transaction('firebaseLocalStorage', 'readonly');
                    const store = tx.objectStore('firebaseLocalStorage');

                    store.getAll().onsuccess = function(ev) {
                        const data = ev.target.result;

                        if (data && data.length > 0) {
                            const entry = data.find(
                                item => item.value &&
                                        item.value.stsTokenManager &&
                                        item.value.stsTokenManager.accessToken
                            );

                            resolve(
                                entry
                                    ? entry.value.stsTokenManager.accessToken
                                    : null
                            );
                        } else {
                            resolve(null);
                        }
                    };

                    tx.onerror = () => resolve(null);
                };

                request.onerror = () => resolve(null);
            });
        }""")

        return token

    except Exception as e:
        print(f"[WARN] No se pudo leer el token de autenticación: {e}")
        return None


def install_app_check_capture(page):
    """
    Captura el encabezado X-Firebase-AppCheck de las peticiones reales
    que realiza la página en Chrome.

    No imprime ni guarda el valor del token en disco.
    """
    state = {
        "token": None,
        "captured_at": None,
        "count": 0,
    }

    def capture_app_check(request):
        try:
            headers = request.all_headers()

            token = (
                headers.get("x-firebase-appcheck")
                or headers.get("X-Firebase-AppCheck")
            )

            if token:
                print(
                    "[APP CHECK SOURCE]",
                    request.method,
                    request.url.split("?")[0],
                    "length:", len(token),
                    "jwt_segments:", len(token.split(".")),
                    "jwt_prefix:", token.startswith("eyJ"),
                )
                is_new = token != state["token"]

                state["token"] = token
                state["captured_at"] = datetime.now()
                state["count"] += 1

                if is_new:
                    print("[OK] Token Firebase App Check capturado/actualizado")

        except Exception:
            # Algunas peticiones pueden desaparecer mientras Chrome navega.
            pass


    def capture_response(response):
        try:
            request = response.request
            headers = request.all_headers()
            token = headers.get("x-firebase-appcheck")

            if token:
                print(
                    "[APP CHECK RESPONSE]",
                    request.method,
                    request.url.split("?")[0],
                    "status:", response.status,
                    "length:", len(token),
                )
                print(
                    "[APP CHECK FORMAT]",
                    "length:", len(token),
                    "segments:", len(token.split(".")),
                    "url:", request.url.split("?")[0],
                )
        except Exception:
            pass
        
    page.on("request", capture_app_check)
    
    page.on("response", capture_response)

    return state


# --------------------------------------------------
# RENOVACIÓN DE CREDENCIALES
# --------------------------------------------------

def renew_credentials(page, app_check_state):
    """
    Renueva el access_token (releer IndexedDB tras renovación silenciosa
    del SDK de Firebase) y fuerza peticiones Firebase para obtener un
    App Check token fresco.

    Devuelve el nuevo access_token, o None si no se pudo obtener.
    """
    print("\n[RENEW] Renovando credenciales...")

    token_before = app_check_state["count"]

    # Recargar la página fuerza al SDK de Firebase a renovar el JWT
    # silenciosamente y dispara peticiones con el App Check token.
    try:
        page.reload(wait_until="domcontentloaded", timeout=30_000)
    except Exception as e:
        print(f"[WARN] Error al recargar la página: {e}")

    # Dar unos segundos para que las peticiones con App Check se lancen.
    time.sleep(5)

    # Leer el access_token fresco desde IndexedDB.
    new_access_token = get_firebase_token(page)

    if new_access_token:
        print("[RENEW] access_token renovado correctamente")
    else:
        print("[WARN] No se pudo releer el access_token")

    new_app_check_count = app_check_state["count"]
    if new_app_check_count > token_before:
        print(
            f"[RENEW] App Check actualizado "
            f"({new_app_check_count - token_before} nuevas capturas)"
        )
    else:
        # Si no llegaron peticiones con App Check, navegar a la app y esperar.
        print("[RENEW] App Check no actualizado aún; navegando a la app...")
        try:
            page.goto(APP_URL, wait_until="domcontentloaded", timeout=30_000)
            time.sleep(8)
        except Exception as e:
            print(f"[WARN] Error al navegar: {e}")

        if app_check_state["count"] > new_app_check_count:
            print("[RENEW] App Check actualizado tras navegación")
        else:
            print("[WARN] No se obtuvo App Check fresco en este ciclo")

    return new_access_token


# --------------------------------------------------
# DESCARGA DIRECTA POR FIREBASE
# --------------------------------------------------

def download_game(
    page,
    game_id,
    output_dir,
    competition="",
    position="",
    access_token=None,
    app_check_token=None,
):
    extra = ""

    if competition:
        extra += f"  |  {competition}"

    if position:
        extra += f"  ({position})"

    print(f"\n[DOWNLOAD] {game_id}{extra}")

    if not access_token:
        print("[ERROR] No hay access_token de Firebase Authentication")
        input("Pulsa Enter para cerrar el navegador...")
        return False

    if not app_check_token:
        print("[ERROR] No hay token Firebase App Check")
        return False

    url = (
        "https://firebasestorage.googleapis.com/v0/b/"
        "kifumaster-15cad.firebasestorage.app/o/"
        f"sgfdata%2F{game_id}.sgf?alt=media"
    )

    headers = {
        "Authorization": f"Bearer {access_token}",
        "X-Firebase-AppCheck": app_check_token,
        "Origin": "https://kifumaster.org",
        "Referer": "https://kifumaster.org/",
        
    }

    try:
        response = requests.get(
            url,
            headers=headers,
            timeout=TIMEOUT,
        )

        if response.status_code == 401:
            print("[AUTH ERROR] Firebase HTTP 401")

            try:
                print(response.text[:500])
            except Exception:
                pass

            print(
                "[STOP] Firebase rechaza la autenticación/App Check. "
                "Se detendrá el proceso para no repetir errores."
            )
            return "auth_error"

        if response.status_code == 403:
            print("[FORBIDDEN] Firebase 403")
            return "forbidden"

        if response.status_code != 200:
            print(f"[ERROR] HTTP {response.status_code}")

            try:
                print(response.text[:300])
            except Exception:
                pass

            return False

        content = response.content

        if not content.lstrip().startswith(b"(;"):
            print("[ERROR] La respuesta no es un SGF válido")
            return False

        output_file = output_dir / f"{game_id}.sgf"
        output_file.write_bytes(content)

        print(f"[OK] Guardado: {output_file}")

        return True

    except requests.RequestException as e:
        print(f"[ERROR] Error de conexión: {e}")
        return False

    except Exception as e:
        print(f"[ERROR] {e}")
        return False


# --------------------------------------------------
# PROCESAR LISTA
# --------------------------------------------------

def process_pending_file(
    page,
    pending_file,
    global_stats,
    access_token_ref,   # dict {"token": str} para poder actualizarlo in-place
    app_check_state,
):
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

        if global_stats["auth_failed"]:
            break

        output_file = output_dir / f"{game_id}.sgf"

        if output_file.exists() and output_file.stat().st_size > 0:
            global_stats["skipped"] += 1
            global_stats["processed"] += 1
            # print(f"[SKIP] {game_id} ({index}/{len(game_ids)})")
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
                # delay = calculate_error_delay(consecutive_errors)
                delay = human_delay(BASE_DELAY)
                print(f"[BACKOFF] {consecutive_errors} errores → {delay:.1f}s")

            time.sleep(delay)

        attempted_games += 1

        # Renovar credenciales si toca.
        if (
            global_stats["downloaded"] > 0
            and global_stats["downloaded"] % RENEW_EVERY == 0
            and global_stats.get("last_renew_at") != global_stats["downloaded"]
        ):
            global_stats["last_renew_at"] = global_stats["downloaded"]
            new_token = renew_credentials(page, app_check_state)
            if new_token:
                access_token_ref["token"] = new_token
            elif not app_check_state["token"]:
                print("[AUTH ERROR] No hay credenciales tras renovar")
                global_stats["auth_failed"] = True
                break

        # Utilizamos siempre el último token App Check capturado por Chrome.
        app_check_token = app_check_state["token"]

        if not app_check_token:
            print("[AUTH ERROR] No hay token App Check disponible")
            global_stats["auth_failed"] = True
            break

        result = download_game(
            page,
            game_id,
            output_dir,
            competition=str(pending_file.parent.relative_to(ROOT_DIR)),
            position=f"{index}/{len(game_ids)}",
            access_token=access_token_ref["token"],
            app_check_token=app_check_token,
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

        elif result == "auth_error":
            global_stats["errors"] += 1
            global_stats["auth_failed"] = True
            break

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
    global LIST_DIR

    parser = argparse.ArgumentParser(
        description="Descarga partidas SGF pendientes de KifuMaster."
    )
    parser.add_argument(
        "folder",
        nargs="?",
        help="Subcarpeta opcional dentro de data/lists (por ejemplo: insead).",
    )
    args = parser.parse_args()

    LIST_DIR = ROOT_DIR / "data" / "lists"
    if args.folder:
        LIST_DIR = LIST_DIR / args.folder

    print(f"[INFO] Carpeta de listas: {LIST_DIR}")
    pending_files = find_pending_files()

    if not pending_files:
        print("[INFO] No se han encontrado archivos games_pendientes.txt")
        return

    print(f"Archivos de listas encontrados: {len(pending_files)}")
    print(f"Usando perfil: {USER_DATA_DIR}")
    print(f"Renovación de credenciales cada {RENEW_EVERY} descargas exitosas")

    global_stats = {
        "processed": 0,
        "downloaded": 0,
        "errors": 0,
        "skipped": 0,
        "download_attempts": 0,
        "auth_failed": False,
        "last_renew_at": -1,
    }

    USER_DATA_DIR.mkdir(exist_ok=True)

    context = None

    try:
        with sync_playwright() as playwright:
            context, page = create_stealth_context(playwright)

            # Instalar el capturador antes de cargar la web.
            app_check_state = install_app_check_capture(page)

            page.goto(
                APP_URL,
                wait_until="domcontentloaded",
            )

            input(
                "\n>>> Haz login si es necesario.\n"
                ">>> Abre una partida de KifuMaster si hace falta para "
                "generar peticiones Firebase.\n"
                ">>> Cuando estés logueado y veas la web normal, pulsa Enter...\n"
            )

            # Leer el token de autenticación después del login.
            access_token = get_firebase_token(page)

            if not access_token:
                print(
                    "[ERROR] No se pudo obtener el token de Firebase "
                    "Authentication. ¿Estás logueado?"
                )
                input("Pulsa Enter para cerrar el navegador...")
                return

            print("[OK] Token Firebase Authentication obtenido")

            # Envolver el token en un dict para poder actualizarlo desde las
            # funciones internas sin necesidad de variables globales.
            access_token_ref = {"token": access_token}

            if not app_check_state["token"]:
                input(
                    "\n[AVISO] Todavía no se ha capturado App Check.\n"
                    ">>> Abre una partida en Chrome, espera unos segundos "
                    "y pulsa Enter...\n"
                )

            print(
                "[TEST] Capturas App Check: "
                f"{app_check_state['count']}"
            )

            if not app_check_state["token"]:
                print(
                    "[ERROR] No se ha podido capturar ningún token App Check. "
                    "No se iniciarán las descargas."
                )
                return

            print("[OK] Token Firebase App Check disponible")
            print("[INFO] Se probará la primera descarga.")
            print("[INFO] Si Firebase devuelve HTTP 401, el proceso se detendrá.")

            for pending_file in pending_files:
                if global_stats["auth_failed"]:
                    break

                process_pending_file(
                    page,
                    pending_file,
                    global_stats,
                    access_token_ref,
                    app_check_state,
                )

    except KeyboardInterrupt:
        print("\n[INFO] Interrumpido por el usuario.")

    finally:
        safe_close(context)

    print("\n" + "=" * 65)
    print("DESCARGA FINALIZADA")
    print("=" * 65)
    print(f"Partidas procesadas: {global_stats['processed']}")
    print(f"Descargadas:         {global_stats['downloaded']}")
    print(f"Errores:             {global_stats['errors']}")
    print(f"Omitidas:            {global_stats['skipped']}")

    if global_stats["auth_failed"]:
        print(
            "\n[AVISO] Proceso detenido por un error de autenticación. "
            "No se han seguido intentando descargas."
        )

    print("=" * 65)


if __name__ == "__main__":
    main()
