# La risposta del sistema UE su un numero di dichiarazione — `originwitness-risposta-traces/0.1`

**Che cosa fa.** Il numero di una dichiarazione di dovuta diligenza (DDS) o semplificata (SD) lo scrive l'operatore nella
scheda di conservazione (`originwitness/bilancio/conserva.py`): che esista lo sa solo il sistema d'informazione dell'EUDR.
L'operatore interroga il sistema con le sue credenziali e salva la risposta. Questo modulo la legge fuori rete, la confronta con la
scheda e ne fa una ricevuta. **Il programma non si collega al sistema UE.**

**Quanto vale.** La risposta non è firmata: la politica pubblicata nel WSDL chiede il trasporto cifrato e un nome utente, non una
firma del messaggio. Salvata in un file **vale quanto chi l'ha salvata**: chiunque può scriverne una uguale. Il
collegamento fra una richiesta e la sua risposta è anch'esso solo la parola di chi le ha salvate.

## 1. Fonti (lette il 30/12/2026)

Servizi di produzione `https://eudr.webcloud.ec.europa.eu/tracesnt/ws/`, documentazione 8.2.4.1, versione V4. Lo schema di
verifica (`EUDRVerifyDeclarationServiceV4?xsd=3`) è lo stesso nel servizio di prova, salvo l'indirizzo.

| risposta ammessa | servizio | che cosa porta |
|---|---|---|
| `VerifyDeclarationResponse` | `EUDRVerifyDeclarationServiceV4` | `result`, `status` facoltativo, `dateTime`. **Non porta il numero**: serve anche la richiesta |
| `GetDdsResponse`, `GetDdsByInternalReferenceResponse` | `EUDRDueDiligenceStatementServiceV4` | da 0 a 100 `ddsOverviewList`, ognuno con il suo numero e il suo stato |
| `GetSdResponse`, `GetSdByInternalReferenceResponse` | `EUDRSimplifiedDeclarationServiceV4` | lo stesso, in `sdOverviewList` |

La verifica è descritta solo nel WSDL e nel suo schema: le pagine della documentazione non ne parlano.

## 2. Che cosa si accetta

Un file XML in UTF-8 senza BOM, al più 1 MiB, senza DOCTYPE: la busta SOAP 1.1 intera (l'eventuale `Header` non si legge) o
il solo elemento della risposta. Dentro la risposta l'elenco è chiuso, dallo schema: un elemento sconosciuto, ripetuto,
fuori ordine o di un altro spazio dei nomi, un attributo, un commento o un testo fuori posto è un rifiuto con il motivo. Lo è
anche un errore del servizio (`Fault`). Dei campi che non servono al confronto si controlla il posto, non il valore.

La richiesta (`--richiesta`) è il messaggio `VerifyDeclarationRequest`; serve con `VerifyDeclarationResponse` e solo con quella. La
sua intestazione può avere le credenziali dell'operatore: non si legge e non si copia, ma è meglio salvare il solo corpo.

## 3. Confronto con la scheda

Tutto ciò che segue è un rifiuto, non un esito:
- la scheda non ha un numero del sistema, o la risposta è dell'altro tipo di dichiarazione (DDS e SD);
- il numero della richiesta non è quello della scheda; nessuna voce dell'elenco ha quel numero, o ne ha più di una;
- il numero di verifica, quando è sia nella risposta (o nella richiesta) sia nella scheda, dà un'altra impronta;
- `EXISTING_USABLE` con stato `REJECTED`, `WITHDRAWN` o `CANCELLED`, che lo schema chiama non utilizzabili; `NON_EXISTENT` con uno stato;
- `NON_EXISTENT` quando la scheda non ha l'impronta del numero di verifica: il sistema lo dice della **coppia** dei due numeri, e
  l'errore potrebbe essere nel secondo;
- una verifica fatta più di un giorno prima della data di presentazione scritta nella scheda;
- una risposta (o, nell'elenco, la voce) con una data di più di un giorno dopo l'istante in cui è detta salvata;
- nell'elenco, una seconda voce con lo stesso numero scritto con spazi o con altre maiuscole.

| `esito` | verifica | elenco |
|---|---|---|
| `utilizzabile` | `EXISTING_USABLE` | stato `AVAILABLE` o `ARCHIVED` (gli stati ammessi per una DDS richiamata da un'altra, pagina «Validation Rules») |
| `non_utilizzabile` | `EXISTING_NON_USABLE` | ogni altro stato dello schema |
| `inesistente` | `NON_EXISTENT` | mai: un numero che non c'è nell'elenco è un rifiuto, l'elenco porta solo le dichiarazioni di chi chiede |

La regola dell'elenco è **nostra**, non una frase del sistema: l'elenco porta lo stato, non un giudizio. Abbiamo preso i due stati
che la pagina «Validation Rules» ammette per una DDS richiamata; la pagina dell'API V4 (`submitDds`) è più stretta («Blocked if any
referenced statement is not in available status»), quindi una `ARCHIVED` qui è `utilizzabile` e là non si potrebbe richiamare. Dall'altra
parte `GROUPED` è lo stato normale di una dichiarazione già richiamata da un'altra, e `SUBMITTED` di una appena presentata: qui
danno `non_utilizzabile`, che vuol dire «oggi non richiamabile», non «ritirata». Nella verifica invece decide il sistema: con
`EXISTING_USABLE` rifiutiamo solo i tre stati che lo schema chiama non utilizzabili, e uno stato come `GROUPED` resta `utilizzabile`.
I due rami possono quindi dare esiti diversi sullo stesso stato; la ricevuta porta sempre lo `stato` com'è scritto.

## 4. La ricevuta

JSON canonico (RFC 8785), oggetto chiuso: `formato`; `risposta` (il nome dell'elemento letto); `sha256` e `byte` del file della
risposta; `richiesta_sha256` (o `null`); `scheda_sha256`, l'impronta della scheda; `riferimento`; `stato` (o `null`);
`esito`; `data` (nella verifica l'istante della risposta, nell'elenco la `date` della voce o `null`, com'è scritta);
`verifica`: `uguale`, `non_in_scheda` o `non_nella_risposta`; `dichiarato`: `{ruolo, il}` di chi l'ha salvata, mai un nome;
`avvertenza`, il testo fisso su quanto vale.

Il numero di verifica è un codice di sicurezza: non entra nella ricevuta e non è mai stampato. Non vi entrano nemmeno
`updatedBy` (il nome di una persona), le comunicazioni dell'autorità e gli altri numeri dell'elenco. Il file della risposta li ha
in chiaro: si conserva, non si allega.

Nel fascicolo la ricevuta si allega accanto alla sua scheda (`originwitness/fascicolo/FASCICOLO.md`, 2.2).

    python -m originwitness.bilancio.risposta_traces --scheda scheda.json --risposta risposta.xml \
        [--richiesta richiesta.xml] --chiave-file chiave.bin --ruolo operatore --salva ricevuta.json

Uscita 0: ricevuta scritta e stampata, qualunque sia l'esito; 2: argomenti o file non validi, o un confronto che non torna.

## 5. Che cosa non dice

Che la risposta venga davvero dal sistema; che lo stato sia lo stesso oggi; che la dichiarazione sia di questa impresa o di questa
merce; che ciò che dichiara sia vero. Il formato viene dagli schemi e dagli esempi pubblicati: nessuna risposta vera è stata letta.
