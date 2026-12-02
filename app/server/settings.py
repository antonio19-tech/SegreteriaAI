"""Legge le impostazioni del ristorante da config.json."""
import json
from datetime import date, time
from pathlib import Path

GIORNI = ("lunedì", "martedì", "mercoledì", "giovedì", "venerdì", "sabato", "domenica")

_dati = json.loads(
    (Path(__file__).parent / "config.json").read_text(encoding="utf-8")
)

CAPIENZA = int(_dati["capienza_per_turno"])
ORARI = {
    turno: (time.fromisoformat(inizio), time.fromisoformat(fine))
    for turno, (inizio, fine) in _dati["turni"].items()
}
# Un nome di giorno o una data scritti male fermano l'avvio con un errore
GIORNI_CHIUSURA = {GIORNI.index(g.lower()) for g in _dati["giorni_chiusura"]}
DATE_CHIUSURA = {date.fromisoformat(d) for d in _dati["date_chiusura"]}

FINE_SERVIZIO = {
    turno: time.fromisoformat(fine) for turno, fine in _dati["fine_servizio"].items()
}


def testo_orari() -> str:
    """Orari per i clienti, ricavati dalle impostazioni."""
    servizio = ", ".join(
        f"{turno} {inizio:%H:%M}-{FINE_SERVIZIO[turno]:%H:%M}"
        for turno, (inizio, _) in ORARI.items()
    )
    ultime = ", ".join(f"{turno} {fine:%H:%M}" for turno, (_, fine) in ORARI.items())
    parti = [f"{servizio.capitalize()}.", f"Ultima prenotazione: {ultime}."]
    if GIORNI_CHIUSURA:
        giorni = ", ".join(GIORNI[g] for g in sorted(GIORNI_CHIUSURA))
        parti.append(f"Chiusura settimanale: {giorni}.")
    future = sorted(d for d in DATE_CHIUSURA if d >= date.today())
    if future:
        parti.append(f"Chiusi anche il {', '.join(f'{d:%d/%m/%Y}' for d in future)}.")
    return " ".join(parti)


INFO = {"orari": testo_orari(), **_dati["info"]}

