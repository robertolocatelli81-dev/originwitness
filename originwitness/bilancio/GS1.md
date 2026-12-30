# Messaggi GS1 per l'EUDR — profilo `gs1-eudr-p2`

**Che cosa fa.** Costruisce e legge il messaggio GS1 «RegulatoryNotification», con cui un fornitore passa al cliente i
numeri delle dichiarazioni di dovuta diligenza (riferimento e verifica dati da TRACES) e i prodotti a cui valgono.
È il formato con cui la catena di fornitura si scambia la DDS (reg. (UE) 2023/1115, art. 4 e art. 5).

## 1. Fonte (letta il 2/12/2026)

- GS1 European Union Deforestation Regulation Standard, **Release P-2, Provisional DRAFT Standard, ottobre 2026**
  (https://ref.gs1.org/standards/eudr; release precedente P, settembre 2025). Stato dichiarato: non ratificato, può
  cambiare prima della ratifica. © 2026 GS1 AISBL; il documento dichiara la proprietà intellettuale necessaria a
  implementarlo disponibile «to the greatest extent possible, on a royalty-free basis, or when necessary, under a RAND
  licence», secondo la GS1 IP Policy (https://www.gs1.org/standards/ip).
- Artefatti: JSON Schema `p.2.0/json-schema.json` (Draft 2020-12) e contesto `context.jsonld`, seguiti in
  `norme/fonti.json` come `gs1_eudr_schema` e `gs1_eudr_context` con lo sha256 accettato; **non copiati nel repo**:
  `norme/scarica_file.py` li scarica e li confronta con l'impronta.
- Il profilo porta la versione nel nome (`gs1-eudr-p2`) perché il `@context` prescritto dallo standard,
  `https://ref.gs1.org/standards/eudr/context.jsonld`, non la porta. In lettura si ammettono quello e i tre con
  versione (`p.0.0`, `p.2.0`, `p.3.0`).
- **Release P-3, Provisional DRAFT Standard, dicembre 2026** (letta il 14/12/2026): `p.3.0/json-schema.json` e
  `p.3.0/context.jsonld` sono identici al byte a quelli di `p.2.0` (sha256 ba29345b… e 649bb100…), quindi il
  profilo resta `gs1-eudr-p2` e lo schema seguito è quello di `p.3.0`. Il PDF della release corrente
  (https://ref.gs1.org/standards/eudr/) è seguito come `gs1_eudr_standard`: una release nuova fa cambiare la sua
  impronta.

## 2. Costruzione (`messaggio`)

Ingressi chiusi e controlli più stretti dello schema:
- mittente, destinatario e fornitore della DDS: **GLN** di 13 cifre con la cifra di controllo GS1;
- prodotti: **GTIN-14** con la cifra di controllo, lotto e seriale come gli AI (10) e (21) (1-20 caratteri);
- numero di riferimento della DDS da 1 a 14 caratteri e numero di verifica da 5 a 35 (XSD EUDR V4);
- date reali, la fine non prima dell'inizio.

Il numero di verifica nel messaggio va in chiaro, perché serve a chi lo riceve: il messaggio si consegna al cliente,
non si conserva. Nei nostri archivi (`originwitness/bilancio/conserva.py`) quel numero resta solo come impronta HMAC.

## 3. Lettura (`leggi`) e lo schema ufficiale

`valida_schema` applica lo schema GS1 con un validatore **chiuso**. Prima di validare controlla lo schema intero: le
parole chiave devono essere tra quelle che lo schema P-2 usa, ogni `$ref` deve risolversi, ogni `format` deve
essere noto; altrimenti rifiuto, perché una versione nuova dello schema non deve passare in silenzio. Poi seguono le
regole di JSON Schema 2020-12:
- `pattern` è una ricerca ECMAScript non ancorata, con `\d` solo 0-9;
- `format` è un'annotazione: i suoi esiti vanno negli avvisi, non negli errori;
- le proprietà non elencate sono ammesse (lo schema non ha `additionalProperties`).

Dove lo schema GS1 è più largo, `leggi` applica comunque i controlli della costruzione. Esempi misurati nei test:
- un GLN dentro altro testo (`x…x`) passa lo schema, perché i pattern non sono ancorati, ed è rifiutato da noi;
- una data inesistente è un avviso dello schema e un rifiuto nostro;
- un `regulatoryIdentifier` vuoto è ammesso dallo schema e rifiutato da noi (almeno una DDS);
- un campo facoltativo presente ma `null` è rifiutato.

Le forme GS1 Digital Link (`…/417/GLN`, `…/01/GTIN14[/10/lotto][/21/seriale]`) si leggono come gli oggetti; il lotto e il
seriale scritti con `%XX` si sciolgono (`AB%2F1` è il lotto `AB/1`). Le proprietà che il messaggio porta e `leggi` non
legge (lo schema le ammette; anche `applicableTransactions`) sono nominate in `avvisi`.
