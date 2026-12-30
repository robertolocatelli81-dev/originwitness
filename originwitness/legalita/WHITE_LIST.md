# White list antimafia: l'elenco conservato, con ricevuta e marche del tempo

Specifica 0.2 del modulo `legalita` di originwitness. Licenza CC BY 4.0 (il codice: Apache-2.0).

## 1. La norma in vigore (letta il 30/11/2026 sulle sedi ufficiali)

| Atto | Sede | Stato letto |
|---|---|---|
| L. 6 novembre 2012, n. 190, art. 1, commi 52-57 | Normattiva, testo vigente | «Testo in vigore dal: 26-8-2026» |
| DPCM 18 aprile 2013 (G.U. n. 164 del 15/07/2013, codice 13A06106) | Gazzetta Ufficiale, testo originario articolo per articolo | artt. 1-8 letti |
| DPCM 24 novembre 2016 (G.U. n. 25 del 31/01/2017, codice 17A00627) | Gazzetta Ufficiale | art. 1 letto: modifica gli artt. 2, 7, 8 e inserisce l'art. 3-bis |

Nessuna modifica del DPCM 18 aprile 2013 successiva al DPCM 24 novembre 2016 è stata trovata il 30/11/2026: il
DPCM non è su Normattiva e la Gazzetta Ufficiale non offre un testo coordinato; la sorveglianza delle fonti
(`norme/sorveglia.py`) non segue né la legge 190/2012 né i due DPCM: sono da rileggere a ogni versione di questa
specifica.

Ciò che il codice applica, con il punto della norma:

1. **Un elenco per prefettura.** L'elenco è istituito presso ogni prefettura; l'iscrizione la dispone la prefettura
   della provincia della sede dell'impresa (L. 190/2012, art. 1, c. 52; DPCM 2013, art. 1, c. 2, lett. f).
2. **Settori.** Le attività del c. 53 in vigore: lettere c), d), e), f), g), h), i), i-bis), i-ter), i-quater); le
   lettere a) e b) sono abrogate dal D.L. 23/2020 convertito dalla L. 40/2020. L'elenco è articolato in sezioni
   corrispondenti a queste attività (DPCM 2013, art. 2, c. 1).
3. **Durata.** «Salvi gli effetti conseguenti alle verifiche periodiche di cui all'art. 5, l'iscrizione nell'elenco
   conserva efficacia per un periodo di dodici mesi a decorrere dalla data in cui essa e' disposta» (DPCM 2013, art. 2,
   c. 3). Il rinnovo si chiede almeno trenta giorni prima della scadenza (art. 5, c. 1).
4. **Cancellazione in ogni momento.** La prefettura può verificare in qualsiasi momento, anche a campione, e cancella
   l'impresa se le condizioni mancano (DPCM 2013, art. 5, c. 3; L. 190/2012, art. 1, c. 52 e c. 55).
5. **Come si verifica.** «I soggetti di cui all'art. 83, commi 1 e 2, del Codice antimafia verificano l'iscrizione
   nell'elenco attraverso i siti istituzionali delle Prefetture competenti» (DPCM 2013, art. 7, c. 2). La consultazione
   dell'elenco è la modalità obbligatoria per i contratti pubblici nei settori del c. 53, indipendentemente dal valore
   (DPCM 2016, art. 1, lett. b, nuovo art. 3-bis, c. 1).
6. **Pubblicazione.** Ogni prefettura pubblica l'elenco nella sezione «Amministrazione trasparente» del proprio sito,
   «curandone il costante aggiornamento» (DPCM 2013, art. 8, c. 1).

## 2. Che cosa fa il modulo

Il modulo **scarica** l'elenco pubblicato da una prefettura, lo **conserva** e ne **rilascia una ricevuta**: quale
documento, quando, da dove, e per quale impresa lo si conserva. La ricevuta riceve **due marche del tempo
indipendenti** e entra nel registro a catena di hash (`originwitness/base/registro.py`). Chi controlla dopo, anche anni
dopo e senza rete, ricalcola le impronte.

**Il programma non legge il documento** (2.6): che cosa vi risulta per un'impresa lo stabilisce una persona che lo
apre. Il modulo non decide se un'impresa è affidabile.

### 2.1 Esiti di una ricevuta (lista chiusa)

| Esito | Quando |
|---|---|
| `non_stabilito` | il documento è conservato e nessuno l'ha ancora letto: è l'unico esito che il programma scrive da solo |
| `iscritta_dichiarata` | una persona ha letto il documento e dichiara che la partita IVA compare nell'elenco degli iscritti |
| `richiedente_dichiarata` | come sopra: compare nell'elenco di chi ha chiesto l'iscrizione |
| `assente_dichiarata` | come sopra: è l'elenco della prefettura competente e la partita IVA non vi compare |

Gli ultimi tre li dichiara una persona che ha letto il documento, col comando `dichiara_lettura` (2.6) o, dalla libreria,
con `white_list.ricevuta(…, trovata=True o False, ruolo=…, dichiarato_il=…)`: nessun modulo li ricava dal documento. Il nome dell'esito dice che è una dichiarazione, e la ricevuta porta il ruolo di chi la fa e quando
(`dichiarato`): nel registro, nel fascicolo, nell'equivalenza e nelle credenziali non diventa mai «provato».

`assente_dichiarata` non vuol dire «cancellata»: un elenco dice chi c'è, non perché qualcuno non c'è.

### 2.2 Stato a una data

Lo stato di un'impresa a un istante T si ricava dalle ricevute registrate entro T:

- `non_verificato` se non c'è una lettura della prefettura competente con data entro la **freschezza** scelta
  dall'operatore (per esempio 1 giorno prima di un pagamento): una lettura vecchia non vale mai `iscritta_dichiarata`;
- `non_verificato` anche quando l'elenco indica una scadenza dell'iscrizione e T la supera;
- `non_verificato` se le letture fresche di **indirizzi diversi** dello stesso elenco dicono cose diverse: un'impresa
  è iscritta in una sola prefettura, e «assente» nell'elenco di un'altra, o «iscritta» in una copia d'archivio dello
  stesso sito, non dice niente dell'elenco giusto. Chi chiede lo stato indica allora l'indirizzo dell'elenco della
  prefettura competente (`url`), e contano solo le letture di quello;
- `non_verificato` se la ricevuta più recente di un elenco è `non_stabilito` (documento conservato e non letto), anche
  quando una più vecchia porta un esito dichiarato: il documento nuovo può dire altro;
- `non_verificato` se due ricevute dello **stesso indirizzo e dello stesso istante** dicono cose diverse: l'ordine in cui
  sono date non decide. Una ricevuta `non_stabilito` degli stessi byte (stessa `sha256`) non è discordante con la
  dichiarazione di chi li ha poi letti;
- una dichiarazione vale da `dichiarato.il`: per un istante T precedente il documento era conservato e non letto;
- altrimenti l'esito dell'ultima ricevuta (di ogni indirizzo conta la più recente).

### 2.3 Ricevuta

Oggetto JSON chiuso (chiavi ignote = rifiuto), hash SHA-256 del JSON canonico RFC 8785:

| Chiave | Contenuto |
|---|---|
| `formato` | `originwitness-white-list-ricevuta/0.2` |
| `url` | indirizzo https del documento scaricato, su un sito istituzionale delle prefetture (2.7) |
| `letto_il` | istante UTC in cui la risposta è arrivata |
| `sha256` / `byte` | impronta e lunghezza dei byte ricevuti |
| `http` | `Last-Modified`, `ETag`, `Content-Type` della risposta, se presenti |
| `aggiornato_al` | data «aggiornato al» scritta nel documento, se c'è |
| `elenco` | `iscritti` o `richiedenti` |
| `piva_hmac` | impronta a due livelli della partita IVA cercata (validata con la cifra di controllo) con una chiave dell'operatore di almeno 32 byte. E = `originwitness-white-list/piva/0.1` e un byte NUL; controllo = HMAC-SHA256(chiave, E, `controllo`, un byte NUL, partita IVA), scritto in 64 cifre esadecimali; impronta = HMAC-SHA256(i 32 byte del controllo, E, partita IVA) (`originwitness/base/impronte.py`) |
| `esito` | uno dei quattro di 2.1; per `iscritti` non `richiedente_dichiarata`, per `richiedenti` non `iscritta_dichiarata` |
| `dichiarato` | `null` con `non_stabilito`; altrimenti `{"ruolo", "il"}`: il ruolo di chi ha letto (lista chiusa in `originwitness/base/registro.py`, mai un nome) e l'istante UTC in cui lo dichiara, non prima di `letto_il` |

### 2.4 Due marche del tempo, gratuite e indipendenti

Le due marche predefinite non sono qualificate: dimostrano che l'impronta esisteva a quell'ora, ma non hanno la
presunzione di esattezza della data e di integrità che il regolamento (UE) n. 910/2014 (eIDAS), art. 41, par. 2,
riconosce solo alla validazione temporale elettronica qualificata. Chi ne ha bisogno configura una TSA qualificata
dell'elenco di fiducia UE al posto di quella predefinita: la ricevuta e la verifica restano le stesse.

1. **RFC 3161**: l'hash della ricevuta è marcato da una TSA (predefinita: freetsa.org; configurabile, anche una TSA
   qualificata eIDAS a scelta dell'operatore). freetsa.org dichiara il servizio gratuito e non pubblica condizioni d'uso
   (pagina letta il 30/11/2026). I certificati della TSA con cui verificare una marca li dà chi verifica
   (`marca.verifica_rfc3161(…, ca_file)`): il progetto non ne distribuisce. La marca è chiusa: `tipo`, `tsr_b64` e, se
   c'è, `tsa`; ogni altra chiave è un rifiuto. `tsa` è dichiarato da chi scrive la marca, la verifica non lo prova.
   La richiesta non segue rinvii. Una risposta si tiene solo se la firma torna con il certificato che porta e se riporta
   uguale il nonce della richiesta (RFC 3161 §2.4.2); la richiesta non si conserva, e chi verifica più tardi il nonce non lo può
   riguardare. Oltre a
   firma e percorso si rifiutano, come regola di questo progetto più severa di `openssl ts -verify`: un'ora che non è
   nella forma `AAAAMMGGhhmmss[.s…]Z` (RFC 3161 §2.4.2), un'estensione critica del TSTInfo, un
   certificato nominato in signingCertificate che non è nel percorso, e un percorso con un emittente che la marca, pur
   nominandone altri, non nomina (regole 9 e 10 di omega-nucleo-comune 0.11.0).
2. **OpenTimestamps**: lo stesso hash è ancorato alla catena Bitcoin tramite i calendari pubblici; la verifica finale
   non richiede di fidarsi di nessun ente. La risposta del calendario si legge tutta: se non è una prova nel formato
   OpenTimestamps con almeno un'attestazione in attesa di un calendario `https`, non c'è nessuna marca (una pagina
   d'errore con codice 200 diventava un file `.ots`).

Crittografia delle due marche: la marca RFC 3161 di freetsa.org è firmata con ECDSA P-384 e SHA-512, sotto una CA
RSA 4096 (misurato il 4/12/2026 su una marca vera): algoritmi classici, che un computer quantistico abbastanza grande
romperebbe; una TSA configurata al suo posto ha i suoi. La prova OpenTimestamps, una volta completata (`ots upgrade`),
è una catena di operazioni di hash fino all'intestazione di un blocco Bitcoin, senza firme; prima è un impegno in attesa
di un calendario pubblico. Le due marche restano indipendenti anche per questo. Ciclo provato: due prove fatte da
`marca_ots` il 2/12/2026, completate con `ots upgrade`, risalgono al blocco Bitcoin 978253; il 4/12/2026 la catena è
stata ricalcolata con la libreria `opentimestamps` 0.4.5 e la radice Merkle confrontata con l'intestazione del blocco
letta da due esploratori pubblici (blockstream.info, mempool.space): uguale, e diversa con un byte della prova alterato.
`ots verify` fa lo stesso controllo con un nodo Bitcoin proprio.

Verso l'esterno esce solo l'hash della ricevuta: nessun nome, nessuna partita IVA.

### 2.5 Che cosa prova una ricevuta, e che cosa no

- **Prova**: che i byte con quell'impronta esistevano al più tardi all'istante delle marche. Chi conserva il documento
  può mostrarlo e chiunque ne ricalcola l'hash. Un esito diverso da `non_stabilito` è una dichiarazione di chi ha
  fatto la ricevuta: lo si controlla rileggendo il documento.
- **Non prova da sola** che quei byte li abbia serviti la prefettura: i documenti delle prefetture non sono firmati e
  una connessione HTTPS non lascia una prova riutilizzabile da terzi. La ricevuta lo dichiara; l'URL e la data restano
  controllabili sulle copie della prefettura e degli archivi pubblici.

### 2.6 La lettura automatica non fa parte di questa versione

Le prefetture pubblicano l'elenco in formati diversi (PDF, fogli di calcolo, Word, pagine HTML, scansioni), con
sezioni di cancellati e di dinieghi, colonne di stato, righe barrate o nascoste, fogli con un nome, revisioni. Un
lettore automatico scritto per questa versione, su documenti di prova costruiti apposta, dava «iscritta» per righe
che una persona avrebbe visto cancellate, barrate, nascoste o in una parte del file non letta: è stato tolto il
29/12/2026 e non è nel pacchetto. Rientrerà
solo quando saprà elencare ogni parte del file e fermarsi su quella che non conosce.

In questa versione il comando scarica il documento, controlla che la risposta sia arrivata per intero (i byte
dichiarati dal server), lo scrive nel file indicato da `--salva` (mai sopra un file che c'è, leggibile dal solo
proprietario: contiene nomi di persone) e stampa la ricevuta con esito `non_stabilito`. Il documento non viene aperto
né interpretato, in nessun formato. Documenti oltre 64 MiB sono un errore.

Misura del 29/12/2026 su 31 elenchi degli iscritti presi dall'indice nazionale
(https://prefettura.interno.gov.it/it/white-list-nazionale), con l'ultimo lettore prima della rimozione: in 15 su 31
una persona doveva comunque leggere il documento (2 Word binari, 1 con revisioni non accettate, 3 fogli con righe,
colonne o testo barrati o nascosti, 9 PDF con parole come «sospesa», «scaduto», «diniego», «interdittivo»).

Riga di comando: `python -m originwitness.legalita.controlla_elenco --url URL --elenco iscritti --piva PIVA --chiave-file FILE
--salva FILE [--aggiornato-al AAAA-MM-GG] [--marca]`; la rete si apre solo dopo che URL, partita IVA, chiave e data
sono stati controllati, e solo in https verso i siti istituzionali delle prefetture (2.7), anche dopo un rinvio. Uscite: 0 documento
conservato e ricevuta stampata, 2 argomenti, scarico o scrittura non validi, 4 ricevuta fatta ma una marca del tempo non ottenuta.

Poi la persona apre il documento, lo legge e dichiara che cosa ha visto: `python -m originwitness.legalita.dichiara_lettura
--conservazione FILE --documento FILE --piva PIVA --chiave-file FILE --trovata si|no --ruolo RUOLO --salva FILE [--marca]`.
`--conservazione` è il JSON stampato dal primo comando. Il documento deve essere lo stesso (lunghezza e SHA-256) e la ricevuta di quella
partita IVA; una ricevuta che porta già una dichiarazione è un rifiuto. In `--salva` va la ricevuta nei suoi byte canonici, da dare a
`fascicolo crea --ricevuta`; cambiano solo `esito` e `dichiarato`, con l'ora del computer. Le marche del primo comando restano
della ricevuta `non_stabilito`: quella nuova ha un'altra impronta e chiede le sue. Uscite: 0, 2 e 4 come sopra. Il programma non sa
se la persona ha letto bene: per questo l'esito è «dichiarato», mai «provato».

### 2.7 Siti istituzionali delle prefetture

La norma vuole la verifica «attraverso i siti istituzionali delle Prefetture» (DPCM 2013, art. 7, c. 2) e la
pubblicazione dell'elenco nel sito della prefettura (art. 8, c. 1). La ricevuta accetta solo indirizzi https su una
lista chiusa di siti, ciascuno con il titolare del dominio letto nel Registro .it (whois.nic.it) l'1/12/2026:

| Sito | Titolare del dominio |
|---|---|
| `prefettura.interno.gov.it` | interno.gov.it: Ministero dell'Interno |
| `whitelist.prefmi.it` | prefmi.it: Prefettura di Milano U.T.G.; la pagina ufficiale della prefettura vi rimanda |
| `www1.prefettura.it` | prefettura.it: Ministero dell'Interno (sito precedente delle prefetture) |

Fuori, con il motivo: `utgpotenza.it`, a cui rimanda la prefettura di Potenza, ha il titolare nascosto nel registro e
non si può verificare come sito istituzionale; la prefettura di Sondrio rimanda a un foglio di Google, che non è un
sito della prefettura. Per queste due lo stato resta `non_verificato` e l'operatore verifica presso la prefettura.
Un sito si aggiunge solo con la stessa verifica (titolare nel registro, rimando dalla pagina ufficiale), datata.

## 3. Privacy

Negli elenchi ci sono anche imprese individuali, cioè persone. Il modulo:

- tratta solo le partite IVA dei fornitori dell'operatore, non l'elenco intero;
- nella ricevuta mette solo l'impronta con chiave della partita IVA (decisione del 01/12/2026): la ricevuta si può
  conservare e mostrare senza la partita IVA in chiaro. Per un controllo l'operatore mostra la partita IVA e il suo
  **controllo** (`white_list.chiave_di_controllo`, `python -m originwitness.fascicolo controllo`), e chiunque
  ricalcola l'impronta (`white_list.impronta_da_controllo`). La chiave non si mostra mai: le partite IVA con la
  cifra di controllo giusta sono 10^10, e chi ha la chiave le prova tutte e legge ogni altra impronta fatta con
  quella chiave. Limite: nel registro dei fornitori (`originwitness/base/registro.py`) e nel fascicolo l'impresa è
  iscritta con il suo identificativo in chiaro; lì la partita IVA di una ditta individuale c'è, e da un registro
  solo in aggiunta non si toglie;
- l'impronta è la stessa in tutte le ricevute della stessa partita IVA fatte con la stessa chiave: è uno pseudonimo
  stabile, che lega tra loro le ricevute e le credenziali dello stesso fornitore. Per una ditta individuale resta un
  dato personale pseudonimizzato (reg. (UE) 2016/679, art. 4, n. 5), non un dato anonimo;
- la partita IVA passa sulla riga di comando (`--piva`): su una macchina con più utenti gli altri la vedono
  nell'elenco dei processi finché il comando gira;
- il documento scaricato (che porta nomi di persone) nasce in un file del solo proprietario;
- nel repository non tiene nessun elenco né estratto: solo hash, date e indirizzi;
- verso le TSA e i calendari manda solo l'hash della ricevuta.

Il documento letto lo conserva l'operatore, che lo consulta per un suo obbligo di legge (DPCM 18 aprile 2013, art. 3-bis, inserito dal DPCM 24 novembre 2016).
