"""Il risultato di Whisp (Open Foris, FAO) letto fuori rete: quali mappe della foresta 2020 dicono cosa di ogni appezzamento.
Specifica, fonti e licenze: originwitness/bilancio/WHISP.md (originwitness-whisp/0.1).

    python -m originwitness.bilancio.whisp --file geolocalizzazione.geojson --whisp risultato.geojson
"""
import hashlib
import json
import re
import sys
from collections import Counter
from decimal import Decimal

from originwitness.base import cli

from . import geo, gfc

FORMATO = "originwitness-whisp/0.1"
VERSIONI = ("3.0.0a24", "3.0.0a25")
MAX_WHISP = 2 * gfc.MAX_FILE
META = "whisp_processing_metadata"
META_OBBLIGATORIE = {"whisp_version", "processing_timestamp_utc"}
META_FACOLTATIVE = {"unavailable_datasets", "risk_inputs_unavailable", "multipart_split"}
ISTANTE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2} [0-9]{2}:[0-9]{2}:[0-9]{2}\+0000")
NOME = re.compile(r"[A-Za-z0-9_]{1,100}")
LIBERO = "uso libero (catalogo Google Earth Engine, letto il 30/12/2026)"
CCBY = "CC BY 4.0 (catalogo Google Earth Engine, letto il 30/12/2026)"
# la collezione 10 che Whisp legge non ha una scheda sua nel catalogo: la licenza è quella che MapBiomas scrive sul suo sito
CCBY_MAPBIOMAS = "CC BY 4.0 (sito MapBiomas e scheda del catalogo Google Earth Engine della raccolta lulc/v1, letti il 30/12/2026)"
SENZA_PAESE = ("not found", "Unknown")   # ciò che Whisp scrive in ProducerCountry e in Country fuori dai confini amministrativi
# colonna: (licenza, citazione, codici del paese se è una mappa nazionale)
MAPPE = {
    "EUFO_2020": (LIBERO + "; EUPL v1.2 nella scheda JRC", gfc.CITAZIONE, None),
    # Whisp toglie dalla foresta primaria del 2001 le perdite 2001-2020 di Hansen e altri (CC BY 4.0): si citano tutti e due
    "GLAD_Primary": (LIBERO + "; perdite 2001-2020 tolte con Hansen e altri v1.13, " + CCBY,
                     "Turubanova et al. (2018), Environmental Research Letters, doi:10.1088/1748-9326/aacd1c; "
                     "Hansen et al. (2013), High-Resolution Global Maps of 21st-Century Forest Cover Change, Science 342 (dati v1.13)", None),
    "GFC_TC_2020": (CCBY, "Hansen et al. (2013), High-Resolution Global Maps of 21st-Century Forest Cover Change, Science 342 (dati v1.13)", None),
    "ESA_TC_2020": (CCBY, "Zanaga et al. (2021), ESA WorldCover 10 m 2020 v100, doi:10.5281/zenodo.5571936", None),
    "Forest_FDaP": (CCBY, "This dataset is produced by Google for the Forest Data Partnership. Contains modified Copernicus Sentinel data", None),
    "nBR_MapBiomas_col10_forest_Brazil_2020": (CCBY_MAPBIOMAS, "MapBiomas, Collection 10; Souza et al. (2020), Remote Sensing 12(17), doi:10.3390/rs12172735", {"BR", "BRA"}),
    "nCI_Forest_bnetd_2020": (CCBY, "BNETD Land Cover Map 2020", {"CI", "CIV"}),
}
SENZA_DIRITTI = re.compile(r"TMF_undist|ForTy_forest_2020|nBR_INPE_\w+|nBR_BFS_\w+|nCO_ideam_forest_2020|nCM_Treecover_2020")
MOTIVO_DIRITTI = "diritti non chiari alla lettura del 30/12/2026 (WHISP.md, 3): valore non riportato"
SOGLIA = 10                              # percento dell'appezzamento: la soglia predefinita di Whisp per la copertura arborea
AVVERTENZA = ("Il file di Whisp non è firmato: vale quanto chi l'ha scaricato e conservato. Ogni mappa ha la sua definizione di "
              "foresta; nessuna di queste voci è un giudizio di conformità al regolamento (UE) 2023/1115.")


class WhispNonValido(ValueError):
    pass


def _punto(p, dove):
    if not (isinstance(p, list) and len(p) >= 2 and all(isinstance(x, geo.Numero) for x in p[:2])):
        raise WhispNonValido(f"{dove}: posizione non valida")
    return geo._arrotondato(p[0]), geo._arrotondato(p[1])


def _elementari(g, dove):
    """[(forma, nome)] dei punti e dei poligoni di una geometria; la forma non dipende dall'inizio né dal verso dell'anello."""
    t = g.get("type") if isinstance(g, dict) else None
    c = g.get("geometries" if t == "GeometryCollection" else "coordinates") if t else None
    if not isinstance(c, list) or not c:
        raise WhispNonValido(f"{dove}: geometria assente o vuota")
    if t == "GeometryCollection":
        return [x for i, y in enumerate(c) for x in _elementari(y, f"{dove}.geometries[{i}]")]
    if t in ("MultiPoint", "MultiPolygon"):
        return [x for i, y in enumerate(c) for x in _elementari({"type": t[5:], "coordinates": y}, f"{dove}[{i}]")]
    if t == "Point":
        return [(_punto(c, dove), dove)]
    if t != "Polygon" or not all(isinstance(a, list) and len(a) > 3 for a in c):
        raise WhispNonValido(f"{dove}: punti o poligoni")
    anelli = [[_punto(p, dove) for p in a] for a in c]
    # un vertice ripetuto di seguito non cambia la forma: a 6 decimali due vertici vicini possono coincidere
    return [(frozenset(frozenset(Counter(frozenset(x) for x in zip(a, a[1:]) if x[0] != x[1]).items()) for a in anelli), dove)]


def _numero(v, dove):
    if not isinstance(v, geo.Numero):
        raise WhispNonValido(f"{dove}: un numero")
    n = v.esatto(dove)
    if n < 0:
        raise WhispNonValido(f"{dove}: negativo")
    return n


def _metadati(p, dove):
    m = p.get(META)
    if not isinstance(m, dict) or not META_OBBLIGATORIE <= set(m) <= META_OBBLIGATORIE | META_FACOLTATIVE:
        raise WhispNonValido(f"{dove}.{META}: un oggetto con {sorted(META_OBBLIGATORIE)} e al più {sorted(META_FACOLTATIVE)}")
    if m["whisp_version"] not in VERSIONI:
        raise WhispNonValido(f"{dove}.{META}: versione di Whisp non letta da questo modulo (lette: {', '.join(VERSIONI)})")
    if not (isinstance(m["processing_timestamp_utc"], str) and ISTANTE.fullmatch(m["processing_timestamp_utc"])):
        raise WhispNonValido(f"{dove}.{META}: processing_timestamp_utc AAAA-MM-GG hh:mm:ss+0000")
    via = m.get("unavailable_datasets", [])
    if not (isinstance(via, list) and all(isinstance(x, str) and NOME.fullmatch(x) for x in via)):
        raise WhispNonValido(f"{dove}.{META}: unavailable_datasets è un elenco di nomi")
    return m["whisp_version"], m["processing_timestamp_utc"], tuple(sorted(set(via)))


def _mappa(nome, p, area, percento, punto, via, dove):
    """{valore, quota, dice} di una mappa su un appezzamento; None se è nazionale, di un altro paese, e il file non la ha."""
    paesi = MAPPE[nome][2]
    paese = next((p[k] for k in ("ProducerCountry", "Country") if isinstance(p.get(k), str) and p[k] and p[k] not in SENZA_PAESE), None)
    altrove = paesi is not None and paese is not None and paese not in paesi
    v = p.get(nome)
    n = None if v is None else _numero(v, f"{dove}.{nome}")
    if nome in via:
        if n:
            raise WhispNonValido(f"{dove}.{nome}: detta non disponibile, ma ha un valore")
        return {"valore": None, "quota": None, "dice": "non_disponibile"}
    if altrove and not n:
        return {"valore": v and v.testo, "quota": None, "dice": "fuori_copertura"} if nome in p else None
    if n is None:
        return {"valore": None, "quota": None, "dice": "senza_dato"}
    if punto:
        quota = None
        dice = "foresta" if n else "nessuna"
    else:
        if n > (110 if percento else area * Decimal("1.1") + Decimal("0.01")):
            raise WhispNonValido(f"{dove}.{nome}: più grande dell'appezzamento")
        esatta = n if percento else 100 * n / area if area else None
        if esatta is None:
            raise WhispNonValido(f"{dove}.Area: zero per un poligono: la quota non si calcola")
        quota = f"{esatta:.1f}"
        dice = "foresta" if esatta > SOGLIA else "poca" if n else "nessuna"
    if dice != "foresta" and nome == "GLAD_Primary" or dice == "nessuna" and paesi and not paese:
        dice = "non_dice"
    return {"valore": v.testo, "quota": quota, "dice": dice}


def leggi(testo_geo, testo_whisp):
    """L'esito (dict) dai byte dei due file; altrimenti WhispNonValido con il motivo."""
    e = geo.controlla(testo_geo)
    if e["esito"] == "rifiutato":
        raise WhispNonValido(f"geolocalizzazione rifiutata: {e['motivo']}")
    try:
        return _leggi(testo_geo, testo_whisp, e)
    except geo.Rifiuto as x:
        raise WhispNonValido(f"file di Whisp: {x}") from None


def _leggi(testo_geo, testo_whisp, e):
    w = geo.leggi(testo_whisp)
    if isinstance(w, dict) and "data" in w and "code" in w:
        raise WhispNonValido("file di Whisp: è la risposta dell'API con la sua busta: serve il GeoJSON del risultato")
    fs = w.get("features") if isinstance(w, dict) and w.get("type") == "FeatureCollection" else None
    if not isinstance(fs, list) or not fs:
        raise WhispNonValido("file di Whisp: una FeatureCollection GeoJSON con almeno un appezzamento")
    nostri = {}
    for i, f in enumerate(geo.leggi(testo_geo)["features"]):
        for forma, nome in _elementari(f["geometry"], f"$.features[{i}].geometry"):
            nostri.setdefault(forma, []).append(nome)
    letti, colonne, metadati = [], set(), set()
    for i, f in enumerate(fs):
        dove = f"file di Whisp: $.features[{i}]"
        if not isinstance(f, dict) or f.get("type") != "Feature" or not isinstance(f.get("properties"), dict):
            raise WhispNonValido(f"{dove}: un Feature con properties")
        p = f["properties"]
        meta = _metadati(p, dove)
        metadati.add(meta)
        colonne |= set(p)
        if p.get("Unit") not in ("ha", "percent"):
            raise WhispNonValido(f"{dove}.Unit: ha o percent")
        pezzi = _elementari(f.get("geometry"), dove)
        geometrie = []
        for forma, _ in pezzi:
            if not nostri.get(forma):
                raise WhispNonValido(f"{dove}: appezzamento che non è nel file di geolocalizzazione")
            geometrie.append(nostri[forma].pop(0))
        punti = {isinstance(forma, tuple) for forma, _ in pezzi}
        if len(punti) > 1:
            raise WhispNonValido(f"{dove}: punti e poligoni insieme: la quota non si calcola")
        area, via = _numero(p.get("Area"), f"{dove}.Area"), meta[2]
        mappe = {n: _mappa(n, p, area, p["Unit"] == "percent", punti == {True}, via, dove) for n in MAPPE}
        mappe = {n: m for n, m in mappe.items() if m}
        voci = [m["dice"] for m in mappe.values() if m["dice"] in ("foresta", "poca", "nessuna")]
        accordo = "in_disaccordo" if 0 < voci.count("foresta") < len(voci) else \
            ("nessuna", "una_sola")[len(voci)] if len(voci) < 2 else "concordi"
        # una mappa mondiale che manca dal file non può essere d'accordo: togliere una colonna non dà «concordi»
        if accordo == "concordi" and any(m["dice"] in ("senza_dato", "non_disponibile") for n, m in mappe.items() if MAPPE[n][2] is None):
            accordo = "incompleto"
        letti.append({"geometrie": geometrie, "area": p["Area"].testo, "unita": p["Unit"], "mappe": mappe, "accordo": accordo})
    if len(metadati) > 1:
        raise WhispNonValido(f"file di Whisp: {META} diverso da un appezzamento all'altro")
    mancano = [n for nomi in nostri.values() for n in nomi]
    if mancano:
        raise WhispNonValido(f"file di Whisp: manca {sorted(mancano)[0]} (in tutto {len(mancano)})")
    [(versione, quando, via)] = metadati
    usate = sorted({n for a in letti for n in a["mappe"]})
    return {
        "formato": FORMATO, "geolocalizzazione": gfc.trovato(e),
        "whisp": {"sha256": hashlib.sha256(testo_whisp).hexdigest(), "versione": versione, "elaborato_il": quando, "non_disponibili": list(via)},
        "appezzamenti": letti, "accordi": dict(sorted(Counter(a["accordo"] for a in letti).items())),
        "mappe": {n: {"licenza": MAPPE[n][0], "citazione": MAPPE[n][1]} for n in usate},
        "non_lette": {n: MOTIVO_DIRITTI for n in sorted(colonne) if SENZA_DIRITTI.fullmatch(n)},
        "altre_colonne": sorted(n[:100] for n in colonne - set(MAPPE) if not SENZA_DIRITTI.fullmatch(n)), "avvertenza": AVVERTENZA}


def esegui(argv, out=sys.stdout, err=sys.stderr):
    p = cli.Parser(prog="python -m originwitness.bilancio.whisp")
    p.add_argument("--file", required=True, help="la geolocalizzazione EUDR, GeoJSON")
    p.add_argument("--whisp", required=True, help="il risultato di Whisp, GeoJSON")
    try:
        a = p.parse_args(argv)
    except SystemExit as e:
        return 2 if e.code else 0
    try:
        r = leggi(cli.leggi("--file", a.file, gfc.MAX_FILE), cli.leggi("--whisp", a.whisp, MAX_WHISP))
    except ValueError as e:                  # WhispNonValido e ArgomentoNonValido sono ValueError
        print(f"errore: {cli.motivo(e)}", file=err)
        return 2
    print(json.dumps(r, sort_keys=True), file=out)
    return 0


if __name__ == "__main__":
    sys.exit(esegui(sys.argv[1:]))
