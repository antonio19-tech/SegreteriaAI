"""Prove dal terminale: chat del cliente e area del proprietario.

Per usare le app vere si avviano due programmi (vedi README):
    python run_api.py        server per il proprietario
    python run_whatsapp.py   server per i clienti
"""
from customer import agent as customer
from owner import agent as owner


def main():
    while True:
        print("\n1) Cliente (prova in chat)\n2) Proprietario\n0) Esci")
        scelta = input("Scelta: ").strip()
        if scelta == "1":
            customer.main()
        elif scelta == "2":
            owner.main()  # chiede la password
        elif scelta == "0":
            return
        else:
            print("Scelta non valida.")


if __name__ == "__main__":
    main()
