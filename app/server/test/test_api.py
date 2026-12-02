import http.client
import json
import sqlite3
import threading
from datetime import date, timedelta
from http.server import HTTPServer

import pytest

import auth as accesso
import management as g
import reservations as r
import room as sala
from owner import api

PASSWORD = "password-di-prova"
OGGI = date.today().isoformat()
SALA = {"configurata": True, "tavoli_totali": 20, "posti_per_tavolo": 4,
        "posti_persi_unione": 2, "tavolo_lunghezza_m": 1, "tavolo_larghezza_m": 1,
        "larghezza_m": 20, "profondita_m": 22, "spazio_m": 0.7, "tavoli_extra": 3,
        "ostacoli": []}


@pytest.fixture(autouse=True)
def ambiente(monkeypatch, tmp_path):
    nuovo = sqlite3.connect(":memory:", check_same_thread=False)
    for (sql,) in r.db.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name='prenotazioni'"):
        nuovo.execute(sql)
    monkeypatch.setattr(r, "db", nuovo)
    g.crea_tabella(nuovo)
    monkeypatch.setattr(accesso, "FILE_PASSWORD", tmp_path / "password.json")
    monkeypatch.setattr(accesso, "ITERAZIONI", 1000)
    accesso.salva(PASSWORD)
    configurazione = tmp_path / "config.json"
    configurazione.write_text(json.dumps({"sala": SALA}))
    monkeypatch.setattr(sala, "FILE_CONFIG", configurazione)
    return configurazione


class Client:
    def __init__(self, porta):
        self.porta, self.gettone = porta, ""

    def chiedi(self, metodo, percorso, dati=None, gettone=None):
        c = http.client.HTTPConnection("127.0.0.1", self.porta, timeout=10)
        intestazioni = {"Content-Type": "application/json"}
        valore = self.gettone if gettone is None else gettone
        if valore:
            intestazioni["Authorization"] = f"Bearer {valore}"
        c.request(metodo, percorso, json.dumps(dati) if dati is not None else None,
                  intestazioni)
        risposta = c.getresponse()
        return risposta.status, json.loads(risposta.read() or b"{}")

    def entra(self, password=PASSWORD):
        stato, dati = self.chiedi("POST", "/api/login", {"password": password})
        self.gettone = dati.get("gettone", "")
        return stato


@pytest.fixture
def client():
    server = HTTPServer(("127.0.0.1", 0), api.crea_gestore(api.Stato()))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield Client(server.server_port)
    server.shutdown()
    server.server_close()


def test_senza_accesso_niente_dati(client):
    for percorso in ("/api/calendario", "/api/storico", "/api/incassi", "/api/sala"):
        assert client.chiedi("GET", percorso)[0] == 401
    assert client.chiedi("POST", "/api/incassi", {"data": OGGI})[0] == 401
    assert client.chiedi("GET", "/api/calendario", gettone="inventato")[0] == 401


def test_password_errata_e_blocco(client):
    for _ in range(api.MAX_TENTATIVI):
        assert client.entra("sbagliata") == 401
    assert client.entra(PASSWORD) == 429  # anche quella giusta aspetta
    assert client.chiedi("GET", "/api/calendario")[0] == 401


def test_calendario(client):
    r.prenota("Rossi", "393331111111", OGGI, "cena", 4, "20:30")
    r.aggiungi_nota(1, "393331111111", "celiaco")
    client.entra()
    stato, dati = client.chiedi("GET", f"/api/calendario?data={OGGI}")
    cena = next(t for t in dati["turni"] if t["turno"] == "cena")
    assert stato == 200 and cena["coperti"] == 4 and cena["liberi"] == 36
    assert cena["prenotazioni"][0] == {
        "orario": "20:30", "nome": "Rossi", "persone": 4, "note": "celiaco",
        "telefono": "393331111111"}
    assert client.chiedi("GET", "/api/calendario?data=boh")[1]["data"] == OGGI


def test_storico_filtri_e_ripristino(client):
    r.prenota("Verdi", "393331111111", OGGI, "cena", 2, "20:00")
    esito = r.prenota("Neri", "393332222222", OGGI, "cena", 3, "21:00")
    codice = int(esito.split("codice ")[1].rstrip("."))
    r.annulla(codice, "393332222222")
    client.entra()
    dati = client.chiedi("GET", "/api/storico")[1]
    assert (dati["attive"], dati["annullate"]) == (1, 1)
    assert {x["nome"] for x in dati["prenotazioni"]} == {"Verdi", "Neri"}
    nomi = lambda q: {x["nome"] for x in client.chiedi("GET", "/api/storico" + q)[1]["prenotazioni"]}
    assert nomi("?stato=attive") == {"Verdi"} and nomi("?stato=annullate") == {"Neri"}
    assert nomi("?cerca=ver") == {"Verdi"} and nomi("?cerca=%25") == set()
    stato, risposta = client.chiedi("POST", "/api/storico/ripristina", {"codice": codice})
    assert stato == 200 and "ripristinata" in risposta["messaggio"]
    assert client.chiedi("POST", "/api/storico/ripristina", {"codice": "x"})[0] == 400
    assert client.chiedi("POST", "/api/storico/ripristina", {"codice": 999})[0] == 400


def test_storico_a_pagine(client):
    for i in range(api.PER_PAGINA + 5):
        r.prenota(f"Cliente{i:03d}", "393331111111", f"2030-01-{i % 28 + 1:02d}",
                  "cena" if i < 28 else "pranzo", 1, "20:00")
    client.entra()
    prima = client.chiedi("GET", "/api/storico")[1]
    seconda = client.chiedi("GET", "/api/storico?p=1")[1]
    assert prima["altre"] and not seconda["altre"]
    assert len(prima["prenotazioni"]) + len(seconda["prenotazioni"]) == api.PER_PAGINA + 5


def test_incassi(client):
    client.entra()
    ieri = (date.today() - timedelta(days=1)).isoformat()
    stato, dati = client.chiedi("POST", "/api/incassi", {"data": ieri, "importo": "1.250,50"})
    assert stato == 200 and "Salvato" in dati["messaggio"] and g.incasso(ieri) == 125050
    elenco = client.chiedi("GET", "/api/incassi")[1]
    assert elenco["totale"] == "1.250,50 €" and elenco["ieri"] == ieri
    assert next(x for x in elenco["giorni"] if x["data"] == ieri)["importo"] == "1.250,50 €"
    assert client.chiedi("POST", "/api/incassi", {"data": ieri, "importo": "abc"})[0] == 400
    assert client.chiedi("POST", "/api/incassi", {"data": "x", "importo": "1"})[0] == 400
    futuro = (date.today() + timedelta(days=2)).isoformat()
    assert "futuro" in client.chiedi("POST", "/api/incassi", {"data": futuro, "importo": "1"})[1]["errore"]


def test_sala_con_pianta(client):
    r.prenota("Isco", "393331111111", OGGI, "cena", 8, "20:00")
    client.entra()
    stato, dati = client.chiedi("GET", f"/api/sala?data={OGGI}&turno=cena")
    d = dati["disposizione"]
    assert stato == 200 and d["svg"].startswith("<svg") and d["extra"] == 3
    assert d["gruppi"][0]["nome"] == "Isco" and d["gruppi"][0]["tavoli"] == 3
    assert "Isco" not in d["svg"]  # il disegno non contiene dati dei clienti


def test_impostazioni_sala(client, ambiente):
    client.entra()
    dati = client.chiedi("GET", "/api/sala/impostazioni")[1]
    assert {c["chiave"] for c in dati["campi"]} >= {"tavoli_totali", "larghezza_m"}
    modulo = {c["chiave"]: c["valore"] for c in dati["campi"]}
    assert client.chiedi("POST", "/api/sala/impostazioni",
                         dict(modulo, tavoli_totali="24", profondita_m="12,5"))[0] == 200
    salvate = json.loads(ambiente.read_text())["sala"]
    assert salvate["tavoli_totali"] == 24 and salvate["profondita_m"] == 12.5
    stato, errore = client.chiedi("POST", "/api/sala/impostazioni",
                                  dict(modulo, tavoli_totali="abc"))
    assert stato == 400 and errore["errori"]
    assert json.loads(ambiente.read_text())["sala"]["tavoli_totali"] == 24


def test_esci_chiude_la_sessione(client):
    client.entra()
    assert client.chiedi("POST", "/api/esci", {})[0] == 200
    assert client.chiedi("GET", "/api/calendario")[0] == 401
    assert client.chiedi("GET", "/api/non-esiste", gettone="x")[0] == 401


def test_percorso_sconosciuto_e_corpo_non_valido(client):
    client.entra()
    assert client.chiedi("GET", "/api/non-esiste")[0] == 404
    c = http.client.HTTPConnection("127.0.0.1", client.porta, timeout=10)
    c.request("POST", "/api/login", "non json", {"Content-Length": "8"})
    assert c.getresponse().status == 400
