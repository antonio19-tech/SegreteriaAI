"""Password dell'area proprietario.

Nel file password.json si salvano solo il sale e l'hash, mai la password.
Per cambiarla: esegui questo file.
"""
import getpass
import hashlib
import hmac
import json
import os
import sys
from pathlib import Path

FILE_PASSWORD = Path(__file__).parent / "password.json"
ITERAZIONI = 600_000
MINIMO = 8
TENTATIVI = 3


def chiedi(messaggio: str) -> str:
    # Nella console di PyCharm getpass può bloccarsi: serve un vero terminale
    if sys.stdin.isatty():
        return getpass.getpass(messaggio)
    return input(f"{messaggio}(sarà visibile) ")


def calcola(password: str, sale: bytes, iterazioni: int) -> bytes:
    return hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), sale, iterazioni)


def salva(password: str) -> None:
    sale = os.urandom(16)
    dati = {
        "sale": sale.hex(),
        "iterazioni": ITERAZIONI,
        "hash": calcola(password, sale, ITERAZIONI).hex(),
    }
    FILE_PASSWORD.write_text(json.dumps(dati), encoding="utf-8")


def verifica(password: str) -> bool:
    dati = json.loads(FILE_PASSWORD.read_text(encoding="utf-8"))
    ottenuto = calcola(password, bytes.fromhex(dati["sale"]), dati["iterazioni"])
    return hmac.compare_digest(ottenuto, bytes.fromhex(dati["hash"]))


def nuova_password() -> bool:
    password = chiedi(f"Nuova password (almeno {MINIMO} caratteri): ")
    if len(password) < MINIMO:
        print("Password troppo corta.")
        return False
    if chiedi("Ripeti la password: ") != password:
        print("Le due password non coincidono.")
        return False
    salva(password)
    print("Password salvata.")
    return True


def controlla_password() -> bool:
    for rimasti in range(TENTATIVI - 1, -1, -1):
        if verifica(chiedi("Password: ")):
            return True
        print(f"Password errata. Tentativi rimasti: {rimasti}.")
    return False


def accedi() -> bool:
    """True se chi sta usando il programma può entrare come proprietario."""
    if not FILE_PASSWORD.exists():
        print("Primo accesso: crea la password del proprietario.")
        return nuova_password()
    return controlla_password()


def cambia_password() -> None:
    if FILE_PASSWORD.exists() and not controlla_password():
        return
    nuova_password()


if __name__ == "__main__":
    cambia_password()
