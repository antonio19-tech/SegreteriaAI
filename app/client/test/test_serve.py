import http.client
import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))
import serve  # noqa: E402


class ServerFinto(BaseHTTPRequestHandler):
    visti = []

    def risposta(self):
        lunghezza = int(self.headers.get("Content-Length", "0"))
        corpo = self.rfile.read(lunghezza).decode()
        ServerFinto.visti.append((self.command, self.path,
                                  self.headers.get("Authorization"), corpo))
        codice = 401 if self.path == "/api/privato" else 200
        dati = json.dumps({"ok": codice == 200}).encode()
        self.send_response(codice)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(dati)))
        self.end_headers()
        self.wfile.write(dati)

    do_GET = do_POST = risposta

    def log_message(self, *args):
        pass


def avvia(gestore):
    server = HTTPServer(("127.0.0.1", 0), gestore)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


@pytest.fixture
def porta():
    ServerFinto.visti.clear()
    api = avvia(ServerFinto)
    client = avvia(serve.crea_gestore(f"http://127.0.0.1:{api.server_port}"))
    yield client.server_port
    for s in (api, client):
        s.shutdown()
        s.server_close()


def chiedi(porta, metodo, percorso, corpo=None, intestazioni=None):
    c = http.client.HTTPConnection("127.0.0.1", porta, timeout=10)
    c.request(metodo, percorso, corpo, intestazioni or {})
    r = c.getresponse()
    return r.status, r.read(), r


def test_pagine_pubbliche_con_intestazioni_di_sicurezza(porta):
    for percorso in ("/", "/app.js", "/style.css", "/manifest.json"):
        stato, corpo, risposta = chiedi(porta, "GET", percorso)
        assert stato == 200 and corpo
        assert "default-src 'none'" in risposta.getheader("Content-Security-Policy")
    assert b"<script src=\"app.js\">" in chiedi(porta, "GET", "/")[1]


def test_solo_i_file_pubblici(porta):
    for percorso in ("/serve.py", "/../server/config.json", "/test/test_serve.py",
                     "/%2e%2e/serve.py", "/index.html"):
        assert chiedi(porta, "GET", percorso)[0] == 404


def test_inoltra_le_richieste_con_la_chiave(porta):
    stato, corpo, _ = chiedi(porta, "POST", "/api/incassi?x=1", '{"importo":"5"}',
                             {"Authorization": "Bearer abc", "Content-Type": "application/json",
                              "Cookie": "non-inoltrato=1"})
    assert stato == 200 and json.loads(corpo) == {"ok": True}
    assert ServerFinto.visti == [("POST", "/api/incassi?x=1", "Bearer abc", '{"importo":"5"}')]
    assert chiedi(porta, "GET", "/api/privato")[0] == 401  # gli errori passano così come sono
    assert chiedi(porta, "POST", "/altro", "x")[0] == 404


def test_server_spento():
    client = avvia(serve.crea_gestore("http://127.0.0.1:9"))
    try:
        stato, corpo, _ = chiedi(client.server_port, "GET", "/api/calendario")
        assert stato == 502 and "non risponde" in json.loads(corpo)["errore"]
    finally:
        client.shutdown()
        client.server_close()
