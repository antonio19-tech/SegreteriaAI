from datetime import date, timedelta

import pytest

from customer import agent as agente
from settings import GIORNI

OGGI = date.today()


def giorno(scarto):
    return (OGGI + timedelta(days=scarto)).isoformat()


def corretta(*frasi, nome="prenota", data="2000-01-01"):
    argomenti = {"data": data}
    agente.correggi_data(nome, argomenti,
                         [{"role": "user", "content": f} for f in frasi])
    return argomenti["data"]


@pytest.mark.parametrize("frasi, scarto", [
    (("Voglio prenotare per 2 stasera, c'è posto?", "Dingo, alle 20:30"), 0),
    (("no, voglio prenotare per stasera",), 0),
    ((f"stasera è {GIORNI[OGGI.weekday()]} {OGGI.day}",), 0),
    (("avete posto domani sera?",), 1),
    (("dopodomani a pranzo",), 2),
    (("per domani", "anzi stasera"), 0),
])
def test_giorni_relativi(frasi, scarto):
    assert corretta(*frasi) == giorno(scarto)


@pytest.mark.parametrize("frasi", [
    ("il 5 dicembre alle 20:30",),
    ("non domani, stasera",),
    ("stasera", f"anzi {GIORNI[(OGGI.weekday() + 3) % 7]}"),
    ("vorrei un tavolo",),
    ("stasera", "no, il 12"),
    ("stasera", "meglio la settimana prossima"),
])
def test_decide_il_modello(frasi):
    assert corretta(*frasi) == "2000-01-01"


def test_modifica_non_toccata():
    assert corretta("sposti quella di stasera", nome="modifica") == "2000-01-01"


def test_non_eredita_dalla_prenotazione_conclusa():
    argomenti = {"data": "2000-01-01"}
    agente.correggi_data("prenota", argomenti, [
        {"role": "user", "content": "stasera"},
        {"role": "tool", "content": "Prenotazione confermata a nome Rossi."},
        {"role": "user", "content": "ne vorrei un'altra"},
    ])
    assert argomenti["data"] == "2000-01-01"
