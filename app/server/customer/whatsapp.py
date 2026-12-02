"""Collega la segreteria a WhatsApp (Cloud API di Meta).

    python run_whatsapp.py           riceve i messaggi veri da WhatsApp
    python run_whatsapp.py simula    prova la chat nel terminale, senza account Meta

Le chiavi stanno in whatsapp.json: non vanno condivise né caricate online.
"""
import hashlib
import hmac
import json
import queue
import re
import secrets
import sys
import threading
import urllib.error
import urllib.request
from collections import OrderedDict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

FILE_CHIAVI = Path(__file__).parent.parent / "whatsapp.json"
PORTA = 8000
PERCORSO = "/webhook"
MAX_CORPO = 1_000_000      # byte
MAX_RICORDATI = 1000       # messaggi ricordati per scartare i doppioni
CHIAVI = ("token", "phone_number_id", "app_secret", "verify_token", "versione_api")

SOLO_TESTO = "Posso leggere solo messaggi di testo."
SENZA_NUMERO = ("Non riesco a vedere il suo numero di telefono, che serve per le "
                "prenotazioni. La preghiamo di chiamare il ristorante.")
ERRORE = "Si è verificato un problema. Riprovi tra poco o chiami il ristorante."


# --- Impostazioni -----------------------------------------------------------

def leggi_chiavi(percorso: Path = FILE_CHIAVI) -> dict:
    if not percorso.exists():
        modello = dict.fromkeys(CHIAVI, "")
        modello["verify_token"] = secrets.token_urlsafe(24)
        modello["versione_api"] = "v26.0"
        percorso.write_text(json.dumps(modello, indent=2), encoding="utf-8")
        raise SystemExit(f"Ho creato {percorso.name}: compilalo e riavvia.")
    chiavi = json.loads(percorso.read_text(encoding="utf-8"))
    mancanti = [c for c in CHIAVI if not str(chiavi.get(c, "")).strip()]
    if mancanti:
        raise SystemExit(f"In {percorso.name} mancano: {', '.join(mancanti)}.")
    return {c: str(chiavi[c]).strip() for c in CHIAVI}


# --- Messaggi in arrivo -----------------------------------------------------

def firma_valida(corpo: bytes, firma: str, app_secret: str) -> bool:
    """Controlla che la richiesta arrivi davvero da Meta."""
    attesa = "sha256=" + hmac.new(app_secret.encode(), corpo, hashlib.sha256).hexdigest()
    return hmac.compare_digest(attesa.encode(), (firma or "").encode())


def estrai_messaggi(dati: dict, phone_number_id: str) -> list[dict]:
    """Prende i messaggi diretti al nostro numero. Il telefono è quello
    indicato da WhatsApp, mai quello scritto nel testo."""
    trovati = []
    try:
        for voce in dati.get("entry", []):
            for modifica in voce.get("changes", []):
                valore = modifica.get("value", {})
                if valore.get("metadata", {}).get("phone_number_id") != phone_number_id:
                    continue
                for m in valore.get("messages", []):
                    numero = str(m.get("from", ""))
                    testo = None
                    if m.get("type") == "text":
                        testo = str(m.get("text", {}).get("body", ""))
                    trovati.append({
                        "id": str(m.get("id", "")),
                        # Chi usa un nome utente può non avere il numero
                        "telefono": numero if re.fullmatch(r"\d{6,15}", numero) else "",
                        "utente": str(m.get("from_user_id", "")),
                        "testo": testo,
                    })
    except (AttributeError, TypeError):
        return []  # struttura inattesa
    return [m for m in trovati if m["id"]]


class Doppioni:
    """Meta può consegnare due volte lo stesso messaggio."""

    def __init__(self, limite: int = MAX_RICORDATI):
        self.visti = OrderedDict()
        self.limite = limite
        self.blocco = threading.Lock()

    def nuovo(self, codice: str) -> bool:
        with self.blocco:
            if codice in self.visti:
                return False
            self.visti[codice] = None
            if len(self.visti) > self.limite:
                self.visti.popitem(last=False)
            return True


def crea_gestore(chiavi: dict, coda: queue.Queue):
    doppioni = Doppioni()

    class Gestore(BaseHTTPRequestHandler):
        timeout = 15

        def risposta(self, codice: int, testo: str = ""):
            corpo = testo.encode("utf-8")
            self.send_response(codice)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.send_header("Content-Length", str(len(corpo)))
            self.end_headers()
            self.wfile.write(corpo)

        def do_GET(self):
            """Verifica dell'indirizzo, richiesta da Meta durante la configurazione."""
            parti = urlsplit(self.path)
            parametri = {k: v[0] for k, v in parse_qs(parti.query).items()}
            if (parti.path == PERCORSO
                    and parametri.get("hub.mode") == "subscribe"
                    and hmac.compare_digest(
                        parametri.get("hub.verify_token", "").encode(),
                        chiavi["verify_token"].encode())):
                self.risposta(200, parametri.get("hub.challenge", ""))
            else:
                self.risposta(403)

        def do_POST(self):
            if urlsplit(self.path).path != PERCORSO:
                return self.risposta(404)
            try:
                lunghezza = int(self.headers.get("Content-Length", ""))
            except ValueError:
                return self.risposta(411)
            if not 0 < lunghezza <= MAX_CORPO:
                return self.risposta(413)
            corpo = self.rfile.read(lunghezza)
            if not firma_valida(corpo, self.headers.get("X-Hub-Signature-256", ""),
                                chiavi["app_secret"]):
                return self.risposta(403)
            try:
                dati = json.loads(corpo)
            except ValueError:
                return self.risposta(400)
            if isinstance(dati, dict):
                for m in estrai_messaggi(dati, chiavi["phone_number_id"]):
                    if doppioni.nuovo(m["id"]):
                        coda.put(m)
            # Si risponde subito: il modello lavora dopo
            self.risposta(200, "ok")

        def log_message(self, *args):
            pass  # niente dati dei clienti nei log del server

    return Gestore


# --- Messaggi in uscita -----------------------------------------------------

def invia(chiavi: dict, destinatario: dict, testo: str) -> None:
    corpo = {"messaging_product": "whatsapp", "type": "text",
             "text": {"body": testo[:4000]}}
    if destinatario["telefono"]:
        corpo["to"] = destinatario["telefono"]
    elif destinatario["utente"]:
        corpo["recipient"] = destinatario["utente"]
    else:
        return
    richiesta = urllib.request.Request(
        f"https://graph.facebook.com/{chiavi['versione_api']}/"
        f"{chiavi['phone_number_id']}/messages",
        data=json.dumps(corpo).encode("utf-8"),
        headers={"Authorization": f"Bearer {chiavi['token']}",
                 "Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(richiesta, timeout=20):
            pass
    except urllib.error.HTTPError as e:
        print(f"Invio rifiutato ({e.code}): {e.read().decode(errors='replace')[:500]}")
    except OSError as e:
        print(f"Invio non riuscito: {e}")


def elabora(segreteria, messaggio: dict) -> str:
    if not messaggio["telefono"]:
        return SENZA_NUMERO
    if messaggio["testo"] is None:
        return SOLO_TESTO
    try:
        return segreteria.rispondi(messaggio["telefono"], messaggio["testo"])
    except Exception as e:  # un errore non deve fermare il programma
        print(f"Errore nell'elaborare un messaggio: {type(e).__name__}: {e}")
        return ERRORE


# --- Avvio ------------------------------------------------------------------

def simula(segreteria) -> None:
    while True:
        numero = input("Numero di prova (invio = 393330000000): ").strip()
        numero = numero or "393330000000"
        if re.fullmatch(r"\d{6,15}", numero):
            break
        print("Scrivi solo cifre, oppure premi Invio.")
    print("Scrivi come su WhatsApp. 'esci' per terminare.")
    while (testo := input("Cliente: ")).strip().lower() != "esci":
        print("Ristorante:", segreteria.rispondi(numero, testo))


def main():
    from customer.conversations import Segreteria

    if sys.argv[1:] == ["simula"]:
        return simula(Segreteria())
    chiavi = leggi_chiavi()
    segreteria = Segreteria()
    coda = queue.Queue(maxsize=200)
    # Solo in locale: dall'esterno ci si arriva attraverso il tunnel
    server = ThreadingHTTPServer(("127.0.0.1", PORTA), crea_gestore(chiavi, coda))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    print(f"In ascolto su http://127.0.0.1:{PORTA}{PERCORSO} (Ctrl+C per fermare).")
    try:
        while True:
            try:
                messaggio = coda.get(timeout=1)  # permette Ctrl+C su Windows
            except queue.Empty:
                continue
            invia(chiavi, messaggio, elabora(segreteria, messaggio))
    except KeyboardInterrupt:
        print("\nChiusura.")
    finally:
        server.shutdown()


if __name__ == "__main__":
    main()
