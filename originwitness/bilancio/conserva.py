"""Conservazione per cinque anni di ciò che il regolamento (UE) 2023/1115 (EUDR) chiede di tenere: scheda chiusa con
l'impronta del documento conservato, i numeri dati dal sistema di informazione e la data fino a cui conservare.

Norma (testo letto sul Cellar l'1/12/2026, con le modifiche del regolamento (UE) 2025/2650):
- art. 4, par. 3: l'operatore conserva una copia della DDS per cinque anni dalla data in cui è presentata nel sistema
  di informazione (non si applica ai micro o piccoli operatori primari, art. 4-bis, par. 1);
- art. 33, par. 2, lett. b) e c): il sistema dà un numero di riferimento per ogni DDS e un identificativo della
  dichiarazione semplificata; art. 26, par. 4: va dato alla dogana;
- art. 9, par. 1: le informazioni che dimostrano la conformità, per cinque anni dall'immissione o dall'esportazione;
- art. 5, par. 4 (testo sostituito): operatore a valle e commerciante, per almeno cinque anni dall'immissione, dalla
  messa a disposizione o dall'esportazione.

Perché la copia va tenuta qui: nell'XSD V4 del sistema (letto l'1/12/2026) la lettura della DDS completa via API «is
no longer supported» (getDdsByIdentifiers risponde sempre NotFoundException), e lo stesso per la dichiarazione
semplificata. Il sistema restituisce solo la panoramica: ciò che l'operatore ha inviato, lo deve tenere lui.
Il numero nella scheda lo scrive l'operatore: che il sistema lo conosca lo dice, se c'è, la risposta salvata
(originwitness/bilancio/RISPOSTA_TRACES.md).

Il numero di verifica è un codice di sicurezza del sistema: nella scheda entra solo la sua impronta HMAC-SHA256 con la
chiave dell'operatore (come la partita IVA nella white list), mai in chiaro.

Formati dei numeri dall'XSD V4 (eudrCommon, xsd=3): ReferenceNumberType al più 14 caratteri, VerificationNumberType
da 5 a 35. Qui in più: solo caratteri ASCII stampabili senza spazi (gli esempi della documentazione sono lettere
maiuscole e cifre).
"""
import hashlib
import hmac
import re
from datetime import date, datetime

from originwitness.base import impronte
from originwitness.base._nucleo.canonical import canonical_json_jcs

FORMATO = "originwitness-conservazione/0.1"
ANNI = 5
NORME = {
    "dds": "reg. (UE) 2023/1115, art. 4, par. 3 (copia della DDS; numero di riferimento: art. 33, par. 2, lett. b)",
    "dichiarazione_semplificata": "reg. (UE) 2023/1115, art. 4-bis e art. 9, par. 1 (identificativo della dichiarazione: "
                                  "art. 33, par. 2, lett. c)",
    "informazioni_art9": "reg. (UE) 2023/1115, art. 9, par. 1",
    "informazioni_a_valle": "reg. (UE) 2023/1115, art. 5, par. 4",
}
CHIAVI = {"formato", "tipo", "norma", "sha256", "byte", "data_inizio", "conserva_fino_al", "riferimento",
          "verifica_hmac"}
CONTESTO_HMAC = b"originwitness-conservazione/verifica/0.1\x00"
MIN_CHIAVE = 32
DATA = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
ESA = re.compile(r"[0-9a-f]{64}")
NUMERO = re.compile(r"[\x21-\x7e]+")


class SchedaNonValida(ValueError):
    pass


def _data(s, dove):
    if not (isinstance(s, str) and DATA.fullmatch(s)):
        raise SchedaNonValida(f"{dove}: data AAAA-MM-GG")
    try:
        return datetime.strptime(s, "%Y-%m-%d").date()
    except ValueError:
        raise SchedaNonValida(f"{dove}: data inesistente {s!r}") from None


def fino_al(inizio):
    """Ultimo giorno di conservazione: lo stesso giorno cinque anni dopo; dal 29 febbraio, il 1° marzo (il giorno che
    non esiste si sposta in avanti, mai indietro: «per almeno cinque anni»)."""
    if inizio.year + ANNI > 9999:
        raise SchedaNonValida("data_inizio: cinque anni dopo è oltre l'anno 9999")
    try:
        return inizio.replace(year=inizio.year + ANNI)
    except ValueError:
        return date(inizio.year + ANNI, 3, 1)


def _numero(v, dove, minimo, massimo):
    if not (isinstance(v, str) and minimo <= len(v) <= massimo and NUMERO.fullmatch(v)):
        raise SchedaNonValida(f"{dove}: da {minimo} a {massimo} caratteri ASCII stampabili, senza spazi")
    return v


def controllo_verifica(numero, chiave):
    """Il «controllo» di questo solo numero di verifica (originwitness/base/impronte.py): l'operatore lo mostra, con
    il numero, a chi deve ricalcolare l'impronta; la chiave non si mostra mai (con la chiave, i numeri di verifica
    corti si provano tutti)."""
    _numero(numero, "numero di verifica", 5, 35)
    if not isinstance(chiave, bytes) or len(chiave) < MIN_CHIAVE:
        raise SchedaNonValida(f"chiave: almeno {MIN_CHIAVE} byte")
    return impronte.controllo(chiave, CONTESTO_HMAC, numero.encode("ascii"))


def impronta_verifica(numero, chiave=None, controllo=None):
    """Impronta a due livelli del numero di verifica, dalla chiave dell'operatore (byte, almeno MIN_CHIAVE) o dal
    «controllo» del numero."""
    if (chiave is None) == (controllo is None):
        raise SchedaNonValida("la chiave dell'operatore oppure il controllo del numero, uno dei due")
    _numero(numero, "numero di verifica", 5, 35)
    try:
        return impronte.da_controllo(controllo_verifica(numero, chiave) if controllo is None else controllo,
                                     CONTESTO_HMAC, numero.encode("ascii"))
    except SchedaNonValida:
        raise
    except ValueError as e:
        raise SchedaNonValida(str(e)) from None


def controlla(s):
    """La scheda se è valida; altrimenti SchedaNonValida con il motivo."""
    if not isinstance(s, dict):
        raise SchedaNonValida("la scheda è un oggetto")
    if set(s) != CHIAVI:
        raise SchedaNonValida(f"chiavi: mancano {sorted(CHIAVI - set(s))}, ignote {sorted(set(s) - CHIAVI)}")
    if s["formato"] != FORMATO:
        raise SchedaNonValida(f"formato: {FORMATO}")
    if not isinstance(s["tipo"], str) or s["tipo"] not in NORME:      # una lista non è hashable: prima il tipo
        raise SchedaNonValida(f"tipo: uno di {sorted(NORME)}")
    if s["norma"] != NORME[s["tipo"]]:
        raise SchedaNonValida("norma: quella del tipo")
    if not (isinstance(s["sha256"], str) and ESA.fullmatch(s["sha256"])):
        raise SchedaNonValida("sha256: 64 cifre esadecimali minuscole")
    if isinstance(s["byte"], bool) or not isinstance(s["byte"], int) or not 1 <= s["byte"] < 2 ** 53:
        raise SchedaNonValida("byte: intero positivo sotto 2^53 (I-JSON, RFC 7493 §2.2)")
    inizio = _data(s["data_inizio"], "data_inizio")
    if _data(s["conserva_fino_al"], "conserva_fino_al") != fino_al(inizio):
        raise SchedaNonValida(f"conserva_fino_al: {fino_al(inizio).isoformat()} (cinque anni da data_inizio)")
    t, rif, ver = s["tipo"], s["riferimento"], s["verifica_hmac"]
    if t == "dds":
        _numero(rif, "riferimento (numero di riferimento della DDS)", 1, 14)
        if not (isinstance(ver, str) and ESA.fullmatch(ver)):
            raise SchedaNonValida("verifica_hmac: per una DDS, l'impronta del numero di verifica")
    elif t == "dichiarazione_semplificata":
        _numero(rif, "riferimento (identificativo della dichiarazione)", 1, 14)
        if ver is not None and not (isinstance(ver, str) and ESA.fullmatch(ver)):
            raise SchedaNonValida("verifica_hmac: impronta o null")
    elif rif is not None or ver is not None:
        raise SchedaNonValida(f"riferimento e verifica_hmac: null per {t} (nessun numero del sistema)")
    return s


def scheda(tipo, documento, data_inizio, riferimento=None, verifica=None, chiave=None):
    """Scheda di conservazione di `documento` (i byte conservati: il corpo XML della DDS inviata, la ricevuta del
    sistema, l'archivio delle informazioni). data_inizio: presentazione nel sistema per una DDS; immissione, messa a
    disposizione o esportazione per gli altri tipi."""
    if not isinstance(documento, bytes) or not documento:
        raise SchedaNonValida("documento: i byte conservati, non vuoti")
    if (verifica is None) != (chiave is None):
        raise SchedaNonValida("numero di verifica e chiave vanno insieme")
    return controlla({
        "formato": FORMATO, "tipo": tipo, "norma": NORME.get(tipo, "?"), "sha256": hashlib.sha256(documento).hexdigest(),
        "byte": len(documento), "data_inizio": data_inizio,
        "conserva_fino_al": fino_al(_data(data_inizio, "data_inizio")).isoformat(),
        "riferimento": riferimento, "verifica_hmac": None if verifica is None else impronta_verifica(verifica, chiave)})


def impronta(s):
    """SHA-256 del JSON canonico (RFC 8785) della scheda: è ciò che riceve le marche del tempo."""
    return hashlib.sha256(canonical_json_jcs(controlla(s))).hexdigest()


def stesso_documento(s, documento):
    """True se `documento` è proprio quello conservato (stessa impronta SHA-256)."""
    controlla(s)
    return isinstance(documento, bytes) and hmac.compare_digest(hashlib.sha256(documento).hexdigest(), s["sha256"])


def da_conservare(s, oggi):
    """True finché oggi (AAAA-MM-GG) non supera conserva_fino_al. Il modulo non cancella mai nulla: dopo quella data
    la scelta resta dell'operatore."""
    return _data(oggi, "oggi") <= _data(controlla(s)["conserva_fino_al"], "conserva_fino_al")
