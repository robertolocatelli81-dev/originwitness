"""White list antimafia (L. 190/2012, art. 1, c. 52; DPCM 18/04/2013 come modificato dal DPCM 24/11/2016): ricevuta di
lettura dell'elenco di una prefettura e stato di un'impresa a una data. Specifica: originwitness/legalita/WHITE_LIST.md.

La ricevuta è un oggetto chiuso (chiavi ignote, tipi sbagliati, valori fuori lista = RicevutaNonValida): dice quale
documento è stato letto, quando, dove, e l'esito per una partita IVA. Lo stato a una data non è mai «iscritta_dichiarata» senza una
lettura abbastanza recente: una lettura vecchia vale «non_verificato».
"""
import hashlib
import hmac
import re
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit

from originwitness.base import identificativi, impronte, registro
from originwitness.base._nucleo.canonical import canonical_json_jcs

FORMATO = "originwitness-white-list-ricevuta/0.2"
# non_stabilito: il documento è conservato e nessuno l'ha ancora letto. È l'unico esito che il programma scrive da
# solo (controlla_elenco): gli altri tre li dichiara una persona che ha letto il documento, e il nome dell'esito lo dice
# ovunque arrivi (registro, fascicolo, equivalenza, credenziali)
ELENCHI = {"iscritti": "iscritta_dichiarata", "richiedenti": "richiedente_dichiarata"}   # elenco -> esito se c'è
ASSENTE, NON_STABILITO = "assente_dichiarata", "non_stabilito"
ESITI = (*ELENCHI.values(), ASSENTE, NON_STABILITO)
STATI = (*ELENCHI.values(), ASSENTE, "non_verificato")
CHIAVI = {"formato", "url", "letto_il", "sha256", "byte", "http", "aggiornato_al", "elenco", "piva_hmac", "esito",
          "dichiarato"}
# privacy (decisione dell'autore, 01/12/2026): per una ditta individuale la partita IVA è un dato personale; nella
# ricevuta, che entra in un registro solo in aggiunta, c'è solo la sua impronta HMAC-SHA256 con una chiave
# dell'operatore, a due livelli (originwitness/base/impronte.py). Per un controllo l'operatore mostra la partita IVA e
# il suo «controllo» (chiave_di_controllo), mai la chiave: con la chiave chi la riceve prova tutte le partite IVA
# (sono 10^10) e legge ogni altra impronta fatta con quella chiave.
CONTESTO_HMAC = b"originwitness-white-list/piva/0.1\x00"
MIN_CHIAVE = 32
CHIAVI_HTTP = {"last_modified", "etag", "content_type"}
# DPCM 2013, art. 7, c. 2: l'iscrizione si verifica «attraverso i siti istituzionali delle Prefetture»; art. 8, c. 1:
# ogni prefettura pubblica l'elenco nel proprio sito. Lista chiusa dei siti istituzionali, ciascuno con il titolare del
# dominio letto nel Registro .it (whois.nic.it) l'1/12/2026 e la pagina ufficiale che vi rimanda; solo https.
# Fuori: utgpotenza.it (titolare nascosto nel registro: non verificabile come sito istituzionale) e il foglio Google
# della prefettura di Sondrio (dominio di Google): lì lo stato resta non_verificato, l'operatore chiede alla prefettura.
SITI_ISTITUZIONALI = {
    "prefettura.interno.gov.it": "interno.gov.it: Ministero dell'Interno",
    "whitelist.prefmi.it": "prefmi.it: Prefettura di Milano U.T.G. (rimando da /it/prefetture/milano/evidenza/white-list)",
    "www1.prefettura.it": "prefettura.it: Ministero dell'Interno",
}
ISTANTE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z")
DATA = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
ESA = re.compile(r"[0-9a-f]{64}")
MAX_HTTP = 200


class RicevutaNonValida(ValueError):
    pass


def _istante(s, dove):
    if not (isinstance(s, str) and ISTANTE.fullmatch(s)):
        raise RicevutaNonValida(f"{dove}: istante UTC AAAA-MM-GGThh:mm:ssZ")
    try:
        return datetime.strptime(s, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except ValueError:
        raise RicevutaNonValida(f"{dove}: istante inesistente {s!r}") from None


def _data(s, dove):
    if not (isinstance(s, str) and DATA.fullmatch(s)):
        raise RicevutaNonValida(f"{dove}: data AAAA-MM-GG")
    try:
        return datetime.strptime(s, "%Y-%m-%d").date()
    except ValueError:
        raise RicevutaNonValida(f"{dove}: data inesistente {s!r}") from None


def _url(u):
    if not isinstance(u, str) or len(u) > 2000 or any(ord(c) < 0x21 or ord(c) == 0x7f for c in u):
        raise RicevutaNonValida("url: stringa senza spazi né caratteri di controllo, al più 2000 caratteri")
    try:
        p = urlsplit(u)
        ospite = p.hostname
    except ValueError:                 # «https://[»: urlsplit non lo legge
        raise RicevutaNonValida("url: non è un URL") from None
    if p.scheme != "https" or ospite not in SITI_ISTITUZIONALI or p.netloc != ospite:
        raise RicevutaNonValida(f"url: solo https su un sito istituzionale delle prefetture ({', '.join(sorted(SITI_ISTITUZIONALI))})")
    return u


def controlla(r):
    """La ricevuta se è valida; altrimenti RicevutaNonValida con il motivo."""
    if not isinstance(r, dict):
        raise RicevutaNonValida("la ricevuta è un oggetto")
    if set(r) != CHIAVI:
        raise RicevutaNonValida(f"chiavi: mancano {sorted(CHIAVI - set(r))}, ignote {sorted(set(r) - CHIAVI)}")
    if r["formato"] != FORMATO:
        raise RicevutaNonValida(f"formato: {FORMATO}")
    _url(r["url"])
    letto = _istante(r["letto_il"], "letto_il")
    if not (isinstance(r["sha256"], str) and ESA.fullmatch(r["sha256"])):
        raise RicevutaNonValida("sha256: 64 cifre esadecimali minuscole")
    if isinstance(r["byte"], bool) or not isinstance(r["byte"], int) or not 1 <= r["byte"] < 2 ** 53:
        raise RicevutaNonValida("byte: intero positivo sotto 2^53 (I-JSON, RFC 7493 §2.2)")
    h = r["http"]
    if not isinstance(h, dict) or not set(h) <= CHIAVI_HTTP:
        raise RicevutaNonValida(f"http: oggetto con chiavi tra {sorted(CHIAVI_HTTP)}")
    for k, v in h.items():
        if not isinstance(v, str) or not v or len(v) > MAX_HTTP or any(ord(c) < 0x20 or ord(c) == 0x7f for c in v):
            raise RicevutaNonValida(f"http.{k}: testo non vuoto senza caratteri di controllo, al più {MAX_HTTP}")
    if r["aggiornato_al"] is not None and _data(r["aggiornato_al"], "aggiornato_al") > letto.date():
        raise RicevutaNonValida("aggiornato_al: dopo la lettura")
    if not isinstance(r["elenco"], str) or r["elenco"] not in ELENCHI:   # una lista non è hashable: prima il tipo
        raise RicevutaNonValida(f"elenco: uno di {sorted(ELENCHI)}")
    if not (isinstance(r["piva_hmac"], str) and ESA.fullmatch(r["piva_hmac"])):
        raise RicevutaNonValida("piva_hmac: 64 cifre esadecimali minuscole")
    if r["esito"] not in (ELENCHI[r["elenco"]], ASSENTE, NON_STABILITO):
        raise RicevutaNonValida(f"esito: per l'elenco {r['elenco']} solo {ELENCHI[r['elenco']]!r}, {ASSENTE!r} o "
                                f"{NON_STABILITO!r}")
    d = r["dichiarato"]
    if r["esito"] == NON_STABILITO:
        if d is not None:
            raise RicevutaNonValida("dichiarato: null se nessuno ha letto il documento")
    elif not isinstance(d, dict) or set(d) != {"ruolo", "il"} or d["ruolo"] not in registro.RUOLI:
        raise RicevutaNonValida(f"dichiarato: {{ruolo, il}} di chi ha letto il documento; ruolo uno di {list(registro.RUOLI)}")
    elif _istante(d["il"], "dichiarato.il") < letto:
        raise RicevutaNonValida("dichiarato.il: prima che il documento fosse scaricato")
    try:
        canonical_json_jcs(r)             # ciò che è valido ha un'impronta: un surrogato isolato in http.* non ne ha
    except ValueError as e:
        raise RicevutaNonValida(f"senza forma canonica JCS ({e})") from None
    return r


def chiave_di_controllo(piva, chiave):
    """Il «controllo» di questa sola partita IVA (64 esadecimali): è ciò che l'operatore mostra, con la partita IVA,
    a chi deve ricalcolare l'impronta (impronta_da_controllo). La chiave dell'operatore non si mostra mai."""
    if not identificativi.piva_valida(piva):
        raise RicevutaNonValida("partita IVA: 11 cifre con la cifra di controllo")
    if not isinstance(chiave, bytes) or len(chiave) < MIN_CHIAVE:
        raise RicevutaNonValida(f"chiave: almeno {MIN_CHIAVE} byte")
    return impronte.controllo(chiave, CONTESTO_HMAC, piva.encode("ascii"))


def impronta_da_controllo(piva, controllo):
    """L'impronta della partita IVA dal suo «controllo»: la ricalcola chiunque, senza la chiave dell'operatore."""
    if not identificativi.piva_valida(piva):
        raise RicevutaNonValida("partita IVA: 11 cifre con la cifra di controllo")
    try:
        return impronte.da_controllo(controllo, CONTESTO_HMAC, piva.encode("ascii"))
    except ValueError as e:
        raise RicevutaNonValida(str(e)) from None


def impronta_piva(piva, chiave):
    """Impronta a due livelli della partita IVA con la chiave dell'operatore (byte, almeno MIN_CHIAVE)."""
    return impronta_da_controllo(piva, chiave_di_controllo(piva, chiave))


def ricevuta(url, corpo, letto_il, http, aggiornato_al, elenco, piva, chiave, trovata=None, ruolo=None,
             dichiarato_il=None):
    """Ricevuta di `corpo` (i byte ricevuti da `url` all'istante `letto_il`), controllata. La partita IVA entra solo
    come impronta con la chiave dell'operatore. Il programma non legge il documento: senza `trovata` l'esito è
    «non_stabilito». trovata True o False lo DICHIARA una persona che ha letto il documento, col suo ruolo
    (registro.RUOLI) e l'istante in cui lo dichiara: nel pacchetto lo passa solo legalita/dichiara_lettura.py, dall'opzione
    --trovata (tests/test_controlla_elenco.py lo controlla sul codice)."""
    if not isinstance(corpo, bytes) or not corpo:
        raise RicevutaNonValida("corpo: i byte letti, non vuoti")
    if trovata is not None and not isinstance(trovata, bool):
        raise RicevutaNonValida("trovata: True o False, dichiarato da chi ha letto il documento; None se non letto")
    if trovata is None and (ruolo is not None or dichiarato_il is not None):
        raise RicevutaNonValida("ruolo e dichiarato_il: solo con trovata, di chi ha letto il documento")
    return controlla({"formato": FORMATO, "url": url, "letto_il": letto_il, "sha256": hashlib.sha256(corpo).hexdigest(),
                      "byte": len(corpo), "http": dict(http), "aggiornato_al": aggiornato_al, "elenco": elenco,
                      "piva_hmac": impronta_piva(piva, chiave),
                      "esito": NON_STABILITO if trovata is None else ELENCHI.get(elenco, "?") if trovata else ASSENTE,
                      "dichiarato": None if trovata is None else {"ruolo": ruolo, "il": dichiarato_il}})


def impronta(r):
    """SHA-256 del JSON canonico (RFC 8785) della ricevuta: è ciò che riceve le marche del tempo."""
    return hashlib.sha256(canonical_json_jcs(controlla(r))).hexdigest()


def _chi(r):
    data = f"l'elenco si dice aggiornato al {r['aggiornato_al']}" if r["aggiornato_al"] else "data dell'elenco non indicata"
    return f"dichiarato da una persona ({r['dichiarato']['ruolo']}) il {r['dichiarato']['il']}; {data}"


def stato(ricevute, piva, chiave, quando, freschezza, scadenza=None, url=None):
    """Stato di `piva` all'istante `quando` (stringa ISTANTE) dalle ricevute lette entro quell'istante; `chiave` è
    quella con cui l'operatore ha fatto le impronte. url: l'indirizzo dell'elenco della prefettura competente; se
    dato, contano solo le letture di quell'indirizzo. Senza, di ogni indirizzo conta la lettura più recente, e se
    due indirizzi dicono cose diverse lo stato è non_verificato: un'impresa è iscritta in una sola prefettura, e
    «assente» nell'elenco di un'altra (o «iscritta» in una copia d'archivio) non dice niente dell'elenco giusto. Lo
    stesso se discordano due ricevute dello stesso indirizzo e dello stesso istante: l'ordine in cui sono date non
    decide. Una dichiarazione conta da quando è fatta (dichiarato.il): prima, il documento era conservato e non letto.

    freschezza: timedelta, l'età massima di una lettura che vale; scadenza: data AAAA-MM-GG della fine dell'iscrizione
    se l'elenco la indica (DPCM 2013, art. 2, c. 3: dodici mesi dall'iscrizione), oltre la quale lo stato è
    non_verificato. -> (stato, motivo, ricevuta usata o None)."""
    cercata = impronta_piva(piva, chiave)
    t = _istante(quando, "quando")
    if not isinstance(freschezza, timedelta) or freschezza <= timedelta(0):
        raise ValueError("freschezza: timedelta positivo")
    if scadenza is not None and t.date() > _data(scadenza, "scadenza"):
        return "non_verificato", f"oltre la scadenza dell'iscrizione ({scadenza})", None
    if url is not None:
        _url(url)
    ultime = {}                          # (elenco, indirizzo) → le ricevute dell'istante più recente entro t
    for r in ricevute:
        controlla(r)
        letto = _istante(r["letto_il"], "letto_il")
        if not hmac.compare_digest(r["piva_hmac"], cercata) or letto > t or (url is not None and r["url"] != url):
            continue
        k = (r["elenco"], r["url"])
        esito = r["esito"] if r["dichiarato"] is None or _istante(r["dichiarato"]["il"], "dichiarato.il") <= t else NON_STABILITO
        if k not in ultime or r["letto_il"] > ultime[k][0][1]["letto_il"]:
            ultime[k] = [(esito, r)]
        elif r["letto_il"] == ultime[k][0][1]["letto_il"]:
            ultime[k].append((esito, r))
    fresche = {}                         # elenco → (esito, ricevuta) fresche, la più recente per prima
    for stesse in sorted(ultime.values(), key=lambda x: (x[0][1]["letto_il"], x[0][1]["url"]), reverse=True):
        if t - _istante(stesse[0][1]["letto_il"], "letto_il") > freschezza:
            continue
        # la ricevuta «non_stabilito» degli stessi byte non contraddice chi li ha poi letti: è il documento di prima
        lette = {r["sha256"] for e, r in stesse if e != NON_STABILITO}
        stesse = [(e, r) for e, r in stesse if e != NON_STABILITO or r["sha256"] not in lette]
        if len({e for e, _ in stesse}) > 1:
            fresche.setdefault(stesse[0][1]["elenco"], []).append((None, stesse[0][1]))
            continue
        # tra uguali vale la dichiarazione più recente, e a pari istante l'impronta minore: mai l'ordine dato
        e, r = min(stesse, key=lambda x: (-_istante((x[1]["dichiarato"] or {"il": x[1]["letto_il"]})["il"], "").timestamp(),
                                          impronta(x[1])))
        fresche.setdefault(r["elenco"], []).append((e, r))
    for elenco in ("iscritti", "richiedenti"):
        mie = fresche.get(elenco, [])
        if any(e is None for e, _ in mie):
            return "non_verificato", (f"ricevute discordanti dell'elenco {elenco}, stesso indirizzo e stesso istante "
                                      f"{next(r for e, r in mie if e is None)['letto_il']}: una persona rilegga il documento"), None
        if len({e for e, _ in mie}) > 1:
            return "non_verificato", (f"letture discordanti dell'elenco {elenco} a {len(mie)} indirizzi diversi: "
                                      "indicare url, l'elenco della prefettura competente"), None
        if not mie:
            continue
        e, r = mie[0]
        if e == NON_STABILITO:
            return "non_verificato", (f"elenco {elenco} conservato il {r['letto_il']} e non letto: l'esito lo "
                                      "stabilisce una persona"), None
        if e != ASSENTE:
            return e, f"elenco {elenco} scaricato il {r['letto_il']}, {_chi(r)}", r
    if "iscritti" in fresche:
        r = fresche["iscritti"][0][1]
        return ASSENTE, f"non presente nell'elenco iscritti scaricato il {r['letto_il']}, {_chi(r)}", r
    if ultime:
        return "non_verificato", "nessuna lettura dell'elenco iscritti entro la freschezza richiesta", None
    return "non_verificato", "nessuna lettura", None
