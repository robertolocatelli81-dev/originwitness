"""Due marche del tempo gratuite e indipendenti sull'impronta di una ricevuta (originwitness/legalita/WHITE_LIST.md §2.4).

- RFC 3161: la richiesta (TimeStampReq, DER) è costruita qui con la sola libreria standard. La risposta è una marca solo
  con lo stato «granted», l'impronta chiesta e una firma valida del certificato che il token porta. Che quel certificato
  sia di una TSA di fiducia lo dice solo `verifica_rfc3161` con ca_file: senza, il risultato è «non verificata», mai
  «verificata». Il controllo è rfc3161.token_check del nucleo comune (openssl cms e openssl verify, non `ts -verify`): rifiuta
  anche un'ora fuori dalla forma di RFC 3161 §2.4.2, un'estensione critica del TSTInfo, un certificato nominato fuori dal percorso.
- OpenTimestamps: l'impronta va a un calendario pubblico (POST /digest) e la risposta, con l'intestazione del formato
  .ots, diventa un file che il client `ots` completa (upgrade) e verifica sulla catena Bitcoin. Appena ottenuta è «in
  attesa»: diventa una prova completa solo dopo l'ancoraggio nella catena Bitcoin, qualche ora più tardi.

Verso l'esterno esce solo l'impronta (32 byte), mai la ricevuta.
"""
import base64
import os
from datetime import datetime, timezone
import re
import secrets
import urllib.request
from urllib.parse import urlsplit

from originwitness.base._nucleo.files import read_regular
from originwitness.base._nucleo.openssl import (TokenTimeRefused, _tst_fields, admitted_certificates, token_time,
                                               token_with_admitted_certificates, weak_token_signature)
from originwitness.base._nucleo.rfc3161 import NOT_ESTABLISHED, VERIFIED, token_check, token_of

TSA_PREDEFINITA = "https://freetsa.org/tsr"
CALENDARI_OTS = ("https://a.pool.opentimestamps.org", "https://b.pool.opentimestamps.org")
MAX_RISPOSTA = 64 * 1024
MAX_CA = 1024 * 1024
TEMPO = 30
OID_SHA256 = bytes.fromhex("0609608648016503040201")          # 2.16.840.1.101.3.4.2.1
# intestazione dei file .ots (python-opentimestamps, core/timestamp.py DetachedTimestampFile): magic, versione 1, sha256
OTS_MAGIC = b"\x00OpenTimestamps\x00\x00Proof\x00\xbf\x89\xe2\xe8\x84\xe8\x92\x94"
OTS_IN_ATTESA = bytes.fromhex("83dfe30d2ef90c8e")            # PendingAttestation.TAG
OTS_INTESTAZIONE = OTS_MAGIC + b"\x01" + b"\x08"
ESA = re.compile(r"[0-9a-f]{64}")


class MarcaNonOttenuta(Exception):
    pass


def _digest(digest_hex):
    if not (isinstance(digest_hex, str) and ESA.fullmatch(digest_hex)):
        raise ValueError("impronta: 64 cifre esadecimali minuscole (SHA-256)")
    return bytes.fromhex(digest_hex)


def _der(tag, corpo):
    n = len(corpo)
    if n < 0x80:
        return bytes([tag, n]) + corpo
    lb = n.to_bytes((n.bit_length() + 7) // 8, "big")
    return bytes([tag, 0x80 | len(lb)]) + lb + corpo


def _intero(v):
    b = v.to_bytes((v.bit_length() + 8) // 8, "big")    # un byte in più se serve: l'intero DER resta positivo
    return _der(0x02, b)


def richiesta_tsq(digest_hex, nonce):
    """TimeStampReq (RFC 3161 §2.4.1): versione 1, impronta SHA-256, nonce, certReq TRUE (la TSA include il proprio
    certificato, che serve a verificare la firma)."""
    d = _digest(digest_hex)
    if isinstance(nonce, bool) or not isinstance(nonce, int) or not 0 < nonce < 2 ** 64:
        raise ValueError("nonce: intero positivo sotto 2^64")
    algoritmo = _der(0x30, OID_SHA256 + b"\x05\x00")
    impronta = _der(0x30, algoritmo + _der(0x04, d))
    return _der(0x30, _intero(1) + impronta + _intero(nonce) + b"\x01\x01\xff")


class _SenzaRinvii(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):      # un rinvio (anche verso http o un altro ospite) è un errore, non si segue
        return None


def _post(url, dati, tipo):
    p = urlsplit(url)
    if p.scheme != "https" or not p.hostname:
        raise MarcaNonOttenuta("solo indirizzi https")
    req = urllib.request.Request(url, data=dati, method="POST",
                                 headers={"Content-Type": tipo, "User-Agent": "originwitness-legalita"})
    try:
        with urllib.request.build_opener(_SenzaRinvii).open(req, timeout=TEMPO) as r:   # nosec B310 - schema controllato sopra
            corpo = r.read(MAX_RISPOSTA + 1)
            stato = r.status
            atteso = r.headers.get("Content-Length")
            if len(corpo) <= MAX_RISPOSTA and atteso is not None and atteso.strip().isdigit() and int(atteso) != len(corpo):
                raise ValueError("risposta tagliata")              # read(k) non lo segnala
    except Exception as e:                                         # rete, TLS, HTTP 4xx/5xx: nessuna marca
        raise MarcaNonOttenuta(f"{p.hostname}: {type(e).__name__}") from None
    if stato != 200 or not corpo or len(corpo) > MAX_RISPOSTA:
        raise MarcaNonOttenuta(f"{p.hostname}: risposta HTTP {stato} di {len(corpo)} byte")
    return corpo


def _tlv(b, i, fine):
    """(tag, inizio, fine del contenuto) dell'elemento DER in b[i:fine], lunghezza definita; altrimenti ValueError."""
    if i + 2 > fine:
        raise ValueError("DER troncato")
    n, j = b[i + 1], i + 2
    if n >= 0x80:
        k = n & 0x7F
        if not 1 <= k <= 4:
            raise ValueError("lunghezza DER non ammessa")
        n, j = int.from_bytes(b[j:j + k], "big"), j + k
    if j + n > fine:
        raise ValueError("DER troncato")
    return b[i], j, j + n


def _stato_concesso(tsr):
    """True solo se il PKIStatusInfo della risposta (RFC 3161 §2.4.2) è: status 0 (granted), al più testi liberi
    UTF8String senza caratteri di controllo, nessun failInfo. Si legge dal DER e non dal testo di openssl, che stampa il testo
    libero della TSA così com'è: con un a capo dentro, una risposta di rifiuto scriveva da sé «Status: Granted.» e un
    finto «TST info» (revisione del 4/12/2026)."""
    try:
        tag, i, fine = _tlv(tsr, 0, len(tsr))
        if tag != 0x30 or fine != len(tsr):      # byte in coda: non firmati da nessuno, openssl non li dice
            return False
        tag, i, fine = _tlv(tsr, i, fine)
        if tag != 0x30 or tsr[i:min(i + 3, fine)] != b"\x02\x01\x00":
            return False
        i += 3
        if i < fine:
            tag, i, f = _tlv(tsr, i, fine)
            if tag != 0x30 or f != fine:
                return False
            while i < fine:
                tag, j, i = _tlv(tsr, i, fine)
                if tag != 0x0C or any(c < 0x20 or c == 0x7F for c in tsr[j:i]):
                    return False
        return True
    except ValueError:
        return False


def _controlla(digest_hex, tsr, ca):
    """(esito, motivo) di rfc3161.token_check (nucleo, regola 9) sul token della risposta; None se la risposta non è una marca
    concessa o ha bisogno di qualcosa che oggi non è ammesso. `ca`: i certificati di fiducia (PEM) oppure None."""
    if not _stato_concesso(tsr):
        return None
    oggi = datetime.now(timezone.utc).strftime("%Y-%m-%d")      # senza una prova di esistenza vale il giorno del controllo
    if weak_token_signature(tsr, at=oggi):      # nucleo, regola 5
        return None
    # nucleo, regola 6: si usano solo i certificati con una chiave ammessa. Sotto certe chiavi (Ed25519 di ordine
    # piccolo, RSA con modulo primo) firma chiunque; i certificati dentro il token non sono coperti da alcuna firma
    ammessa = token_with_admitted_certificates(tsr, at=oggi)
    if ammessa is None:      # certificati non DER: chiavi non giudicate
        return None
    try:
        gettone, istante = token_of(ammessa[0]), token_time(ammessa[0]).gen_time // 1_000_000
    except TokenTimeRefused:      # nucleo, regola 7
        return None
    controllo = token_check(ca if ca is None else admitted_certificates(ca, at=oggi)[0],
                            env={"PATH": os.environ.get("PATH", "")}, timeout=TEMPO)
    # il percorso si giudica all'ora della marca, non a oggi: un certificato scaduto dopo non la rende falsa
    esito = controllo(gettone, "sha256", bytes.fromhex(digest_hex), istante)
    if esito[1] == "not_run":
        raise MarcaNonOttenuta("la marca non si può controllare: serve OpenSSL 3 o successivo come «openssl» nel PATH "
                               "(OpenSSL 1.1.1 e LibreSSL non bastano), e deve partire")
    return esito


def marca_rfc3161(digest_hex, tsa=TSA_PREDEFINITA, post=_post):
    """{"tipo": "rfc3161", "tsa", "tsr_b64"} solo se la TSA ha concesso una marca proprio per questa impronta e per questa
    richiesta: il nonce che la richiesta porta deve tornare uguale (RFC 3161 §2.4.2). La richiesta non si conserva, quindi
    `verifica_rfc3161`, più tardi, non lo può riguardare."""
    nonce = secrets.randbits(63) + 1
    tsq = richiesta_tsq(digest_hex, nonce)
    tsr = post(tsa, tsq, "application/timestamp-query")
    esito = _controlla(digest_hex, tsr, None)
    if esito != (NOT_ESTABLISHED, "no_trust_anchor"):      # tutto il resto è in ordine, manca solo di chi fidarsi
        raise MarcaNonOttenuta("la risposta della TSA non contiene una marca concessa per questa impronta e firmata"
                               + (f" ({esito[1]})" if esito else ""))
    tornati = [_der(tag, v) for tag, v in _tst_fields(tsr)[5:] if tag == 0x02]      # dopo genTime l'unico INTEGER è il nonce
    if tornati != [_intero(nonce)]:
        raise MarcaNonOttenuta("la risposta della TSA " + ("porta un nonce diverso da quello chiesto" if tornati else
                                                           "non riporta il nonce chiesto") + " (RFC 3161 §2.4.2)")
    return {"tipo": "rfc3161", "tsa": tsa, "tsr_b64": base64.b64encode(tsr).decode()}


def verifica_rfc3161(digest_hex, marca, ca_file):
    """True solo se la firma della TSA è valida e risale a un certificato di `ca_file`, lo stato è granted e l'impronta è
    quella attesa; False se una di queste manca, o se il token è firmato su un digest che il nucleo non ammette oggi (MD5,
    SHA-1), o se la catena ha bisogno di una chiave che non ammette. ca_file assente o vuoto: ValueError (senza il
    certificato della TSA una marca non si può dire verificata). Senza OpenSSL 3 o successivo: MarcaNonOttenuta, se il
    rifiuto non è già venuto da ciò che si legge prima (impronta, forma)."""
    _digest(digest_hex)
    if not ca_file or not os.path.isfile(ca_file):
        raise ValueError("ca_file: i certificati della TSA (radice e certificato di firma, in un solo file PEM)")
    if not isinstance(marca, dict) or marca.get("tipo") != "rfc3161" or not isinstance(marca.get("tsr_b64"), str):
        raise ValueError("marca rfc3161 con tsr_b64")
    if set(marca) - {"tipo", "tsa", "tsr_b64"} or not isinstance(marca.get("tsa", ""), str):
        raise ValueError("marca: solo tipo, tsa (un testo) e tsr_b64")      # una chiave ignota non si ignora
    if len(marca["tsr_b64"]) > 4 * (MAX_RISPOSTA // 3 + 1):      # il tetto di _post: oltre, qui non è mai nata
        raise ValueError(f"tsr_b64: una risposta di oltre {MAX_RISPOSTA} byte")
    tsr = base64.b64decode(marca["tsr_b64"], validate=True)
    if base64.b64encode(tsr).decode() != marca["tsr_b64"]:      # bit finali diversi da zero: gli stessi byte, un altro testo
        raise ValueError("tsr_b64: base64 non canonico")
    return _controlla(digest_hex, tsr, read_regular(ca_file, MAX_CA)) == (VERIFIED, "")


def _prova_ots(b):
    """I byte sono una prova OpenTimestamps intera, con almeno un'attestazione in attesa di un calendario https?
    Formato: python-opentimestamps, core/timestamp.py, core/op.py, core/notary.py (letti il 29/12/2026).
    Si controlla la forma: un'operazione ripetuta sullo stesso messaggio, o più di 256 di fila, le rifiuta solo `ots`."""
    i, aperti, in_attesa = 0, 1, False

    def varuint():
        nonlocal i
        v = s = 0
        while True:
            c = b[i]
            i += 1
            v |= (c & 0x7f) << s
            s += 7
            if c < 0x80:
                return v
            if s > 28:
                raise ValueError("lunghezza")

    def pezzo(minimo, massimo):
        nonlocal i
        n = varuint()
        if not minimo <= n <= massimo or i + n > len(b):
            raise ValueError("lunghezza")
        i += n
        return b[i - n:i]
    try:
        while aperti:
            tag = b[i]
            i += 1
            if tag == 0xff:                                  # un bivio: questo ramo, poi il resto
                aperti += 1
                tag = b[i]
                i += 1
            if tag == 0x00:                                  # un'attestazione chiude il ramo
                tipo = b[i:i + 8]
                i += 8
                corpo = pezzo(0, 8192)
                aperti -= 1
                if tipo == OTS_IN_ATTESA:
                    m = re.fullmatch(rb"(?s)([\x01-\x7f]|[\x80-\xff][\x01-\x07])(https://[A-Za-z0-9._:/-]+)", corpo)
                    if not m or len(m[2]) > 1000 or len(m[2]) != sum((c & 0x7f) << 7 * k for k, c in enumerate(m[1])):
                        raise ValueError("calendario")
                    in_attesa = True
            elif tag in (0xf0, 0xf1):                        # append, prepend
                pezzo(1, 4096)
            elif tag not in (0x02, 0x03, 0x08, 0x67, 0xf2, 0xf3):   # sha1, ripemd160, sha256, keccak256, reverse, hexlify
                raise ValueError("operazione sconosciuta")
    except (IndexError, ValueError):
        return False
    return in_attesa and i == len(b)


def marca_ots(digest_hex, calendario=CALENDARI_OTS[0], post=_post):
    """{"tipo": "opentimestamps", "calendario", "ots_b64", "stato": "in_attesa"}: file .ots da completare con
    `ots upgrade` e verificare con `ots verify` dopo l'ancoraggio sulla catena Bitcoin."""
    d = _digest(digest_hex)
    risposta = post(calendario.rstrip("/") + "/digest", d, "application/x-www-form-urlencoded")
    if not _prova_ots(risposta):         # una pagina d'errore con 200 diventava un file .ots che nessuno può completare
        raise MarcaNonOttenuta("la risposta del calendario non è una prova OpenTimestamps in attesa")
    return {"tipo": "opentimestamps", "calendario": calendario, "stato": "in_attesa",
            "ots_b64": base64.b64encode(OTS_INTESTAZIONE + d + risposta).decode()}
