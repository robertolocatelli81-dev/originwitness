# Fascicolo del fornitore — `originwitness-fascicolo/0.3`

La versione 0.3 (30/12/2026) aggiunge la risposta del sistema UE sul numero di una dichiarazione: senza, nessuna attestazione
retta da un numero è più positiva. Un file 0.2 è un rifiuto: si verifica con la versione 0.2.0 di questo progetto.

Un solo file che risponde a una domanda: **che cosa risultava di questa impresa il giorno X, secondo ciò che il registro
sapeva all'istante Y, con quali allegati, e che cosa ha una scheda di conservazione e che cosa è solo dichiarato da una persona**. Lo prepara chi tiene il registro dei fornitori (`originwitness/base/registro.py`) e lo
consegna a chi controlla: un committente, un revisore, un'autorità. Chi lo riceve lo verifica senza rete e senza il
registro intero.

## 1. Il file

JSON in forma canonica RFC 8785 (JCS), UTF-8, al più 256 MiB. Oggetto chiuso: esattamente queste chiavi.

| chiave | contenuto |
|---|---|
| `formato` | `"originwitness-fascicolo/0.3"` |
| `impresa` | `{"schema", "valore"}` come nel registro (LEI, PIVA_IT, EORI, GLN, IVA_UE, EUID) |
| `valido_al` | il giorno di cui si chiede, `AAAA-MM-GG` |
| `registrato_entro` | fin dove si legge il registro, `AAAA-MM-GGThh:mm:ssZ` (in mancanza: l'ultimo evento del registro) |
| `registro` | `{"sha256", "eventi", "ultimo_hash"}` del file del registro da cui il fascicolo è tratto |
| `eventi` | gli eventi dell'impresa registrati entro `registrato_entro`, identici alle righe del registro |
| `attestazioni` | quelle valide il giorno `valido_al` (lettura di `registro.stato_al`), ciascuna con `esito` (§2.3), `dichiarante` e `dichiarato_il`, `fonte_sha256`, `prova`, `controllo` e `risposta` (§2.2, o `null`) |
| `per_tipo` | per ognuno dei tipi del registro (`white_list`, `dds_eudr`, `protocollo_legalita`, `documento`) un esito della lista chiusa di §2.4 |
| `prove` | `{sha256: {"tipo", "contenuto"}}`: i file delle fonti allegati, ciascuno al più 64 MiB; `tipo` è uno dei due di §2.1, `contenuto` è base64 |

Un tipo di attestazione, un tipo di allegato, un ruolo o un esito fuori dalle liste chiuse è un rifiuto.

## 2. Prove

Si allega una prova solo se è la fonte di un'attestazione valida quel giorno (stessa SHA-256 di `fonte_sha256`); una
prova che nessuna attestazione chiede, o ripetuta, è un rifiuto. Fa eccezione la risposta TRACES (§2.2), che si allega accanto
alla scheda di cui parla.

### 2.1 Il tipo di un allegato si dichiara

Chi allega dichiara che cos'è l'allegato. Il programma non lo indovina dal contenuto. Lista chiusa:

| tipo | regola |
|---|---|
| `ricevuta_nostra` | un formato di §2.2, nei suoi byte canonici esatti (RFC 8785), valido per il modulo che lo definisce e adatto al tipo di attestazione. Qualunque differenza (un byte in meno, un BOM, un'altra codifica, uno spazio, una chiave doppia, un formato o una versione che non si conosce) è un rifiuto con il motivo. Non diventa mai un `documento_esterno` |
| `documento_esterno` | ogni altro file: un PDF, l'XML di una DDS, la ricevuta TRACES. Se ne conserva l'impronta e non se ne legge il contenuto, salvo per questo controllo: un file vuoto, o che si legge come una ricevuta di questo progetto, è un rifiuto (§2.5) |

### 2.2 Ricevute ammesse

| `controllo` | formato | sostiene |
|---|---|---|
| `white_list_ricevuta` | `originwitness-white-list-ricevuta/0.2` | un'attestazione `white_list`; `non_stabilito` non sostiene niente, `assente_dichiarata` non sostiene un esito positivo |
| `scheda_conservazione` | `originwitness-conservazione/0.1` | `dds_eudr` se è di una DDS o di una dichiarazione semplificata; `documento` in ogni caso |
| — | `originwitness-risposta-traces/0.1` | nessuna attestazione da sola: dice che cosa ha risposto il sistema UE sul numero di una scheda allegata |

La ricevuta della risposta (`originwitness/bilancio/RISPOSTA_TRACES.md`) si allega come le altre e nomina l'impronta della sua scheda.
È un rifiuto se la scheda non è allegata a un'attestazione valida quel giorno, se non ne ripete il numero, se è la
seconda sulla stessa scheda, o se un'attestazione la cita come fonte. L'attestazione che cita la scheda ne porta la SHA-256
in `risposta`. La risposta può essere arrivata dopo l'attestazione; la sua data è nella ricevuta e non si confronta con
`valido_al`: la legge chi controlla.

La dichiarazione di una ricevuta white list (`dichiarato.il`) non può essere dopo l'istante in cui l'attestazione entra
nel registro. Un `documento_esterno` ha `"controllo": "solo_impronta"`; un'attestazione senza file ha
`"prova": "non_allegata"` e `"controllo": null`.

### 2.3 Con risposta, con scheda, dichiarato, non documentato

Un'attestazione entra nel registro perché una persona la scrive: `dichiarante` è il suo ruolo (lista chiusa in
`base/registro.py`, mai un nome) e `dichiarato_il` l'istante della registrazione. L'allegato dice quanto vale:

| `esito` | quando |
|---|---|
| `positivo_con_risposta` | esito positivo retto da una scheda con un numero del sistema UE e dalla ricevuta di una risposta `utilizzabile` su quel numero |
| `positivo_con_scheda` | esito positivo retto da una `scheda_conservazione` valida che non ha un numero del sistema (informazioni degli artt. 9 e 5) |
| `numero_dichiarato_non_confermato` | una scheda con un numero del sistema UE senza la risposta, o una `dds_eudr` retta da un `documento_esterno` (che non si legge): il numero lo dice l'operatore, nessuno lo ha confermato. **Non è un esito positivo** |
| `numero_non_utilizzabile` | la risposta allegata dice che la dichiarazione esiste ma non è utilizzabile, o nell'elenco ha uno stato diverso da `AVAILABLE` e `ARCHIVED` (ritirata, rifiutata, ma anche già richiamata da un'altra: lo stato è nella ricevuta): **non è un esito positivo** |
| `numero_inesistente` | la risposta allegata dice che nessuna dichiarazione ha quei due numeri: **non è un esito positivo** |
| `positivo_dichiarato` | esito positivo di una persona su un tipo diverso da `dds_eudr`, con il file conservato: un `documento_esterno`, o una ricevuta white list (che cosa dice l'elenco lo ha dichiarato chi lo ha letto) |
| `non_documentato` | la persona ha registrato un esito positivo ma il file non è allegato: **non è un esito positivo** |
| `negativo_dichiarato` | esito negativo, con il file |
| `negativo_non_documentato` | esito negativo, senza il file: resta negativo |

Un PDF di un protocollo di legalità regge quindi `positivo_dichiarato`; l'XML o il PDF di una DDS `numero_dichiarato_non_confermato`.
Un'attestazione negativa resta negativa, con o senza risposta.

**Che cosa vuol dire «con risposta», e che cosa no.** Qualcuno ha salvato una risposta del sistema UE che dice utilizzabile la
dichiarazione con quel numero. La risposta non è firmata: vale quanto chi l'ha salvata. Chi ha una risposta sfavorevole può
non allegarla: l'esito è allora `numero_dichiarato_non_confermato`. Chi controlla e ha i due numeri può interrogare il sistema da sé.

**Che cosa vuol dire «con scheda», e che cosa no.** La ricevuta è di questo progetto, è intera e supera i controlli del suo
modulo: c'è una scheda che lega l'impronta di un file, una data e il termine di conservazione. Non prova
che la scheda sia di questa impresa: la scheda non ne porta l'identificativo.

### 2.4 Esito per tipo

- `mancante`: nessuna attestazione di quel tipo vale quel giorno;
- se almeno una è negativa: `negativo_dichiarato` se almeno una delle negative ha il file, altrimenti
  `negativo_non_documentato`;
- altrimenti il più debole degli esiti, in quest'ordine: `numero_inesistente`, `numero_non_utilizzabile`, `non_documentato`,
  `numero_dichiarato_non_confermato`, `positivo_dichiarato`, `positivo_con_scheda`, `positivo_con_risposta`. Una prova
  allegata per un'attestazione non copre un'altra che non ce l'ha.

Il fascicolo non dà un giudizio complessivo: quali tipi servono, e se basta una dichiarazione, lo decide chi controlla.

### 2.5 Un documento esterno che è una nostra ricevuta

Una ricevuta «assente» allegata come documento esterno passerebbe per un file qualsiasi. È un rifiuto un
`documento_esterno` che, tolti i byte NUL (UTF-16 e UTF-32), i BOM e gli spazi in testa e sciolte le sequenze `\u00XX`
e `\/`:
- nomina il formato di una ricevuta di questo progetto (white list, conservazione, equivalenza, protocollo di legalità,
  OCDS, GFC, risposta TRACES, Whisp), in qualunque versione e in qualunque punto; oppure
- comincia con `{` e una chiave, anche tagliata, di una ricevuta white list o di una scheda, o `avvertenza` (la prima di una
  risposta TRACES), e non è JSON intero: è una ricevuta tagliata.

Conseguenze: una credenziale o un documento che contiene una nostra ricevuta, o ne nomina il formato, non si allega come
documento esterno; si allega la ricevuta. Gli esiti di equivalenza, OCDS, GFC e Whisp e le schede dei protocolli non si allegano
in questa versione: si allega il documento da cui vengono. Un file compresso o cifrato non si apre: ciò che contiene
non si vede, e vale comunque al più `positivo_dichiarato`. Il file della risposta TRACES ha in chiaro il numero di verifica
e il nome di chi ha operato: si allega la ricevuta, non il file.

Che cosa il controllo di una ricevuta white list **non** fa: non confronta la data della lettura con il periodo di validità
dell'attestazione (una lettura di mesi prima sostiene l'attestazione come una di ieri), e una ricevuta
`richiedente_dichiarata` può sostenere un esito positivo. L'esito e la data sono nella ricevuta allegata: li legge chi
controlla.

## 3. Verifica

`verifica` legge il file (limiti di dimensione e di annidamento, chiavi doppie e costanti non JSON rifiutate),
richiede la forma canonica, ricontrolla ogni evento come fa il registro (chiavi, formato, hash di ogni evento), poi
**ricostruisce** il fascicolo dagli eventi e dalle prove e lo confronta con quello ricevuto: ogni campo che non
torna è un rifiuto con il motivo.

Senza il registro intero la verifica prova che ogni evento è integro e che le attestazioni, gli esiti per tipo e i
controlli sulle prove sono quelli giusti. Non può provare che nessun evento dell'impresa (per esempio una revoca) sia
stato lasciato fuori: per questo il fascicolo porta SHA-256, numero di eventi e ultimo hash del registro. Con
`--registro` la verifica confronta anche questo: il file deve avere quella SHA-256 e gli eventi del fascicolo devono
essere tutti e soli quelli dell'impresa registrati entro `registrato_entro`.

Senza `--registro` l'esito dice `"registro": "non_confrontato"`: il fascicolo è allora coerente al suo interno, ma chi
lo ha preparato può aver lasciato fuori un evento, o averlo scritto senza un registro. Il fascicolo non è firmato:
chi lo ha fatto lo dice la credenziale che lo porta (`originwitness/vc/USCITE.md`), quando lo ha fatto le marche del
tempo sulla sua impronta.

Per un'impresa con schema `PIVA_IT` la verifica controlla anche che ogni ricevuta white list allegata sia proprio di
quella partita IVA: l'operatore con `--chiave-file` (la sua chiave), chi verifica da fuori con `--controllo-file`,
il «controllo» di quella sola partita IVA che l'operatore gli dà (`python -m originwitness.fascicolo controllo`).
La chiave dell'operatore non si dà a nessuno: le partite IVA sono poche (10^10 con la cifra di controllo), e chi ha
la chiave le prova tutte e legge ogni altra impronta fatta con la stessa chiave. Dal controllo di una partita IVA
non si ricava niente sulle altre.

## 4. Riga di comando

    python -m originwitness.fascicolo crea --registro R.jsonl --impresa PIVA_IT:00123456782 --al 2026-12-02 \
        [--registrato-entro 2026-12-02T10:00:00Z] [--ricevuta FILE ...] [--documento FILE ...] --uscita F.json [--marca]
    python -m originwitness.fascicolo verifica F.json [--registro R.jsonl] [--chiave-file K | --controllo-file C]
    python -m originwitness.fascicolo controllo --impresa PIVA_IT:00123456782 --chiave-file K --uscita C

`--ricevuta` allega una `ricevuta_nostra`, `--documento` un `documento_esterno` (§2.1). `crea` scrive il fascicolo (mai sopra un file che c'è già) e stampa la sua impronta (SHA-256 del file), gli esiti per
tipo (§2.4) e, con `--marca`, le marche del tempo RFC 3161 e OpenTimestamps sull'impronta (`originwitness/legalita/marca.py`).
Uscita 0: fatto; 2: argomenti, registro o prove non validi; 4: fascicolo scritto ma una marca non ottenuta.
`verifica`: 0 valido; 1 non valido (con il motivo); 2 argomenti non validi, o un file che non si legge (un fascicolo già provato falso resta 1, e il file è
detto su stderr). `--chiave-file` e `--controllo-file` devono essere del solo utente che chiama. `controllo` scrive il controllo (64
cifre esadecimali) in un file nuovo del solo proprietario e non lo stampa.

## 5. Privacy

Nel fascicolo entrano solo ciò che già sta nel registro (identificativi d'impresa, nessun nome) e i file che
l'operatore sceglie di allegare. L'identificativo dell'impresa è **in chiaro**, nel fascicolo come nel registro: per
una ditta individuale la partita IVA è un dato personale (reg. (UE) 2016/679, art. 4, n. 1), e in un registro solo in
aggiunta non si cancella: l'operatore lo valuta prima di iscrivere una ditta individuale. Nelle ricevute white list
la partita IVA è un'impronta con chiave; chi ha il fascicolo conosce però la partita IVA a cui quelle impronte si
riferiscono. Un elenco di prefettura allegato come prova porta nomi di persone: si allega solo se serve.
