# Termini d'uso delle fonti lette da sorveglia.py

Cosa entra in questa cartella dalle fonti: identificativi CELEX degli atti collegati, date di vigore, impronte
SHA-256, i dati descrittivi delle altre fonti (ultima voce) e, per Normattiva, i primi 160 caratteri dell'articolo
seguito (campo «inizio» di `stato.json`).

- **Normattiva** — avviso legale letto il 4/12/2026 su https://www.normattiva.it/staticPage/legal: «La riproduzione
  dei testi forniti nel formato elettronico è consentita purchè venga menzionata la fonte, il carattere non autentico
  e gratuito.» Fonte: Normattiva (www.normattiva.it), articolo indicato dall'URN in `fonti.json`. I brani in
  `stato.json` non sono autentici e sono gratuiti; «L'unico testo ufficiale e definitivo è quello pubblicato sulla
  Gazzetta Ufficiale Italiana a mezzo stampa, che prevale in casi di discordanza.»
- **Cellar** (interrogazione SPARQL di https://publications.europa.eu/webapi/rdf/sparql) — letto il 4/12/2026:
  - il catalogo data.europa.eu (scheda «sparql-cellar-of-the-publications-office», editore Publications Office of
    the European Union) dichiara come licenza di ogni distribuzione la Decisione 2011/833/UE
    (http://data.europa.eu/eli/dec/2011/833/oj);
  - il testo della Decisione, letto dal Cellar stesso (CELEX 32011D0833): art. 4, i documenti sono disponibili al
    riutilizzo per fini commerciali o no alle condizioni dell'art. 6, gratuitamente salvo l'art. 9 (costi marginali
    in casi eccezionali) e senza domanda individuale salvo l'art. 7; art. 6, le condizioni possono comprendere
    l'obbligo di citare la fonte, di non alterare il significato originale e la non responsabilità della Commissione;
  - nessun atto la modifica o la abroga secondo il Cellar (relazioni amends, repeals, based_on vuote; controllo
    positivo su 32023R1115 riuscito nello stesso giro) e il Cellar la dà in vigore (`resource_legal_in-force` 1,
    fine validità 9999-12-31);
  - la pagina copyright della Publications Office rimanda per le condizioni del Cellar a op-copyright@publications.europa.eu;
  - l'avviso legale di EUR-Lex (https://eur-lex.europa.eu/content/legal-notice/legal-notice.html) ha risposto
    HTTP 202 senza corpo agli strumenti e non è stato letto.

  Da questa fonte entrano solo identificativi CELEX, date e impronte, nessun testo. Fonte: Cellar, Publications
  Office of the European Union; i dati non sono modificati nel significato.
- **Tabelle ricavate dagli atti, in `originwitness/base/`** — `rischio_paesi.json` (allegato del reg. di esecuzione
  (UE) 2025/1093, da `aggiorna_rischio.py`) e `allegato1_eudr.json` (allegato I del reg. (UE) 2023/1115, testo
  consolidato 02023R1115-20260918, da `aggiorna_allegato1.py`, 14/12/2026): codici di paese e voci della nomenclatura
  combinata con le date di applicazione, non il testo. Stesse condizioni della voce Cellar (Decisione 2011/833/UE,
  art. 6): fonte citata in ogni file (CELEX, ELI), significato non alterato; il consolidato è uno strumento di
  documentazione e fa fede la Gazzetta ufficiale (lo dice il campo «nota»).
- **Fonti di tipo file, elenco, xsd, federal_register e github_release** (file e dataset scaricati, WSDL/XSD dei
  servizi, registro federale USA, rilasci su GitHub) — in `stato.json` entrano solo numeri di documento, nomi di
  file, tag, date di pubblicazione, conteggi, dimensioni in byte e impronte SHA-256, nessun contenuto delle fonti.
