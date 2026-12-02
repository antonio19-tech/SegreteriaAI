"""Client dell'area proprietario: serve le pagine e le collega al server.

    python serve.py           solo su questo PC
    python serve.py rete      anche dal telefono, sullo stesso Wi-Fi

Il browser parla solo con questo programma: le richieste che iniziano con /api
vengono inoltrate al server del proprietario (run_api.py), che resta
raggiungibile soltanto da questo PC.
"""
import json
import os
import socket
import sys
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

PORTA = 8080
URL_SERVER = os.environ.get("AGENTEAI_API", "http://127.0.0.1:8081")
CARTELLA = Path(__file__).parent
# Solo questi file sono pubblici: niente altro della cartella si può leggere
FILE = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/style.css": ("style.css", "text/css; charset=utf-8"),
    "/manifest.json": ("manifest.json", "application/manifest+json"),
}
INTESTAZIONI = {
    "Content-Security-Policy": "default-src 'none'; script-src 'self'; style-src 'self'; "
                               "connect-src 'self'; img-src 'self' data:; "
                               "manifest-src 'self'; base-uri 'none'; form-action 'none'; "
                               "frame-ancestors 'none'",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Cache-Control": "no-store",
}
MAX_CORPO = 20_000


def crea_gestore(url_server: str):
    class Gestore(BaseHTTPRequestHandler):
        timeout = 20

        def invia(self, codice: int, corpo: bytes, tipo: str):
            self.send_response(codice)
            self.send_header("Content-Type", tipo)
            self.send_header("Content-Length", str(len(corpo)))
            for nome, valore in INTESTAZIONI.items():
                self.send_header(nome, valore)
            self.end_headers()
            self.wfile.write(corpo)

        def errore(self, codice: int, testo: str):
            self.invia(codice, json.dumps({"errore": testo}).encode(),
                       "application/json; charset=utf-8")

        def inoltra(self, metodo: str):
            corpo = None
            if metodo == "POST":
                try:
                    lunghezza = int(self.headers.get("Content-Length", "0"))
                except ValueError:
                    return self.errore(400, "Richiesta non valida.")
                if not 0 <= lunghezza <= MAX_CORPO:
                    return self.errore(413, "Richiesta troppo grande.")
                corpo = self.rfile.read(lunghezza)
            richiesta = urllib.request.Request(url_server + self.path, data=corpo, method=metodo)
            for nome in ("Authorization", "Content-Type"):
                if self.headers.get(nome):
                    richiesta.add_header(nome, self.headers[nome])
            try:
                with urllib.request.urlopen(richiesta, timeout=15) as risposta:
                    codice, dati, tipo = risposta.status, risposta.read(), risposta.headers
            except urllib.error.HTTPError as e:
                codice, dati, tipo = e.code, e.read(), e.headers
            except OSError:
                return self.errore(502, "Il server non risponde.")
            self.invia(codice, dati, tipo.get("Content-Type", "application/json"))

        def do_GET(self):
            percorso = self.path.split("?")[0]
            if percorso.startswith("/api/"):
                return self.inoltra("GET")
            if percorso not in FILE:
                return self.errore(404, "Non trovato.")
            nome, tipo = FILE[percorso]
            self.invia(200, (CARTELLA / nome).read_bytes(), tipo)

        def do_POST(self):
            if self.path.split("?")[0].startswith("/api/"):
                return self.inoltra("POST")
            self.errore(404, "Non trovato.")

        def log_message(self, *args):
            pass

    return Gestore


def indirizzo_rete() -> str:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("10.255.255.255", 1))  # non invia nulla
            return s.getsockname()[0]
    except OSError:
        return "indirizzo-del-pc"


def main():
    in_rete = sys.argv[1:] == ["rete"]
    server = ThreadingHTTPServer(("0.0.0.0" if in_rete else "127.0.0.1", PORTA),
                                 crea_gestore(URL_SERVER))
    if in_rete:
        print(f"Dal telefono (stesso Wi-Fi): http://{indirizzo_rete()}:{PORTA}")
        print("Attenzione: sulla rete locale la password viaggia senza cifratura.")
    print(f"Su questo PC: http://127.0.0.1:{PORTA}  (Ctrl+C per fermare)")
    print(f"Server collegato: {URL_SERVER} (deve essere acceso: python run_api.py)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nChiusura.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
