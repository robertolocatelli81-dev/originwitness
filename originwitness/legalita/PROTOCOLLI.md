# Protocolli di legalità ed equivalenza antimafia — art. 83-bis D.Lgs. 159/2011

Norma: D.Lgs. 6 settembre 2011, n. 159, art. 83-bis (introdotto dal DL 76/2020), **testo in vigore dal 15/09/2020**,
letto su Normattiva il 2/12/2026 (nessuna modifica successiva indicata).
- c. 1: il Ministero dell'interno può sottoscrivere protocolli, anche con imprese di rilevanza strategica, associazioni
  di categoria e organizzazioni sindacali; possono fissare le **soglie di valore** sopra cui scattano gli obblighi.
- c. 2: l'iscrizione nella white list (L. 190/2012, art. 1, c. 52 e ss.) o nell'anagrafe antimafia degli esecutori
  (DL 189/2016, art. 30) **equivale al rilascio dell'informazione antimafia**.
- c. 3: le stazioni appaltanti prevedono che il mancato rispetto dei protocolli sia **causa di esclusione dalla gara o
  di risoluzione del contratto**.

Qui solo **dati di fatto** (decisione del 29/11/2026): niente testi integrali dei protocolli, niente giudizi su
imprese, nessun nome di persona; gli enti firmatari si scrivono come enti.

## 1. Equivalenza antimafia — `originwitness-equivalenza-antimafia/0.2` (`originwitness/legalita/equivalenza.py`)

Nasce da una ricevuta della white list con esito `iscritta_dichiarata` (`originwitness/legalita/WHITE_LIST.md`): oggetto chiuso
`{formato, norma, ricevuta_impronta, piva_hmac, esito, dichiarato, dal, fino}`.
- `esito` è sempre `iscritta_dichiarata` e `dichiarato` è quello della ricevuta (`{ruolo, il}`): che l'impresa fosse
  nell'elenco lo ha dichiarato una persona che l'ha letto, il programma non lo prova. Anche la scadenza la scrive lei.
- `dal`: il giorno della lettura; `fino`: la scadenza dell'iscrizione scritta nel documento letto. L'iscrizione
  «conserva efficacia per un periodo di dodici mesi» (DPCM 18/04/2013, art. 2, c. 3): `fino` è dopo `dal` e al più
  dodici mesi dopo; altrimenti rifiuto.
- Ogni altro esito: nessuna equivalenza (la norma parla di iscrizione).
- La partita IVA resta l'impronta con chiave della ricevuta. `coerente(scheda, ricevuta)` dice se la scheda viene da
  quella ricevuta; `vale_il(scheda, giorno)` se vale quel giorno.
- Non letta qui: l'anagrafe antimafia degli esecutori (DL 189/2016, art. 30), che il c. 2 equipara.
- Come credenziale (`originwitness/vc/USCITE.md`): `AntimafiaEquivalenceCredential`, con `validUntil` alla fine del giorno `fino` in Italia (in UTC: `T21:59:59Z` con l'ora legale, `T22:59:59Z` senza) e,
  se l'operatore la gestisce, una voce `revocation` nella Bitstring Status List per la cancellazione dall'elenco prima
  della scadenza.

## 2. Scheda del protocollo — `originwitness-protocollo-legalita/0.1` (`originwitness/legalita/protocolli.py`)

| chiave | contenuto |
|---|---|
| `titolo`, `ambito` | come nel documento, al più 300 caratteri |
| `enti_firmatari` | da 1 a 60 enti, senza ripetizioni (mai persone) |
| `data`, `tipo_data` | la data scritta nel documento e che cosa è: `sottoscrizione`, `protocollo_ingresso`, `pubblicazione`; entrambe null se il documento non ne porta |
| `soglie` | `{contratti: lavori, forniture_servizi, subcontratti o tutti; importo_eur: "250000.00"; confronto: ">=" o ">"}`, una per tipo; vuoto se il protocollo non ne fissa |
| `clausola_esclusione_risoluzione` | `true` se il documento contiene la clausola (c. 3); `null` se nel testo letto non c'è |
| `fonte` | `{url (https), sha256 del file, letto_il}` |

`obblighi(scheda, contratti, importo_eur)` → `(True|False|None, motivo)`: confronto con la soglia del tipo (o con
quella `tutti`); `None` se il protocollo non ne fissa, perché allora vale il suo testo, che qui non si interpreta.

## 3. La tabella (`originwitness/legalita/protocolli.json`)

Tre protocolli letti il 2/12/2026 alle 05:22 UTC dai file ufficiali (SHA-256 nella tabella):

| protocollo | enti | soglie | clausola |
|---|---|---|---|
| ricostruzione dopo le alluvioni 2023 (DL 61/2023) | Struttura commissariale, Regioni Emilia-Romagna, Toscana, Marche, 9 Prefetture | lavori ≥ 250 000; forniture e servizi ≥ 50 000; subcontratti ≥ 50 000 | sì (risolutiva espressa, art. 1456 c.c.) |
| Giubileo 2025, Roma | Prefettura di Roma, Commissario straordinario, Società Giubileo 2025, Ispettorato Territoriale del Lavoro, tre organizzazioni sindacali | nessuna | sì (risolutiva espressa) |
| protocollo quadro nazionale Ministero dell'Interno – Acea S.p.A. | Ministero dell'Interno, Acea S.p.A. | nessuna | nessuna clausola propria nel testo estratto (l'esclusione dalla gara vi compare una volta, nelle premesse, come richiamo della norma) |

La data del primo è quella di protocollazione in ingresso presso la Prefettura di Firenze scritta nel file; gli
altri due non portano una data nel testo estratto. La tabella cresce solo con la stessa lettura: file ufficiale, SHA-256,
fatti verificati nel testo. Diritti: i dati di fatto non sono opera protetta; i testi integrali non entrano nel
repository (L. 633/1941, art. 5 non invocato: decisione del 29/11/2026).
