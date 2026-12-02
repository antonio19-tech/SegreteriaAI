import sqlite3
from pathlib import Path

from settings import CAPIENZA

PERCORSO_DB = Path(__file__).parent / "restaurants.db"

db = sqlite3.connect(PERCORSO_DB)
db.execute("""CREATE TABLE IF NOT EXISTS prenotazioni (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    nome TEXT NOT NULL,
    telefono TEXT NOT NULL,
    data TEXT NOT NULL,
    turno TEXT NOT NULL,
    persone INTEGER NOT NULL CHECK (persone > 0),
    note TEXT NOT NULL DEFAULT '',
    orario TEXT NOT NULL DEFAULT ''
)""")

def leggi(codice: int, telefono: str) -> tuple | None:
    return db.execute(
        "SELECT data, orario, persone FROM prenotazioni "
        "WHERE id = ? AND telefono = ? AND annullata_il = ''",
        (codice, telefono),
    ).fetchone()

# Aggiunge lo storico anche ai database creati in precedenza.
# annullata_il vuoto = prenotazione attiva.
if "annullata_il" not in [c[1] for c in db.execute("PRAGMA table_info(prenotazioni)")]:
    with db:
        db.execute(
            "ALTER TABLE prenotazioni ADD COLUMN annullata_il TEXT NOT NULL DEFAULT ''"
        )

def trova(cognome: str, telefono: str, da: str = "") -> list[tuple]:
    """Prenotazioni (id, data, orario) di questo telefono per il cognome dato."""
    cercato = cognome.strip().casefold()
    righe = db.execute(
        "SELECT id, data, orario, nome FROM prenotazioni "
        "WHERE telefono = ? AND data >= ? AND annullata_il = '' "
        "ORDER BY data, orario",
        (telefono, da),
    ).fetchall()
    return [
        (codice, data, orario)
        for codice, data, orario, nome in righe
        if cercato and f" {nome.strip().casefold()}".endswith(f" {cercato}")
    ]

def posti_liberi(data: str, turno: str) -> int:
    occupati = db.execute(
        "SELECT COALESCE(SUM(persone), 0) FROM prenotazioni "
        "WHERE data = ? AND turno = ? AND annullata_il = ''",
        (data, turno),
    ).fetchone()[0]
    return CAPIENZA - occupati

def prenota(nome: str, telefono: str, data: str, turno: str, persone: int, orario: str = "") -> str:
    if persone <= 0:
        return "Numero di persone non valido."
    with db:
        # Blocca le altre scritture tra il controllo dei posti e l'inserimento
        db.execute("BEGIN IMMEDIATE")
        if persone > posti_liberi(data, turno):
            return "Posti non disponibili."
        cur = db.execute(
            "INSERT INTO prenotazioni (nome, telefono, data, turno, persone, orario) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (nome, telefono, data, turno, persone, orario),
        )
    return f"Prenotazione confermata, codice {cur.lastrowid}."

def annulla(codice: int, telefono: str) -> str:
    with db:
        cur = db.execute(
            "UPDATE prenotazioni SET annullata_il = datetime('now', 'localtime') "
            "WHERE id = ? AND telefono = ? AND annullata_il = ''",
            (codice, telefono),
        )
    if cur.rowcount == 0:
        return "Prenotazione non trovata."
    return "Prenotazione annullata."

def modifica(codice: int, telefono: str, data: str, turno: str, persone: int, orario: str = "") -> str:
    if persone <= 0:
        return "Numero di persone non valido."
    with db:
        db.execute("BEGIN IMMEDIATE")
        trovata = db.execute(
            "SELECT 1 FROM prenotazioni "
            "WHERE id = ? AND telefono = ? AND annullata_il = ''",
            (codice, telefono),
        ).fetchone()
        if trovata is None:
            return "Prenotazione non trovata."
        occupati = db.execute(
            "SELECT COALESCE(SUM(persone), 0) FROM prenotazioni "
            "WHERE data = ? AND turno = ? AND id != ? AND annullata_il = ''",
            (data, turno, codice),
        ).fetchone()[0]
        if persone > CAPIENZA - occupati:
            return "Posti non disponibili: la prenotazione resta invariata."
        db.execute(
            "UPDATE prenotazioni SET data = ?, turno = ?, persone = ?, orario = ? "
            "WHERE id = ?",
            (data, turno, persone, orario, codice),
        )
    return f"Prenotazione {codice} modificata."

def dettagli(codice: int, telefono: str) -> str:
    riga = db.execute(
        "SELECT nome, data, turno, orario, persone, note FROM prenotazioni "
        "WHERE id = ? AND telefono = ? AND annullata_il = ''",
        (codice, telefono),
    ).fetchone()
    if riga is None:
        return "Prenotazione non trovata."
    nome, data, turno, orario, persone, note = riga
    return (
        f"Prenotazione {codice}: nome {nome}, data {data}, turno {turno}, "
        f"orario {orario or 'non indicato'}, persone {persone}, "
        f"note: {note or 'nessuna'}."
    )

def aggiungi_nota(codice: int, telefono: str, nota: str) -> str:
    nota = nota.strip()
    if not nota:
        return "La nota è vuota."
    if len(nota) > 200:
        return "Nota troppo lunga: massimo 200 caratteri."
    with db:
        cur = db.execute(
            "UPDATE prenotazioni SET note = "
            "CASE WHEN note = '' THEN ? ELSE note || '; ' || ? END "
            "WHERE id = ? AND telefono = ? AND annullata_il = ''",
            (nota, nota, codice, telefono),
        )
    if cur.rowcount == 0:
        return "Prenotazione non trovata."
    return f"Nota aggiunta alla prenotazione {codice}."

def annullate() -> list[tuple]:
    """Solo per il personale: non va esposta tra gli strumenti dell'agente."""
    return db.execute(
        "SELECT id, nome, data, orario, persone, annullata_il FROM prenotazioni "
        "WHERE annullata_il != '' ORDER BY annullata_il DESC"
    ).fetchall()

def ripristina(codice: int) -> str:
    """Solo per il personale: riattiva una prenotazione annullata."""
    with db:
        db.execute("BEGIN IMMEDIATE")
        riga = db.execute(
            "SELECT data, turno, persone FROM prenotazioni "
            "WHERE id = ? AND annullata_il != ''",
            (codice,),
        ).fetchone()
        if riga is None:
            return "Nessuna prenotazione annullata con questo codice."
        data, turno, persone = riga
        if persone > posti_liberi(data, turno):
            return "Posti non disponibili: impossibile ripristinare."
        db.execute(
            "UPDATE prenotazioni SET annullata_il = '' WHERE id = ?", (codice,)
        )
    return f"Prenotazione {codice} ripristinata."
