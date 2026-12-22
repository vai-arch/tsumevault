
import csv
import random
import time
from pathlib import Path

import requests

# Configuración
BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"

CSV_FILE = DATA_DIR / "fotos_faltan.csv"
OUTPUT_DIR = DATA_DIR / "fotos"
DELAY_MIN = 5
DELAY_MAX = 10

def main():
    OUTPUT_DIR.mkdir(exist_ok=True)

    with CSV_FILE.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.reader(f, delimiter=";")
        next(reader, None)  # Saltar cabecera
        rows = list(reader)

    total = len(rows)
    downloaded = 0
    skipped = 0
    errors = 0

    session = requests.Session()
    session.headers.update({
        "User-Agent": "Mozilla/5.0"
    })

    for index, row in enumerate(rows, start=1):
        if len(row) < 2:
            print(f"[{index}/{total}] Fila incompleta. Omitida.")
            errors += 1
            continue

        filename = row[0].strip()
        url = row[1].strip()

        if not filename or not url:
            print(f"[{index}/{total}] Nombre o URL vacío. Omitida.")
            errors += 1
            continue

        destination = OUTPUT_DIR / Path(filename).name

        if destination.exists():
            print(f"[{index}/{total}] Ya existe: {destination.name}")
            skipped += 1
            continue

        if index > 1:
            delay = random.uniform(DELAY_MIN, DELAY_MAX)
            print(f"  Esperando {delay:.1f} segundos...")
            time.sleep(delay)

        try:
            response = session.get(url, timeout=30)
            response.raise_for_status()

            destination.write_bytes(response.content)

            print(f"[{index}/{total}] Descargada: {destination.name}")
            downloaded += 1

        except Exception as e:
            print(f"[{index}/{total}] ERROR {filename}: {e}")
            errors += 1

    session.close()

    print("\n--- RESUMEN ---")
    print(f"Total:       {total}")
    print(f"Descargadas: {downloaded}")
    print(f"Existentes:  {skipped}")
    print(f"Errores:     {errors}")


if __name__ == "__main__":
    main()
