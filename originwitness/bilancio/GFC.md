# Copertura forestale 2020 per appezzamento — JRC GFC2020 V4 (`originwitness-gfc2020/0.2`)

**Che cosa risponde.** Per ogni appezzamento di un file di geolocalizzazione EUDR: quanti pixel da 10 m cadono dentro
e quanti erano foresta nel 2020 secondo la mappa del Centro comune di ricerca. È un conteggio rifacibile, non un
giudizio di conformità: per il reg. (UE) 2023/1115 la mappa è una fonte d'informazione non obbligatoria, non esclusiva
e non vincolante.

## 1. Fonte (letta il 2/12/2026)

| voce | valore |
|---|---|
| dataset | «Global map of forest cover 2020 - version 4», scheda https://data.jrc.ec.europa.eu/dataset/cf7c49ea-8f00-4c5a-bd40-6f25dc341580, emessa il 30/09/2026 (V3 e precedenti deprecate) |
| citazione | European Commission, Joint Research Centre, doi:10.2905/JRC.3KATEH8 (nell'esito di ogni lettura) |
| licenza | EUPL v1.2 nella scheda JRC. Il catalogo Google Earth Engine scrive invece «without permission, license or royalty payment»: vale la scheda della fonte |
| file | `…/GFC2020/LATEST/single-cog/JRC_GFC2020_V4_COG.tif`, 40 491 726 377 byte, ultima modifica 14/09/2026 |
| forma (misurata) | BigTIFF tassellato 1024×1024, DEFLATE, 8 bit, una banda, 4 320 000 × 1 680 000 pixel di 1/12000°, origine (-180°, 80°), WGS 84 |
| valori | solo 0 e 1 nelle tessere lette; **1 = foresta** verificato con controlli: Jaú, Tapajós (BR) e Foresta Nera (DE) 576/576; Sahara e pianura padana 0/576 |

Nessun dato JRC entra nel repository: si legge a pezzi e si tengono conteggi e impronte.

## 2. Lettura

- Il file GeoJSON passa prima da `originwitness/bilancio/geo.py`: se è rifiutato, nessuna lettura; se è «non conforme»
  (per esempio un punto con `Area` oltre 4 ettari, che vuole il poligono) si legge lo stesso e l'esito lo dice in
  `geolocalizzazione`, con gli avvisi di `geo`.
- Solo `https://jeodpp.jrc.ec.europa.eu/…`; richieste a intervallo di byte (l'intestazione, due voci dell'indice e i
  byte di ogni tessera usata); ogni risposta deve avere lo stesso **ETag**, altrimenti rifiuto (il file è cambiato
  durante la lettura), e un `Content-Range` che comincia dal byte chiesto. Il formato del file è controllato (BigTIFF, tag attesi, DEFLATE senza predittore, 8 bit): un
  file diverso è un rifiuto, mai un risultato.
- Poligoni: si contano i pixel il cui **centro** è dentro (pari/dispari sugli anelli): `pixel`, `pixel_foresta`.
  A parte, i pixel **di bordo**: quelli che il perimetro attraversa (campionato ogni mezzo pixel) e che hanno il
  centro fuori: `pixel_bordo`, `pixel_bordo_foresta`. Senza, un appezzamento più stretto di un pixel, o disegnato
  tra una fila di centri e l'altra, contava zero pixel e quindi zero foresta anche in piena foresta (misurato il
  2/12/2026 su una striscia di 0,4 × 20 pixel). Chi legge l'esito guarda tutti e due i conteggi.
- Punti: il pixel che li contiene, uno solo, anche se il punto sta per un appezzamento fino a 4 ettari (alcune
  centinaia di pixel): per un punto l'esito dice del pixel, non dell'appezzamento. Fuori dalla mappa (oltre 80° N o 60° S) è un
  rifiuto.
- Limiti: al più 64 tessere e 5 000 000 pixel (circa 43 000 ettari all'equatore) per file, bordo compreso; al più 200 000 000
  prove pixel × vertice e 5 000 000 mezzi pixel di perimetro, sommati sul file; oltre, rifiuto con il motivo.
- Se il file dichiara un valore «senza dato» (tag GDAL_NODATA) l'esito lo porta in `fonte.senza_dato`: con `0` non si
  distingue «non foresta» da «senza dato»; con `1` è un rifiuto. Che cosa dichiari il file del JRC non è misurato: il
  29/12/2026 il server non rispondeva.
- Un valore di pixel diverso da 0 e 1, una tessera DEFLATE non valida o di lunghezza sbagliata: rifiuto.

## 3. Esito

`{formato, geolocalizzazione: {esito, serve_poligono, paese_non_controllato, avvisi_*}, fonte: {url, etag, citazione,
senza_dato}, appezzamenti: [{tipo, pixel, pixel_foresta, pixel_bordo,
pixel_bordo_foresta}], pixel, pixel_foresta, pixel_bordo, pixel_bordo_foresta, tessere: {"riga,colonna": sha256 dei
byte compressi}}` (per un punto: solo `tipo`, `pixel`, `pixel_foresta`). Con l'ETag e le impronte delle tessere chiunque rifà il
conteggio sullo stesso file; se il JRC pubblica una revisione, l'ETag cambia e la differenza si vede.

    python -m originwitness.bilancio.gfc --file geolocalizzazione.geojson

Uscita 0: esito JSON; 2: file, rete o formato non validi (con il motivo).
