# Che cosa dicono più mappe della foresta 2020 — risultato di Whisp (`originwitness-whisp/0.1`)

**Che cosa fa.** Whisp (Open Foris, FAO) confronta un appezzamento con molte mappe e dà, per ognuna, quanta superficie vi ricade.
L'operatore scarica il risultato e questo modulo lo legge fuori rete: conserva **quale mappa dice cosa**, controlla che gli
appezzamenti siano quelli del file di geolocalizzazione, e dice se le mappe sono in disaccordo. Non le fonde in un
solo esito e non riporta il rischio calcolato da Whisp. Il programma non si collega a Whisp e non ne contiene dati.

Non è un giudizio di conformità, e il file non è firmato: **vale quanto chi l'ha scaricato e conservato**.

## 1. Fonti (lette il 30/12/2026)

- Whisp, https://github.com/forestdatapartnership/whisp, licenza MIT (il programma), versione 3.0.0a25 del 20/11/2026: nomi delle
  colonne, unità, soglia del 10 %. L'applicazione e l'API sono in https://github.com/forestdatapartnership/whisp-app, MIT.
- Termini dell'API (https://www.openforis.org/whisp-terms/, settembre 2025): i materiali si possono scaricare e riprodurre; Whisp
  non limita gli strati, ma ogni strato ha le condizioni di chi lo pubblica. Non si inviano dati personali.
- Licenza di ogni strato: catalogo di Google Earth Engine, scheda per scheda, e scheda JRC per EUFO_2020 (§3).

## 2. File accettati

`--file`: il GeoJSON della geolocalizzazione EUDR, che passa prima da `originwitness/bilancio/geo.py` (rifiutato lì, rifiutato qui).
`--whisp`: il GeoJSON che Whisp fa scaricare (`FeatureCollection`), al più 50 MiB. Sono rifiuti con il motivo:
- il CSV, e la risposta dell'API con la busta `{code, message, data}`: si dà il GeoJSON;
- una versione di Whisp diversa da 3.0.0a24 e 3.0.0a25: sono quelle di cui gli strati sono stati letti, e un'altra può cambiarne il senso;
- `whisp_processing_metadata` assente, non oggetto, con chiavi sconosciute o diverso da un appezzamento all'altro;
- appezzamenti che non sono tutti e soli quelli di `--file`: stesse posizioni a 6 decimali, in qualunque ordine e verso;
- `Unit` diversa da `ha` e `percent`; un valore che non è un numero, è negativo o supera l'appezzamento oltre il 10 % e 0,01 ettari;
- una mappa detta non disponibile che ha un valore.

## 3. Mappe lette

Solo le mappe della foresta nel 2020 di cui i diritti sono chiari. La citazione di ognuna è nell'esito.

| colonna | mappa | licenza | copertura |
|---|---|---|---|
| `EUFO_2020` | JRC, copertura forestale 2020, V4 | uso libero nel catalogo; EUPL v1.2 nella scheda JRC | mondo |
| `GLAD_Primary` | Università del Maryland, foresta tropicale umida primaria del 2001, meno le perdite 2001-2020 di Hansen e altri v1.13 | uso libero; le perdite CC BY 4.0 | tropici umidi; solo foresta **primaria** |
| `GFC_TC_2020` | Hansen e altri v1.13, copertura arborea del 2000 sopra il 10 %, meno le perdite 2001-2020 | CC BY 4.0 | mondo; alberi, anche piantagioni |
| `ESA_TC_2020` | ESA WorldCover 2020 v100, classi alberi (10) e mangrovie (95) | CC BY 4.0 | mondo; alberi, anche piantagioni |
| `Forest_FDaP` | Google per la Forest Data Partnership | CC BY 4.0 | mondo |
| `nBR_MapBiomas_col10_forest_Brazil_2020` | MapBiomas, collezione 10 | CC BY 4.0 (dal sito MapBiomas: la collezione 10 non ha una scheda sua nel catalogo) | Brasile |
| `nCI_Forest_bnetd_2020` | BNETD | CC BY 4.0 | Costa d'Avorio |

**Non lette, perché i diritti non sono chiari** (se il file le ha, l'esito le nomina in `non_lette` senza il valore):
`TMF_undist` (non è nel catalogo e il sito JRC è sospeso fino al 4 gennaio), `ForTy_forest_2020` (nella scheda l'attribuzione è
un segnaposto), le colonne `nBR_INPE_*` e `nBR_BFS_*`, `nCO_ideam_forest_2020` e `nCM_Treecover_2020` (nessuna licenza trovata).

Ogni altra colonna (colture, disturbi, indicatori, rischio, identificativi, e le altre mappe della foresta che Whisp porta e che qui
non abbiamo esaminato, come `IFL_2020` o `GFT_primary`) è nominata in `altre_colonne`, mai riportata: `accordo` non ne tiene conto.

## 4. Esito

Per ogni appezzamento, in `mappe`, il `valore` com'è scritto, la `quota` dell'appezzamento in percento e `dice`:

| `dice` | quando |
|---|---|
| `foresta` | oltre il 10 % dell'appezzamento (la soglia di Whisp); per un punto, qualunque valore sopra zero |
| `poca` | sopra zero, fino al 10 % |
| `nessuna` | zero |
| `non_dice` | `GLAD_Primary` fino al 10 % (l'assenza di foresta primaria non è assenza di foresta); una mappa nazionale a zero se il file non dice il paese (anche `not found` e `Unknown`, che Whisp scrive fuori dai confini) |
| `fuori_copertura` | una mappa nazionale a zero o senza valore in un altro paese |
| `senza_dato` | il valore è `null` o la colonna non c'è |
| `non_disponibile` | Whisp scrive che la mappa non si è potuta leggere |

`accordo`: `in_disaccordo` se almeno una mappa dice `foresta` e almeno una `poca` o `nessuna`; `concordi` se almeno due si
pronunciano, nessuna contraddice e nessuna delle cinque mappe mondiali è `senza_dato` o `non_disponibile`; `incompleto` se manca
una di quelle cinque (chi toglie una colonna dal file non ottiene «concordi»); `una_sola` o `nessuna` se si pronuncia una mappa o
nessuna. Le quote sono calcolate sull'`Area` scritta nel file, che non è confrontata con il poligono. «Concordi» non vuol dire «in regola»:
possono dire tutte foresta. Le mappe hanno definizioni diverse (foresta, alberi, foresta primaria): un disaccordo può venire da lì.
`accordi` conta gli appezzamenti per ogni voce.

    python -m originwitness.bilancio.whisp --file geolocalizzazione.geojson --whisp risultato.geojson

Uscita 0: esito JSON; 2: argomenti o file non validi (con il motivo). L'esito non si allega al fascicolo: si allega il file di Whisp come
documento esterno.

## 5. Che cosa non dice

Che il file venga davvero da Whisp, o che i valori siano quelli delle mappe: qui non si rifà il calcolo. Il conteggio rifacibile sulla
mappa del JRC lo fa `originwitness/bilancio/gfc.py`. Il formato viene dal codice e dall'esempio pubblicati: nessun risultato vero è
stato letto, e i file di prova hanno valori inventati.
