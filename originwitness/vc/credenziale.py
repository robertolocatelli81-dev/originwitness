"""Verifiable Credentials Data Model v2.0 (Raccomandazione W3C del 15/05/2025, letta il 02/12/2026; nessun erratum
registrato): controllo della forma di una credenziale e di una presentazione, periodo di validità, e verifica
completa (prove delle suite di vc.firma, anche post-quantistiche + stato nella Bitstring Status List).

Qui non si fa elaborazione JSON-LD: si controllano le regole del modello (§4) sulla forma JSON. Il contesto di base
dà a ogni termine non definito un IRI «issuer-dependent» (@vocab): è il modello stesso a permetterlo."""
import base64
import re
from datetime import datetime, timezone
from urllib.parse import urlsplit

from . import firma

CONTESTO = "https://www.w3.org/ns/credentials/v2"
# dateTimeStamp di XML Schema: data e ora CON il fuso (§4.9: validFrom e validUntil)
DATA_ORA_FUSO = re.compile(r"-?[0-9]{4,}-(0[1-9]|1[0-2])-(0[1-9]|[12][0-9]|3[01])T([01][0-9]|2[0-3]):[0-5][0-9]:"
                           r"[0-5][0-9](\.[0-9]+)?(Z|[+-]((0[0-9]|1[0-3]):[0-5][0-9]|14:00))")


class CredenzialeNonValida(ValueError):
    pass


def e_url(v):
    """Un URL (RFC 3986) con schema: http(s), urn, did, data e gli altri."""
    if not isinstance(v, str) or not v or any(c.isspace() for c in v):
        return False
    try:
        p = urlsplit(v)
    except ValueError:
        return False
    return bool(re.fullmatch(r"[A-Za-z][A-Za-z0-9+.-]*", p.scheme or "")) and len(v) > len(p.scheme) + 1


def tipi(o):
    t = o.get("type") if isinstance(o, dict) else None
    return [t] if isinstance(t, str) else t if isinstance(t, list) else []


def _tipo(o, richiesto, dove):
    t = o.get("type")
    if not (isinstance(t, str) or (isinstance(t, list) and t and all(isinstance(x, str) and x for x in t))):
        raise CredenzialeNonValida(f"{dove}.type: testo o elenco di testi")
    if richiesto and richiesto not in tipi(o):
        raise CredenzialeNonValida(f"{dove}.type: deve contenere {richiesto}")


def _contesto(o, dove):
    c = o.get("@context")
    if not isinstance(c, list) or not c or c[0] != CONTESTO:
        raise CredenzialeNonValida(f"{dove}.@context: elenco che comincia con {CONTESTO}")
    for x in c[1:]:
        if not (e_url(x) or isinstance(x, dict)):
            raise CredenzialeNonValida(f"{dove}.@context: URL o oggetti")


def _testo_lingua(v, dove):
    """name e description (§4.6): testo, oggetto valore-lingua o elenco di questi."""
    for x in v if isinstance(v, list) else [v]:
        if isinstance(x, str):
            continue
        if not (isinstance(x, dict) and isinstance(x.get("@value"), str) and set(x) <= {"@value", "@language",
                                                                                         "@direction"}):
            raise CredenzialeNonValida(f"{dove}: testo o {{@value, @language, @direction}}")


def _oggetti_con_tipo(v, dove, id_obbligatorio):
    for x in v if isinstance(v, list) else [v]:
        if not isinstance(x, dict):
            raise CredenzialeNonValida(f"{dove}: oggetto o elenco di oggetti")
        _tipo(x, None, dove)
        if (id_obbligatorio or "id" in x) and not e_url(x.get("id")):
            raise CredenzialeNonValida(f"{dove}.id: URL")


def _istante(v, dove):
    if not (isinstance(v, str) and DATA_ORA_FUSO.fullmatch(v)):
        raise CredenzialeNonValida(f"{dove}: dateTimeStamp di XML Schema (con il fuso)")
    t = re.sub(r"\.([0-9]+)", lambda m: "." + (m.group(1) + "00000")[:6], v.replace("Z", "+00:00"))
    try:
        return datetime.fromisoformat(t).astimezone(timezone.utc)
    except (ValueError, OverflowError):      # OverflowError: anno 0001 o 9999 portato fuori da 1..9999 dal fuso
        raise CredenzialeNonValida(f"{dove}: data inesistente") from None


def controlla(c, adesso=None, periodo=True):
    """La credenziale se la forma è quella del modello (§4) e, con periodo, oggi è nel periodo di validità (chi
    emette può firmare una credenziale che varrà dopo: periodo=False)."""
    if not isinstance(c, dict):
        raise CredenzialeNonValida("la credenziale è un oggetto")
    _contesto(c, "credenziale")
    if "id" in c and not e_url(c["id"]):
        raise CredenzialeNonValida("id: URL")
    _tipo(c, "VerifiableCredential", "credenziale")
    for k in ("name", "description"):
        if k in c:
            _testo_lingua(c[k], k)
    em = c.get("issuer")
    if not (e_url(em) or (isinstance(em, dict) and e_url(em.get("id")))):
        raise CredenzialeNonValida("issuer: URL o oggetto con id URL")
    if isinstance(em, dict):
        for k in ("name", "description"):
            if k in em:
                _testo_lingua(em[k], f"issuer.{k}")
    s = c.get("credentialSubject")
    soggetti = s if isinstance(s, list) else [s]
    if not soggetti or not all(isinstance(x, dict) and x for x in soggetti):
        raise CredenzialeNonValida("credentialSubject: oggetto non vuoto o elenco di oggetti non vuoti")
    for x in soggetti:
        if "id" in x and not e_url(x["id"]):
            raise CredenzialeNonValida("credentialSubject.id: URL")
    dal = _istante(c["validFrom"], "validFrom") if "validFrom" in c else None
    fino = _istante(c["validUntil"], "validUntil") if "validUntil" in c else None
    if dal and fino and fino < dal:
        raise CredenzialeNonValida("validUntil prima di validFrom")
    t = adesso or datetime.now(timezone.utc)
    if periodo and dal and t < dal:
        raise CredenzialeNonValida("non ancora valida (validFrom)")
    if periodo and fino and t > fino:
        raise CredenzialeNonValida("scaduta (validUntil)")
    for k, idob in (("credentialStatus", False), ("credentialSchema", True), ("evidence", False),
                    ("termsOfUse", False), ("refreshService", False)):
        if k in c:
            _oggetti_con_tipo(c[k], k, idob)
    if "relatedResource" in c:
        _risorse(c["relatedResource"])
    _jsonld(c, fedele=True)
    return c


def _jsonld(o, fedele=False):
    """Il documento deve essere JSON-LD valido con i soli contesti fissati (§6.1: le regole JSON-LD valgono); per una
    credenziale (fedele) il JSON letto deve anche dire le stesse cose del grafo firmato (jsonld.fedele)."""
    from . import jsonld
    try:
        senza = {k: v for k, v in o.items() if k != "proof"}
        (jsonld.fedele if fedele else jsonld.espandi)(senza)
    except jsonld.JsonLdNonValido as e:
        raise CredenzialeNonValida(str(e)) from None


SRI = re.compile(r"(sha256|sha384|sha512)-([A-Za-z0-9+/]+={0,2})")
MULTIHASH = {0x12: 32, 0x13: 64, 0x20: 48, 0x16: 32, 0x15: 48, 0x14: 64}   # sha2-256/512/384, sha3-256/384/512


def _digest_multibase(v):
    try:
        if v.startswith("u"):
            d = firma.da_b64url(v)
        elif v.startswith("z"):
            d = firma.da_b58(v[1:])
        else:
            return False
    except ValueError:
        return False
    return len(d) >= 2 and MULTIHASH.get(d[0]) == d[1] == len(d) - 2


def _risorse(v):
    """relatedResource (§5.3): uno o più oggetti con id unico e almeno un digestSRI o digestMultibase validi."""
    visti = set()
    if v == []:
        raise CredenzialeNonValida("relatedResource: almeno un oggetto")
    for x in v if isinstance(v, list) else [v]:
        if not isinstance(x, dict) or not e_url(x.get("id")) or x["id"] in visti:
            raise CredenzialeNonValida("relatedResource: oggetti con id URL unico")
        visti.add(x["id"])
        # un elenco vuoto non è un digest: «digestSRI: []» passava
        if [] in (x.get("digestSRI"), x.get("digestMultibase")) or ("digestSRI" not in x and "digestMultibase" not in x):
            raise CredenzialeNonValida("relatedResource: almeno digestSRI o digestMultibase")
        for d in x.get("digestSRI", []) if isinstance(x.get("digestSRI"), list) else [x.get("digestSRI")] \
                if "digestSRI" in x else []:
            m = SRI.fullmatch(d) if isinstance(d, str) else None
            try:
                b = base64.b64decode(m.group(2) + "=" * (-len(m.group(2)) % 4)) if m else b""
                # una sola grafia dei byte (il riempimento può mancare, come in SRI)
                lungo = len(b) if m and base64.b64encode(b).decode().rstrip("=") == m.group(2).rstrip("=") else None
            except ValueError:               # binascii.Error: base64 di lunghezza impossibile
                lungo = None
            if lungo is None or lungo != {"sha256": 32, "sha384": 48, "sha512": 64}[m.group(1)]:
                raise CredenzialeNonValida("relatedResource.digestSRI: algoritmo-base64 di SRI (sha256/384/512)")
        for d in x.get("digestMultibase", []) if isinstance(x.get("digestMultibase"), list) else \
                [x.get("digestMultibase")] if "digestMultibase" in x else []:
            if not (isinstance(d, str) and _digest_multibase(d)):
                raise CredenzialeNonValida("relatedResource.digestMultibase: multihash in multibase")
        if "mediaType" in x and not (isinstance(x["mediaType"], str) and re.fullmatch(
                r"[A-Za-z0-9][A-Za-z0-9!#$&^_.+-]*/[A-Za-z0-9][A-Za-z0-9!#$&^_.+-]*", x["mediaType"])):
            raise CredenzialeNonValida("relatedResource.mediaType: tipo/sottotipo")


def emittente(c):
    """L'identificativo dell'emittente (issuer o issuer.id) di una credenziale già controllata."""
    return c["issuer"]["id"] if isinstance(c["issuer"], dict) else c["issuer"]


def firmata_dall_emittente(c, metodi):
    """CredenzialeNonValida se tra le prove verificate (i loro verificationMethod) non ce n'è una fatta con la did:key
    che la credenziale dichiara come issuer: senza questo legame chiunque firma a nome di un altro."""
    if emittente(c) not in {m.split("#")[0] for m in metodi}:
        raise CredenzialeNonValida("issuer: nessuna prova è fatta con la chiave dell'emittente dichiarato")


NON_VALUTATI = ("credentialSchema", "evidence", "refreshService", "termsOfUse")


def verifica(c, carica=None, adesso=None, emittente_firma=False, lista_non_prima=None, firmatari=None):
    """Verifica completa: forma, prove (le suite di firma.SUITE) e ogni voce BitstringStatusListEntry (se
    carica è dato). Ritorna {"verified": bool, "errors": [...], "status": [...], "metodi": [...],
    "non_valutati": [...]}: non_valutati nomina ciò che la credenziale porta e qui si controlla solo nella forma, e la
    decisione resta a chi verifica (NON_VALUTATI); metodi sono i
    verificationMethod delle prove verificate (VC Data Model 2.0 §7.1: chi verifica riceve il controllore della chiave).
    Il modello ammette un issuer che non è la did:key della prova (l'esempio della Raccomandazione EdDSA): qui
    «verified» dice allora solo che QUELLA chiave ha firmato, e chi chiama confronta metodi con gli emittenti di cui si
    fida. Con emittente_firma=True (le credenziali di questo progetto) l'issuer deve essere la did:key di una prova, e
    la lista di stato deve essere emessa e firmata dallo stesso emittente. lista_non_prima: il validFrom minimo di una
    lista di stato (una lista vecchia, di prima di una revoca, ha una firma valida); ogni esito in "status" porta
    "lista_valida_dal". firmatari: did:key che devono avere ognuna una prova valida su ogni lista di stato."""
    from . import stato
    errori, esiti, metodi = [], [], []
    try:
        controlla(c, adesso)
    except CredenzialeNonValida as e:
        errori.append(str(e))
    try:      # anche dopo un errore di forma: una firma falsa si dice sempre, non la copre il primo motivo trovato
        metodi = firma.verifica(c, adesso=adesso)
        if emittente_firma and not errori:
            firmata_dall_emittente(c, metodi)
    except (CredenzialeNonValida, firma.ProvaNonValida) as e:
        errori.append(str(e))
    if not errori and "credentialStatus" in c:
        for v in c["credentialStatus"] if isinstance(c["credentialStatus"], list) else [c["credentialStatus"]]:
            if v.get("type") != "BitstringStatusListEntry":
                errori.append(f"credentialStatus: tipo {v.get('type')!r} non supportato")
                continue
            if carica is None:
                errori.append("credentialStatus: stato non controllato (nessun modo di leggere la lista)")
                continue
            try:
                r = stato.valida(v, carica, adesso, emittente(c) if emittente_firma else None, lista_non_prima,
                                 firmatari)
            except stato.StatoNonValido as e:
                errori.append(str(e))
                continue
            esiti.append(r)
            if not r["valid"] and v["statusPurpose"] in ("revocation", "suspension"):
                errori.append(f"credenziale con stato {v['statusPurpose']}")
    return {"verified": not errori, "errors": errori, "status": esiti, "metodi": metodi,
            "non_valutati": [k for k in NON_VALUTATI if isinstance(c, dict) and k in c]}


def controlla_presentazione(p):
    if not isinstance(p, dict):
        raise CredenzialeNonValida("la presentazione è un oggetto")
    _contesto(p, "presentazione")
    if "id" in p and not e_url(p["id"]):
        raise CredenzialeNonValida("id: URL")
    _tipo(p, "VerifiablePresentation", "presentazione")
    if "holder" in p and not (e_url(p["holder"]) or (isinstance(p["holder"], dict) and e_url(p["holder"].get("id")))):
        raise CredenzialeNonValida("holder: URL o oggetto con id URL")
    vcs = p.get("verifiableCredential", [])
    if not isinstance(vcs, (list, dict)) or not all(isinstance(x, dict) for x in (vcs if isinstance(vcs, list)
                                                                                     else [vcs])):
        raise CredenzialeNonValida("verifiableCredential: oggetti (credenziali), non numeri, testi o URL")
    _jsonld(p)
    return p
