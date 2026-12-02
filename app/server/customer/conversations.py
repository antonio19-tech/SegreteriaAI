"""Conversazioni con i clienti via chat: una per numero di telefono.

Le operazioni che cambiano una prenotazione non vengono eseguite subito:
il cliente riceve un riepilogo e deve rispondere SÌ.
"""
import re
from datetime import date, datetime, timedelta

import reservations as r
from customer import agent as agente
from settings import GIORNI

SCADENZA_CONFERMA = timedelta(minutes=10)
SCADENZA_CONVERSAZIONE = timedelta(hours=2)
MAX_MESSAGGI = 40      # messaggi tenuti nella memoria di una conversazione
MAX_CARATTERI = 600    # lunghezza massima di un messaggio del cliente

SI = {"si", "sì", "si confermo", "sì confermo", "confermo",
      "si grazie", "sì grazie"}
NO = {"no", "no grazie"}
NON_ESEGUITA = "Il cliente non ha confermato: operazione non eseguita."


def normalizza(testo: str) -> str:
    return " ".join(re.sub(r"[^\w\s]", " ", testo.lower()).split())


def data_leggibile(testo: str) -> str:
    try:
        giorno = date.fromisoformat(str(testo))
    except ValueError:
        return str(testo)
    return f"{GIORNI[giorno.weekday()]} {giorno:%d/%m/%Y}"


def controlla_prenotazione(argomenti: dict) -> str | None:
    """Scarta una prenotazione impossibile prima di chiedere la conferma."""
    try:
        cognome = str(argomenti["cognome"]).strip()
        data, orario = argomenti["data"], argomenti["orario"]
        persone = int(argomenti["persone"])
    except (KeyError, TypeError, ValueError):
        return "Mancano dati o non sono validi: servono cognome, data, orario e persone."
    if not cognome:
        return "Manca il cognome: chiedilo al cliente."
    slot = agente.leggi_orario(str(orario))
    if slot is None:
        return agente.ERRORE_ORARIO
    errore = agente.errore_input(str(data), *slot)
    if errore:
        return errore
    if persone <= 0:
        return "Numero di persone non valido."
    if persone > r.posti_liberi(data, slot[0]):
        return "Posti non disponibili."
    return None


def domanda_di_conferma(nome: str, argomenti: dict, trovata: str) -> str:
    """Testo scritto dal programma, non dal modello."""
    a = argomenti
    if nome == "prenota":
        righe = ["Riepilogo della prenotazione:",
                 f"a nome {str(a['cognome']).strip()}",
                 f"{data_leggibile(a['data'])} alle {a['orario']}",
                 f"persone: {int(a['persone'])}"]
    elif nome == "modifica":
        righe = [trovata, "Modifiche richieste:"]
        if a.get("data"):
            righe.append(f"nuova data: {data_leggibile(a['data'])}")
        if a.get("orario"):
            righe.append(f"nuovo orario: {a['orario']}")
        if a.get("persone") is not None:
            righe.append(f"persone: {a['persone']}")
    elif nome == "annulla":
        righe = [trovata, "La prenotazione verrà CANCELLATA."]
    else:
        righe = [trovata, f"Nota da aggiungere: {a.get('nota', '')}"]
    righe.append("Conferma? Risponda SÌ oppure NO.")
    return "\n".join(righe)


def conferma_via_chat(nome: str, argomenti: dict, trovata: str) -> str:
    if nome == "prenota":
        errore = controlla_prenotazione(argomenti)
        if errore:
            return errore
    raise agente.InAttesa(nome, dict(argomenti),
                          domanda_di_conferma(nome, argomenti, trovata))


class Conversazione:
    def __init__(self):
        self.messaggi = [agente.messaggio_sistema()]
        self.attesa = None
        self.scadenza = None
        self.ultimo = datetime.now()

    def accorcia(self) -> None:
        """Tiene le istruzioni e i messaggi recenti, partendo da uno del cliente."""
        if len(self.messaggi) <= MAX_MESSAGGI:
            return
        recenti = self.messaggi[-MAX_MESSAGGI // 2:]
        while recenti and not (isinstance(recenti[0], dict)
                               and recenti[0]["role"] == "user"):
            recenti.pop(0)
        self.messaggi = self.messaggi[:1] + recenti


class Segreteria:
    """Riceve un messaggio di un cliente e restituisce la risposta.

    Va usata da un solo thread: il database è collegato a quel thread.
    """

    def __init__(self):
        self.conversazioni: dict[str, Conversazione] = {}

    def conversazione(self, telefono: str) -> Conversazione:
        adesso = datetime.now()
        # Le conversazioni ferme da tempo vengono dimenticate
        for numero, c in list(self.conversazioni.items()):
            if adesso - c.ultimo > SCADENZA_CONVERSAZIONE:
                del self.conversazioni[numero]
        c = self.conversazioni.setdefault(telefono, Conversazione())
        c.ultimo = adesso
        c.messaggi[0] = agente.messaggio_sistema()  # data di oggi
        return c

    def rispondi(self, telefono: str, testo: str) -> str:
        testo = testo.strip()
        if not testo:
            return "Mi scriva pure la sua richiesta."
        if len(testo) > MAX_CARATTERI:
            return "Il messaggio è troppo lungo: lo scriva in modo più breve."
        c = self.conversazione(telefono)
        gettone = agente.TELEFONO.set(telefono)
        try:
            if c.attesa:
                risposta = self.risolvi(c, testo)
                if risposta is not None:
                    return risposta
            c.accorcia()
            c.messaggi.append({"role": "user", "content": testo})

            def sospendi(attesa):
                c.attesa = attesa
                c.scadenza = datetime.now() + SCADENZA_CONFERMA

            risposta = agente.rispondi(c.messaggi, conferma_via_chat, sospendi)
            return risposta
        finally:
            agente.TELEFONO.reset(gettone)

    def risolvi(self, c: Conversazione, testo: str) -> str | None:
        """Gestisce la risposta a una richiesta di conferma. Restituisce None
        se il messaggio è un'altra richiesta e va passato al modello."""
        attesa, c.attesa = c.attesa, None
        scaduta = datetime.now() > c.scadenza
        parola = normalizza(testo)
        if parola in SI and not scaduta:
            esito = agente.esegui_strumento(attesa.nome, attesa.argomenti)
        else:
            esito = NON_ESEGUITA
        attesa.segnaposto["content"] = esito
        if parola not in SI | NO:
            return None
        if parola in SI and scaduta:
            risposta = ("È passato troppo tempo e non ho eseguito nulla. "
                        "Mi ripeta la richiesta.")
        elif parola in NO:
            risposta = "Va bene, non ho eseguito nulla."
        else:
            risposta = esito
        c.messaggi.append({"role": "user", "content": testo})
        c.messaggi.append({"role": "assistant", "content": risposta})
        return risposta
