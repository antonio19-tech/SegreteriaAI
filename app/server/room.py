"""Disposizione dei tavoli per un turno, con ricerca a backtracking.

Ogni gruppo riceve una fila di tavoli uniti per il lato corto della fila, in
orizzontale o in verticale. Con p posti per tavolo e q posti persi a ogni unione:
k tavoli = k*p - (k-1)*q. Se le file dritte non ci stanno, i gruppi più grandi
(da 3 tavoli) si dispongono a L o a U; ogni angolo toglie un posto in più.
Le impostazioni si chiedono al primo accesso e stanno in config.json,
sezione "sala". Per rifarle: scrivi "configura sala" nell'area proprietario.
"""
import json
import string
from dataclasses import dataclass, replace
from math import ceil
from pathlib import Path

FILE_CONFIG = Path(__file__).parent / "config.json"
LIMITE_NODI = 20_000  # tentativi massimi prima di rinunciare


ANGOLI = {"dritta": 0, "L": 1, "U": 2}   # posti persi agli angoli
MIN_TAVOLI = {"L": 3, "U": 4}
SPAZIO_INTERNO_U = 80                    # cm liberi tra i due bracci di una U


@dataclass
class Fila:
    nome: str       # "" per un tavolo libero
    persone: int
    orario: str
    tavoli: int
    forma: str = "dritta"   # "dritta", "L" o "U"
    lato_a: int = 0         # L/U: tavoli sul lato di base
    lato_b: int = 0         # L/U: tavoli su ogni braccio

    def misure(self, lungo: int, corto: int) -> list[tuple]:
        """Ingombro (larghezza, altezza) nelle due orientazioni possibili."""
        if self.forma == "dritta":
            return list(dict.fromkeys([(self.tavoli * lungo, corto),
                                       (corto, self.tavoli * lungo)]))
        w, h = self.lato_a * lungo, corto + self.lato_b * lungo
        return list(dict.fromkeys([(w, h), (h, w)]))

    def chiave(self) -> tuple:
        return (self.forma, self.tavoli, self.lato_a, self.lato_b)


def leggi_impostazioni() -> dict:
    return json.loads(FILE_CONFIG.read_text(encoding="utf-8")).get("sala", {})


def configurata() -> bool:
    return leggi_impostazioni().get("configurata", False)


def salva_impostazioni(sala: dict) -> None:
    dati = json.loads(FILE_CONFIG.read_text(encoding="utf-8"))
    dati["sala"] = {**sala, "configurata": True}
    # Scrive prima un file temporaneo: un'interruzione non rovina config.json
    temporaneo = FILE_CONFIG.with_suffix(".tmp")
    temporaneo.write_text(
        json.dumps(dati, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    temporaneo.replace(FILE_CONFIG)


def tavoli_necessari(persone: int, per_tavolo: int = 4, persi: int = 2) -> int:
    if persone <= per_tavolo:
        return 1
    return ceil((persone - persi) / (per_tavolo - persi))


def posti(tavoli: int, per_tavolo: int = 4, persi: int = 2) -> int:
    return tavoli * per_tavolo - (tavoli - 1) * persi


def posti_fila(f: "Fila", per_tavolo: int = 4, persi: int = 2) -> int:
    return posti(f.tavoli, per_tavolo, persi) - ANGOLI[f.forma]


def cm(metri: float) -> int:
    return round(metri * 100)


def dividi(forma: str, k: int, lungo: int, corto: int) -> tuple | None:
    """Come ripartire k tavoli tra base e bracci; la forma più compatta, o None."""
    if forma == "L":
        scelte = [(k - b, b) for b in range(1, k - 1)]
    else:
        scelte = [(k - 2 * b, b) for b in range(1, k // 2 + 1)
                  if k - 2 * b >= 2
                  and (k - 2 * b) * lungo - 2 * corto >= SPAZIO_INTERNO_U]
    if not scelte:
        return None
    return min(scelte, key=lambda ab: (max(ab[0] * lungo, corto + ab[1] * lungo),
                                       ab[0] * lungo * (corto + ab[1] * lungo)))


def come_forma(f: "Fila", forma: str, per_tavolo: int, persi: int,
               lungo: int, corto: int) -> "Fila | None":
    """Lo stesso gruppo a L o a U, con tavoli sufficienti per le sue persone."""
    k = MIN_TAVOLI[forma]
    while posti(k, per_tavolo, persi) - ANGOLI[forma] < f.persone:
        k += 1
    for tavoli in range(k, k + 6):
        lati = dividi(forma, tavoli, lungo, corto)
        if lati:
            return replace(f, tavoli=tavoli, forma=forma, lato_a=lati[0], lato_b=lati[1])
    return None


def celle(f: "Fila", x: int, y: int, w: int, h: int, lungo: int, corto: int) -> list[tuple]:
    """I singoli tavoli di un gruppo a L o a U dentro il suo ingombro (x, y, w, h)."""
    a, b = f.lato_a, f.lato_b
    if (w, h) == (a * lungo, corto + b * lungo):
        trovate = [(x + i * lungo, y, lungo, corto) for i in range(a)]
        destra = [(x + w - corto, y + corto + j * lungo, corto, lungo) for j in range(b)]
        trovate += destra
        if f.forma == "U":
            trovate += [(x, y + corto + j * lungo, corto, lungo) for j in range(b)]
    else:
        trovate = [(x, y + i * lungo, corto, lungo) for i in range(a)]
        trovate += [(x + corto + j * lungo, y + h - corto, lungo, corto) for j in range(b)]
        if f.forma == "U":
            trovate += [(x + corto + j * lungo, y, lungo, corto) for j in range(b)]
    return trovate


def cerca(file: list[Fila], sala: dict,
          limite: int = LIMITE_NODI) -> list[tuple] | None:
    """Posizione (x, y, larghezza, profondità) in cm per ogni fila, oppure None.

    Tra due file, e tra file e pareti o ostacoli, resta almeno lo spazio richiesto.
    Si provano solo le posizioni a ridosso di pareti, ostacoli o altre file.
    """
    largo, profondo = cm(sala["larghezza_m"]), cm(sala["profondita_m"])
    lungo, corto = cm(sala["tavolo_lunghezza_m"]), cm(sala["tavolo_larghezza_m"])
    spazio = cm(sala["spazio_m"])
    ostacoli = [tuple(cm(v) for v in o) for o in sala.get("ostacoli", [])]
    scelte = []
    nodi = 0

    def libera(x, y, w, h):
        return all(
            x + w + spazio <= a or a + c + spazio <= x
            or y + h + spazio <= b or b + d + spazio <= y
            for a, b, c, d in ostacoli + scelte
        )

    def prova(i):
        nonlocal nodi
        if i == len(file):
            return True
        chiave = file[i].chiave()
        occupati = ostacoli + scelte
        xs = {spazio} | {a + c + spazio for a, _, c, _ in occupati}
        ys = {spazio} | {b + d + spazio for _, b, _, d in occupati}
        candidati = []
        for w, h in file[i].misure(lungo, corto):
            candidati += [
                (y, w < h, x, w, h) for x in xs for y in ys
                if x + w <= largo - spazio and y + h <= profondo - spazio
            ]
        # Prima in alto, poi in orizzontale, poi a sinistra: sala compatta
        for y, _, x, w, h in sorted(candidati):
            # File di uguale lunghezza sono intercambiabili: evita ripetizioni
            if i and file[i - 1].chiave() == chiave:
                px, py, _, _ = scelte[i - 1]
                if (y, x) < (py, px):
                    continue
            if not libera(x, y, w, h):
                continue
            nodi += 1
            if nodi > limite:
                return False
            scelte.append((x, y, w, h))
            if prova(i + 1):
                return True
            scelte.pop()
        return False

    return scelte if prova(0) else None


def distanze_rispettate(posizioni: list[tuple], sala: dict, spazio: int) -> bool:
    """Almeno "spazio" cm tra le file, dagli ostacoli e dalle pareti."""
    largo, profondo = cm(sala["larghezza_m"]), cm(sala["profondita_m"])
    ostacoli = [tuple(cm(v) for v in o) for o in sala.get("ostacoli", [])]
    for i, (x, y, w, h) in enumerate(posizioni):
        if x < spazio or y < spazio or x + w > largo - spazio or y + h > profondo - spazio:
            return False
        for a, b, c, d in posizioni[i + 1:] + ostacoli:
            if not (x + w + spazio <= a or a + c + spazio <= x
                    or y + h + spazio <= b or b + d + spazio <= y):
                return False
    return True


def centra(posizioni: list[tuple], sala: dict) -> list[tuple]:
    """Ripartisce in parti uguali lo spazio libero tra le righe e al loro interno."""
    largo, profondo = cm(sala["larghezza_m"]), cm(sala["profondita_m"])
    righe = {}
    for i, posizione in enumerate(posizioni):
        righe.setdefault(posizione[1], []).append(i)
    altezze = {y: max(posizioni[i][3] for i in indici) for y, indici in righe.items()}
    vuoto_y = (profondo - sum(altezze.values())) // (len(righe) + 1)
    nuove = list(posizioni)
    y_nuova = vuoto_y
    for y in sorted(righe):
        indici = sorted(righe[y], key=lambda i: posizioni[i][0])
        vuoto_x = (largo - sum(posizioni[i][2] for i in indici)) // (len(indici) + 1)
        x_nuova = vuoto_x
        for i in indici:
            _, _, w, h = posizioni[i]
            nuove[i] = (x_nuova, y_nuova + (altezze[y] - h) // 2, w, h)
            x_nuova += w + vuoto_x
        y_nuova += altezze[y] + vuoto_y
    return nuove


def distanza_minima(posizioni: list[tuple], sala: dict) -> int:
    """La distanza più piccola presente nella disposizione, in cm (-1 se non valida)."""
    basso, alto = -1, max(cm(sala["larghezza_m"]), cm(sala["profondita_m"]))
    while basso < alto:
        prova = (basso + alto + 1) // 2
        if distanze_rispettate(posizioni, sala, prova):
            basso = prova
        else:
            alto = prova - 1
    return basso


def griglia(file: list[Fila], sala: dict) -> tuple:
    """Disposizione ordinata: file orizzontali su righe equilibrate.

    Prova ogni numero di righe e tiene quello con le distanze maggiori.
    Restituisce (posizioni, distanza); distanza -1 se nessuna è valida.
    """
    lungo, corto = cm(sala["tavolo_lunghezza_m"]), cm(sala["tavolo_larghezza_m"])
    migliore = (None, -1)
    for numero_righe in range(1, len(file) + 1):
        righe = [[] for _ in range(numero_righe)]
        occupato = [0] * numero_righe
        # Le file più lunghe per prime, sempre nella riga più scarica
        for i in sorted(range(len(file)), key=lambda i: -file[i].tavoli):
            r = occupato.index(min(occupato))
            righe[r].append(i)
            occupato[r] += file[i].tavoli
        iniziali = [None] * len(file)
        for r, indici in enumerate(righe):
            for colonna, i in enumerate(indici):
                # Coordinate provvisorie: servono solo a indicare riga e ordine
                larghezza, altezza = file[i].misure(lungo, corto)[0]
                iniziali[i] = (colonna, r, larghezza, altezza)
        posizioni = centra(iniziali, sala)
        distanza = distanza_minima(posizioni, sala)
        if distanza > migliore[1]:
            migliore = (posizioni, distanza)
    return migliore


def distribuisci(file: list[Fila], sala: dict, posizioni: list[tuple]) -> tuple:
    """Allarga le distanze finché i tavoli ci stanno: (posizioni, distanza in cm)."""
    minimo = cm(sala["spazio_m"])
    ordinate, comoda = griglia(file, sala)
    # Con almeno 2 m (o il minimo richiesto, se maggiore) si preferisce l'ordine
    if comoda >= max(minimo, 200):
        return ordinate, comoda
    basso, alto = minimo, min(cm(sala["larghezza_m"]), cm(sala["profondita_m"])) // 2
    distanza = minimo
    # Ricerca binaria sulla distanza, a passi di 10 cm
    while alto - basso >= 10:
        prova = (basso + alto + 1) // 2
        trovate = cerca(file, dict(sala, spazio_m=prova / 100), limite=2_000)
        if trovate is None:
            alto = prova - 1
        else:
            basso, posizioni, distanza = prova, trovate, prova
    centrate = centra(posizioni, sala)
    # La centratura vale solo se non avvicina troppo e non tocca ostacoli
    if distanze_rispettate(centrate, sala, distanza):
        posizioni = centrate
    if comoda >= distanza:
        return ordinate, comoda
    return posizioni, distanza


def prova_con_extra(file: list[Fila], sala: dict) -> dict | None:
    """Sistema le file e aggiunge più tavoli liberi possibile; None se non ci stanno."""
    necessari = sum(f.tavoli for f in file)
    if necessari > sala["tavoli_totali"]:
        return None
    massimo = min(sala["tavoli_extra"], sala["tavoli_totali"] - necessari)
    for extra in range(massimo, -1, -1):
        tutte = file + [Fila("", 0, "", 1) for _ in range(extra)]
        posizioni = cerca(tutte, sala)
        if posizioni is not None:
            posizioni, distanza = distribuisci(tutte, sala, posizioni)
            return {"necessari": necessari, "extra": extra, "file": tutte,
                    "posizioni": posizioni, "distanza": distanza}
    return None


def prova_con_forme(file: list[Fila], sala: dict) -> dict | None:
    """Se le file dritte non ci stanno: i gruppi più grandi a L, poi a U."""
    capienza = sala["posti_per_tavolo"], sala["posti_persi_unione"]
    lungo, corto = cm(sala["tavolo_lunghezza_m"]), cm(sala["tavolo_larghezza_m"])
    grandi = [i for i, f in enumerate(file) if f.nome and f.tavoli >= 3]
    for quanti in range(1, len(grandi) + 1):
        for forma in ("L", "U"):
            nuove = list(file)
            for i in grandi[:quanti]:
                nuove[i] = (come_forma(file[i], forma, *capienza, lungo, corto)
                            or come_forma(file[i], "L", *capienza, lungo, corto)
                            or file[i])
            trovato = prova_con_extra(nuove, sala)
            if trovato:
                return trovato
    return None


def disponi(prenotazioni: list[tuple], sala: dict) -> dict:
    """prenotazioni: lista di (nome, persone, orario).

    Prima sistema le prenotazioni, poi aggiunge i tavoli liberi che ci stanno.
    """
    capienza = sala["posti_per_tavolo"], sala["posti_persi_unione"]
    file = sorted(
        (Fila(n, p, o, tavoli_necessari(p, *capienza)) for n, p, o in prenotazioni),
        key=lambda f: (-f.tavoli, f.orario, f.nome),
    )
    necessari = sum(f.tavoli for f in file)
    risultato = {
        "necessari": necessari, "totale": sala["tavoli_totali"],
        "extra_richiesti": sala["tavoli_extra"], "extra": 0,
        "file": file, "posizioni": None,
    }
    if necessari > sala["tavoli_totali"]:
        return risultato
    trovato = prova_con_extra(file, sala) or prova_con_forme(file, sala)
    if trovato:
        risultato.update(trovato)
    return risultato


def mappa(posizioni: list[tuple], etichette: list[str], sala: dict,
          file: list[Fila] | None = None) -> str:
    largo, profondo = cm(sala["larghezza_m"]), cm(sala["profondita_m"])
    # Ogni carattere doppio rappresenta un quadrato di lato "unita" cm
    unita = max(20, ceil(largo / 40))
    oggetti = [(tuple(cm(v) for v in o), "#") for o in sala.get("ostacoli", [])]
    lungo, corto = cm(sala["tavolo_lunghezza_m"]), cm(sala["tavolo_larghezza_m"])
    for i, (posizione, etichetta) in enumerate(zip(posizioni, etichette)):
        if file and file[i].forma != "dritta":
            oggetti += [(c, etichetta) for c in celle(file[i], *posizione, lungo, corto)]
        else:
            oggetti.append((posizione, etichetta))

    def segno(px, py):
        for (x, y, w, h), simbolo in oggetti:
            if x <= px < x + w and y <= py < y + h:
                return simbolo
        return "."

    righe = [
        "|" + "".join(segno(x, y) * 2 for x in range(unita // 2, largo, unita)) + "|"
        for y in range(unita // 2, profondo, unita)
    ]
    bordo = "+" + "-" * (len(righe[0]) - 2) + "+"
    return "\n".join([bordo, *righe, bordo])


def assegna_etichette(file: list[Fila]) -> list[str]:
    lettere = iter(string.ascii_uppercase + string.ascii_lowercase + string.digits)
    return [next(lettere) if f.nome else "+" for f in file]


def piano(prenotazioni: list[tuple], sala: dict | None = None) -> dict | None:
    """Come descrivi, ma restituisce i dati; None se non c'è una disposizione."""
    sala = sala or leggi_impostazioni()
    if not sala.get("configurata"):
        return None
    esito = disponi(prenotazioni, sala)
    if esito["necessari"] > esito["totale"] or esito["posizioni"] is None:
        return None
    esito["sala"] = sala
    esito["etichette"] = assegna_etichette(esito["file"])
    return esito


def riepilogo(esito: dict) -> list[str]:
    """Le frasi che spiegano la disposizione, senza la mappa."""
    sala, necessari, totale = esito["sala"], esito["necessari"], esito["totale"]
    usati = necessari + esito["extra"]
    testo = [
        f"Prendi dal magazzino {usati} tavoli: {necessari} per le prenotazioni, "
        f"{esito['extra']} liberi. Ne restano {totale - usati}."
    ]
    capienza = sala["posti_per_tavolo"], sala["posti_persi_unione"]
    if esito["extra"] < esito["extra_richiesti"]:
        testo.append(f"Attenzione: richiesti {esito['extra_richiesti']} tavoli liberi, "
                     f"posso aggiungerne solo {esito['extra']}.")
    for etichetta, f in zip(esito["etichette"], esito["file"]):
        if f.nome:
            forma = "" if f.forma == "dritta" else f" a {f.forma}"
            testo.append(f"  {etichetta}: {f.nome}, {f.persone} persone, {f.orario} | "
                         f"tavoli uniti: {f.tavoli}{forma} ({posti_fila(f, *capienza)} posti)")
    if esito["extra"]:
        testo.append(f"  +: tavolo libero ({capienza[0]} posti), "
                     f"quantità: {esito['extra']}")
    return testo


def frase_distanza(esito: dict) -> str:
    distanza = f"{esito['distanza'] / 100:.2f}".replace(".", ",")
    return f"Tra le file, e dalle pareti, ci sono almeno {distanza} m."


def descrivi(prenotazioni: list[tuple], sala: dict | None = None) -> str:
    sala = sala or leggi_impostazioni()
    if not sala.get("configurata"):
        return 'Sala non ancora configurata: scrivi "configura sala".'
    esito = disponi(prenotazioni, sala)
    necessari, totale = esito["necessari"], esito["totale"]
    if necessari > totale:
        return (f"Tavoli insufficienti: per le prenotazioni ne servono {necessari}, "
                f"ne hai {totale}.")
    if esito["posizioni"] is None:
        return (f"Servono {necessari} tavoli, ma non ho trovato una disposizione che "
                "stia in sala con i passaggi richiesti. Controlla le misure.")
    esito["sala"] = sala
    esito["etichette"] = assegna_etichette(esito["file"])
    testo = riepilogo(esito)
    testo.append(mappa(esito["posizioni"], esito["etichette"], sala, esito["file"]))
    testo.append(frase_distanza(esito))
    testo.append(f"Sala {sala['larghezza_m']} x {sala['profondita_m']} m. "
                 "Controlla la disposizione prima di spostare i tavoli.")
    return "\n".join(testo)


COLORI = ("#2f7d6b", "#c0762d", "#5b6fb5", "#b0517a", "#7a8f2e", "#8a5fb0",
          "#3a8ab0", "#b5483f")


def colore(etichetta: str, etichette: list[str]) -> str:
    """Un colore per ogni prenotazione; i tavoli liberi non ne hanno."""
    gruppi = [x for x in etichette if x != "+"]
    return COLORI[gruppi.index(etichetta) % len(COLORI)]


def svg(esito: dict) -> str:
    """Pianta della sala in scala, come immagine vettoriale per la pagina web.

    Le classi (sala, griglia, ostacolo, quota, libero, unione, etichetta) sono
    definite dalla pagina.
    """
    sala = esito["sala"]
    largo, profondo = cm(sala["larghezza_m"]), cm(sala["profondita_m"])
    margine = 230
    parti = [
        f'<svg viewBox="{-margine} {-margine} {largo + 2 * margine} '
        f'{profondo + 2 * margine}" role="img" xmlns="http://www.w3.org/2000/svg" '
        f'aria-label="Pianta della sala {sala["larghezza_m"]} per '
        f'{sala["profondita_m"]} metri">',
        '<defs><pattern id="tratteggio" width="40" height="40" '
        'patternUnits="userSpaceOnUse" patternTransform="rotate(45)">'
        '<line x1="0" y1="0" x2="0" y2="40" class="tratto" stroke-width="14"/>'
        "</pattern></defs>",
        f'<rect class="sala" x="0" y="0" width="{largo}" height="{profondo}" rx="12"/>',
    ]
    for x in range(500, largo, 500):
        parti.append(f'<line class="griglia" x1="{x}" y1="0" x2="{x}" y2="{profondo}"/>')
    for y in range(500, profondo, 500):
        parti.append(f'<line class="griglia" x1="0" y1="{y}" x2="{largo}" y2="{y}"/>')
    # Quote: le misure della sala, ogni 5 metri
    for x in range(0, largo + 1, 500):
        parti.append(f'<text class="quota" x="{x}" y="-60" text-anchor="middle">'
                     f"{x // 100} m</text>")
    for y in range(500, profondo + 1, 500):
        parti.append(f'<text class="quota" x="-60" y="{y}" text-anchor="end" '
                     f'dominant-baseline="central">{y // 100} m</text>')
    for ostacolo in sala.get("ostacoli", []):
        x, y, w, h = (cm(v) for v in ostacolo)
        parti.append(f'<rect class="ostacolo" x="{x}" y="{y}" width="{w}" height="{h}"/>')
    lungo, corto = cm(sala["tavolo_lunghezza_m"]), cm(sala["tavolo_larghezza_m"])
    for (x, y, w, h), etichetta, f in zip(
            esito["posizioni"], esito["etichette"], esito["file"]):
        if f.forma != "dritta":
            colore_gruppo = colore(etichetta, esito["etichette"])
            for cx, cy, cw, ch in celle(f, x, y, w, h, lungo, corto):
                parti.append(f'<rect x="{cx}" y="{cy}" width="{cw}" height="{ch}" '
                             f'rx="14" fill="{colore_gruppo}"/>')
                parti.append(f'<rect class="cella" x="{cx}" y="{cy}" width="{cw}" '
                             f'height="{ch}" rx="14"/>')
            parti.append(
                f'<text class="etichetta" x="{x + w / 2}" y="{y - 28}" '
                f'fill="{colore_gruppo}" font-size="130" '
                f'text-anchor="middle">{etichetta}</text>')
            continue
        if f.nome:
            parti.append(
                f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="14" '
                f'fill="{colore(etichetta, esito["etichette"])}"/>')
        else:
            parti.append(f'<rect class="libero" x="{x}" y="{y}" width="{w}" '
                         f'height="{h}" rx="14"/>')
        # Linee tra i tavoli uniti, sul lato lungo del gruppo
        for i in range(1, f.tavoli):
            if w >= h:
                px = x + w * i // f.tavoli
                parti.append(f'<line class="unione" x1="{px}" y1="{y}" x2="{px}" '
                             f'y2="{y + h}"/>')
            else:
                py = y + h * i // f.tavoli
                parti.append(f'<line class="unione" x1="{x}" y1="{py}" x2="{x + w}" '
                             f'y2="{py}"/>')
        if f.nome:
            # La lettera sta sopra il gruppo: i tavoli sono piccoli rispetto alla sala
            parti.append(
                f'<text class="etichetta" x="{x + w / 2}" y="{y - 28}" '
                f'fill="{colore(etichetta, esito["etichette"])}" font-size="130" '
                f'text-anchor="middle">{etichetta}</text>')
    parti.append("</svg>")
    return "".join(parti)


# (chiave, descrizione, intero, minimo, massimo): gli stessi limiti di configura()
CAMPI = (
    ("tavoli_totali", "Tavoli posseduti, compresi quelli in magazzino", True, 1, 200),
    ("posti_per_tavolo", "Persone che siedono a un tavolo da solo", True, 1, 30),
    ("posti_persi_unione", "Posti persi unendo due tavoli", True, 0, None),
    ("tavolo_lunghezza_m", "Lunghezza di un tavolo (m)", False, 0.3, 5),
    ("tavolo_larghezza_m", "Larghezza di un tavolo (m)", False, 0.3, 5),
    ("larghezza_m", "Sala da sinistra a destra (m)", False, 1, 100),
    ("profondita_m", "Sala dall'alto in basso (m)", False, 1, 100),
    ("spazio_m", "Spazio libero tra tavoli e pareti (m)", False, 0, 5),
    ("tavoli_extra", "Tavoli in più per chi arriva senza prenotare", True, 0, None),
)


def leggi_modulo(dati: dict, attuali: dict) -> tuple[dict | None, list[str]]:
    """Controlla i valori scritti dal proprietario.

    Restituisce (impostazioni, []) oppure (None, errori). Gli ostacoli non si
    modificano da qui: restano quelli già salvati.
    """
    nuove, errori = {}, []
    for chiave, descrizione, intero, minimo, massimo in CAMPI:
        if chiave == "posti_persi_unione":
            massimo = nuove.get("posti_per_tavolo", 1) - 1
        elif chiave == "tavoli_extra":
            massimo = nuove.get("tavoli_totali", 200)
        valore = numero(str(dati.get(chiave, "")), intero, minimo, massimo)
        if valore is None:
            tipo = "un numero intero" if intero else "un numero"
            errori.append(f"{descrizione}: scrivi {tipo} da {minimo} a {massimo}.")
        else:
            nuove[chiave] = valore
    if errori:
        return None, errori
    ostacoli = attuali.get("ostacoli", [])
    for x, y, w, h in ostacoli:
        if x + w > nuove["larghezza_m"] or y + h > nuove["profondita_m"]:
            errori.append("Con queste misure un ostacolo resterebbe fuori dalla sala: "
                          "cambia prima gli ostacoli con 'configura sala'.")
            return None, errori
    nuove["ostacoli"] = ostacoli
    return nuove, []


class Annullata(Exception):
    pass


def numero(testo: str, intero: bool, minimo: float, massimo: float) -> float | None:
    """Legge un numero (virgola o punto); None se non valido."""
    try:
        valore = float(testo.strip().replace(",", "."))
    except ValueError:
        return None
    if not minimo <= valore <= massimo:
        return None
    if intero:
        return int(valore) if valore.is_integer() else None
    if abs(valore * 100 - round(valore * 100)) > 1e-6:
        return None  # precisione massima: 1 cm
    return int(valore) if valore.is_integer() else round(valore, 2)


def configura() -> bool:
    """Chiede tutti i dati della sala e li salva dopo conferma."""

    def leggi(messaggio):
        testo = input(messaggio).strip()
        if testo.lower() == "annulla":
            raise Annullata
        return testo

    def chiedi(domanda, minimo, massimo, intero=False, esempio=""):
        suggerimento = f" (esempio: {esempio})" if esempio else ""
        while True:
            valore = numero(leggi(f"{domanda}{suggerimento}: "), intero, minimo, massimo)
            if valore is not None:
                return valore
            tipo = "un numero intero" if intero else "un numero, anche con la virgola,"
            print(f"  Scrivi {tipo} da {minimo} a {massimo}.")

    def si_o_no(domanda):
        while True:
            testo = leggi(f"{domanda} (s/n): ").lower()
            if testo in ("s", "n"):
                return testo == "s"
            print("  Rispondi s per sì oppure n per no.")

    def chiedi_ostacolo(largo, profondo):
        nome = leggi("  Che cos'è? (esempio: colonna, bancone, pista): ") or "ostacolo"
        w = chiedi("  Quanti metri occupa da sinistra a destra", 0.1, largo)
        h = chiedi("  Quanti metri occupa dall'alto in basso", 0.1, profondo)
        # I limiti impediscono che l'ostacolo esca dalla sala
        x = chiedi("  Quanti metri ci sono tra la parete SINISTRA e l'ostacolo "
                   "(0 se la tocca)", 0, round(largo - w, 2))
        y = chiedi("  Quanti metri ci sono tra la parete IN ALTO e l'ostacolo "
                   "(0 se la tocca)", 0, round(profondo - h, 2))
        print(f"  Aggiunto: {nome}.")
        return nome, [x, y, w, h]

    print('Configurazione della sala. Scrivi "annulla" in qualsiasi momento '
          "per interrompere.")
    try:
        s = {}
        print("\n--- I TAVOLI ---")
        s["tavoli_totali"] = chiedi(
            "Quanti tavoli possiedi, compresi quelli in magazzino", 1, 200, True, "20")
        s["posti_per_tavolo"] = chiedi(
            "Quante persone siedono a un tavolo da solo", 1, 30, True, "4")
        if s["posti_per_tavolo"] > 1:
            print(f"Due tavoli separati ospitano {2 * s['posti_per_tavolo']} persone. "
                  "Uniti, alcuni posti si perdono.")
        s["posti_persi_unione"] = chiedi(
            "Quanti posti perdi unendo due tavoli",
            0, s["posti_per_tavolo"] - 1, True, "2")
        s["tavolo_lunghezza_m"] = chiedi(
            "Lunghezza di un tavolo in metri, cioè il lato che si allunga "
            "quando li unisci", 0.3, 5, esempio="0,80")
        s["tavolo_larghezza_m"] = chiedi(
            "Larghezza di un tavolo in metri, cioè l'altro lato",
            0.3, 5, esempio="0,80")

        print("\n--- LA SALA ---")
        print("Immagina la sala vista dall'alto, come su una piantina, e scegli "
              "quale parete sta in alto.")
        s["larghezza_m"] = chiedi(
            "Quanti metri misura la sala da sinistra a destra", 1, 100, esempio="12")
        s["profondita_m"] = chiedi(
            "Quanti metri misura la sala dall'alto in basso", 1, 100, esempio="10")
        s["spazio_m"] = chiedi(
            "Quanti metri liberi vuoi tra i tavoli e tra tavoli e pareti, "
            "per sedie e passaggio", 0, 5, esempio="1")
        s["tavoli_extra"] = chiedi(
            "Quanti tavoli in più preparare per chi arriva senza prenotazione",
            0, s["tavoli_totali"], True, "2")

        print("\n--- GLI OSTACOLI ---")
        print("Sono le zone dove NON si possono mettere tavoli: colonne, bancone, "
              "pista da ballo.")
        s["ostacoli"], nomi = [], []
        domanda = "C'è qualche ostacolo nella sala"
        while si_o_no(domanda):
            nome, misure = chiedi_ostacolo(s["larghezza_m"], s["profondita_m"])
            nomi.append(nome)
            s["ostacoli"].append(misure)
            domanda = "C'è un altro ostacolo"

        def m(valore):
            return f"{valore}".replace(".", ",") + " m"

        print("\n--- RIEPILOGO ---")
        print(f"  Tavoli posseduti: {s['tavoli_totali']}")
        print(f"  Persone per tavolo: {s['posti_per_tavolo']} "
              f"(se ne perdono {s['posti_persi_unione']} a ogni unione)")
        print(f"  Misure di un tavolo: {m(s['tavolo_lunghezza_m'])} x "
              f"{m(s['tavolo_larghezza_m'])}")
        print(f"  Sala: {m(s['larghezza_m'])} da sinistra a destra, "
              f"{m(s['profondita_m'])} dall'alto in basso")
        print(f"  Spazio libero: {m(s['spazio_m'])}")
        print(f"  Tavoli in più: {s['tavoli_extra']}")
        if not nomi:
            print("  Ostacoli: nessuno")
        for nome, (x, y, w, h) in zip(nomi, s["ostacoli"]):
            print(f"  Ostacolo {nome}: {m(w)} x {m(h)}, a {m(x)} da sinistra "
                  f"e {m(y)} dall'alto")
        if not si_o_no("Salvo?"):
            raise Annullata
    except Annullata:
        print("Configurazione non salvata.")
        return False
    salva_impostazioni(s)
    print("Configurazione salvata.")
    return True
