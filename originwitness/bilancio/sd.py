"""Dichiarazione semplificata EUDR (SD) V4 dei micro e piccoli operatori primari: dal JSON chiuso di questo lavoro al
corpo SubmitSdRequest.

Produce solo il corpo XML (senza busta SOAP né credenziali), come originwitness/bilancio/dds.py. Fonti, lette il
14/12/2026: XSD pubblici del servizio EUDRSimplifiedDeclarationServiceV4 (fonte traces_sd_v4, impronte in
norme/stato.json; lo schema comune xsd=3 è identico al byte a quello della DDS V4); «Simplified Declaration — V4 API
Reference», «SD Samples V4» e «Validation Rules» della documentazione EUDR per gli operatori; reg. (UE) 2023/1115 nel
testo consolidato del 18/09/2026: art. 2, punto 15 bis (micro o piccolo operatore primario), art. 4 bis
(dichiarazione unica, aggiornata dopo cambi rilevanti; al posto della geolocalizzazione l'indirizzo postale),
allegato III (contenuto); reg. di esecuzione (UE) 2026/1565 (la dichiarazione nel sistema d'informazione).

Ingresso chiuso per costruzione (versione 0.1), come la DDS. Regole di questo modulo, oltre all'XSD:
- il codice HS di ogni merce deve stare in una voce dell'allegato I (la SD non indica la materia prima: si ricava
  dalla voce); fuori, più generico della voce o in una voce che si applica più tardi = non conforme;
- ogni paese di produzione deve essere a basso rischio (reg. di esecuzione (UE) 2025/1093) e uno solo per tutta la
  dichiarazione: l'art. 2, punto 15 bis chiede un operatore stabilito in un paese a basso rischio che produce in quel
  paese (per MICRO_OPERATOR che sia il paese dove l'operatore è stabilito resta da verificare nel sistema; per
  REPRESENTATIVE_MSPO è il paese dell'indirizzo dell'operatore rappresentato, controllato qui);
- ogni produttore ha UNA localizzazione: GeoJSON (controllato da geo.py come nella DDS), indirizzi postali (via, CAP e
  città; via non vuota, regola «Mandatory producer street and number») o identificativi catastali;
- IMPORT/EXPORT: EORI e massa netta (allegato III, punti 1 e 2). L'EORI di MICRO_OPERATOR («eori») sta nel profilo
  dell'operatore nel sistema e non entra nell'XML: qui si controlla solo che sia dichiarato e la sua forma;
  REPRESENTATIVE_MSPO: operatore rappresentato con nome, indirizzo e almeno un identificativo («Operator filled by an
  authorized representative»), tra cui un EORI se IMPORT/EXPORT; «eori» in radice è rifiutato;
- i tetti di 10 000 produttori e 25 MB di geolocalizzazione per dichiarazione, che le «Validation Rules» scrivono
  per la DDS, qui non sono applicati: stanno tra le cose da verificare nel sistema;
- SD citate per il raggruppamento: al più 14 caratteri (ReferenceNumberType dell'XSD; l'esempio ufficiale con
  «S26BELSCV861ZVV», 15 caratteri, non passa l'XSD: misurato il 14/12/2026). Le DDS citate sono rifiutate dal
  sistema, che qui non le distingue: resta da verificare nel sistema.
MEMBER_STATE (art. 4 bis, par. 4) non è un ruolo di operatore e non è ammesso.
"""
import base64
import binascii
import hashlib
import re
import xml.etree.ElementTree as ET

from originwitness.base import identificativi

from . import dds, geo, rischio
from .dds import Rifiuto, _percentuale, _quantita, _testo, leggi, valida_xsd, voce_allegato_I

__all__ = ["controlla_e_costruisci", "valida_xsd", "Rifiuto"]

NS_SD = "http://ec.europa.eu/tracesnt/certificate/eudr/simplified-declaration/v4"
NS_COM = dds.NS_COM
VERSIONE = "0.1"
MAX_MERCI, MAX_PRODUTTORI_MERCE, MAX_LUOGHI, MAX_CITATE = 200, 1000, 100, 2000      # maxOccurs dell'XSD
IDENTIFICATIVI = dds.IDENTIFICATIVI
CHIAVI = {
    "radice": ({"versione", "ruolo_operatore", "attivita", "merci", "geolocalizzazione_riservata"},
               {"riferimento_interno", "paese_attivita", "paese_frontiera", "commento", "eori",
                "operatore_rappresentato", "sd_citate"}),
    "merce": ({"descrizione", "codice_hs"},
              {"massa_netta_kg", "percentuale_stima", "unita_supplementare", "qualificatore_unita", "produttori"}),
    "produttore": ({"paese"}, {"nome", "geojson", "indirizzi", "catastali"}),
    "indirizzo": ({"via", "cap", "citta"}, set()),
    "citata": ({"numero_riferimento"}, set()),
}


def _chiuso(o, tipo, dove):
    if not isinstance(o, dict):
        raise Rifiuto(f"{dove}: atteso un oggetto")
    obbl, facolt = CHIAVI[tipo]
    manca, extra = obbl - set(o), set(o) - obbl - facolt
    if manca:
        raise Rifiuto(f"{dove}: mancano {sorted(manca)}")
    if extra:
        raise Rifiuto(f"{dove}: chiavi non previste {sorted(extra)} (formato {VERSIONE})")


def _elenco(v, dove, minimo, massimo):
    if not isinstance(v, list) or not minimo <= len(v) <= massimo:
        raise Rifiuto(f"{dove}: elenco da {minimo} a {massimo} elementi")
    return v


def _paese(v, dove):
    if not (isinstance(v, str) and re.fullmatch(r"[A-Z]{2}", v) and v in geo.PAESI_ISO):
        raise Rifiuto(f"{dove}: codice ISO 3166-1 alfa-2 assegnato, maiuscolo")
    return v


def materia(codice, giorno):
    """(materia, voce, None) dalla voce dell'allegato I che comprende il codice, oppure (None, None, motivo)."""
    trovate, motivi = [], []
    for m in sorted(dds.MATERIE):
        v, motivo = voce_allegato_I(m, codice, giorno)
        if v:
            trovate.append((m, v))
        elif "non è tra i prodotti" not in motivo:
            motivi.append(motivo)
    if len(trovate) == 1:
        return trovate[0][0], trovate[0][1], None
    if trovate:
        return None, None, f"codice {codice} in voci di più materie prime {[m for m, _ in trovate]}"
    return None, None, motivi[0] if motivi else f"codice {codice} non è tra i prodotti interessati (allegato I)"


def controlla_e_costruisci(testo, giorno=None):
    """JSON della dichiarazione semplificata → (xml_bytes | None, rapporto), come dds.controlla_e_costruisci.
    giorno: «AAAA-MM-GG» per le date dell'allegato I (oggi, UTC)."""
    giorno = dds._giorno(giorno)
    rap = {"motivi": [], "avvisi": dds._avvisi(giorno), "geolocalizzazione": [], "allegato_I": [], "da_verificare_nel_sistema": [
        "diritti del profilo per il ruolo di micro o piccolo operatore primario o di suo rappresentante",
        "operatore stabilito nel paese di produzione, a basso rischio (art. 2, punto 15 bis)",
        "EORI presente e valido nel registro dell'operatore",
        "dichiarazioni citate esistenti e semplificate (le DDS sono rifiutate)",
        "allegato III, punto 2: quantità annua stimata, con stima percentuale o scostamento",
        "via e numero dell'indirizzo del produttore: caratteri ammessi e lunghezza minima («Mandatory producer street "
        "and number»: qui solo non vuota)",
        "tetti che le «Validation Rules» scrivono per la DDS e non per la SD: 10 000 produttori e 25 MB di "
        "geolocalizzazione per dichiarazione (qui non applicati)"]}
    try:
        d = leggi(testo)
        _chiuso(d, "radice", "$")
        if d["versione"] != VERSIONE:
            raise Rifiuto(f"$.versione: questo strumento legge la versione {VERSIONE}")
        if d["ruolo_operatore"] not in ("MICRO_OPERATOR", "REPRESENTATIVE_MSPO"):
            raise Rifiuto("$.ruolo_operatore: MICRO_OPERATOR o REPRESENTATIVE_MSPO")
        if d["attivita"] not in ("DOMESTIC", "IMPORT", "EXPORT"):
            raise Rifiuto("$.attivita: DOMESTIC, IMPORT o EXPORT")
        if not isinstance(d["geolocalizzazione_riservata"], bool):
            raise Rifiuto("$.geolocalizzazione_riservata: vero o falso")
        if "eori" in d and not identificativi.eori_valido(d["eori"]):
            raise Rifiuto(f"$.eori: {dds.EORI}")
        rappresentante = d["ruolo_operatore"] == "REPRESENTATIVE_MSPO"
        if rappresentante and "eori" in d:      # prima degli altri motivi: lo stesso controllo è in dds._rappresentato
            raise Rifiuto("$.eori: con REPRESENTATIVE_MSPO l'EORI è quello dell'operatore rappresentato e va tra i suoi "
                          "identificativi (tipo «eori»)")
        if d["attivita"] in ("IMPORT", "EXPORT") and "eori" not in d and not rappresentante:
            rap["motivi"].append("IMPORT/EXPORT: serve un EORI (allegato III, punto 1; «Activity type and identifier»)")
        for k in ("paese_attivita", "paese_frontiera"):
            if k in d and (not isinstance(d[k], str) or d[k] not in dds.UE):
                raise Rifiuto(f"$.{k}: codice di un paese dell'UE (EuropeanCountryType)")
        if "riferimento_interno" in d:
            _testo(d["riferimento_interno"], "$.riferimento_interno", 50, vuoto=True)
        if "commento" in d:
            _testo(d["commento"], "$.commento", 2000)
        dds._rappresentato(d, "REPRESENTATIVE_MSPO", rap, "allegato III, punto 1", " (riquadro 3)")
        citate = _elenco(d.get("sd_citate", []), "$.sd_citate", 0, MAX_CITATE)
        for i, c in enumerate(citate):
            _chiuso(c, "citata", f"$.sd_citate[{i}]")
            _testo(c["numero_riferimento"], f"$.sd_citate[{i}].numero_riferimento", 14)    # ReferenceNumberType
        paesi, coppie = set(), [0]        # coppie di lati: un conto solo per tutta la dichiarazione
        for i, m in enumerate(_elenco(d["merci"], "$.merci", 1, MAX_MERCI)):
            w = f"$.merci[{i}]"
            _chiuso(m, "merce", w)
            _testo(m["descrizione"], f"{w}.descrizione", 150)
            if not (isinstance(m["codice_hs"], str) and re.fullmatch(r"[0-9]{2,10}", m["codice_hs"])):
                raise Rifiuto(f"{w}.codice_hs: da 2 a 10 cifre (HSHeadingType)")
            mat, voce, motivo = materia(m["codice_hs"], giorno)
            if motivo:
                rap["motivi"].append(f"{w}: {motivo}")
            else:
                rap["allegato_I"].append({"dove": w, "materia": mat, "voce": voce["codice"], "ex": voce["ex"]})
            for k in ("massa_netta_kg", "unita_supplementare"):
                if k in m:
                    _quantita(m[k], f"{w}.{k}")
            _percentuale(m, w, d["attivita"], rap, "allegato III, punto 2")
            if "massa_netta_kg" not in m and "unita_supplementare" not in m:
                rap["motivi"].append(f"{w}: serve almeno una quantità (allegato III, punto 2)")
            if d["attivita"] in ("IMPORT", "EXPORT") and "massa_netta_kg" not in m:
                rap["motivi"].append(f"{w}: IMPORT/EXPORT, la massa netta in kg è obbligatoria (allegato III, punto 2)")
            if ("unita_supplementare" in m) != ("qualificatore_unita" in m):
                rap["motivi"].append(f"{w}: unità supplementare e suo tipo vanno insieme («Supplementary unit type»)")
            if "qualificatore_unita" in m and not (isinstance(m["qualificatore_unita"], str)
                                                   and re.fullmatch(r"[A-Z0-9]{3,4}", m["qualificatore_unita"])):
                raise Rifiuto(f"{w}.qualificatore_unita: codice di 3 o 4 caratteri (SupplementaryUnitQualifierType)")
            prod = _elenco(m.get("produttori", []), f"{w}.produttori", 0, MAX_PRODUTTORI_MERCE)
            if not prod and not citate:
                rap["motivi"].append(f"{w}: senza produttori serve almeno una dichiarazione citata (allegato III, "
                                     "punto 3)")
            for j, p in enumerate(prod):
                wp = f"{w}.produttori[{j}]"
                _chiuso(p, "produttore", wp)
                _paese(p["paese"], f"{wp}.paese")
                paesi.add(p["paese"])
                if "nome" in p:
                    _testo(p["nome"], f"{wp}.nome", 500)
                luoghi = [k for k in ("geojson", "indirizzi", "catastali") if k in p]
                if len(luoghi) != 1:
                    raise Rifiuto(f"{wp}: una sola localizzazione tra geojson, indirizzi e catastali (scelta dell'XSD)")
                if "geojson" in p:
                    if not isinstance(p["geojson"], str):
                        raise Rifiuto(f"{wp}.geojson: il testo del file GeoJSON (per conservare le cifre scritte)")
                    g = geo.controlla(p["geojson"], bovini=mat == "bovini", paese=p["paese"], confronti=coppie)
                    rap["geolocalizzazione"].append({"dove": wp, **g})
                    if g["esito"] == "rifiutato":
                        rap["motivi"].append(f"{wp}: geolocalizzazione rifiutata: {g['motivo']}")
                    elif g["esito"] == "non conforme":
                        rap["motivi"].extend(f"{wp}: {x}" for x in g["serve_poligono"])
                    if g["esito"] != "rifiutato":
                        altri = sorted(dds._paesi_nel_file(p["geojson"]) - {p["paese"]})
                        if altri:
                            rap["motivi"].append(f"{wp}: il GeoJSON dichiara ProducerCountry {altri}, la SD "
                                                 f"{p['paese']}: un produttore ha un solo paese di produzione")
                elif "indirizzi" in p:
                    for k, a in enumerate(_elenco(p["indirizzi"], f"{wp}.indirizzi", 1, MAX_LUOGHI)):
                        _chiuso(a, "indirizzo", f"{wp}.indirizzi[{k}]")
                        for c, n in (("via", 300), ("cap", 80), ("citta", 200)):
                            _testo(a[c], f"{wp}.indirizzi[{k}].{c}", n)
                else:
                    for k, c in enumerate(_elenco(p["catastali"], f"{wp}.catastali", 1, MAX_LUOGHI)):
                        _testo(c, f"{wp}.catastali[{k}]", 80)
        for pa in sorted(paesi):
            if rischio.livello(pa)["livello"] != "basso":
                rap["motivi"].append(f"paese di produzione {pa}: non è a basso rischio (reg. di esecuzione (UE) "
                                     "2025/1093), la dichiarazione semplificata non è ammessa (art. 2, punto 15 bis)")
        if len(paesi) > 1:
            rap["motivi"].append(f"paesi di produzione {sorted(paesi)}: il micro o piccolo operatore primario "
                                 "produce nel solo paese dove è stabilito (art. 2, punto 15 bis)")
        if "operatore_rappresentato" in d:
            sede = d["operatore_rappresentato"]["indirizzo"]["paese"]
            if sede not in paesi and rischio.livello(sede)["livello"] != "basso":
                rap["motivi"].append(f"operatore rappresentato stabilito in {sede}: non è un paese a basso rischio "
                                     "(art. 2, punto 15 bis)")
            if paesi - {sede}:
                rap["motivi"].append(f"operatore rappresentato stabilito in {sede}, produzione in "
                                     f"{sorted(paesi - {sede})}: il micro o piccolo operatore primario produce nel "
                                     "paese dove è stabilito (art. 2, punto 15 bis)")
    except Rifiuto as e:
        return None, {**rap, "esito": "rifiutata", "motivi": [str(e)]}
    if rap["motivi"]:
        return None, {**rap, "esito": "non conforme"}
    xml = _costruisci(d)
    _ricontrolla_base64(xml, d)
    return xml, {**rap, "esito": "pronta", "sha256_xml": hashlib.sha256(xml).hexdigest(),
                 "avvertenza": dds.AVVERTENZA}


def _costruisci(d):
    ET.register_namespace("sd", NS_SD)
    ET.register_namespace("eudrCommon", NS_COM)
    q, c = (lambda n: f"{{{NS_SD}}}{n}"), (lambda n: f"{{{NS_COM}}}{n}")
    r = ET.Element(q("SubmitSdRequest"))
    ET.SubElement(r, q("operatorRole")).text = d["ruolo_operatore"]
    st = ET.SubElement(r, q("statement"))
    ET.SubElement(st, q("internalReferenceNumber")).text = d.get("riferimento_interno", "")   # obbligatorio nell'XSD
    ET.SubElement(st, q("activityType")).text = d["attivita"]
    dds._xml_rappresentato(st, q, c, d)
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
                     ("unita_supplementare", "supplementaryUnit"), ("qualificatore_unita",
                                                                    "supplementaryUnitQualifier")):
            if k in m:
                ET.SubElement(gm, c(n)).text = m[k]
        ET.SubElement(cm, q("hsHeading")).text = m["codice_hs"]
        for j, p in enumerate(m.get("produttori", []), 1):
            pr = ET.SubElement(cm, q("producers"))
            ET.SubElement(pr, q("producerPosition")).text = str(j)
            ET.SubElement(pr, q("producerCountry")).text = p["paese"]
            if "nome" in p:
                ET.SubElement(pr, q("producerName")).text = p["nome"]
            lo = ET.SubElement(pr, q("producerLocation"))
            if "geojson" in p:
                ET.SubElement(lo, q("geometryGeojson")).text = base64.b64encode(p["geojson"].encode("utf-8")).decode()
            for a in p.get("indirizzi", []):
                pa = ET.SubElement(lo, q("postalAddress"))
                for k, n in (("via", "producerStreet"), ("cap", "producerPostalCode"), ("citta", "producerCity")):
                    ET.SubElement(pa, q(n)).text = a[k]
            for x in p.get("catastali", []):
                ET.SubElement(lo, q("cadastralIdentifier")).text = x
    ET.SubElement(st, q("geoLocationConfidential")).text = "true" if d["geolocalizzazione_riservata"] else "false"
    for s in d.get("sd_citate", []):
        g = ET.SubElement(st, q("groupedDeclarations"))
        ET.SubElement(g, c("groupedDeclaration")).text = s["numero_riferimento"]
    return ET.tostring(r, encoding="utf-8", xml_declaration=True)


def _ricontrolla_base64(xml, d):
    """Ogni geometryGeojson si ridecodifica in modo rigoroso negli stessi byte del GeoJSON d'ingresso."""
    attesi = [p["geojson"].encode("utf-8") for m in d["merci"] for p in m.get("produttori", []) if "geojson" in p]
    try:
        # rilettura di ciò che questa funzione ha appena scritto, confrontata coi byte d'ingresso
        trovati = [base64.b64decode(e.text, validate=True)  # classe-ok: C184 rilettura del proprio scritto
                   for e in ET.fromstring(xml).iter(f"{{{NS_SD}}}geometryGeojson")]
    except binascii.Error as e:
        raise AssertionError(f"geometryGeojson non è base64 rigoroso: {e}")
    if trovati != attesi:
        raise AssertionError("geometryGeojson non ridà il GeoJSON d'ingresso")
