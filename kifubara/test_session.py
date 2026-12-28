
import requests

url = "https://kifubara.app/games/971263b8-22b1-4686-88b5-dc9bc5534607/sgf"

session = requests.Session()
response = session.get(url, timeout=30)

print("Status:", response.status_code)
print("Content-Type:", response.headers.get("Content-Type"))
print("Content-Length:", len(response.content))
print("Primeros bytes:", repr(response.content[:150]))

if response.status_code == 200 and (
    response.content.startswith(b"(;")
    or response.content.startswith(b"\xef\xbb\xbf(;")
):
    print("Parece un SGF válido.")
else:
    print("No parece un SGF válido o requiere autenticación.")
