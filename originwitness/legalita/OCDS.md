# CIG e gare pubbliche: legame con i dati OCDS di ANAC — `originwitness-ocds-ricevuta/0.1`

**Che cosa risponde.** Dato un CIG e il file OCDS di ANAC scaricato, la ricevuta dice in quale gara (OCID) sta il
lotto, chi è l'ente appaltante, l'importo del lotto, le aggiudicazioni e se un'impresa del registro è tra gli
aggiudicatari. Tutto letto da un file preciso (URL, SHA-256, istante), quindi rifacibile anni dopo.

## 1. Fonte

- Dati: «Italy ANAC» nel registro dell'Open Contracting Partnership, publication 117
  (https://data.open-contracting.org/en/publication/117), prefisso OCID `ocds-hu01ve`, file per anno in JSON Lines
  compressi, raccolta mensile (ultima indicata il 18/11/2026, letto il 2/12/2026).
- Licenza: la pagina dichiara la licenza dell'editore, **CC BY 4.0**; la licenza del registro non si applica ai dati.
  Attribuzione: «Fonte: ANAC, dati OCDS, tramite Open Contracting Partnership». DICHIARATO: il portale ANAC
  (dati.anticorruzione.it) il 2/12/2026 respingeva le richieste automatiche («Request Rejected») e non è stato letto.
- Nel repository non entra nessun dato OCDS: solo il codice; le ricevute si fanno sui file che l'operatore scarica.

## 2. La ricevuta

Oggetto chiuso: `formato, cig, ocid, release_id, release_date, ente_appaltante, importo_lotto, aggiudicazioni,
controlli_ocds, fonte`.
- `cig`: 10 caratteri, cifre e lettere maiuscole (misurato: 35 042 lotti nel 2020 e 2025, tutti così).
- `ocid` (`ocds-hu01ve-` e cifre), `release_id`, `release_date` come nel dato; null se fuori forma.
- `ente_appaltante`: il codice fiscale di 11 cifre dell'ente (un ente, non una persona); null se no.
- `aggiudicazioni`: per ogni aggiudicazione del lotto, importo (euro, due decimali), stato e **`fornitori_hmac`**:
  gli aggiudicatari solo come impronta HMAC-SHA256 a due livelli con la chiave dell'operatore
  (`originwitness/base/impronte.py`). Motivo misurato: tra le 14 532 voci di aggiudicatario del 2020 e del 2025
  (4 227 identificativi distinti), 334 (298 distinti) hanno un codice fiscale di persona fisica.
  `aggiudicataria(ricevuta, id, chiave)` dice se un'impresa è tra i fornitori di un'aggiudicazione **attiva**
  (`status` = `active`: una annullata, non riuscita, in attesa o senza stato non conta; nel dato misurato sono
  tutte `active`, 9 929 su 9 929). A chi controlla da fuori l'operatore dà l'identificativo e il suo «controllo»
  (`controllo_fornitore`), mai la chiave: `aggiudicataria(ricevuta, id, controllo=…)`. Limite: il CIG è in chiaro e
  l'aggiudicatario di una gara è pubblico presso ANAC; l'impronta evita di copiare qui un dato personale, non
  nasconde chi ha vinto quella gara.
- Un'aggiudicazione senza `relatedLots` in una gara con più lotti non si attribuisce a questo CIG (di quale lotto
  è?): resta fuori da `aggiudicazioni` e `controlli_ocds` lo dice (nel dato misurato non accade: 0 su 9 929).
- `relatedLots` che non è un elenco di testi, `awards` che non è un elenco, una voce che non è un oggetto, un
  aggiudicatario senza identificativo: non si attribuiscono e non si riportano, e `controlli_ocds` lo dice. Una riga che
  nomina il CIG con `tender.lots` malformato è un rifiuto.
- Ogni riga del file, non solo quelle che contengono il CIG nei byte, si legge come JSON chiuso: una chiave ripetuta (quale `awards` vale?) o un annidamento oltre 64 livelli
  è un rifiuto con il numero della riga (misurato: 0 righe rifiutate su 34 200). Costo misurato il 29/12/2026 su 51,5 MB
  di righe inventate: 3,5 s, contro 0,05 s di quando si leggevano solo le righe con il CIG nei byte.
- `controlli_ocds`: le regole di OCDS 1.1 che la release non rispetta (campi obbligatori `ocid, id, date, tag,
  initiationType`; `date` in date-time RFC 3339; prefisso dell'OCID). Misurato il 2/12/2026: 1 582 release su 34 200
  (2020 e 2025) hanno `date` non RFC 3339 (per esempio `2025-03-06 17:30:57.020T12:00:00Z`). La ricevuta lo dice;
  non corregge il dato.
- `fonte`: `{url, sha256 del file, letto_il, release}` (numero di release lette).
- CIG assente, file non leggibile o lo stesso CIG in più release (mai visto nel dato: 0 su 35 042): rifiuto con il
  motivo, mai una ricevuta.

## 3. Riga di comando

    python -m originwitness.legalita.ocds --file 2025.jsonl.gz --url URL --cig CIG --chiave-file chiave.bin \
        [--letto-il ISTANTE] [--impresa PARTITA_IVA]

Uscita 0: ricevuta (con `aggiudicataria` se si dà `--impresa`); 2: argomenti o file non validi (anche un URL non
https o un istante che non esiste: non sono «non trovato»); 3: CIG non trovato o
file non leggibile (JSON con il motivo e la SHA-256 del file). Come credenziale: `ProcurementLinkCredential`
(`originwitness/vc/USCITE.md`).
