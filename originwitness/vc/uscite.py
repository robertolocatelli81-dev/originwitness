"""Le uscite di questo progetto come credenziali VC 2.0 (specifica: originwitness/vc/USCITE.md).

- ricevuta white list (originwitness/legalita/white_list.py)    → WhiteListReceiptCredential, soggetto WhiteListReceipt;
- fascicolo del fornitore (fascicolo/)          → SupplierDossierCredential, soggetto SupplierDossier;
- scheda di conservazione (originwitness/bilancio/conserva.py)  → RetentionRecordCredential, soggetto RetentionRecord;
- equivalenza, protocollo e gara (originwitness/legalita/)       → gli altri tre tipi di TIPI.

Il documento d'origine entra intero come valore JSON (@json) in credentialSubject.documento, salvo il fascicolo, che
può pesare centinaia di MB: di lui entrano impresa, data, esiti per tipo, registro e l'impronta del file. La verifica
ricontrolla il documento con il suo modulo e l'impronta: la credenziale non dice niente che il documento non dica."""
import hashlib
import re

from originwitness.base import identificativi, registro
from originwitness.base._nucleo.canonical import canonical_json_jcs
from originwitness.bilancio import conserva
from originwitness.legalita import equivalenza, ocds, protocolli, white_list

from . import credenziale, firma, jsonld

CONTESTO = "https://robertolocatelli81-dev.github.io/originwitness/contesti/originwitness-v0.1.jsonld"
TIPI = {"ricevuta": ("WhiteListReceiptCredential", "WhiteListReceipt"),
        "equivalenza": ("AntimafiaEquivalenceCredential", "AntimafiaEquivalence"),
        "protocollo": ("LegalityProtocolCredential", "LegalityProtocol"),
        "ocds": ("ProcurementLinkCredential", "ProcurementLink"),
        "fascicolo": ("SupplierDossierCredential", "SupplierDossier"),
        "conservazione": ("RetentionRecordCredential", "RetentionRecord")}


class UscitaNonValida(ValueError):
    pass


def _sri():
    """Il digest SRI del nostro contesto: quello fissato nella lista chiusa di originwitness/vc/jsonld.py."""
    return "sha384-" + jsonld.CONTESTI[CONTESTO][1]


def _soggetto(tipo, documento):
    """(credentialSubject, impronta) dal documento d'origine, dopo averlo controllato con il suo modulo."""
    try:
        if tipo == "ricevuta":
            r = white_list.controlla(documento)
            return {"type": "WhiteListReceipt", "formato": r["formato"], "esito": r["esito"],
                    "impronta": white_list.impronta(r), "documento": r}
        if tipo == "equivalenza":
            s = equivalenza.controlla(documento)
            return {"type": "AntimafiaEquivalence", "formato": s["formato"], "esito": s["esito"], "validoFino": s["fino"],
                    "impronta": equivalenza.impronta(s), "documento": s}
        if tipo == "protocollo":
            s = protocolli.controlla(documento)
            return {"type": "LegalityProtocol", "formato": s["formato"], "impronta": protocolli.impronta(s),
                    "documento": s}
        if tipo == "ocds":
            s = ocds.controlla(documento)
            return {"type": "ProcurementLink", "formato": s["formato"], "impronta": ocds.impronta(s), "documento": s}
        if tipo == "conservazione":
            s = conserva.controlla(documento)
            return {"type": "RetentionRecord", "formato": s["formato"], "conservaFinoAl": s["conserva_fino_al"],
                    "impronta": conserva.impronta(s), "documento": s}
    except (white_list.RicevutaNonValida, conserva.SchedaNonValida, equivalenza.EquivalenzaNonValida,
            protocolli.ProtocolloNonValido, ocds.OcdsNonValido) as e:
        raise UscitaNonValida(f"{tipo}: {e}") from None
    if tipo == "fascicolo":
        from originwitness import fascicolo
        if not isinstance(documento, bytes):
            raise UscitaNonValida("fascicolo: i byte del file")
        try:
            f = fascicolo.verifica(documento)
        except fascicolo.FascicoloNonValido as e:
            raise UscitaNonValida(f"fascicolo: {e}") from None
        return {"type": "SupplierDossier", "formato": f["formato"], "impresa": f["impresa"], "validoAl": f["valido_al"],
                "perTipo": f["per_tipo"], "impronta": hashlib.sha256(documento).hexdigest(),
                "documento": {k: f[k] for k in ("registrato_entro", "registro")}}
    raise UscitaNonValida(f"tipo: uno di {sorted(TIPI)}")


def credenziale_di(tipo, documento, seme, id_credenziale, valida_dal, stato=(), cryptosuite=None, altri=()):
    """La credenziale firmata. stato: voci BitstringStatusListEntry (vc.stato.voce). cryptosuite: in mancanza, la jcs
    dell'algoritmo del segreto. altri: segreti di altre chiavi dello stesso emittente, ognuno aggiunge una prova
    all'insieme con la stessa forma canonica (credenziale ibrida: Ed25519 più ML-DSA o SLH-DSA). L'issuer è la
    did:key del primo segreto."""
    sogg = _soggetto(tipo, documento)
    if len({firma.did_key(s) for s in (seme, *altri)}) != 1 + len(altri):
        raise UscitaNonValida("altri: chiavi diverse da quella dell'emittente e tra loro")
    c = {"@context": [credenziale.CONTESTO, CONTESTO], "id": id_credenziale,
         "type": ["VerifiableCredential", TIPI[tipo][0]], "issuer": firma.did_key(seme), "validFrom": valida_dal,
         "credentialSubject": sogg, "relatedResource": [{"id": CONTESTO, "digestSRI": _sri()}]}
    if tipo == "equivalenza":       # la credenziale non vale oltre la scadenza dell'iscrizione (originwitness/vc/USCITE.md, §1)
        c["validUntil"] = equivalenza.fine_giorno_utc(sogg["validoFino"])
    if stato:
        c["credentialStatus"] = list(stato)
    credenziale.controlla(c, periodo=False)
    c = firma.firma(c, seme, cryptosuite=cryptosuite)
    forma = c["proof"]["cryptosuite"].split("-")[1]
    for s in altri:
        c = firma.firma(c, s, cryptosuite=firma.suite(firma._segreto(s)[0], forma), aggiungi=True)
    return c


def _forma_fascicolo(s):
    """Senza il file del fascicolo il soggetto non si può ricostruire: se ne controlla almeno la forma chiusa."""
    from originwitness import fascicolo
    d = s.get("documento") if isinstance(s, dict) else None
    i = d.get("registro") if isinstance(d, dict) else None
    esa = white_list.ESA
    nome = fascicolo.FORMATO.partition("/")[0] + "/"
    if isinstance(s, dict) and isinstance(s.get("formato"), str) and s["formato"].startswith(nome) and s["formato"] != fascicolo.FORMATO:
        # lo stesso motivo che dà fascicolo.verifica: chi ha solo la credenziale deve sapere con che cosa verificarla
        raise UscitaNonValida(f"fascicolo: formato: {fascicolo.FORMATO} (uno 0.2 si verifica con la versione 0.2.0 di questo progetto)")
    if not (isinstance(s, dict) and set(s) == {"type", "formato", "impresa", "validoAl", "perTipo", "impronta",
                                               "documento"}
            and s["type"] == "SupplierDossier" and s["formato"] == fascicolo.FORMATO
            and isinstance(s["impresa"], dict) and set(s["impresa"]) == {"schema", "valore"}
            and identificativi.controlla(s["impresa"]["schema"], s["impresa"]["valore"]) is None
            and isinstance(s["validoAl"], str) and registro.DATA.fullmatch(s["validoAl"])
            and isinstance(s["perTipo"], dict) and set(s["perTipo"]) == set(registro.TIPI_ATTESTAZIONE)
            and all(isinstance(v, str) and v in fascicolo.PER_TIPO for v in s["perTipo"].values())
            and isinstance(s["impronta"], str) and esa.fullmatch(s["impronta"])
            and isinstance(d, dict) and set(d) == {"registrato_entro", "registro"}
            and registro._istante_vero(d["registrato_entro"])
            and isinstance(i, dict) and set(i) == {"sha256", "eventi", "ultimo_hash"}
            and all(isinstance(i[k], str) and esa.fullmatch(i[k]) for k in ("sha256", "ultimo_hash"))
            and type(i["eventi"]) is int and i["eventi"] >= 1):
        raise UscitaNonValida("fascicolo: il soggetto non ha la forma che un fascicolo dà")


DID_KEY = re.compile(r"did:key:(z[1-9A-HJ-NP-Za-km-z]+|u[A-Za-z0-9_-]+)")


def verifica(c, carica=None, documento_fascicolo=None, adesso=None, emittenti=None, lista_non_prima=None,
             firmatari=None):
    """Verifica completa (forma, firma dell'emittente dichiarato, stato in una lista dello stesso emittente) e poi il
    contenuto: tipo nostro, contesto con il digest giusto e il documento ricontrollato. → dict come
    credenziale.verifica, con "tipo" ed "emittente" (la did:key che ha firmato: una did:key la crea chiunque, quindi
    «valida» non dice DI CHI è la chiave). emittenti: le did:key di cui chi verifica si fida; se date, un altro
    emittente è un rifiuto. firmatari: did:key che DEVONO avere ognuna una prova valida (credenziale ibrida: senza,
    chi toglie la prova post-quantistica lascia una credenziale che vale ancora con la sola Ed25519); l'esito porta
    sempre "firmatari", le did:key delle prove verificate; anche ogni lista di stato deve allora avere una prova valida
    di ognuno (altrimenti chi falsifica la sola Ed25519 toglie una revoca con una lista sua). lista_non_prima: vedi credenziale.verifica. Per il fascicolo "fascicolo" dice se il
    soggetto è stato confrontato con il file («confrontato») o se ne è stata controllata solo la forma
    («non_confrontato»: gli esiti per tipo sono allora solo ciò che l'emittente ha firmato)."""
    if emittenti is not None:
        emittenti = set(emittenti)
        if not emittenti or not all(isinstance(e, str) and DID_KEY.fullmatch(e) for e in emittenti):
            raise UscitaNonValida("emittenti: una o più did:key")
    if firmatari is not None:
        firmatari = set(firmatari)
        if not firmatari or not all(isinstance(e, str) and DID_KEY.fullmatch(e) for e in firmatari):
            raise UscitaNonValida("firmatari: una o più did:key")
    r = credenziale.verifica(c, carica, adesso, emittente_firma=True, lista_non_prima=lista_non_prima,
                             firmatari=firmatari)
    pq = firma.post_quantistica(c, adesso, firmatari)
    tipi = credenziale.tipi(c)
    tipo = next((t for t, (vc, _) in TIPI.items() if vc in tipi), None)
    if not r["verified"]:
        return {"verified": False, "errors": r["errors"], "status": r["status"], "tipo": tipo, "emittente": None,
                "firmatari": [], "post_quantistica": pq}
    chi = credenziale.emittente(c)
    extra = {"fascicolo": "non_confrontato" if documento_fascicolo is None else "confrontato"} \
        if tipo == "fascicolo" else {}
    errori = []
    hanno_firmato = sorted({m.split("#")[0] for m in r["metodi"]})
    for f in sorted((firmatari or set()) - set(hanno_firmato)):
        errori.append(f"firmatario {f}: nessuna prova valida con questa chiave")
    if emittenti is not None and chi not in emittenti:
        errori.append(f"emittente {chi}: non è tra quelli di cui chi verifica si fida")
    if tipo is None or c.get("@context") != [credenziale.CONTESTO, CONTESTO]:
        errori.append(f"non è una credenziale di questo progetto (@context e type: uno di {sorted(TIPI)})")
    elif c.get("relatedResource") != [{"id": CONTESTO, "digestSRI": _sri()}]:
        errori.append("relatedResource: il digest del contesto non è quello del file")
    else:
        s = c["credentialSubject"]
        try:
            if tipo == "fascicolo":
                if documento_fascicolo is None:
                    _forma_fascicolo(s)
                elif s != _soggetto("fascicolo", documento_fascicolo):
                    errori.append("il fascicolo dato non è quello della credenziale")
            elif s != _soggetto(tipo, s.get("documento") if isinstance(s, dict) else None):
                errori.append("credentialSubject: non è quello che il documento dà")
            elif tipo == "equivalenza" and c.get("validUntil") != equivalenza.fine_giorno_utc(s["validoFino"]):
                errori.append("validUntil: la fine del giorno di scadenza dell'iscrizione, ora italiana")
        except UscitaNonValida as e:
            errori.append(str(e))
    return {"verified": not errori, "errors": errori, "status": r["status"], "tipo": tipo, "emittente": chi,
            "firmatari": hanno_firmato, "post_quantistica": pq, "non_valutati": r["non_valutati"], **extra}


def impronta_credenziale(c):
    """SHA-256 del JSON canonico della credenziale firmata: per le marche del tempo."""
    return hashlib.sha256(canonical_json_jcs(c)).hexdigest()
