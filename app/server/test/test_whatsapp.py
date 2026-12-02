import hashlib
import hmac
import json
import queue
import threading
import urllib.error
import urllib.request
from datetime import date, datetime, timedelta
from http.server import ThreadingHTTPServer
from types import SimpleNamespace

import pytest

import reservations as r
from customer import whatsapp as w
from customer import agent as agente
from customer import conversations as conv

CHIAVI = {"token": "t", "phone_number_id": "111", "app_secret": "segreto",
          "verify_token": "verifica", "versione_api": "v26.0"}
ANNA, LUCA = "393331111111", "393332222222"


def giorno_aperto() -> str:
    g = date.today() + timedelta(days=2)
    while agente.errore_input(g.isoformat(), "cena", "20:30"):
        g += timedelta(days=1)
    return g.isoformat()


@pytest.fixture(autouse=True)
def db_vuoto(monkeypatch, tmp_path):
    import sqlite3
    nuovo = sqlite3.connect(":memory:")
    for (sql,) in r.db.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name='prenotazioni'"):
        nuovo.execute(sql)
    monkeypatch.setattr(r, "db", nuovo)
    monkeypatch.setattr(agente, "CARTELLA", tmp_path)


def finto_modello(monkeypatch, *risposte):
    """Ogni risposta è un testo oppure (strumento, argomenti)."""
    coda = list(risposte)

    def chat(**_):
        voce = coda.pop(0)
        chiamate, testo = None, voce
        if isinstance(voce, tuple):
            funzione = SimpleNamespace(name=voce[0], arguments=dict(voce[1]))
            chiamate, testo = [SimpleNamespace(function=funzione)], ""
        messaggio = ({"role": "assistant", "content": testo} if not chiamate
                     else SimpleNamespace(content=testo, tool_calls=chiamate))
        if not chiamate:
            messaggio = SimpleNamespace(content=testo, tool_calls=None)
        return SimpleNamespace(message=messaggio)

    monkeypatch.setattr(agente, "chat", chat)
    return coda


def quante() -> int:
    return r.db.execute(
        "SELECT COUNT(*) FROM prenotazioni WHERE annullata_il = ''").fetchone()[0]


def prenotazione(giorno):
    return ("prenota", {"cognome": "Rossi", "data": giorno,
                        "orario": "20:30", "persone": 4})


def test_prenota_solo_dopo_si(monkeypatch):
    finto_modello(monkeypatch, prenotazione(giorno_aperto()))
    s = conv.Segreteria()
    domanda = s.rispondi(ANNA, "Sono Rossi, prenoti alle 20:30 per 4")
    assert "SÌ" in domanda and quante() == 0
    assert s.rispondi(ANNA, "Sì!") == "Prenotazione confermata a nome Rossi."
    assert quante() == 1
    assert r.db.execute("SELECT telefono FROM prenotazioni").fetchone()[0] == ANNA


def test_no_non_esegue_e_si_successivo_non_ripete(monkeypatch):
    finto_modello(monkeypatch, prenotazione(giorno_aperto()), "Come posso aiutarla?")
    s = conv.Segreteria()
    s.rispondi(ANNA, "Sono Rossi, prenoti alle 20:30 per 4")
    assert "non ho eseguito" in s.rispondi(ANNA, "no")
    s.rispondi(ANNA, "si")
    assert quante() == 0


def test_conferma_di_un_altro_numero_non_vale(monkeypatch):
    finto_modello(monkeypatch, prenotazione(giorno_aperto()), "Come posso aiutarla?")
    s = conv.Segreteria()
    s.rispondi(ANNA, "Sono Rossi, prenoti alle 20:30 per 4")
    s.rispondi(LUCA, "si")
    assert quante() == 0


def test_conferma_scaduta(monkeypatch):
    finto_modello(monkeypatch, prenotazione(giorno_aperto()))
    s = conv.Segreteria()
    s.rispondi(ANNA, "Sono Rossi, prenoti alle 20:30 per 4")
    s.conversazioni[ANNA].scadenza = datetime.now() - timedelta(seconds=1)
    assert "troppo tempo" in s.rispondi(ANNA, "si")
    assert quante() == 0


def test_annulla_solo_con_il_proprio_numero(monkeypatch):
    giorno = giorno_aperto()
    r.prenota("Rossi", ANNA, giorno, "cena", 4, "20:30")
    finto_modello(monkeypatch, ("annulla", {"cognome": "Rossi"}),
                  "Prenotazione non trovata.", ("annulla", {"cognome": "Rossi"}))
    s = conv.Segreteria()
    assert "non trovata" in s.rispondi(LUCA, "Annulli la prenotazione Rossi")
    assert quante() == 1
    assert "CANCELLATA" in s.rispondi(ANNA, "Annulli la prenotazione Rossi")
    assert quante() == 1
    assert s.rispondi(ANNA, "confermo") == "Prenotazione annullata."
    assert quante() == 0
    assert agente.TELEFONO.get() == "3330000000"


def test_altro_messaggio_scarta_l_attesa(monkeypatch):
    finto_modello(monkeypatch, prenotazione(giorno_aperto()),
                  "Il parcheggio è vicino.", "Come posso aiutarla?")
    s = conv.Segreteria()
    s.rispondi(ANNA, "Sono Rossi, prenoti alle 20:30 per 4")
    s.rispondi(ANNA, "dove parcheggio?")
    s.rispondi(ANNA, "si")
    assert quante() == 0


def test_prenotazione_impossibile_non_chiede_conferma(monkeypatch):
    giorno = giorno_aperto()
    finto_modello(monkeypatch,
                  ("prenota", {"cognome": "Rossi", "data": giorno,
                               "orario": "20:30", "persone": 500}),
                  "Non ci sono posti.")
    s = conv.Segreteria()
    assert s.rispondi(ANNA, "Sono Rossi, siamo 500") == "Non ci sono posti."
    assert s.conversazioni[ANNA].attesa is None


def corpo_meta(testo="ciao", numero=ANNA, codice="wamid.1", destinatario="111"):
    m = {"id": codice, "type": "text", "text": {"body": testo},
         "from_user_id": "IT.123"}
    if numero:
        m["from"] = numero
    return {"entry": [{"changes": [{"value": {
        "metadata": {"phone_number_id": destinatario}, "messages": [m]}}]}]}


def test_estrazione():
    assert w.estrai_messaggi(corpo_meta(), "111")[0]["telefono"] == ANNA
    assert w.estrai_messaggi(corpo_meta(destinatario="999"), "111") == []
    assert w.estrai_messaggi({"entry": "x"}, "111") == []
    senza = w.estrai_messaggi(corpo_meta(numero=None), "111")[0]
    assert w.elabora(None, senza) == w.SENZA_NUMERO


def test_webhook_firma_verifica_doppioni():
    coda = queue.Queue()
    server = ThreadingHTTPServer(("127.0.0.1", 0), w.crea_gestore(CHIAVI, coda))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_port}/webhook"
    apri = urllib.request.build_opener(urllib.request.ProxyHandler({})).open
    try:
        ok = apri(base + "?hub.mode=subscribe&hub.verify_token=verifica&hub.challenge=42")
        assert ok.read() == b"42"
        with pytest.raises(urllib.error.HTTPError):
            apri(base + "?hub.mode=subscribe&hub.verify_token=x&hub.challenge=42")
        corpo = json.dumps(corpo_meta()).encode()
        firma = "sha256=" + hmac.new(b"segreto", corpo, hashlib.sha256).hexdigest()

        def invia(f):
            return apri(urllib.request.Request(
                base, data=corpo, headers={"X-Hub-Signature-256": f}))

        with pytest.raises(urllib.error.HTTPError):
            invia("sha256=falsa")
        assert coda.empty()
        assert invia(firma).status == 200
        assert invia(firma).status == 200
        assert coda.qsize() == 1
    finally:
        server.shutdown()
        server.server_close()


def test_chiavi_mancanti_creano_il_modello(tmp_path):
    file = tmp_path / "whatsapp.json"
    with pytest.raises(SystemExit):
        w.leggi_chiavi(file)
    with pytest.raises(SystemExit):
        w.leggi_chiavi(file)
    assert len(json.loads(file.read_text())["verify_token"]) > 20


def test_risposte_dirette_senza_seconda_chiamata(monkeypatch):
    coda = finto_modello(monkeypatch, ("info_ristorante", {"argomento": "parcheggio"}))
    assert conv.Segreteria().rispondi(ANNA, "dove parcheggio?") == \
        agente.INFO["parcheggio"]
    assert coda == []  # nessuna seconda chiamata: sarebbe finita la lista


def test_dettagli_diretti_e_formattati(monkeypatch):
    giorno = giorno_aperto()
    r.prenota("Rossi", ANNA, giorno, "cena", 4, "20:30")
    finto_modello(monkeypatch, ("dettagli", {"cognome": "Rossi"}))
    testo = conv.Segreteria().rispondi(ANNA, "Sono Rossi, che dati ha?")
    anno, mese, g = giorno.split("-")
    assert testo == (f"Prenotazione a nome Rossi: {g}/{mese}/{anno} alle 20:30, "
                     "4 persone. Note: nessuna.")


def test_errori_li_spiega_il_modello(monkeypatch):
    finto_modello(monkeypatch, ("dettagli", {"cognome": "Rossi"}),
                  "Non trovo la prenotazione.")
    assert conv.Segreteria().rispondi(ANNA, "Sono Rossi, che dati ha?") == \
        "Non trovo la prenotazione."
    finto_modello(monkeypatch, ("info_ristorante", {"argomento": "piscina"}),
                  "Non ho questa informazione.")
    assert "Non ho" in conv.Segreteria().rispondi(ANNA, "avete la piscina?")
