
import browser_cookie3
import requests

URL = "https://kifubara.app/games/971263b8-22b1-4686-88b5-dc9bc5534607/sgf"

cookies = browser_cookie3.chrome(
    cookie_file=r"C:\Users\victor.diaz\AppData\Local\Google\Chrome\User Data\Profile 12\Network\Cookies",
    domain_name="kifubara.app"
)

cookie_list = list(cookies)

print("Cookies encontradas:", len(cookie_list))

session = requests.Session()
session.cookies.update(cookie_list)

response = session.get(URL, timeout=30)

print("HTTP:", response.status_code)
print("Content-Type:", response.headers.get("Content-Type"))
print("Tamaño:", len(response.content))
print("Primeros bytes:", repr(response.content[:80]))

if response.content.lstrip().startswith(b"(;"):
    print("ÉXITO: SGF recibido correctamente.")
else:
    print("La respuesta no parece un SGF.")
