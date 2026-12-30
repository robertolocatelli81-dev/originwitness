# Modulo AI — propone soltanto

Decisione dell'autore Locatelli del 1/12/2026: il modulo AI sta dentro il progetto ed è pubblico come il resto, ma
**propone soltanto**. Non entra mai nelle prove, ogni proposta è marcata come tale, e niente ha effetto senza una
modifica scritta, provata dai test e approvata dall'autore.

## 1. Spiegazioni degli esiti (`originwitness/ai/spiega.py`, `originwitness/ai/catalogo.json`)

Gli esiti (white list, esiti per tipo del fascicolo, codici d'errore delle credenziali e delle liste di stato) si
spiegano con frasi di un **catalogo fisso**: stesso codice, stessa frase, nessun modello al momento dell'uso.
- Ogni voce ha `stato`:
  - `proposta`: scritta da un agente AI, da rileggere;
  - `approvato`: solo con `approvato_da`, il nome di chi l'ha approvata.
- `spiega(codice, lingua)` restituisce testo e stato, così chi legge sa se la frase è approvata.
- Le prime voci in italiano e in inglese sono `proposta`: le ha scritte un agente AI e aspettano la rilettura.
- Un codice o una lingua che il catalogo non ha è un rifiuto con le alternative, mai una frase inventata.

## 2. Proposte di un modello (`originwitness/ai/proponi.py`)

    python -m originwitness.ai.proponi casi --spec originwitness/legalita/OCDS.md       # casi di prova che mettono in difficoltà una specifica
    python -m originwitness.ai.proponi traduzioni --lingua de             # il catalogo in un'altra lingua
    python -m originwitness.ai.proponi correzione --diff check.txt        # che cosa rileggere dopo un cambiamento delle norme

- **Modello.** Quello scritto nella variabile d'ambiente `ORIGINWITNESS_AI_MODELLO`, obbligatoria: il progetto non ha un
  modello predefinito, e senza la variabile `proponi` si rifiuta con il motivo prima di ogni chiamata. La risposta è JSON con uno
  schema per ogni tipo, ricontrollato qui: una risposta incompleta (rifiuto, limite di token), non JSON o di un'altra forma
  non dà nessuna proposta.
- **Su questo computer, senza spesa.** Con `ORIGINWITNESS_AI_LOCALE=http://127.0.0.1:PORTA` (o `http://[::1]:PORTA`) `proponi` parla
  con un programma di questo computer che ha l'interfaccia `/v1/chat/completions` (per esempio Ollama o llama.cpp), col
  modello aperto che chi lo usa ha scaricato. Ogni altro indirizzo, anche `localhost`, è un rifiuto; proxy e rinvii non si
  seguono. Che quel programma non mandi a sua volta i testi altrove lo garantisce chi lo installa, non questo progetto. La
  proposta dice «(locale)» accanto al modello.
- **In rete, solo per scelta.** Senza `ORIGINWITNESS_AI_LOCALE` si usa il servizio del pacchetto `anthropic`, con la chiave e a spese
  di chi lo usa; la richiesta chiede il ripiego lato server (`fallbacks="default"`,
  in prova presso il fornitore): se il modello rifiuta, il servizio può riprovare con un altro modello, solo per i modelli e
  nei casi che la sua documentazione elenca (letta il 30/12/2026: con uno schema di risposta, come qui, un rifiuto può restare
  senza altro tentativo). Un rifiuto che resta non dà nessuna proposta; la proposta porta il nome del modello che ha risposto.
- **Che cosa riceve il modello.** Per `casi`, solo un file `.md` dentro `originwitness/` (un altro percorso è un
  rifiuto); per `traduzioni`, il catalogo; per `correzione`, solo un file con la forma dell'uscita di
  `sorveglia.py check` (fonte, valore di prima, valore di ora); un altro file è un rifiuto. Un ingresso che
  sembra contenere dati personali o d'impresa (e-mail, codice fiscale di persona, partita IVA, IBAN) o un segreto
  (chiave privata PEM, `password = …`) è rifiutato prima di partire. Il filtro riconosce forme, non nomi di persone
  né indirizzi: non mandare testi che ne contengono.
- **Dove scrive.** Ogni proposta è un file nuovo in `originwitness/ai/proposte/` (mai sovrascritto), con la marcatura «proposta
  generata da un modello linguistico», il modello, l'istante e la SHA-256 dell'ingresso. `originwitness/ai/proposte/` non entra
  nel repository.
- **Come una proposta diventa una modifica.** Per i casi di prova: un test scritto e verde. Per le traduzioni: voci
  del catalogo con `stato: approvato` e il nome di chi approva. Per le correzioni: un commit con la norma riletta.
  Sempre con il sì dell'autore.
- **Dipendenza.** Il pacchetto `anthropic` è facoltativo: senza, e senza `ORIGINWITNESS_AI_LOCALE`, `proponi` si rifiuta con il
  motivo. Un modello locale non chiede nessun pacchetto Python. Le credenziali
  vengono dall'ambiente; nessuna chiave sta nel repository.

## 3. Mai nelle prove

Nessun modulo del progetto fuori da `ai/` importa `ai`: lo controlla `tests/test_ai.py` leggendo tutti i file
Python. Fascicoli, ricevute, credenziali e verifiche non dipendono mai da un modello.
