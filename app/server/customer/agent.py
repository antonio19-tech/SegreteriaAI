from contextvars import ContextVar
from datetime import date, datetime, time, timedelta
from pathlib import Path

from ollama import chat

import reservations as r
from settings import DATE_CHIUSURA, GIORNI, GIORNI_CHIUSURA, INFO, ORARI
import re

MODELLO = "qwen3.5:4b"
# Numero di chi sta scrivendo. Da terminale vale quello di prova,
# su WhatsApp viene impostato con il numero del mittente.
TELEFONO = ContextVar("telefono", default="3330000000")
TURNI = tuple(ORARI)

CARTELLA = Path(__file__).parent

FASCE = ", ".join(
    f"{turno} {inizio:%H:%M}-{fine:%H:%M}" for turno, (inizio, fine) in ORARI.items()
)
ERRORE_ORARIO = f"Orario non valido: {FASCE} (formato HH:MM)."


def leggi_orario(orario: str) -> tuple[str, str] | None:
    try:
        ora = datetime.strptime(orario, "%H:%M").time()
    except ValueError:
        return None
    for turno, (inizio, fine) in ORARI.items():
        if inizio <= ora <= fine:
            return turno, f"{ora:%H:%M}"
    return None

def errore_input(data: str, turno: str, orario: str | None = None) -> str | None:
    try:
        giorno = date.fromisoformat(data)
    except ValueError:
        return "Data non valida: usa il formato AAAA-MM-GG."
    if giorno < date.today():
        return "La data è già passata."
    if giorno.weekday() in GIORNI_CHIUSURA:
        return f"Il ristorante è chiuso il {GIORNI[giorno.weekday()]}."
    if giorno in DATE_CHIUSURA:
        return "Il ristorante è chiuso in quella data."
    if turno not in TURNI:
        return "Turno non valido: pranzo o cena."
    if giorno == date.today():
        # Senza un orario preciso vale l'ultimo orario prenotabile del turno
        limite = time.fromisoformat(orario) if orario else ORARI[turno][1]
        if limite <= datetime.now().time():
            return "L'orario è già passato."
    return None


def posti_liberi(data: str, turno: str) -> str:
    """Controlla i posti liberi quando il cliente chiede la disponibilità.
    Non serve prima di prenota.

    Args:
        data: data nel formato AAAA-MM-GG
        turno: "pranzo" oppure "cena"
    """
    return errore_input(data, turno) or f"Posti liberi: {r.posti_liberi(data, turno)}"


def prenota(cognome: str, data: str, orario: str, persone: int) -> str:
    """Crea una prenotazione.

    Args:
        cognome: cognome del cliente
        data: data nel formato AAAA-MM-GG
        orario: orario di arrivo nel formato HH:MM
        persone: numero di persone
    """
    if cognome.strip().lower() in ("", "cliente", "cliente non specificato"):
        return "Manca il cognome: chiedilo al cliente."
    slot = leggi_orario(orario)
    if slot is None:
        return ERRORE_ORARIO
    turno, ora = slot
    esito = errore_input(data, turno, ora) or r.prenota(
        cognome.strip(), TELEFONO.get(), data, turno, int(persone), ora
    )
    if "confermata" in esito:
        return f"Prenotazione confermata a nome {cognome.strip()}."
    return esito

def trova_prenotazione(cognome: str, data: str | None = None,
                       orario: str | None = None) -> tuple[int | None, str]:
    """Ricava il codice interno. Restituisce (codice, "") o (None, messaggio)."""
    trovate = [
        riga for riga in r.trova(cognome, TELEFONO.get(), date.today().isoformat())
        if (not data or riga[1] == data) and (not orario or riga[2] == orario)
    ]
    if not trovate:
        return None, "Prenotazione non trovata."
    if len(trovate) > 1:
        elenco = ", ".join(f"{g} alle {o or 'orario non indicato'}" for _, g, o in trovate)
        return None, f"Più prenotazioni a questo cognome: {elenco}. Chiedi quale."
    return trovate[0][0], ""

def annulla(cognome: str, data: str | None = None, orario: str | None = None) -> str:
    """Annulla una prenotazione del cliente.

    Args:
        cognome: cognome della prenotazione
        data: data AAAA-MM-GG, solo per distinguere più prenotazioni
        orario: orario HH:MM, solo per distinguere più prenotazioni
    """
    codice, errore = trova_prenotazione(cognome, data, orario)
    if codice is None:
        return errore
    esito = r.annulla(codice, TELEFONO.get())
    return esito

def modifica(cognome: str, data: str | None = None, orario: str | None = None,
             persone: int | None = None, data_attuale: str | None = None,
             orario_attuale: str | None = None) -> str:
    """Modifica una prenotazione esistente. Indica solo i dati da cambiare:
    gli altri restano invariati. Non annullarla e ricrearla.

    Args:
        cognome: cognome della prenotazione
        data: nuova data AAAA-MM-GG, solo se cambia
        orario: nuovo orario HH:MM, solo se cambia
        persone: nuovo numero totale di persone, solo se cambia
        data_attuale: data di adesso, solo per distinguere più prenotazioni
        orario_attuale: orario di adesso, solo per distinguere più prenotazioni
    """
    codice, errore = trova_prenotazione(cognome, data_attuale, orario_attuale)
    if codice is None:
        return errore
    vecchia_data, vecchio_orario, vecchie_persone = r.leggi(codice, TELEFONO.get())
    slot = leggi_orario(orario or vecchio_orario)
    if slot is None:
        return ERRORE_ORARIO
    turno, ora = slot
    data = data or vecchia_data
    persone = vecchie_persone if persone is None else int(persone)
    errore = errore_input(data, turno, ora)
    if errore:
        return errore
    esito = r.modifica(codice, TELEFONO.get(), data, turno, persone, ora)
    return esito.replace(f" {codice} ", " ")

def dettagli(cognome: str, data: str | None = None, orario: str | None = None) -> str:
    """Mostra i dati di una prenotazione quando il cliente chiede informazioni.
    Non serve prima di modifica, annulla o aggiungi_nota.

    Args:
        cognome: cognome della prenotazione
        data: data AAAA-MM-GG, solo per distinguere più prenotazioni
        orario: orario HH:MM, solo per distinguere più prenotazioni
    """
    codice, errore = trova_prenotazione(cognome, data, orario)
    if codice is None:
        return errore
    return r.dettagli(codice, TELEFONO.get()).replace(f"Prenotazione {codice}:", "Prenotazione:")

def info_ristorante(argomento: str) -> str:
    return INFO.get(
        argomento.strip().lower(),
        "Informazione non disponibile: usa contatta_personale.",
    )


info_ristorante.__doc__ = f"""Fornisce informazioni sul ristorante.

Args:
    argomento: uno tra {", ".join(INFO)}
"""

def contatta_personale(motivo: str) -> str:
    """Passa la richiesta a una persona. Usalo per lamentele, domande sulla
    sicurezza dei piatti per chi ha allergie o domande a cui non sai rispondere.
    Per annotare un'intolleranza su una prenotazione usa invece aggiungi_nota.

    Args:
        motivo: breve descrizione della richiesta
    """
    with open(CARTELLA / "richieste.log", "a", encoding="utf-8") as f:
        f.write(f"{datetime.now():%Y-%m-%d %H:%M} | {TELEFONO.get()} | {motivo}\n")
    return "Richiesta registrata per il personale."

def aggiungi_nota(cognome: str, nota: str, data: str | None = None,
                  orario: str | None = None) -> str:
    """Aggiunge a una prenotazione intolleranze, allergie o altre richieste.

    Args:
        cognome: cognome della prenotazione
        nota: testo riferito dal cliente, senza aggiungere dettagli
        data: data AAAA-MM-GG, solo per distinguere più prenotazioni
        orario: orario HH:MM, solo per distinguere più prenotazioni
    """
    codice, errore = trova_prenotazione(cognome, data, orario)
    if codice is None:
        return errore
    return r.aggiungi_nota(codice, TELEFONO.get(), nota).replace(f" {codice}.", ".")

STRUMENTI = {f.__name__: f for f in (
    posti_liberi, prenota, dettagli, modifica, annulla,
    aggiungi_nota, info_ristorante, contatta_personale,
)}
DA_CONFERMARE = {"prenota", "modifica", "annulla", "aggiungi_nota"}
CON_COGNOME = DA_CONFERMARE | {"dettagli"}

def riepilogo(nome: str, argomenti: dict) -> tuple[str, str]:
    """Cerca la prenotazione da mostrare prima della conferma.
    Restituisce (errore, testo)."""
    suffisso = "_attuale" if nome == "modifica" else ""
    cognome = str(argomenti.get("cognome", ""))
    codice, errore = trova_prenotazione(
        cognome, argomenti.get("data" + suffisso), argomenti.get("orario" + suffisso)
    )
    if codice is None:
        return errore, ""
    data, orario, persone = r.leggi(codice, TELEFONO.get())
    return "", (f"Prenotazione trovata: {cognome}, {data} alle "
                f"{orario or 'orario non indicato'}, persone {persone}.")

class InAttesa(Exception):
    """L'operazione aspetta la conferma del cliente in un messaggio successivo."""

    def __init__(self, nome: str, argomenti: dict, testo: str):
        super().__init__(testo)
        self.nome, self.argomenti, self.testo = nome, argomenti, testo
        self.segnaposto = None  # risultato dello strumento, da completare


def esegui_strumento(nome: str, argomenti: dict) -> str:
    try:
        return STRUMENTI[nome](**argomenti)
    except (TypeError, ValueError) as e:
        return f"Argomenti non validi: {e}"


def conferma_da_terminale(nome: str, argomenti: dict, testo: str) -> str:
    if testo:
        print(testo)
    if nome == "annulla":
        print("ATTENZIONE: la prenotazione verrà CANCELLATA.")
    risposta = input(f"[CONFERMA] {nome} {argomenti} (s/n): ")
    if risposta.strip().lower() != "s":
        return "Il cliente non ha confermato: operazione non eseguita."
    return esegui_strumento(nome, argomenti)


def esegui(nome: str, argomenti: dict, conferma=conferma_da_terminale) -> str:
    if nome not in STRUMENTI:
        return "Strumento inesistente."
    if nome in DA_CONFERMARE:
        testo = ""
        if nome != "prenota":
            errore, testo = riepilogo(nome, argomenti)
            if errore:
                return errore
        return conferma(nome, argomenti, testo)
    return esegui_strumento(nome, argomenti)


PAROLE_ANNULLAMENTO = ("annull", "cancell", "disd")


NEGAZIONE = re.compile(
    r"\bnon\s+(?:\w+\s+){0,2}(?:annull|cancell|disd)|^\s*no\b|"
    r"lasci\w*\s+(?:stare|perdere)|non importa"
)
ALTRA_RICHIESTA = re.compile(r"\b(?:spost|modific|cambi|aggiung|prenota\b|prenoti\b|prenotare\b)")


def annullamento_richiesto(messaggi: list) -> bool:
    """Cerca la richiesta nell'ultimo messaggio o, se aggiunge solo dettagli,
    nei due precedenti."""
    visti = 0
    for m in reversed(messaggi):
        if not isinstance(m, dict):
            continue
        if m["role"] == "tool" and m.get("tool_name") == "annulla" and (
                m["content"] == "Prenotazione annullata."
                or m["content"].startswith("Il cliente non ha confermato")
        ):
            return False  # richiesta già conclusa
        if m["role"] != "user":
            continue
        testo = m["content"].lower()
        if NEGAZIONE.search(testo):
            return False
        if any(parola in testo for parola in PAROLE_ANNULLAMENTO):
            return True
        if ALTRA_RICHIESTA.search(testo):
            return False
        visti += 1
        if visti == 3:
            break
    return False

def nome_cliente(nome: str, messaggi: list) -> bool:
    testo_cliente = " ".join(
        m["content"] for m in messaggi
        if isinstance(m, dict) and m["role"] == "user"
    ).lower()
    nome = nome.strip().lower()
    return bool(nome) and re.search(rf"\b{re.escape(nome)}\b", testo_cliente) is not None

CAMPO_ORARIO = {"dettagli": "orario", "annulla": "orario",
                "aggiungi_nota": "orario", "modifica": "orario_attuale"}
ORARIO_CITATO = re.compile(r"\d{1,2}[:.]\d{2}|\b(?:alle|ore|mezzogiorno)\b|all'una")

def togli_orario_inventato(nome: str, argomenti: dict, messaggi: list) -> None:
    """Se il cliente non ha indicato un orario, non usarlo per cercare."""
    testo = " ".join(
        m["content"] for m in messaggi
        if isinstance(m, dict) and m["role"] == "user"
    ).lower()
    if nome in CAMPO_ORARIO and not ORARIO_CITATO.search(testo):
        argomenti.pop(CAMPO_ORARIO[nome], None)

# "domani" non deve riconoscere "dopodomani"
GIORNI_RELATIVI = (
    (re.compile(r"\b(?:oggi|stasera|stanotte|stamattina|quest[ao]\s+(?:sera|pranzo))\b"), 0),
    (re.compile(r"\bdomani\b"), 1),
    (re.compile(r"\bdopodomani\b"), 2),
)
DATA_ESPLICITA = re.compile(
    r"\b(?:luned|marted|mercoled|gioved|venerd|sabato|domenica|gennaio|febbraio|"
    r"marzo|aprile|maggio|giugno|luglio|agosto|settembre|ottobre|novembre|dicembre)|"
    r"\d{1,2}/\d{1,2}|\d{4}-\d{2}-\d{2}|"
    r"\b(?:il|al)\s+\d{1,2}\b|\b(?:tra|fra)\b|settimana|weekend"
)
CON_DATA_NUOVA = {"prenota", "posti_liberi"}


def correggi_data(nome: str, argomenti: dict, messaggi: list) -> None:
    """Calcola nel codice "stasera", "domani" e "dopodomani": vale l'ultimo
    messaggio del cliente che indica un giorno."""
    if nome not in CON_DATA_NUOVA:
        return
    for m in reversed(messaggi):
        if not isinstance(m, dict):
            continue
        if m["role"] == "tool" and m["content"].startswith("Prenotazione confermata"):
            return  # i giorni citati prima riguardano un'altra prenotazione
        if m["role"] != "user":
            continue
        testo = m["content"].lower()
        scarti = [g for modello, g in GIORNI_RELATIVI if modello.search(testo)]
        # "stasera è martedì" resta valido per oggi
        oggi = GIORNI[date.today().weekday()]
        resto = testo.replace(oggi, "") if scarti == [0] else testo
        if len(scarti) == 1 and not DATA_ESPLICITA.search(resto):
            argomenti["data"] = (date.today() + timedelta(days=scarti[0])).isoformat()
            return
        if scarti or DATA_ESPLICITA.search(testo):
            return  # indicazione ambigua o data precisa: decide il modello


# Esiti già scritti dal programma: si mostrano al cliente senza
# una seconda chiamata al modello. Gli errori invece li spiega il modello.
DETTAGLI = re.compile(
    r"Prenotazione: nome (.+?), data (\d{4})-(\d{2})-(\d{2}), turno \w+, "
    r"orario (.+?), persone (\d+), note: (.+)\."
)


def formatta_dettagli(testo: str) -> str:
    m = DETTAGLI.fullmatch(testo)
    if not m:
        return testo
    nome, anno, mese, giorno, orario, persone, note = m.groups()
    ore = "" if orario == "non indicato" else f" alle {orario}"
    return (f"Prenotazione a nome {nome}: {giorno}/{mese}/{anno}{ore}, "
            f"{persone} persone. Note: {note}.")


def risposta_diretta(nome: str, risultato: str) -> str | None:
    """Il testo da mostrare così com'è, oppure None se serve il modello."""
    if nome == "info_ristorante" and not risultato.startswith("Informazione non"):
        return risultato
    if nome == "dettagli" and DETTAGLI.fullmatch(risultato):
        return formatta_dettagli(risultato)
    if (nome == "prenota" and risultato.startswith("Prenotazione confermata")
            or nome == "annulla" and risultato == "Prenotazione annullata."
            or nome == "modifica" and "modificata" in risultato
            or nome == "aggiungi_nota" and risultato.startswith("Nota aggiunta")):
        return risultato
    return None


def rispondi(messaggi: list, conferma=conferma_da_terminale,
             in_attesa=None) -> str:
    for _ in range(5):  # limite per evitare cicli infiniti
        risposta = chat(
            model=MODELLO,
            messages=messaggi,
            tools=list(STRUMENTI.values()),
            think = False,
            options={"temperature": 0.2},
            keep_alive="30m"
        )
        messaggi.append(risposta.message)
        if not risposta.message.tool_calls:
            return risposta.message.content
        attesa = None
        for chiamata in risposta.message.tool_calls:
            nome = chiamata.function.name
            togli_orario_inventato(nome, chiamata.function.arguments, messaggi)
            correggi_data(nome, chiamata.function.arguments, messaggi)
            if attesa:
                risultato = "Non eseguito: prima serve la conferma precedente."
            elif nome == "annulla" and not annullamento_richiesto(messaggi):
                risultato = (
                    "Operazione bloccata: il cliente non ha chiesto di annullare. "
                    "Per cambiare data, turno o persone usa modifica. "
                    "Se mancano dati, chiedili."
                )
            elif nome in CON_COGNOME and not nome_cliente(
                    str(chiamata.function.arguments.get("cognome", "")), messaggi
            ):
                risultato = "Manca il cognome: chiedi al cliente soltanto il cognome."
            else:
                try:
                    risultato = esegui(nome, chiamata.function.arguments, conferma)
                except InAttesa as e:
                    attesa = e
                    risultato = "In attesa della conferma del cliente."
            print(f"  [strumento] {nome} -> {risultato}")
            messaggi.append({"role": "tool", "tool_name": nome, "content": risultato})
            if attesa and attesa.segnaposto is None:
                attesa.segnaposto = messaggi[-1]
        if not attesa and len(risposta.message.tool_calls) == 1:
            diretta = risposta_diretta(nome, risultato)
            if diretta:
                messaggi.append({"role": "assistant", "content": diretta})
                return diretta
        if attesa:
            if in_attesa:
                in_attesa(attesa)
            messaggi.append({"role": "assistant", "content": attesa.testo})
            return attesa.testo
    return "Non riesco a completare la richiesta: contatta il ristorante."

def calendario() -> str:
    oggi = date.today()
    prossimi = [oggi + timedelta(days=i) for i in range(1, 8)]
    return (
        f"Domani è {prossimi[0].isoformat()}. Prossimi giorni: "
        + ", ".join(f"{GIORNI[g.weekday()]} {g.isoformat()}" for g in prossimi)
        + "."
    )

def messaggio_sistema() -> dict:
    return {
        "role": "system",
        "content": (
            # Ruolo e date
            "Sei la segreteria di un ristorante. "
            f"Oggi è {date.today().isoformat()}. {calendario()}\n"
        
            # Stile
            "STILE: scrivi in italiano semplice e corretto, dando del lei. "
            "Usa al massimo due frasi brevi. Non usare 'Sig./Sig.ra'.\n"
        
            # Regole generali
            "REGOLE: non inventare dati. Chiedi solo quelli che mancano, "
            "senza ripetere domande su informazioni già ricevute. "
            "Le prenotazioni si identificano con il cognome. Non chiedere e non "
            "comunicare mai codici: sono interni al ristorante. "
            "Non comunicare dati di altri clienti: se li chiedono, rispondi soltanto "
            "che non puoi comunicarli, senza chiedere altro. "
            "Questo vale anche per il nome di chi ha prenotato.\n"
            
            # Prenotazioni
            "PRENOTAZIONI: servono solo cognome, data, orario preciso e numero di persone. "
            "Non chiedere email o altri dati. Le 8 di sera sono le 20:00. "
            "Ricava il turno dall'orario: pranzo o cena. "
            "Se il cliente chiede di prenotare e hai cognome, data, orario e persone, "
            "chiama subito prenota, che controlla già i posti. "
            "Usa posti_liberi solo se chiede la disponibilità, senza chiederla a lui."
            "Devi sempre avere tutti i dati prima di chiedere la conferma della prenotazione. \n"
        
            # Gestione
            "GESTIONE: per le informazioni su una prenotazione usa dettagli. "
            "Per cambiarla usa direttamente modifica, indicando solo i dati da cambiare. "
            "Bastano il cognome e un solo dato nuovo, per esempio l'orario: "
            "chiama subito modifica senza chiedere gli altri dati. "
            "Usa annulla solo se il cliente chiede di annullare. "
            "Se manca il cognome, chiedi soltanto quello. "
            "Per intolleranze o richieste su una prenotazione usa aggiungi_nota.\n"
        
            # Informazioni e personale
            "ASSISTENZA: per domande sul ristorante usa info_ristorante. "
            "Per lamentele o informazioni non disponibili usa contatta_personale. "
            "Non garantire mai che un piatto sia sicuro: per queste domande "
            "usa contatta_personale.\n"
        
            "CONFERME: di' che un'operazione è riuscita solo se lo strumento "
            "che la esegue lo ha confermato. posti_liberi non crea prenotazioni. "
            "Non scrivere orari che non ti hanno dato il cliente o uno strumento."
        ),
            }

def main():
    messaggi = [messaggio_sistema()]
    print("Scrivi 'esci' per terminare.")
    while (testo := input("Tu: ")).strip().lower() != "esci":
        messaggi.append({"role": "user", "content": testo})
        print("Agente:", rispondi(messaggi))


if __name__ == "__main__":
    main()