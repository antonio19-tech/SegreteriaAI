"""Assistente per il proprietario del ristorante.

Il modello sceglie solo quale dato cercare: le risposte, con tutte le cifre,
sono scritte dal programma. Gli incassi si registrano con un comando, senza modello.
"""
import re
from datetime import date, timedelta

from ollama import chat

import auth as accesso
import management as g
import room as sala
from settings import CAPIENZA, GIORNI, GIORNI_CHIUSURA, DATE_CHIUSURA

MODELLO = "qwen3.5:4b"
RELATIVI = {"ieri": -1, "oggi": 0, "domani": 1}


def leggi_data(testo: str) -> str:
    testo = testo.strip().lower()
    if testo in RELATIVI:
        return (date.today() + timedelta(days=RELATIVI[testo])).isoformat()
    try:
        return date.fromisoformat(testo).isoformat()
    except ValueError:
        raise ValueError("data non riconosciuta, usa oggi, ieri o AAAA-MM-GG") from None


def giorno(data: str) -> str:
    d = date.fromisoformat(data)
    return f"{GIORNI[d.weekday()]} {d:%d/%m/%Y}"


def periodo(dal: str, al: str) -> tuple[str, str]:
    dal, al = leggi_data(dal), leggi_data(al or dal)
    if dal > al:
        raise ValueError("la data iniziale è successiva a quella finale")
    return dal, al


def prenotazioni_del_giorno(data: str, turno: str = "") -> str:
    """Quante prenotazioni e coperti ci sono in un giorno, chi arriva, a che ora,
    con note e allergie.

    Args:
        data: "oggi", "domani", "ieri" oppure AAAA-MM-GG
        turno: "pranzo" o "cena"; vuoto per tutta la giornata
    """
    data = leggi_data(data)
    turno = (turno or "").strip().lower()
    if turno not in ("", "pranzo", "cena"):
        turno = ""
    righe = g.prenotazioni(data, turno)
    titolo = giorno(data) + (f", {turno}" if turno else "")
    if not righe:
        d = date.fromisoformat(data)
        chiuso = d.weekday() in GIORNI_CHIUSURA or d in DATE_CHIUSURA
        return f"{titolo}: nessuna prenotazione" + (
            " (giorno di chiusura)." if chiuso else "."
        )
    testo = []
    for nome_turno in dict.fromkeys(riga[0] for riga in righe):
        scelte = [riga for riga in righe if riga[0] == nome_turno]
        coperti = sum(riga[3] for riga in scelte)
        testo.append(
            f"{giorno(data)}, {nome_turno}: prenotazioni {len(scelte)}, "
            f"coperti {coperti}, posti liberi {CAPIENZA - coperti}."
        )
        for _, orario, nome, persone, note, telefono in scelte:
            extra = f" | note: {note}" if note else ""
            testo.append(
                f"  {orario or '--:--'}  {nome}, persone {persone}, tel. {telefono}{extra}"
            )
    return "\n".join(testo)


def annullamenti(dal: str, al: str = "") -> str:
    """Le prenotazioni annullate in un giorno o in un periodo.

    Args:
        dal: data iniziale, "oggi", "ieri" oppure AAAA-MM-GG
        al: data finale; vuota per un solo giorno
    """
    dal, al = periodo(dal, al)
    righe = g.annullamenti(dal, al)
    quando = giorno(dal) if dal == al else f"dal {giorno(dal)} al {giorno(al)}"
    if not righe:
        return f"Nessun annullamento registrato ({quando})."
    testo = [f"Annullamenti ({quando}): {len(righe)}."]
    for _, nome, data, orario, persone in righe:
        testo.append(f"  {nome}, per {giorno(data)} {orario}, persone {persone}")
    return "\n".join(testo)


def incassi(dal: str, al: str = "") -> str:
    """Quanto si è incassato in un giorno o in un periodo.

    Args:
        dal: data iniziale, "oggi", "ieri" oppure AAAA-MM-GG
        al: data finale; vuota per un solo giorno
    """
    dal, al = periodo(dal, al)
    if dal == al:
        valore = g.incasso(dal)
        if valore is None:
            return f"{giorno(dal)}: incasso non registrato."
        return f"{giorno(dal)}: incasso {g.euro(valore)}."
    righe = g.incassi_periodo(dal, al)
    quando = f"Dal {giorno(dal)} al {giorno(al)}"
    if not righe:
        return f"{quando}: nessun incasso registrato."
    totale = sum(c for _, c in righe)
    testo = [f"{quando}: totale registrato {g.euro(totale)}, giorni con dato {len(righe)}."]
    testo += [f"  {giorno(d)}: {g.euro(c)}" for d, c in righe]
    registrati = {d for d, _ in righe}
    mancanti = []
    d = date.fromisoformat(dal)
    while d <= min(date.fromisoformat(al), date.today()):
        if (d.isoformat() not in registrati and d.weekday() not in GIORNI_CHIUSURA
                and d not in DATE_CHIUSURA):
            mancanti.append(f"{d:%d/%m}")
        d += timedelta(days=1)
    if mancanti:
        testo.append(f"Attenzione, mancano i giorni: {', '.join(mancanti)}.")
    return "\n".join(testo)


def disposizione_sala(data: str = "oggi", turno: str = "cena") -> str:
    """Come disporre i tavoli in sala: quanti prenderne dal magazzino,
    quali unire e dove metterli.

    Args:
        data: "oggi", "domani" oppure AAAA-MM-GG
        turno: "pranzo" o "cena"
    """
    data = leggi_data(data)
    turno = (turno or "cena").strip().lower()
    if turno not in ("pranzo", "cena"):
        raise ValueError("il turno deve essere pranzo o cena")
    prenotate = [
        (nome, persone, orario)
        for _, orario, nome, persone, _, _ in g.prenotazioni(data, turno)
    ]
    # Anche senza prenotazioni prepara i tavoli per chi arriva
    return f"{giorno(data)}, {turno}\n" + sala.descrivi(prenotate)


STRUMENTI = {f.__name__: f for f in (
    prenotazioni_del_giorno, annullamenti, incassi, disposizione_sala,
)}
NON_CAPITO = (
    "Non ho capito. Posso mostrare prenotazioni, annullamenti, incassi "
    "e la disposizione dei tavoli.\n"
    "Per salvare un incasso: incasso ieri 1250,50"
)


def messaggio_sistema() -> dict:
    oggi = date.today()
    lunedi = oggi - timedelta(days=oggi.weekday())
    passati = ", ".join(
        f"{GIORNI[d.weekday()]} {d.isoformat()}"
        for d in (oggi - timedelta(days=i) for i in range(1, 8))
    )
    return {
        "role": "system",
        "content": (
            "Sei l'assistente del proprietario di un ristorante. "
            "Per ogni domanda chiama uno strumento, senza rispondere a memoria. "
            f"Oggi è {GIORNI[oggi.weekday()]} {oggi.isoformat()}. "
            f"Giorni passati: {passati}. "
            f"'Questa settimana' va dal {lunedi.isoformat()} al {oggi.isoformat()}; "
            f"per le prenotazioni di stasera usa oggi e turno cena."
        ),
    }


NUMERI = {"due": 2, "tre": 3, "quattro": 4, "cinque": 5, "sei": 6, "sette": 7,
          "dieci": 10, "quindici": 15, "trenta": 30}


def ultimi_giorni(domanda: str, strumento: str) -> dict | None:
    """Calcola il periodo di "ultimi N giorni": il modello può sbagliare il conto.

    Per gli incassi, se oggi non è ancora registrato, il periodo finisce ieri.
    """
    trovato = re.search(r"\bultimi\s+(\d{1,3}|[a-z]+)\s+giorni\b", domanda.lower())
    if trovato is None:
        return None
    testo = trovato[1]
    n = int(testo) if testo.isdigit() else NUMERI.get(testo)
    if not n:
        return None
    fine = date.today()
    if strumento == "incassi" and g.incasso(fine.isoformat()) is None:
        fine -= timedelta(days=1)
    inizio = fine - timedelta(days=n - 1)
    return {"dal": inizio.isoformat(), "al": fine.isoformat()}


def rispondi(domanda: str) -> str:
    risposta = chat(
        model=MODELLO,
        messages=[messaggio_sistema(), {"role": "user", "content": domanda}],
        tools=list(STRUMENTI.values()),
        think=False,
        options={"temperature": 0},
        keep_alive="30m",
    )
    risultati = []
    for chiamata in risposta.message.tool_calls or []:
        funzione = STRUMENTI.get(chiamata.function.name)
        if funzione is None:
            continue
        argomenti = chiamata.function.arguments
        if chiamata.function.name in ("incassi", "annullamenti"):
            argomenti = ultimi_giorni(domanda, chiamata.function.name) or argomenti
        try:
            risultati.append(funzione(**argomenti))
        except (TypeError, ValueError, AttributeError) as e:
            risultati.append(f"Richiesta non valida: {e}")
    # Il testo libero del modello viene ignorato: potrebbe contenere dati inventati
    return "\n".join(risultati) or NON_CAPITO


VERBI = r"(?:segna|registra|salva|aggiungi|inserisci|metti)"
COMANDO = re.compile(
    rf"(?:{VERBI}\s+)?(?:l'\s*|il\s+)?incasso\s+(?:(?:di|del|per)\s+)?"
    r"(?P<giorno>ieri|oggi|\d{4}-\d{2}-\d{2})\s*(?:di\s+|:\s*)?"
    r"(?P<importo>[\d.,]+)\s*(?:€|euro)?",
    re.IGNORECASE,
)


def è_comando_incasso(testo: str) -> bool:
    """Distingue la richiesta di salvare un incasso da una domanda."""
    if testo.endswith("?"):
        return False
    return re.match(rf"(?:incasso\b|{VERBI}\b.*\bincasso\b)", testo, re.IGNORECASE) is not None


def comando_incasso(testo: str) -> str:
    uso = "Incasso non salvato. Scrivi per esempio: incasso ieri 1250,50"
    trovato = COMANDO.fullmatch(testo.strip())
    if trovato is None:
        return uso
    try:
        data = leggi_data(trovato["giorno"])
    except ValueError:
        return uso
    centesimi = g.leggi_importo(trovato["importo"])
    if centesimi is None:
        return "Importo non valido. Esempi: 1250   1250,50   1.250,50"
    precedente = g.incasso(data)
    avviso = "" if precedente is None else f" (sostituisce {g.euro(precedente)})"
    risposta = input(f"[CONFERMA] {giorno(data)}: {g.euro(centesimi)}{avviso} (s/n): ")
    if risposta.strip().lower() != "s":
        return "Incasso non salvato."
    try:
        g.registra_incasso(data, centesimi)
    except ValueError as e:
        return str(e)
    return "Incasso salvato."


def main():
    # Controllo qui, così vale anche avviando direttamente questo file
    if not accesso.accedi():
        return
    if not sala.configurata():
        sala.configura()
    print("Area proprietario. Scrivi 'esci' per terminare.")
    print("Per salvare un incasso: incasso ieri 1250,50")
    print('Per cambiare le misure: configura sala')
    while (testo := input("Tu: ").strip()).lower() != "esci":
        if not testo:
            continue
        # I comandi di salvataggio sono gestiti dal codice, le domande dal modello
        if testo.lower() == "configura sala":
            sala.configura()
        elif è_comando_incasso(testo):
            print(comando_incasso(testo))
        else:
            print(rispondi(testo))


if __name__ == "__main__":
    main()
