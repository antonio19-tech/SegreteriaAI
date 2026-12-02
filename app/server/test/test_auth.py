import pytest

import auth as a
import main as m


@pytest.fixture(autouse=True)
def file_temporaneo(tmp_path, monkeypatch):
    """I test non toccano la password vera."""
    monkeypatch.setattr(a, "FILE_PASSWORD", tmp_path / "password.json")
    monkeypatch.setattr(a, "ITERAZIONI", 1000)


def risposte(monkeypatch, *valori):
    coda = iter(valori)
    monkeypatch.setattr(a, "chiedi", lambda _: next(coda))


def test_password_non_salvata_in_chiaro():
    a.salva("prova-segreta")
    assert "prova-segreta" not in a.FILE_PASSWORD.read_text()
    assert a.verifica("prova-segreta")
    assert not a.verifica("prova-sbagliata")


def test_primo_accesso(monkeypatch):
    risposte(monkeypatch, "prova-segreta", "prova-segreta")
    assert a.accedi()


@pytest.mark.parametrize("prima, seconda", [("corta", "corta"), ("prova-segreta", "altra")])
def test_password_rifiutata(monkeypatch, prima, seconda):
    risposte(monkeypatch, prima, seconda)
    assert not a.accedi()
    assert not a.FILE_PASSWORD.exists()


def test_tre_tentativi_errati(monkeypatch):
    a.salva("prova-segreta")
    risposte(monkeypatch, "a", "b", "c")
    assert not a.accedi()


def test_senza_password_giusta_non_si_entra(monkeypatch, capsys):
    a.salva("prova-segreta")
    risposte(monkeypatch, "a", "b", "c")
    scelte = iter(["2", "0"])
    monkeypatch.setattr("builtins.input", lambda _: next(scelte))
    m.main()
    assert "Area proprietario" not in capsys.readouterr().out


def test_cambio_richiede_la_vecchia(monkeypatch):
    a.salva("prova-segreta")
    risposte(monkeypatch, "a", "b", "c")
    a.cambia_password()
    assert a.verifica("prova-segreta")
