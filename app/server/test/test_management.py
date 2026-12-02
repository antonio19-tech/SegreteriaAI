import sqlite3
from datetime import date, timedelta

import pytest

import management as g
from owner import agent as p
import reservations as r

IERI = (date.today() - timedelta(days=1)).isoformat()


@pytest.fixture(autouse=True)
def db(monkeypatch):
    """Ogni test usa un database vuoto in memoria."""
    schema = r.db.execute(
        "SELECT sql FROM sqlite_master WHERE name = 'prenotazioni'"
    ).fetchone()[0]
    db = sqlite3.connect(":memory:")
    db.execute(schema)
    g.crea_tabella(db)
    monkeypatch.setattr(r, "db", db)
    yield
    db.close()


def prenota(nome, persone, turno="cena", orario="20:00"):
    return r.prenota(nome, "3330000000", "2030-01-05", turno, persone, orario)


def test_conteggio_prenotazioni_e_coperti():
    prenota("Rossi", 4)
    prenota("Bianchi", 2)
    codice = int(prenota("Verdi", 6).split()[-1].rstrip("."))
    r.annulla(codice, "3330000000")
    testo = p.prenotazioni_del_giorno("2030-01-05", "cena")
    assert "prenotazioni 2, coperti 6" in testo
    assert "Verdi" not in testo


def test_annullamenti_di_oggi():
    codice = int(prenota("Verdi", 6).split()[-1].rstrip("."))
    r.annulla(codice, "3330000000")
    assert "Verdi" in p.annullamenti("oggi")
    assert "Nessun annullamento" in p.annullamenti("ieri")


@pytest.mark.parametrize("testo, atteso", [
    ("1250", 125000), ("1250,5", 125050), ("1.250,50", 125050), ("0", 0),
    ("-3", None), ("12.50", None), ("abc", None), ("", None),
])
def test_lettura_importo(testo, atteso):
    assert g.leggi_importo(testo) == atteso


def test_incasso_mancante_non_diventa_zero():
    assert "non registrato" in p.incassi("ieri")


def test_incasso_salvato_e_corretto():
    g.registra_incasso(IERI, 100000)
    g.registra_incasso(IERI, 125050)
    assert "1.250,50 €" in p.incassi("ieri")


def test_incasso_futuro_rifiutato():
    domani = (date.today() + timedelta(days=1)).isoformat()
    with pytest.raises(ValueError):
        g.registra_incasso(domani, 100)


def test_cliente_senza_strumenti_del_proprietario():
    from customer import agent as ClientAgent
    assert not set(ClientAgent.STRUMENTI) & set(p.STRUMENTI)


@pytest.mark.parametrize("testo", [
    "incasso ieri 2022,50", "segna incasso di ieri 2022,50",
    "Registra l'incasso di ieri: 2022,50 euro",
])
def test_comando_incasso(monkeypatch, testo):
    monkeypatch.setattr("builtins.input", lambda _: "s")
    assert p.è_comando_incasso(testo)
    assert p.comando_incasso(testo) == "Incasso salvato."
    assert g.incasso(IERI) == 202250


def test_domande_e_comandi_incompleti(monkeypatch):
    assert not p.è_comando_incasso("quanto abbiamo incassato ieri?")
    assert "non salvato" in p.comando_incasso("segna 2022,50 come incasso di ieri")
    assert g.incasso(IERI) is None


@pytest.mark.parametrize("domanda", [
    "qual è l'incasso totale degli ultimi 7 giorni?",
    "incassi degli ultimi sette giorni",
])
def test_ultimi_sette_giorni_sono_sette(domanda):
    periodo = p.ultimi_giorni(domanda, "incassi")
    assert periodo["al"] == IERI  # oggi non è ancora registrato
    giorni = date.fromisoformat(periodo["al"]) - date.fromisoformat(periodo["dal"])
    assert giorni.days == 6


def test_ultimi_giorni_comprende_oggi_se_registrato():
    oggi = date.today().isoformat()
    g.registra_incasso(oggi, 100)
    assert p.ultimi_giorni("ultimi 7 giorni", "incassi")["al"] == oggi
    assert p.ultimi_giorni("quanto ieri?", "incassi") is None

