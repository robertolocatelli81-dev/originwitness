"""Chiavi did:key e prove Data Integrity: Ed25519 (eddsa-jcs-2022, eddsa-rdfc-2022), ML-DSA-44 (mldsa44-*-2024),
ML-DSA-65 (mldsa65-*-2024) e SLH-DSA-SHA2-128s (slhdsa128-*-2024). Una firma Ed25519 un computer quantistico abbastanza grande la potrebbe falsificare;
ML-DSA poggia sui reticoli (il 30/11/2026 sono usciti algoritmi quantistici asintotici per i reticoli di modulo, dichiarati
non pratici per i parametri di ML-KEM e ML-DSA: fonte in USCITE.md §6), SLH-DSA solo su funzioni di hash. Per prove da conservare anni: Ed25519 più una
seconda prova SLH-DSA nello stesso insieme (uscite.credenziale_di, altri=...) e chi verifica esige entrambe le chiavi.

Norme (Raccomandazioni W3C del 15/05/2025, lette sul sito W3C il 02/12/2026; nessun erratum registrato):
- Verifiable Credential Data Integrity 1.0 (§4 algoritmi generali, DataIntegrityProof);
- Data Integrity EdDSA Cryptosuites v1.0, §2.1.1 Multikey e §3.3 eddsa-jcs-2022: hashData = SHA-256(JCS della
  configurazione della prova) || SHA-256(JCS del documento senza prova), firma Ed25519 di hashData, proofValue in
  multibase base58-btc («z»).
Quantum-Resistant Cryptosuites v1.0 (W3C First Public Working Draft del 16/06/2026; seguita la bozza degli editori al
commit 464de00 dell'8/12/2026, non ancora Raccomandazione: gli identificativi possono cambiare, e allora sono suite
nuove): stesso hashData con SHA-256 (SHA-384 per ML-DSA-65, categoria 3, anche come hash di RDFC-1.0), @context nella
prova per le suite jcs (dal 07/12/2026, commit 5eff0a6; le prove senza, della versione prima, si verificano ancora
qui: un altro verificatore che segue la bozza può rifiutarle), proofValue e
chiavi in multibase base64url senza riempimento («u»), Multikey con prefissi 0x9024 (ML-DSA-44), 0x9124 (ML-DSA-65)
e 0xa024 (SLH-DSA-SHA2-128s). Le suite falcon512 e sqisign1 della bozza non ci sono: cryptography non ha né FALCON
(FIPS 206) né SQIsign, e una seconda libreria solo per verificarle è fuori da questo modulo; non ci sono nemmeno le
suite a divulgazione selettiva (mldsa44-sd-2024, mldsa65-sd-2024, slhdsa128-sd-2024, falcon512-sd-2024,
sqisign1-sd-2024). Sono rifiutate con il motivo come ogni suite fuori da SUITE. La bozza non dice quale variante di FIPS 204 / FIPS 205: i suoi
vettori si verificano con la firma «pure» e il contesto vuoto (misurato in tests/test_pq.py), ed è quella usata qui.
Ed25519 e ML-DSA vengono da `cryptography` (dipendenza facoltativa, almeno MINIMO_CRYPTOGRAPHY: le versioni prima hanno avvisi
di sicurezza aperti). Firma e verifica usano la stessa libreria: niente seconda implementazione che possa giudicare
diversamente la stessa firma. SLH-DSA viene dal pacchetto facoltativo `SLH-DSA` (LGPL-3.0-or-later; la firma
SLH-DSA-SHA2-128s richiede alcuni secondi, la verifica millisecondi).

Chiuso: metodo di verifica solo did:key (risolto dalla stringa, senza rete) con la chiave dell'algoritmo della suite;
una sola prova per suite fra quelle di SUITE, un insieme di prove indipendenti o una catena (previousProof, §4.5: ogni prova
citata deve essere nell'insieme, una volta sola), al più MAX_PROVE prove. Ed25519 (regola «ed25519_order» del nucleo
comune, prima dell'equazione della libreria): rifiutate la chiave che RFC 8032 §5.1.3 non decodifica, di ordine piccolo o
misto, e la firma il cui R non si decodifica o è di ordine piccolo. RFC 8032 §5.1.7 lascia la scelta dell'equazione a chi
verifica, e la libreria le accetta: con la chiave 01‖00×31 la firma 01‖00×63 vale per ogni documento."""
import base64
import hashlib
import json
import re
from datetime import datetime, timezone

from originwitness.base._nucleo import ed25519_order
from originwitness.base._nucleo.canonical import canonical_json_jcs

MINIMO_CRYPTOGRAPHY = (50, 0, 0)
MLDSA = ("mldsa44", "mldsa65")
# hash di hashData per algoritmo: categoria 3 di sicurezza = SHA-384 (bozza degli editori, tabella delle suite ML-DSA)
HASH = {"eddsa": hashlib.sha256, "mldsa44": hashlib.sha256, "mldsa65": hashlib.sha384, "slhdsa128": hashlib.sha256}
MAX_PROVE = 16      # una catena costa il quadrato del numero di prove, e chiunque ne aggiunge di valide con chiavi sue
# algoritmo → (multicodec della chiave pubblica, multibase, byte della chiave pubblica, byte della firma,
#              multicodec del segreto (None: seme Ed25519 di 32 byte senza prefisso, come sempre), byte del segreto)
ALG = {"eddsa": (b"\xed\x01", "z", 32, 64, None, 32),
       "mldsa44": (b"\x90\x24", "u", 1312, 2420, b"\x9a\x26", 32),         # seme ML-DSA-44 (FIPS 204 ξ)
       "mldsa65": (b"\x91\x24", "u", 1952, 3309, b"\x9b\x26", 32),         # seme ML-DSA-65 (FIPS 204 ξ)
       "slhdsa128": (b"\xa0\x24", "u", 32, 7856, b"\x9d\x26", 64)}       # SK.seed‖SK.prf‖PK.seed‖PK.root
SUITE = ("eddsa-jcs-2022", "eddsa-rdfc-2022", "mldsa44-jcs-2024", "mldsa44-rdfc-2024", "mldsa65-jcs-2024",
         "mldsa65-rdfc-2024", "slhdsa128-jcs-2024",
         "slhdsa128-rdfc-2024")
B58 = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
PUB = b"\xed\x01"                         # multicodec ed25519-pub
PRIV = b"\x80\x26"                        # multicodec ed25519-priv
CHIAVI_PROVA = {"@context", "id", "type", "cryptosuite", "created", "expires", "verificationMethod", "proofPurpose",
                "proofValue", "domain", "challenge", "nonce", "previousProof"}
DATA_ORA = re.compile(r"-?[0-9]{4,}-(0[1-9]|1[0-2])-(0[1-9]|[12][0-9]|3[01])T([01][0-9]|2[0-3]):[0-5][0-9]:"
                      r"([0-5][0-9]|60)(\.[0-9]+)?(Z|[+-]((0[0-9]|1[0-3]):[0-5][0-9]|14:00))?")


class ProvaNonValida(ValueError):
    """Con codice: PROOF_GENERATION_ERROR, PROOF_VERIFICATION_ERROR, PROOF_TRANSFORMATION_ERROR, INVALID_DOMAIN_ERROR,
    INVALID_CHALLENGE_ERROR, MALFORMED_PROOF_ERROR (Data Integrity §4)."""
    def __init__(self, codice, motivo):
        super().__init__(f"{codice}: {motivo}")
        self.codice = codice


class NonControllabile(ProvaNonValida):
    """Manca la libreria per giudicare la prova: non è una prova falsa, e non nasconde quella falsa di un'altra."""


def _ed25519():
    try:
        import cryptography
        from cryptography.hazmat.primitives.asymmetric import ed25519
    except ImportError:
        raise NonControllabile("PROOF_VERIFICATION_ERROR", "serve il pacchetto cryptography "
                             f">= {'.'.join(map(str, MINIMO_CRYPTOGRAPHY))}") from None
    v = tuple(int(x) for x in re.findall(r"[0-9]+", cryptography.__version__)[:3])
    if v < MINIMO_CRYPTOGRAPHY:
        raise NonControllabile("PROOF_VERIFICATION_ERROR", f"cryptography {cryptography.__version__}: serve almeno "
                             f"{'.'.join(map(str, MINIMO_CRYPTOGRAPHY))} (avvisi di sicurezza)")
    return ed25519


def b58(dati):
    n, out = int.from_bytes(dati, "big"), ""
    while n:
        n, r = divmod(n, 58)
        out = B58[r] + out
    return "1" * (len(dati) - len(dati.lstrip(b"\0"))) + out


def da_b58(s):
    if not isinstance(s, str) or not s or any(c not in B58 for c in s) or len(s) > 200:
        raise ValueError("base58-btc non valido")
    n = 0
    for c in s:
        n = n * 58 + B58.index(c)
    corpo = n.to_bytes((n.bit_length() + 7) // 8, "big")
    return b"\0" * (len(s) - len(s.lstrip("1"))) + corpo


def da_b64url(s):
    """multibase «u» (base64url senza riempimento) → byte; solo la forma canonica (stessi byte = stessa stringa)."""
    if not isinstance(s, str) or not s.startswith("u") or not re.fullmatch(r"[A-Za-z0-9_-]*", s[1:]):
        raise ValueError("multibase base64url senza riempimento («u»)")
    try:
        d = base64.urlsafe_b64decode(s[1:] + "=" * (-len(s[1:]) % 4))
    except ValueError:
        raise ValueError("multibase base64url senza riempimento («u»)") from None
    if multibase_b64url(d) != s:
        raise ValueError("multibase base64url non canonico")
    return d


def _da_multibase(s, base):
    if base == "z":
        if not isinstance(s, str) or not s.startswith("z"):
            raise ValueError("multibase base58-btc («z»)")
        return da_b58(s[1:])
    return da_b64url(s)


def _multibase(dati, base):
    return "z" + b58(dati) if base == "z" else multibase_b64url(dati)


def _multikey(s, prefisso):
    d = _da_multibase(s, "z")
    if len(d) != 34 or d[:2] != prefisso or b58(d) != s[1:]:
        raise ValueError("multikey Ed25519 di 32 byte")
    return d[2:]


def suite(alg, forma="jcs"):
    """La suite di SUITE per algoritmo e forma canonica («jcs» o «rdfc»)."""
    s = next((x for x in SUITE if algoritmo(x) == alg and x.split("-")[1] == forma), None)
    if s is None:
        raise ValueError(f"nessuna suite per {alg} con {forma}")
    return s


def algoritmo(cryptosuite):
    """L'algoritmo di firma di una suite di SUITE («eddsa», «mldsa44», «mldsa65», «slhdsa128»)."""
    return cryptosuite.split("-")[0]


def _segreto(seme):
    """(algoritmo, byte grezzi) di un segreto: 32 byte = seme Ed25519; altrimenti Multikey del segreto (prefisso)."""
    if isinstance(seme, bytes):
        for alg, (_, _, _, _, pre, n) in ALG.items():
            if (pre is None and len(seme) == n) or (pre and len(seme) == n + 2 and seme[:2] == pre):
                return alg, seme[-n:]
    raise ValueError("segreto: seme Ed25519 di 32 byte, o Multikey del segreto ML-DSA-44 (0x9a26 + 32 byte), "
                     "ML-DSA-65 (0x9b26 + 32 byte) o SLH-DSA-SHA2-128s (0x9d26 + 64 byte)")


def _slhdsa():
    try:
        import slhdsa
    except ImportError:
        raise NonControllabile("PROOF_VERIFICATION_ERROR", "serve il pacchetto facoltativo SLH-DSA per le suite "
                                                         "slhdsa128 (pip install \".[pq]\")") from None
    return slhdsa


def _mldsa():
    _ed25519()                                        # stessa libreria, stesso controllo di versione
    try:
        from cryptography.hazmat.primitives.asymmetric import mldsa
    except ImportError:
        raise NonControllabile("PROOF_VERIFICATION_ERROR", "la libreria cryptography installata non ha ML-DSA") from None
    return mldsa


def _classi_mldsa(alg):
    """(classe del segreto, classe della chiave pubblica) di cryptography per il livello di FIPS 204."""
    m = _mldsa()
    return {"mldsa44": (m.MLDSA44PrivateKey, m.MLDSA44PublicKey), "mldsa65": (m.MLDSA65PrivateKey, m.MLDSA65PublicKey)}[alg]


def _con_la_libreria(alg, f):
    """f(), e un rifiuto della libreria (segreto incoerente, algoritmo che la sua OpenSSL non ha) diventa
    ProvaNonValida con il motivo: mai una traccia d'errore al posto dell'esito."""
    try:
        return f()
    except ProvaNonValida:
        raise
    except Exception as e:
        raise ProvaNonValida("PROOF_GENERATION_ERROR", f"{alg}: la libreria rifiuta la chiave o non ha l'algoritmo "
                                                       f"({type(e).__name__})") from None


def chiave_nuova(alg="eddsa"):
    """(segreto, did:key). Il segreto va tenuto dall'operatore (file del solo proprietario): per eddsa il seme di 32
    byte, per le altre il Multikey del segreto."""
    import os
    if alg not in ALG:
        raise ValueError(f"algoritmo: uno di {sorted(ALG)}")
    if alg == "slhdsa128":
        k = _slhdsa().KeyPair.gen(_slhdsa().sha2_128s)
        seme = ALG[alg][4] + k.sec.digest()
    else:
        seme = (ALG[alg][4] or b"") + os.urandom(32)   # seme Ed25519 (RFC 8032) o ξ di ML-DSA (FIPS 204)
    return seme, did_key(seme)


def _pubblica(alg, raw):
    return _con_la_libreria(alg, lambda: _pubblica_grezza(alg, raw))


def _pubblica_grezza(alg, raw):
    if alg == "eddsa":
        from cryptography.hazmat.primitives import serialization as s
        return _ed25519().Ed25519PrivateKey.from_private_bytes(raw).public_key().public_bytes(s.Encoding.Raw,
                                                                                             s.PublicFormat.Raw)
    if alg in MLDSA:
        return _classi_mldsa(alg)[0].from_seed_bytes(raw).public_key().public_bytes_raw()
    return raw[32:]                                    # SLH-DSA: PK.seed‖PK.root in coda al segreto


def did_key(seme):
    alg, raw = _segreto(seme)
    return "did:key:" + _multibase(ALG[alg][0] + _pubblica(alg, raw), ALG[alg][1])


def _firma_grezza(alg, raw, dati):
    return _con_la_libreria(alg, lambda: _firma_grezza_(alg, raw, dati))


def _firma_grezza_(alg, raw, dati):
    if alg == "eddsa":
        return _ed25519().Ed25519PrivateKey.from_private_bytes(raw).sign(dati)
    if alg in MLDSA:
        return _classi_mldsa(alg)[0].from_seed_bytes(raw).sign(dati)           # pure, contesto vuoto
    sl = _slhdsa()
    return sl.SecretKey.from_digest(raw, sl.sha2_128s).sign_pure(dati, False, b"")   # pure, contesto vuoto


def _verifica_grezza(alg, pub, sig, dati):
    """True se la firma vale; mai un'eccezione per una firma o chiave sbagliata."""
    try:
        if alg == "eddsa":
            if ed25519_order.r_problem(sig):         # la chiave l'ha già giudicata _chiave_pubblica
                return False
            _ed25519().Ed25519PublicKey.from_public_bytes(pub).verify(sig, dati)
            return True
        if alg in MLDSA:
            _classi_mldsa(alg)[1].from_public_bytes(pub).verify(sig, dati)
            return True
    except ProvaNonValida:
        raise
    except Exception as e:  # InvalidSignature o chiave non valida
        if type(e).__name__ == "UnsupportedAlgorithm":      # non è una firma sbagliata: la libreria non sa giudicarla
            raise NonControllabile("PROOF_VERIFICATION_ERROR", "la libreria cryptography installata non ha ML-DSA") \
                from None
        return False
    sl = _slhdsa()
    try:
        return sl.PublicKey.from_digest(pub, sl.sha2_128s).verify_pure(dati, sig, b"") is True
    except Exception:
        return False


def seme_da_multibase(s):
    """secretKeyMultibase (multicodec ed25519-priv) → seme di 32 byte."""
    return _multikey(s, PRIV)


def metodo(did):
    """Il metodo di verifica di una did:key: «did:key:z…#z…»."""
    return f"{did}#{did[len('did:key:'):]}"


def _chiave_pubblica(vm, alg="eddsa"):
    """Byte della chiave pubblica dell'algoritmo alg da un verificationMethod did:key («did:key:K#K»; per le suite
    post-quantistiche anche «did:key:K», come nei vettori della specifica); altrimenti errore."""
    pre, base, n = ALG[alg][:3]
    if not isinstance(vm, str) or not vm.startswith("did:key:" + base) or vm.count("#") > 1 or \
            (alg == "eddsa" and "#" not in vm):
        raise ProvaNonValida("PROOF_VERIFICATION_ERROR", f"verificationMethod: solo did:key {alg} "
                                                         f"(did:key:{base}…#{base}…)")
    did, _, frammento = vm.partition("#")
    if "#" in vm and did[len("did:key:"):] != frammento:          # anche «did:key:K#», frammento vuoto
        raise ProvaNonValida("PROOF_VERIFICATION_ERROR", "verificationMethod: il frammento è la chiave della did:key")
    try:
        d = _da_multibase(did[len("did:key:"):], base)
    except ValueError as e:
        raise ProvaNonValida("PROOF_VERIFICATION_ERROR", f"verificationMethod: {e}") from None
    if len(d) != n + 2 or d[:2] != pre or _multibase(d, base) != did[len("did:key:"):]:
        raise ProvaNonValida("PROOF_VERIFICATION_ERROR", f"verificationMethod: multikey {alg} di {n} byte")
    pub = d[2:]
    perche = ed25519_order.key_problem(pub) if alg == "eddsa" else None
    if perche:                      # una stessa firma varrebbe per documenti diversi (EdDSA Cryptosuites §5)
        raise ProvaNonValida("PROOF_VERIFICATION_ERROR", f"verificationMethod: chiave pubblica rifiutata ({perche})")
    return pub


def _data_ora(v, dove, codice):
    if not (isinstance(v, str) and DATA_ORA.fullmatch(v)):
        raise ProvaNonValida(codice, f"{dove}: data e ora XML Schema")
    return v


def _istante(v):
    """datetime UTC di una data e ora XML Schema (senza fuso: UTC)."""
    if not (isinstance(v, str) and DATA_ORA.fullmatch(v)):          # grammatica chiusa prima di fromisoformat
        raise ProvaNonValida("MALFORMED_PROOF_ERROR", "data e ora XML Schema")
    t = v.replace("Z", "+00:00")
    if not re.search(r"[+-][0-9]{2}:[0-9]{2}$", t):
        t += "+00:00"
    t = re.sub(r"\.([0-9]+)", lambda m: "." + (m.group(1) + "00000")[:6], t)
    try:
        return datetime.fromisoformat(t).astimezone(timezone.utc)
    except (ValueError, OverflowError):      # OverflowError: anno 0001 o 9999 portato fuori da 1..9999 dal fuso
        raise ProvaNonValida("MALFORMED_PROOF_ERROR", f"data e ora non leggibile {v!r}") from None


def _hash_data(documento, config):
    """hashData (§3.3.4 e §3.2.4): H(forma canonica della configurazione) || H(forma canonica del documento), con H
    = SHA-256, o SHA-384 per mldsa65 (HASH); forma canonica JCS per le suite jcs, N-Quads RDFC-1.0 per le rdfc."""
    from . import jsonld
    h = HASH[algoritmo(config["cryptosuite"])]
    try:
        if config["cryptosuite"].split("-")[1] == "rdfc":       # RDFC-1.0 usa la stessa funzione di hash della suite
            c, d = jsonld.canonizza(config, h().name), jsonld.canonizza(documento, h().name)
        else:
            c, d = canonical_json_jcs(config), canonical_json_jcs(documento)
    except jsonld.PyldAssente as e:
        raise NonControllabile("PROOF_VERIFICATION_ERROR", str(e)) from None
    except (TypeError, ValueError) as e:     # JsonLdNonValido è un ValueError
        raise ProvaNonValida("PROOF_TRANSFORMATION_ERROR", f"forma canonica non applicabile: {e}") from None
    return h(c).digest() + h(d).digest()


def firma(documento, seme, proofPurpose="assertionMethod", created=None, cryptosuite=None, aggiungi=False, **altre):
    """Il documento con la prova (§3.3.1 per eddsa-jcs-2022, §3.2.1 per eddsa-rdfc-2022; per le altre suite gli stessi
    passi). cryptosuite: in mancanza, la jcs dell'algoritmo del segreto. aggiungi=True: il documento ha già una o più
    prove e questa si aggiunge all'insieme (prove indipendenti, Data Integrity §2.1.2): così si fa una credenziale
    ibrida, Ed25519 più una firma post-quantistica. altre: domain, challenge, expires, id, nonce."""
    try:
        alg, raw = _segreto(seme)
    except ValueError as e:
        raise ProvaNonValida("PROOF_GENERATION_ERROR", str(e)) from None
    if cryptosuite is None:
        cryptosuite = suite(alg)
    prima = []
    if aggiungi and isinstance(documento, dict) and "proof" in documento:
        prima = documento["proof"] if isinstance(documento["proof"], list) else [documento["proof"]]
        documento = {k: v for k, v in documento.items() if k != "proof"}
    if not isinstance(documento, dict) or "proof" in documento:
        raise ProvaNonValida("PROOF_GENERATION_ERROR", "documento: oggetto senza prova")
    try:      # una copia indipendente: la prova non condivide oggetti con il documento né con chi chiama
        documento = json.loads(json.dumps(documento, allow_nan=False))
    except (TypeError, ValueError) as e:
        raise ProvaNonValida("PROOF_GENERATION_ERROR", f"documento: non è JSON ({e})") from None
    ignote = set(altre) - {"domain", "challenge", "expires", "id", "nonce", "verificationMethod"}
    if ignote:
        raise ProvaNonValida("PROOF_GENERATION_ERROR", f"opzioni sconosciute {sorted(ignote)}")
    if cryptosuite not in SUITE or algoritmo(cryptosuite) != alg:
        raise ProvaNonValida("PROOF_GENERATION_ERROR", f"cryptosuite: una di {SUITE}, dell'algoritmo del segreto "
                                                       f"({alg})")
    prova = {"type": "DataIntegrityProof", "cryptosuite": cryptosuite,
             "created": created or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
             "verificationMethod": metodo(did_key(seme)), "proofPurpose": proofPurpose, **altre}
    if prova["verificationMethod"] not in (metodo(did_key(seme)), did_key(seme))[:1 if alg == "eddsa" else 2]:
        raise ProvaNonValida("PROOF_GENERATION_ERROR", "verificationMethod: la did:key del segreto (con il "
                                                       "frammento; senza, solo per le suite post-quantistiche)")
    _data_ora(prova["created"], "created", "PROOF_GENERATION_ERROR")
    config = prova
    if "@context" in documento:
        ctx = json.loads(json.dumps(documento["@context"]))
        if alg == "eddsa" or cryptosuite.split("-")[1] == "jcs":
            # EdDSA Cryptosuites §3.3.1 e, per le suite post-quantistiche jcs, la bozza degli editori dal 07/12/2026
            # (commit 5eff0a6, vettori letti al 464de00): il @context va nella prova
            prova["@context"] = ctx
        else:                       # rdfc post-quantistiche: nella configurazione firmata, non nella prova
            config = dict(prova, **{"@context": ctx})
    sig = _firma_grezza(alg, raw, _hash_data(documento, config))
    nuova = dict(prova, proofValue=_multibase(sig, ALG[alg][1]))
    return dict(documento, proof=prima + [nuova] if prima else nuova)


def _verifica_prova(p, prove, documento, senza, proofPurpose, domain, challenge, adesso):
    """Una prova dell'insieme: niente se vale, altrimenti ProvaNonValida (NonControllabile se manca la libreria)."""
    if not isinstance(p, dict):
        raise ProvaNonValida("MALFORMED_PROOF_ERROR", "una prova è un oggetto")
    ignote = set(p) - CHIAVI_PROVA
    if ignote:
        raise ProvaNonValida("MALFORMED_PROOF_ERROR", f"chiavi della prova sconosciute {sorted(ignote)}")
    for k in ("type", "proofPurpose", "verificationMethod", "proofValue", "cryptosuite"):
        if not isinstance(p.get(k), str) or not p[k]:
            raise ProvaNonValida("MALFORMED_PROOF_ERROR", f"proof.{k}: testo non vuoto")
    if p["type"] != "DataIntegrityProof" or p["cryptosuite"] not in SUITE:
        raise ProvaNonValida("PROOF_VERIFICATION_ERROR", f"solo DataIntegrityProof con {' o '.join(SUITE)}")
    if p["proofPurpose"] != proofPurpose:
        raise ProvaNonValida("PROOF_VERIFICATION_ERROR", f"proofPurpose: atteso {proofPurpose}")
    if "created" in p:
        _data_ora(p["created"], "proof.created", "MALFORMED_PROOF_ERROR")
    if "expires" in p:
        _data_ora(p["expires"], "proof.expires", "MALFORMED_PROOF_ERROR")
        if _istante(p["expires"]) < (adesso or datetime.now(timezone.utc)):
            raise ProvaNonValida("PROOF_VERIFICATION_ERROR", "prova scaduta (expires)")
    if domain is not None and _insieme(domain) != _insieme(p.get("domain")):   # §4.4: stessi testi
        raise ProvaNonValida("INVALID_DOMAIN_ERROR", "domain diverso da quello atteso")
    if challenge is not None and p.get("challenge") != challenge:
        raise ProvaNonValida("INVALID_CHALLENGE_ERROR", "challenge diverso da quello atteso")
    alg = algoritmo(p["cryptosuite"])
    pub = _chiave_pubblica(p["verificationMethod"], alg)
    _, base, _, n_sig = ALG[alg][:4]
    try:
        sig = _da_multibase(p["proofValue"], base)
    except ValueError:
        sig = b""
    if len(sig) != n_sig or _multibase(sig, base) != p["proofValue"]:
        raise ProvaNonValida("PROOF_VERIFICATION_ERROR", f"proofValue: firma {alg} di {n_sig} byte in multibase "
                                                         f"«{base}»")
    config = {k: v for k, v in p.items() if k != "proofValue"}
    doc = dict(senza)
    if "previousProof" in p:            # catena (§4.5): si firma il documento con le prove a cui si rimanda
        rif = p["previousProof"]
        rif = [rif] if isinstance(rif, str) else rif
        if not isinstance(rif, list) or not rif or not all(isinstance(r, str) for r in rif):
            raise ProvaNonValida("MALFORMED_PROOF_ERROR", "previousProof: testo o elenco di testi")
        ids = [q.get("id") for q in prove if isinstance(q, dict)]
        if any(ids.count(r) != 1 for r in rif):
            raise ProvaNonValida("PROOF_VERIFICATION_ERROR", "previousProof: nessuna prova (o più d'una) con "
                                                             "quell'id nell'insieme")
        doc["proof"] = [q for q in prove if isinstance(q, dict) and q.get("id") in rif]
    if "@context" in config:
        ctx, mio = documento.get("@context"), config["@context"]
        ctx = ctx if isinstance(ctx, list) else [ctx]
        mio_l = mio if isinstance(mio, list) else [mio]
        if ctx[:len(mio_l)] != mio_l:
            raise ProvaNonValida("PROOF_VERIFICATION_ERROR", "il @context della prova non è l'inizio di quello "
                                                             "del documento")
        doc["@context"] = mio
    elif (p["cryptosuite"].split("-")[1] == "rdfc" or alg != "eddsa") and "@context" in documento:
        config["@context"] = documento["@context"]        # §3.2.5 (rdfc) e DI 1.1 (suite post-quantistiche)
    dati = _hash_data(doc, config)        # fuori dal try: un errore di forma canonica conserva il suo codice
    if not _verifica_grezza(alg, pub, sig, dati):
        raise ProvaNonValida("PROOF_VERIFICATION_ERROR", "firma non valida")


def verifica(documento, proofPurpose="assertionMethod", domain=None, challenge=None, adesso=None):
    """Verifica ogni prova del documento (§3.3.2 e Data Integrity §4.4). Ritorna l'elenco dei verificationMethod
    delle prove verificate; altrimenti ProvaNonValida con codice e motivo."""
    _ed25519()          # prima di tutto: la libreria (e la sua versione minima) c'è
    if not isinstance(documento, dict) or "proof" not in documento:
        raise ProvaNonValida("PROOF_VERIFICATION_ERROR", "nessuna prova")
    prove = documento["proof"] if isinstance(documento["proof"], list) else [documento["proof"]]
    if not prove:
        raise ProvaNonValida("PROOF_VERIFICATION_ERROR", "insieme di prove vuoto")
    if len(prove) > MAX_PROVE:
        raise ProvaNonValida("MALFORMED_PROOF_ERROR", f"più di {MAX_PROVE} prove")
    senza = {k: v for k, v in documento.items() if k != "proof"}
    dubbio = None
    for p in prove:
        try:
            _verifica_prova(p, prove, documento, senza, proofPurpose, domain, challenge, adesso)
        except NonControllabile as e:      # si guardano comunque le altre: una prova falsa viene prima di una non giudicata
            dubbio = dubbio or e
    if dubbio is not None:
        raise dubbio
    return [p["verificationMethod"] for p in prove]


def post_quantistica(documento, adesso=None, firmatari=None):
    """Lo strato post-quantistico, detto a parte (USCITE.md §6): "assente" (nessuna prova ML-DSA o SLH-DSA),
    "non_valida", "non_controllata" (manca la libreria), "valida_di_un_firmatario_atteso" (di una did:key in
    `firmatari`) o "valida_di_chiave_non_attesa": una prova in più la aggiunge chiunque, con una chiave sua."""
    prove = documento.get("proof") if isinstance(documento, dict) else None
    prove = prove if isinstance(prove, list) else [prove]
    pq = [p for p in prove[:MAX_PROVE] if isinstance(p, dict) and p.get("cryptosuite") in SUITE
          and algoritmo(p["cryptosuite"]) != "eddsa"]
    if not pq:
        return "assente"
    senza = {k: v for k, v in documento.items() if k != "proof"}
    dubbio = False
    for p in pq:
        try:
            _verifica_prova(p, prove, documento, senza, "assertionMethod", None, None, adesso)
        except NonControllabile:
            dubbio = True
        except ProvaNonValida:
            return "non_valida"
    if dubbio:
        return "non_controllata"
    attesa = any(p["verificationMethod"].split("#")[0] in (firmatari or ()) for p in pq)
    return "valida_di_un_firmatario_atteso" if attesa else "valida_di_chiave_non_attesa"


def _insieme(v):
    return {v} if isinstance(v, str) else set(v) if isinstance(v, list) and all(isinstance(x, str) for x in v) \
        else None


def multibase_b64url(dati):
    return "u" + base64.urlsafe_b64encode(dati).decode("ascii").rstrip("=")
