# Le uscite come credenziali verificabili — contesto `originwitness-v0.1`

Le uscite di questo progetto diventano credenziali **VC 2.0** (Raccomandazione W3C del 15/05/2025) firmate con
Data Integrity **eddsa-jcs-2022** o **eddsa-rdfc-2022**, chiave `did:key` Ed25519, stato facoltativo in una
**Bitstring Status List**. La riga di comando aggiunge sempre una seconda prova post-quantistica nello stesso
insieme (dal 29/12/2026; con la sola Ed25519 si firma scrivendo `--solo-classica`), **slhdsa128-jcs-2024** / **-rdfc-2024**, **mldsa44-jcs-2024** / **-rdfc-2024** o **mldsa65-jcs-2024** / **-rdfc-2024** (§6). Le può leggere ogni verificatore VC 2.0 che accetta queste suite, non solo questo progetto.

| uscita | credenziale (`type`) | soggetto | `documento` |
|---|---|---|---|
| ricevuta white list (`originwitness/legalita/WHITE_LIST.md`) | `WhiteListReceiptCredential` | `WhiteListReceipt`: `formato`, `esito`, `impronta` | la ricevuta intera |
| scheda di conservazione EUDR (`originwitness/bilancio/conserva.py`) | `RetentionRecordCredential` | `RetentionRecord`: `formato`, `conservaFinoAl`, `impronta` | la scheda intera |
| fascicolo del fornitore (`originwitness/fascicolo/FASCICOLO.md`) | `SupplierDossierCredential` | `SupplierDossier`: `formato`, `impresa`, `validoAl`, `perTipo`, `impronta` | `registrato_entro` e `registro` |
| equivalenza antimafia (`originwitness/legalita/PROTOCOLLI.md` §1) | `AntimafiaEquivalenceCredential` (con `validUntil` alla fine del giorno di scadenza, ora italiana) | `AntimafiaEquivalence`: `formato`, `esito`, `validoFino`, `impronta` | la scheda intera |
| scheda di un protocollo di legalità (`originwitness/legalita/PROTOCOLLI.md` §2) | `LegalityProtocolCredential` | `LegalityProtocol`: `formato`, `impronta` | la scheda intera |
| legame CIG → gara OCDS ANAC (`originwitness/legalita/OCDS.md`) | `ProcurementLinkCredential` | `ProcurementLink`: `formato`, `impronta` | la ricevuta intera |

**Da dove viene un esito.** Un soggetto non dice mai un esito senza dire da dove viene. L'`esito` di una ricevuta white
list e di un'equivalenza finisce in `_dichiarata` (una persona ha letto l'elenco) o è `non_stabilito`; ogni voce di `perTipo`
è una della lista chiusa di FASCICOLO.md §2.4 (`positivo_con_risposta`, `positivo_con_scheda`, `positivo_dichiarato`,
`numero_dichiarato_non_confermato`, `numero_non_utilizzabile`, `numero_inesistente`, `non_documentato`,
`negativo_dichiarato`, `negativo_non_documentato`, `mancante`). La firma dell'emittente non cambia un «dichiarato» in un
«provato».

## 1. Forma

- `@context`: esattamente `["https://www.w3.org/ns/credentials/v2", CONTESTO]`, dove CONTESTO è
  `https://robertolocatelli81-dev.github.io/originwitness/contesti/originwitness-v0.1.jsonld` (il file
  `originwitness/vc/contesti/originwitness-v0.1.jsonld`, JSON-LD 1.1, termini protetti, vocabolario
  `https://robertolocatelli81-dev.github.io/originwitness/vocab#`). I due indirizzi sono la cartella `docs/`
  di questo repository servita da GitHub Pages (`docs/contesti/`, lo stesso file al byte, e `docs/vocab/`); chi verifica
  con questo progetto non li apre mai: legge il file del pacchetto, con la SHA-384 fissata.
- `relatedResource`: `[{"id": CONTESTO, "digestSRI": "sha384-…"}]`, il digest del file del contesto (VC 2.0 §5.3):
  chi lo scarica dalla rete sa se è lo stesso.
- `credentialSubject.documento` è il documento d'origine come valore JSON (`@json`): entra intero e invariato, quindi
  la credenziale porta proprio i byte che il modulo d'origine controlla. `impronta` è l'impronta che quel modulo dà
  (JCS SHA-256 di ricevuta e scheda: la stessa che riceve le marche del tempo) o la SHA-256 del file del fascicolo.
- Il fascicolo non entra intero (con le prove può pesare centinaia di MB): entrano impresa, data, esiti per tipo, il
  riferimento al registro e l'impronta del file, che chi verifica confronta con il file se lo riceve.
- `validUntil` dell'equivalenza è l'ultimo secondo del giorno di scadenza **in Italia**, scritto in UTC
  (`…T21:59:59Z` con l'ora legale, `…T22:59:59Z` senza; direttiva 2000/84/CE): con `T23:59:59Z` la credenziale
  valeva una o due ore oltre la scadenza dell'iscrizione.
- Privacy: la ricevuta white list porta la partita IVA solo come impronta con chiave; il fascicolo porta
  l'identificativo dell'impresa in chiaro, come il registro: per una ditta individuale la partita IVA è un dato
  personale, e chi riceve la credenziale del fascicolo lo legge.

## 2. Verifica

`vc.uscite.verifica` fa la verifica completa del modello (forma, JSON-LD con i soli contesti fissati, firma, stato) e
poi il contenuto: `@context` e `type` nostri, `relatedResource` con il digest del file, e un soggetto **uguale** a
quello che il documento dà, ricontrollato dal suo modulo. Una credenziale con una firma valida ma un soggetto che il
documento non dà è rifiutata. La firma deve essere dell'emittente dichiarato: `issuer` è la `did:key` di una delle
prove verificate (una credenziale firmata con un'altra chiave a nome dell'emittente è rifiutata), e la lista di stato
deve avere lo stesso `issuer` ed essere firmata con la sua chiave (una lista firmata da altri non toglie una revoca).
«Valida» dice che ha firmato la chiave di `issuer`, non di chi è quella chiave: una `did:key` la crea chiunque (chi
vuole una ricevuta «iscritta_dichiarata» se la scrive e se la firma). Per questo l'esito porta sempre `emittente`, e chi
verifica dà le chiavi di cui si fida (`emittenti` in `vc.uscite.verifica`, `--emittente DID` nella riga di comando,
ripetibile): con un altro emittente la credenziale è non valida. Senza `--emittente` l'esito dice solo chi ha
firmato. Senza la lista di stato, una credenziale che ne ha una è «non verificata», mai valida. L'esito porta anche
`firmatari`, le `did:key` di tutte le prove verificate; con `firmatari` (`--firmatario DID`, ripetibile) ognuna di
quelle chiavi deve avere una prova valida (§6).

**Il JSON letto e il grafo firmato.** Con `eddsa-rdfc-2022` la firma copre il grafo RDF, mentre periodo, emittente e
stato si leggono dalle chiavi JSON. La stessa credenziale riscritta con `credentialStatus` o `validUntil` sotto il
loro IRI, sotto un altro nome di un contesto in linea, in `@included` o con `@reverse` ha lo stesso grafo e la stessa
firma, e il JSON non mostra più la revoca o la scadenza (misurato il 2/12/2026: una credenziale revocata risultava
valida). La verifica rifiuta quindi una credenziale se: una chiave della radice comincia con `@` (tranne `@context`);
`id`, `type`, `issuer`, `validFrom`, `validUntil`, `credentialSubject`, `credentialStatus`, `credentialSchema`,
`relatedResource`, `evidence`, `termsOfUse` o `refreshService` hanno nel grafo un numero di valori diverso da quello
sotto la loro chiave JSON; il documento usa `@included`, `@reverse` o `@graph`; un altro nodo ha lo stesso `id`
della credenziale (`vc.jsonld.fedele`).

**Che cosa non si valuta.** `credentialSchema`, `evidence`, `termsOfUse` e `refreshService` si controllano nella forma e
basta: nessuno schema si scarica e nessuna condizione d'uso si applica. Se la credenziale ne porta, l'esito li nomina in
`non_valutati`, e decide chi verifica.

**Lista di stato vecchia.** La verifica è senza rete: la lista la dà chi presenta la credenziale, e una lista di
prima della revoca ha una firma valida quanto quella di dopo. Ogni esito in `status` porta `lista_valida_dal` (il
`validFrom` della lista usata), e chi verifica fissa il minimo con `lista_non_prima` (`--lista-non-prima ISTANTE`):
una lista più vecchia, o senza `validFrom`, è un rifiuto. Senza questo minimo la verifica dice lo stato **secondo
la lista data**, non lo stato di oggi.

**Fascicolo senza il file.** Il soggetto di una `SupplierDossierCredential` si ricostruisce solo dal file del
fascicolo (`--fascicolo F`): allora l'esito porta `"fascicolo": "confrontato"`. Senza il file si controlla la forma
chiusa del soggetto e l'esito porta `"fascicolo": "non_confrontato"`: gli esiti per tipo sono allora solo ciò che
l'emittente ha firmato.

## 3. Stato

La lista si gestisce con il comando `lista` (nuova, imposta): ogni cambio produce un nuovo file firmato; la
pubblicazione all'URL della lista è dell'operatore. L'indice di ogni credenziale lo assegna l'operatore, che tiene
l'elenco di quelli usati: la norma chiede di sceglierlo a caso tra i liberi (Bitstring Status List §2.1), e
`vc.stato.indice_libero` lo fa dato quell'elenco.

## 4. Riga di comando

    python -m originwitness.vc chiave --uscita seme.bin [--algoritmo eddsa|mldsa44|mldsa65|slhdsa128]
    python -m originwitness.vc lista nuova --id URL_LISTA --scopo revocation --seme seme.bin --seme pq.bin|--solo-classica --dal ISTANTE --uscita lista.json
    python -m originwitness.vc emetti --tipo ricevuta|fascicolo|conservazione|equivalenza|protocollo|ocds --file F --seme seme.bin --seme pq.bin|--solo-classica \
        --id urn:uuid:… --dal ISTANTE [--suite jcs|rdfc] [--stato revocation URL_LISTA INDICE]
    python -m originwitness.vc verifica --file VC.json [--emittente DID ...] [--firmatario DID ...] [--lista lista.json ...] \
        [--lista-non-prima ISTANTE] [--fascicolo F]
    python -m originwitness.vc lista imposta --file lista.json --indice N --valore 1 --seme seme.bin --seme pq.bin|--solo-classica --dal ISTANTE --uscita lista2.json

Per `ricevuta` il file può essere la ricevuta o l'uscita intera di `controlla_elenco` o di `dichiara_lettura`
(`python -m originwitness.legalita.…`). Uscita 0:
fatto o valida; 1: non valida (con i motivi); 2: argomenti o file non validi. Se un file accanto (`--lista`,
`--fascicolo`) non si legge, l'uscita è 2, ma una credenziale già provata falsa resta 1: il file mancante è detto su
stderr. Un'opzione si scrive per intero, una volta sola (salvo le ripetibili) e mai vuota; gli errori nominano
l'opzione e non ripetono il valore dato. Nessun comando usa la rete. Il seme
nasce in un file nuovo del solo proprietario (0600; su Windows, ACL del solo proprietario) e non si sovrascrive mai;
un seme di un altro utente, su cui altri hanno un permesso (modo POSIX, lista d'accesso di macOS o di Windows) o
raggiunto da un collegamento non si usa; lo stesso per `--chiave-file` e `--controllo-file` degli altri comandi. Due `--lista` con lo stesso `id` sono un rifiuto.

## 5. Dipendenze

Python ≥ 3.10, `cryptography` ≥ 50.0.0, `PyLD` ≥ 3.3.0 (facoltative per il resto del progetto; senza, il modulo
rifiuta con il motivo); per SLH-DSA anche `SLH-DSA` ≥ 0.2.5 (gruppo `pq`, LGPL-3.0-or-later). Conformità alle suite
W3C: `conformita/RISULTATI.md`.

## 6. Prove post-quantistiche

**Perché.** Una firma Ed25519 la potrebbe falsificare un computer quantistico abbastanza grande, e queste prove si
conservano anni (cinque per l'EUDR). ML-DSA (FIPS 204) poggia sui problemi a reticolo: il 30/11/2026 nel repository
pubblico `anthropics/formal-math` (cartella `lattices`, letto il 3/12/2026) sono usciti quattro articoli con la loro
formalizzazione, il primo su algoritmi quantistici quasi-polinomiali per reticoli interi e di modulo; il README dichiara
che i risultati sono asintotici e che gli algoritmi non sono pratici per i parametri di ML-KEM e ML-DSA. SLH-DSA
(FIPS 205) poggia solo su funzioni di hash: è la seconda firma che questo progetto consiglia per le prove a lunga
conservazione.

Il 2/12/2026 ONCD, NSA e CISA hanno dichiarato insieme (pagina CISA «Joint Statement on Recent Advances in
Cryptographic and Cybersecurity Capabilities», letta il 4/12/2026) che aziende statunitensi di intelligenza
artificiale hanno comunicato scoperte che toccano la sicurezza di una parte della crittografia in uso, senza dire
quali algoritmi; la loro valutazione è che non c'è una minaccia immediata e diffusa. L'Executive Order 14412 del
22/06/2026 (Federal Register, FR Doc 2026-12909, letto il 4/12/2026) fa emanare a
OMB una guida che impone alle agenzie federali statunitensi di portare i sistemi «high value asset» e «high impact»
(dall'inventario da rivedere sono esclusi i National Security Systems) alla crittografia post-quantistica per lo
scambio di chiavi entro il 31/12/2030 e per le firme digitali entro il 31/12/2031 (sez. 4(b)). Questo progetto non è un sistema federale: le date
dicono dove va il mercato. `norme/sorveglia.py` segue l'EO 14412.

**Norma.** W3C Quantum-Resistant Cryptosuites v1.0, First Public Working Draft del 16/06/2026; seguita la bozza degli
editori al commit 464de00 (8/12/2026): non è ancora una Raccomandazione, gli identificativi possono cambiare e allora
diventano suite nuove. Dal 07/12/2026 (commit 5eff0a6) la bozza mette il `@context` del documento nella prova delle suite jcs (come
EdDSA); nelle rdfc entra nella configurazione firmata e non nella prova. Le prove fatte prima, senza `@context` nella
prova jcs, qui si verificano ancora (un altro verificatore che segue la bozza può rifiutarle). hashData con SHA-256, con SHA-384 per ML-DSA-65 (categoria 3, anche come hash di
RDFC-1.0). `proofValue` e chiavi in multibase base64url (`u`), Multikey `0x9024` (ML-DSA-44), `0x9124` (ML-DSA-65) e
`0xa024` (SLH-DSA-SHA2-128s). Le suite `falcon512-*` e `sqisign1-*` della bozza non ci sono (la libreria
`cryptography` non ha FALCON né SQIsign) e nemmeno le suite a divulgazione selettiva `*-sd-2024`: sono rifiutate
con il motivo.
La bozza non dice quale variante di FIPS 204 / FIPS 205 usare: i suoi vettori si verificano con la firma «pure» e il
contesto vuoto (misurato in `tests/test_pq.py`), ed è quella usata qui. Un insieme ha al più 16 prove.

**Credenziale ibrida.** `chiave --algoritmo slhdsa128` crea il segreto (Multikey `0x9d26` + 64 byte, file del solo
proprietario); `emetti --seme ed.bin --seme pq.bin` fa un insieme di due prove indipendenti con la stessa forma
canonica. L'`issuer` è la `did:key` Ed25519: una `did:key` contiene una sola chiave, quindi il legame tra le due
chiavi lo dà chi verifica, con `--firmatario` per ognuna. L'esito dice lo strato post-quantistico a parte, in
`post_quantistica`: `assente` (nessuna prova ML-DSA o SLH-DSA), `non_valida`, `non_controllata` (manca la libreria:
la credenziale non è valida, ma non è provata falsa), `valida_di_un_firmatario_atteso` (la chiave è fra i
`--firmatario`) o `valida_di_chiave_non_attesa` (una prova in più la aggiunge chiunque, con una chiave sua). Senza `--firmatario`, chi toglie la prova post-quantistica
lascia una credenziale che vale con la sola Ed25519 (`firmatari` lo mostra); con `--firmatario` è non valida.
Con `--firmatario` anche ogni lista di stato deve avere una prova valida di ognuno (altrimenti chi falsifica la sola
Ed25519 toglie una revoca con una lista sua): le liste di una credenziale ibrida si firmano con
`lista nuova|imposta --seme ed.bin --seme pq.bin`.
