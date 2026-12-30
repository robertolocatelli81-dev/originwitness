"""Equivalenza all'informazione antimafia (D.Lgs. 159/2011, art. 83-bis, c. 2, testo in vigore dal 15/09/2020, letto
su Normattiva il 2/12/2026): «L'iscrizione nell'elenco ... di cui all'articolo 1, commi 52 e seguenti, della legge
6 novembre 2012, n. 190 ... equivale al rilascio dell'informazione antimafia».

Dalla ricevuta della lettura della white list (originwitness/legalita/white_list.py) nasce una scheda chiusa che dice solo il fatto:
una persona ha dichiarato che l'impresa era iscritta nell'elenco che ha letto, e l'iscrizione equivale all'informazione antimafia fino alla
scadenza dell'iscrizione. Scadenza: l'iscrizione «conserva efficacia per un periodo di dodici mesi» (DPCM 18/04/2013,
art. 2, c. 3), quindi è dopo la lettura e al più dodici mesi dopo. Ogni altra ricevuta (richiedente,
assente, non letta) non dà l'equivalenza: la norma parla di iscrizione. L'anagrafe antimafia degli esecutori (DL 189/2016, art. 30), che il
comma 2 equipara, qui non si legge ancora: nessuna scheda da essa.

Specifica: originwitness/legalita/PROTOCOLLI.md, §1."""
import hashlib
import hmac
from datetime import date, timedelta

from originwitness.base import registro
from originwitness.base._nucleo.canonical import canonical_json_jcs

from . import white_list

FORMATO = "originwitness-equivalenza-antimafia/0.2"
NORMA = "D.Lgs. 159/2011, art. 83-bis, c. 2 (L. 190/2012, art. 1, c. 52; DPCM 18/04/2013, art. 2, c. 3)"
CHIAVI = {"formato", "norma", "ricevuta_impronta", "piva_hmac", "esito", "dichiarato", "dal", "fino"}


class EquivalenzaNonValida(ValueError):
    pass


def _dodici_mesi(d):
    try:
        return d.replace(year=d.year + 1)
    except ValueError:                 # 29 febbraio: il giorno dopo il 28, mai prima
        return date(d.year + 1, 3, 1)


def _ultima_domenica(anno, mese):
    d = date(anno, mese, 31)
    return d - timedelta(days=(d.weekday() + 1) % 7)


def fine_giorno_utc(giorno):
    """L'ultimo secondo del giorno AAAA-MM-GG in Italia, come istante UTC: la scadenza è un giorno italiano, e
    «T23:59:59Z» lo allungava di una o due ore. Ora legale dall'ultima domenica di marzo all'ultima di ottobre
    (direttiva 2000/84/CE, artt. 2 e 3: nessun atto che la modifica o la abroga nel Cellar il 2/12/2026)."""
    try:
        g = white_list._data(giorno, "giorno")
    except white_list.RicevutaNonValida as e:
        raise EquivalenzaNonValida(str(e)) from None
    legale = _ultima_domenica(g.year, 3) <= g < _ultima_domenica(g.year, 10)
    return f"{giorno}T{21 if legale else 22}:59:59Z"


def scheda(ricevuta, scadenza):
    """La scheda dall'iscrizione letta nella ricevuta. scadenza: AAAA-MM-GG dell'iscrizione, dal documento letto."""
    try:
        r = white_list.controlla(ricevuta)
    except white_list.RicevutaNonValida as e:
        raise EquivalenzaNonValida(f"ricevuta: {e}") from None
    if r["esito"] != white_list.ELENCHI["iscritti"]:
        raise EquivalenzaNonValida(f"ricevuta con esito {r['esito']!r}: l'equivalenza viene solo dall'iscrizione")
    return controlla({"formato": FORMATO, "norma": NORMA, "ricevuta_impronta": white_list.impronta(r),
                      "piva_hmac": r["piva_hmac"], "esito": r["esito"], "dichiarato": r["dichiarato"], "dal": r["letto_il"][:10], "fino": scadenza})


def controlla(s):
    if not isinstance(s, dict) or set(s) != CHIAVI:
        raise EquivalenzaNonValida(f"chiavi: esattamente {sorted(CHIAVI)}")
    if s["formato"] != FORMATO or s["norma"] != NORMA:
        raise EquivalenzaNonValida(f"formato {FORMATO} e norma {NORMA!r}")
    for k in ("ricevuta_impronta", "piva_hmac"):
        if not (isinstance(s[k], str) and white_list.ESA.fullmatch(s[k])):
            raise EquivalenzaNonValida(f"{k}: 64 cifre esadecimali minuscole")
    try:
        dal, fino = white_list._data(s["dal"], "dal"), white_list._data(s["fino"], "fino")
    except white_list.RicevutaNonValida as e:
        raise EquivalenzaNonValida(str(e)) from None
    d = s["dichiarato"]
    if s["esito"] != white_list.ELENCHI["iscritti"] or not isinstance(d, dict) or set(d) != {"ruolo", "il"} \
            or d["ruolo"] not in registro.RUOLI:
        raise EquivalenzaNonValida(f"esito {white_list.ELENCHI['iscritti']!r} e dichiarato {{ruolo, il}}: l'iscrizione la dichiara "
                                   "chi ha letto l'elenco")
    try:
        if white_list._istante(d["il"], "dichiarato.il").date() < dal:
            raise EquivalenzaNonValida("dichiarato.il: prima della lettura")
    except white_list.RicevutaNonValida as e:
        raise EquivalenzaNonValida(str(e)) from None
    if not dal < fino <= _dodici_mesi(dal):
        raise EquivalenzaNonValida("fino: dopo la lettura e al più dodici mesi dopo (DPCM 2013, art. 2, c. 3)")
    return s


def coerente(s, ricevuta):
    """True se la scheda viene proprio da questa ricevuta."""
    controlla(s)
    try:
        return hmac.compare_digest(white_list.impronta(ricevuta), s["ricevuta_impronta"])
    except white_list.RicevutaNonValida:
        return False


def vale_il(s, giorno):
    """True se l'equivalenza vale il giorno dato (AAAA-MM-GG), dalla lettura alla scadenza comprese."""
    controlla(s)
    try:
        g = white_list._data(giorno, "giorno")
    except white_list.RicevutaNonValida as e:
        raise EquivalenzaNonValida(str(e)) from None
    return white_list._data(s["dal"], "dal") <= g <= white_list._data(s["fino"], "fino")


def impronta(s):
    return hashlib.sha256(canonical_json_jcs(controlla(s))).hexdigest()
