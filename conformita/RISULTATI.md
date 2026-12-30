# Suite di prova ufficiali W3C — esito misurato

Misura nostra con le suite pubbliche: non è una certificazione né un riconoscimento da parte del W3C.

Misura del 29 dicembre 2026 sul codice della 0.2.0, con il servizio `conformita/servizio_vcapi.py` (Python 3.11.2,
cryptography 51.0.1, PyLD 3.3.0, Node 22.23.2, senza rete) su `https://localhost:40443` e le suite scaricate dai repository W3C a questi commit:

| suite | commit | esito |
|---|---|---|
| [vc-di-eddsa-test-suite](https://github.com/w3c/vc-di-eddsa-test-suite) (eddsa-rdfc-2022 ed eddsa-jcs-2022) | `1e86cc4` | **57 su 57** |
| [vc-bitstring-status-list-test-suite](https://github.com/w3c/vc-bitstring-status-list-test-suite) | `960ab9a` | **19 su 19** eseguiti; 8 saltati dalla suite: 7 sulle proprietà facoltative statusSize, statusMessage e statusReference, che le voci del servizio non hanno, e 1 disattivato nella suite stessa (`it.skip`, id della lista) |
| [vc-data-model-2.0-test-suite](https://github.com/w3c/vc-data-model-2.0-test-suite) | `6283645` | **58 su 59** |

Gli stessi numeri della misura del 2 dicembre 2026 (Python 3.14.8, cryptography 51.0.0) agli stessi commit, che il 29
dicembre sono ancora gli ultimi. Licenze lette il 29/12/2026: BSD 3-Clause per la suite EdDSA; BSD 3-Clause o W3C test
suite license per la suite del modello dati; il repository della suite Bitstring non ha un file di licenza. Le suite si
eseguono e basta: nessun loro file è copiato qui. La suite del modello dati chiede Node 24 o più nuovo in `engines`: con
Node 22 gira.

Controllo del 29/12/2026: lo stesso servizio, con la verifica guastata apposta (risponde sempre «valida»), dà 13 fallimenti
nella suite EdDSA e 2 in quella del modello dati, ma nessuno nella suite Bitstring: i suoi 19 test non si accorgono di
un verificatore che accetta tutto. Che una credenziale revocata sia rifiutata lo provano i nostri test, non quella suite.

Le suite sanno fallire: al primo giro sullo stesso servizio il modello dati dava 13 fallimenti (9 presentazioni
firmate eddsa-rdfc-2022 non verificabili, un tipo mappato su un URL non valido e la ridefinizione di un termine protetto
accettati, `relatedResource` controllato male, `issuer` nullo accettato) e la suite EdDSA 3 (termini non definiti
accettati in emissione e in verifica, catene di prove `previousProof` non verificate); tutti corretti nel codice.

## L'unico fallimento

«The value of the relatedResource property MUST be one or more objects of the following form» chiede di accettare
`"digestMultibase": "uWZVc7WaX1h4D8rJVb-vlMIqxaEKEb1tYbX8fet7JJzQ"` (fixtures.js, riga 36). Decodificato sono 32 byte:
lo SHA-256 grezzo del contesto `https://www.w3.org/ns/credentials/v2`, senza l'intestazione multihash. La norma dice
altro: VC Data Model 2.0 §5.3 rimanda per `digestMultibase` a Data Integrity 1.0 §2.3, dove ogni valore «MUST be ... a
Multibase-encoded Multihash value». Qui si segue la Raccomandazione: un digest senza intestazione multihash è
rifiutato (`originwitness/vc/credenziale.py`, `_digest_multibase`). Il valore non compare nel testo della Raccomandazione VC 2.0.

## Rifare la misura

    python -m conformita.servizio_vcapi --porta 40443 --cert c.pem --chiave k.pem --seme seme.bin \
        [--registro chiamate.jsonl]

Poi in ogni suite (`npm ci --ignore-scripts`) un `localConfig.cjs` con l'emittente `https://localhost:40443/credentials/issue`
(eddsa-jcs-2022) o `/rdfc/credentials/issue` (eddsa-rdfc-2022), il verificatore `/credentials/verify` e
`/presentations/verify`, i tag della suite (`vc2.0`, `eddsa-jcs-2022`/`eddsa-rdfc-2022`, `BitstringStatusList`), e

    NODE_EXTRA_CA_CERTS=c.pem npx mocha --reporter dot --timeout 15000 tests/

(`--reporter dot`: senza, la suite del modello dati usa il suo reporter e a terminale non stampa niente.)

Il certificato e il seme sono di prova: il servizio ascolta solo su 127.0.0.1 e non va esposto.
