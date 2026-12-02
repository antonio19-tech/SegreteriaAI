"""API per il proprietario: il server tiene i dati, il client li chiede qui.

Risponde solo in JSON, solo a chi ha fatto l'accesso con la password
(intestazione "Authorization: Bearer <gettone>"). Ascolta solo su questo PC:
il client si collega da qui e, se serve, lo apre sulla rete.
"""
import json
import secrets
import time
from datetime import date, timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlsplit

import auth as accesso
import management as g
import reservations as r
import room as sala
from settings import CAPIENZA, DATE_CHIUSURA, GIORNI, GIORNI_CHIUSURA, ORARI

PORTA = 8081
DURATA_SESSIONE = 12 * 3600
MAX_TENTATIVI = 5
BLOCCO = 300           # secondi di attesa dopo troppi tentativi sbagliati
MAX_CORPO = 10_000
GIORNI_INCASSI = 14
PER_PAGINA = 40
STATI = ("tutte", "attive", "annullate")


class Errore(Exception):
    """Errore da restituire al client: (codice HTTP, dati JSON)."""

    def __init__(self, codice: int, dati: dict):
        super().__init__(str(dati))
        self.codice, self.dati = codice, dati


# --- Dati -------------------------------------------------------------------

def giorno(data: str) -> str:
    d = date.fromisoformat(data)
    return f"{GIORNI[d.weekday()]} {d:%d/%m/%Y}"


def leggi_data(testo: str | None) -> str:
    try:
        return date.fromisoformat(testo or "").isoformat()
    except ValueError:
        return date.today().isoformat()


def chiuso(d: date) -> bool:
    return d.weekday() in GIORNI_CHIUSURA or d in DATE_CHIUSURA


def calendario(data: str) -> dict:
    turni = []
    for turno in ORARI:
        righe = g.prenotazioni(data, turno)
        coperti = sum(riga[3] for riga in righe)
        turni.append({
            "turno": turno, "coperti": coperti, "liberi": CAPIENZA - coperti,
            "prenotazioni": [
                {"orario": orario, "nome": nome, "persone": persone,
                 "note": note, "telefono": telefono}
                for _, orario, nome, persone, note, telefono in righe
            ],
        })
    return {"data": data, "giorno": giorno(data),
            "chiuso": chiuso(date.fromisoformat(data)), "turni": turni}


def storico(cerca: str, stato: str, pagina: int) -> dict:
    stato = stato if stato in STATI else "tutte"
    pagina = max(pagina, 0)
    righe = g.storico(cerca.strip()[:60], stato, PER_PAGINA + 1, pagina * PER_PAGINA)
    attive, annullate = g.conteggi()
    return {
        "attive": attive, "annullate": annullate, "pagina": pagina,
        "altre": len(righe) > PER_PAGINA,
        "prenotazioni": [
            {"codice": c, "nome": n, "telefono": t, "data": d, "giorno": giorno(d),
             "turno": tu, "orario": o, "persone": p, "note": no, "annullata_il": a}
            for c, n, t, d, tu, o, p, no, a in righe[:PER_PAGINA]
        ],
    }


def incassi() -> dict:
    oggi = date.today()
    inizio = oggi - timedelta(days=GIORNI_INCASSI - 1)
    registrati = dict(g.incassi_periodo(inizio.isoformat(), oggi.isoformat()))
    giorni, totale, d = [], 0, oggi
    while d >= inizio:
        iso = d.isoformat()
        if iso in registrati:
            stato, totale = "registrato", totale + registrati[iso]
        elif chiuso(d):
            stato = "chiuso"
        else:
            stato = "oggi" if d == oggi else "mancante"
        centesimi = registrati.get(iso)
        giorni.append({"data": iso, "giorno": giorno(iso), "stato": stato,
                       "importo": None if centesimi is None else g.euro(centesimi)})
        d -= timedelta(days=1)
    return {"ieri": (oggi - timedelta(days=1)).isoformat(), "oggi": oggi.isoformat(),
            "giorni": giorni, "totale": g.euro(totale)}


def salva_incasso(dati: dict) -> dict:
    try:
        data = date.fromisoformat(str(dati.get("data", ""))).isoformat()
    except ValueError:
        raise Errore(400, {"errore": "Data non valida."}) from None
    centesimi = g.leggi_importo(str(dati.get("importo", "")))
    if centesimi is None:
        raise Errore(400, {"errore": "Importo non valido. Esempi: 1250   1250,50   1.250,50"})
    try:
        g.registra_incasso(data, centesimi)
    except ValueError as errore:
        raise Errore(400, {"errore": str(errore)}) from None
    return {"messaggio": f"Salvato: {giorno(data)}, {g.euro(centesimi)}."}


def ripristina(dati: dict) -> dict:
    codice = str(dati.get("codice", ""))
    if not codice.isdigit():
        raise Errore(400, {"errore": "Richiesta non valida."})
    esito = r.ripristina(int(codice))
    if not esito.endswith("ripristinata."):
        raise Errore(400, {"errore": esito})
    return {"messaggio": esito}


def pianta(data: str, turno: str) -> dict:
    turno = turno if turno in ORARI else "cena"
    risposta = {"data": data, "giorno": giorno(data), "turno": turno,
                "configurata": sala.configurata(), "disposizione": None, "messaggio": ""}
    if not risposta["configurata"]:
        risposta["messaggio"] = "La sala non è ancora configurata: inserisci le misure."
        return risposta
    prenotate = [(nome, persone, orario)
                 for _, orario, nome, persone, _, _ in g.prenotazioni(data, turno)]
    try:
        esito = sala.piano(prenotate)
        if esito is None:
            risposta["messaggio"] = sala.descrivi(prenotate)
            return risposta
    except Exception as errore:  # la pagina non deve fermarsi per la sala
        risposta["messaggio"] = f"Non riesco a calcolare la disposizione ({type(errore).__name__})."
        return risposta
    dati = esito["sala"]
    capienza = dati["posti_per_tavolo"], dati["posti_persi_unione"]
    usati = esito["necessari"] + esito["extra"]
    risposta["disposizione"] = {
        "usati": usati, "necessari": esito["necessari"], "extra": esito["extra"],
        "extra_richiesti": esito["extra_richiesti"],
        "rimasti": esito["totale"] - usati,
        "posti_libero": capienza[0],
        "distanza": sala.frase_distanza(esito),
        "misure": f"{dati['larghezza_m']} x {dati['profondita_m']} m",
        "svg": sala.svg(esito),
        "gruppi": [
            {"etichetta": et, "colore": sala.colore(et, esito["etichette"]),
             "nome": f.nome, "orario": f.orario, "persone": f.persone,
             "tavoli": f.tavoli, "forma": f.forma,
             "posti": sala.posti_fila(f, *capienza)}
            for et, f in zip(esito["etichette"], esito["file"]) if f.nome
        ],
    }
    return risposta


def impostazioni_sala() -> dict:
    attuali = sala.leggi_impostazioni()
    return {
        "campi": [{"chiave": chiave, "descrizione": descrizione,
                   "valore": str(attuali.get(chiave, "")).replace(".", ",")}
                  for chiave, descrizione, *_ in sala.CAMPI],
        "ostacoli": len(attuali.get("ostacoli", [])),
    }


def salva_impostazioni_sala(dati: dict) -> dict:
    nuove, errori = sala.leggi_modulo(dati, sala.leggi_impostazioni())
    if nuove is None:
        raise Errore(400, {"errore": "Misure non valide.", "errori": errori})
    sala.salva_impostazioni(nuove)
    return {"messaggio": "Misure salvate."}


# --- Server -----------------------------------------------------------------

class Stato:
    def __init__(self, verifica=accesso.verifica):
        self.verifica = verifica
        self.sessioni: dict[str, float] = {}   # gettone -> scadenza
        self.errori: list[float] = []

    def bloccato(self) -> bool:
        ora = time.monotonic()
        self.errori = [t for t in self.errori if ora - t < BLOCCO]
        return len(self.errori) >= MAX_TENTATIVI

    def apri(self) -> str:
        ora = time.monotonic()
        self.sessioni = {k: v for k, v in self.sessioni.items() if v > ora}
        gettone = secrets.token_urlsafe(32)
        self.sessioni[gettone] = ora + DURATA_SESSIONE
        return gettone

    def valido(self, gettone: str) -> bool:
        return self.sessioni.get(gettone, 0) > time.monotonic()


def crea_gestore(stato: Stato):
    class Gestore(BaseHTTPRequestHandler):
        timeout = 15

        def invia(self, codice: int, dati: dict):
            corpo = json.dumps(dati, ensure_ascii=False).encode("utf-8")
            self.send_response(codice)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(corpo)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(corpo)

        def gettone(self) -> str:
            intestazione = self.headers.get("Authorization", "")
            return intestazione[7:] if intestazione.startswith("Bearer ") else ""

        def corpo(self) -> dict:
            try:
                lunghezza = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                raise Errore(400, {"errore": "Richiesta non valida."}) from None
            if not 0 <= lunghezza <= MAX_CORPO:
                raise Errore(413, {"errore": "Richiesta troppo grande."})
            if lunghezza == 0:
                return {}
            try:
                dati = json.loads(self.rfile.read(lunghezza))
            except ValueError:
                raise Errore(400, {"errore": "Richiesta non valida."}) from None
            if not isinstance(dati, dict):
                raise Errore(400, {"errore": "Richiesta non valida."})
            return dati

        def gestisci(self, metodo: str):
            try:
                parti = urlsplit(self.path)
                p = {k: v[0] for k, v in parse_qs(parti.query).items()}
                dati = self.corpo() if metodo == "POST" else {}
                if (metodo, parti.path) == ("POST", "/api/login"):
                    return self.invia(*self.accesso(dati))
                if not stato.valido(self.gettone()):
                    raise Errore(401, {"errore": "Accesso richiesto."})
                self.invia(200, self.risposta(metodo, parti.path, p, dati))
            except Errore as e:
                self.invia(e.codice, e.dati)
            except Exception as e:  # un errore non deve fermare il server
                print(f"Errore: {type(e).__name__}: {e}")
                self.invia(500, {"errore": "Errore del server."})

        def accesso(self, dati: dict) -> tuple[int, dict]:
            if stato.bloccato():
                return 429, {"errore": "Troppi tentativi sbagliati. Riprova tra qualche minuto."}
            if not accesso.FILE_PASSWORD.exists():
                return 503, {"errore": "Password non ancora creata: esegui auth.py sul PC."}
            if stato.verifica(str(dati.get("password", ""))):
                stato.errori.clear()
                return 200, {"gettone": stato.apri()}
            stato.errori.append(time.monotonic())
            return 401, {"errore": "Password errata."}

        def risposta(self, metodo: str, percorso: str, p: dict, dati: dict) -> dict:
            numero = p.get("p", "0")
            if metodo == "GET":
                if percorso == "/api/calendario":
                    return calendario(leggi_data(p.get("data")))
                if percorso == "/api/storico":
                    return storico(p.get("cerca", ""), p.get("stato", "tutte"),
                                   int(numero) if numero.isdigit() else 0)
                if percorso == "/api/incassi":
                    return incassi()
                if percorso == "/api/sala":
                    return pianta(leggi_data(p.get("data")), p.get("turno", "cena"))
                if percorso == "/api/sala/impostazioni":
                    return impostazioni_sala()
            elif metodo == "POST":
                if percorso == "/api/esci":
                    stato.sessioni.pop(self.gettone(), None)
                    return {}
                if percorso == "/api/incassi":
                    return salva_incasso(dati)
                if percorso == "/api/storico/ripristina":
                    return ripristina(dati)
                if percorso == "/api/sala/impostazioni":
                    return salva_impostazioni_sala(dati)
            raise Errore(404, {"errore": "Non trovato."})

        def do_GET(self):
            self.gestisci("GET")

        def do_POST(self):
            self.gestisci("POST")

        def log_message(self, *args):
            pass  # niente dati dei clienti nei log

    return Gestore


def main():
    if not accesso.FILE_PASSWORD.exists():
        print("Prima crea la password del proprietario: python auth.py")
        return
    # Solo su questo PC: dall'esterno si arriva attraverso il client
    server = HTTPServer(("127.0.0.1", PORTA), crea_gestore(Stato()))
    print(f"API del proprietario su http://127.0.0.1:{PORTA} (Ctrl+C per fermare).")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nChiusura.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
