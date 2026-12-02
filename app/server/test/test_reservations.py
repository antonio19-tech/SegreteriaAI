import sqlite3

import pytest

import reservations as r


@pytest.fixture(autouse=True)
def db(monkeypatch):
    """Ogni test usa un database vuoto in memoria."""
    schema = r.db.execute(
        "SELECT sql FROM sqlite_master WHERE name = 'prenotazioni'"
    ).fetchone()[0]
    db = sqlite3.connect(":memory:")
    db.execute(schema)
    monkeypatch.setattr(r, "db", db)
    yield
    db.close()


def prenota(persone, turno="cena"):
    return r.prenota("Mario", "3330000000", "2026-12-05", turno, persone)


def test_prenotazione_valida():
    assert "confermata" in prenota(4)
    assert r.posti_liberi("2026-12-05", "cena") == 36


def test_sala_piena():
    prenota(r.CAPIENZA)
    assert prenota(1) == "Posti non disponibili."


@pytest.mark.parametrize("persone", [0, -3])
def test_persone_non_valide(persone):
    assert prenota(persone) == "Numero di persone non valido."
    assert r.posti_liberi("2026-12-05", "cena") == r.CAPIENZA


def test_turni_indipendenti():
    prenota(10, turno="pranzo")
    assert r.posti_liberi("2026-12-05", "cena") == r.CAPIENZA

def test_annullamento():
    codice = int(prenota(4).split()[-1].rstrip("."))
    assert r.annulla(codice, "3330000000") == "Prenotazione annullata."
    assert r.posti_liberi("2026-12-05", "cena") == r.CAPIENZA


def test_annullamento_con_telefono_sbagliato():
    codice = int(prenota(4).split()[-1].rstrip("."))
    assert r.annulla(codice, "3999999999") == "Prenotazione non trovata."
    assert r.posti_liberi("2026-12-05", "cena") == r.CAPIENZA - 4

def test_dettagli_con_telefono_giusto():
    codice = int(prenota(4).split()[-1].rstrip("."))
    assert "Mario" in r.dettagli(codice, "3330000000")

def test_dettagli_con_telefono_sbagliato():
    codice = int(prenota(4).split()[-1].rstrip("."))
    assert r.dettagli(codice, "3999999999") == "Prenotazione non trovata."

def test_trova_per_cognome():
    r.prenota("Mario Rossi", "3330000000", "2026-12-05", "cena", 4, "20:30")
    r.prenota("Anna De Luca", "3330000000", "2026-12-06", "cena", 2, "20:00")
    assert len(r.trova("rossi", "3330000000")) == 1
    assert len(r.trova("De Luca", "3330000000")) == 1
    assert r.trova("Luc", "3330000000") == []
    assert r.trova("De Luca", "3999999999") == []
    assert r.trova("De Luca", "3330000000", da="2026-12-07") == []

def test_annullata_resta_nello_storico_e_si_ripristina():
    codice = int(prenota(4).split()[-1].rstrip("."))
    r.annulla(codice, "3330000000")
    assert [riga[0] for riga in r.annullate()] == [codice]
    assert r.dettagli(codice, "3330000000") == "Prenotazione non trovata."
    assert r.annulla(codice, "3330000000") == "Prenotazione non trovata."
    assert "ripristinata" in r.ripristina(codice)
    assert r.posti_liberi("2026-12-05", "cena") == r.CAPIENZA - 4


def test_ripristino_rifiutato_se_sala_piena():
    codice = int(prenota(4).split()[-1].rstrip("."))
    r.annulla(codice, "3330000000")
    prenota(r.CAPIENZA)
    assert "Posti non disponibili" in r.ripristina(codice)
    assert r.posti_liberi("2026-12-05", "cena") == 0

