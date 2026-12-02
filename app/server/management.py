"""Dati per il proprietario: statistiche sulle prenotazioni e incassi.

Non va importato da agent.py: i clienti non devono poter usare queste funzioni.
"""
from datetime import date
from decimal import Decimal, InvalidOperation
import re

import reservations as r


def crea_tabella(db) -> None:
    with db:
        db.execute(
            "CREATE TABLE IF NOT EXISTS incassi ("
            "data TEXT PRIMARY KEY, "
            "centesimi INTEGER NOT NULL CHECK (centesimi >= 0), "
            "registrato_il TEXT NOT NULL)"
        )


crea_tabella(r.db)


def prenotazioni(data: str, turno: str = "") -> list[tuple]:
    """Prenotazioni attive: (turno, orario, nome, persone, note, telefono)."""
    return r.db.execute(
        "SELECT turno, orario, nome, persone, note, telefono FROM prenotazioni "
        "WHERE data = ? AND annullata_il = '' AND (? = '' OR turno = ?) "
        "ORDER BY orario, nome",
        (data, turno, turno),
    ).fetchall()


def annullamenti(dal: str, al: str) -> list[tuple]:
    """Annullamenti fatti nel periodo: (annullata_il, nome, data, orario, persone)."""
    return r.db.execute(
        "SELECT annullata_il, nome, data, orario, persone FROM prenotazioni "
        "WHERE annullata_il != '' AND substr(annullata_il, 1, 10) BETWEEN ? AND ? "
        "ORDER BY annullata_il",
        (dal, al),
    ).fetchall()


def leggi_importo(testo: str) -> int | None:
    """Converte '1250', '1250,50' o '1.250,50' in centesimi."""
    testo = testo.strip().replace("€", "").strip()
    if not re.fullmatch(r"(\d{1,3}(\.\d{3})+|\d+)(,\d{1,2})?", testo):
        return None
    try:
        return int(Decimal(testo.replace(".", "").replace(",", ".")) * 100)
    except InvalidOperation:
        return None


def euro(centesimi: int) -> str:
    intero, resto = divmod(centesimi, 100)
    return f"{intero:,}".replace(",", ".") + f",{resto:02d} €"


def incasso(data: str) -> int | None:
    riga = r.db.execute(
        "SELECT centesimi FROM incassi WHERE data = ?", (data,)
    ).fetchone()
    return None if riga is None else riga[0]


def registra_incasso(data: str, centesimi: int) -> None:
    """Salva l'incasso del giorno, sostituendo l'eventuale valore precedente."""
    if date.fromisoformat(data) > date.today():
        raise ValueError("Non si può registrare l'incasso di un giorno futuro.")
    with r.db:
        r.db.execute(
            "INSERT OR REPLACE INTO incassi (data, centesimi, registrato_il) "
            "VALUES (?, ?, datetime('now', 'localtime'))",
            (data, centesimi),
        )


def incassi_periodo(dal: str, al: str) -> list[tuple]:
    return r.db.execute(
        "SELECT data, centesimi FROM incassi WHERE data BETWEEN ? AND ? ORDER BY data",
        (dal, al),
    ).fetchall()


def storico(cerca: str = "", stato: str = "tutte", limite: int = 50,
            offset: int = 0) -> list[tuple]:
    """Tutte le prenotazioni, dalla più recente: attive e annullate.

    Restituisce (id, nome, telefono, data, turno, orario, persone, note, annullata_il).
    Il nome si cerca anche in parte, senza distinguere maiuscole.
    """
    condizioni, parametri = [], []
    if stato == "attive":
        condizioni.append("annullata_il = ''")
    elif stato == "annullate":
        condizioni.append("annullata_il != ''")
    cerca = cerca.strip()
    if cerca:
        speciali = cerca.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        condizioni.append("nome LIKE ? ESCAPE '\\'")
        parametri.append(f"%{speciali}%")
    dove = f"WHERE {' AND '.join(condizioni)} " if condizioni else ""
    return r.db.execute(
        "SELECT id, nome, telefono, data, turno, orario, persone, note, annullata_il "
        f"FROM prenotazioni {dove}ORDER BY data DESC, orario DESC, id DESC "
        "LIMIT ? OFFSET ?",
        (*parametri, limite, offset),
    ).fetchall()


def conteggi() -> tuple[int, int]:
    """(prenotazioni attive, prenotazioni annullate)."""
    return r.db.execute(
        "SELECT COALESCE(SUM(annullata_il = ''), 0), "
        "COALESCE(SUM(annullata_il != ''), 0) FROM prenotazioni"
    ).fetchone()

