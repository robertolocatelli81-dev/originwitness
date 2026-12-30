"""Elaborazione JSON-LD per le credenziali: espansione (per rifiutare ciò che un processore JSON-LD rifiuta) e
canonicalizzazione RDFC-1.0 (per la suite eddsa-rdfc-2022), con pyld (Digital Bazaar, BSD-3-Clause; almeno
MINIMO_PYLD, che vuole Python >= 3.10).

Il caricatore dei contesti è CHIUSO: solo i contesti in originwitness/vc/contesti/, ciascuno con la sua SHA-384 fissata (per i due
contesti VC 2.0 è quella pubblicata nella Raccomandazione, appendice B). Nessun contesto si scarica dalla rete: un
contesto sconosciuto è un rifiuto, così chi verifica non dipende da un server altrui e non gli rivela che cosa sta
verificando."""
import base64
import copy
import hashlib
import os
import re
import sys
import threading

MINIMO_PYLD = (3, 3, 0)
QUI = os.path.join(os.path.dirname(os.path.abspath(__file__)), "contesti")
CONTESTI = {   # URL → (file, SHA-384 in base64)
    "https://robertolocatelli81-dev.github.io/originwitness/contesti/originwitness-v0.1.jsonld": (
        "originwitness-v0.1.jsonld", "D8i5ysfb4FM8bpT9Z5ufjrtgVxqhw67gwB8h9ImX/a8jBNnDm6LBJNqyvuzWJnSH"),   # il contesto di questo progetto (originwitness/vc/USCITE.md)  gitleaks:allow
    "https://www.w3.org/ns/credentials/v2": (
        "www_w3_org_ns_credentials_v2.jsonld", "l/HrjlBCNWyAX91hr6LFV2Y3heB5Tcr6IeE4/Tje8YyzYBM8IhqjHWiWpr8+ZbYU"),   # SHA-384 pubblica  gitleaks:allow
    "https://www.w3.org/ns/credentials/examples/v2": (
        "www_w3_org_ns_credentials_examples_v2.jsonld", "zNNbQTWCSUSi0bbz7dbua+RcENv7C6FvlmYJ1Y+I727HsPOHdzwELMYO9Mz68M26"),   # SHA-384 pubblica  gitleaks:allow
    "https://w3id.org/security/data-integrity/v2": (
        "w3id_org_security_data-integrity_v2.jsonld", "DuLXYmcX+LB81Em1JdXitx/icgn8meUwieAWndKUTXk/7qRSb8YLucyhzZZRI5H2"),   # SHA-384 pubblica  gitleaks:allow
    "https://w3id.org/security/multikey/v1": (
        "w3id_org_security_multikey_v1.jsonld", "D6UWQdEvuMcBsuapSSVW8l0yu0r4SpbxGAjwpiO5ckNN0YqPHxhlvGjY7gRsTlo+"),   # SHA-384 pubblica  gitleaks:allow
}
MAX_PERMUTAZIONI = 10000     # come maxPermutations di pyld 4.0 (non ancora rilasciato): difesa dai dati avvelenati
IRI = re.compile(r"[A-Za-z][A-Za-z0-9+.-]*:[^\s<>\"{}|\\^`]*")
_CACHE = {}      # classe-ok: C129 solo gli URL di CONTESTI, controllati in _carica prima di entrare
_LAVORO = threading.local()


class JsonLdNonValido(ValueError):
    pass


class PyldAssente(JsonLdNonValido):
    """Manca PyLD, o è vecchio: il documento non è giudicato."""


def _pyld():
    if sys.version_info < (3, 10):
        raise PyldAssente("l'elaborazione JSON-LD (pyld) richiede Python >= 3.10")
    try:
        from pyld import jsonld
    except ImportError:
        raise PyldAssente(f"serve il pacchetto PyLD >= {'.'.join(map(str, MINIMO_PYLD))}") from None
    try:
        from importlib.metadata import version
        testo = version("PyLD")
    except Exception:
        testo = "0"
    if tuple(int(x) for x in re.findall(r"[0-9]+", testo)[:3]) < MINIMO_PYLD:
        raise PyldAssente(f"PyLD {testo}: serve almeno {'.'.join(map(str, MINIMO_PYLD))}")
    _limita_permutazioni()
    return jsonld


def _limita_permutazioni():
    """URDNA2015 prova le permutazioni dei nodi vuoti indistinguibili: un documento costruito apposta le rende
    miliardi (dataset poisoning). Ogni permutazione passa dal contatore del thread; oltre MAX_PERMUTAZIONI, rifiuto."""
    from pyld import canon
    if getattr(canon.permutations, "_contate", False):
        return
    originale = canon.permutations

    def contate(*a, **k):
        for p in originale(*a, **k):
            _LAVORO.n = getattr(_LAVORO, "n", 0) + 1
            if _LAVORO.n > MAX_PERMUTAZIONI:
                raise JsonLdNonValido(f"canonicalizzazione oltre {MAX_PERMUTAZIONI} permutazioni (dati avvelenati?)")
            yield p
    contate._contate = True
    canon.permutations = contate


def impronte():
    """{url: SHA-384 base64} calcolate sui file: per fissare quelle che mancano e per i test."""
    out = {}
    for url, (f, _) in CONTESTI.items():
        with open(os.path.join(QUI, f), "rb") as fh:
            out[url] = base64.b64encode(hashlib.sha384(fh.read()).digest()).decode()
    return out


def _carica(url, options=None):
    if url not in CONTESTI:
        raise JsonLdNonValido(f"contesto sconosciuto {url!r}: si usano solo i contesti fissati in originwitness/vc/contesti")
    if url not in _CACHE:
        import json
        f, atteso = CONTESTI[url]
        with open(os.path.join(QUI, f), "rb") as fh:
            dati = fh.read()
        if atteso and base64.b64encode(hashlib.sha384(dati).digest()).decode() != atteso:
            raise JsonLdNonValido(f"contesto {url}: il file non ha la SHA-384 fissata")
        _CACHE[url] = json.loads(dati)
    return {"contextUrl": None, "documentUrl": url, "document": copy.deepcopy(_CACHE[url])}


def _opzioni():
    return {"documentLoader": _carica, "base": None}


def espandi(doc):
    """Espansione JSON-LD; poi ogni @type e ogni @id deve essere un IRI assoluto (un termine non definito o mappato su
    un IRI non valido è un rifiuto, come in un processore in modo «safe»)."""
    jsonld = _pyld()

    def perso(chiave):     # §DI 2.4: un termine che l'espansione scarterebbe è un rifiuto, non un dato perso in silenzio
        raise JsonLdNonValido(f"DATA_LOSS_DETECTION_ERROR: termine non definito {chiave!r}")
    try:
        e = jsonld.expand(copy.deepcopy(doc), _opzioni(), on_property_dropped=perso)
    except JsonLdNonValido:
        raise
    except Exception as ex:    # pyld solleva JsonLdError con il codice dell'errore JSON-LD
        raise JsonLdNonValido(f"JSON-LD non valido: {_motivo(ex)}") from None

    def giro(o):
        if isinstance(o, list):
            for x in o:
                giro(x)
        elif isinstance(o, dict):
            for k, v in o.items():
                if k == "@type":
                    for t in v if isinstance(v, list) else [v]:
                        if t == "@json" and "@value" in o:          # JSON-LD 1.1: un valore JSON letterale
                            continue
                        if not (isinstance(t, str) and IRI.fullmatch(t)):
                            raise JsonLdNonValido(f"@type {t!r}: non è un IRI assoluto")
                elif k == "@id":
                    if not (isinstance(v, str) and (IRI.fullmatch(v) or v.startswith("_:"))):
                        raise JsonLdNonValido(f"@id {v!r}: non è un IRI assoluto")
                elif k == "@value":                                     # un valore letterale: niente da esplorare
                    continue
                elif not k.startswith("@") and not IRI.fullmatch(k):
                    raise JsonLdNonValido(f"proprietà {k!r}: non è un IRI assoluto")
                else:
                    giro(v)
    giro(e)
    return e


VC = "https://www.w3.org/2018/credentials#"
# le proprietà che il codice legge dal JSON di una credenziale, con il loro IRI nel contesto VC 2.0
LETTE = {"id": "@id", "type": "@type", "issuer": VC + "issuer", "validFrom": VC + "validFrom",
         "validUntil": VC + "validUntil", "credentialSubject": VC + "credentialSubject",
         "credentialStatus": VC + "credentialStatus", "credentialSchema": VC + "credentialSchema",
         "relatedResource": VC + "relatedResource", "evidence": VC + "evidence", "termsOfUse": VC + "termsOfUse",
         "refreshService": VC + "refreshService"}


def fedele(doc):
    """JsonLdNonValido se il JSON che il codice legge non dice le stesse cose del grafo che la firma copre.

    Con eddsa-rdfc-2022 si firma il grafo RDF, ma periodo, emittente e stato si leggono dalle chiavi JSON: la stessa
    credenziale riscritta con la proprietà sotto il suo IRI («https://www.w3.org/2018/credentials#credentialStatus»),
    sotto un altro nome di un contesto in linea, in @included o con @reverse ha lo stesso grafo e la stessa firma, e
    il JSON non mostra più la revoca o la scadenza (misurato il 2/12/2026). Rifiuto se: una chiave della radice
    comincia con «@»; la radice non è un solo nodo; una proprietà di LETTE ha nel grafo un numero di valori diverso
    da quello sotto la sua chiave JSON; il documento usa @included, @reverse o @graph; un altro nodo ha lo stesso id
    della credenziale (le sue proprietà finirebbero sulla credenziale)."""
    for k in doc:
        if k.startswith("@") and k != "@context":
            raise JsonLdNonValido(f"chiave {k!r}: nella radice di una credenziale solo @context comincia con «@»")
    e = espandi(doc)
    if len(e) != 1 or not isinstance(e[0], dict):
        raise JsonLdNonValido("la credenziale non è un solo nodo JSON-LD")
    nodo = e[0]
    for termine, iri in LETTE.items():
        v = doc.get(termine)
        nel_json = 0 if termine not in doc else len(v) if isinstance(v, list) else 1
        g = nodo.get(iri)
        nel_grafo = 0 if iri not in nodo else len(g) if isinstance(g, list) else 1
        if nel_json != nel_grafo:
            raise JsonLdNonValido(f"{termine}: {nel_json} valori nel JSON e {nel_grafo} nel grafo firmato (proprietà "
                                  "scritta sotto un'altra chiave, o valore che l'espansione scarta)")
    mio = nodo.get("@id")

    def giro(o, radice=False):
        if isinstance(o, list):
            for x in o:
                giro(x)
        elif isinstance(o, dict) and "@value" not in o:
            if not radice and mio is not None and o.get("@id") == mio:
                raise JsonLdNonValido("un altro nodo ha lo stesso id della credenziale")
            for k, v in o.items():
                if k in ("@included", "@reverse", "@graph"):
                    raise JsonLdNonValido(f"{k} non ammesso in una credenziale")
                giro(v)
    giro(nodo, True)


def canonizza(doc, hash="sha256"):
    """N-Quads canonici RDFC-1.0 (byte UTF-8). hash: la funzione di hash di RDFC-1.0 (§4.4, parametro dell'algoritmo),
    SHA-256 o SHA-384 (suite di categoria 3); cambia solo le etichette dei nodi anonimi."""
    if hash not in ("sha256", "sha384"):
        raise JsonLdNonValido(f"hash di RDFC-1.0: sha256 o sha384, non {hash!r}")
    jsonld = _pyld()
    espandi(doc)                         # prima la ricerca dei dati persi: la forma canonica li scarterebbe
    _LAVORO.n = 0
    try:
        n = jsonld.normalize(copy.deepcopy(doc), dict(_opzioni(), algorithm="URDNA2015",
                                                     format="application/n-quads"))
        if hash != "sha256":             # pyld fissa SHA-256: si rietichetta il risultato (RDFC non dipende dalle etichette)
            from pyld.canon import URDNA2015

            class _Rdfc(URDNA2015):
                def create_hash(self):
                    return {"sha384": hashlib.sha384}[hash]()
            ds = jsonld.JsonLdProcessor.parse_nquads(n)
            for quads in ds.values():        # pyld riusa le etichette _:c14nN dell'ingresso: altro prefisso prima
                for q in quads:
                    for pos in ("subject", "object", "graph"):
                        if isinstance(q.get(pos), dict) and q[pos].get("type") == "blank node":
                            q[pos]["value"] = "_:i" + q[pos]["value"][2:]
            n = _Rdfc().main(ds, {"format": "application/n-quads"})
    except JsonLdNonValido:
        raise
    except Exception as ex:
        raise JsonLdNonValido(f"canonicalizzazione RDFC-1.0 non riuscita: {_motivo(ex)}") from None
    return n.encode("utf-8")


def _motivo(ex):
    """Il motivo nostro se c'è nella catena delle cause (pyld annida JsonLdError), altrimenti il codice JSON-LD."""
    catena, visti = [], 0
    while ex is not None and visti < 10:
        catena.append(ex)
        ex = getattr(ex, "cause", None) or ex.__cause__ or ex.__context__
        visti += 1
    for e in catena:
        if isinstance(e, JsonLdNonValido):
            return str(e)
    for e in catena:
        if getattr(e, "code", None):
            return f"{e.code} ({type(e).__name__})"
    return "errore del processore JSON-LD"
