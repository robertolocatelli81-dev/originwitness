"""Dichiarazione di dovuta diligenza EUDR (DDS) V4: dal JSON chiuso di questo lavoro al corpo SubmitDdsRequest.

Produce solo il corpo XML (senza busta SOAP né credenziali): l'invio al sistema d'informazione EUDR lo fa l'operatore,
con le sue credenziali (art. 4 Reg. (UE) 2023/1115; guida «Acquiring Credentials»: l'utente di riferimento non può
essere anonimo o fittizio). Fonti, lette il 29/11/2026: XSD pubblici della DDS V4 (?wsdl, 3 WSDL + 7 XSD, impronte in
norme/stato.json); «Validation Rules» e «GeoJSON File Description» della documentazione EUDR per gli operatori.

Ingresso chiuso per costruzione (versione 0.1): chiavi non previste, tipi sbagliati, chiavi doppie, NaN fermano con
un motivo. Le regole che dipendono dallo stato del sistema (DDS citate esistenti, diritti del profilo, EORI valido nel
registro, scadenze per modificare) NON si controllano qui: il rapporto le elenca come «da verificare nel sistema».

Il codice HS di ogni merce deve stare in una voce dell'allegato I per la sua materia prima (originwitness/base/
allegato1_eudr.json, rigenerato da norme/aggiorna_allegato1.py dal testo consolidato del 18/09/2026, che integra il
regolamento delegato (UE) 2026/2102): un codice fuori dall'allegato, più generico della voce, o in una voce che si
applica da una data futura (30/12/2027) rende la dichiarazione non conforme. Un codice di 6 cifre vale la voce di 8
cifre che lo ripete con «00» in coda: nella nomenclatura combinata «00» alla settima e ottava cifra dice che la
sottovoce del sistema armonizzato non è suddivisa (reg. (CEE) n. 2658/87, art. 3, par. 1, lettera b). Le voci «ex»
comprendono solo la parte descritta dall'allegato: il rapporto le segnala, la valutazione resta dell'operatore.

Il base64 di geometryGeojson è prodotto qui e ridecodificato in modo rigoroso: il validatore XSD di libxml2 accetta
come base64Binary anche testi che non lo sono (misurato con lxml 6.1.1: «@@@@», «BASE64_ENCODED_GEOJSON»).
"""
import base64
import binascii
import hashlib
import json
import os
import re
import tempfile
import xml.etree.ElementTree as ET
from datetime import date, datetime, timezone

from originwitness.base._nucleo.jsonio import JsonRefused, json_loads_strict

from originwitness.base import identificativi

from . import geo

NS_DDS = "http://ec.europa.eu/tracesnt/certificate/eudr/due-diligence-statement/v4"
NS_COM = "http://ec.europa.eu/tracesnt/certificate/eudr/common/v4"
VERSIONE = "0.1"
MATERIE = {"bovini", "cacao", "caffe", "palma", "gomma", "soia", "legno"}          # Allegato I, Reg. 2023/1115
UE = {"AT", "BE", "BG", "CY", "CZ", "DE", "DK", "EE", "ES", "FI", "FR", "GR", "HR", "HU", "IE", "IT", "LT", "LU",
      "LV", "MT", "NL", "PL", "PT", "RO", "SE", "SI", "SK", "XI"}                  # EuropeanCountryType dell'XSD V4
MAX_MERCI, MAX_PRODUTTORI_MERCE, MAX_PRODUTTORI_DDS = 200, 1000, 10_000
EORI = ("codice dello Stato membro che l'ha assegnato (o XI) e fino a 15 caratteri (reg. di esecuzione (UE) 2015/2447, "
        "allegato 12-01)")
APPLICAZIONE = "2026-12-30"               # reg. (UE) 2023/1115, art. 38, par. 2 (testo consolidato del 18/09/2026)
MAX_GEO_BYTE = 25 * 1024 * 1024                                                     # «Geolocation data size»: 25 MB
DECIMALE = re.compile(r"[0-9]{1,10}(\.[0-9]{1,6})?")                               # DecimalSixteenTotalSixPrecType

PERCENTUALE = re.compile(r"[0-9]{1,3}(\.[0-9]{1,3})?")                            # DecimalThreePrecType, 0-100

CHIAVI = {
    "radice": ({"versione", "ruolo_operatore", "attivita", "operatore_ue", "merci", "geolocalizzazione_riservata"},
               {"riferimento_interno", "paese_attivita", "paese_frontiera", "commento", "eori", "dds_citate",
                "operatore_rappresentato"}),
    "merce": ({"materia_prima", "descrizione", "codice_hs"},
              {"massa_netta_kg", "percentuale_stima", "unita_supplementare", "qualificatore_unita", "specie",
               "produttori"}),
    "produttore": ({"paese", "geojson"}, {"nome"}),
    "specie": ({"nome_scientifico", "nome_comune"}, set()),
    "citata": ({"numero_riferimento"}, set()),          # V4: groupedDeclaration = solo ReferenceNumberType
    "rappresentato": ({"nome", "indirizzo", "identificativi"}, set()),
    "indirizzo_operatore": ({"paese", "via", "cap", "citta"}, set()),
    "identificativo": ({"tipo", "valore"}, set()),
}
AVVERTENZA = ("«pronta» = il corpo XML passa i controlli di questo programma. Non è una dichiarazione presentata, non "
              "dice che il sistema EUDR la accetterà né che l'impresa rispetta il regolamento (UE) 2023/1115: la dovuta "
              "diligenza (artt. 8-11) e la presentazione restano dell'operatore.")
IDENTIFICATIVI = ("eori", "vat", "gln", "tin", "cbr", "cin", "duns", "comp_num", "comp_reg", "oni")   # IdentifierTypeType


class Rifiuto(Exception):
    pass


_ALLEGATO = _ALLEGATO_DAL = None


def _allegato():
    """Le voci dell'allegato I e, in _ALLEGATO_DAL, il giorno del testo consolidato da cui sono lette."""
    global _ALLEGATO, _ALLEGATO_DAL
    if _ALLEGATO is None:
        with open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "base",
                               "allegato1_eudr.json"), encoding="utf-8") as fh:
            o = json.load(fh)
        _ALLEGATO, _ALLEGATO_DAL = o["voci"], o["eli"].rsplit("/", 1)[1]
    return _ALLEGATO


def voce_allegato_I(materia, codice, giorno):
    """(voce, None) con la voce più specifica dell'allegato I che comprende il codice, oppure (None, motivo)."""
    proprie = [v for v in _allegato() if v["materia"] == materia]
    dentro = sorted((v for v in proprie if codice.startswith(v["codice"]) or _stessa_sottovoce(codice, v["codice"])),
                    key=lambda v: len(v["codice"]))
    if not dentro:
        sotto = [v["codice"] for v in proprie if v["codice"].startswith(codice)]
        if sotto:
            return None, f"codice {codice} più generico delle voci {sotto} dell'allegato I: indicare la voce"
        return None, f"codice {codice} non è tra i prodotti interessati per {materia} (allegato I)"
    v = dentro[-1]
    if v["dal"] and giorno < v["dal"]:
        return None, f"la voce {v['codice']} dell'allegato I si applica dal {v['dal']}"
    return v, None


def _stessa_sottovoce(codice, voce):
    """Codice di 6 cifre e voce di 8 che lo ripete con «00»: stessi prodotti (reg. (CEE) n. 2658/87, art. 3(1)(b))."""
    return len(codice) == 6 and voce == codice + "00"


def _giorno(giorno):
    """«AAAA-MM-GG» di un giorno che esiste, o la data di oggi (UTC) se None. Non prima del giorno da cui vale l'allegato
    I che questo programma porta con sé (la data del testo consolidato): per un giorno precedente l'allegato era un
    altro, e qui non c'è."""
    if giorno is None:
        giorno = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    try:
        if not (isinstance(giorno, str) and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", giorno)):
            raise ValueError
        date(int(giorno[:4]), int(giorno[5:7]), int(giorno[8:]))
    except ValueError:
        raise ValueError("giorno: «AAAA-MM-GG», un giorno del calendario") from None
    _allegato()
    if giorno < _ALLEGATO_DAL:
        raise ValueError(f"giorno: l'allegato I letto qui è quello in vigore dal {_ALLEGATO_DAL} (testo consolidato): per un giorno "
                         "precedente questo programma non sa rispondere")
    return giorno


def _avvisi(giorno):
    """Ciò che chi legge il rapporto deve sapere sul giorno, senza che cambi l'esito."""
    if giorno < APPLICAZIONE:
        return [f"giorno {giorno}: gli articoli da 3 a 13 del regolamento (UE) 2023/1115 si applicano dal {APPLICAZIONE} "
                "(art. 38, par. 2), e dal 2027-06-30 per le persone fisiche e le micro o piccole imprese stabilite come tali "
                "entro il 31/12/2024, salvo i prodotti del legno del regolamento (UE) n. 995/2010 (art. 38, par. 3): prima "
                "di quel giorno una dichiarazione non è un obbligo"]
    return []


def _chiuso(o, tipo, dove):
    if not isinstance(o, dict):
        raise Rifiuto(f"{dove}: atteso un oggetto")
    obbl, facolt = CHIAVI[tipo]
    manca, extra = obbl - set(o), set(o) - obbl - facolt
    if manca:
        raise Rifiuto(f"{dove}: mancano {sorted(manca)}")
    if extra:
        raise Rifiuto(f"{dove}: chiavi non previste {sorted(extra)} (formato {VERSIONE})")


def _testo(v, dove, massimo, vuoto=False):
    if not isinstance(v, str) or (not vuoto and not v.strip()) or len(v) > massimo:
        raise Rifiuto(f"{dove}: testo di al più {massimo} caratteri{'' if vuoto else ', non vuoto'}")
    if any(ord(c) < 32 and c not in "\t\n\r" for c in v) or any(0xD800 <= ord(c) <= 0xDFFF or ord(c) in (0xFFFE, 0xFFFF)
                                                               for c in v):
        raise Rifiuto(f"{dove}: caratteri di controllo, surrogati, U+FFFE o U+FFFF non ammessi in XML 1.0 (§2.2)")
    if "\r" in v:      # chi legge l'XML lo cambia in «a capo» (XML 1.0 §2.11): il valore dichiarato non arriverebbe uguale
        raise Rifiuto(f"{dove}: ritorno carrello (U+000D) non ammesso: usare il solo «a capo» (U+000A)")
    return v


def _quantita(v, dove):
    if not isinstance(v, str) or not DECIMALE.fullmatch(v) or float(v) <= 0:
        raise Rifiuto(f"{dove}: quantità positiva scritta come testo decimale (fino a 10 cifre intere e 6 decimali)")
    return v


def _percentuale(m, dove, attivita, rap, fonte):
    """La stima o deviazione percentuale della massa netta. Reg. (UE) 2023/1115, allegati II e III, punto 2: fuori da
    import ed export la quantità è «espressa in massa netta specificando una stima o deviazione percentuale o, se
    applicabile, volume netto o numero di unità» (testo consolidato del 18/09/2026)."""
    v = m.get("percentuale_stima")
    if "percentuale_stima" in m and not (isinstance(v, str) and PERCENTUALE.fullmatch(v) and float(v) <= 100):
        raise Rifiuto(f"{dove}.percentuale_stima: testo decimale da 0 a 100, al più 3 decimali")
    if v is not None and "massa_netta_kg" not in m:
        # la norma nomina la percentuale accanto alla massa netta («expressed in net mass specifying a percentage estimate
        # or deviation or, where applicable, volume or number of items») e non dice se vale anche per volume e unità;
        # l'XSD la ammette da sola. Non è un rifiuto: chi legge il rapporto lo deve sapere
        rap["avvisi"].append(f"{dove}: percentuale di stima senza massa netta: la norma la nomina accanto alla massa netta "
                             f"({fonte}) e non dice se vale per il volume o il numero di unità")
    if attivita == "DOMESTIC":
        if "massa_netta_kg" in m and v is None and "unita_supplementare" not in m:
            rap["motivi"].append(f"{dove}: DOMESTIC, la massa netta vuole una stima o deviazione percentuale, oppure volume o "
                                 f"numero di unità ({fonte})")
    elif v is not None:
        rap["da_verificare_nel_sistema"].append(f"{dove}: percentuale di stima con {attivita}: la norma la chiede solo negli "
                                                "altri casi, la documentazione del sistema non dice se la accetta")


def _rappresentato(d, ruolo, rap, fonte, riquadro=""):
    """L'operatore per cui firma un rappresentante autorizzato (art. 6). XSD V4 di DDS e SD, elemento
    representedOperator: «Required when operatorRole is REPRESENTATIVE_…»; «Validation Rules», «Operator filled by an
    authorized representative»: nome, indirizzo e almeno un identificativo. Lo schema lo dichiara facoltativo: senza,
    il corpo è valido sull'XSD e il sistema lo rifiuta. → True se il ruolo è quello del rappresentante."""
    rappresentante = d["ruolo_operatore"] == ruolo
    if rappresentante and "eori" in d:
        raise Rifiuto(f"$.eori: con {ruolo} l'EORI è quello dell'operatore rappresentato e va tra i suoi "
                      "identificativi (tipo «eori»)")
    if rappresentante:
        if "operatore_rappresentato" not in d:
            rap["motivi"].append(f"{ruolo}: serve l'operatore rappresentato{riquadro}")
    elif "operatore_rappresentato" in d:
        raise Rifiuto(f"$.operatore_rappresentato: solo con il ruolo {ruolo}")
    if "operatore_rappresentato" in d:
        o = d["operatore_rappresentato"]
        _chiuso(o, "rappresentato", "$.operatore_rappresentato")
        _testo(o["nome"], "$.operatore_rappresentato.nome", 200)
        _chiuso(o["indirizzo"], "indirizzo_operatore", "$.operatore_rappresentato.indirizzo")
        pa = o["indirizzo"]["paese"]
        if not (isinstance(pa, str) and re.fullmatch(r"[A-Z]{2}", pa) and pa in geo.PAESI_ISO):
            raise Rifiuto("$.operatore_rappresentato.indirizzo.paese: codice ISO 3166-1 alfa-2 assegnato, maiuscolo")
        for k, n in (("via", 300), ("cap", 80), ("citta", 200)):
            _testo(o["indirizzo"][k], f"$.operatore_rappresentato.indirizzo.{k}", n)
        ids = o["identificativi"]
        if not isinstance(ids, list) or not 1 <= len(ids) <= 12:
            raise Rifiuto("$.operatore_rappresentato.identificativi: elenco da 1 a 12 elementi")
        for j, x in enumerate(ids):
            w = f"$.operatore_rappresentato.identificativi[{j}]"
            _chiuso(x, "identificativo", w)
            if x["tipo"] not in IDENTIFICATIVI:
                raise Rifiuto(f"{w}.tipo: uno di {list(IDENTIFICATIVI)} (IdentifierTypeType)")
            _testo(x["valore"], f"{w}.valore", 80)
            if x["tipo"] == "eori" and not identificativi.eori_valido(x["valore"]):
                raise Rifiuto(f"{w}.valore: EORI, {EORI}")
        if d["attivita"] in ("IMPORT", "EXPORT") and not any(x["tipo"] == "eori" for x in ids):
            rap["motivi"].append("IMPORT/EXPORT: tra gli identificativi dell'operatore rappresentato serve un EORI "
                                 f"({fonte}; «Activity type and identifier»)")
    return rappresentante


def _xml_rappresentato(st, q, c, d):
    """representedOperator, subito dopo activityType (ordine dell'XSD V4, lo stesso per DDS e SD)."""
    if "operatore_rappresentato" in d:
        o = d["operatore_rappresentato"]
        ro = ET.SubElement(st, q("representedOperator"))
        for x in o["identificativi"]:
            n = ET.SubElement(ro, c("operatorReferenceNumber"))
            ET.SubElement(n, c("identifierType")).text = x["tipo"]
            ET.SubElement(n, c("identifierValue")).text = x["valore"]
        a = ET.SubElement(ro, c("operatorAddress"))
        for k, n in (("paese", "country"), ("via", "street"), ("cap", "postalCode"), ("citta", "city")):
            ET.SubElement(a, c(n)).text = o["indirizzo"][k]
        ET.SubElement(ro, c("operatorName")).text = o["nome"]


def leggi(testo):
    try:
        return json_loads_strict(testo, max_depth=64)
    except JsonRefused as e:
        raise Rifiuto(f"non è JSON stretto: {e}") from None


def controlla_e_costruisci(testo, giorno=None):
    """JSON della dichiarazione → (xml_bytes | None, rapporto). Il rapporto ha 'esito' = 'pronta' | 'non conforme' |
    'rifiutata', i motivi, le regole da verificare nel sistema, la voce dell'allegato I di ogni merce e, per ogni
    produttore, l'esito della geolocalizzazione. giorno: «AAAA-MM-GG» per le date dell'allegato I (oggi, UTC)."""
    giorno = _giorno(giorno)
    rap = {"motivi": [], "avvisi": _avvisi(giorno), "geolocalizzazione": [], "allegato_I": [], "da_verificare_nel_sistema": [
        "diritti del profilo per il tipo di attività", "EORI presente e valido nel registro dell'operatore",
        "DDS citate esistenti, nello stato Available o Archived, non citate da sé stesse",
        "scadenze per modificare o ritirare"]}
    try:
        d = leggi(testo)
        _chiuso(d, "radice", "$")
        if d["versione"] != VERSIONE:
            raise Rifiuto(f"$.versione: questo strumento legge la versione {VERSIONE}")
        if d["ruolo_operatore"] not in ("OPERATOR", "REPRESENTATIVE_OPERATOR"):
            raise Rifiuto("$.ruolo_operatore: OPERATOR o REPRESENTATIVE_OPERATOR")
        if d["attivita"] not in ("DOMESTIC", "IMPORT", "EXPORT"):
            raise Rifiuto("$.attivita: DOMESTIC, IMPORT o EXPORT")
        for k in ("operatore_ue", "geolocalizzazione_riservata"):
            if not isinstance(d[k], bool):
                raise Rifiuto(f"$.{k}: vero o falso")
        if not d["operatore_ue"] and d["attivita"] != "IMPORT":
            rap["motivi"].append("operatore non dell'UE: l'unica attività ammessa è IMPORT («Mandatory activity type»)")
        if "eori" in d and not identificativi.eori_valido(d["eori"]):
            raise Rifiuto(f"$.eori: {EORI}")
        rappresentante = _rappresentato(d, "REPRESENTATIVE_OPERATOR", rap, "allegato II, punto 1")
        if d["attivita"] in ("IMPORT", "EXPORT") and "eori" not in d and not rappresentante:
            rap["motivi"].append("IMPORT/EXPORT: serve un EORI (allegato II, punto 1) "
                                 "(«Activity type and identifier»)")
        for k in ("paese_attivita", "paese_frontiera"):
            if k in d and (not isinstance(d[k], str) or d[k] not in UE):
                raise Rifiuto(f"$.{k}: codice di un paese dell'UE (EuropeanCountryType)")
        if "riferimento_interno" in d:
            _testo(d["riferimento_interno"], "$.riferimento_interno", 50, vuoto=True)
        if "commento" in d:
            _testo(d["commento"], "$.commento", 2000)
        citate = d.get("dds_citate", [])
        if not isinstance(citate, list) or len(citate) > 2000:
            raise Rifiuto("$.dds_citate: elenco di al più 2000 dichiarazioni")
        for i, c in enumerate(citate):
            _chiuso(c, "citata", f"$.dds_citate[{i}]")
            _testo(c["numero_riferimento"], f"$.dds_citate[{i}].numero_riferimento", 14)    # ReferenceNumberType
        merci = d["merci"]
        if not isinstance(merci, list) or not 1 <= len(merci) <= MAX_MERCI:
            raise Rifiuto(f"$.merci: da 1 a {MAX_MERCI} merci («Maximum of commodities»)")
        tot_prod, geo_byte, coppie = 0, 0, [0]         # coppie di lati: un conto solo per tutta la dichiarazione
        for i, m in enumerate(merci):
            w = f"$.merci[{i}]"
            _chiuso(m, "merce", w)
            if not isinstance(m["materia_prima"], str) or m["materia_prima"] not in MATERIE:
                raise Rifiuto(f"{w}.materia_prima: una di {sorted(MATERIE)}")
            _testo(m["descrizione"], f"{w}.descrizione", 150)
            if not (isinstance(m["codice_hs"], str) and re.fullmatch(r"[0-9]{2,10}", m["codice_hs"])):
                raise Rifiuto(f"{w}.codice_hs: da 2 a 10 cifre (HSHeadingType)")
            voce, motivo = voce_allegato_I(m["materia_prima"], m["codice_hs"], giorno)
            if motivo:
                rap["motivi"].append(f"{w}: {motivo}")
            else:
                rap["allegato_I"].append({"dove": w, "voce": voce["codice"], "ex": voce["ex"]})
            for k in ("massa_netta_kg", "unita_supplementare"):
                if k in m:
                    _quantita(m[k], f"{w}.{k}")
            _percentuale(m, w, d["attivita"], rap, "allegato II, punto 2")
            if "massa_netta_kg" not in m and "unita_supplementare" not in m:
                rap["motivi"].append(f"{w}: serve almeno una quantità («Quantities of a commodity»)")
            if d["attivita"] in ("IMPORT", "EXPORT") and "massa_netta_kg" not in m:
                rap["motivi"].append(f"{w}: IMPORT/EXPORT, la massa netta è obbligatoria")
            if ("unita_supplementare" in m) != ("qualificatore_unita" in m):
                rap["motivi"].append(f"{w}: unità supplementare e suo tipo vanno insieme («Supplementary unit type»)")
            if "qualificatore_unita" in m:
                v = m["qualificatore_unita"]
                if not (isinstance(v, str) and re.fullmatch(r"[A-Z0-9]{3,4}", v)):
                    raise Rifiuto(f"{w}.qualificatore_unita: codice di 3 o 4 caratteri (SupplementaryUnitQualifierType)")
            specie = m.get("specie", [])
            if not isinstance(specie, list) or len(specie) > 500:
                raise Rifiuto(f"{w}.specie: elenco di al più 500 coppie")
            for j, s in enumerate(specie):
                _chiuso(s, "specie", f"{w}.specie[{j}]")
                _testo(s["nome_scientifico"], f"{w}.specie[{j}].nome_scientifico", 250)
                _testo(s["nome_comune"], f"{w}.specie[{j}].nome_comune", 250)
            if m["materia_prima"] == "legno" and not specie:
                rap["motivi"].append(f"{w}: legno, serve almeno un nome scientifico e uno comune "
                                     "(«Scientific and Common names»)")
            prod = m.get("produttori", [])
            if not isinstance(prod, list) or len(prod) > MAX_PRODUTTORI_MERCE:
                raise Rifiuto(f"{w}.produttori: elenco di al più {MAX_PRODUTTORI_MERCE}")
            if not prod and not citate:
                rap["motivi"].append(f"{w}: senza produttori serve almeno una DDS citata («Mandatory geolocation»)")
            tot_prod += len(prod)
            for j, p in enumerate(prod):
                wp = f"{w}.produttori[{j}]"
                _chiuso(p, "produttore", wp)
                if not (isinstance(p["paese"], str) and re.fullmatch(r"[A-Z]{2}", p["paese"])):
                    raise Rifiuto(f"{wp}.paese: codice ISO 3166-1 alfa-2 maiuscolo («Production country»)")
                if p["paese"] not in geo.PAESI_ISO:
                    raise Rifiuto(f"{wp}.paese: {p['paese']!r} non è un codice assegnato di ISO 3166-1")
                if "nome" in p:
                    _testo(p["nome"], f"{wp}.nome", 250)
                if not isinstance(p["geojson"], str):
                    raise Rifiuto(f"{wp}.geojson: il testo del file GeoJSON (per conservare le cifre scritte)")
                geo_byte += len(p["geojson"].encode("utf-8"))
                if tot_prod > MAX_PRODUTTORI_DDS or geo_byte > MAX_GEO_BYTE:
                    continue              # oltre i tetti della dichiarazione (motivo qui sotto) non si analizza altro
                g = geo.controlla(p["geojson"], bovini=m["materia_prima"] == "bovini", paese=p["paese"], confronti=coppie)
                rap["geolocalizzazione"].append({"dove": wp, **g})
                if g["esito"] == "rifiutato":
                    rap["motivi"].append(f"{wp}: geolocalizzazione rifiutata: {g['motivo']}")
                elif g["esito"] == "non conforme":
                    rap["motivi"].extend(f"{wp}: {x}" for x in g["serve_poligono"])
                if g["esito"] != "rifiutato":
                    altri = sorted(_paesi_nel_file(p["geojson"]) - {p["paese"]})
                    if altri:    # regola di questo strumento: due dichiarazioni dello stesso fatto non possono divergere
                        rap["motivi"].append(f"{wp}: il GeoJSON dichiara ProducerCountry {altri}, la DDS {p['paese']}: "
                                             "un produttore ha un solo paese di produzione")
        if tot_prod > MAX_PRODUTTORI_DDS:
            rap["motivi"].append(f"più di {MAX_PRODUTTORI_DDS} produttori nella DDS")
        if geo_byte > MAX_GEO_BYTE:
            rap["motivi"].append("geolocalizzazione oltre 25 MB nella DDS («Geolocation data size»)")
    except Rifiuto as e:
        return None, {**rap, "esito": "rifiutata", "motivi": [str(e)]}
    if rap["motivi"]:
        return None, {**rap, "esito": "non conforme"}
    xml = _costruisci(d)
    _ricontrolla_base64(xml, d)
    return xml, {**rap, "esito": "pronta", "sha256_xml": hashlib.sha256(xml).hexdigest(), "avvertenza": AVVERTENZA}


def _paesi_nel_file(testo):
    """I ProducerCountry scritti nel GeoJSON (già accettato da geo.controlla): nella DDS il paese del produttore è
    un elemento a parte, e il controllo delle coordinate usa quello del file quando c'è."""
    return {f["properties"]["ProducerCountry"] for f in geo.leggi(testo)["features"]
            if isinstance(f.get("properties"), dict) and "ProducerCountry" in f["properties"]}


def _costruisci(d):
    ET.register_namespace("dds", NS_DDS)
    ET.register_namespace("eudrCommon", NS_COM)
    q, c = (lambda n: f"{{{NS_DDS}}}{n}"), (lambda n: f"{{{NS_COM}}}{n}")
    r = ET.Element(q("SubmitDdsRequest"))
    ET.SubElement(r, q("operatorRole")).text = d["ruolo_operatore"]
    st = ET.SubElement(r, q("statement"))
    if "riferimento_interno" in d:
        ET.SubElement(st, q("internalReferenceNumber")).text = d["riferimento_interno"]
    ET.SubElement(st, q("activityType")).text = d["attivita"]
    _xml_rappresentato(st, q, c, d)
    for k, n in (("paese_attivita", "countryOfActivity"), ("paese_frontiera", "borderCrossCountry"),
                 ("commento", "comment")):
        if k in d:
            ET.SubElement(st, q(n)).text = d[k]
    for i, m in enumerate(d["merci"], 1):
        cm = ET.SubElement(st, q("commodities"))
        ET.SubElement(cm, q("position")).text = str(i)
        de = ET.SubElement(cm, q("descriptors"))
        ET.SubElement(de, c("descriptionOfGoods")).text = m["descrizione"]
        gm = ET.SubElement(de, c("goodsMeasure"))
        for k, n in (("percentuale_stima", "percentageEstimationOrDeviation"), ("massa_netta_kg", "netWeight"),
                     ("unita_supplementare", "supplementaryUnit"), ("qualificatore_unita", "supplementaryUnitQualifier")):
            if k in m:
                ET.SubElement(gm, c(n)).text = m[k]
        ET.SubElement(cm, q("hsHeading")).text = m["codice_hs"]
        for s in m.get("specie", []):
            si = ET.SubElement(cm, q("speciesInfo"))
            ET.SubElement(si, q("scientificName")).text = s["nome_scientifico"]
            ET.SubElement(si, q("commonName")).text = s["nome_comune"]
        for j, p in enumerate(m.get("produttori", []), 1):
            pr = ET.SubElement(cm, q("producers"))
            ET.SubElement(pr, q("position")).text = str(j)
            ET.SubElement(pr, q("country")).text = p["paese"]
            if "nome" in p:
                ET.SubElement(pr, q("name")).text = p["nome"]
            ET.SubElement(pr, q("geometryGeojson")).text = base64.b64encode(p["geojson"].encode("utf-8")).decode()
    ET.SubElement(st, q("geoLocationConfidential")).text = "true" if d["geolocalizzazione_riservata"] else "false"
    for cdd in d.get("dds_citate", []):
        g = ET.SubElement(st, q("groupedDeclarations"))
        ET.SubElement(g, c("groupedDeclaration")).text = cdd["numero_riferimento"]
    return ET.tostring(r, encoding="utf-8", xml_declaration=True)


def _ricontrolla_base64(xml, d):
    """Ogni geometryGeojson si ridecodifica in modo rigoroso negli stessi byte del GeoJSON d'ingresso."""
    attesi = [p["geojson"].encode("utf-8") for m in d["merci"] for p in m.get("produttori", [])]
    try:
        # rilettura di ciò che questa funzione ha appena scritto, confrontata coi byte d'ingresso
        trovati = [base64.b64decode(e.text, validate=True)  # classe-ok: C184 rilettura del proprio scritto
                   for e in ET.fromstring(xml).iter(f"{{{NS_DDS}}}geometryGeojson")]
    except binascii.Error as e:
        raise AssertionError(f"geometryGeojson non è base64 rigoroso: {e}")
    if trovati != attesi:
        raise AssertionError("geometryGeojson non ridà il GeoJSON d'ingresso")


def valida_xsd(xml, cartella_xsd, impronte):
    """Valida il corpo sull'XSD ufficiale (serve lxml). cartella_xsd contiene xsd=N.xsd scaricati dal servizio;
    impronte = {"xsd=N": sha256} dallo stato accettato in norme/stato.json: un file diverso ferma."""
    try:
        from lxml import etree
    except ImportError:
        return {"esito": "non eseguita", "motivo": "lxml non installato (dipendenza facoltativa)"}
    schemi = {}
    for nome, h in impronte.items():
        if not nome.startswith("xsd="):
            continue
        p = os.path.join(cartella_xsd, nome + ".xsd")
        with open(p, "rb") as fh:
            corpo = fh.read()
        if hashlib.sha256(corpo).hexdigest() != h:
            return {"esito": "fermata", "motivo": f"{nome}: sha256 diverso dallo stato accettato (schema cambiato?)"}
        schemi[nome] = corpo
    # una cartella per chiamata: in una comune, due validazioni insieme leggevano uno schema scritto a metà (29/12/2026)
    with tempfile.TemporaryDirectory() as locali:
        for nome, corpo in schemi.items():
            with open(os.path.join(locali, nome + ".xsd"), "wb") as fh:
                fh.write(re.sub(rb'schemaLocation="[^"]*\?(xsd=\d+)"', rb'schemaLocation="\1.xsd"', corpo))
        schema = etree.XMLSchema(etree.parse(os.path.join(locali, "xsd=4.xsd")))
    try:    # huge_tree: un GeoJSON di 8 MB è un nodo di testo oltre i 10 MB che libxml2 legge senza; niente entità né rete
        doc = etree.fromstring(xml, etree.XMLParser(huge_tree=True, resolve_entities=False, no_network=True))
    except etree.XMLSyntaxError as e:
        return {"esito": "non valida", "motivo": f"non è XML ben formato: {e}"}
    if schema.validate(doc):
        return {"esito": "valida"}
    return {"esito": "non valida", "motivo": str(schema.error_log.last_error)}
