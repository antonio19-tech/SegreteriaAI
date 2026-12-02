import pytest

import room as s

SALA = {"configurata": True, "tavoli_totali": 20, "tavoli_extra": 2,
        "posti_per_tavolo": 4, "posti_persi_unione": 2,
        "tavolo_lunghezza_m": 1, "tavolo_larghezza_m": 1,
        "larghezza_m": 12, "profondita_m": 10, "spazio_m": 1, "ostacoli": []}
STASERA = [("A", 5, "20:00"), ("B", 5, "21:30"), ("C", 13, "21:30"), ("D", 8, "21:30")]


@pytest.mark.parametrize("persone, tavoli", [
    (1, 1), (4, 1), (5, 2), (6, 2), (7, 3), (8, 3), (13, 6),
])
def test_tavoli_necessari(persone, tavoli):
    assert s.tavoli_necessari(persone) == tavoli
    assert s.posti(tavoli) >= persone


def controlla(esito, sala):
    """Pareti, ostacoli e altre file devono distare almeno lo spazio richiesto."""
    g = s.cm(sala["spazio_m"])
    largo, profondo = s.cm(sala["larghezza_m"]), s.cm(sala["profondita_m"])
    ostacoli = [tuple(s.cm(v) for v in o) for o in sala["ostacoli"]]
    pos = esito["posizioni"]
    for i, (x, y, w, h) in enumerate(pos):
        assert x >= g and y >= g and x + w <= largo - g and y + h <= profondo - g
        for a, b, c, d in pos[i + 1:] + ostacoli:
            assert x + w + g <= a or a + c + g <= x or y + h + g <= b or b + d + g <= y


def test_stasera_con_tavoli_liberi():
    esito = s.disponi(STASERA, SALA)
    assert (esito["necessari"], esito["extra"]) == (13, 2)
    controlla(esito, SALA)


def test_ostacolo_rispettato():
    sala = dict(SALA, ostacoli=[[0, 0, 4, 3]])
    esito = s.disponi(STASERA, sala)
    assert esito["posizioni"] is not None
    controlla(esito, sala)


def test_tavoli_insufficienti():
    assert "insufficienti" in s.descrivi(STASERA, dict(SALA, tavoli_totali=12))


def test_extra_ridotti_se_finiscono_i_tavoli():
    esito = s.disponi(STASERA, dict(SALA, tavoli_totali=14))
    assert esito["extra"] == 1


def test_sala_troppo_piccola():
    testo = s.descrivi(STASERA, dict(SALA, larghezza_m=5, profondita_m=5))
    assert "non ho trovato" in testo


def test_tavoli_rettangolari_con_decimali():
    sala = dict(SALA, tavolo_lunghezza_m=1.2, tavolo_larghezza_m=0.8, spazio_m=0.85)
    esito = s.disponi(STASERA, sala)
    assert esito["posizioni"] is not None
    controlla(esito, sala)


def test_tavoli_da_sei_posti():
    assert s.tavoli_necessari(10, 6, 2) == 2
    assert s.posti(2, 6, 2) == 10


@pytest.fixture
def config(tmp_path, monkeypatch):
    """I test non toccano la configurazione vera."""
    percorso = tmp_path / "config.json"
    percorso.write_text('{"capienza_per_turno": 40}', encoding="utf-8")
    monkeypatch.setattr(s, "FILE_CONFIG", percorso)
    return percorso


def rispondi(monkeypatch, valori):
    coda = iter(valori)
    monkeypatch.setattr("builtins.input", lambda _: next(coda))


BASE = ["20", "4", "2", "abc", "0,80", "0.8", "12", "10", "1", "2"]
# Un ostacolo: nome, larghezza, profondità, distanza da sinistra e dall'alto.
# "boh" e "50" non sono validi e vengono richiesti di nuovo.
RISPOSTE = BASE + ["boh", "s", "colonna", "3", "2,5", "50", "0", "0", "n"]


def test_configurazione_guidata(config, monkeypatch):
    assert not s.configurata()
    assert "non ancora configurata" in s.descrivi(STASERA)
    rispondi(monkeypatch, RISPOSTE + ["s"])
    assert s.configura()
    salvata = s.leggi_impostazioni()
    assert salvata["tavolo_lunghezza_m"] == 0.8
    assert salvata["ostacoli"] == [[0, 0, 3, 2.5]]
    assert "capienza_per_turno" in config.read_text(encoding="utf-8")
    assert "Prendi dal magazzino 15 tavoli" in s.descrivi(STASERA)


@pytest.mark.parametrize("valori", [RISPOSTE + ["n"], BASE + ["s", "annulla"], ["20", "annulla"]])
def test_configurazione_non_salvata(config, monkeypatch, valori):
    rispondi(monkeypatch, valori)
    assert not s.configura()
    assert not s.configurata()


def test_tavoli_distribuiti_in_tutta_la_sala():
    sala = dict(SALA, larghezza_m=20, profondita_m=22, spazio_m=0.7, tavoli_extra=3)
    esito = s.disponi(STASERA, sala)
    pos = esito["posizioni"]
    assert esito["extra"] == 3 and esito["distanza"] >= 200
    assert s.distanze_rispettate(pos, sala, esito["distanza"])
    # I tavoli arrivano sia nella parte alta sia in quella bassa
    assert min(y for _, y, _, _ in pos) < 2200 / 3
    assert max(y + h for _, y, _, h in pos) > 2200 * 2 / 3



def test_piano_e_pianta_in_scala():
    sala_di_prova = {
        "configurata": True, "tavoli_totali": 20, "posti_per_tavolo": 4,
        "posti_persi_unione": 2, "tavolo_lunghezza_m": 1, "tavolo_larghezza_m": 1,
        "larghezza_m": 20, "profondita_m": 22, "spazio_m": 0.7, "tavoli_extra": 3,
        "ostacoli": [],
    }
    esito = s.piano([("Isco", 8, "20:00")], sala_di_prova)
    assert esito["etichette"][0] == "A" and esito["extra"] == 3
    disegno = s.svg(esito)
    assert disegno.startswith("<svg") and disegno.endswith("</svg>")
    assert ">A</text>" in disegno and disegno.count("class=\"libero\"") == 3
    assert disegno.count('class="unione"') == 2  # tre tavoli uniti, due giunture
    assert s.descrivi([("Isco", 8, "20:00")], sala_di_prova).startswith("Prendi dal")
    assert s.piano([("Troppi", 500, "20:00")], sala_di_prova) is None


def test_modulo_misure():
    attuali = {"ostacoli": [[8, 10, 3, 2]]}
    dati = {"tavoli_totali": "24", "posti_per_tavolo": "4", "posti_persi_unione": "2",
            "tavolo_lunghezza_m": "0,8", "tavolo_larghezza_m": "0,8",
            "larghezza_m": "15", "profondita_m": "12,5", "spazio_m": "1",
            "tavoli_extra": "3"}
    nuove, errori = s.leggi_modulo(dati, attuali)
    assert errori == [] and nuove["tavoli_totali"] == 24
    assert nuove["profondita_m"] == 12.5 and nuove["ostacoli"] == [[8, 10, 3, 2]]
    # Valori sbagliati: nessuna impostazione, un errore per campo
    nuove, errori = s.leggi_modulo(dict(dati, tavoli_totali="abc", tavoli_extra="-1"), attuali)
    assert nuove is None and len(errori) >= 1
    assert s.leggi_modulo(dict(dati, posti_persi_unione="4"), attuali)[0] is None
    assert s.leggi_modulo(dict(dati, tavoli_extra="25"), attuali)[0] is None
    # Un ostacolo non può restare fuori dalla sala ridotta
    nuove, errori = s.leggi_modulo(dict(dati, larghezza_m="10"), attuali)
    assert nuove is None and "ostacolo" in errori[0]


# --- Forme a L e a U ---------------------------------------------------------

STRETTA = dict(SALA, tavolo_lunghezza_m=1.8, tavolo_larghezza_m=0.8,
               larghezza_m=7, profondita_m=6, spazio_m=0.8, tavoli_extra=0)


def sovrapposti(a, b):
    return not (a[0] + a[2] <= b[0] or b[0] + b[2] <= a[0]
                or a[1] + a[3] <= b[1] or b[1] + b[3] <= a[1])


def test_fila_dritta_se_ci_sta():
    esito = s.piano([("Rossi", 8, "20:00")], dict(STRETTA, larghezza_m=12))
    assert [f.forma for f in esito["file"]] == ["dritta"]


def test_gruppo_grande_diventa_u_se_la_fila_non_ci_sta():
    esito = s.piano([("Rossi", 14, "20:00")], STRETTA)
    assert esito is not None
    gruppo = esito["file"][0]
    assert gruppo.forma in ("L", "U")
    # un angolo toglie un posto in più, quindi servono più tavoli della fila dritta
    assert gruppo.tavoli > s.tavoli_necessari(14)
    assert s.posti_fila(gruppo, 4, 2) >= 14


def test_posti_persi_agli_angoli():
    base = s.Fila("A", 10, "20:00", 5)
    assert s.posti_fila(base, 4, 2) == 12
    assert s.posti_fila(s.Fila("A", 10, "20:00", 5, "L", 3, 2), 4, 2) == 11
    assert s.posti_fila(s.Fila("A", 10, "20:00", 5, "U", 3, 1), 4, 2) == 10


@pytest.mark.parametrize("forma, tavoli", [("L", 5), ("L", 7), ("U", 5), ("U", 7)])
def test_celle_sono_tutte_dentro_e_senza_sovrapposizioni(forma, tavoli):
    lungo, corto = 180, 80
    a, b = s.dividi(forma, tavoli, lungo, corto)
    f = s.Fila("A", 1, "20:00", tavoli, forma, a, b)
    for w, h in f.misure(lungo, corto):
        celle = s.celle(f, 100, 200, w, h, lungo, corto)
        assert len(celle) == tavoli
        for c in celle:
            assert c[0] >= 100 and c[1] >= 200
            assert c[0] + c[2] <= 100 + w and c[1] + c[3] <= 200 + h
        for i, c in enumerate(celle):
            assert not any(sovrapposti(c, d) for d in celle[i + 1:])


def test_u_ha_spazio_tra_i_bracci():
    a, b = s.dividi("U", 7, 180, 80)
    assert a * 180 - 2 * 80 >= s.SPAZIO_INTERNO_U
    assert s.dividi("U", 3, 180, 80) is None


def test_riepilogo_disegno_e_mappa_mostrano_la_forma():
    pren = [("Rossi", 14, "20:00")]
    esito = s.piano(pren, STRETTA)
    assert any(" a U" in r or " a L" in r for r in s.riepilogo(esito))
    disegno = s.svg(esito)
    assert disegno.count('class="cella"') == esito["file"][0].tavoli
    testo = s.descrivi(pren, STRETTA)
    # l'interno della U resta vuoto: nella mappa c'è almeno un punto tra due lettere
    assert any("A." in r and ".A" in r for r in testo.splitlines())


def test_forme_non_bastano_si_spiega():
    assert "non ho trovato" in s.descrivi(
        [("Rossi", 14, "20:00"), ("Bianchi", 8, "20:00")], STRETTA)
