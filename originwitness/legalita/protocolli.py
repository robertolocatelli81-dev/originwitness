"""Protocolli di legalità (D.Lgs. 159/2011, art. 83-bis, c. 1 e c. 3, testo in vigore dal 15/09/2020, letto su
Normattiva il 2/12/2026): schede chiuse di soli DATI DI FATTO letti nel documento ufficiale, senza il testo.

Una scheda dice: chi ha firmato (enti, mai persone), quando (e che data è), a che cosa si applica, le soglie di valore
sopra cui scattano gli obblighi (c. 1), se il documento contiene la clausola di esclusione o di risoluzione (c. 3:
true se c'è, null se nel testo letto non c'è: «non trovata» non vuol dire «non prevista dalla legge»), e la fonte
(URL https, SHA-256 del file, istante della lettura). Il calcolo «obblighi attivati» confronta un importo con le
soglie, con il confronto scritto nel protocollo («pari o superiore» o «superiore»).

Specifica: originwitness/legalita/PROTOCOLLI.md, §2."""
import hashlib
import os
import re
from decimal import Decimal, InvalidOperation

from originwitness.base._nucleo.canonical import canonical_json_jcs
from originwitness.base._nucleo.files import read_regular
from originwitness.base._nucleo.jsonio import json_loads_strict

from . import white_list

FORMATO = "originwitness-protocollo-legalita/0.1"
CHIAVI = {"formato", "titolo", "enti_firmatari", "data", "tipo_data", "ambito", "soglie",
          "clausola_esclusione_risoluzione", "fonte"}
CHIAVI_SOGLIA = {"contratti", "importo_eur", "confronto"}
CONTRATTI = ("lavori", "forniture_servizi", "subcontratti", "tutti")
MAX_TABELLA = 1024 * 1024
CONFRONTI = (">=", ">")
TIPI_DATA = ("sottoscrizione", "protocollo_ingresso", "pubblicazione")
IMPORTO = re.compile(r"(0|[1-9][0-9]{0,12})\.[0-9]{2}")
TESTO = re.compile(r"[^\x00-\x1f\x7f]{1,300}")
DATI = os.path.join(os.path.dirname(os.path.abspath(__file__)), "protocolli.json")


class ProtocolloNonValido(ValueError):
    pass


def _testo(v, dove, massimo=300):
    if not (isinstance(v, str) and TESTO.fullmatch(v) and len(v) <= massimo and v.strip() == v):
        raise ProtocolloNonValido(f"{dove}: testo da 1 a {massimo} caratteri, senza controlli né spazi ai bordi")
    return v


def controlla(p):
    if not isinstance(p, dict) or set(p) != CHIAVI:
        raise ProtocolloNonValido(f"chiavi: esattamente {sorted(CHIAVI)}")
    if p["formato"] != FORMATO:
        raise ProtocolloNonValido(f"formato: {FORMATO}")
    _testo(p["titolo"], "titolo")
    _testo(p["ambito"], "ambito")
    enti = p["enti_firmatari"]
    if not isinstance(enti, list) or not 1 <= len(enti) <= 60 or len(set(map(str, enti))) != len(enti):
        raise ProtocolloNonValido("enti_firmatari: da 1 a 60 enti, senza ripetizioni")
    for e in enti:
        _testo(e, "enti_firmatari", 150)
    if p["data"] is None:
        if p["tipo_data"] is not None:
            raise ProtocolloNonValido("tipo_data: null se la data non è nel documento")
    else:
        try:
            white_list._data(p["data"], "data")
        except white_list.RicevutaNonValida as e:
            raise ProtocolloNonValido(str(e)) from None
        if not isinstance(p["tipo_data"], str) or p["tipo_data"] not in TIPI_DATA:
            raise ProtocolloNonValido(f"tipo_data: uno di {TIPI_DATA}")
    s = p["soglie"]
    if not isinstance(s, list) or len(s) > 20:
        raise ProtocolloNonValido("soglie: elenco (vuoto se il protocollo non ne fissa)")
    for x in s:
        if not isinstance(x, dict) or set(x) != CHIAVI_SOGLIA:
            raise ProtocolloNonValido(f"soglie: oggetti {sorted(CHIAVI_SOGLIA)}")
        if not isinstance(x["contratti"], str) or x["contratti"] not in CONTRATTI:
            raise ProtocolloNonValido(f"soglie.contratti: uno di {CONTRATTI}")
        if not (isinstance(x["importo_eur"], str) and IMPORTO.fullmatch(x["importo_eur"])):
            raise ProtocolloNonValido("soglie.importo_eur: euro con due decimali, come testo (es. \"250000.00\")")
        if not isinstance(x["confronto"], str) or x["confronto"] not in CONFRONTI:
            raise ProtocolloNonValido(f"soglie.confronto: uno di {CONFRONTI}")
    if len({x["contratti"] for x in s}) != len(s):
        raise ProtocolloNonValido("soglie: una sola per tipo di contratti")
    if p["clausola_esclusione_risoluzione"] is not True and p["clausola_esclusione_risoluzione"] is not None:  # 1 == True
        raise ProtocolloNonValido("clausola_esclusione_risoluzione: true se il documento la contiene, altrimenti null")
    f = p["fonte"]
    if not isinstance(f, dict) or set(f) != {"url", "sha256", "letto_il"}:
        raise ProtocolloNonValido("fonte: {url, sha256, letto_il}")
    if not (isinstance(f["url"], str) and f["url"].startswith("https://") and len(f["url"]) <= 500
            and not any(c.isspace() for c in f["url"])):
        raise ProtocolloNonValido("fonte.url: https, al più 500 caratteri")
    if not (isinstance(f["sha256"], str) and white_list.ESA.fullmatch(f["sha256"])):
        raise ProtocolloNonValido("fonte.sha256: 64 cifre esadecimali minuscole")
    try:
        white_list._istante(f["letto_il"], "fonte.letto_il")
    except white_list.RicevutaNonValida as e:
        raise ProtocolloNonValido(str(e)) from None
    try:
        canonical_json_jcs(p)             # ciò che è valido ha un'impronta (niente surrogati isolati nei testi)
    except ValueError as e:
        raise ProtocolloNonValido(f"senza forma canonica JCS ({e})") from None
    return p


def obblighi(p, contratti, importo_eur):
    """Gli obblighi del protocollo scattano per questo contratto? → (True/False/None, motivo). None: il protocollo
    non fissa soglie (si applica secondo il suo testo, che qui non si interpreta)."""
    controlla(p)
    if not isinstance(contratti, str) or contratti not in CONTRATTI[:3]:
        raise ProtocolloNonValido(f"contratti: uno di {CONTRATTI[:3]}")
    if not (isinstance(importo_eur, str) and IMPORTO.fullmatch(importo_eur)):
        raise ProtocolloNonValido("importo_eur: euro con due decimali, come testo")
    s = next((x for x in p["soglie"] if x["contratti"] == contratti), None) or \
        next((x for x in p["soglie"] if x["contratti"] == "tutti"), None)
    if s is None:
        return None, "il protocollo non fissa una soglia per questi contratti: vale il suo testo"
    try:
        a, b = Decimal(importo_eur), Decimal(s["importo_eur"])
    except InvalidOperation:      # non accade dopo le regex: chiuso comunque
        raise ProtocolloNonValido("importo non leggibile") from None
    sopra = a >= b if s["confronto"] == ">=" else a > b
    return sopra, f"soglia {s['confronto']} {s['importo_eur']} euro per {s['contratti']}"


def impronta(p):
    return hashlib.sha256(canonical_json_jcs(controlla(p))).hexdigest()


def tabella(percorso=DATI):
    """Le schede di originwitness/legalita/protocolli.json, tutte controllate, senza titoli ripetuti."""
    dati = json_loads_strict(read_regular(percorso, MAX_TABELLA))
    if not isinstance(dati, list):
        raise ProtocolloNonValido("la tabella è un elenco di schede")
    for p in dati:
        controlla(p)
    if len({p["fonte"]["sha256"] for p in dati}) != len(dati):
        raise ProtocolloNonValido("tabella: la stessa fonte due volte")
    return dati
