"""Per il personale: elenca le prenotazioni annullate e ne ripristina una."""
import reservations as r


def main():
    annullate = r.annullate()
    if not annullate:
        print("Nessuna prenotazione annullata.")
        return
    for codice, nome, data, orario, persone, quando in annullate:
        print(f"{codice}: {nome}, {data} {orario}, persone {persone} "
              f"(annullata il {quando})")
    scelta = input("Codice da ripristinare (Invio per uscire): ").strip()
    if scelta.isdigit():
        print(r.ripristina(int(scelta)))


if __name__ == "__main__":
    main()
