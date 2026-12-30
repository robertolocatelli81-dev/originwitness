"""Bitstring Status List v1.0 (Raccomandazione W3C del 15/05/2025, letta il 02/12/2026; nessun erratum registrato).

- §2.2: encodedList = multibase base64url senza riempimento («u») della stringa di bit compressa GZIP; almeno 16 KB
  (131 072 bit); l'indice 0 è il bit più a sinistra (il più significativo del primo byte, §7.1);
- §3.2 algoritmo di validazione con gli errori di §3.5; §2.1 statusListIndex in base 10, statusSize (predefinito 1),
  statusMessage obbligatorio se statusSize > 1.
Qui in più, per sicurezza: la lista espansa al più MAX_BIT (un gzip piccolo non diventa gigabyte in memoria)."""
import gzip
import re
import secrets
import zlib

from . import credenziale, firma

MIN_BIT = 131072
MAX_BIT = 8 * 16 * 1024 * 1024            # 16 MiB espansi
SCOPI = ("refresh", "revocation", "suspension", "message")
INDICE = re.compile(r"0|[1-9][0-9]*")


class StatoNonValido(ValueError):
    """Con codice: MALFORMED_VALUE_ERROR, STATUS_RETRIEVAL_ERROR, STATUS_VERIFICATION_ERROR, STATUS_LIST_LENGTH_ERROR,
    RANGE_ERROR (§3.5)."""
    def __init__(self, codice, motivo):
        super().__init__(f"{codice}: {motivo}")
        self.codice = codice


def codifica(bits):
    """bytearray della lista → encodedList (GZIP con data a zero: stessa lista, stessi byte)."""
    if not isinstance(bits, (bytes, bytearray)) or len(bits) * 8 < MIN_BIT or len(bits) * 8 > MAX_BIT:
        raise StatoNonValido("MALFORMED_VALUE_ERROR", f"lista da {MIN_BIT} a {MAX_BIT} bit")
    return firma.multibase_b64url(gzip.compress(bytes(bits), mtime=0))


def espandi(encoded):
    """Algoritmo di espansione (§3.4), con il limite MAX_BIT."""
    try:
        compressa = firma.da_b64url(encoded)
    except ValueError as e:
        raise StatoNonValido("MALFORMED_VALUE_ERROR", f"encodedList: {e}") from None
    try:
        d = zlib.decompressobj(16 + zlib.MAX_WBITS)
        bits = d.decompress(compressa, MAX_BIT // 8 + 1)
    except (ValueError, zlib.error) as e:
        raise StatoNonValido("MALFORMED_VALUE_ERROR", f"encodedList: non è GZIP ({type(e).__name__})") from None
    if len(bits) > MAX_BIT // 8:
        raise StatoNonValido("MALFORMED_VALUE_ERROR", f"encodedList: oltre {MAX_BIT} bit espansi")
    if not d.eof or d.unused_data:
        raise StatoNonValido("MALFORMED_VALUE_ERROR", "encodedList: GZIP incompleto o con byte in più")
    return bits


def leggi_bit(bits, inizio, quanti):
    v = 0
    for i in range(inizio, inizio + quanti):
        v = (v << 1) | ((bits[i // 8] >> (7 - i % 8)) & 1)
    return v


def scrivi_bit(bits, inizio, quanti, valore):
    for k, i in enumerate(range(inizio, inizio + quanti)):
        b = (valore >> (quanti - 1 - k)) & 1
        bits[i // 8] = (bits[i // 8] & ~(1 << (7 - i % 8))) | (b << (7 - i % 8))


def indice_libero(usati, n_bit=MIN_BIT, dimensione=1):
    """Indice a caso tra quelli liberi (§2.1: SHOULD assign indexes randomly)."""
    posti = n_bit // dimensione
    if len(usati) >= posti:
        raise StatoNonValido("RANGE_ERROR", "lista piena")
    while True:
        i = secrets.randbelow(posti)
        if i not in usati:
            return i


def voce(scopo, indice, url_lista, id_voce=None, dimensione=1, messaggi=None):
    """BitstringStatusListEntry (§2.1)."""
    if scopo not in SCOPI or type(indice) is not int or indice < 0:
        raise StatoNonValido("MALFORMED_VALUE_ERROR", f"scopo uno di {SCOPI}, indice intero >= 0")
    v = {"type": "BitstringStatusListEntry", "statusPurpose": scopo, "statusListIndex": str(indice),
         "statusListCredential": url_lista}
    if id_voce is not None:
        v["id"] = id_voce
    if dimensione != 1 or messaggi is not None:
        v["statusSize"], v["statusMessage"] = dimensione, messaggi
    _voce(v)
    return v


def credenziale_lista(id_lista, emittente, scopo, bits, valida_dal, valida_fino=None):
    """BitstringStatusListCredential senza prova (§2.2)."""
    c = {"@context": [credenziale.CONTESTO], "id": id_lista, "type": ["VerifiableCredential",
         "BitstringStatusListCredential"], "issuer": emittente, "validFrom": valida_dal,
         "credentialSubject": {"id": id_lista + "#list", "type": "BitstringStatusList", "statusPurpose": scopo,
                               "encodedList": codifica(bits)}}
    if valida_fino is not None:
        c["validUntil"] = valida_fino
    return c


def _voce(v):
    if not isinstance(v, dict) or v.get("type") != "BitstringStatusListEntry":
        raise StatoNonValido("MALFORMED_VALUE_ERROR", "type: BitstringStatusListEntry")
    if not isinstance(v.get("statusPurpose"), str):
        raise StatoNonValido("MALFORMED_VALUE_ERROR", "statusPurpose: testo")
    if not (isinstance(v.get("statusListIndex"), str) and INDICE.fullmatch(v["statusListIndex"])):
        raise StatoNonValido("MALFORMED_VALUE_ERROR", "statusListIndex: intero >= 0 in base 10, come testo")
    if not credenziale.e_url(v.get("statusListCredential")):
        raise StatoNonValido("MALFORMED_VALUE_ERROR", "statusListCredential: URL")
    if "id" in v and (not credenziale.e_url(v["id"]) or v["id"] == v["statusListCredential"]):
        raise StatoNonValido("MALFORMED_VALUE_ERROR", "id: URL, diverso da quello della lista")
    size = v.get("statusSize", 1)
    if type(size) is not int or size < 1 or size > 8:
        raise StatoNonValido("MALFORMED_VALUE_ERROR", "statusSize: intero da 1 a 8")
    msg = v.get("statusMessage")
    if size > 1 and msg is None:
        raise StatoNonValido("MALFORMED_VALUE_ERROR", "statusMessage: obbligatorio con statusSize > 1")
    if msg is not None:
        if not isinstance(msg, list) or len(msg) != 2 ** size or not all(
                isinstance(m, dict) and isinstance(m.get("status"), str) and isinstance(m.get("message"), str)
                for m in msg):
            raise StatoNonValido("MALFORMED_VALUE_ERROR", f"statusMessage: {2 ** size} oggetti {{status, message}}")
    return size


def valida(voce_stato, carica, adesso=None, emittente=None, non_prima=None, firmatari=None):
    """Algoritmo di validazione (§3.2) di una voce. carica(url) → la credenziale della lista (dict) o eccezione.
    emittente: se dato, la lista deve dichiararlo come issuer ed essere firmata con la sua chiave (senza, una lista
    firmata da chiunque toglie una revoca). non_prima (dateTimeStamp): la lista deve avere un validFrom non precedente
    (chi presenta la credenziale può dare una lista vecchia, di prima della revoca: la firma è la stessa).
    firmatari: did:key che devono avere ognuna una prova valida sulla lista (credenziale ibrida).
    Ritorna {"status", "purpose", "valid", "lista_valida_dal"[, "message"]}."""
    size = _voce(voce_stato)
    scopo = voce_stato["statusPurpose"]
    try:
        lista = carica(voce_stato["statusListCredential"])
    except Exception as e:
        raise StatoNonValido("STATUS_RETRIEVAL_ERROR", f"lista non ottenuta ({type(e).__name__})") from None
    try:
        credenziale.controlla(lista, adesso)
        metodi = firma.verifica(lista, adesso=adesso)
        if emittente is not None:
            if credenziale.emittente(lista) != emittente:
                raise credenziale.CredenzialeNonValida("issuer: la lista non è dell'emittente della credenziale")
            credenziale.firmata_dall_emittente(lista, metodi)
        for f in sorted(set(firmatari or ()) - {m.split("#")[0] for m in metodi}):
            raise credenziale.CredenzialeNonValida(f"firmatario {f}: nessuna prova valida con questa chiave")
        if non_prima is not None and ("validFrom" not in lista or credenziale._istante(lista["validFrom"], "validFrom")
                                      < credenziale._istante(non_prima, "non_prima")):
            raise credenziale.CredenzialeNonValida(f"lista di stato più vecchia di {non_prima} (validFrom "
                                                   f"{lista.get('validFrom')!r})")
    except (credenziale.CredenzialeNonValida, firma.ProvaNonValida) as e:
        raise StatoNonValido("STATUS_VERIFICATION_ERROR", f"credenziale della lista: {e}") from None
    if "BitstringStatusListCredential" not in credenziale.tipi(lista):
        raise StatoNonValido("STATUS_VERIFICATION_ERROR", "la lista non è una BitstringStatusListCredential")
    sogg = lista["credentialSubject"]
    if not isinstance(sogg, dict) or sogg.get("type") != "BitstringStatusList":
        raise StatoNonValido("MALFORMED_VALUE_ERROR", "credentialSubject.type: BitstringStatusList")
    scopi = sogg.get("statusPurpose")
    scopi = [scopi] if isinstance(scopi, str) else scopi
    if not isinstance(scopi, list) or not scopi or not all(isinstance(s, str) for s in scopi):
        raise StatoNonValido("MALFORMED_VALUE_ERROR", "credentialSubject.statusPurpose: uno o più testi")
    if scopo not in scopi:
        raise StatoNonValido("STATUS_VERIFICATION_ERROR", f"statusPurpose {scopo!r} non è tra quelli della lista")
    bits = espandi(sogg.get("encodedList"))
    if len(bits) * 8 // size < MIN_BIT:
        raise StatoNonValido("STATUS_LIST_LENGTH_ERROR", f"meno di {MIN_BIT} voci")
    # oltre 18 cifre l'indice è fuori da ogni lista ammessa (MAX_BIT), e int() di Python rifiuta oltre 4300 cifre
    inizio = int(voce_stato["statusListIndex"]) * size if len(voce_stato["statusListIndex"]) <= 18 else len(bits) * 8
    if inizio + size > len(bits) * 8:
        raise StatoNonValido("RANGE_ERROR", "statusListIndex fuori dalla lista")
    status = leggi_bit(bits, inizio, size)
    r = {"status": status, "purpose": scopo, "valid": status == 0, "lista_valida_dal": lista.get("validFrom")}
    if scopo == "message":
        msg = voce_stato.get("statusMessage")
        cercato = hex(status)
        r["message"] = next((m["message"] for m in msg or [] if m["status"].lower() == cercato), None)
    return r
