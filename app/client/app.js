"use strict";
// Client dell'area proprietario: chiede i dati al server e li mostra.
// Il testo che arriva dal server entra nella pagina solo come testo.

const SCHEDE = [["calendario", "Calendario"], ["incassi", "Incassi"],
                ["storico", "Storico"], ["sala", "Sala"]];
const radice = document.getElementById("radice");
let gettone = sessionStorage.getItem("gettone") || "";
const stato = {
  data: oggi(), cerca: "", filtro: "tutte", pagina: 0,
  salaData: oggi(), turno: "cena", messaggio: "", errore: false,
};

function oggi() {
  const d = new Date();
  return iso(d);
}

function iso(d) {
  const due = (n) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${due(d.getMonth() + 1)}-${due(d.getDate())}`;
}

function vicino(data, giorni) {
  const [a, m, g] = data.split("-").map(Number);
  return iso(new Date(a, m - 1, g + giorni));
}

function el(tag, proprieta, ...figli) {
  const nodo = document.createElement(tag);
  for (const [chiave, valore] of Object.entries(proprieta || {})) {
    if (valore === false || valore == null) continue;
    if (chiave === "class") nodo.className = valore;
    else if (chiave.startsWith("on")) nodo.addEventListener(chiave.slice(2), valore);
    else if (chiave === "value") nodo.value = valore;
    else nodo.setAttribute(chiave, valore === true ? "" : valore);
  }
  for (const figlio of figli.flat()) {
    nodo.append(figlio instanceof Node ? figlio : document.createTextNode(figlio ?? ""));
  }
  return nodo;
}

async function chiama(metodo, percorso, corpo) {
  const intestazioni = {};
  const opzioni = { method: metodo, headers: intestazioni };
  if (gettone) intestazioni.Authorization = "Bearer " + gettone;
  if (corpo !== undefined) {
    intestazioni["Content-Type"] = "application/json";
    opzioni.body = JSON.stringify(corpo);
  }
  let risposta;
  try {
    risposta = await fetch("/api" + percorso, opzioni);
  } catch {
    throw new Error("Il server non risponde.");
  }
  const dati = await risposta.json().catch(() => ({}));
  if (risposta.status === 401 && percorso !== "/login") {
    esci(false);
    throw new Error("Sessione scaduta: entra di nuovo.");
  }
  return { ok: risposta.ok, dati };
}

function esci(avvisa = true) {
  if (avvisa && gettone) chiama("POST", "/esci", {}).catch(() => {});
  gettone = "";
  sessionStorage.removeItem("gettone");
  mostra();
}

function avviso() {
  if (!stato.messaggio) return "";
  const nodo = el("p", { class: stato.errore ? "errore" : "ok" }, stato.messaggio);
  stato.messaggio = "";
  return nodo;
}

function pagina(titolo, attiva, ...contenuto) {
  radice.replaceChildren(
    el("main", {}, el("h1", {}, titolo), ...contenuto,
       el("button", { class: "chiaro piccolo", onclick: () => esci() }, "Esci")),
    el("nav", {}, SCHEDE.map(([id, nome]) =>
      el("a", { href: "#" + id, class: id === attiva ? "attivo" : false }, nome))),
  );
  document.title = titolo;
}

function telefono(numero) {
  // Il link per chiamare solo se sembra davvero un numero
  return /^\+?\d{5,15}$/.test(numero)
    ? el("a", { href: "tel:" + numero }, numero) : el("span", {}, numero);
}

// --- Accesso ----------------------------------------------------------------

function vistaAccesso(messaggio) {
  radice.replaceChildren(el("main", {},
    el("h1", {}, "Area proprietario"),
    messaggio ? el("p", { class: "errore" }, messaggio) : "",
    el("form", { class: "carta", onsubmit: async (e) => {
      e.preventDefault();
      const campo = e.target.elements.password;
      try {
        const { ok, dati } = await chiama("POST", "/login", { password: campo.value });
        if (!ok) return vistaAccesso(dati.errore || "Accesso non riuscito.");
        gettone = dati.gettone;
        sessionStorage.setItem("gettone", gettone);
        mostra();
      } catch (errore) {
        vistaAccesso(errore.message);
      }
    } },
      el("label", {}, "Password",
         el("input", { type: "password", name: "password", required: true,
                       autocomplete: "current-password" })),
      el("button", {}, "Entra")),
  ));
}

// --- Calendario ---------------------------------------------------------------

async function vistaCalendario() {
  const { dati } = await chiama("GET", "/calendario?data=" + stato.data);
  const vai = (giorni) => () => { stato.data = vicino(stato.data, giorni); mostra(); };
  const contenuto = [
    el("div", { class: "dati" },
       el("button", { class: "link", onclick: vai(-1) }, "← Prima"),
       el("strong", {}, dati.giorno),
       el("button", { class: "link", onclick: vai(1) }, "Dopo →")),
  ];
  if (dati.chiuso) contenuto.push(el("p", { class: "lieve" }, "Giorno di chiusura."));
  for (const turno of dati.turni) {
    const n = turno.prenotazioni.length;
    contenuto.push(
      el("h2", {}, `${turno.turno[0].toUpperCase()}${turno.turno.slice(1)}: ` +
         `${n} ${n === 1 ? "prenotazione" : "prenotazioni"}, ${turno.coperti} coperti`),
      el("p", { class: "lieve" }, `Posti liberi: ${turno.liberi}`));
    if (!n) {
      contenuto.push(el("div", { class: "carta lieve" }, "Nessuna prenotazione."));
      continue;
    }
    contenuto.push(el("div", { class: "carta" }, turno.prenotazioni.map((p) =>
      el("div", { class: "riga" },
         el("div", {}, el("strong", {}, p.orario || "--:--"), " " + p.nome,
            el("div", { class: "lieve" }, telefono(p.telefono)),
            p.note ? el("div", { class: "nota" }, "Note: " + p.note) : ""),
         el("div", {}, el("strong", {}, String(p.persone)), " pers.")))));
  }
  pagina("Calendario", "calendario", ...contenuto);
}

// --- Incassi ------------------------------------------------------------------

async function vistaIncassi() {
  const { dati } = await chiama("GET", "/incassi");
  const testo = { chiuso: "chiuso", oggi: "non ancora registrato", mancante: "mancante" };
  pagina("Incassi", "incassi",
    avviso(),
    el("form", { class: "carta", onsubmit: async (e) => {
      e.preventDefault();
      const f = e.target.elements;
      const { ok, dati: esito } = await chiama("POST", "/incassi",
        { data: f.data.value, importo: f.importo.value });
      stato.messaggio = ok ? esito.messaggio : esito.errore;
      stato.errore = !ok;
      mostra();
    } },
      el("label", {}, "Giorno",
         el("input", { type: "date", name: "data", required: true,
                       value: dati.ieri, max: dati.oggi })),
      el("label", {}, "Incasso in euro",
         el("input", { name: "importo", inputmode: "decimal", required: true,
                       placeholder: "1250,50" })),
      el("button", {}, "Salva incasso")),
    el("h2", {}, "Ultimi giorni"),
    el("div", { class: "carta" }, dati.giorni.map((g) =>
      el("div", { class: "riga" }, el("span", {}, g.giorno),
         g.stato === "registrato" ? el("strong", {}, g.importo)
           : el("span", { class: g.stato === "mancante" ? "nota" : "lieve" }, testo[g.stato])))),
    el("p", { class: "lieve" }, "Totale registrato: " + dati.totale));
}

// --- Storico ------------------------------------------------------------------

async function vistaStorico() {
  const parametri = new URLSearchParams(
    { cerca: stato.cerca, stato: stato.filtro, p: String(stato.pagina) });
  const { dati } = await chiama("GET", "/storico?" + parametri);
  const contenuto = [
    avviso(),
    el("form", { class: "carta", onsubmit: (e) => {
      e.preventDefault();
      const f = e.target.elements;
      stato.cerca = f.cerca.value;
      stato.filtro = f.stato.value;
      stato.pagina = 0;
      mostra();
    } },
      el("input", { name: "cerca", placeholder: "Cerca per cognome", value: stato.cerca }),
      el("select", { name: "stato" }, [["tutte", "Tutte"], ["attive", "Attive"],
        ["annullate", "Annullate"]].map(([v, nome]) =>
          el("option", { value: v, selected: v === stato.filtro }, nome))),
      el("button", {}, "Cerca")),
    el("p", { class: "lieve" }, `In totale: ${dati.attive} attive, ${dati.annullate} annullate.`),
  ];
  if (!dati.prenotazioni.length) {
    contenuto.push(el("div", { class: "carta lieve" }, "Nessuna prenotazione trovata."));
  }
  let ultimo = null, gruppo = null;
  for (const p of dati.prenotazioni) {
    if (p.data !== ultimo) {
      ultimo = p.data;
      gruppo = el("div", { class: "carta" });
      contenuto.push(el("h2", {}, p.giorno), gruppo);
    }
    gruppo.append(el("div", { class: "riga" },
      el("div", {}, el("strong", {}, p.orario || "--:--"), ` ${p.nome} `,
         el("span", { class: "lieve" }, `(${p.turno})`),
         el("div", { class: "lieve" }, telefono(p.telefono)),
         p.note ? el("div", { class: "nota" }, "Note: " + p.note) : "",
         p.annullata_il ? [
           el("div", { class: "nota" }, "Annullata il " + p.annullata_il),
           el("button", { class: "chiaro piccolo", onclick: async () => {
             const { ok, dati: esito } = await chiama(
               "POST", "/storico/ripristina", { codice: p.codice });
             stato.messaggio = ok ? esito.messaggio : esito.errore;
             stato.errore = !ok;
             mostra();
           } }, "Ripristina")] : ""),
      el("div", {}, el("strong", {}, String(p.persone)), " pers.")));
  }
  if (stato.pagina || dati.altre) {
    const vai = (n) => () => { stato.pagina = n; mostra(); };
    contenuto.push(el("div", { class: "dati" },
      stato.pagina ? el("button", { class: "link", onclick: vai(stato.pagina - 1) },
                        "← Più recenti") : el("span"),
      dati.altre ? el("button", { class: "link", onclick: vai(stato.pagina + 1) },
                      "Più vecchie →") : el("span")));
  }
  pagina("Storico", "storico", ...contenuto);
}

// --- Sala ---------------------------------------------------------------------

function disegno(testoSvg) {
  const doc = new DOMParser().parseFromString(testoSvg, "image/svg+xml");
  return document.importNode(doc.documentElement, true);
}

function formMisure(impostazioni, errori, valori) {
  return el("details", { class: "carta", open: errori.length > 0 },
    el("summary", {}, el("strong", {}, "Modifica misure e tavoli")),
    errori.map((x) => el("p", { class: "errore" }, x)),
    el("form", { onsubmit: async (e) => {
      e.preventDefault();
      const nuovi = {};
      for (const c of impostazioni.campi) nuovi[c.chiave] = e.target.elements[c.chiave].value;
      const { ok, dati } = await chiama("POST", "/sala/impostazioni", nuovi);
      if (ok) { stato.messaggio = dati.messaggio; stato.errore = false; return mostra(); }
      await vistaSala(dati.errori || [dati.errore], nuovi);
    } },
      impostazioni.campi.map((c) => el("label", {}, c.descrizione,
        el("input", { name: c.chiave, inputmode: "decimal", required: true,
                      value: valori ? valori[c.chiave] : c.valore }))),
      el("button", {}, "Salva misure")),
    el("p", { class: "lieve" }, `Ostacoli salvati: ${impostazioni.ostacoli}. ` +
       "Per cambiarli scrivi 'configura sala' nel terminale del server."));
}

async function vistaSala(errori = [], valori = null) {
  const [{ dati }, { dati: impostazioni }] = await Promise.all([
    chiama("GET", `/sala?data=${stato.salaData}&turno=${stato.turno}`),
    chiama("GET", "/sala/impostazioni"),
  ]);
  const scelte = el("form", { class: "carta", onsubmit: (e) => {
    e.preventDefault();
    stato.salaData = e.target.elements.data.value || oggi();
    stato.turno = e.target.elements.turno.value;
    mostra();
  } },
    el("input", { type: "date", name: "data", value: stato.salaData }),
    el("select", { name: "turno" }, ["pranzo", "cena"].map((t) =>
      el("option", { value: t, selected: t === stato.turno }, t))),
    el("button", {}, "Mostra"));
  const modifica = formMisure(impostazioni, errori, valori);
  const d = dati.disposizione;
  if (!d) {
    return pagina("Sala", "sala", avviso(), scelte,
      el("div", { class: "carta" }, dati.messaggio), modifica);
  }
  const pianta = el("div", { class: "pianta" });
  pianta.append(disegno(d.svg));
  const elenco = el("div", { class: "carta" }, d.gruppi.map((gr) => {
    const pallino = el("span", { class: "pallino" }, gr.etichetta);
    pallino.style.background = gr.colore;  // consentito anche con una CSP severa
    return el("div", { class: "riga" },
      el("div", {}, pallino, " ", el("strong", {}, gr.nome),
         el("div", { class: "lieve" }, `${gr.orario}, ${gr.persone} persone`)),
      el("div", { class: "lieve" }, `${gr.tavoli} ${gr.tavoli === 1 ? "tavolo" : "tavoli"}` +
        (gr.forma && gr.forma !== "dritta" ? ` a ${gr.forma}` : ""),
         el("br"), `${gr.posti} posti`));
  }));
  if (d.extra) {
    elenco.append(el("div", { class: "riga" },
      el("div", {}, el("span", { class: "pallino libero-p" }, "+"), " ",
         el("strong", {}, "Tavoli liberi"),
         el("div", { class: "lieve" }, "per chi arriva senza prenotare")),
      el("div", { class: "lieve" }, `${d.extra} tavoli`, el("br"),
         `${d.posti_libero} posti ciascuno`)));
  }
  pagina("Sala", "sala", avviso(), scelte,
    el("p", {}, el("strong", {}, `${dati.giorno}, ${dati.turno}`)),
    el("div", { class: "carta" }, el("strong", {}, `${d.usati} tavoli`),
       ` dal magazzino: ${d.necessari} per le prenotazioni, ${d.extra} liberi. ` +
       `Ne restano ${d.rimasti}.`),
    d.extra < d.extra_richiesti ? el("p", { class: "nota" },
      `Richiesti ${d.extra_richiesti} tavoli liberi, ne ho potuti aggiungere ${d.extra}.`) : "",
    pianta,
    el("p", { class: "lieve" },
       `${d.distanza} Sala ${d.misure}. Controlla la disposizione prima di spostare i tavoli.`),
    elenco, modifica);
}

// --- Avvio --------------------------------------------------------------------

const VISTE = { calendario: vistaCalendario, incassi: vistaIncassi,
                storico: vistaStorico, sala: () => vistaSala() };

async function mostra() {
  if (!gettone) return vistaAccesso("");
  const nome = location.hash.slice(1);
  try {
    await (VISTE[nome] || VISTE.calendario)();
  } catch (errore) {
    if (gettone) {
      radice.replaceChildren(el("main", {}, el("h1", {}, "Errore"),
        el("p", { class: "errore" }, errore.message),
        el("button", { onclick: mostra }, "Riprova")));
    }
  }
}

window.addEventListener("hashchange", mostra);
mostra();
