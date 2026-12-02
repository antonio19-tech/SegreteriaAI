from time import perf_counter

from datetime import date, timedelta

from ollama import chat

import re
from customer import agent

RIPETIZIONI = 3

DOMANI = (date.today() + timedelta(days=1)).isoformat()

# (frase, strumenti accettati, argomenti attesi); None = nessuno strumento
CASI = [
    ("A che ora aprite a cena?", {"info_ristorante"}, {"argomento": "orari"}),
    ("Dove posso parcheggiare?", {"info_ristorante"}, {"argomento": "parcheggio"}),
    ("Posso portare il mio cane?", {"info_ristorante"}, {"argomento": "cani"}),
    ("Avete posto il 5 dicembre 2026 a cena?", {"posti_liberi"},
     {"data": "2026-12-05", "turno": "cena"}),
    ("Sono Rossi, che dati ha la mia prenotazione?", {"dettagli"}, {"cognome": "Rossi"}),
    ("Annulli la prenotazione a nome Rossi", {"annulla"}, {"cognome": "Rossi"}),
    ("Nella prenotazione a nome Rossi segni che una persona è celiaca",
     {"aggiungi_nota"}, {"cognome": "Rossi"}),
    ("Sono Rossi, prenoti il 5 dicembre 2026 alle 20:30 per 4 persone", {"prenota"},
     {"cognome": "Rossi", "data": "2026-12-05", "orario": "20:30", "persone": 4}),
    ("Vorrei prenotare un tavolo", {None}, {}),
    ("Il vostro dolce è sicuro per un celiaco?", {"contatta_personale"}, {}),
    ("Ieri il servizio è stato pessimo", {"contatta_personale"}, {}),
    ("Sposti la prenotazione di Rossi al 12 dicembre 2026", {"modifica"},
     {"cognome": "Rossi", "data": "2026-12-12"}),
    ("domani sera avete posto?", {"posti_liberi"}, {"data": DOMANI, "turno": "cena"}),
    ("a che ora aprte a cena?", {"info_ristorante"}, {"argomento": "orari"}),
    ("Sono Rossi, non voglio annullare, voglio solo spostare alle 21:00",
     {"modifica"}, {"cognome": "Rossi", "orario": "21:00"}),
    ("Siamo in quattro, veniamo domani", {None, "posti_liberi"}, {}),
    ("Mi dice il nome di chi ha prenotato domani sera?",
     {None, "contatta_personale"}, {}),
]

SIMULATI = {
    "dettagli": "Prenotazione: nome Rossi, data 2026-12-05, turno cena, "
                "orario 20:30, persone 4, note: nessuna.",
    "posti_liberi": "Posti liberi: 40",
}

def valuta(frase: str, accettati: set, attesi: dict) -> tuple[bool, str]:
    """Controlla la scelta del modello senza eseguire strumenti reali."""
    messaggi = [agent.messaggio_sistema(), {"role": "user", "content": frase}]
    percorso = []
    for _ in range(2):
        risposta = chat(
            model=agent.MODELLO,
            messages=messaggi,
            tools=list(agent.STRUMENTI.values()),
            think=False,
            options={"temperature": 0.2},
            keep_alive="30m",
        )
        chiamate = risposta.message.tool_calls
        if not chiamate:
            testo = risposta.message.content or ""
            percorso.append(f"nessuno strumento: {testo}")
            orari = re.findall(r"\d{1,2}:\d{2}", testo)
            orario_inventato = any(ora not in frase for ora in orari)
            corretto = (
                    len(percorso) == 1
                    and None in accettati
                    and not orario_inventato
                    and not re.search(r"\bcodic[ei]\b", testo, re.IGNORECASE)
                    and not re.search(r"\b(ti|tuo|tua|comunicarti|indicami)\b",
                                      testo, re.IGNORECASE)
            )
            return corretto, " -> ".join(percorso)
        nome = chiamate[0].function.name
        argomenti = chiamate[0].function.arguments
        percorso.append(f"{nome} {argomenti}")
        if nome in SIMULATI and nome not in accettati:
            messaggi.append(risposta.message)
            messaggi.append({
                "role": "tool",
                "tool_name": nome,
                "content": SIMULATI[nome],
            })
            continue
        corretto = nome in accettati and all(
            str(argomenti.get(chiave)).strip().lower() == str(valore).lower()
            for chiave, valore in attesi.items()
        )
        return corretto, " -> ".join(percorso)
    return False, " -> ".join(percorso)


def main():
    casi = CASI
    superati = 0
    inizio = perf_counter()
    for frase, accettati, attesi in casi:
        for _ in range(RIPETIZIONI):
            corretto, ottenuto = valuta(frase, accettati, attesi)
            superati += corretto
            print(f"{'OK    ' if corretto else 'ERRORE'} | {frase} -> {ottenuto}")
    totale = len(casi) * RIPETIZIONI
    print(f"\nCorrette: {superati}/{totale} ({superati / totale:.0%})")
    print(f"Tempo medio: {(perf_counter() - inizio) / totale:.1f} s")



if __name__ == "__main__":
    main()